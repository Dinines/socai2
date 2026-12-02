# 1.42 独立空站点部署实录

负责人选择在 192.168.1.42 建独立空站点，用新库、新卷验证全部部署环节，原站点和原告警保留。现场 [操作单](../../offline-deployment-steps.md) 的每个 Bash 段有步骤编号。SSH 使用准备机已配置的 `socai2-42` 密钥入口和 `sting-win57` 跳板。

| 步骤 | 实际命令和非敏感参数 | 结果 |
| --- | --- | --- |
| 原站点定位 | `ssh -S none -o BatchMode=yes -o ConnectTimeout=10 -o StrictHostKeyChecking=yes -o UpdateHostKeys=no socai2-42 /bin/bash -s`。按 `com.docker.compose.project=socai2-42` 过滤 `docker ps -a`、`volume ls` 和 `network ls`。从原 PG 容器标签读取原 Compose 路径，用 `-p socai2-42 --env-file "$HOME/socai2-42-site/compose.env" -f "$SITE_COMPOSE" config --quiet` 核对。 | 退出 0。11 个容器均在运行，项目有 8 个卷，原 Compose 可解析。 |
| 01 目标 | 在同一 SSH 入口执行现场脚本第 01 段。`uname -s/-m`，`docker version --format '{{.Server.Version}}'`、`docker compose version`、`docker context inspect`。 | PASS。Linux x86-64，部署账号可操作本机 Docker 和 Compose。 |
| 02 新项目查空 | 第 02 段查 `$HOME/socai2-42-empty-01`、同项目标签的容器／卷／网络，8 个目标卷名、默认网络，`ss -H -ltn` 和 `docker ps --format '{{.Ports}}'` 核 28024、14177。 | PASS。目录和目标 Docker 资源均为空，两端口可用。此步为只读盘点。 |

准备机的现场工作树私密目录为 `.local/offline-42-manual-20261130.xTir8onx/`。第 01–02 步的首次只读盘点、打包、校验、上传、实际执行和原案读回分别有命令或日志。现场手册的 16 个 Bash 操作块及其内嵌 Python 在执行前已完成语法核对。

## 确认业务介质、Python 与安装材料

业务包交付目录为 `20261130-amd64-shell-01`。六个应用和五项基础服务沿用固定 main 制作的 r2 镜像，`manifest.json` 及 `images.tar` 字节与 r2 相同。安装材料采用在独立空项目实跑的 `media-source-03`。`deployment/installation-provenance.json` 记录镜像归档、安装候选和手册各自的摘要，整包 `SHA256SUMS` 覆盖 84 个文件。

| 准备机操作 | 实际结果 |
| --- | --- |
| 核首轮已知停点后的新运行 | 第二批各正常阶段到 `finish-readback` 均为 0。PG 认证及拒收表、湖表原生 AST/TTL、权限、四个 Topic、安装 profile、最终标记与凭据保持均通过。重复调用在 `render-files` 拒绝，数据库尚未被再次访问。 |
| 独立比对两个候选目录 | 源码复核版与第二批实跑安装目录的 80 份文件逐字节一致。两者 `SHA256SUMS` 的 SHA-256 为 `473860167aa6058689bbe022d1ecf0ad98bc71d2433faf2b49331db31d4d07f1`。 |
| `python3 -B -u "$LOCAL_MEDIA/package_images.py" --verify "$LOCAL_MEDIA"` | Docker 29.4.0。校验、镜像导入、11 项镜像入口或平台检查均通过。新整包清单的 SHA-256 为 `5c59936ef2c5a9791c01a4b3fcc95a76aac8ef51c903f8041ebc2c7f04ef4637`。 |
| 传介质 | 依照操作单“准备机传输”运行 `shasum -a 256 -c -`、SSH 查空、`rsync -rtc --copy-dest=…` 和 Python tar 的 `rsync -tc`。准备机沙箱首次在 SSH 返回 `Operation not permitted`，现场尚未开始。获准后执行同一命令，退出 0。 |

## 现场逐步结果

现场命令文件由交付包内的操作单直接提取。[实际执行的 285 行 Bash](fresh-install-42.bash) 与准备机从同一页生成的文件逐字节相同，SHA-256 为 `0fbe2898aa51409101f31c8a0c78a2d48cb6b4f5a54eae035d7f34b4685a91ca`。1.42 现场目录为 `~/socai2-manual.GZrsgddC/`，其中 `run.bash` 是命令，`result.private.log` 是完整输出，`status` 为 `exit=0`。全程 2026-11-30 22:24:46–22:27:03（北京时间）。下表的标签与命令文件中的 `STEP=` 一一对应。

