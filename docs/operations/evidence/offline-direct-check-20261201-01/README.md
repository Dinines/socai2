# 1.21、1.42 离线部署续验记录

2026-12-01，负责人告知两台主机可以直连。本批先以原部署账号直连，读取已部署服务的状态。1.21 用于核对调查服务和平台入口，1.42 为离线部署验收目标。

## 直连参数

下列 `ssh_direct` 表示本批的实际 SSH 参数。1.21 使用 `sting-infra21-direct`，1.42 使用 `socai2-42`。`-S none` 使此次探测建立独立连接，`ProxyJump=none` 显式选直连。版本、HTTP 与 SSH 诊断只保留程序状态，HTTP 响应正文直接丢弃。

```bash
ssh_direct() {
  ssh -T -S none -o ProxyJump=none -o ClearAllForwardings=yes -o ForwardAgent=no \
    -o BatchMode=yes -o ConnectionAttempts=1 -o ConnectTimeout=8 \
    -o StrictHostKeyChecking=yes -o UpdateHostKeys=no "$@"
}
```

## 已执行操作

| 目标与顺序 | 执行的命令和参数 | 结果 |
| --- | --- | --- |
| 1. 核实 SSH 配置 | `ssh -G -o ProxyJump=none -o ControlPath=none -o ClearAllForwardings=yes <别名>`。分别核 `hostname`、`port`、`proxyjump/proxycommand` | 两个别名分别解析到 `192.168.1.21:22`、`192.168.1.42:22`，本次路径均为直连 |
| 2. 1.21 登录与运行环境 | `ssh_direct -n sting-infra21-direct true`。同一入口执行 `test "$(uname -s)" = Linux`、`test "$(uname -m)" = x86_64`、`docker version --format '{{.Server.Version}}'` 和 `docker compose version` | 登录、Linux x86-64、Docker 服务端及 Compose 各项退出码均为 0 |
| 3. 1.21 调查 HTTP | 先在主机上对 `http://127.0.0.1:18024/readyz` 执行 `curl --noproxy '*' -sS --connect-timeout 4 --max-time 12 -o /dev/null -w '%{http_code}'`，得到连接拒绝。按 21 站点公布的 Origin 对 `http://192.168.1.21:18024/readyz` 复核，并用 `ss -H -ltn 'sport = :18024'`、`docker ps -q --filter publish=18024` 核监听与发布 | 回环探测退出 7。配置的内网入口返回 HTTP 200，两个端口检查均发现运行中的监听或发布。[21 站点的 HTTP 地址](../../investigation-manual-deployment-21-20261127.md) |
| 4. 1.21 查阅工作台 | 通过直连 SSH 在 21 上执行 `curl --noproxy '*' -fsS --connect-timeout 4 --max-time 12 -o /dev/null -w '%{http_code}\n' http://127.0.0.1:4177/viewer/` | 退出 0，HTTP 200 |
| 5. Mac 到 1.21 SpiritHub | 在 Mac 执行 `curl --noproxy '*' -fsS --connect-timeout 4 --max-time 12 -o /dev/null -w '%{http_code}\n' http://192.168.1.21:8080/` | 退出 0，HTTP 200。本项核实首页的内网直达入口 |
| 6. 1.42 登录 | `ssh_direct -n socai2-42 true`。仅为定位鉴权问题，同参数加 `-vv -E <本机私密日志>` 对照一次 | TCP 建连，主机密钥匹配。SSH 客户端按已有配置为 `lychee` 提交了一把专用公钥，服务器未接受，退出 255。客户端未进入签名环节 |
| 7. 1.42 现有连接 | `test -S ~/.ssh/socai2-42.ctl`。核 `ssh -G -o ProxyJump=none socai2-42` 的账号、专用 IdentityFile 与认证方式 | 检查时控制套接字不存在。别名配置使用 `~/.ssh/id_ed25519_socai2_42`。停在远程命令执行前，待确认直连可用的登录方式 |
| 8. 1.42 数字 IP 入口 | `ssh_direct -n -o IdentitiesOnly=yes -o PreferredAuthentications=publickey 192.168.1.42 true`。此形式使用 Mac 对该数字地址的常规身份配置 | 退出 255。主机指纹匹配，此配置未提交可用公钥。两种写法均停在 SSH 认证阶段 |

此次 1.21 核查覆盖 SSH、宿主运行环境、调查就绪、工作台及平台首页。1.42 上轮独立项目的结果见[空站部署实录](../offline-42-empty-site-20261130-01/README.md)。

## 1.42 配好公钥后的现场续验

