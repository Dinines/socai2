# 本机 SpiritHub 平台

服务使用指定工作树的 `backend`、已有的两份本机镜像和独立平台 PostgreSQL 卷。平台数据库只在 Compose 项目网络中可达。正式认证入口为 `spirithub.api.main:app`，数据库由 Alembic 建立。固定 Web Origin 是 HTTP 回环地址，SpiritHub 对 `production` 配置强制要求 HTTPS 和安全 Cookie，故本机选用 `development`，使用独立随机 JWT 密钥，保留同源校验和真实身份服务。此配置仅适合本机。

## 现有站点复验

在 socai2 根目录执行。检查规则只输出状态。不要展示私密文件、完整 Compose 配置、环境变量、请求正文或认证响应。

```sh
P=.local/validation/investigation-v2-site-20261212-01
D=deploy/local-investigation/product/platform
PY=.local/conda-envs/socai2/bin/python
docker compose --env-file "$P/platform.env" --env-file "$P/native.env" -f "$D/compose.yaml" -f "$D/compose.bridge.yaml" ps
"$PY" "$D/login.py" "$P"
"$PY" "$D/login.py" "$P" --via-web
```

`login.py` 默认直连本机平台 HTTP，加 `--via-web` 可在 Web 就绪后复验同源代理。两者均使用文件中的站点 Origin，检查未登录拒绝、登录、身份、调查读取权限、刷新、退出和退出后拒绝。只注销本次创建的会话。Docker 探针使用 `/api/v1/setup/status` 实际读取初始化状态。完整平台的 `/health/ready` 还会探测 [OpenSearch](#本机平台搜索依赖)。当平台启用了该依赖时，重建 API 前先处理共享网络命名空间的搜索容器。

两个容器均设置 `unless-stopped`。主机重启后沿用原容器、配置和平台卷。若手动停止了两者，可先按下方命令启动原平台库，再运行 `activate.py`。工作树代码、映射或上游变更并经对应负责人核对后，重新加载 API 也使用 `activate.py`。省略 `--war-room`、`--case-review` 和 `--case-task` 三个选项时恢复只读桥接。各项写入都需要单独选用对应文件。该命令只重建 API，会短暂中断本机平台连接。

```sh
docker compose --env-file "$P/platform.env" -f "$D/compose.yaml" up --pull never -d --wait platform-db
"$PY" "$D/activate.py" "$P"
"$PY" "$D/login.py" "$P"
```

## 本机平台搜索依赖

[启动回执](../../../../docs/operations/evidence/investigation-v2-platform-search-20261215-01/02.md) · [搜索服务覆盖](compose.search.yaml) · [镜像设置示例](search.example.env)

仅用于本机 4188 开发站。平台现有的 `opensearch_url` 指向容器自己的 HTTP 回环，`platform-search` 因此共享 `platform-api` 的网络命名空间。它沿用 SpiritHub 本机开发协议，在这个新单节点内关闭安全插件、演示配置和独立性能分析服务。HTTP 和节点传输只绑定 IPv4 回环，没有宿主机端口，不加入其他网络。不得把此配置用于共享站或外部可达的地址。独立卷 `platform-search-data` 随平台项目命名。只提供存储服务，不启动初始化导入、仪表盘或业务消费者。

沿用本页的 `P`、`D` 和 `PY`。本次受控目录如下。新机可按 `search.example.env` 创建权限 0600 的 `search.env`，目录权限 0700。唯一变量填写已导入的官方 OpenSearch 2.15.0、`linux/amd64` 镜像的完整 `RepoDigest`。核对本机镜像 ID、版本和架构，不能用另一项目的服务或卷代替。使用原有本机 Docker 上下文，确认 `platform-api` 已健康、当前平台网络命名空间没有其他共享者，回环的 HTTP、传输和辅助端口空闲，有足够的内存及磁盘。首次启动还须确认本项目专用卷名未占用。不要设置覆盖配置文件的同名环境变量。

```sh
Q=.local/validation/investigation-v2-platform-search-20261215-01/02
platform_search_compose() {
  docker --context orbstack compose --project-name investigation-v2-platform \
    --env-file "$P/platform.env" --env-file "$Q/search.env" \
    -f "$D/compose.yaml" -f "$D/compose.search.yaml" "$@"
}
platform_search_compose config --quiet
platform_search_compose up -d --no-deps --no-build --pull never --wait --wait-timeout 210 platform-search
platform_search_compose ps platform-search
```

覆盖只供定向操作 `platform-search`。完整平台的桥接和写入选项仍由原有启动配置维护，切勿用该组合整体重建服务。启动后核搜索容器共享的目标 ID 是当前平台 API，专用卷已挂载，监听增量仅含回环 HTTP 和传输。通过平台读取搜索健康、原证据存储探测和完整 `/health/ready`，从两个相邻网络核非回环不可达，再执行 `"$PY" "$D/login.py" "$P" --via-web`。保留启动前后原平台、Web、数据库和调查实例对照。

**恢复和停用。** 搜索实例采用 `unless-stopped`。Docker 引擎或平台 API 重启后先核网络命名空间仍一致、探针和同源读取正常。若要重建平台 API，先核当前实例归属和空闲，定向执行下方两条命令。它们只移除搜索容器，保留专用卷。按现役参数重建平台 API。待 API 的 `/health/live` 和 `/api/v1/setup/status` 均成功后，按上方命令定向启动搜索。确认已绑定新 API、沿用原卷，再核完整 `/health/ready` 和同源只读检查。若 ID 未变但网络命名空间已变化，也按此方式重新创建搜索容器。若需退回未启用搜索的状态，执行下方命令后不重新启动搜索，完整就绪将回到缺少证据存储的状态。不得清卷或重建其他项目。

```sh
platform_search_compose stop platform-search
platform_search_compose rm -f platform-search
```

## 可选的 War Room 人工办理

沿用以上变量，先确认本机 Docker 上下文和既有站点归属。依照 [04 的配置约定](../../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/04-bridge.md#03-装配)，在本批私密目录内按 [war-room.example.env](war-room.example.env) 建立 `war-room.env`。目录 0700，文件 0600。只填写 `SPIRITHUB_SOC_HTTP_WAR_ROOM_WRITE_ORIGIN`，完整复制已选 `native.env` 的 `SPIRITHUB_SOC_HTTP_BASE_URL` 值。保留原文件和 `users.json`，不设置 `SPIRITHUB_SOC_HTTP_TRUSTED_ORIGIN`。地址不得带路径、查询或凭据。

```sh
A=.local/validation/investigation-war-room-actions-20261213-01/03-deploy
"$PY" -B "$D/activate.py" "$P" --check
"$PY" -B "$D/activate.py" "$P" --war-room "$A/war-room.env" --check
```

`--check` 只核对文件和映射，并执行 `docker compose config --quiet`。第二条命令另核 `native-identity.json` 的原生用户、租户，再选择 [compose.war-room.yaml](compose.war-room.yaml)。覆盖仅给平台 API 增加一个变量，不新增挂载。现有受信 GET 不能自行开启写入。

### 装配前检查两项读取与五项写入

以 `/api/v1/socai2/cases/{case_id}/war-room` 为前缀。原有 War Room 主视图 GET 保持独立。按 [原三项合同](../../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/05-contract.md#路由与类型)、[按题发起合同](../../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/05.md)及[人工回应合同](../../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/05-replies.md#路由与字段)逐条核对原生 OpenAPI、关联树的 `backend/src/spirithub/soc/bridge_contract.json`、平台实际注册路由、`schemas/platform-api.v1.json` 和 Web 生成类型。平台负责限制路径和方法，不能把整个前缀设置成受信写入。

| 用途 | 方法与相对路径 | 核对重点 |
| --- | --- | --- |
| 办理选项 | `GET /actions` | 同案、租户和登录映射，`assignees` 由原生提供 |
| 提问 | `POST /questions` | 直接填写方向、可选目录或关联原题；建议可选。登记与首次分派一并保存，不触发调查 |
| 分派或清空 | `POST /questions/{question_id}/assign` | 独立分派版本 |
| 确认候选 | `POST /questions/{question_id}/confirm` | 题版、候选和必要核查 |
| 原题立即调查 | `POST /questions/{question_id}/investigate` | 仅 `operation_key` 和 `expected_version`。核 202 和同案任务回执，按题重读 `actions` 及已绑定任务。受理不代表执行或答复 |
| 回看人工回应 | `GET /replies` | 只接受 `limit`、`offset`。按返回的 `target` 区分整案判断修订或原题版本，`is_current` 标明目标是否仍为当前版 |
| 追加人工回应 | `POST /replies` | 只收 `operation_key`、`target`、`body`。回应整案判断或原题版本，作者和时间由服务端确定 |

前四项写入前读取同案 `actions` 核对身份。人工回应独立使用同案 `replies` 核对身份，不依赖可选目录、分派、候选或外部工具。只读模式可查回应，不能提交这五项写入。按 `reply_id` 和目标版本查回回应，需要时沿 `next_offset` 翻页，不发送目标过滤参数。结果未知先查回执，不自动重发。整案采用等其他写入不在此范围。

在原生、平台和页面分别交付并安排本机切换后，用第二条命令去掉 `--check` 定向重建平台 API。核对实际加载的工作树、只读挂载、健康和同源登录。若要关闭办理，使用第一条命令去掉 `--check`。此操作只切换平台配置，仍加载当前工作树，不回退源码或业务记录。

## 可选的整案复核

依照 [04 专用配置](../../../../docs/operations/evidence/investigation-war-room-review-20261213-01/04-bridge.md#03-配置交接)，在复核批次的独立私密目录中按 [case-review.example.env](case-review.example.env) 建立 `case-review.env`，目录 0700、文件 0600。文件只填写 `SPIRITHUB_SOC_HTTP_CASE_REVIEW_WRITE_ORIGIN`，值与原站私密 `native.env` 的 `SPIRITHUB_SOC_HTTP_BASE_URL` 完全一致。保留受信读取、租户与原只读用户映射。不更改原 `war-room.env`，不启用 `SPIRITHUB_SOC_HTTP_TRUSTED_ORIGIN`。

沿用上文的 `PY`、`D`、`P` 和 `A`。以下两条命令仅做文件、绑定和 Compose 配置检查。第一条只选择整案复核，第二条保留原有 War Room 五项办理并附加整案复核。[专用覆盖](compose.case-review.yaml)只给平台 API 增加一个环境变量。

```sh
R=.local/validation/investigation-war-room-review-20261213-01/03-prepare
"$PY" -B "$D/activate.py" "$P" --case-review "$R/case-review.env" --check
"$PY" -B "$D/activate.py" "$P" --war-room "$A/war-room.env" --case-review "$R/case-review.env" --check
```

按 [05 整案合同](../../../../docs/operations/evidence/investigation-war-room-review-20261213-01/05-contract.md)核对两项操作。前缀为 `/api/v1/socai2/cases/{case_id}`。两条 POST 不接收查询参数，均先以同案 `GET /war-room/replies?limit=1` 对照案件、登录映射的调查用户及租户。与原生固定上下文不符时停止提交。

| 路径 | 操作与读回 |
| --- | --- |
| `POST /assessments` | 人工判断提交操作键、当前判断和范围版本、判定、正文和理由。核回执前后版，再读详情及判断历史，保留原 AI 来源 |
| `POST /results/{result_id}/adopt` | 复用原采用入口。先读取该结果的 `adoption-preview`，明确选择后携预览凭据、操作键、理由与必要确认。核返回结果和判断版本，刷新详情及历史。只查看或保留人工版不提交 |

原办理配置单独加载时，这两项写入仍关闭。启用前先核原生增量迁移、人工判断保护和实际 HTTP 版本，复核平台候选指纹与现场基线。仅在安排切换时，按需选用上面的组合并去掉 `--check`。若要关闭复核而保留原办理，使用上一节只带 `--war-room` 的命令。配置切换不会撤回已保存的判断。

## 可选的人工任务写入

默认关闭。沿用上文变量，在本批私密目录按 [case-task.example.env](case-task.example.env) 建立 `case-task.env`，只填本机已选 `native.env` 中的 `SPIRITHUB_SOC_HTTP_BASE_URL`。目录 0700，文件 0600。独立的 [compose.case-task.yaml](compose.case-task.yaml) 只启用新建任务 E38 和编辑任务 E40，已有凭据的用户保留原凭据通道。平台核验登录与调查写权限，再对无凭据绑定使用本案受信身份核验和原生回执校验。新建关联任务额外提交原题号与题版。普通任务不带上述字段。任务更新不改来源。

```sh
T=.local/validation/investigation-v2-manual-questions-20261214-01/02
"$PY" -B "$D/activate.py" "$P" --war-room "$A/war-room.env" --case-review "$R/case-review.env" --case-task "$T/case-task.env" --check
```

检查完成后，在同版本本机切换窗口去掉 `--check` 加载。仅撤销任务写入时保留原两个办理文件，省略 `--case-task`。验证普通任务、问题核实任务与反馈读回，确认旧题版可追溯，其他平台写入路径仍受限。

## 仅首次部署

沿用上面的目录变量。前提是平台项目和卷未被其他站点占用，P 已创建且仅所有者可访问。先核对 `platform.example.env` 的镜像摘要、工作树、端口、Origin 和 Docker 网络。所有私密路径都在 Git 忽略目录 P。生成器只新建一次 `platform.env`，已有文件会保留。

```sh
set -e
umask 077
"$PY" "$D/prepare.py" "$P"
docker compose --env-file "$P/platform.env" -f "$D/compose.yaml" up --pull never -d --wait platform-db
docker compose --env-file "$P/platform.env" -f "$D/compose.yaml" run --rm --no-deps -T platform-api alembic -c backend/alembic.ini upgrade head > "$P/platform-migrate.log" 2>&1
docker compose --env-file "$P/platform.env" -f "$D/compose.yaml" up --pull never -d --wait platform-api
"$PY" "$D/login.py" "$P" --initialize
```

这一阶段只向回环地址提供登录。初次设置由 `GET /api/v1/setup/status` 判断，未初始化且没有既有凭据或用户交接文件时才调用 `POST /api/v1/setup/administrator`。随机登录凭据存于 `platform-login.json` 供总协调本机验收。经登录读回的 ID 单独交付到 `platform-user.json`。已初始化时只复用既有凭据，脚本没有改密、删库或重置步骤。

等 04 校验映射并写入 `bridge-ready`、05 提供 `native.env` 后执行上面的 `activate.py` 和 `login.py`。只有最终 API 加入原站网络。它只读挂载 `users.json`，按 `native.env` 选择上游地址、租户和受信 GET 开关。平台进程启动时才读取映射。不要只用基础 Compose 文件重新启动已接入产品网络的 API，这会移除桥接配置。
