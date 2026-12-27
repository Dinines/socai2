# BDW 安装交接单

**按现场选一行，做完即可。** 本次交付为 Linux x86_64 离线监测包，采集与调度版本均为 `ebpf1.0.2-rc.10`。使用本次可信清单对应的制品。旧终端只读禁用，本包不支持在线升级。

| 现场情况 | 只需做这些 |
| --- | --- |
| 新站，已有 PostgreSQL 和 Redis，数据库中还没有 BDW 模式 | 做 A，再做 B |
| 已有正常运行的服务端，只增加客户端 | 直接做 B |
| 已有站点，仅查看状态或恢复服务 | 见 D |
| 已有库要升级 | 跳过 A 和 B，按 D 核对实际差异 |

<a id="new-server"></a>
## A　新站服务端

前提是已有 Docker Compose v2、可达数据库和缓存的 Docker 网络、本地 Java 11 运行镜像。站点管理员持有已核验的交付包及清单。以下按数据库容器与应用同机、容器内已有 psql、应用账号有权建模式的情况操作。

**1. 解压并只填一份配置。** 在服务端私有交付目录运行。任一步失败先停下，避免覆盖旧站。

```bash
umask 077
grep '  bdw-server\.tar\.gz$' SHA256SUMS | sha256sum -c - &&
test ! -e server && test ! -L server &&
tar --no-same-owner -xzpf bdw-server.tar.gz &&
cd server && install -m 0600 .env.example .env
```

打开 `server/.env`，填空项，核对有默认值的项。后面的命令都在这个 `server/` 目录执行。

| 填写位置 | 现场要填的内容 |
| --- | --- |
| 应用 | `BDW_PROJECT` 填独立项目名，`BDW_NETWORK` 填已有网络，`JAVA_IMAGE` 对应本机镜像。**跨机器访问时把 `LISTEN_IP` 改为服务端管理网地址**。默认的 `127.0.0.1` 只供本机使用。`BDW_HTTP_PORT` 默认 8090 |
| PostgreSQL | `PG_HOST`、`PG_PORT`、`PG_DATABASE`、`PG_SCHEMA`、`PG_USER`、`PG_PASSWORD`、`PG_SSLMODE`。模式默认 `bdw`，SSL 按站点要求。地址必须在容器内可达 |
| 连接池与日志 | `PG_MAX_CONNECTIONS` 为连接数上限，`PG_WAIT_MS` 和 `PG_CONNECT_MS` 单位毫秒。`LOG_MB`、`LOG_FILES` 控制容器日志轮换。`BDW_FOLDER_EXTENSION_INCLUDE` 为定时目录比对后缀 |
| Redis | `REDIS_ADDR`、`REDIS_PORT`、`REDIS_PASSWORD`、`REDIS_DATABASE`。使用为本站分配的独立逻辑库 |

**2. 确认目标模式尚不存在，首次初始化后启动应用。** SQL 内含 psql 元命令，请用 psql 执行。 下面只需把 `postgres-db` 换成已有容器名，把 `bdw_app`、`soc`、`bdw` 对应到上面填写的用户、数据库和模式。若需口令或远程访问数据库，跳到下方的另一种连接方式。两种方式只选一种。

```bash
set -o pipefail
cat 001_bdw.sql agent-registration-binding.sql |
  docker exec -i postgres-db psql -X -w -v ON_ERROR_STOP=1 \
    -v bdw_schema=bdw -U bdw_app -d soc -f - &&
docker compose up -d
```

**另一种连接方式，用一次性容器连接远端 PG。** 将示例网络、镜像、连接地址、SSL 模式、账号、库名和模式换成本站值。 只运行一次 psql 客户端。事先通过 `docker image ls` 确认本机已有含 psql 的镜像，通过 `docker network ls` 确认 Docker 网络。离线时可用 `docker image load -i /实际路径/postgres-client-image.tar` 载入准备好的镜像包。若已有同机数据库容器，也可用 `docker inspect -f '{{.Config.Image}}' postgres-db` 查看它使用的镜像名。

```sh
docker run --rm -it --pull=never \
  --network bdw-net \
  --mount "type=bind,src=$PWD/001_bdw.sql,dst=/tmp/001_bdw.sql,readonly" \
  --mount "type=bind,src=$PWD/agent-registration-binding.sql,dst=/tmp/agent-registration-binding.sql,readonly" \
  -e PGSSLMODE=disable --entrypoint psql postgres:16-alpine \
  -X -W -v ON_ERROR_STOP=1 -v bdw_schema=bdw \
  -h db.internal -p 5432 -U bdw_app -d soc -f /tmp/001_bdw.sql -f /tmp/agent-registration-binding.sql &&
docker compose up -d
```