2026-12-01 16:55 至 17:03（北京时间）。在 Mac 执行 `ssh_direct -n socai2-42 true` 成功，退出 0。每次连接均指定 `-S none -o ProxyJump=none -o BatchMode=yes`。原站和独立站已经运行，按[部署指南](../../offline-deployment-steps.md)检查在用配置。此前从独立空库安装的完整步骤见[现场部署实录](../offline-42-empty-site-20261130-01/README.md)。

| 本次参数 | 取值及来源 |
| --- | --- |
| 业务介质和 Python | 1.42 上的 `$HOME/socai2-delivery-20261130-amd64-shell-01` 和 `$HOME/socai2-python-3.11.17-linux-amd64-v2`。Python 镜像为 `socai2-offline/python:3.11.17-amd64`，宿主 Docker context 为 `default`。 |
| 原站 | Compose 项目 `socai2-42`，`SITE=$HOME/socai2-42-site`。 |
| 独立验收站 | Compose 项目 `socai2-42-empty-01`，`SITE=$HOME/socai2-42-empty-01/site`。 |
| 实际连接与凭据 | 复用各站 `$SITE/site.json`、`compose.env`、应用 env 和已挂载的 secret。逐站从正在运行的 PostgreSQL 容器标签取得原 Compose 文件，用调查 HTTP 的 `/app/config` 挂载核实归属。应用探针用 `dc exec -T "$service" python -` 读取容器在用的配置。本次沿用原密码。ClickHouse 读写连接分别在 `$SITE/clickhouse-access/lake_reader.env` 和 `lake_writer.env`。 |
| 模型及服务地址 | 上游 URL、真实模型和 tokenizer 取自 `site.json` 的 `model`，调查网关 URL 和别名取自 `connections.llm_gateway`。上游和 tokenizer 主机均校验为 `192.168.1.43`。HTTP 和工作台分别使用本站 `bind_address`、`http_port`、`workbench_port`。 |
| 原 Case 的选择 | `CASE_BATCH=$HOME/socai2-42-site/receipts/upgrade-20261129t064449294016z-amd64`。从该批已有回执读取案件标识。 |

| 北京时间 | 操作和主要命令 | 实际结果 |
| --- | --- | --- |
| 16:55:09–16:55:24 | `01-target.bash` 检查 `uname`、Docker 服务端和 Compose，执行两份 `sha256sum --quiet -c SHA256SUMS`、`docker image inspect` 及禁网容器 `python --version`。分别执行 `dc config --quiet`，核实项目归属、`stat -c %a`、容器、卷、网络，并保存验前快照。 | 退出 0。Linux x86-64、介质和 Python 3.11.17 通过。两个项目各有 11 个运行中的服务、8 个卷和 1 个项目网络。两站的 `site.json` 及 ClickHouse 读写连接文件权限均为 `0600`。 |
| 16:57:37–16:58:20 | `02-stores.bash` 先用 `kafka-consumer-groups --describe`、`kafka-get-offsets --time -1` 分站保存两组提交位点及四个 Topic 末端。随后调查 HTTP、Fusion、UEBA 用 asyncpg 查询当前库和身份，核拒收表两列及 INSERT 权限。Fusion 与 dispatcher 对各自 Redis 执行 `PING`，调查 HTTP 与 Fusion 用 ClickHouse Native 查询当前库和身份。用 `kafka-topics --describe` 核四个 Topic 的分区、leader、副本及 ISR。 | 退出 0。两个站点上述应用账号都连到各自配置的库。拒收表 `topic_partition` 和 `kafka_offset` 通过结构与列权限核对，四个 Topic 均可读取分区信息。 |
| 17:01:34–17:01:42 | `03-model-http.bash` 从 LiteLLM 核上游 `GET /v1/models` 中的真实模型，再从 dispatcher 核调查策略、网关别名和同模型 tokenizer 的计数及窗口。独立站经别名向 `POST /v1/chat/completions` 发一次中性短句，参数为 `max_tokens=128`、`temperature=0`。核三个服务的内部 `/readyz`、dispatcher 进程、对外调查就绪、告警列表及工作台首页。 | 退出 0。两个站点的上游、别名、计量和 HTTP 均通过，外部三个 GET 各返回 HTTP 200。独立站收到非空模型回复。 |
| 17:02:41–17:02:44 | `04-case-preserve.bash` 在原站执行 `bash "$KIT/case-readback.bash"`，用同一 Case 在调查 HTTP 与工作台各读一次详情、一次调查列表。 | 此项退出 0。两端的原告警成员、关联事件、Case、处理状态以及对应调查 Run 的身份和状态一致。全程未重复投递原告警或触发新的案件调查。 |
| 17:02:44–17:02:46 | 在同一脚本中重新采集原站容器、卷、网络及运行信息，依次使用 `cmp` 与验前文件比较。 | 容器清单、卷、网络一致。比较 `socai2-42.before.runtime` 与 `socai2-42.after.runtime` 时退出 1，本批现场验收到此停止。 |
| 停止后定位 | 两次诊断只读取已经落盘的前后快照。先定位到运行信息的挂载字段，再逐个容器对照三项身份及挂载的类型、来源、目标和出现次数。 | 原站 11 个容器的 ID、镜像 ID、启动时间和各自的挂载集合全部一致。两次 `docker inspect` 返回的挂载排列不同。验收脚本将这段文本直接交给 `cmp`，产生了此次差异。 |