| 步骤／北京时间 | 执行命令、参数及检查 | 现场结果 |
| --- | --- | --- |
| 01、02　22:24:46–47 | 再查 Linux x86-64、本机 Docker/Compose、`socai2-42-empty-01` 的目录、卷、网络及 28024 / 14177 端口。 | 两步通过，开始时是独立空环境。 |
| 03　22:24:47–59 | `sha256sum -c SHA256SUMS` 核业务包及 Python 包，`docker image load -i` 导入两份归档。镜像内读 Python 版本和架构。 | 通过，Python 3.11.17 / x86_64。 |
| 04、04b　22:24:59 | 建 `~/socai2-42-empty-01/site-input.json`。从旧站转用 1.43 模型地址、实际模型名、tokenizer、窗口和上游鉴权。项目、宿主端口、namespace、两个消费组取新站值。 | 两步通过。新站数据库、Redis、Kafka 和网关采用新站自己的配置。 |
| 05　22:24:59 | 容器执行 `configure.py --config "$INPUT" --site "$SITE"`，宿主执行 `dc config --quiet`、`dc config --services` 并核文件权限。 | 通过。新库角色密码首次生成保存在 `~/socai2-42-empty-01/site/site.json`。该文件与 `clickhouse-access/lake_reader.env`、`lake_writer.env` 均为 0600。 |
| 06　22:24:59–22:25:39 | 逐个 `start_one postgres/redis/clickhouse/zookeeper/kafka`。每项单独执行原生就绪或认证探测。 | 五项依赖均通过。内置 PG `postgres:5432` 路径配置为密码认证、`sslmode=disable`；Redis、ClickHouse Native、ZooKeeper、broker 均有响应。 |
| 07　22:25:39–22:26:00 | `sh "$MEDIA/deployment/initialize.sh" --site "$SITE"`，使用随包 `initialization-runtime.env`。 | 通过。PG 初始化、四个 Topic、湖表结构、约束、TTL、迁移、账号读回，`receipts/initialized.json` 已生成。 |
| 08　22:26:00–13 | 从 HTTP、Fusion、UEBA 的连接查询 PG 库名和账号，核拒收表两列和 INSERT 权限。从 Fusion、dispatcher 分别 Redis PING；从调查侧及 Fusion 用各自湖角色查询 `currentDatabase(), currentUser()`。逐项 `kafka-topics --describe`。 | 全部通过。实际使用应用凭据，Fusion 和 dispatcher 分别接 Redis 2 / 3；四个 Topic 可读。 |
| 09　22:26:13–35 | `probe litellm` 带上游凭据从模型列表核真实模型 ID，随后 `start_one litellm`。 | 1.43 上游和本站网关均通过。 |
| 10　22:26:35–37 | `probe dispatcher` 核策略、`GET /v1/models` 的调查别名、`POST /tokenize` 的计数和窗口，再经网关向 `POST /v1/chat/completions` 发一条中性短句。 | 别名 `aisoc-investigation` 可用，计量匹配，收到非空模型回复。 |
| 11　22:26:37–43 | `start_one investigation-http`；宿主访问 `127.0.0.1:28024/readyz` 和 `/api/v1/socai2/alerts?limit=1`。 | 均返回 200。新租户的 `total=0`、`items=[]`。 |
| 12　22:26:43–50 | `start_one ueba`，检查其容器内 `8004/readyz`。 | 通过，HTTP 200。 |
| 13　22:26:50–56 | `start_one fusion`，检查其容器内 `8003/readyz`。 | 通过，HTTP 200。 |
| 14　22:26:56–57 | `start_one dispatcher`，`docker inspect` 核进程状态。 | running。 |
| 15　22:26:57–22:27:03 | `start_one workbench`，宿主访问 `127.0.0.1:14177/viewer/`，最后 `dc ps --all`。 | 4177 返回 200，11 项服务均已启动，总退出码 0。 |

### 原站点保留及原 Case 读回

按 Python 手册第 4 节，选择 `SITE="$HOME/socai2-42-site"`、`CASE_BATCH="$SITE/receipts/upgrade-20261129t064449294016z-amd64"`，`HTTP` 和 `VIEWER` 从原站点的 `bind_address`、`http_port`、`workbench_port` 取得。在 Python v2 目录执行 `CASE_PYTHON_IMAGE=socai2-offline/python:3.11.17-amd64 bash ./case-readback.bash`。两侧详情和调查历史共四个 GET，通过原案、告警、事件和调查 Run 的匹配检查，命令退出 0。原始结果保存在原站点 `receipts/original-case-check.r6VxV6Em/original-chain-readback.private.json`。复查原项目 11 个容器的 ID 与状态、8 个卷名和 1 个网络名，与操作前一致。空站点验收使用中性模型探针；原业务链的读回来自保留站点，全程未重发业务消息。