应用只起 `app`。两份 SQL 按顺序分别提交。第一份已成功而第二份失败时，只处理第二份。若仅应用启动失败，只重试 `docker compose up -d`。新库已有站点授权、规则、调查模块及模板。无需连接旧 MySQL、手工补数据、运行增量或导入历史记录。默认使用随包的 `command.json` 与后缀配置。`001_bdw.sql` 建 15 张基础表，写入文件黑名单、命令规则、调查模块、告警模板、初始 IP 黑名单和本站授权。白名单、设备及历史记录留空。第二份脚本建 `agent_license_binding`，用于记录授权占用。应用使用独立账号时，需由对象属主按实际读写范围授予模式、表和序列权限。

**3. 核对服务。** 执行 `docker compose ps`，用 `curl -fsS http://主机名:端口/AgentPing` 检查是否返回 `BDW_PONG`。探测只说明 HTTP 可达，注册和数据验收见 C。

<a id="new-client"></a>
## B　客户端首装

先核对管理员提供的可信摘要，准备服务地址和本站授权 ID。使用实际安装账号运行。要托管为系统服务时请在 root 登录环境操作。两种交付方式选一种即可。

**收到 `bdw.run` 单文件时**，进入文件所在目录执行。

```bash
bash bdw.run
```

**收到平台客户端压缩包时**，核对下载页的 SHA-256 后，在新目录执行以下命令。保留解压目录，向导会保存本次配置。后续使用该目录的 `bash install.sh verify` 和 `bash install.sh uninstall` 管理本次安装。

```bash
umask 077
test ! -e client && test ! -L client &&
tar --no-same-owner -xzpf bdw-client-linux-x86_64.tar.gz &&
cd client && bash install.sh
```

| 向导顺序 | 现场操作 |
| --- | --- |
| 目录、地址、授权、类别 | 目录默认 `/opt/bdw`，目标目录应不存在。填服务端 `主机名或IP:端口`，向导自动握手，失败可重填。输入本站授权 ID，默认类别 `VPN`。客户端 ID 自动生成 |
| 网络与进程 | 都默认关闭。需要时启用网络，按网卡名和 IP 手选一张网卡，再决定是否关联进程。网络策略由服务端下发，启用时见 C 的设备配置 |
| 托管方式 | 有 systemd 且希望随开机启动时选 **y**，向导自动启用服务。默认是前台，需保持终端打开 |
| 确认和启动 | 确认安装。自动选择采集方式，eBPF 跳过 Bash 设置。仅传统来源会询问命令记录，默认否，本构建不带账号模板，传统模式请选否并沿用已有受管日志。缺少受管日志时不会获得这一路命令告警。最后“现在启动”选 **y**，不用再执行启动命令 |

安装时出现 `MONITOR_ONLY TERMINAL_DISABLED`。向导自动生成配置、校验并给出探针标识。启动后自动注册，开始上报心跳。若最后选了否，稍后用 `/opt/bdw/bdwctl start`，自定义目录按实际替换。**正常安装到这里结束。**

两端都无需 Python。使用单文件时无需解压。两种交付都无需另写 JSON、选择 cBPF 或 eBPF、另填调查端口、手工创建服务或再做一次握手。若服务端已经部署，原库和 Redis 保持原样。

---

以下只用于验收、业务策略调整、排障或存量维护。无需作为首装步骤逐项执行。

## C　启动后验收

在安装目录运行 `./bdwctl status` 和 `./bdwctl verify`，核对 `VERSION=ebpf1.0.2-rc.10`。管理锁只反映是否被占用。按下面的 SQL 验收数据库，若使用 pgAdmin，可在目标库的 Query Tool 打开服务端包解压得到的 `server/acceptance.sql`，将 `__AGENT_GUID__` 替换为本次安装的标识并保留单引号。下表涉及的 `acceptance-chain.sql` 也在同一目录。若模式名不为 `bdw`，同步替换 SQL 中的模式限定名。

| 检查 | 预期 |
| --- | --- |
| 注册和授权 | `registered`、`has_active_binding` 为真。首次登记占一个名额，同一安装重启不再扣减。设备标识与授权 ID、资产 ID 分开 |
| 联系和心跳 | `last_heartbeat` 晚于本次启动。`contact_status` 按最后联系时间判断，满 3 小时离线，缺失或异常为未知。不能用在线代替心跳 |
| 设备配置 | 默认关闭时无需操作。需持续开启时核对 `bdw."0508_device"`，仅当与安装选择不一致时调整本探针行。网络开启时 `bpf_on='on'`，`if_name` 填真实网卡，`netstat_bash_on` 控制进程关联。白名单为空时，未中黑名单的受监测主动外联也会进入白名单外判断 |
| 采集与目录 | 实时监听看 `file_watch_list`、`file_check_extension`，定时基线看 `file_check_list` 和服务端后缀。填客户端可访问目录，多值英文逗号分隔。核实下载结果和实际应用，采集端下一次重读可能再等约 300 秒 |
| 命令与下载 | 核对 `work/command-source`、实际采集日志及本机规则。增强模式按成功执行的程序和参数匹配程序规则，单纯输出程序名不能代替执行。传统模式另核对 Bash 日志来源 |
| 定时清单 | 查询按网络、进程、服务、计划任务展示四个位置，未注册也有四行。看 `scheduled_status`、两次任务编号、完成时间和结果内容。下一周期编号应变化，实际对象应与主机相符 |
| 告警与调查 | 在可见的受控目录新建或移入符合后缀的无害文件，查 8 号告警。用 `acceptance-chain.sql` 填入同一 `__AGENT_GUID__` 和直接触发调查的 `__ALERT_UUID__`，核对事件、四类任务、完成时间及结果 |