**停点**　原站的挂载文本比较是第一个失败命令。本批尚未执行原站凭据和其他配置文件的最终哈希对照、两组 Kafka 提交位点及四个 Topic 末端的最终对照，也未进入独立站的最终保留检查。前后运行快照和前置位点保存在 1.42 的 `$HOME/socai2-direct-check.jZ6syELt/`。原案读回所在目录记录在其中的 `case-receipt.path`。

[本次现场命令与逐项状态](commands-42.zip)内含四段实际执行的 Bash、对应的 UTC 阶段与退出码、两次只读定位命令和状态、Mac 端传输调用及文件校验清单。归档 SHA-256 为 `eb901007d9dfb7424d1d8607c70d66ec5bd3f86f828da7d1bffe01ec5ddf8405`。配置原值、密码、模型回复和案件回执保存在 1.42。

## 1.42 保留检查续验

2026-12-01 17:28:21–17:28:46（北京时间），续验从挂载比较继续。两个站点均使用 16:55 至 16:58 保存的原始验前记录。现场只执行保留检查，原案采用上段已通过的四次 GET 回执。

| 顺序 | 命令和参数 | 结果 |
| --- | --- | --- |
| 1. 连接与快照 | 经 `ssh_direct -n socai2-42` 核对原批次的 `before.runtime`、`before.sha256`、Kafka 目录和原案回执路径文件。在原批次下用 `mktemp -d retention.XXXXXXXX` 新建续验目录，上传 `05-retention.bash`。远端先核 SHA-256，再执行 `bash -n` 和 `bash 05-retention.bash`。 | 基线文件齐全，脚本校验通过。本次只向新的回执目录写入记录。 |
| 2. 容器、卷、网络、挂载 | 按各站原 Compose 文件核对项目归属，用 `docker ps`、`docker volume ls`、`docker network ls` 和 `docker inspect` 保存现场快照。按容器 ID 对照镜像、启动时间及每个挂载的类型、来源、目标和出现次数。 | 两站各 11 个容器、8 个卷、1 个项目网络与验前一致。每个容器的镜像、启动时间及其挂载均一致。 |
| 3. 配置与密码 | 在各自 `$SITE` 执行 `sha256sum --quiet -c "$BASE/$PROJECT.before.sha256"`，重新枚举同一范围的文件并用 `cmp` 比较清单，另用 `stat -c %a` 核主配置和 ClickHouse 的两个连接文件。 | 两站 `site.json`、`db-credentials.json`、Compose、应用 env、调查与网关配置、挂载的密钥及原有证书文件均与验前逐字节一致。ClickHouse 读写连接文件也相同，权限均为 `0600`。 |
| 4. 消费组 | broker、组名均从本站 `site.json` 读取。用 `kafka-consumer-groups --describe --group "$group"` 核 UEBA 和 Fusion，按 Topic、分区分别比较实际提交位置和日志末端，并保留尚未提交的 `-` 状态。 | 原站两个消费组和独立站 UEBA 已有的提交位点全部一致。独立站 Fusion 前后均有分区记录，均没有已提交位点。 |
| 5. 消息末端 | 对两站配置中的 `raw_events`、`alerts.raw`、`ueba.anomalies`、`alerts.fused` 分别执行 `kafka-get-offsets --bootstrap-server "$broker" --topic "$topic" --time -1`，逐分区与原始验前记录比较。 | 两站四个 Topic 的分区末端全部一致。共 18 项现场检查通过，整个脚本退出 0。 |

现场回执在 1.42 的 `$HOME/socai2-direct-check.jZ6syELt/retention.A1mZ9pBQ/`。续验期间没有重发告警、调用模型或重跑调查。遇到挂载顺序变化时的检查方法已补入[部署指南的版本升级章节](../../offline-deployment-steps.md#8-版本升级)。

[续验命令、状态与传输记录](commands-42-retention.zip)包含实际脚本、逐项 UTC 时间及退出码、准备机的比较样例和本批校验清单。归档 SHA-256 为 `4c74d78c82daf26ba8a0ea0749e74fd0a19bd62d22cf786b6dfea4607b67e693`。
