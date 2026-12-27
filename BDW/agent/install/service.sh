# Sourced by install.sh after selecting the installation root and unit name.
# The native installer verifies the generated unit before this file is used.
service_available() {
    [[ $EUID == 0 && -d /run/systemd/system ]] &&
        command -v systemctl >/dev/null &&
        systemctl show -p Version >/dev/null 2>&1
}

# Return false only for a genuinely absent, inactive unit. A failed lookup,
# foreign definition or override must never be treated as an empty slot.
service_owned() {
    local info rc=0 key value load='' active='' fragment='' overrides=''
    info=$(systemctl show "$unit" -p LoadState -p ActiveState -p FragmentPath -p DropInPaths) || rc=$?
    while IFS='=' read -r key value; do
        case $key in
            LoadState) load=$value ;;
            ActiveState) active=$value ;;
            FragmentPath) fragment=$value ;;
            DropInPaths) overrides=$value ;;
        esac
    done <<< "$info"
    if [[ $load == not-found && $active == inactive && -z $fragment && -z $overrides &&
          ( $rc == 0 || $rc == 4 ) ]]; then
        return 1
    fi
    [[ $rc == 0 && $load == loaded && -n $active && -z $overrides &&
       -f $root/$unit && ! -L $root/$unit && -O $root/$unit &&
       ( $fragment == "$root/$unit" || ( -L $fragment && $fragment -ef $root/$unit ) ) ]] ||
        fail '无法确认同名服务属于本次安装，请核对 systemd 单元和覆盖配置。'
    if [[ ${1:-} == stopped && $active != inactive ]]; then
        fail '服务尚未停止，未禁用或卸载。'
    fi
}

service_enabled() {
    local state rc=0
    state=$(systemctl is-enabled "$unit") || rc=$?
    case $state in
        enabled) [[ $rc == 0 ]] || fail '无法确认开机启动状态。' ;;
        linked|linked-runtime|disabled|enabled-runtime) return 1 ;;
        *) fail '开机启动状态异常，请核对服务链接。' ;;
    esac
}

service_enable() {
    service_available || fail '当前无法使用系统级 systemd，请核对运行环境和账号。'
    [[ -f $root/$unit && ! -L $root/$unit && -O $root/$unit ]] || fail '本次安装的服务文件缺失或归属不符。'
    if service_owned && service_enabled; then return 0; fi
    # An absolute path also links the external unit into the system search path.
    systemctl enable "$root/$unit" || fail '启用开机启动失败，解决问题后可用 start 重试。'
    systemctl daemon-reload || fail 'systemd 刷新失败。'
    service_owned && service_enabled || fail '未确认本次安装的开机启动状态。'
}

service_start() {
    service_enable
    systemctl start "$unit" || fail '启动服务失败，请检查服务状态。'
}

service_stop() {
    service_available || fail '无法核对系统级 systemd。'
    if ! service_owned; then return 0; fi
    systemctl stop "$unit" || fail '停止服务失败。'
    service_owned stopped || fail '停止后服务归属已变化。'
}

service_detach() {
    service_stop
    if ! service_owned stopped; then return 0; fi
    systemctl disable "$unit" || fail '取消开机启动失败，未卸载。'
    systemctl daemon-reload || fail 'systemd 刷新失败，未卸载。'
    if service_owned; then fail '系统仍有本次服务的链接，未卸载。'; fi
}