新装默认心跳 1 小时，设备 `rules_update=30`、`schedule_investigation=120` 按分钟，`file_check_freq=12` 按小时。存量设备按实际设置核对。`scheduled_content` 为 `not_received`、`unfinished` 时先核对周期及是否禁用。`missing`、`invalid_process` 时查 `work/logs/schedule.log`。`empty` 需要结合当地工具与对象判断，`has_text` 仍需核查内容。

多条告警可以共用一个事件。`acceptance.sql` 的 `automatic_status` 只检查最新告警直接关联的任务，60 秒滑动抑制期间可能由较早的告警触发。不要据此认定任务失败，也不要清 Redis 或手工补写任务。

<a id="existing"></a>
## D　现站与日常管理

旧混版安装包会在全量首装时报 `unexpected component version`，请换本次监测包，不手改文件或跳过校验。服务端只有端口检查需要时才访问 `GET /AgentPing`，期望 HTTP 200 与 `BDW_PONG`。新站应用异常时在 `server/` 内检查 `docker compose ps` 与 `docker compose logs --tail 60 app`。定期清理为可选维护操作，见 F。

管理员收到完整交付时用可信的 `SHA256SUMS` 核对 `sha256sum -c SHA256SUMS`。只给目标机分发经过核验的单文件，跨机器转交后按可信摘要复核。其余材料由管理员保管。

**客户端。** 进入实际安装目录。systemd 的两项查询仅适用于选择了服务托管的机器。

```bash
cd /opt/bdw && ./bdwctl status && ./bdwctl verify
systemctl is-enabled bdw_maintenance.service
systemctl is-active bdw_maintenance.service
```

前台用 Ctrl+C 停止。系统服务使用 `./bdwctl stop`、`./bdwctl start`、`./bdwctl restart`。停一次不取消自启。退役时用原安装账号运行 `./bdwctl uninstall` 并确认，保留配置及日志备份。卸载不删除数据库历史或退还授权名额。

**已有站点。** 已有 15 张表的旧库要先核对历史设备与授权归属，单独评估绑定表迁移。已有 16 张表的站点只替换应用时保留原 Compose 项目、配置和数据。备份原 JAR、核对新 JAR 摘要，在原站目录替换挂载文件后执行 `docker compose up -d --no-deps --force-recreate app`。回退时恢复原 JAR 再执行同一条命令。客户端保留安装标识与配套校验清单，不用全新安装覆盖旧目录。需要重新分配身份时，原账号用原包执行 `bash bdw.run uninstall`，核对目录、备份和授权占用后再新装。

## E　规则与目录配置

| 检测项 | 配置位置 | 生效方式 |
| --- | --- | --- |
| 4 号定时目录完整性 | 设备 `0508_device.file_check_list` 和应用 `.env` 的 `BDW_FOLDER_EXTENSION_INCLUDE` | 设备列填客户端目录，如 `/opt/example/config`。第一次有效上报建立 Redis 基线，之后服务端只对指定后缀的新增、修改、删除产生告警 |
| 8 号实时监听 | 设备 `file_watch_list` 和 `file_check_extension` | 例 `/opt/example/inbox` 和 `py,sh`。客户端监听目录本层，新建、修改、删除及移入、改名成为匹配后缀可告警。移入与新建使用同一创建动作去重 |
| 3 号文件 IOC | `0508_file_black_list` | 文件名必填，目录和 MD5 可选。不指定目录就先查校验目录再查监听目录。独立于两套后缀 |
| 11 号调查、24 号环境变量告警 | 服务端 `command.json` | 随包已有规则。容器只读挂到 `/srv/command.json`，由 `BDW_ENV_RULES` 指向。留用已有规则无需改文件 |
| 5 号命令、25 号远程资源获取 | `0508_command_rule_list`、IP 白名单 | 客户端来源为 `ebpf` 时采集实际程序与参数，不改 Bash。来源为 `history` 时本构建需已有受管日志。下载命令按目标 IP 判白名单，独立于普通命令匹配 |

