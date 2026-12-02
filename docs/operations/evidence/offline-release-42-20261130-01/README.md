# socai2 离线打包与 1.42 手动部署走查

日期为 2026-11-30，时间按北京时间记录。目标为 `linux/amd64`。现场走查使用 1.42 的原站点及 1.43 的模型。本记录区分实际执行步骤和等待执行的步骤。

**最新结果。** r2 在 1.42 的 13 个适用阶段均通过。已用原站点解释器导出检查状态，核对了配置、密码、消息位点及原案。另已交付 Linux x86-64 的 Python 3.11.17 离线镜像，在准备机禁网运行并读回了 r2 生成的隔离站点配置。[部署回执汇总](r2-receipt-review.json) · [Python 离线包和导入命令](#linux-x86-64-的-python-补充包)

## 准备机

| 步骤 | 实际命令或输入 | 结果 |
| --- | --- | --- |
| 1. 选择源码 | `git rev-parse main V1.1 origin/main` | 三项均为 `b1e625f52ca8ffc649ebca6d51604dc32bfbd333`。父项目基线为 `09d37aef4ae0a2cb860b42689fbc109c21b5b9ba`，其 `server` 引用与该提交一致。 |
| 2. 核对工具 | `docker context show`、`orbctl status`、`docker version`、`"$PY" --version`、`openspec validate complete-socai2-investigation-chain --strict --no-interactive` | OrbStack 正在运行。Docker 双端 29.4.0，Python 3.12.14，OpenSpec 通过。 |
| 3. 固定安装材料 | `git archive --format=tar -o "$RUN/packaging-inputs.tar" "$REV" deploy/offline deploy/database/fusion_dead_letter_coordinates.sql` | 从归档取打包器、Dockerfile、模板、SQL 和手册。由同版 `images-socai2.toml` 生成本批 profile，仅替换 `socai2.ref`、`socai2.repository`、`output_directory`。 |
| 4. 构建并导出 | `"$PY" -B -u "$RUN/pinned-input/deploy/offline/package_images.py" --config "$RUN/images-socai2.toml" --with-infrastructure` | 首次在沙箱内启动时，Buildx 写入 `~/.docker/buildx/activity` 被拒，首个镜像尚未构建。经宿主权限审批后以相同命令继续，日志分别保存在 `$RUN/package.log` 与 `$RUN/package-approved.log`。 |
| 5. 本机验包 | `"$PY" -B -u "$MEDIA/package_images.py" --verify "$MEDIA"` | 完整校验 75 项，重载归档，并用 `--pull never --network none` 逐一检查 11 个镜像入口，全部通过。日志为 `$RUN/verify.log`。 |
| 6. 核对固定来源 | `"$PY" -B "$RUN/audit_media.py" "$MEDIA" "$RUN/media-audit.json"` | 5 个自建镜像绑定本批提交，6 个第三方镜像绑定指定摘要。72 份随包文件与 Git 原件字节相同，含图库 schema、知识 profile、嵌入服务示例和本版手册。新装模板及内置 PG 已采用本版密码认证默认值。 |

本次命令中的 `REV` 为第 1 步的完整 socai2 提交，`PY` 为仓库下 `.local/conda-envs/socai2/bin/python`，`RUN` 为仓库下 `.local/offline-image-validation-20261130/b1e625f5-42-023923z`。`output_directory` 指向仓库下 `.local/offline-images-socai2`。介质含调查 HTTP、dispatcher、Fusion、LiteLLM、UEBA、4177，以及 PostgreSQL、Redis、ZooKeeper、Kafka 和 ClickHouse。

交付时复制整个 `20261130t024050888829z-amd64/` 目录。准备机的 `MEDIA` 为仓库下 `.local/offline-images-socai2/20261130t024050888829z-amd64`。`images.tar` 为 1,932,621,824 字节，SHA-256 为 `54f2e3ffc3e7c2fddc7bbced344fedd9a27ddb8d5ccfb52e5fa338a3929e8f93`。原 U4 为历史介质。本批已包含 U5/U6 的交付内容，现场使用手工步骤。

## 1.42 参数与步骤

现场按顺序核对 SSH、介质、原站点身份、存储和消息连接、应用配置、各服务及调用侧读回。已执行命令和返回状态在此逐步追加。现场参数从 `~/socai2-42-site/site.json` 取值。数据库和 Redis 密码、LiteLLM 两侧的密钥只记录字段和私密文件路径。

| 步骤 | 实际命令或参数 | 结果 |
| --- | --- | --- |
| 1. SSH 入口 | `ssh -S ~/.ssh/socai2-42.ctl -O check 192.168.1.42` | 首次退出 255，控制套接字不存在，暂停在上传前。负责人在终端重新连接后，复查返回 `Master running`。 |
| 2. 配置固定跳转 | 在 Mac 为 `socai2-42` 设置 `HostName 192.168.1.42`、`ProxyJump sting-win57`、专用 Ed25519 身份、`ControlMaster auto`、`ControlPersist 2h`。使用已认证的普通账号仅登记该公钥，限定当前跳板来源。 | 公钥从标准输入传到目标，私钥位于 Mac 的 `~/.ssh/id_ed25519_socai2_42`。跳板和目标均通过 `BatchMode=yes`、`-S none` 的全新连接检查。日常登录命令为 `ssh socai2-42`。 |
| 3. 核站点及空间 | 从新别名核 SSH 目标地址，通过原 `site.json` 取得项目，以 `docker ps -a --filter label=com.docker.compose.project=<项目>`、`docker inspect`、`docker volume ls`、`docker compose version` 核对原站点。 | 目标为 1.42。保留五项基础服务且全部健康，六个应用容器均不存在，原项目有八个卷。Docker 26.1.3，Compose 2.27.0。主目录可用 117 GiB，配置的模型上游为 1.43。现场回执在 `$SITE/receipts/manual-rehearsal-20261130t024050888829z-amd64/preflight.json`。 |
| 4. 准备上传 | `ssh socai2-42 'mkdir -m 700 "$HOME/socai2-delivery-20261130t024050888829z-amd64"'`。随后执行 `rsync -rt --stats --copy-dest=../socai2-delivery-20261129t103630298778z-amd64 -e 'ssh -o BatchMode=yes -o UpdateHostKeys=no' "$MEDIA/" socai2-42:socai2-delivery-20261130t024050888829z-amd64/`。 | 新目录创建成功。旧介质仅作传输的比对来源。传输日志为 `$RUN/upload.log`。 |
| 5. 核完整介质 | 在 1.42 进入新 `$MEDIA`，执行 `sha256sum -c SHA256SUMS`。 | rsync 退出 0，传输总文件字节数 1,933,854,041。目的机 75 项 SHA-256 全部通过。 |
| 6. 导入镜像 | `docker image load -i images.tar`。随后对清单的每个标签执行 `docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' <清单标签>`。 | Docker 加载成功，11 项镜像 ID 及 Linux/amd64 平台逐项匹配新清单。 |
| 7. 核原站点配置 | 用 `kept_dc config --quiet` 核原项目与原 Compose。用本站已有 Python 3.12.2 执行 `"$SITE_PYTHON" -B "$MEDIA/deployment/configure.py" --site "$SITE" --apply`。 | 站点已采用统一配置。工具返回 `Configuration is unchanged`。本轮沿用已存在的应用账号、密码及 SSL 设置。 |
| 8. 核 ClickHouse 连接文件 | `"$SITE_PYTHON" -B "$MEDIA/deployment/configure.py" --site "$SITE" --export-clickhouse-access`。 | 既有读写连接文件与站点凭据一致，两份均为 0600。导出前后核对主配置、采用基准与各派生文件，内容摘要一致。 |
| 9. 探测五项保留服务 | 通过原 Compose 的 `exec -T`，依次执行 PostgreSQL 的 `pg_isready`、Redis 两个逻辑库的 `PING`、ClickHouse Native 的 `SELECT 1`、ZooKeeper 的 `cub zk-ready localhost:2181 5`、Kafka 的 `kafka-broker-api-versions --bootstrap-server <本站broker>`。 | 五项均通过。各项原参数及实际命令保存在现场 `commands.log`。 |
| 10. 验应用侧 PostgreSQL 和 Redis | 在应用网络使用原身份运行 `psql -X -w -At`。查询 `current_database()`、`current_user` 和当前会话 SSL，分别以调查读、调查写及 UEBA 身份连接。再用 `redis-cli -h <主机> -p <端口> -n <所选库> PING` 分别走 Fusion 和 dispatcher 的连接。 | PG 三个身份均命中目标库，SSL 状态与本站配置一致。两个 Redis 逻辑库均返回 `PONG`。 |
| 11. 验应用侧 ClickHouse | 分别读取已有 `clickhouse-access/lake_reader.env` 和 `lake_writer.env`，以对应身份和 Native 端口执行 `SELECT currentDatabase(), currentUser()`。 | 两份文件均能登录对应数据库，返回身份与预期一致。本步执行只读查询。 |
| 12. 核 Kafka 接入 | 对四个现有 Topic 分别执行 `kafka-topics --bootstrap-server <broker> --describe --topic <Topic>`，对两个原消费组分别执行 `kafka-consumer-groups --bootstrap-server <broker> --describe --group <组>`。 | 四个 Topic 均可描述。两个组的原始位点快照已保存在现场，本次未投递或重置位点。 |
| 13. 启动前核镜像 | 按随包手册「保留基础服务时的启动前探测」使用 `kept_dc ps --all`，并按第 1 节执行 `kept_dc config --images`。把所选标签同本包 `manifest.json` 逐项比对。 | 两个 Compose 命令成功。11 项中选中新标签 0 项，其中应用为 0/6。比对程序按预期返回停止状态 3。第一个 `kept_dc up ... litellm` 尚未执行。 |

### 参数从哪里取

以下变量均在 1.42 上使用。完整参数表仅存于现场私密回执。手工查阅时不用输出含密码的 `site.json`、环境文件或完整 Compose 展开结果。

```sh
SITE="$HOME/socai2-42-site"
MEDIA="$HOME/socai2-delivery-20261130t024050888829z-amd64"
RECEIPTS="$SITE/receipts/manual-rehearsal-20261130t024050888829z-amd64"
SITE_PYTHON=$(cat "$RECEIPTS/site-python.path")
SITE_PROJECT=$("$SITE_PYTHON" -c 'import json,sys;print(json.load(open(sys.argv[1]))["project"])' "$SITE/site.json")
SITE_COMPOSE=$("$SITE_PYTHON" -c 'import json,sys;print(json.load(open(sys.argv[1]))["original_compose"])' "$RECEIPTS/preflight.json")
kept_dc() { docker compose -p "$SITE_PROJECT" --env-file "$SITE/compose.env" -f "$SITE_COMPOSE" "$@"; }
```

| 参数 | 实际采用方式 |
| --- | --- |
| PostgreSQL 主机、端口、SSL、调查库、UEBA 库及账号 | 取原 `connections.postgres`、`database`、`ueba_database` 和 `roles`。三个角色用 `credentials.database_roles` 中原有的对应密码。测试客户端通过环境接收口令。 |
| Redis 地址、端口、身份与逻辑库 | 取 `connections.redis`、`databases.fusion` 和 `databases.dispatcher`。`credentials.redis_password` 用于现有连接。 |
| ClickHouse Native 地址、端口、目标库及读写账号 | 由 `connections.clickhouse`、`lake_database` 和湖读写角色决定。供其他模块使用的两份角色文件仍在 `$SITE/clickhouse-access/`。 |
| 消息与模型 | Kafka 使用 `connections.kafka.transport/topics/groups` 的实际值。1.43 的上游、真实模型名、tokenizer、窗口及调查网关别名均已记录其配置。服务启动、模型路由读回与计量还未执行。 |

本批现场私密回执 `$RECEIPTS/` 中，`preflight.json` 记录原项目、Compose 路径和容器/卷，`parameters.private.json` 记录实际地址、库名、角色、镜像之外的站点参数及密码字段名，`commands.log` 记录各探测命令和实际非口令参数，`passed.log` 记录通过状态。另有 `sha256sum.log`、`docker-load.log`、两个消费组的原位点快照、`kept-compose-before-applications.txt`、`selected-images.txt` 和 `selected-image-comparison.json`。本轮没有设置或轮换任何数据库密码。

### 第一包的现场停止原因

加载镜像只将本包的标签放入 Docker。原 Compose 仍通过原站点 `compose.env` 选择旧标签。新旧清单进一步对照表明，调查 HTTP、dispatcher、Fusion、UEBA 和 4177 的镜像配置摘要都不同。LiteLLM 和五个基础镜像的来源内容相同，批次标签不同。

随包第 1 节说明已有站点更新沿用原镜像，第 3 节随后按原 Compose 启动应用。第 5 节的 `--upgrade-workbench-from` 只适用于其余十个镜像摘要一致的工作台单项升级。本包有四个工作台以外的应用摘要也已变化。当前手册缺少保留原库、原 Compose 和原密码时选择整套新应用镜像的步骤。现场已停在比对处，六个应用均未启动，镜像选择、数据库、消费组和业务记录均未作调整。

负责人随后确认将六个应用的版本切换、启动前的核对及逐项启动放在手册后续的「版本升级」章节。

## 第二次打包与新版手册走查

负责人确认六应用切换属于版本升级。新步骤位于随包手册最后的 [第 6 节「版本升级」](../../../../deploy/offline/standalone/README.md#6-版本升级)。本轮日期为 2026-11-30。表中准备机命令均在 socai2 仓库根目录执行，项目适用的 Python 为 `PY=.local/conda-envs/socai2/bin/python`。

| 参数 | 本轮实际取值 |
| --- | --- |
| `REV` | `b1e625f52ca8ffc649ebca6d51604dc32bfbd333`。对应准备机的 `main` 和 `origin/main` |
| `RUN` | `.local/offline-image-validation-20261130/b1e625f5-upgrade-031255z`（命令传绝对路径） |
| `MEDIA` | `.local/offline-images-socai2/20261130t031307142268z-amd64`（命令传绝对路径） |
| `PREVIOUS_MEDIA` | `.local/offline-images-socai2/20261130t024050888829z-amd64`。供隔离配置测试生成上一批的标签 |
| 1.42 原站点 | `~/socai2-42-site`，原项目信息及已验证参数见上表。此次复包后没有连接现场 |

| 顺序 | 实际命令或操作 | 结果 |
| --- | --- | --- |
| 1. 核基线及任务 | `git rev-parse main origin/main`、`openspec validate complete-socai2-investigation-chain --strict --no-interactive` | 两个 ref 指向同一提交，规格校验通过。 |
| 2. 冻结手册 | `git archive --format=tar -o "$RUN/packaging-inputs.tar" "$REV" deploy/offline deploy/database/fusion_dead_letter_coordinates.sql`。解包至 `$RUN/pinned-input`，以本轮随包 README 替换同路径文件，保存 `handbook.patch` 和 `release-inputs.json`。对章节内 12 个命令块和引用的模型探测块分别做 `bash -n`，解析内嵌 Python。 | 13 个命令块语法通过。冻结的随包手册 SHA-256 为 `3c3bf0a906df30e5071b70431f233ea24d42b97400c83454a8ba58a2dee1b011`。本次应用源码及打包器仍来自固定提交，手册单独记录来源。 |
| 3. 准备配置并出包 | 沿用首批固定源码及第三方摘要的 `images-socai2.toml`，执行 `"$PY" -B -u "$RUN/pinned-input/deploy/offline/package_images.py" --config "$RUN/images-socai2.toml" --with-infrastructure` | 退出 0，导出 11 个 linux/amd64 镜像。原交付目录保留。构建记录为 `$RUN/package.log`。 |
| 4. 验包及来源 | `"$PY" -B -u "$MEDIA/package_images.py" --verify "$MEDIA"`；`"$PY" -B "$RUN/audit_media.py" "$MEDIA" "$RUN/media-audit.json"` | 两项均退出 0。75 项校验通过。11 个镜像均完成禁网入口检查，5 个自建镜像绑定源码提交，6 个第三方镜像绑定指定摘要。71 份材料与固定 Git 版本一致，随包手册与本次冻结稿逐字节一致。 |
| 5. 本机试走 6.2 | `"$PY" -B "$RUN/prepare_rehearsal.py" "$MEDIA" "$RUN" "$PREVIOUS_MEDIA"`。使用旧包的 `configure.py --config "$RUN/isolated-config/input.json" --site "$RUN/isolated-config/site"` 建立隔离的站点配置；项目参数为 `handbook-upgrade-check`，模型、tokenizer 地址为测试占位值，仅写配置。 | 已生成旧镜像选择和原配置副本。读取新包中的六镜像选择代码块，第一项 LiteLLM 的 ID 比对退出 1。尚未写入任何一个新标签，未执行 `--apply`，隔离配置和当前采用的基准一致。 |
| 6. 只读定位 | `docker version --format '{{.Client.Version}} {{.Server.Version}}'`、`docker info --format '{{.Driver}} {{json .DriverStatus}}'`、对 LiteLLM 运行 `docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}'` 及 `--format '{{json .Descriptor}}'`。用 `"$PY" -B "$RUN/diagnose_local_digest.py" "$MEDIA" "$RUN"` 读回镜像归档及第 5 步的本机配置。 | Docker 双端为 29.4.0，OrbStack 使用 containerd 镜像存储。已核对 OCI manifest、其引用的配置及两者 SHA-256，私密批次保存 `digest-diagnosis.json`。 |
| 7. 现场续验 | 停在准备机。不执行上传、站点配置更新、服务启动、告警投递、建案或模型调用。 | 1.42 本轮实际执行部署命令 0 条。上批第 13 步仍是最后一次现场回执，六应用当时未启动，原库、密码、卷及 Kafka 消息在此次走查中均未动。 |

`images.tar` 为 1,932,621,824 字节，SHA-256 为 `254af0d957d2ed5eb3030a5e0679df2619ecb3841671b616ff0a6a739477c6af`。完整包保存在上述 `MEDIA` 目录；手工升级流程的验收停在 6.2。

### 本次停点：两种镜像摘要的比较

失败命令核对的标签为 `socai2-offline/litellm:20261130t031307142268z-amd64`。本机 `docker image inspect` 的 `.Id` 是 OCI manifest 摘要 `sha256:032817a17e58103834385125db8be1bdb20a5acb12c3cbf540b6705e1f6e2706`。包内 `manifest.json → images.litellm.config_digest` 是该 OCI manifest 引用的配置摘要 `sha256:2858d054494686e122537948b33a4073d3dffd8ec3202c63e9f046637a791eef`。两者各自的实际内容均与摘要匹配。6.2 的直接比较将正确的镜像判为不匹配。

上批的 1.42 使用 Docker 26.1.3，按配置摘要核过当时加载的 11 个镜像。本轮仅在准备机证实上述表现。建议修订 6.2 启动前和 6.4 启动后的核对，按本机实际返回的摘要类型验证所选平台、清单及配置的对应关系。续验应从该检查开始，沿用 1.42 的原项目、库、密码和消息。

## 第三次打包与 1.42 版本升级

本轮将第 6.2、6.3 和 6.4 节的启动前、启动后检查改为验证每个标签对应的镜像清单、配置摘要及平台。先对手册和源码单独记录版本，再用包内命令完成本机隔离走查，最后按同一份手册接续 1.42 的原现场回执。

| 参数 | 实际取值 |
| --- | --- |
| `REV`、`PY` | `b1e625f52ca8ffc649ebca6d51604dc32bfbd333`，准备机仓库下的 `.local/conda-envs/socai2/bin/python` |
| `RUN` | 准备机仓库下的 `.local/offline-image-validation-20261130/b1e625f5-digest-073803z`。命令使用绝对路径 |
| `MEDIA` / `LOCAL_MEDIA` | 准备机仓库下的 `.local/offline-images-socai2/20261130t073821731313z-amd64` |
| `PREVIOUS_MEDIA` | 准备机第一包 `.local/offline-images-socai2/20261130t024050888829z-amd64`，供隔离测试生成旧配置 |
| `TARGET`、`RELEASE` | `socai2-42`，`20261130t073821731313z-amd64`。现场新介质目录为 `~/socai2-delivery-20261130t073821731313z-amd64` |
| 原站点与回执 | `SITE=~/socai2-42-site`；上次现场停点为 `$SITE/receipts/manual-rehearsal-20261130t024050888829z-amd64`。本次命令及结果单独记录在 `$SITE/receipts/manual-upgrade-$RELEASE/` |

### 准备机实测

| 顺序 | 实际命令或输入 | 结果 |
| --- | --- | --- |
| 1. 核版本 | `git rev-parse main HEAD origin/main`、`docker context show`、`orbctl status`、`openspec validate complete-socai2-investigation-chain --strict --no-interactive` | 三个源码引用均为本批 `REV`，OrbStack 运行，规格检查通过。 |
| 2. 固定手册及构建来源 | `git archive --format=tar -o "$RUN/packaging-inputs.tar" "$REV" deploy/offline deploy/database/fusion_dead_letter_coordinates.sql`。解开归档，替换其中的 `deploy/offline/standalone/README.md`，保存 `handbook.patch`、`release-inputs.json`。对 12 个升级代码块及引用的模型探测块执行 `bash -n` 并解析内嵌 Python。 | 13 个命令块检查通过。冻结手册 SHA-256 为 `c88aaacfeef46f7abd303b941563735c07711b15a697d72a35316a5a72fc5503`。 |
| 3. 构建 | `"$PY" -B -u "$RUN/pinned-input/deploy/offline/package_images.py" --config "$RUN/images-socai2.toml" --with-infrastructure` | 退出 0。六项应用、五项基础服务均已导出为 linux/amd64；准备机日志为 `$RUN/package.log`。 |
| 4. 验包及校验来源 | `"$PY" -B -u "$MEDIA/package_images.py" --verify "$MEDIA"`、`"$PY" -B "$RUN/audit_media.py" "$MEDIA" "$RUN/media-audit.json"` | 75 项 SHA-256、11 个实际镜像禁网入口全通过。5 个自建镜像来自固定 main，6 个第三方镜像按既定摘要选取。71 份材料来自固定 Git 提交，随包手册与冻结稿逐字节一致。 |
| 5. 配置及启动前核对 | `"$PY" -B "$RUN/prepare_rehearsal.py" "$MEDIA" "$RUN" "$PREVIOUS_MEDIA"`。隔离配置使用 `handbook-upgrade-check` 项目和原包标签，执行新手册 6.2、原生 `configure.py --apply` 及原 Compose 配置渲染。 | 退出 0。Docker 29.4.0 的六个已加载标签都返回归档中的镜像清单 ID；归档配置 SHA-256 及平台逐一匹配，原五项基础标签、密码及其余主配置保持，派生文件中仅 `compose.env` 改变。 |
| 6. 实际容器启动后核对 | `"$PY" -B "$RUN/check_running_local.py" "$MEDIA" "$RUN"`。独立 Compose 项目以 `network_mode: none` 使用六个真实交付镜像，入口仅运行等待进程。逐项执行随包 `start_app`，从 `docker container inspect` 取实际创建标签、镜像 ID 和运行状态。 | 六个运行容器均返回对应的镜像清单 ID，六项通过；启动前错摘要、启动后错摘要、启动后错标签三项均被拒绝。本地检测容器已清理。命令及结果见 `$RUN/live-identity-probe/`。本步只验证升级检查；业务服务在目标机按原配置启动。 |

本批 `images.tar` 为 1,932,621,824 字节，SHA-256 为 `616f56748160606a2dad68b62c9c0639003753d84e70b15bd372b3e352d67221`。

### 1.42 续验的命令、参数和结果

本轮实际开始于准备机上传；1.42 于北京时间 16:00 后进入目标机步骤。手册命令按顺序取自上表的新版 `MEDIA/deployment/README.md`。为记录执行情况，外层 Bash 在每个步骤前后写 UTC 时间、命令原文和退出状态。SSH 只回传步骤是否通过及停止位置。数据库口令及应用密钥继续由现场的原站点文件供应。

| 步骤 | 实际命令和参数 | 结果 |
| --- | --- | --- |
| 上传 | 在准备机执行包内 6.1 的 `ssh "$TARGET" "mkdir -m 700 socai2-delivery-$RELEASE"` 及 `rsync -rt --stats -e 'ssh -o BatchMode=yes -o UpdateHostKeys=no' "$LOCAL_MEDIA/" "$TARGET:socai2-delivery-$RELEASE/"` | 两条成功。rsync 退出 0，总文件大小 1,933,875,815 字节；日志为 `$RUN/upload.log`。 |
| 01 原参数 | 使用 `ssh -o BatchMode=yes -o UpdateHostKeys=no -o ConnectTimeout=10 socai2-42 'bash -s' < "$RUN/run-shipped-42.bash"` 执行各步。`SITE="$HOME/socai2-42-site"`、`MEDIA="$HOME/socai2-delivery-$RELEASE"`，从原 `PREVIOUS_CHECKS/site-python.path` 取 `SITE_PYTHON`，沿用原单案的 `CASE_BATCH`。 | 站点参数已取得，沿用前次解释器。历史案的回执目录只作为后续步骤参数，本轮停点前未读案或发起执行。 |
| 02 目标机校验 | 进入新 `$MEDIA`，执行 `sha256sum -c SHA256SUMS`。 | 75/75 项通过。 |
| 03 目标机导入 | `docker image load -i images.tar` | 11 个本批标签全部导入。 |
| 04 原 Compose、容器及配置基准 | 取原 `site.json.project`，以 PG 容器的 `com.docker.compose.project.config_files` 标签取得 `SITE_COMPOSE`。`kept_dc` 为 `docker compose -p "$SITE_PROJECT" --env-file "$SITE/compose.env" -f "$SITE_COMPOSE"`。运行 `kept_dc config --quiet`，逐个 `kept_dc ps -q <服务>` 和 `docker inspect`，验五项健康、保存容器、启动时间及挂载。保存 `site.before.json` 及 `retained.sha256`。 | 使用与上次停点相同的 Compose。原 PostgreSQL、Redis、ClickHouse、ZooKeeper、Kafka 均健康。本步私密回执为 `$SITE/receipts/app-upgrade.yQPWchB8/`。 |
| 04 参数记录 | `docker version --format '{{.Server.Version}}'`、`docker compose version --short`，在目标机记录实际库、角色、端口、Topic、消费组、模型上游、tokenizer、网关别名、并发数及密码引用方式。 | Docker 26.1.3，Compose 2.27.0。推理和 tokenizer 配置都指向 1.43。实际参数在 `parameters.private.json`；本轮密码操作为复用原值。 |
| 05 选择六个镜像 | 执行 6.2 的 Python 命令块。对每个新标签检查 `images.tar/index.json`、镜像清单和配置的内容摘要及平台，再执行 `docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' <新标签>`。保存 `application-images.tsv` 后替换 `site.json` 的六项选择。 | Docker 26 返回的 ID 六项都是各自经核实的**配置摘要**，平台均为 linux/amd64。已保存六组原标签、新标签、清单摘要和配置摘要。 |
| 06 应用选择 | `"$SITE_PYTHON" -B "$MEDIA/deployment/configure.py" --site "$SITE" --apply` | 退出 0。六个应用的新标签已写入原站点，`site.json`、已应用的配置基准及 `compose.env` 采用新选择。 |
| 07 启动前复核 | `kept_dc config --format json` 核六个新应用与五个原基础镜像。执行 `configure.py --site "$SITE" --export-clickhouse-access`、`stat -c %a`、`cmp "$UPGRADE/infra.before" "$UPGRADE/infra.prestart"` 及 `sha256sum --quiet -c "$UPGRADE/retained.sha256"`。 | 六个新标签、五个原标签均匹配。五个原容器、启动时间及挂载一致。主配置仅六个标签改变，原密码一致；另按上次现场回执核对 28 份应保留文件，摘要全部一致。读写连接文件仍为 `$SITE/clickhouse-access/lake_reader.env` 和 `lake_writer.env`，均为 0600。 |
| 08 探测 1.43 上游 | 6.4 的 `kept_dc run --rm --no-deps -T --pull never --entrypoint python litellm -`，预期用原网关环境读取上游 `/models`。 | Compose 2.27.0 在 `run` 的参数解析阶段返回 `unknown flag: --pull`，退出 **16**。探测容器未执行，未发出上游 HTTP 请求，也未执行后续的 `start_app litellm`。当场停止。 |
| 停止后核原因与状态 | 只读本批 `commands-and-results.log`、`stages.log` 和现场保存的配置摘要，再按 6.1 的诊断说明执行一次 `kept_dc ps --all`。 | 五个基础服务均健康，六个应用均未启动。没有替换命令或重试。SSH 本轮执行的最终退出码为 16。 |

本次已将 1.42 指向新镜像。该站点的**启动前**身份检查已实测通过，**启动后**的身份检查仅有本机 Docker 29 隔离实测。1.42 尚未核上游模型可达性、网关别名及计量，也未启动消费者或 dispatcher。原库与消息卷均沿用，本轮无告警投递、消费组重置、建案或调查调用。第 12 步的原位点比较、第 18 步的原告警至 Case 读回均未执行。

本机保留 `$RUN/run-shipped-42.bash`（执行原文 SHA-256 为 `06b9c8ef4aba5b6a43ce9b750cccf3391be29519f99065a218890ef8bfc34d22`）、`target-stages.log`、`stop-review.jsonl`。现场 `$SITE/receipts/manual-upgrade-$RELEASE/` 内的 `commands-and-results.log`、`stages.log`、`parameters.private.json`、`parameter-paths.private` 以及 `stop-status-command.log`、`stop-ps.txt` 记录了实参及停时状态。下一处需处理 6.4 一次性探测命令在 Compose 2.27.0 下的离线运行方式。

## 手册修订 r1 与第 08 步续验

准备机完整交付目录为 `.local/offline-images-socai2/20261130t073821731313z-amd64-manual-r1/`。镜像批次仍为 `20261130t073821731313z-amd64`，源码为 `b1e625f52ca8ffc649ebca6d51604dc32bfbd333`。本批准备机记录 `RUN` 为仓库下 `.local/offline-image-validation-20261130/b1e625f5-resume08-082518z`，`PY` 为 `.local/conda-envs/socai2/bin/python`。以下命令中批次及文件变量均传绝对路径。

| 步骤 | 实际命令或参数 | 结果 |
| --- | --- | --- |
| 1. 核既有设置 | 查本地既有安装包 `deployment/compose.yaml`，核 `x-local.pull_policy` 及 LiteLLM、dispatcher 的服务继承关系。运行 `openspec validate complete-socai2-investigation-chain --strict --no-interactive`。 | 八份历史安装 Compose 均声明 `pull_policy: never`，规格校验通过。修订只需核最终服务配置，并使用 2.27 支持的 `run --rm --no-deps -T --entrypoint`。 |
| 2. 准备同版 CLI | 在准备机的私密批次目录从 Docker 官方版本获取 `docker-compose-darwin-aarch64` 及其 `.sha256`。沙箱内首次连接退出 35；经网络权限审批重新获取成功。运行 `shasum -a 256 -c docker-compose-darwin-aarch64.sha256`，再执行二进制的 `version --short`、`run --help`。 | SHA-256 为 `83c6527089f438599f82e9ea97f60af206d241159df8c12a408f4a459d9ddae3`，版本 2.27.0。这个版本的 `run` 提供本次使用的四项参数。CLI 只用于准备机验证。[Docker 官方版本](https://github.com/docker/compose/releases/tag/v2.27.0) |
| 3. 生成完整手册修订包 | `"$PY" -B "$RUN/repack_handbook.py" "$OLD_MEDIA" "$LOCAL_MEDIA" "$RUN"`。从上批已验整包复制到临时目录，替换手册和对应 SHA-256，比较所有文件后交付。 | 76 个文件中的 74 个与第三包逐字节一致；发生变化的两个文件为 `deployment/README.md` 与 `SHA256SUMS`。修订手册 SHA-256 为 `1e290cfb80f5d39c68342d577005fb48718eb9b355dd05ca19eb457d2552395c`。镜像归档仍为 1,932,621,824 字节，SHA-256 为 `616f56748160606a2dad68b62c9c0639003753d84e70b15bd372b3e352d67221`。 |
| 4. 再验完整包 | `"$PY" -B -u "$LOCAL_MEDIA/package_images.py" --verify "$LOCAL_MEDIA"`。手册修订同时对第 6 章及其引用的 13 个命令块做 Bash 语法检查。 | 75 项文件校验和 11 个镜像禁网入口全部通过。 |
| 5. 用 2.27.0 实走 | `"$PY" -B "$RUN/test_compose227.py" "$LOCAL_MEDIA" "$RUN" "$PREVIOUS_RUN"`。在隔离 Docker 网络使用原 Compose 和交付的两个实际镜像，从随包手册执行第 08、09、10 步。上游模型清单和 tokenizer 在本机用测试服务提供。另把测试项目的 LiteLLM 拉取策略改为 `missing`，单独运行启动前探测检查。 | Docker 29.4.0 上的官方 Compose 2.27.0 能读取上游清单、启动实际 LiteLLM，并从 dispatcher 镜像校验调查别名及计量窗口。错误策略在创建探针前被拒绝。隔离项目已清理。结果在 `$RUN/compose-227-local/result.json`。 |
| 6. 上传新目录 | `LOCAL_MEDIA=<修订包> PREVIOUS_RELEASE=20261130t073821731313z-amd64 TARGET=socai2-42 /bin/bash -ev "$RUN/upload-shipped.sh"`。按 6.1 执行 `ssh "$TARGET" "mkdir -m 700 socai2-delivery-$RELEASE"`、`rsync -rtc --stats --copy-dest=../socai2-delivery-$PREVIOUS_RELEASE -e 'ssh -o BatchMode=yes -o UpdateHostKeys=no' "$LOCAL_MEDIA/" "$TARGET:socai2-delivery-$RELEASE/"`。 | 退出 0，1.42 新目录完整大小 1,933,878,458 字节。实际传输两个变更文件，复用现场相同镜像归档。 |

### 1.42 第 08 步至 Kafka 停点

在准备机执行 `ssh -o BatchMode=yes -o UpdateHostKeys=no -o ConnectTimeout=10 socai2-42 'bash -s' < "$RUN/run-shipped-42.bash"`。执行原文 SHA-256 为 `c9956a4f2df7b6ada0d6e68e3b53fb980b14c8914e64cd616bdedebdfc74c468`。目标机的 `SITE` 为 `~/socai2-42-site`，`MEDIA` 为 `~/socai2-delivery-20261130t073821731313z-amd64-manual-r1`。本轮 `RESUME_AUDIT` 指向第三包 `$SITE/receipts/manual-upgrade-20261130t073821731313z-amd64`。原库、角色、端口、Topic、两个原组、模型和网关配置信息沿用第三包的现场参数。

| 现场步骤 | 实际命令或参数 | 结果 |
| --- | --- | --- |
| 01、02 参数及介质 | 按包内 6.1 设置 `SITE_PYTHON`、`PREVIOUS_CHECKS`、`CASE_BATCH`、`RESUME_AUDIT`；在新 `$MEDIA` 执行 `sha256sum -c SHA256SUMS`。 | 75 项全通过。使用已有的 11 个镜像。 |
| 04 恢复上次基准 | 从原 PostgreSQL 容器标签确认原 Compose，`kept_dc config --quiet`。核前一批的最后成功步骤与退出位置，分别 `cmp` 两包的 `manifest.json` 和 `images.tar`，以 `kept_dc ps --all --quiet` 核六个应用均未启动。将此前的镜像表、配置和依赖基准保存至本批私密回执。 | 两包清单及镜像归档逐字节相同。继续使用原 Compose 和 Python，并保留前一批回执原件。本轮 `UPGRADE=$SITE/receipts/app-upgrade.QPSoJBUL`。 |
| 07 生效配置与保留检查 | `kept_dc config --format json`、六次 `docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' <标签>`，核原五个基础镜像和生效主配置。用 `stat -c %a`、`sha256sum --quiet -c "$UPGRADE/retained.sha256"` 及 `cmp "$UPGRADE/infra.before" "$UPGRADE/infra.prestart"` 核回读。 | 六个标签仍为第三包已选值，五个基础容器、启动时间与挂载一致。另与最初停点的 28 份保留文件比对，摘要全同。主配置、Compose 环境、应用基准和数据库凭据在本轮前后字节一致；ClickHouse 原读写连接文件均为 0600。 |
| 07 记实际参数 | 核 `docker version --format '{{.Server.Version}}'`、`docker compose version --short`，按 `site.json.model` 和 `connections.llm_gateway` 对照原私密参数记录。 | 现场 Docker 26.1.3、Compose 2.27.0，原上游和 tokenizer 均为 1.43，网关地址与别名沿用。 |
| 08 上游模型 | `kept_dc config --format json` 核两个服务的 `pull_policy: never` 及选定标签。执行 `kept_dc run --rm --no-deps -T --entrypoint python litellm -`，用原网关环境请求 1.43 的 `/models`，查配置的真实模型名。 | 退出 0。上游清单包含配置的模型名。前一批的参数解析阻断已解除。 |
| 09 LiteLLM | `start_app litellm`，实际为 `kept_dc up -d --no-deps --no-build --pull never --wait --wait-timeout 240 litellm`，再读 `docker container inspect`。 | 常驻网关已启动、健康。运行容器标签和返回的配置摘要匹配第 07 步回执。 |
| 10 调查侧别名及计量 | `dc run --rm --no-deps -T --entrypoint python dispatcher -`。使用原调查策略和网关认证，读取 `GET /v1/models`；向同模型 tokenizer 发送手册中的中性 `hello`。 | 调查别名、协议、Schema profile 一致，网关列出别名；计量返回有效 token 数，窗口与站点策略一致。此步只创建临时探针，未启动常驻 dispatcher。 |
| 11 调查 HTTP | `start_app investigation-http`，随后从原绑定地址和端口读取 `GET /readyz` 与 `GET /api/v1/socai2/alerts?limit=1`。 | 新版调查 HTTP 健康，运行标签和配置摘要匹配，两项请求成功。 |
| 12 原消费组和积压 | `queue_state before` 使用 `kept_dc exec -T kafka kafka-consumer-groups --bootstrap-server "$broker" --describe --group <原组>` 查两组，再以 `kafka-get-offsets --bootstrap-server "$broker" --topic <原Topic> --time -1` 查四个 Topic 的末端。数值型提交位置和原输出保存在 `$UPGRADE/before-*`。 | 两组快照和四份非空末端快照已写。现场执行日志随后直接出现 `EXIT 12-original-queue-and-lag 0`，无第 12 步 `PASS`，也没有进入第 13 步。按约定停在此处。 |
| 停时查因 | 只读现场日志、缓存的前后两批位点快照及各配置摘要，再执行手册允许的 `kept_dc ps --all`。 | 实际仍为五项基础服务、LiteLLM、调查 HTTP 共七项健康。现场日志没有读到 `queue_state before` 后的比对循环，原比较文件未生成，且无 ERR 回执。离线比对已写的快照，两组原有数值提交点和相应末端都与前次一致，本次记录的非空输入分区均已提交到末端。此项为停止后的只读核查，正式第 12 步仍缺完成回执。 |

**提前退出原因。** 我通过 `ssh … 'bash -s' < 执行脚本` 投入整份脚本，Bash 与 `docker compose exec -T` 共用标准输入。`-T` 关闭伪终端，Compose 客户端仍能读取标准输入，因而读走后续脚本文本。Bash 在已完成的查询函数后读到文件末尾，退出码为 0。在准备机用同版 Compose 2.27.0 和单个无网络隔离容器实证，容器内命令本身不读标准输入：管道交给 `bash -s` 时后续标记消失，Bash 仍退出 0；从文件执行同一脚本时后续标记完整。命令为 `"$PY" -B "$RUN/diagnose_stdin_locally.py" "$RUN" "$LOCAL_MEDIA"`，结果在 `$RUN/stdin-diagnosis/result.json`。

现场执行原文、实参、UTC 时间及状态保存在 `$SITE/receipts/manual-upgrade-20261130t073821731313z-amd64-manual-r1/` 下的 `commands-and-results.log`、`parameters.private.json`、`stages.log` 和 `stop-ps.txt`。两份角色连接文件仍位于 `$SITE/clickhouse-access/`。准备机 `$RUN/checkpoint12-review.jsonl` 保存脱离业务正文和凭据的核查结果。本轮未投递告警、重置位点、启动四个后续应用或读取原 Case。下一处需处理 SSH 输入与命令输入共用的问题，并把阶段通过标记用于判断执行完整性。

## 手册修订 r2 与第 12 步续验

`RUN` 为 `.local/offline-image-validation-20261130/b1e625f5-resume12-102929z`，`LOCAL_MEDIA` 为 `.local/offline-images-socai2/20261130t073821731313z-amd64-manual-r2`。下表的路径变量均传绝对路径。仍使用固定 main `b1e625f52ca8ffc649ebca6d51604dc32bfbd333`。

| 准备机步骤 | 实际命令和参数 | 结果 |
| --- | --- | --- |
| 明确续验范围 | `openspec validate complete-socai2-investigation-chain --strict --no-interactive`。 | 通过。r1 的第 11 步为上一个完整步骤。 |
| 实走第 12 步 | `"$PY" -B "$RUN/check_kafka_step.py" "$REPO" "$RUN" "$R1_RUN" "$R1_MEDIA"`。使用 Docker 29.4.0、原 SHA-256 已核的 Compose 2.27.0、随包 Kafka 和 ZooKeeper 创建无宿主端口的隔离网络。在四个空 Topic 和两个独立组建立起始位置，通过 `/bin/bash queue-step.bash </dev/null` 执行随包查询及比较。 | 两组原始记录和四个 Topic 末端比对通过，产生 `PASS 12-original-queue-and-lag`。两个提前结束的隔离命令文件（提前以 0 退出、缺中间步骤但有末步通过）均返回 65。测试期间业务消息数为 0，仅清理本批隔离项目。回执在 `$RUN/local-kafka/result.json`。 |
| 重出整包 | `"$PY" -B "$RUN/repack_handbook.py" "$R1_MEDIA" "$LOCAL_MEDIA" "$RUN"`。逐文件比较 r1，验证升级章节及其引用代码块的语法。 | 76 个文件，只更新 `deployment/README.md` 和 `SHA256SUMS`。手册 SHA-256 为 `b18814a4209b3be26dc0460e7d1fde065be7ce6962bf0d32e63e0e79559baec2`。镜像归档仍为 1,932,621,824 字节，SHA-256 为 `616f56748160606a2dad68b62c9c0639003753d84e70b15bd372b3e352d67221`。 |
| 生成执行文件 | `RUN="$RUN" LOCAL_MEDIA="$LOCAL_MEDIA" /bin/bash "$RUN/extract-steps.sh"`，再核 `/bin/bash -n "$RUN/steps.bash"`。 | 随包命令文件 SHA-256 为 `8d22d2563ea138fb741181db75a7ada9e714eefd8af7c922db71f23add933ba9`。与本机实测文件逐行比对，仅多一条在配置核对成功后复制原参数回执的命令。Kafka 比较、输入隔离、逐步记录和退出判断完全一致。 |
| 验整包及上传 | `"$PY" -B -u "$LOCAL_MEDIA/package_images.py" --verify "$LOCAL_MEDIA"`。按 6.1 运行 `LOCAL_MEDIA="$LOCAL_MEDIA" PREVIOUS_RELEASE=20261130t073821731313z-amd64-manual-r1 TARGET=socai2-42 /bin/bash -ev "$RUN/upload-shipped.sh"`。 | 本机校验 75 项、11 个禁网镜像入口均通过。1.42 新交付目录完整文件大小 1,933,886,791 字节，rsync 传输两个变更文件、89,446 字节。 |

### 1.42 从第 12 步继续

命令入口为随包 6.6，准备机实际执行 `RUN="$RUN" LOCAL_MEDIA="$LOCAL_MEDIA" /bin/bash -ev "$RUN/run-on-target.sh"`。它用 `ssh -n` 创建本站新回执目录，用 `rsync -t` 上传 `steps.bash`，在 1.42 比对 SHA-256、检查 Bash 语法，再执行下面的命令。业务参数保存在原 `site.json` 和该批私密参数回执，密码沿用原文件。

```bash
/bin/bash steps.bash 20261130t073821731313z-amd64-manual-r2 socai2-42-site \
  manual-rehearsal-20261130t024050888829z-amd64 upgrade-20261129t064449294016z-amd64 \
  manual-upgrade-20261130t073821731313z-amd64-manual-r1 </dev/null
```

| 步骤 | 现场执行的命令和参数 | 结果 |
| --- | --- | --- |
| 01、02 原参数和新介质 | 从原 `site-python.path` 读取 Python 3.12.2，在新目录 `sha256sum -c SHA256SUMS`。 | 参数及 75 项文件均通过，复用已加载镜像。 |
| 04 恢复基准 | 从原 PostgreSQL 容器的 Compose 标签找原项目和原文件，执行 `kept_dc config --quiet`。核 r1 最后完成的第 11 步、四项后续应用停态、`cmp` 两批的 `manifest.json` 和 `images.tar`，复制原升级基准到新回执。 | 原项目、Compose、解释器和完整镜像归档匹配。在新的回执目录继续。 |
| 07 生效配置和密码 | `kept_dc config --format json`、`docker image inspect`、`infra_state` 和 `sha256sum --quiet -c "$UPGRADE/retained.sha256"`。另外核 `site.json`、`compose.env`、`receipts/applied-site.json`、`db-credentials.json` 与 r1 的摘要。 | 六个应用标签及各自的配置/清单摘要、五个基础服务、其余站点参数及密码均通过。ClickHouse 两份读写连接文件权限均为 0600。原 1.43 模型及计量参数保存在 `$UPGRADE/parameters.private.json`。 |
| 11 复核已运行服务 | 对 LiteLLM、调查 HTTP 分别调用 `check_running_image`，用 `docker inspect` 保存容器 ID 与启动时间。 | 两个容器均健康，镜像身份匹配，继续使用原容器。1.43 模型清单、调查别名、计量和 HTTP 端点沿用 r1 已有通过记录。 |
| 12 原位点与积压 | `queue_state before`。`kept_dc exec -T kafka kafka-consumer-groups --bootstrap-server "$broker" --describe --group "$group" </dev/null` 读取两个组，`kafka-get-offsets --bootstrap-server "$broker" --topic "$topic" --time -1 </dev/null` 读取四个 Topic。`cmp` r1 全部六份快照，再对照最初的组记录及各订阅分区的末端。 | 两组原数值位点、四个 Topic 末端均与停点一致，非空原输入分区均已提交到末端。实际写出 `PASS 12-original-queue-and-lag`。 |
| 13、14 逐个接入消费者 | 依次 `start_app ueba`、`check_member ueba`、`start_app fusion`、`check_member fusion`。启动命令为 `kept_dc up -d --no-deps --no-build --pull never --wait --wait-timeout 240 <服务>`。各自验证容器镜像，再用原组执行 `kafka-consumer-groups --describe --group "$group" --members --verbose </dev/null`。 | UEBA、Fusion 逐项就绪，两个原组均取得输入分区，两步分别通过。 |
| 15、16 调度 | `kept_dc exec -T postgres … psql …` 从 `site.json.database` 和 `tenant_id` 取原库及租户，查询 `socai2.analysis_tasks` 中 `accepted/waiting/running` 是否为空。通过后 `start_app dispatcher`。 | 原租户无待接管任务，dispatcher 以本批镜像运行。它的 Compose 服务以进程运行状态验收。 |
| 17 工作台 | `start_app workbench`，随后 `curl --noproxy '*' -fsS -o /dev/null "$VIEWER/viewer/"`。 | 4177 健康，容器镜像匹配，工作台可读。 |
| 18 原告警、事件和 Case | 从指定原单案批次确定唯一 `case_id`。分别在调查 HTTP 与 4177 读取 `GET /api/v1/socai2/cases/{case_id}` 和 `GET /api/v1/socai2/cases/{case_id}/investigations?limit=100`。 | 两端的原案、成员告警、关联事件及调查记录一致，覆盖告警、事件、Case 三类主体。回执含各 Run 的身份、执行态和交付态，保存在现场 `$UPGRADE/original-chain-readback.private.json`。全程沿原记录读取。 |
| 19 保留状态 | `infra_state` 与原基准比对，复核保留文件摘要及两个已运行应用的 ID、启动时间。`queue_state after` 再查原组与各分区，最后 `kept_dc ps --all`。 | 五个基础容器、镜像、启动时间、挂载及密码文件保持一致。LiteLLM 和调查 HTTP 均未重启。四个 Topic 末端和两组原数值提交位置均保留。13 个应执行阶段按序通过，最后两行为 `PASS 19-verify-preserved-state`、`EXIT 19-verify-preserved-state 0`。 |

`SITE=~/socai2-42-site`。现场 `$SITE/receipts/manual-upgrade-20261130t073821731313z-amd64-manual-r2/` 保存 `steps.bash`、逐步命令与结果 `commands-and-results.log`、带 UTC 时间的 `stages.log`。其中 `upgrade-directory.path` 指向本轮的配置、位点、容器及原案对照回执。原数据库凭据保存在站点 `db-credentials.json`，其他模块可取 `$SITE/clickhouse-access/lake_reader.env` 或 `lake_writer.env`。

**部署结束后的汇总停点。** 手册全部通过后，准备机发起一次 `ssh … socai2-42 'python3 - <r2批次> <命令文件SHA-256>' < "$RUN/read_receipts.py"`，希望将私密回执在现场整理成检查状态。该命令误选了系统 `python3`，在构造上批目录名时对 `str.removesuffix` 抛出 `AttributeError`，退出 1。脚本在打开回执前就已退出，未生成这份额外 JSON。至此停止现场操作，未重试汇总。上表依据手册自身写出的逐步通过记录，准备机保存的对应输出为 `$RUN/target-stages.log`。本轮未重投告警、重置位点、重建案件或重跑模型。

### 从已保存的回执导出 JSON

负责人要求继续后，准备机于 19:08（北京时间）完成导出。`RUN` 仍为上面 r2 的准备机批次，`OUT="$RUN/receipt-export-20261130-qfA6nyUn"`。下列远端命令经 `ssh -o BatchMode=yes -o UpdateHostKeys=no -o ConnectTimeout=10 socai2-42` 执行，标准输入为原 `$RUN/read_receipts.py`，标准输出保存为 `$OUT/readback-checks.json`，权限为 0600。

```sh
set -eu
PREVIOUS_CHECKS="$HOME/socai2-42-site/receipts/manual-rehearsal-20261130t024050888829z-amd64"
SITE_PYTHON=$(cat "$PREVIOUS_CHECKS/site-python.path")
exec "$SITE_PYTHON" -B - 20261130t073821731313z-amd64-manual-r2 \
  8d22d2563ea138fb741181db75a7ada9e714eefd8af7c922db71f23add933ba9
```

| 检查 | 回执结果 |
| --- | --- |
| 导出与阶段 | SSH 退出 0，标准错误为空。现场 13 对 `START/PASS` 与准备机原记录逐项一致，末项 `EXIT 19-verify-preserved-state 0`。75 项文件校验及六项运行镜像的身份核对通过。 |
| 保留状态 | 原站点、项目、Compose、解释器一致。原凭据和配置、28 份保留文件、两份 ClickHouse 连接文件权限、五个基础服务、两个已启动应用均通过。融合和 UEBA 的原提交位置及四个 Topic 末端保留。1.43 模型及计量配置匹配。 |
| 原案 | 调查 HTTP 与 4177 的原案、告警、事件、三类调查记录一致。告警和事件有已完成、完整交付的 Run。Case Run 的执行状态为 `completed`，交付为 `partial`，原报告的结论状态为 `uncertain`。 |

原导出程序把 `uncertain` 与 Run 的执行状态作比较，还尝试在 `terminal-chain-summary.json` 查找主体及 Run 的 UUID。为查明这些未匹配项，用同一站点 Python 以 `-B -` 执行 `$OUT/explain_receipt_fields.py`，只读 r2 第 18 步及原案已经保存的回执。历史终态摘要不含 UUID。选定原案的其他回执能对应三类主体及 Case 的 Run ID，其中未找到告警和事件两个 Run ID 的独立历史对照。两端 Run 列表的逐项一致性已由第 18 步核实。原始导出的 SHA-256 为 `bebc87cb63f50b75ca5c7d586133eb7906206d80279b0936778a11ed91f13769`，原输出和字段查因结果分开保留。[按检查项整理的 JSON](r2-receipt-review.json)

## Linux x86-64 的 Python 补充包

准备机交付目录为 `.local/offline-images-socai2/python-3.11.17-linux-amd64/`，含镜像、`SHA256SUMS` 和 `README.md`。与 r2 一起拷到目标机。在补充包目录运行以下命令即可验介质、离线导入并核对 Python。

```sh
set -eu
sha256sum -c SHA256SUMS
docker image load -i python-3.11.17-linux-amd64.tar.gz
docker run --rm --pull never --network none --platform linux/amd64 \
  socai2-offline/python:3.11.17-amd64 python -B -c 'import platform; print(platform.python_version(), platform.machine())'
```

| 准备机步骤 | 实际命令或参数 | 结果 |
| --- | --- | --- |
| 固定来源 | 核本地官方缓存 `python@sha256:e88e9763f943ec1834f992a4b51e0f24500486803e8bc534e5767af9ea65f6ce`。只为补充包创建标签 `socai2-offline/python:3.11.17-amd64`。 | 核准 Python 3.11.17，平台 `linux/amd64`。 |
| 导出和核归档 | `docker image save --platform linux/amd64 "$PY_IMAGE" \| gzip -n -6`。核 OCI 镜像清单、配置和四层镜像内容，并检查 `manifest.json` 的标签和层引用。 | 压缩包 45,669,941 字节，SHA-256 为 `bd3b5c20a22af0d0d5352fc360615bff45473f13e3114a1fbf3e9068bccb7f99`。`e5290282…` 是平台镜像清单摘要；该清单引用的配置摘要为 `541096ae…`。完整值见补充包说明。 |
| 导入并执行 | 在准备机 OrbStack 上用 `docker image load -i` 导入压缩包，再用 `--platform linux/amd64 --pull never --network none --read-only` 启动临时容器。 | 实际输出 `3.11.17 x86_64`，标准库 `tomllib` 及 `str.removesuffix` 可用。 |
| 验证配置工具 | 只读挂载原 r2 介质，按宿主 UID/GID 挂载隔离站点的专用父目录。用容器内 Python 依次执行 `configure.py --config … --site …`、`--apply --site …`、`--export-clickhouse-access --site …`。 | 生成新站点；零修改 apply 保留凭据；成功导出两份权限为 0600 的角色连接文件。 |
| 读回 | 初次附加检查从 `site.json.runtime` 读取 `SITE_DIR` 得到 `KeyError`。依据 `site_render.py`，该字段由渲染器写入 `compose.env`。随后以只读挂载、用随包 `site_config.read_env` 读取已有文件。 | 实际路径、站点所有者、当前与已应用配置、数据库及角色连接文件权限均通过。配置生成只执行了一次。 |

准备机命令和结果在 `.local/offline-image-validation-20261130/python-amd64-111242z/`。补充包覆盖 Python 标准库及上述配置工作。r2 的空库初始化和升级章的镜像核对由能调用宿主 Docker/Compose 的 Python 3.11+ 执行。本次对 1.42 的访问仅读已有回执及文件，Python 镜像在准备机验收，留给现场手动导入。

### 手动部署用的 Python 交付文件

与 r2 业务包一同带走 `.local/offline-images-socai2/socai2-python-3.11.17-linux-amd64-offline.tar`。外层 tar 为 45,762,560 字节，SHA-256 为 `f5236a20c4a2bd149ac2fcac52167474773393876cb9498e5c17c98b81d58852`。解包后有 Python 镜像、两份手册及 `SHA256SUMS`。从补充包 `README.md` 开始，在 `$MEDIA` 指定的原 r2 目录使用业务镜像和配置工具。[现场操作说明](../../offline-python-amd64.md)

| 准备机操作 | 命令及实际参数 | 结果 |
| --- | --- | --- |
| 组包 | 在仓库根目录设置 `PROOF=.local/offline-image-validation-20261130/python-handbook-01`，运行 `.local/conda-envs/socai2/bin/python -B "$PROOF/prepare.py"`。输入为已验的 Python 镜像、`docs/operations/offline-python-amd64.md` 和 `deploy/offline/standalone/README.md`。 | 外层仅有四个常规文件，Python 归档与上批一致。手册改用了实际交付的命令，第 6 章全部内容与 r2 原手册逐字节一致。 |
| 核原业务包 | 在 `20261130t073821731313z-amd64-manual-r2` 目录执行 `sha256sum -c SHA256SUMS`。 | 75 项通过。 |
| 从空目录解包、导入 | 在仓库根执行 `.local/conda-envs/socai2/bin/python -B "$PROOF/verify_handbook.py"`。它把包内六段 shell 命令写入 `commands.sh`，以 `/bin/sh` 执行。`MEDIA` 指向原 r2 包，`SITE_PARENT` 指向本批隔离的 `sites` 目录，输入为 r2 公开配置模板。 | 准备机 Docker 29.4.0、Compose 5.1.2。`tar -xf` 后三项 SHA 校验通过，`docker image load -i` 成功，禁网只读容器实报 `3.11.17 x86_64`。容器内核实无 Docker 命令、Compose 命令及 Docker socket。 |
| 验配置及保存 | 按手册执行 `configure.py --config`、宿主 `docker compose … config --quiet`、`configure.py --apply` 和 `--export-clickhouse-access`。只读挂载站点，沿用前批 `read-config.py` 核实际文件。 | Compose 解析成功，零变更应用前后凭据摘要相同。站点路径、所有者和已应用配置通过核对，数据库凭据及 ClickHouse 两份连接文件均为 0600。完整操作退出 0。 |
| 交付 | 从 `$PROOF` 复制已验 tar 至 `.local/offline-images-socai2/`，用 `cmp` 和 `shasum -a 256` 检查交付文件。 | 两份 tar 完全一致，外层摘要见本节首段。 |

实际命令和结果保存在 `$PROOF/commands.sh`、`operator.log`、`r2-media.log` 和 `media-review.json`。本轮在准备机验证手动导入与配置，1.42 的业务验收沿用前文第 19 步的现场回执。

### 宿主没有 Python 时单独核对 r2 升级镜像

r2 原章第 05、07 步将 Docker 查询作为 Python 子进程。读镜像身份可分开执行。准备机用已交付的纯 Python 镜像只读核同一标签的 OCI 清单和配置，现场由宿主 Docker 查询真实 ID，由禁网 Python 容器核有效 Compose 配置。[可执行的镜像核对步骤](r2-upgrade-image-check.md) · [本批六个标签和摘要](r2-app-images.tsv)

| 步骤 | 命令与参数 | 已取得的结果 |
| --- | --- | --- |
| 读取介质 | `PROOF=.local/offline-image-validation-20261130/host-docker-image-check-01`。以 `/bin/bash "$PROOF/read_ids.sh" "$MEDIA" "$PROOF_ABS"` 执行。`MEDIA` 为 r2 原包绝对路径，`PROOF_ABS` 为本批回执绝对路径。镜像 `socai2-offline/python:3.11.17-amd64` 只读挂载 r2，使用 `--network none`，逐项检查 OCI 描述符的长度、内容 SHA-256、清单到配置的引用以及 `linux/amd64`。 | 6 个标签各自唯一，均对应 `manifest.json` 里的配置摘要。公开表 SHA-256 为 `fac391ff9409d38911831c39e5f7ba0498e65a6576ff25611b8a7cd91bf44128`。 |
| 读 Docker 及容器身份 | 宿主执行 `docker image inspect` 和 `docker container inspect`。以六个实际 r2 镜像建立禁网临时容器，用 `/bin/sh` 执行 `sleep`。逐项对照所选标签、平台和两种摘要。 | 准备机 Docker 29.4.0 读到的 6 个本地镜像 ID、6 个运行容器镜像 ID 均为对应的镜像清单摘要。使用另一服务的摘要会被拒绝。临时容器已移除。1.42 的 Docker 26 配置摘要沿用此前实际升级的结果。 |
| 按本页手册验证 | `/bin/bash "$PROOF/verify_field_commands.bash" "$MEDIA" "$IMAGE_TABLE" "$CHECK_DOC" "$SITE" "$PROOF_ABS"`。`IMAGE_TABLE` 与 `CHECK_DOC` 为本节链接的两个文件，`SITE` 为上一批从公开模板生成的隔离站点。所有路径取绝对值。直接提取手册中的 Bash 命令。先核原包的有效 Compose 配置，再用独立 Compose 项目与无业务入口的临时容器核运行身份。 | 三项文件校验、六项加载镜像、六项实际 Compose 标签及六项运行容器身份均通过。命令、输出与公开对照分别保存在 `documented-commands.bash`、`field.log` 和 `expected.tsv`。 |

继续检查原升级章时，第 18 步使用 Python 的 `urllib.request` 访问宿主发布的调查 HTTP 和 4177。现场若使用回环地址，直接在禁网 Python 容器内执行该段会访问容器自己的回环。该步单独记录，镜像核对的通过范围截至上表。首次本机附加对照用临时服务映射到宿主回环，没有等待服务端确认就绪；首个宿主 curl 收到空响应并退出 52，尚未执行容器端请求。这次退出不能用作第 18 步或 1.42 的实测结论。

为定位回环问题，本机在部署进程所在的宿主启动仅返回 204 的临时监听器，监听成功后才写入就绪文件。执行 `/bin/bash "$PROOF/verify-loopback-with-ready-host.bash" "$PROOF_ABS"`，同一地址在宿主返回 `204`，在 `docker run --network none` 的 Python 中通过 r2 同款 `urllib.request` 得到 `ConnectionRefusedError`。诊断脚本用退出码 23 标明这次被拒绝的请求，结果在 `verified-loopback.log`。原因是两者的回环接口分属不同网络命名空间。已停在新版第 18 步的设计前，向负责人说明可由宿主用现有 curl 读取两端原记录、容器 Python 比对。1.42 的原部署、回执及消息未参与本次诊断。

### 宿主 curl 读取原 Case

配 r2 使用的新版 Python 补充包为 `.local/offline-images-socai2/socai2-python-3.11.17-linux-amd64-offline-v2.tar`，45,783,040 字节。外层 SHA-256 为 `4528389ad17b746dbdceafd68a87ed73240ecf34a2f1bb8887c36aa92b59a6d6`。包内 `case-readback.bash` 从修订手册第 18 步原样提取。已验的 Python 镜像 SHA-256 仍为 `bd3b5c20a22af0d0d5352fc360615bff45473f13e3114a1fbf3e9068bccb7f99`。[现场参数和读回命令](../../offline-python-amd64.md#4-单独读回已有-case版本升级第-18-步)

准备机测试使用两个宿主回环 HTTP 替身。测试时随机生成 Case、成员告警、事件和 Run 标识；单独指定回执文件与按原单案目录选案两种入口均覆盖。以目标机操作的身份启动纯 Python 镜像，使用 `--network none`、只读根和只读输入挂载。下表记录了本次本地命令和实际结果。

| 步骤 | 命令、参数与结果 |
| --- | --- |
| 从手册提取 | `$STAGE` 为本批准备机暂存目录，`MEDIA` 指向原 r2。用 `validate_readback.py` 从 `deployment-guide.md` 提取 `case-readback.bash`，并按 6.6 设置 `UPGRADE_GUIDE` 生成整段 `steps.bash`。两者的第 18 步一致且只出现一次，`bash -n` 通过。初次辅助断言误检查整份脚本，命中第 08 步合法的模型探测；缩小到第 18 步后才启动 HTTP 替身。 |
| 宿主 GET、容器比对 | 执行 `validate_readback.py "$STAGE" "$GUIDE" "$MEDIA" "$STAGE/direct-02"`，`GUIDE` 为修订手册。传入临时宿主 `HTTP`、`VIEWER`、独立 `UPGRADE` 和 `CASE_RECEIPT` 或 `CASE_BATCH`。匹配时依次收到四个 GET 和四个 200。按原合同读回 Case、告警、事件的主体、Run 及状态。成功回执权限 0600，过程目录 0700。 |
| 验失败即停 | 让 4177 替身的一条 Run 交付态与调查 HTTP 不同。四个 GET 均为 200，比对退出 1，成功回执不存在。让 4177 的详情返回 503，只发出前两个 GET，立即退出 1。两种情况下临时响应正文均已清除，私密 HTTP 状态记录保留。 |
| 兼容原解释器 | 在隔离用例显式指定 `SITE_PYTHON` 执行同一手册段落。四次读取成功，回执字段、权限与容器方式一致。 |
| 打包并按随包说明再走一次 | `build_supplement.py "$ROOT" "$STAGE"` 复用原镜像、两个手册、r2 镜像对照及核对说明，加上已验的第 18 步命令。`accept_operator.py "$STAGE"` 在空目录执行包内第 1、4 节。六项文件校验通过，`docker image load -i` 后输出 `3.11.17 x86_64`，宿主四个 GET 和最终私密回执通过。 |

准备机回执位于 `.local/offline-image-validation-20261130/upgrade-case-readback-02/`。原 r2 内自动升级第 05、07 步和空库 `initialize.py` 仍按其原宿主解释器要求执行。本批只验第 18 步及补充介质，1.42 的业务结论沿用原走查。独立空库入口的验收状态见[空库候选记录](../offline-shell-initialize-20261130-01/README.md)。

## Docker CLI 和 Compose 的 Linux x86-64 来源

负责人随后明确，目标机自行提供 Docker 和 Compose，缺少其中一项就不部署。本次补充交付只提供已验的 x86-64 Python 镜像。下表保留此前在准备机进行的来源核验记录。

本轮从 Docker 官方 Debian 仓库取得两份固定版本的软件包。准备机回执目录 `PROOF` 为 `.local/offline-image-validation-20261130/installer-tools-amd64-112550z`。两份软件包及抽取的可执行文件曾交统筹用于安装工具草稿。该草稿已停，交付文件见上一节。[Docker 官方软件仓库说明](https://docs.docker.com/engine/install/debian/) · [本次使用的软件包目录](https://download.docker.com/linux/debian/dists/bookworm/pool/stable/amd64/)

| 工具 | 软件包版本 / 架构 | 软件包 SHA-256 | 可执行文件 SHA-256 |
| --- | --- | --- | --- |
| Docker CLI | `docker-ce-cli`，`5:26.1.4-1~debian.12~bookworm`，amd64 | `b09ce1df1f2ba4d73a4434f7beef63b5032af44fd1dcb97cfef86c31ddc47a4d` | `40dbcb702408dfc1cc8d92fe6cff0cc0c920cc4070928c24ff1d21baa71eb6c4` |
| Compose | `docker-compose-plugin`，`2.27.0-1~debian.12~bookworm`，amd64 | `8e3bbb76ae68306f3f22fd16efb204c4c87e5413d1a0cc4ddb6878f4ecfa1049` | `8620083028a0a5784a9fb49c8621f9013f1572254a05788b11024b47e35abc29` |

| 准备机步骤 | 实际命令、参数与结果 |
| --- | --- |
| 获取签名索引 | 从 `https://download.docker.com/linux/debian/` 获取 `gpg`、`dists/bookworm/InRelease`、`dists/bookworm/stable/binary-amd64/Packages.gz`。在已验 Python 容器中执行 `sqv --verbose --keyring /input/docker.asc --output /verified/Release --cleartext /input/InRelease`。首次输出指向只读文件系统，随后将输出挂到本次私密目录。原始签名文件保持相同。签名通过，公钥指纹 `9DC858229FC7DD38854AE2D88D81803C0EBFCD88`。 |
| 核软件包索引与下载 | 按签名的 `Release` 检查 `Packages.gz` 长度和 SHA-256（`eb6341704988d1509b4cd9b1f114bc48f8f61e913c6677ad28fad9b65c76e020`），按包名、版本和 `amd64` 各查到唯一条目。第一次下载大文件时沙箱内 TLS 连接失败，经网络权限核准从相同的官方 URL 下载成功。两包分别为 14,598,912 和 12,478,728 字节，与索引的长度及摘要完全一致。 |
| 离线抽取 | 在 `--network none` 的临时容器中用 `dpkg-deb -f` 核对包名、版本和架构，用 `dpkg-deb -x` 解到临时目录，仅将 `usr/bin/docker`、`usr/libexec/docker/cli-plugins/docker-compose` 导出到 `$PROOF/tools/`。 |
| 版本实测 | 将两份文件只读挂入 `socai2-offline/python:3.11.17-amd64`，检查 ELF 为 64 位 x86，再从 Python 子进程执行 `docker --version`、`docker compose version --short`。输出为 `Docker version 26.1.4, build 5650f9b` 和 `2.27.0`。此步没有连接 daemon，签名、包记录和运行回执在 `$PROOF/verified/`。 |
| 准备无 Python 的 Linux 验证环境 | 初选的 Redis 镜像缺少 Debian 工具依赖的 glibc 加载器，已记录。准备机从已验 Python 介质抽出原 Debian 基础层，核该层的清单摘要与未压缩 `diff_id`，用 `docker image import --platform linux/amd64` 创建隔离测试镜像。实际确认 shell 中 `python`、`python3` 及通常的解释器路径均不存在。只读挂载上述两个工具后，CLI 和 Compose 的版本核对通过。原件在 `host-debian-origin.json`，测试记录在 `verified/host-debian-test.txt`。 |
