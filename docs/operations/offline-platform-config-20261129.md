# SpiritHub 离线部署配置

配置口径取 SpiritHub main `d7e2e3d98d268ba6b068906b9dd13dfb27e28416` 的 Git 对象，覆盖 Web、Python 平台 API、调查 HTTP bridge 和本组服务的公共依赖。21 本批平台业务源码及 Web 静态制品绑定 `63688c2883c731cf78e5aff65e9b7b5c918e5556`，Web 权限修正绑定 `d7e2e3d9`。各表数值是源码默认值、Compose 模板值或公开制品要求。现役镜像、环境、映射及私密配置由本批发布记录和部署读回确认。[本批进度](../../PROGRESS.md) · [21 发布手册](investigation-manual-deployment-21-20261127.md#12-完整-main-版本发布2026-11-28)

## 配置加载和必填口径

| 填写方式 | 含义 |
| --- | --- |
| 部署必填 | 按目标环境显式选定，如正式 Origin、库、租户、镜像或凭据引用。代码提供开发值的字段也可能属于此类。 |
| 有默认值 | 省略后由相应入口使用表中默认。Compose 的 `${VAR:-值}` 对缺失或空值生效，Python 的 `Settings` 还把空环境变量当作未提供。 |
| 启用时必填 | 交付所选功能时填写有效值。关闭时按字段定义留空或保留默认。 |
| 模板固定 | 基础 Compose、Nginx 或镜像内定义的值。调整时显式修改相应配置或 overlay，并检查有效配置。 |

Compose 从所选 `--env-file` 或项目 `.env` 读取插值，用服务的 `environment`、`env_file` 和挂载装配容器。Python `Settings` 读取进程中的 `SPIRITHUB_` 环境变量和当前工作目录的 `.env`，忽略未知字段。直接运行 Python 时使用表中的容器变量名。标注透传的字段由 Compose 从宿主取值，另有说明的字段由模板固定或需显式注入。发布使用 `docker compose config --quiet` 检查配置，明文环境、连接串、用户映射和证书私钥留在受控配置包。来源为父仓库 `.env.example`、`docker-compose.yml:3`、`backend/src/spirithub/config.py:14`。

## 浏览器、容器与宿主端口

| 链路 | 配置入口和默认值 | 含义 |
| --- | --- | --- |
| 浏览器 → 正式站点 | `SPIRITHUB_PUBLIC_ORIGIN`，基础模板 `http://localhost:8080` | 部署必填。按用户实际打开的协议、主机和端口配置。TLS 在已选入口终止时填写浏览器所见的 HTTPS Origin。 |
| 21 宿主 → Web 容器 | `services.web.ports` 模板 `8080:8080`，Nginx `listen 8080` | 发布端口左侧属于宿主，右侧为容器监听。显式保留选定的 host IP、端口和 Compose 网络。 |
| Web → Python 平台 API | Nginx `spirithub_api` 指向 `api:8000`，Docker DNS `127.0.0.11` | 浏览器使用同源 `/api/v1/socai2/`。该前缀、附件和长请求专用 location 都发给 Python。普通 `/api/` 按 `go-routes.conf` 路由，父 main 默认路由文件为空规则，Go API 是另选 profile。SPA 深链接回退到 `index.html`。 |
| 直接访问平台 API | `services.api.ports` 模板 `8000:8000`，Uvicorn 参数 `--host 0.0.0.0 --port 8000` | 诊断、OpenAPI 和 readiness 使用平台 API 监听。独立 `main()` 入口读取 `SPIRITHUB_API_HOST`、`SPIRITHUB_API_PORT`，默认也是 `0.0.0.0`、`8000`。基础 Compose 使用显式命令和端口映射。 |
| 平台 API → 原生调查 HTTP | `SPIRITHUB_SOC_HTTP_BASE_URL` | API 容器可达的独立调查服务 Origin。容器内 `localhost` 解析到该容器，跨容器用项目网络服务名或已有宿主/内网入口。 |
| Mac SSH 转发 → 21 宿主 | 既有 SSH profile 的本机监听及远端目标 | 本机端口和 21 宿主端口可独立设置。配置 `public_origin` 随正式站点，发布回执中的 `platform_origin` 从本机实际转发读回取得。浏览器通过转发登录时，仍须符合下面的 Origin 和 Cookie 合同。 |

源文件为父仓库 `docker-compose.yml:446`、`docker-compose.yml:645`、`deploy/nginx/default.conf:1`、`deploy/nginx/go-routes.conf`、`backend/src/spirithub/api/main.py:460`。本机通道见 [SSH 转发说明](mac-ssh-relay-20261107.md)。

### 站点与登录

| 变量 | 类型、默认和必填条件 | 用途 |
| --- | --- | --- |
| `SPIRITHUB_ENVIRONMENT` | 枚举 `development`、`test`、`staging`、`production`，默认 `development`。部署必填 | 选择目标环境的启动校验。 |
| `SPIRITHUB_PUBLIC_ORIGIN` | HTTP(S) Origin，默认 `http://localhost:8080`。部署必填 | 只填协议、主机和端口，允许根路径斜线。登录、Refresh 和初始化等请求按归一化的协议、小写主机及端口与浏览器 Origin 比较。正式 Nginx 沿用浏览器请求的 Origin。 |
| `SPIRITHUB_JWT_SIGNING_KEY` | 私密字符串，开发模板有占位默认。staging/production 必填 | 使用独立、至少 32 字节的签名密钥。 |
| `SPIRITHUB_COOKIE_SECURE` | bool，默认 `false`。staging/production 必填 `true`，同时配置 HTTPS Origin | Refresh Cookie 使用 HttpOnly、SameSite Strict，此项控制 Secure。 |
| `SPIRITHUB_ACCESS_TOKEN_TTL_SECONDS` | int，默认 600，范围 60–3,600 秒 | 访问 JWT 有效期。 |
| `SPIRITHUB_SESSION_TTL_SECONDS` | int，默认 2,592,000，范围 3,600–7,776,000 秒 | 平台会话有效期。 |
| `SPIRITHUB_LOGIN_MAX_FAILURES` | int，默认 5，范围 0–100 | 失败锁定阈值，0 关闭锁定。 |
| `SPIRITHUB_LOGIN_LOCK_SECONDS` | int，默认 900，范围 60–86,400 秒 | 登录锁定时长。 |
| `SPIRITHUB_REFRESH_REUSE_GRACE_SECONDS` | int，默认 5，范围 0–30 秒 | Refresh 凭据重用宽限。 |

来源为父仓库 `docker-compose.yml:19`、`backend/src/spirithub/config.py:22`、`backend/src/spirithub/config.py:225`、`backend/src/spirithub/api/routes/auth.py:307`。

### Web 构建和开发入口

| 变量或参数 | 类型、默认和必填条件 | 用途及来源 |
| --- | --- | --- |
| `VITE_API_MODE` | `live`、`mock`、`hybrid`。生产构建默认且仅接受 `live`，开发默认 `hybrid` | 构建时进入前端制品。来源为 `web/vite.config.ts:9`、`web/src/app/config/apiMode.ts:5`。 |
| `SPIRITHUB_API_PROXY_TARGET` | URL 字符串，开发默认 `http://127.0.0.1:8000` | Vite dev server 的 `/api`、`/health`、`/metrics` 代理。Vite 开发代理为 `/api` 读取 `SPIRITHUB_PUBLIC_ORIGIN`，默认 `http://localhost:8080`。生产转发由上述 Nginx 配置负责。来源为 `web/vite.config.ts:10`。 |
| `REGISTRY_PREFIX` | 字符串，基础 Compose 和 Web Dockerfile 默认空，`.env.example` 提供开发镜像加速器示例 | 影响 Web 源码构建和基础设施镜像引用。离线所选引用必须与已装入镜像匹配。后端源码 Dockerfile 的 Python、uv 基础镜像在 Dockerfile 中声明。来源为 `docker-compose.yml:124`、`docker-compose.yml:645`、`web/Dockerfile:1`、`backend/Dockerfile:1`。 |
| `BASE_IMAGE` | Docker build arg，`web/offline.Dockerfile` 的语法默认 `scratch`，离线封装时必填已预载且核实的镜像引用 | 与该次归档的完整镜像身份、架构及配置一起锁定。来源为 `web/offline.Dockerfile:1`。 |

生产用户通过站点同源路径访问静态资源和 API。开发预览的具体监听端口由其启动入口选择，作为单独的开发配置项管理。

## 调查 bridge 和附件

| 变量或配置键 | 类型、默认和必填条件 | 用途 |
| --- | --- | --- |
| `SPIRITHUB_SOC_HTTP_BASE_URL` | HTTP(S) Origin，可空，默认空。启用 bridge 时必填 | 根 Origin 禁带凭据、业务路径、查询串或 fragment。bridge 追加 `/api/v1/socai2`，空值时调查 bridge 路由返回未配置。 |
| `SPIRITHUB_SOC_HTTP_TRUSTED_READS` | bool，默认 `false`。选定可信模式时设 `true` | 只打开本项时，GET 使用本地已绑定身份。其他方法仍走逐用户上游验证。 |
| `SPIRITHUB_SOC_HTTP_TRUSTED_ORIGIN` | HTTP(S) Origin，可空，默认空。可信读写时必填 | 必须与 `SPIRITHUB_SOC_HTTP_BASE_URL` 相等并启用 `SPIRITHUB_SOC_HTTP_TRUSTED_READS`。配齐后，bridge 普通读写先检查本地绑定身份，再向选定上游转发，由上游固定上下文确定调用身份。 |
| `SPIRITHUB_SOC_HTTP_SECRETS_HOST` | 宿主目录路径，默认 `./offline/soc/secrets`。启用 bridge 时须提供有效目录内容 | 将目录只读挂到 `/run/secrets/spirithub-soc`，其中 `users.json` 按平台容器实际用户可读。 |
| `SPIRITHUB_SOC_HTTP_CREDENTIALS_FILE` | 容器文件路径，直接运行默认空，基础 Compose 固定 `/run/secrets/spirithub-soc/users.json`。启用 bridge 时必填 | 结构为 `list[BridgeIdentity]`。每项为 UUID 字段 `local_user_id`、`upstream_user_id`、`tenant_id` 和非空私密字符串 `token`。两类用户 ID 各自唯一，租户全部一致。上限 1 MiB，组和其他用户权限位为零，例如文件 `0600`。 |
| `SPIRITHUB_SOC_TENANT_ID` | UUID，开发默认 `d8408205-7026-5a76-b8ec-7abcfa6b2252`。部署必填 | 与所选调查 HTTP 上下文、逐用户映射和调查执行租户一致。沿用现有平台数据时按该平台的租户配置绑定。 |
| `SPIRITHUB_SOC_HTTP_TIMEOUT_SECONDS` | 有限 number，默认 20，`0 < 值 ≤ 120` 秒 | 一般请求的 HTTPX 超时，同时作为长请求建连超时。 |
| `SPIRITHUB_SOC_HTTP_EXECUTION_TIMEOUT_SECONDS` | 有限 number，默认 1,560，`0 < 值 ≤ 3,600` 秒 | 调查 bridge `E19` 案件问答和 `E37` 事件诊断调用超时。 |
| `SPIRITHUB_SOC_HTTP_MAX_RESPONSE_BYTES` | int，默认 33,554,432，范围 1,024–134,217,728 字节 | bridge 在读取上游响应流时检查字节累计量。 |
| `SPIRITHUB_SOC_ATTACHMENT_ROOT_HOST` | 宿主目录路径，默认 `./offline/soc/attachments`。启用附件时必填可写持久目录 | 保留原件和所有权元数据，备份与平台和调查侧对应记录一致。 |
| `SPIRITHUB_SOC_ATTACHMENT_ROOT` | 容器目录路径，直接运行默认空，基础 Compose 固定 `/var/lib/spirithub/soc-attachments`。启用附件时必填 | 原生附件存储读取此路径。宿主变更通过 `_HOST` 变量，容器路径变更通过 Compose 挂载及环境同改。 |

来源为父仓库 `.env.example:157`、`docker-compose.yml:446`、`backend/src/spirithub/config.py:57`、`backend/src/spirithub/api/main.py:214`、`backend/src/spirithub/soc/bridge.py:27`、`backend/src/spirithub/soc/bridge_schemas.py:8`。

- 平台登录使用自己的 JWT。逐用户模式下，bridge 用映射中的 Bearer 凭据请求上游 `GET /api/v1/auth/me` 并核对用户、租户和激活状态。可信模式仍要求本地登录和逐用户映射。原生附件上传、登记和读取会显式执行 `identity()`，需核所选上游具备该身份端点。21 固定上下文的 `SOCAI2_HTTP_CONTEXT_FILE` 由调查 HTTP 进程加载，包含 `tenant_id`、`actor_id`、`actor_name`。来源为父仓库 `backend/src/spirithub/soc/bridge.py:186`、`backend/src/spirithub/api/routes/soc_files.py:48`。[调查 HTTP 配置字典](../../deploy/http-service/CONFIGURATION.md) · [21 接线说明](investigation-manual-deployment-21-20261127.md)
- bridge 禁止跟随重定向，HTTPX 使用显式目标且关闭环境代理。部署 HTTPS 调查入口时，为 API 运行镜像准备目标链所需的可信 CA。来源为父仓库 `backend/src/spirithub/soc/bridge.py:69`。
- 原生附件单文件上限 5 MiB，上传解析器的请求体限额为 5 MiB 加 64 KiB，Nginx 专用 location 为 `6m`。普通 bridge 写入的 Python JSON 请求体上限 2 MiB，经过的代理还适用各自有效上限。来源为父仓库 `backend/src/spirithub/api/routes/assistant_scans.py:42`、`backend/src/spirithub/soc/attachments.py:16`、`backend/src/spirithub/api/routes/socai2.py:244`、`deploy/nginx/default.conf:57`。
- 基础模板普通调查代理读超时为 30 秒，两条专用长路由 `/cases/{id}/ai/messages`、`/incidents/{id}/diagnose` 为 1,620 秒。新案件调查 POST 以 `202` 和任务标识表示受理，执行和完成从任务／Run 回读。调整时核对宿主入口、Nginx、bridge、调度和模型各层。对提交结果未知的请求沿原操作键回读。来源为父仓库 `deploy/nginx/default.conf:67`、`backend/src/spirithub/api/routes/socai2.py:50`、`backend/src/spirithub/soc/bridge.py:173`。[Case 异步接口](../integration/analysis-submission-http.md)

## 平台公共依赖与容量

| 宿主输入或模板字段 | 容器配置、类型和默认 | 用途和必填条件 |
| --- | --- | --- |
| `SPIRITHUB_IMAGE_TAG` | 字符串，`dev`。本次离线交付按清单设置版本 | 基础 Compose 同时用于 `spirithub-backend`、`spirithub-web` 等应用镜像。分别冻结或切换时，由已核 overlay 显式给每服务指定实际 `image`。 |
| `SPIRITHUB_OFFLINE_ROOT_HOST` | 目录字符串，`./offline` | Compose `x-offline-root` 和离线工具使用它。脚本支持 `--root`。逐项 SOC 宿主挂载有各自独立默认。 |
| `DATABASE_URL` | 注入 `SPIRITHUB_DATABASE_URL`，字符串 DSN。Compose 开发默认 `postgresql+asyncpg://spirithub:<开发口令>@postgres:5432/spirithub`，直接运行的开发默认指向 `localhost:5432` | 部署必填。平台 API 和 Alembic 用同一实际平台库，选择 PostgreSQL＋asyncpg 地址、库和账号。依赖自带 PostgreSQL 16 时使用 `postgres:5432`。 |
| `services.postgres.environment` | `POSTGRES_DB`、`POSTGRES_USER` 模板固定 `spirithub`，`POSTGRES_PASSWORD` 有开发默认 | 新装自带 PG 时按目标配置初始化口令及 `postgres-data` 卷，选用已有库时凭据取该库实际值。Python API 与调查 HTTP 的库各按自己的 profile 选择。 |
| `OPENSEARCH_URL` | 注入 `SPIRITHUB_OPENSEARCH_URL`，URL 字符串。Compose 默认 `http://opensearch:9200`，直接运行默认 `http://localhost:9200` | 部署必填。平台搜索/证据及 readiness 使用。自带 OpenSearch `2.15.0` 配 `opensearch-data` 和 `deploy/opensearch/` 初始化。基础模板单节点，禁用安全插件及示例安全配置，JVM 为 `-Xms512m -Xmx512m`，沿内部网络连接。 |
| `KAFKA_BOOTSTRAP_SERVERS` | 注入 `SPIRITHUB_KAFKA_BOOTSTRAP_SERVERS`，broker 列表字符串。Compose 默认 `redpanda:9092`，直接运行默认 `localhost:19092` | 交付平台数据链时必填。基础 Redpanda `v24.2.4` 在内部 9092 监听并通告 `redpanda:9092`，由 `redpanda-init` 初始化所选模板的 topics。 |
| `REDPANDA_SMP`、`REDPANDA_DATA_VOLUME` | int，默认 4；卷名字符串，默认 `spirithub_redpanda-data` | 自带 broker 的 shard/CPU 参数及数据卷。已有卷按原 shard 及卷绑定配置。 |
| Vector 监听及宣告 | `deploy/vector/vector.toml` 配接收入口，Compose 发布 5514 TCP/UDP。可选 `SPIRITHUB_SYSLOG_RECEIVER_ADDRESS` 为主机名或地址，默认空，`SPIRITHUB_SYSLOG_RECEIVER_PORT` 为 1–65,535 的 int，默认 5514 | 设定设备可访问的宣告地址和端口。实际监听和发布在 Vector 配置及 Compose 修改。自带镜像 `timberio/vector:0.40.0-debian`，卷 `vector-data`。 |
| `SPIRITHUB_READINESS_TIMEOUT_SECONDS` | Python float，默认 2 秒。基础 Compose 健康探针代码分别等 2 秒（API）和执行 `wget`（Web），两者均为 10 秒间隔、5 秒探针超时、12 次重试 | 平台 `/health/ready` 的依赖检查等待时间。显式容器注入可改变应用设置。平台就绪检查 PostgreSQL、OpenSearch 和配置中的依赖；调查业务读取另走 bridge。 |
| `SPIRITHUB_DATABASE_CONNECT_TIMEOUT_SECONDS` | Python float，默认 5 秒 | 由读取该项的原生 worker 等入口使用。平台 API 的 `create_async_engine` 在该版本只传入数据库 URL。 |
| `SPIRITHUB_RULE_LIBRARY_ARTIFACT_ROOT_HOST`、`SPIRITHUB_RULE_LIBRARY_RUNTIME_ROOT_HOST` | 宿主目录，默认 `/var/lib/spirithub/rule-library`、`/var/lib/spirithub/rule-library-runtime` | 基础 Compose 注入 API 存储、runtime 下的 secrets 只读挂载及 storage-init。初始化 `SPIRITHUB_RULE_LIBRARY_STORAGE_UID`、`SPIRITHUB_RULE_LIBRARY_STORAGE_GID` 默认均为 10000。API 就绪需要规则库存储。 |
| `SPIRITHUB_KNOWLEDGE_ENABLED`，`SPIRITHUB_KNOWLEDGE_OPENSEARCH_URL` | bool，Compose 默认 `true`、直接运行默认 `false`；独立搜索 URL 默认空，复用平台搜索 | 现有平台知识服务选择。基础 Compose 挂 `knowledge-data` 到 `/var/lib/spirithub/knowledge`，由 `knowledge-storage-init` 初始化。 |
| `SPIRITHUB_KNOWLEDGE_RELEASE_TRUST_HOST`、`SPIRITHUB_KNOWLEDGE_RELEASE_INTAKE_HOST` | 宿主目录，默认 `./offline/knowledge/trust`、`./offline/knowledge/intake` | 已选知识交付的信任材料及收件只读挂载。容器的 `SPIRITHUB_KNOWLEDGE_RELEASE_TRUST_DIR`、`SPIRITHUB_KNOWLEDGE_RELEASE_INTAKE_ROOT` 固定到 `/etc/spirithub/knowledge-release-trust`、`/var/lib/spirithub/knowledge-intake`。 |
| `UV_NO_SYNC`、`UV_CACHE_DIR` | 镜像/Compose 分别固定 `1` 和 `/tmp/spirithub-uv-cache` | 运行 `uv run` 使用已装入镜像的 Python 环境。 |

基础模板把 PostgreSQL、Redpanda、OpenSearch 留在 Compose 内部网络。Dev-tools 的 Redpanda Console `8280:8080` 和 OpenSearch Dashboards `5601:5601` 由对应 profile 加载。现有离线 Python/Go 混合栈按父仓库 `README.md` 的服务边界及 `deploy/go-*.compose.yml` 选择 overlay。来源为父仓库 `docker-compose.yml:3`、`docker-compose.yml:124`、`docker-compose.yml:229`、`docker-compose.yml:321`、`docker-compose.yml:446`、`backend/src/spirithub/config.py:31`、`backend/src/spirithub/api/main.py:386`。

知识、助手、资产、采集、扫描及各自可选模型详见父仓库 `docs/知识服务首版运行手册.md`、`docs/assistant-unified-operations.md`、`docs/运行手册.md`、`docs/解析模板运行手册.md`、`docs/主动安全扫描运维手册.md` 和 `deploy/rule-library/README.md`。

平台原生 `SocModel` 的 `SPIRITHUB_SOC_MODEL_PROFILE` 枚举为 `intranet`（默认）或 `siliconflow_qwen_development`（开发／测试专用）。启用原生内网模型时，`SPIRITHUB_LLM_BASE_URL` 默认空，填已批准的 HTTP(S) 模型基址，`SPIRITHUB_LLM_MODEL` 是模型 ID 字符串，默认 `Qwen3.5-35B-A3B`，`SPIRITHUB_LLM_API_KEY` 是按上游要求提供的私密字符串，默认空。还需配置 `SPIRITHUB_ASSISTANT_INTERNAL_MODEL_HOSTS`（字符串列表，默认空列表），HTTPS 私有 CA 通过 `SPIRITHUB_ASSISTANT_MODEL_CA_FILE`（路径，默认空）装配。该原生客户端固定单次 90 秒、建连 10 秒，输出上限 2,500 Token。调查 bridge 的模型与并发走下节的独立执行入口。来源为父仓库 `docker-compose.yml:29`、`docker-compose.yml:50`、`backend/src/spirithub/config.py:57`、`backend/src/spirithub/soc/model.py:176`、`backend/src/spirithub/soc/model.py:285`。

## 调查任务并发、模型与 Token

此表列出平台对接所依赖的 socai2 配置入口及其公开模板值。平台 API 完成本地鉴权和转发，调查 HTTP 受理任务，任务槽位由单一 dispatcher 统一管理。真实上线的 profile、模型身份和输入输出合同随交付锁定。

| 所属配置 | 关键字段、类型和值 | 使用边界 |
| --- | --- | --- |
| HTTP 服务 | `SOCAI2_HTTP_CONTEXT_FILE`、`SOCAI2_ANALYSIS_TASKS_CONFIG_FILE` 为进程内绝对路径。所选 HTTP profile 的 `bind` 为宿主 IP，`port`、`container_port` 为整数，后者模板 8000。另装配读写 PG、Redis 及工具查询连接 | 固定上下文和队列策略到同一租户及版本。bridge 指向从 API 容器确实可达的发布地址。 |
| 调度模板 | `dispatch.max_running_tasks` 正 int，示例 1；`dispatch.replenish_limit` 正 int，示例 100；`dispatch.poll_interval_seconds` 正 number，示例 60；`dispatch.execution_timeout_seconds` 正 number，示例 3,600 | A/I/Case 共用并发槽，同一主体串行。启用时提供 `tenant_id`、`database_url_file`、`redis_url_file`、`executor_config_file`、`lifecycle_policy_file`、`dispatch.lock_file` 和 `dispatch.receipt_directory`。 |
| 调查执行策略 | `investigation_policy_file` 或 `SOCAI2_INVESTIGATION_POLICY` 指同一选定策略。模板内 `single_model_timeout_seconds=300`，`final_reserve_seconds=300`，`model.alias=aisoc-investigation` | 使用冻结的策略、A/I/Case 输入输出合同和实际可达 tokenizer。 |
| 单 Run 容量 | `max_model_calls` / `max_tool_calls` / `max_total_tokens` / `deadline_seconds` 按 `[alert_basic]` 为 2 / 3 / 131,072 / 300，`[incident_diagnosis]` 为 2 / 0 / 131,072 / 300，`[case]` 为 6 / 4 / 393,216 / 1,500。A/Case `max_rows_per_query=200` | 均为当前公开策略模板的每 Run 数值。 |
| 单次模型请求 | `model.context_tokens=65536`，`model.tokenizer.safety_tokens=1024`，`model.max_prepared_bytes=1048576`。输出额度 `model.output_tokens` 中 A 8,192、I 8,192、C3 16,384、Deep 8,192、C6 16,384。C6 还选 `model.final_reserved_input_tokens=48128` 和 `model.final_reserved_calls=2` | 明确配置 `model.tokenizer.endpoint` 和 `model.tokenizer.served_model`，模板 `model.tokenizer.timeout_seconds=30`、`model.tokenizer.authentication=none`。Token 由所选模型服务的 tokenizer 核实，超过窗口和每 Run 余额按策略处理。 |
| 模型网关 | `AISOC_LLM_API_BASE` URL、`AISOC_LLM_MODEL_FAST`／`AISOC_LLM_MODEL_DEEP` 路由串、`OPENAI_API_KEY`、`LITELLM_MASTER_KEY` 按所选内网网关配置。Compose 模板 `AISOC_LITELLM_REQUEST_TIMEOUT=300` 秒，路由重试 0，网关容器 4000，模板宿主 `127.0.0.1:14000` | 用户 JWT、bridge 映射 token 和模型服务密钥按各自访问边界交付。 |

源入口见 [调查 HTTP 配置](../../deploy/http-service/CONFIGURATION.md) · [调度模板](../../deploy/local-investigation/analysis-aic-dispatch.example.json) · [联合执行模板](../../deploy/local-investigation/analysis-aic-executors.example.json) · [任务生命周期](../../deploy/local-investigation/analysis-tasks.json) · [模型策略](../../deploy/local-investigation/investigation-policy-case-v1.toml) · [网关 Compose](../../deploy/aisoc21/compose.gateway.yml) · [模型路由](../../deploy/aisoc21/litellm.config.yaml)。连接选项、资源和进一步的容量字段见 [处理链配置](deployment-processing.md) · [模型配置](deployment-models.md) · [存储配置](deployment-datastores.md)。

## 离线交付与现场验收

| 离线备齐项 | 核对方法及来源 |
| --- | --- |
| 平台 Web | 交付目标架构的预制 Web 镜像归档或可复核上下文。上下文含本次 `dist/` 全量文件及 SHA-256、入口、JS/CSS、字体 WOFF2/许可/清单、固定的 `default.conf` 和 `go-routes.conf`、已锁定 `BASE_IMAGE`。`npm run build` 包含 TypeScript、Vite 和字体校验。完整源构建需 Node 24/npm 11、lockfile、已备 npm 依赖、`node:24.16.0-alpine`、`nginxinc/nginx-unprivileged:1.27.5-alpine` 和 `web/Dockerfile` 所列固定构建夹具。离线 Dockerfile 封装把静态目录设为 0755，公共文件和两份 Nginx 配置设为 0644，最终 UID 101。核 UID 101 的 `nginx -t`、可读性及全量文件指纹。来源为父仓库 `web/package.json:6`、`web/Dockerfile`、`web/offline.Dockerfile`、`docs/离线交付目录.md`。 |
| 平台 API 与迁移 | 平台后端镜像包含 Python 3.13、uv 0.10.12、`uv.lock` 对应的已安装环境、系统包、平台源码和迁移。源码构建需准备 Python/uv 基础镜像、系统包（Poppler、LibreOffice、Pango、图形库和中日韩字体）及锁定 Python 依赖。若选基于预装镜像的封装方式，核依赖 lock、CLI、完整运行源码与本次迁移 head。父 main 的 Alembic `current/` head 为 `0073_assistant_conv_auto_title`；`backend/retained-python.Dockerfile` 现有断言为 `platform_schema`，使用与本次 head 对齐且已核验的交付方式。来源为父仓库 `backend/Dockerfile`、`backend/retained-python.Dockerfile`、`backend/alembic.ini`、`backend/alembic/current/0073_assistant_conv_auto_title.py`。 |
| 依赖镜像、持久化与配置 | 备齐选用的 PG、OpenSearch、Redpanda、Vector 和既有 Worker 镜像或有证据的内网连接，附 Compose/overlay、初始化配置及镜像锁。交付 `deploy/opensearch/`、`deploy/vector/vector.toml`、选定证书与 CA、现役挂载定义和必要的数据库与附件备份。先保留原服务镜像及恢复定义。当前父模板额外要求包含 `rules/rule-library-20260907.1.shrules` 完整签名包，按 `deploy/rule-library/required.json` 核对。来源为父仓库 `docker-compose.yml`、`scripts/bootstrap-infra.sh`、`deploy/rule-library/README.md`。 |
| 调查服务与合同 | 随所选调查 HTTP、dispatcher、模型代理及其依赖交付固定镜像、数据库增量、连接与模型策略、结构合同、受控上下文与凭据引用。契约更新先核 `scripts/sync_socai2_contract.py`、`scripts/export_openapi.py`，再按 `web/package.json` 的 `api:generate` 用离线备齐的 `web/tools/openapi` 锁依赖生成 live/mock 类型。来源为父仓库 `docs/soc/investigation-http.md`。[六组件部署](investigation-manual-deployment-21-20261127.md#12-完整-main-版本发布2026-11-28) |
| 运输、启用和读回 | 用选定离线目录独立生成 `catalog.json`，接收端执行 `python3 scripts/offline-artifacts.py --root <离线目录> verify` 和所需的 `verify-required`，比较文件集合、大小、摘要及镜像身份。目录工具有 5 GiB 剩余空间保护。首次完整安装准备 Docker Compose v2、预载镜像并选择实际拓扑，依次使用 `scripts/bootstrap-infra.sh --offline` 与 `docker compose up -d --pull never --no-build`。已有 21 的单服务续接按本批发布入口和依赖顺序。核实际加载、端口、Nginx 健康、正式入口 `index.html`、资源、普通 API 回读及业务受理后的任务结果。来源为父仓库 `docs/离线交付目录.md`、`scripts/offline-artifacts.py`、`scripts/bootstrap-infra.sh`。[当前发布步骤](investigation-manual-deployment-21-20261127.md#12-完整-main-版本发布2026-11-28) |

## 父项目文档同步入口

- `README.md` 的离线部署与服务入口增加本配置清单链接，并保留基础 Compose 端口和正式环境绑定的对应关系。
- `docs/离线交付目录.md` 的「21 正式发布入口」链接本配置清单，保留 Web 固定静态源、打包提交、Nginx 配置和镜像锁的交付要求。
- `docs/soc/investigation-http.md` 的当前对接段落链接 bridge 字段表，沿用原生调查 HTTP 的配置字典和模型／调度入口。
- `docs/运行手册.md` 的启动段与 `.env.example` 注释同步 Compose 宿主插值、容器固定路径、正式 Origin 和开发代理的使用范围。