目录均指**客户端**真实存在的绝对路径。SQL 中的 `0508_device` 默认值供新设备使用。已有设备按 `agent_guid` 只调整对应行。多个目录或后缀以英文逗号分隔。两种后缀均按区分大小写的字符串末尾判断，`txt` 也会匹配 `atxt`。若同一目录同时配置两种检查，`example.sh` 可在发生时触发 8 号，也可在下次偏离基线时触发 4 号。

`command.json` 为非空 JSON 数组。以下只示范一条规则，保留本站原规则，勿整文件替换。变量名按完整名称，`valueCheck` 是匹配整个变量值的 Java 正则，另两项为告警原因与建议。

```json
[
  {
    "dangerousKeys": ["BDW_DEMO_MODE"],
    "valueCheck": "^test$",
    "reason": "发现测试模式设置",
    "suggestion": "请核对该设备的运行模式"
  }
]
```

调查读取 `/root/.bashrc` 和 `/etc/profile` 中的配置文本。解析时去掉行首 `export` 和值两端引号，同名赋值取后值。例如 `export BDW_DEMO_MODE="test"` 匹配示例，`testing` 不匹配。只改当前会话的变量不会写入被检查的文件。规则文件缺失、空数组或正则非法会影响启动。

## F　可选的到期清理

只要库里已有 BDW 业务表即可。无需重建模式、安装插件或重启应用。默认不删数据。由一台部署主机定时启动一个临时 psql 容器，调用完成即退出。已有同类 pg_cron 计划时只保留一种调度。

1. 在 `server/` 下操作。旧包缺 `retention/` 时只从新版取这个目录，保留现场 `.env`、应用和数据库，不要重跑 `001_bdw.sql`。旧站若使用不同的部署方式，可另建私有维护目录，放入 `retention/` 和权限 0600 的 `.env`。
2. 复用 A 中的 `BDW_PROJECT`、`BDW_NETWORK`、`PG_HOST`、`PG_PORT`、`PG_DATABASE`、`PG_SCHEMA`、`PG_USER`、`PG_PASSWORD` 和 `PG_SSLMODE`，在私有 `.env` 另填 `PSQL_IMAGE=postgres:16-alpine`，按现场换成本地已装、含 psql 16 的镜像。连接角色需能在目标模式创建例程、查询相关表和删除到期明细。单独维护账号可以使用独立的私有环境文件，所有命令同步调整 `--env-file`。
3. 编辑 `retention/config.sql`。将示例 `\set bdw_database bdw_check` 改为现场库名，例如 `\set bdw_database soc`，将 `\set bdw_schema bdw` 与 `PG_SCHEMA` 对齐。两处值不符会拒绝执行。各项保留月数见下表，0 表示单独关闭。`bdw_batch` 默认为 1000，三类明细均按行分批。宿主机调度不读 `bdw_job` 和 `bdw_weekly`。
4. 首次安装或换新版维护脚本时先运行 `setup` 创建或更新维护例程，再预览。升级之前先暂停旧计划。两步均不删记录，不安装任何定时任务。

```sh
docker compose --env-file .env -f retention/compose.yaml config --quiet &&
docker compose --env-file .env -f retention/compose.yaml run --rm -T psql -v action=setup &&
docker compose --env-file .env -f retention/compose.yaml run --rm -T psql
```

| 数据 | 配置项 | 默认保留 | 预览列 |
| --- | --- | --- | --- |
| 定时进程、网络、计划任务和服务清单 | `bdw_months` | 6 个月 | `schedule_rows` |
| 网卡流量 | `bdw_traffic_months` | 6 个月 | `traffic_rows` |
| 客户端心跳 | `bdw_heartbeat_months` | 1 个月 | `heartbeat_rows` |

**预览显示按当前配置可删除的行数。** 只有严格超过期限的记录才进入清理范围，恰好到期、时间缺失或非正常毫秒值保留。定时清单按完成时间处理，排除在办、手动和告警相关的调查。流量和心跳使用各自的时间戳，设备最后联系时间不变。

**告警和事件由平台另行管理。** 此维护包不更新或删除 `alert`、`incident`，也不清理手动或告警触发的调查。只在判断普通定时清单是否有关联告警时读取 `alert.inv_id`。修改期限后重新预览，下一次调用自动读取新值。

**确认启用时**，在有 Docker 使用权的部署账号下运行 `command -v docker`、`pwd` 和 `crontab -e`，把下面一行的两个绝对路径改为实际值。示例在宿主机当地时间每周日 03:00 执行，按 UTC 自然月判定到期。没有 cron 时，可让已有调度平台每周执行同一行中从 `cd` 开始的命令。

```cron
0 3 * * 0 cd /opt/bdw/server && /usr/bin/docker compose --env-file .env -f retention/compose.yaml run --rm -T psql -v action=apply
```
