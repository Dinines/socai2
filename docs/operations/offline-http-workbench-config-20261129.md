# 离线调查 HTTP 与可选只读工作台配置字典

核对日期：2026-11-29。源码基线：child `789faaa365e1c291ca49069815cda19fd1320059`。本文属于 `complete-socai2-investigation-chain` 的文档维护，不增加业务行为或规格；只依据该提交的加载器、公开模板及入口装配，不代表任何机器当前已加载这些配置。未读取私密配置或本轮运行报告，也未执行部署、数据库、模型或业务验证。

完整配置入口见[离线部署总清单](offline-deployment-configuration-20261129.md)，正式部署顺序见[手工部署手册 §12](investigation-manual-deployment-21-20261127.md#12-完整-main-版本发布2026-11-28)。这里覆盖两个独立组件：

| 组件 | 唯一入口及职责 | 依赖与边界 |
| --- | --- | --- |
| 对外调查 HTTP | `investigation_http.main:app`；查询、显式业务写入、异步任务受理 | 读取 PG；启用写能力时另用同库写连接；湖查询另需 ClickHouse。受理任务不启动 dispatcher，不在请求内执行调查模型。 |
| 可选只读工作台（习惯称 4177） | `python -m investigation_test serve`；本地账本 GET、可选调查 HTTP GET 代理、可选静态查看器 | 不直接连 PG、Redis、Kafka 或模型。4177 是发布时选定的宿主入口，不是加载器的默认端口，也不是正式平台 Web。 |

不将通用旧 `app.main`、平台登录、内部阶段 HTTP、执行器、验收 CLI 的配置混入上述两项。工作台包可以同时携带验收 CLI，但 `serve` 不执行它；不部署工作台不会关闭调查 HTTP 或 dispatcher。

## 1. 如何读表及选择配置

| 标记 | 含义 |
| --- | --- |
| 必填 | 本组件或选定部署方式需要显式提供；目标地址、租户、凭据、文件路径由部署方确认。 |
| 条件必填 | 启用对应能力/动作时必须提供。关闭能力不等于可以任意删除其他加载器仍会读取的字段。 |
| 有默认 | 加载器允许省略，表中写明实际默认；不是推荐生产环境照用开发目标。 |
| 模板值 | 公开文件提供的值；字段仍可能必填，不能把“保留模板”理解成可删键。 |
| 生成/固定 | 来自制品核对或源码固定行为；不是可自由填写的运行参数。 |

下文 HTTP 部署模板值以 [streaming profile](../../deploy/http-service/streaming-20261115-01/profile.json) 为历史公开示例；查询策略、工作台各自引用独立模板。只列可复核的结构和普通限额，不复制历史环境的真实身份、镜像 ID、地址或凭据。所有模板连接、来源范围和制品摘要都需要按本次发行重新绑定。

HTTP `manage.py` 每次加载 `--profile` 指定的 JSON。完整包方式先读 `runtime_environment_file`，再合并 `environment`（后者覆盖同名值），最后由工具写入数据库名和发行号；环境值必须是字符串。应用的 `Settings` 在进程中读取环境，也支持工作目录 `.env`；但若干文件选择器直接读 `os.environ`，不能假定仅写 `.env` 会供给所有选择器。完整部署应通过受控运行环境文件显式注入，并避免携带旧工作目录 `.env`。

HTTP 上下文在启动时加载；Settings/连接池属于进程级配置。多数查询 JSON 在用例调用时读取，调查 policy 有进程缓存；文件变动不意味着已发布镜像或已冻结任务随之变化。升级沿明确配置重新冻结、正常重建并读回，不在运行中猜测切换目标。

## 2. 调查 HTTP 的监听、完整包和运行 profile

加载器：[manage.py](../../deploy/http-service/manage.py)。完整交付须包含 `services/api/app` 与 `services/api/investigation_http` 的全部非缓存资源，包括 SQL/JSON；不能只有 Python 文件。完整目录校验与 `patches` 清单必须一致。

### 2.1 包、目标与监听字段

| 精确字段 | 要求 / 默认或模板值 | 用途与限制 |
| --- | --- | --- |
| `version` | 必填；`socai2.http-service.v1` | CLI 精确匹配格式版本。 |
| `release` | 必填；独立发行标识 | 生成私密目录及 `SOCAI2_HTTP_RELEASE`；不用旧批次名覆盖已有产物。 |
| `source_root` | 有默认 `.`，相对仓库根 | 指向与选定提交一致的源码；不是相对 shell 工作目录。 |
| `complete_packages` | 程序默认 `{}`；完整交付必须显式填写 | 恰好两项，目标集合为 `app`、`investigation_http`；常用来源为 `services/api/app`、`services/api/investigation_http`。缺此字段会走旧局部打包方式，不能称完整交付。 |
| `patches` | 必填；生成清单 | `source → target` 映射；完整包模式下两应用目录的全部实际文件须与映射相等。 |
| `expected_source_hashes` | 程序允许省略；固定版本交付应生成 | 若提供，键集合须与 `patches` 完全相同，源文件逐项 SHA-256 相等。 |
| `base_image` / `base_tag` | 必填；核对后绑定 | 固定本地基础镜像 ID / 构建 FROM 标签；build 核 ID 后打标签，不拉取镜像。 |
| `image` / `container` / `project` | 必填；按发行配置 | 新镜像标签、明确目标容器名、Compose project；不隐式选择其他服务。 |
| `reference_container` | `prepare` 必填 | 核对其镜像等于 `base_image`；完整包方式不借其私密连接兜底。 |
| `platform` | 必填；示例 `linux/amd64` | 目标镜像架构，不由本机构建成功推断。 |
| `root` | `prepare` 必填；部署绝对目录 | 生成 `<root>/private/<release>/runtime.env`，独占目录，env 权限 0600。 |
| `network` | `prepare` 必填 | 已有 Docker 外部网络；管理器不创建业务依赖。 |
| `bind` / `port` | 必填；宿主地址 / 端口 | `prepare` 核端口可绑定，生成 `bind:port:container_port`；verify 也从此地址访问。没有统一的应用 `HTTP_PORT` 环境变量。 |
| `container_port` | 必填；模板 `8000` | 容器 Uvicorn 端口；宿主端口可不同。 |
| `entry` | 必填；本组件为 `investigation_http.main:app` | 不能换成通用 API 或内部阶段入口。 |
| `memory` | 必填；模板 `2g` | Compose `mem_limit`。当前管理器无独立 CPU/pids profile 字段。 |
| `tmpfs` | 必填；模板 `/tmp:rw,nosuid,nodev,size=128m,mode=1777` | 只读 rootfs 下的临时区，不存持久日志或业务原件。 |
| `buildkit` | 必填布尔；模板 `false` | 转为构建进程 `DOCKER_BUILDKIT`。 |
| `build_timeout_seconds` | 必填；模板 `300` 秒 | 构建子进程时限。 |
| `startup_timeout_seconds` | 必填；模板 `50` 秒 | start 的就绪轮询期限；不是整个请求/模型时限，也不能证明业务完成。 |
| `replace_existing` | 有默认 `false` | true 时检查同名旧容器镜像及端口绑定；不会自动回退。 |
| `expected_operations` | verify 必填；由本版合同生成 | SOC method/path 数量；不能沿用历史 80/82 等固定数量。 |
| `expected_openapi_file` | 程序允许省略；完整交付应提供包内相对路径 | 比较除 `info`/`servers` 外的完整合同，另核 release；单独数量相等不等于合同相等。 |

`package --output` 必须指向新的输出目录。管理器生成 `profile.json`、`manifest.json`、Dockerfile 和源码 tar；`prepare` 再生成 `compose.json`、`before.json`。Dockerfile 最终用户为 `10001:10001`；容器命令固定为 Uvicorn `--host 0.0.0.0 --workers 1`，端口来自 profile。只读 rootfs、`cap_drop: ALL`、`no-new-privileges`、`restart: unless-stopped` 是该入口固定行为，不存在相应的自由 JSON 覆盖字段。

### 2.2 私密环境、PG 和挂载字段

| 精确字段 | 要求 / 默认 | 校验与生效 |
| --- | --- | --- |
| `environment` | 必填对象 | 非秘密字符串环境覆盖项；覆盖私密 JSON 同名键。布尔写为字符串 `true`/`false`，不能写 JSON 布尔。 |
| `runtime_environment_file` | 完整包条件必填；绝对文件路径 | 主机上的受控 JSON；本入口只读取所选文件，不将实际值放入公开文档。 |
| `database` / `database_host` / `database_port` | 显式运行方式必填 | `prepare` 要求两条 URL 的数据库、主机和显式端口都与这三项相同；`database` 写入 `SOCAI2_SERVICE_DATABASE_NAME`。 |
| `postgres_sslmode` | 显式运行方式必填；模板 `require` | 仅在 URL 未提供 `sslmode` 时补入；不是覆盖显式 TLS 选择。 |
| `runtime_mounts` | 完整包方式必填数组，可按实际需要配置 | 每项精确使用 `source`、`target`、`sha256`；源为已有绝对普通文件，目标绝对且不重复；核摘要后只读挂载。策略、上下文、湖查询和日志 profile 必须在容器内可读。 |
| `logging_directory_mount` | 启用文件日志时必填 | 仅 `source`、`target`；源是已有绝对目录，服务用户可写；目标必须等于日志 profile 的 `directory`。这是单独的持久可写挂载。 |
| `mount_sources` | 仅旧继承模式使用；有默认 `{}` | `target → {source, sha256}`；替换已有只读挂载来源。完整包已要求独立运行环境，不能用此旧模式省掉本批显式配置。 |

需区分两层必填：应用在开启 `SOCAI2_CASE_API_ENABLED` 或 `SOCAI2_STAGE_EXECUTION_ENABLED` 时才建立写池；但 `manage.py` 的显式运行方式**无论写开关是否开启，都要求私密 JSON 含读、写两条 URL**并核同一目标。不能按应用的条件必填规则删掉管理器所需字段。

`manage.py local` 另需 `private_environment`、`python`、`app_directory`、`log_file`、`pid_file`，路径按仓库根解析（绝对路径保留）；仍显式提供 `database`、`release`、`entry`、`bind`、`port`。它启动一个本机 Uvicorn 进程，不读取 Docker 挂载字段，不是远端 Compose 发布替代品。

## 3. HTTP 进程环境：读写连接与能力开关

来源：[独立 lifespan](../../services/api/investigation_http/adapters/runtime.py)、[服务装配](../../services/api/investigation_http/adapters/services.py)、[Settings](../../services/api/app/core/config.py)、[读库](../../services/api/app/db/database.py)、[写库](../../services/api/app/db/case_database.py)。

| 精确环境变量 | 部署要求；源码默认 / 公开模板 | 作用 |
| --- | --- | --- |
| `DATABASE_URL` | 必填实际 PG URL；共享 Settings 存在开发占位默认，正式部署不得使用它 | 通用 GET/业务读取连接。明确 host、port、database、账号及编码后的凭据；不在文档中记录连接值。 |
| `SOCAI2_CASE_DATABASE_URL` | 应用写能力条件必填；源码默认空；显式管理器总是要求 | 独立写池；主体 host/port/database 必须与读库相同，可用不同账号。 |
| `SOCAI2_SERVICE_DATABASE_NAME` | 必填非空；源码缺省为空 | 管理器从 `database` 生成；启动既核 URL 又查询读池及必要写池的 `current_database()`。 |
| `DATABASE_POOL_SIZE` | 有默认 `20`；历史 HTTP 模板 `5` | **每池**基础容量。 |
| `DATABASE_MAX_OVERFLOW` | 有默认 `10`；历史模板 `5` | **每池**额外连接数；读写均启用时要分别预算，不能把模板“5”当总连接或调查任务并发。 |
| `DATABASE_POOL_RECYCLE_SECONDS` | 有默认、模板均 `300` 秒 | 连接回收时间，另固定 `pool_pre_ping=True`。 |
| `SOCAI2_CASE_API_ENABLED` | 有默认 `false`；历史模板 `true` | 业务写入、任务受理及相关 Case 操作门禁；不启动消费者或执行器。 |
| `SOCAI2_PAGE_READ_ENABLED` | 有默认 `false`；历史模板 `true` | 页面列表/详情及相应读能力。Case GET 装配允许 CASE_API 或 PAGE_READ 开启，不能把两者理解成所有路由完全独立的开关。 |
| `SOCAI2_ANALYSIS_READ_ENABLED` | 有默认 `false`；历史模板 `true` | 分析、任务、Run 及原件读取。 |
| `SOCAI2_STAGE_EXECUTION_ENABLED` | 有默认、历史模板均 `false` | 独立 `main.py` 未挂载 `stage_execution.router`；设 true 不是启用同步执行的方法，且会触发写库启动校验。 |
| `SOCAI2_HTTP_CONTEXT_FILE` | 必填绝对路径，无默认 | 启动加载下述业务上下文。 |
| `SOCAI2_HTTP_RELEASE` | 有默认 `2.0.0`；发布由工具生成 | OpenAPI 版本标识，不能据标识单独判断已加载源码。 |
| `ENVIRONMENT` / `ENV` | 有默认 `development`；历史模板使用 `test` | 环境/日志行为；Settings 会协调两者，明确冲突时偏向 `ENVIRONMENT`。不据名称自动选择 PG。 |
| `DEBUG` | 有默认、模板均 `false` | SQLAlchemy echo；与模型或任务成功状态无关。 |
| `AISOC_CORS_ORIGINS` | 部署跨域访问时显式填写；无指定则用开发来源集合 | 逗号分隔。优先于旧别名 `CORS_ORIGINS`；均未设时仅 localhost/127.0.0.1 的 3000/3001 开发来源。不是调用者鉴权。 |
| `AISOC_ENV` / `APP_ENV` | 可选的 CORS 环境判定别名 | CORS 判定顺序 `AISOC_ENV → ENVIRONMENT → APP_ENV`；生产环境拒绝通配 origin 与凭据同开。通常统一提供 `ENVIRONMENT`，不引入互相矛盾的别名。 |
| `AISOC_DEV_AUTH_BYPASS` | 保持未开启；历史模板 `false` | 独立 lifespan 对 `true/1/yes` 明确拒绝启动；可信上下文不依赖此绕过。 |
| `AISOC_STARTUP_SCHEMA_MIGRATIONS` | 历史 HTTP 模板 `false`；共享 Settings 默认 `true` | 独立 lifespan **不调用迁移器**；提供该变量不能替代显式增量部署，也不证明迁移已执行。 |
| `PYTHONPATH` / `PYTHONDONTWRITEBYTECODE` | 包模板 `/app` / `1` | 源包导入及只读镜像运行；按镜像布局显式选择。 |

PG URL 可规范化 `postgres://`、`postgresql://` 为 `postgresql+asyncpg://`；也支持已准备驱动的 `postgresql+psycopg` / `postgresql+psycopg_async`。asyncpg 的 `sslmode=require` 被转换为加密但不验证 CA/主机名的 SSL context；其他识别模式另行传递，`channel_binding` 不按 libpq 字段透传。psycopg 分支保留其 URL TLS 参数。不要将 `require` 写成证书校验完成，也不要把 psycopg 参数套到 asyncpg。

当前读引擎对 asyncpg 固定连接 `timeout=15` 秒、`command_timeout=60` 秒；写池只调用公共 URL 规范化，**没有设置同样的 15/60 秒**。这些数字不是本版可调环境字段。SQLAlchemy 等待池连接的其他默认由随包依赖负责，本文不虚构相应 profile 参数。

### 3.1 可信业务上下文

加载器：[identity.py](../../services/api/investigation_http/adapters/identity.py)。JSON 恰好包含以下三个字段；无隐式身份，额外键、非法 UUID 或空名称导致启动失败。

| 字段 | 必填 / 类型 | 用途 |
| --- | --- | --- |
| `tenant_id` | 必填 UUID | 业务租户；与数据库、上游平台、dispatcher 的实际业务范围一致。 |
| `actor_id` | 必填 UUID | 保存操作的记录身份，需有对应有效业务记录。 |
| `actor_name` | 必填非空白字符串 | 记录名称，不是已认证访问者的证明。 |

本独立应用不提供登录路由，也不验证平台 Token/角色；平台负责其用户入口。这里没有独立 JWT secret 或用户凭据文件选择器。不要把平台 bridge 的认证配置复制成该服务不存在的字段。

## 4. HTTP 文件选择器和全部查询/保存策略字段

这些环境变量选择文件，不是 JSON 字段本身。对于允许包内默认文件的选择器，完整源码包必须携带对应 JSON/SQL，缺资源不能用旧包补算。指定外部文件时部署统一使用可读绝对路径；其中标为“源码强制绝对”的路径加载器会明确拒绝相对路径。

| 选择器 | 缺省行为 / 条件 | 模板或包内文件；加载器 |
| --- | --- | --- |
| `SOCAI2_RUN_RECORDS_CONFIG_FILE` | Run/原件目录能力必填，源码强制绝对 | [run-records.json](../../deploy/http-service/run-records.json)；[run_records.py](../../services/api/app/socai2/run_records.py) |
| `SOCAI2_ANALYSIS_TASKS_CONFIG_FILE` | 任务读取/受理必填，源码强制绝对 | [analysis-tasks.json](../../deploy/local-investigation/analysis-tasks.json)；[analysis_task_policy.py](../../services/api/app/socai2/analysis_task_policy.py) |
| `SOCAI2_CASE_ALLOCATION_CONFIG_FILE` | Case 分配/关系读取必填，源码强制绝对 | [case-allocation.json](../../deploy/local-investigation/case-allocation.json)；[case_allocation_policy.py](../../services/api/app/socai2/case_allocation_policy.py) |
| `SOCAI2_MANAGEMENT_CONFIG_FILE` | 未设时读同模块 `subject_management.json` | [模板](../../services/api/app/socai2/subject_management.json)；[加载器](../../services/api/app/socai2/subject_management.py) |
| `SOCAI2_EXPORT_CONFIG_FILE` | 未设时读同模块 `list_export.json`；启动就校验 | [模板](../../services/api/app/socai2/list_export.json)；[加载器](../../services/api/app/socai2/list_export.py) |
| `SOCAI2_EXPLORATION_CONFIG_FILE` | 未设时读同模块 `exploration-query.json` | [模板](../../services/api/app/socai2/exploration-query.json)；[加载器](../../services/api/app/socai2/exploration_matching.py) |
| `SOCAI2_EXPLORATION_STATE_CONFIG_FILE` | 未设时读同模块 `exploration-state.json` | [模板](../../services/api/app/socai2/exploration-state.json)；[加载器](../../services/api/app/socai2/exploration_state.py) |
| `SOCAI2_ALERT_REVIEW_CONFIG_FILE` | 未设时读同模块 `alert-review-query.json` | [模板](../../services/api/app/socai2/alert-review-query.json)；[加载器](../../services/api/app/socai2/alert_review.py) |
| `SOCAI2_ALERT_HOST_CONFIG_FILE` | 未设时读同模块 `alert-host-query.json` | [模板](../../services/api/app/socai2/alert-host-query.json)；[加载器](../../services/api/app/socai2/alert_hosts.py) |
| `SOCAI2_OWNER_DIRECTORY_PROFILE_FILE` | 人员目录读取必填，源码强制绝对；缺失明确不可用 | [owner-directory.example.json](../../deploy/http-service/owner-directory.example.json)；[owner_directory.py](../../services/api/app/socai2/owner_directory.py) |
| `SOCAI2_SUBJECT_RISK_CONFIG_FILE` | Case 创建初始化风险时必填，源码强制绝对；GET 不初始化 | [subject-risk.json](../../deploy/local-investigation/subject-risk.json)；[subject_risk.py](../../services/api/app/socai2/subject_risk.py) |
| `SOCAI2_INVESTIGATION_POLICY` | 使用调查政策的核心读写/合同路径时必填，源码强制绝对 | [runtime_policy.py](../../services/api/app/socai2/runtime_policy.py)；沿选定的完整同版 TOML，不另造 HTTP 简化 policy。首次加载后进程缓存。 |

### 4.1 分页、任务周期与容量

下表数值来自上述公开 JSON，不是实际环境观察。**所有列出的 JSON 字段均须存在，无字段值默认**；文件路径有默认不等于文件内容可缺项。

| 文件 / 精确字段 | 模板值 | 约束、单位和意义 |
| --- | --- | --- |
| `run-records.json.default_limit` | `50` | 正整数，≤ `max_limit`；未传 limit 的单页条数。 |
| `run-records.json.max_limit` | `100` | 正整数；单页上限，不截断完整历史。 |
| `analysis-tasks.json.retry_limit` | `1` | 非负整数；确定可重试失败的额外次数，不是未知执行的自动重派许可。 |
| `analysis-tasks.json.retry_delay_seconds` | `60` | 非负整数秒。 |
| `analysis-tasks.json.automatic_window_seconds` | `604800` | 正整数秒，7 天资格窗口，不是 HTTP 时限。 |
| `analysis-tasks.json.incident_check_interval_seconds` | `14400` | 正整数秒，4 小时；由调度处理，HTTP 不周期扫描。 |
| `analysis-tasks.json.case_check_interval_seconds` | `21600` | 正整数秒，6 小时；同上。 |
| `analysis-tasks.json.default_limit` / `max_limit` | `50` / `100` | 正整数，默认≤上限；任务列表分页。 |
| `case-allocation.json.case.max_alerts` | `100` | 正整数；每案容量，不是整个系统告警总量。 |
| `case-allocation.json.source_page_size` | `200` | 正整数；来源内部分页。 |
| `case-allocation.json.default_limit` / `max_limit` | `50` / `100` | 正整数，默认≤上限；关联 Case 分页。 |
| `subject_management.json.max_batch_items` | `100` | 正整数；人工管理单批对象上限。 |
| `list_export.json.max_rows` | `10000` | 正整数；单次 CSV 行数上限。 |
| `list_export.json.max_bytes` | `16777216` | 正整数字节，16 MiB；单次 CSV 输出上限。 |
| `list_export.json.statement_timeout_ms` | `30000` | 正整数毫秒；导出事务的 SQL 语句时限。 |
| `exploration-query.json.default_window_hours` | `24` | 数值且非布尔，`0 < 值 ≤ 8760`；候选查询默认窗口。 |
| `exploration-state.json.max_snapshot_bytes` | `4194304` | 正整数字节，4 MiB；保存图快照上限。 |
| `exploration-state.json.max_expanded_links` | `1000` | 正整数；保存的展开关系上限。 |
| `alert-review-query.json.default_lookback_days` | `30` | 数值且非布尔，`0 < 值 ≤ 3650`；相似历史默认回看天数。 |
| `alert-host-query.json.display_limit` | `7` | 整数 1–100；同主机近期告警显示数量。 |

Run limits、任务 policy、Case allocation、export 的加载器拒绝缺项/多余字段；其他简单查询加载器不全部执行精确键集合检查，不能把所有 JSON 都描述成同一种校验器。HTTP 的列表筛选、排序、游标以及附件/评论/人工任务等 DTO 限制仍是请求合同，不额外增加部署文件。

### 4.2 人员目录与主体风险

| 文件 / 精确字段 | 要求与模板 | 约束 |
| --- | --- | --- |
| owner `tenant_id` | 条件必填；按部署填写 UUID | 与所读租户一致。 |
| owner `user_ids` | 条件必填；非空 UUID 数组 | 已映射人员集合；模板身份不能作为生产默认。目录读取既有 `public.users` 的 SpiritHub 不可登录投影，不创建人员。 |
| risk `schema_version` | 条件必填；`socai2.subject-risk-policy.v1` | 固定合同标识。 |
| risk `version` | 条件必填；公开模板 `severity-priority-20261118-v1` | 非空白版本名；保留政策版本来源。 |
| risk `unknown_initial_severity` | 条件必填；模板 `medium` | 使用现行 Severity 枚举。 |
| risk `priority_by_severity.info` | 条件必填；模板 `10` | 严格整数 0–100。 |
| risk `priority_by_severity.low` | 条件必填；模板 `30` | 同上。 |
| risk `priority_by_severity.medium` | 条件必填；模板 `50` | 同上。 |
| risk `priority_by_severity.high` | 条件必填；模板 `75` | 同上。 |
| risk `priority_by_severity.critical` | 条件必填；模板 `95` | 同上；不能借此追改已有风险原件。 |

人员目录请求的 `limit` 默认 50、上限 200，`offset` 默认 0、上限 100000，`q` 最长 200；这是 [OwnerDirectoryQuery](../../services/api/app/socai2/owner_directory.py) 的请求约束，不能通过新增 profile 键改变。风险具体类型见 [subject_risk_contracts.py](../../services/api/app/socai2/subject_risk_contracts.py)。

## 5. HTTP 湖查询：额外的 ClickHouse 连接与限额

当前外部应用已挂载湖查询路由；旧配置字典的环境列表未覆盖这组字段。读取路径为 [LakeReadBackend](../../services/api/investigation_http/adapters/lake.py) → [LakeQueryProfile/LakeQueries](../../services/api/app/socai2/lake_queries.py) → [独占查询连接](../../services/api/app/db/clickhouse_owned.py)。它不是旧通用 API 的任意 SQL 接口。

| 精确环境变量 | 源码默认 / 部署要求 | 说明 |
| --- | --- | --- |
| `SOCAI2_LAKE_QUERY_PROFILE_FILE` | 默认空；湖查询条件必填 | 选择下述 JSON；未配置返回明确不可用。 |
| `CLICKHOUSE_HOST` | 共享默认 `localhost`；启用时明确实际主机 | 使用 native driver 连接，不是 HTTP URL。 |
| `CLICKHOUSE_PORT` | 共享默认 `9000`；部署确认 | native 端口，不能用 HTTP 端口替代。 |
| `CLICKHOUSE_DATABASE` | 共享默认 `aisoc`；部署确认 | 必须等于查询 profile 的 `database`。 |
| `CLICKHOUSE_USER` / `CLICKHOUSE_PASSWORD` | 默认 `default` / 空；按目标供给 | 凭据仅放受控环境；本文不规定真实账号。 |
| `AISOC_DISABLE_CLICKHOUSE` | 默认 `false` | true 或空 host 时独占连接拒绝使用湖；不是用来表示“查空”。 |

公开模板：[query.example.json](../../deploy/aisoc21/lake-query-3f/query.example.json)。以下字段全部条件必填、无 JSON 值默认，额外键拒绝。

| 精确 JSON 路径 | 模板值 / 部署填写 | 校验与意义 |
| --- | --- | --- |
| `version` | `socai2.lake-query.v1` | 精确版本匹配。 |
| `database` | 模板 `aisoc`；按部署选定 | 与环境变量相等，合法数据库标识。 |
| `scopes` | 非空数组；按已批准来源填写 | 同一规范化 scope 不重复。 |
| `scopes[].tenant_id` | UUID | 精确租户范围。 |
| `scopes[].source_namespace` | 字符串，长度≤512 | 与来源映射一致；不为测试样例扩展匹配。 |
| `scopes[].mapping_version` | `spirithub-ocsf-lake-v1` 或空 | 与 source 的非空性一致；空 source/空 mapping 是显式旧来源范围，不是通配所有来源。 |
| `default_page_size` / `max_page_size` | `20` / `100` | 正整数，默认≤上限。 |
| `max_window_seconds` | `34560000` | 正整数秒，400 天；最大查询时间跨度。 |
| `max_result_bytes` | `67108864` | 正整数字节，64 MiB；结果上限，超限不能冒充完整。 |
| `transport.query_timeout_seconds` | `30` | 有限数值且≥1；查询执行时限。 |
| `transport.connect_timeout_seconds` | `5` | 有限正数秒；同时用于 driver 的同步请求等待。 |
| `transport.send_receive_timeout_seconds` | `30` | 有限正数秒；收发时限。 |
| `transport.close_timeout_seconds` | `5` | 有限正数秒；收尾观察时限，超出仍等待所属线程结束，不保证整个 HTTP 请求立刻返回。 |

该路径固定 `disable_reconnect=True`，每次查询独占连接，使用配置的 transport，并下发 `readonly=2`、结果行数/字节限制及 `result_overflow_mode=throw`。[公共查询常量](../../services/api/app/db/clickhouse.py)还固定 `max_memory_usage=1073741824`、`max_threads=4`、`max_network_bandwidth=268435456`；没有对应本版 profile 选择器。公共默认的 `max_execution_time=30` 和 `max_result_rows=100000` 在此路径分别被实际查询时限和本次读取行数覆盖，不能把它们误写成独立 HTTP 湖查询的最终固定上限。该连接构造没有暴露 TLS `secure`/CA 字段，不虚构可用配置。

## 6. HTTP 文件日志、持久路径与固定时限

加载器：[logging.py](../../services/api/app/core/logging.py)、[operational_logging.py](../../services/api/app/core/operational_logging.py)；模板：[operational-logging.example.json](../../deploy/local-investigation/operational-logging.example.json)。

| 配置 | 要求 / 默认或模板值 | 用途 |
| --- | --- | --- |
| `SOCAI2_LOGGING_PROFILE_FILE` | Settings 默认空；启用文件日志时绝对路径必填 | 启动先读取。无文件配置时只有原控制台路径，不能声称有持久日志。 |
| `LOG_LEVEL` | 默认 `INFO` | 未选文件 profile 时的控制台级别；选择文件 profile 后以其 `level` 为准。 |
| `AISOC_ACCESS_LOG` | 仅字符串 `1` 开启 | Uvicorn access 级别 INFO；其他情况 WARNING。 |
| `service` / `instance` | JSON 必填；模板 `socai2-analysis` / `primary` | `[A-Za-z0-9_.-]+`；HTTP 应选择其实际服务/实例标识。 |
| `directory` | JSON 必填绝对目录；模板 `/app/logs` | 与 `logging_directory_mount.target` 精确一致；可写持久挂载，不是 tmpfs。 |
| `level` | JSON 必填；模板 `INFO` | 仅 `DEBUG/INFO/WARNING/ERROR/CRITICAL`。 |
| `format` | JSON 必填；`json` | 逐行 JSON。 |
| `max_bytes` | JSON 必填正整数；`20971520` | 每个进程日志文件的轮转阈值，20 MiB。 |
| `backup_count` | JSON 必填正整数；`10` | 每进程保留备份数；还要考虑当前文件和实际进程数量。 |

JSON 精确七个字段，额外键拒绝。文件名为 `<service>.<instance>.<pid>.jsonl`，目录创建模式 0700、文件创建模式 0600；挂载源需事先允许实际运行用户写入。文件写失败只报一次受控错误，不重试业务。启动日志配置和成功访问 HTTP 都不等于文件持久读回已经验证。

其他时限属于当前源码固定值：`manage.command` 默认 60 秒；verify 的 `/readyz` 连接等待 5 秒、`/openapi.json` 10 秒；start 重试间隔 1 秒。它们与 profile 的 `startup_timeout_seconds` 不是同一个参数，也不是可在 JSON 中任意加键覆盖的配置。HTTP 没有统一配置化的每请求总时限、`limit_concurrency` 或上传目录；附件接口只保存外部文件的关联元数据，实际文件存储归平台。

## 7. 可选工作台的三份运行配置

模块版本在该提交为 `0.6.2`。启动入口 [__main__.py](../../services/investigation_test/__main__.py) 只接收：

```text
python -m investigation_test serve --config <service.json>
  [--upstream-config <upstream.json>] [--viewer-config <viewer.json>]
```

`--config` 必填；另两份分别启用 HTTP GET 代理和静态页面，缺省不启用。三类模型沿 [Record](../../services/investigation_test/models.py) 严格类型、拒绝额外字段。启动不会创建账本、调用模型、连接数据库或执行测试。

### 7.1 service.json：监听与账本容量

加载器 [Config](../../services/investigation_test/config.py)，模板 [read-only.example.json](../../deploy/investigation-test/read-only.example.json)。九项全部必填、没有字段默认。

| 精确字段 | 模板值 / 部署供给 | 限制及用途 |
| --- | --- | --- |
| `ledger_root` | 按环境供给持久目录；模板使用包外 `.local` 路径 | 非空路径，相对路径按配置文件目录解析；GET 不创建目录。只读 serve 与显式 publish 的写入职责分开。 |
| `environment_label` | 按环境供给 | 标识符以字母/数字开头，随后可含字母、数字、点、下划线、短横线；总长≤96。 |
| `host` | 模板 `127.0.0.1`；部署确认 | 非空字符串，传给 Uvicorn；容器内与宿主绑定另行配置。 |
| `port` | 模板 `14178`；部署确认 | 整数 1–65535；**没有 4177 默认**。 |
| `default_limit` / `max_limit` | `50` / `100` | 正整数，默认≤上限；账本分页。 |
| `max_document_bytes` | `4194304` | 正整数字节，4 MiB；账本 JSON 文档，不是业务调查输入限额。 |
| `max_evidence_bytes` | `16777216` | 正整数字节，16 MiB；每份登记账本证据，不限制上游原件代理流。 |
| `max_cursor_bytes` | `2048` | 正整数；账本游标容量限制。 |

本地 `publish --config --document --expected-revision` 是另一显式 CLI，可写账本但不执行调查。serve 只读挂载已有账本/证据；更换镜像不覆盖状态目录。容量字段不是磁盘总量配额，代码没有自动清理历史账本的保留天数字段。

### 7.2 upstream.json：单环境只读代理

加载器 [UpstreamConfig/ReadProxy](../../services/investigation_test/proxy.py)，模板 [upstream.example.json](../../deploy/investigation-test/upstream.example.json)。以下十项在启用代理时全部必填、无字段默认。模板含历史连接/合同指纹，应重新绑定本次选定的调查 HTTP，不能直接部署其旧候选地址。

| 精确字段 | 模板值 / 部署供给 | 限制及用途 |
| --- | --- | --- |
| `environment_label` | 按环境供给 | 必须等于 service 配置。 |
| `tenant_id` | 实际上游 UUID | 仅记录绑定身份；代理不会添加租户头或替用户切租户。 |
| `base_url` | 实际调查 HTTP origin | 仅 HTTP(S)，有主机，无用户名/密码、非根路径、query 或 fragment；不来自浏览器参数。 |
| `openapi_file` | 本次调查 HTTP 合同文件 | 相对路径按 upstream 配置目录解析；必须随离线材料交付。 |
| `openapi_sha256` | 文件原字节 SHA-256 | 64 位小写十六进制；不匹配拒绝启动。 |
| `connect_timeout_seconds` | `5.0` | 正数秒；HTTP 连接等待。 |
| `read_timeout_seconds` | `30.0` | 正数秒；传给 httpx 的默认时限并单独覆盖 connect，含块读取等待；不是整个流/模型执行总期限。 |
| `max_connections` | `10` | 正整数；HTTP 上游连接池上限，不是调查任务并发。 |
| `max_keepalive_connections` | `5` | 非负整数，≤ `max_connections`。 |
| `chunk_bytes` | `65536` | 正整数；转发分块大小，不是响应总字节上限。 |

代理从固定 OpenAPI 仅提取 `/api/v1/socai2/` 下的 GET 和允许的查询参数，不转发浏览器 Authorization/Cookie，不接受任意上游 URL，不重试、不跟随重定向、不继承系统代理环境。它不能直接替代依赖登录认证的正式平台 API 代理。没有单独的认证 secret、Redis、PG 或模型配置项。业务原件按完整字节流转发；该层没有配置化响应总量上限，不能用账本 `max_evidence_bytes` 或 `chunk_bytes` 冒充该上限。

### 7.3 viewer.json：公共页面参数

加载器 [ViewerConfig](../../services/investigation_test/viewer.py)，模板 [viewer.example.json](../../deploy/investigation-test/viewer.example.json)。配置会经 `/viewer/config.json` 提供给页面，不应放连接或凭据。

| 精确字段 | 要求 / 模板 / 默认 | 限制及用途 |
| --- | --- | --- |
| `poll_interval_seconds` | 条件必填；模板 `5.0` | 有限正数秒；页面刷新间隔。 |
| `request_timeout_seconds` | 条件必填；模板 `30.0` | 有限正数秒；页面配置加载后的请求等待，独立于上游代理/模型时限。 |
| `page_size` | 条件必填；模板 `20` | 整数 1–100；启动要求≤ service `max_limit`，上游限额也要按对应合同对齐。 |
| `test_source_prefixes` | **有默认空数组**；模板 `["lyc"]` | 元素非空，符合 `[A-Za-z0-9][A-Za-z0-9._-]*`；页面来源分类，不改变业务匹配或生成新测试数据。 |

## 8. 工作台构建和 4177 发布清单的适用性

[build.py](../../deploy/investigation-test/build.py) 只构建/校验独立包，不部署。[package-build.json](../../deploy/investigation-test/package-build.json) 是历史组合示例，不能当当前实际发行清单；从固定源码生成新包时必须绑定本次完整源目录、合同、依赖及基础镜像。

| 精确构建字段 | 要求 / 示例 | 用途 |
| --- | --- | --- |
| `schema` | 必填 `socai2.test-package.v1` | 构建格式。 |
| `release` | 必填 | 合法发行标识，输出已存在就拒绝。 |
| `output_dir` | 必填 | 相对 build profile 目录解析的输出根。 |
| `source_roots` / `source_files` | 必填 | 源码树与显式文件集合；拒绝越界、缺失及符号链接，排除缓存；不能只交页面片段。 |
| `upstream_profile` | 必填 | 构建器读取所选 OpenAPI 文件和摘要并复制到包内；即使未来只启动账本模式，当前 build 格式仍要求此项。 |
| `image.base_tag` / `base_id` / `tag` | 必填 | 已准备基础标签、固定 `sha256:` ID、输出标签；实际基础镜像校验由交付流程执行。 |
| `image.platform` / `user` | 必填；历史模板 `linux/amd64` / `10001:10001` | 明确目标平台与运行身份。 |
| `image.workdir` / `config_mount` | 必填；模板 `/opt/investigation-test` / `/run/test-config` | 包目录和三份外部配置目录；默认 CMD 指向其下 `service.json`、`upstream.json`、`viewer.json`。 |
| `image.build_timeout_seconds` | 必填；模板 `300` | 镜像构建交付参数；`build.py` 本身生成 Dockerfile/包，不执行 Docker build。 |
| `acceptance_image` | 可选；省略不生成专用验收镜像 | 仅验收 CLI 镜像配置引用；不是只读工作台运行依赖，本轮不枚举或启用其 PG/Kafka/模型执行配置。 |

`image` 精确要求上表八个键；顶层只有上述七个必填键及可选 `acceptance_image`。工作台 Dockerfile 默认 `python -m investigation_test serve`，没有模型执行副作用。三份运行配置、匹配的调查 OpenAPI 和只读 ledger 应在容器路径下正确挂载；账本状态留包外持久目录。该组件没有接入 HTTP 的 `SOCAI2_LOGGING_PROFILE_FILE`，serve 日志沿 Uvicorn 控制台及选定容器日志设施；本版 Config 没有日志目录/轮转键。

仓库 [release-4177.json](../../deploy/investigation-test/release-4177.json) 是**历史运维清单**，不是 `Config.load`、`UpstreamConfig.load` 或 `build.py` 的运行配置格式。其字段可供重新填写发布材料时对照，但不能将它直接传给 `serve --config`，也不能认为读取该文件就会部署：

| 历史清单字段 | 类型 / 示例限额 | 当前交付应明确的内容 |
| --- | --- | --- |
| `schema` | `socai2.test-viewer-release.v1` | 清单类别。 |
| `ssh_target` / `container` / `network` | 字符串 | 本次连接目标、唯一容器及已有网络。 |
| `bind_host` / `bind_port` | 地址 / 整数；历史示例回环 `4177` | 宿主入口；与正式平台 Web 8080 分开。 |
| `container_host` / `container_port` | 地址 / 整数；历史示例 `0.0.0.0` / `14178` | 要与实际 service.json 对齐。 |
| `local_entry` | origin | 本机访问或显式转发入口；不自动建立隧道。 |
| `config_mount` / `ledger_mount` | 容器路径 | 外部配置与只读持久账本挂载。 |
| `memory` / `pids_limit` / `tmpfs` | 历史示例 `512m` / `128` / 64 MiB tmpfs | 发布时明确的容器容量；不是应用模型并发配置。 |
| `command_timeout_seconds` / `http_timeout_seconds` | 历史示例 `60` / `30` 秒 | 运维命令与读回时限，不是 serve 加载器参数。 |
| `startup_timeout_seconds` / `stop_timeout_seconds` | 历史示例 `30` / `15` 秒 | 运维停启时限。 |
| `environment_label` / `upstream_base_url` | 字符串 / origin | 同本次三份配置一致，不复制历史租户或候选地址。 |
| `deployment_root` / `release_parent` | 主机路径 | 独立发布记录与完整包目录。 |
| `state_root` / `state_source` / `old_site` | 主机路径 | 常驻账本、初次导入来源、保留的历史查阅资料；升级不清空或覆盖。 |
| `restart_policy` | 历史示例 `unless-stopped` | 容器策略，由实际部署入口落实。 |
| `previous_container` / `initial_state_import` | 字符串 / 布尔 | 明确旧实例及是否初次导入；不是自动恢复指令。 |

## 9. 并发、模型、Token 与容量的责任划分

| 所问限制 | 本文两个组件的实际配置 | 不能据此推断的内容 |
| --- | --- | --- |
| HTTP 请求处理 | 管理器固定一个 Uvicorn worker；PG 两池分别由 `DATABASE_POOL_SIZE/MAX_OVERFLOW` 控制 | 一个 worker 不等于一条并发请求；本版未暴露请求总并发 profile。 |
| 调查任务并发 | HTTP 仅提交/读取 PG 任务；相关生命周期 JSON 见 §4 | 不配置 Redis、不领取任务；dispatcher 的并发槽、锁、租户窗口归其独立 profile。 |
| 模型调用数、Token、单 Run 时间 | HTTP 与只读工作台均无自己的执行预算；HTTP 可能引用完整 `SOCAI2_INVESTIGATION_POLICY` 的合同/读写策略 | 不能将代理超时、连接池、分页或 CSV 限额当作模型调用/Token 预算；不因没有模型调用而把预算填为零。 |
| 完整模型 policy 的保留 | [runtime_policy.py](../../services/api/app/socai2/runtime_policy.py) 校验完整 TOML，包含 stage、model、tools、labels、views 及所选 IO 合同 | 不裁剪成只剩 HTTP 需要的两个字段。`single_model_timeout_seconds`、各阶段预算、`model.context_tokens/output_tokens/tokenizer` 等由执行器配置文档解释，HTTP 不新增同名独立开关。 |
| Redis | 本次 HTTP 装配和工作台没有直接 Redis 运行配置；任务受理适配器明确无 Redis 访问 | 共享 `Settings` 中的 `REDIS_URL/REDIS_POOL_SIZE` 不等于这里必须接 Redis；不能混入旧 API 的实时/队列配置。 |
| 原件、附件和日志 | 业务元数据/原件读取沿 PG 或湖；附件内容归平台；文件日志和工作台 ledger 分开持久化 | `max_prepared_bytes` 是模型视图限制，不是原件存储上限；`max_evidence_bytes` 只管账本证据。 |
| C5 派生图容量 | 完整调查 TOML 的 `views.max_graph_bytes` 必填，严格整数且大于 `16384` 字节；由 `graph_limit()` 读取 | 限制派生视图，原件独立保留；不是 HTTP 全部响应、数据库存储或工作台账本的统一上限。 |
| 工作台连接与页面刷新 | `max_connections`、`max_keepalive_connections`、`poll_interval_seconds`、`request_timeout_seconds` | 不创建新 Run，不恢复任务，不增加模型并发。 |

## 10. 相对旧文档的修正与本次核对范围

[HTTP CONFIGURATION.md](../../deploy/http-service/CONFIGURATION.md) 可继续作逐项背景索引，但其主表明确基于 2026-11-15 候选，不能照搬成该提交的在线配置。本次核对出的差异如下：

1. 池容量源码默认是 `20/10/300`，历史模板是 `5/5/300`；能力开关源码默认 false，模板显式 true。模板值不是可删字段的默认承诺。
2. 旧文档混有“lifecycle 挂载 1 天、20/30 秒、重试 5 秒”与公开 `analysis-tasks.json` 的“7 天、4/6 小时、重试 60 秒”；二者是不同选择文件，不是同一默认。本文仅列已核模板，实际值以本次显式挂载为准。
3. 旧表遗漏 `SOCAI2_SUBJECT_RISK_CONFIG_FILE` 及其风险字段；湖查询连接/profile/transport 也未列全。人员目录虽有后补说明，其 scope 字段和请求分页仍应分开。
4. 旧段落把 S6 文件日志称候选且未进入历史运行 profile。该提交确实已有文件日志加载能力；是否启用仍由配置及实际文件读回决定，本文不复用旧部署结论。
5. HTTP `stage_execution` 未挂入外部 main；设开关不能启用它。共享 Settings 的迁移默认、旧认证/Redis/模型变量也不能据包内存在就算作该独立应用的必需连接。
6. 工作台 README 的 W3 表只列三字段；当前 `ViewerConfig` 还有可省略的 `test_source_prefixes`，默认空数组、模板 `["lyc"]`。
7. 工作台 README 页首引用 `releases/workbench-d6-20261118-01` 的 release/build 文件，但这些路径不在本次固定提交树中；根 `package-build.json`、`release-4177.json` 也自述为历史示例。不能把文档中的“当前 r9”等字样当成可复现配置或当前部署证明，应交付本批新冻结包及实际外部配置。

本次仅做固定 Git 对象的字段/默认/模板/入口装配核对及本文件文档检查，不导入应用运行配置，不连接依赖、不运行模型或验收样本。现有业务功能、部署状态和数据质量不在此源码配置审计中重新判定。
