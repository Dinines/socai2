#!/usr/bin/env bash
# Keep site inputs separate from the distributable client and its checked binaries.
set +x
set -euo pipefail
umask 077
export LC_ALL=C
cd -P -- "$(dirname -- "$0")"
base=$PWD
site=$base/site.json
unit=bdw_maintenance.service
printf -v launcher 'bash %q' "${BDW_INSTALL_LAUNCHER:-install.sh}"
fail() { printf 'BDW  %s\n' "$*" >&2; exit 1; }
source "$base/service.sh"
exists() { [[ -e $1 || -L $1 ]]; }
ask() {
    printf '%s' "$1" >&2
    IFS= read -r reply || fail '已中止输入。'
}
yesno() {
    local hint='y/N'
    if [[ $2 == on ]]; then hint='Y/n'; fi
    while :; do
        ask "$1 [$hint] "
        case $reply in
            '') choice=$2; return ;;
            y|Y|yes|YES) choice=on; return ;;
            n|N|no|NO) choice=off; return ;;
        esac
        printf '请输入 y 或 n。\n' >&2
    done
}
private_file() {
    [[ -f $1 && ! -L $1 && -O $1 ]] || fail "请检查文件归属 $1"
    [[ -z $(find "$1" -prune -perm 0600 -print) ]] && fail "文件权限应为 0600  $1"
    return 0
}
# Data only. Do not source the site defaults as executable shell.
defaults() {
    address='' license='' category=VPN network=off process=off isolated=off
    if exists install.defaults; then
        private_file install.defaults
        while IFS='=' read -r key value || [[ -n $key ]]; do
            [[ ! $value =~ [[:cntrl:]] ]] || fail '默认值含有控制字符。'
            case $key in
                ''|'#'*) ;;
                server_addr) address=$value ;;
                license_guid) license=$value ;;
                isolated_service)
                    [[ $value == on || $value == off ]] || fail 'isolated_service 只接受 on 或 off。'
                    isolated=$value ;;
                device_category|network|process) ;; # Ignore pre-51 site choices.
                *) fail 'install.defaults 含有未知配置项。' ;;
            esac
        done < install.defaults
    fi
}
server_ok() {
    local pattern='^http://([a-zA-Z0-9.-]{1,253}):([0-9]{1,5})$' host port octet
    [[ $1 =~ $pattern ]] || return 1
    host=${BASH_REMATCH[1]}
    port=${BASH_REMATCH[2]}
    (( 10#$port >= 1 && 10#$port <= 65535 )) || return 1
    [[ $host != .* && $host != *. && $host != *..* && $host != 0.0.0.0 ]] || return 1
    if [[ $host =~ ^[0-9.]+$ ]]; then
        [[ $host =~ ^[0-9]+(\.[0-9]+){3}$ ]] || return 1
        for octet in ${host//./ }; do
            [[ $octet =~ ^(0|[1-9][0-9]{0,2})$ ]] && (( 10#$octet < 256 )) || return 1
        done
    else
        [[ $host != -* && $host != *- && $host != *.-* && $host != *-.* ]] || return 1
    fi
}
read_identity() {
    local value hint
    while :; do
        ask "服务端地址（主机:端口，输入 q 取消）${address:+ [$address]}  "
        if [[ $reply == q || $reply == Q ]]; then
            printf '已取消安装。\n'
            exit 0
        fi
        value=${reply:-$address}
        [[ $value == http://* ]] || value=http://$value
        if ! server_ok "$value"; then
            printf '请填写有效的主机和端口，如 192.0.2.1:8090。\n' >&2
            continue
        fi
        printf '正在检查 BDW 服务端…\n' >&2
        if ./bdw-install ping "$value" </dev/null >/dev/null 2>&1; then
            printf 'BDW 服务端地址检查通过。\n' >&2
        else
            case $? in
                3) printf '服务响应不匹配，请核对 BDW 服务端版本和 HTTP 端口。\n' >&2 ;;
                4) printf '无法连接服务端或请求超时，请检查地址、端口和网络。\n' >&2 ;;
                *) printf '服务端检查失败，请核对安装包和运行环境。\n' >&2 ;;
            esac
            continue
        fi
        if [[ -n $address && $value != "$address" ]]; then
            printf '服务端已改变，请输入新站的授权 ID。\n'
            license=''
        fi
        address=$value
        break
    done
    hint='必填，输入不回显'
    [[ -z $license ]] || hint='已预填，回车沿用，输入不回显'
    while :; do
        printf '授权 ID（%s）  ' "$hint" >&2
        IFS= read -rs reply || fail '已中止输入。'
        printf '\n' >&2
        value=${reply:-$license}
        if [[ $value =~ ^[a-zA-Z0-9][a-zA-Z0-9_.:-]{0,99}$ ]]; then license=$value; break; fi
        printf '授权 ID 为空或格式错误，请重填。\n' >&2
    done
    while :; do
        ask "设备类别${category:+ [$category]}  "
        value=${reply:-$category}
        if [[ $value != __DEVICE_CATEGORY__ && $value =~ ^[[:graph:]]{1,50}$ ]]; then category=$value; break; fi
        printf '设备类别必填，限 1–50 个可见 ASCII 字符，不含空格。\n' >&2
    done
}
valid_root() {
    [[ $1 =~ ^/[a-zA-Z0-9_./-]+$ && $1 != */ && $1 != *//* && $1/ != */../* && $1/ != */./* ]]
}
network_choice() {
    local name addresses index=0 cards_text
    local -a cards
    iface=''
    yesno '启用网络监测吗？' "$network"
    network=$choice
    if [[ $network == off ]]; then process=off; return; fi
    cards_text=$(./bdw-install interfaces) || fail '无法读取本机网卡。'
    printf '选择一张监听网卡（编号、网卡名、IP 地址）\n'
    while IFS=$'\t' read -r name addresses; do
        [[ $name =~ ^[a-zA-Z0-9_.-]{1,15}$ ]] || continue
        index=$((index+1))
        cards[$index]=$name
        if [[ -z $addresses || $addresses == - ]]; then addresses='暂无 IP'; fi
        printf '  %d. %-15s  %s\n' "$index" "$name" "$addresses"
    done <<< "$cards_text"
    (( index > 0 )) || fail '未找到可用网卡。请检查系统或重新选择关闭网络监测。'
    while :; do
        ask '网卡编号或名称  '
        if [[ $reply =~ ^[1-9][0-9]{0,5}$ ]] && (( reply <= index )); then
            iface=${cards[$reply]}
        else
            for name in "${cards[@]}"; do
                if [[ $reply == "$name" ]]; then iface=$name; break; fi
            done
        fi
        [[ -z $iface ]] || break
        printf '网卡不能为空，请选择上面列出的网卡。\n' >&2
    done
    yesno '关联网络连接所属进程吗？' "$process"
    process=$choice
}
# Replace the eight editable lines in the supplied JSON template. Keep the
# numeric collection, timeout and recovery settings from the template.
write_site() {
    local line value count=0
    private_file "$base/schedule.json"
    [[ ! $base =~ [[:cntrl:]] ]] || fail '安装工作目录含有控制字符。'
    while IFS= read -r line || [[ -n $line ]]; do
        case $line in
            '{')
                printf '%s\n' "$line"
                if [[ $isolated == on ]]; then printf '  "isolated_service": true,\n'; fi
                value=${base//\\/\\\\}
                value=${value//\"/\\\"}
                printf '  "template": "%s/schedule.json",\n' "$value"
                count=$((count+1)); continue ;;
            '  "root":'*) value=$root ;;
            '  "mode":'*) value=$mode ;;
            '  "server_addr":'*) value=$address ;;
            '  "license_guid":'*) value=$license ;;
            '  "device_category":'*) value=$category ;;
            '  "network":'*) value=$network ;;
            '  "process":'*) value=$process ;;
            '  "if_name":'*)
                if [[ -n $iface ]]; then printf '  "if_name": ["%s"],\n' "$iface"
                else printf '  "if_name": [],\n'; fi
                count=$((count+1)); continue ;;
            *) printf '%s\n' "$line"; continue ;;
        esac
        value=${value//\\/\\\\}
        value=${value//\"/\\\"}
        printf '%s: "%s",\n' "${line%%:*}" "$value"
        count=$((count+1))
    done < site.example.json
    [[ $count == 9 ]] || fail '配置模板字段不完整。'
}
read_target() {
    private_file "$site"
    root=$(sed -n 's/^  "root": "\([^"]*\)",$/\1/p' "$site")
    mode=$(sed -n 's/^  "mode": "\([^"]*\)",$/\1/p' "$site")
    valid_root "$root" && [[ $mode == foreground || $mode == systemd ]] || fail '无法识别本向导生成的安装位置或启动方式。'
}
verify_client() {
    ./bdw-install verify --root "$root" --checksums SHA256SUMS "$@"
}
start_client() {
    # The installed record owns the service mode, even if the wizard file is stale.
    [[ -x $root/bdwctl && ! -L $root/bdwctl ]] || fail '本机管理工具不可用。'
    exec "$root/bdwctl" start
}
interactive_install() {
    local parent
    exists "$site" && fail "已有 site.json，已保留。已安装请用 $launcher start 启动。"
    exists verify.json && fail '已有 verify.json，请核对原安装目录。'
    [[ -O . && -n $(find . -prune -perm 0700 -print) ]] || fail '请使用当前账号所有的私有解包目录（权限 0700）。'
    defaults
    printf 'BDW 客户端安装  ·  方括号内为回车默认值\n'
    while :; do
        ask '安装目录 [/opt/bdw]  '
        root=${reply:-/opt/bdw}
        parent=$(dirname -- "$root")
        if valid_root "$root" && [[ -d $parent && -w $parent && -x $parent ]] &&
                [[ $(cd -P -- "$parent" && pwd -P) == "$parent" ]]; then break; fi
        printf '请填绝对路径。父目录应已存在、可写且不经过符号链接。\n' >&2
    done
    exists "$root" && fail '安装目录已存在，未覆盖。'
    if [[ ! -w /var/run ]]; then
        printf '当前账号不能写 /var/run，启动时可能无法创建 PID 文件。请核对运行账号。\n' >&2
    fi
    read_identity
    network_choice
    mode=foreground
    if [[ $isolated == on ]]; then
        service_available || fail '本站要求使用 systemd 隔离服务，不能以前台模式安装。'
        [[ $root/ != /tmp/* && $root/ != /var/tmp/* ]] || fail '请将隔离服务安装在临时目录之外。'
        mode=systemd
        printf '本站要求 systemd 隔离服务。临时目录独立，不读取主机历史日志，不配置账号，不启用远程终端和在线升级。\n'
    elif service_available; then
        yesno '使用 systemd 托管并开机自启吗？（否为前台启动）' off
        [[ $choice == off ]] || mode=systemd
    else
        printf '当前环境按前台模式运行。\n'
    fi
    printf '\n服务端  %s\n设备类别  %s\n安装目录  %s\n网络监测  %s   网卡  %s   进程关联  %s\n启动方式  %s\n' \
        "$address" "$category" "$root" "$network" "${iface:-无}" "$process" "$mode"
    if [[ $mode == systemd ]]; then printf '安装后将启用开机自启，可另选是否立即启动。\n'; fi
    yesno '确认安装吗？' on
    if [[ $choice == off ]]; then printf '已取消。\n'; return; fi
    temp=$(mktemp "$base/.site.XXXXXXXX")
    trap 'rm -f -- "$temp"' EXIT
    write_site > "$temp"
    unset license
    # Link, never overwrite a site created by another installer.
    ln "$temp" "$site" || fail '站点配置已存在，已中止。'
    rm -f -- "$temp"
    trap - EXIT
    local account_policy=ask
    if [[ $isolated == on ]]; then
        account_policy=skip
    fi
    if ! sh ./install-offline.sh --site "$site" --shell "$account_policy"; then
        if ! exists "$root"; then rm -f -- "$site"; fi
        fail '安装或账号设置未完成。请核对上面的提示，未启动。'
    fi
    verify_client --request "$base/verify.json"
    printf '安装校验完成。探针标识见 %s/verify.json。文件中的时间窗口只用于首启心跳验收。\n' "$base"
    printf '日常管理无需保留原安装包。查看本机版本和状态请运行 %s/bdwctl status\n' "$root"
    cat "$base/verify.json"
    printf '\n'
    if [[ $network == on ]]; then
        printf '注册后请在服务端核对本探针的网卡与开关，下发配置将覆盖安装初值。\n'
    fi
    if [[ $mode == systemd ]]; then
        service_enable
        printf '已启用开机自启。\n'
    fi
    yesno '现在启动吗？' off
    if [[ $choice == on ]]; then start_client
    else printf '稍后启动请运行 %s/bdwctl start\n' "$root"; fi
}
[[ $# -le 1 ]] || fail '用法  bash install.sh [start|verify|account|uninstall]'
case ${1:-install} in
    install) interactive_install ;;
    start) read_target; verify_client; start_client ;;
    verify) read_target; verify_client ;;
    account) read_target; ./bdw-install account --site "$site" --shell ask ;;
    uninstall)
        read_target
        if [[ $mode == systemd ]]; then
            yesno "确认停止并禁用本次服务、卸载 $root 吗？" off
        else
            yesno "确认卸载已停止的 $root 吗？" off
        fi
        if [[ $choice == on ]]; then
            if [[ $mode == systemd ]]; then verify_client; service_detach; fi
            sh ./install-offline.sh --uninstall --root "$root"
            saved=$(mktemp -d "$base/previous.XXXXXXXX")
            mv -- "$site" "$saved/"
            if exists verify.json; then mv -- verify.json "$saved/"; fi
            printf '本次站点文件已保留在 %s\n' "$saved"
        fi ;;
    *) fail '用法  bash install.sh [start|verify|account|uninstall]' ;;
esac
