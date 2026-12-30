# 本机产品站的原生调查 HTTP

本机叠加文件通过 `SOCAI2_POSTGRES_JIT: "off"` 关闭调查 HTTP 的 asyncpg 读写连接的 JIT，未设置时沿用数据库默认策略。

## 事件更新与案件核验

本机载入第 10 步代码时先备份目标库，按实际登记的版本增量升级至 146。使用对应库的安装配置运行 `deploy/database/install_reader.py verify --profile <配置文件>`，另核 146 已登记。老版本的安装器校验通过不能证明升级已完成。

在本机现用 Compose 文件之后叠加 [compose.updates.yaml](compose.updates.yaml)。在私密环境配置文件里将 `NATIVE_ANALYSIS_TASKS_CONFIG` 和 `NATIVE_MEMBERSHIP_CONFIG` 分别指向本机任务、归并配置的绝对路径。选择与接入、调度相同的配置。本机示例见 [analysis-tasks.json](../../analysis-tasks.json) 和 [membership.example.json](../../membership.example.json)。只读挂载覆盖容器旧配置和缺字段的配置定义，沿用现有身份与访问设置。先执行 `docker compose config --quiet` 检查叠加后的配置，再按本站原服务名定向装载。不要因此启动消费或调度。

SpiritHub 使用 [两个更新查询的合同分片](../../../../docs/integration/change-updates.openapi.json) 对齐。匹配的工作树支持 `scripts/sync_socai2_contract.py --change-updates <分片路径> --check`。平台与 Web 应选择同版源码，并核对登录、刷新、事件和案件读取。换版时的实测和适用边界见[本机联调记录](../../../../docs/operations/evidence/inflight-updates-r4b-local-20261230-01/README.md)。

原站缺少 War Room GET 时，使用本目录单独启动 `investigation_http.main:app`。Compose 只声明这一个服务，复用 [本机配置](local.env) 指定的 Docker 网络和原调查 HTTP 的本地镜像、运行用户、`http.env`、业务上下文与数据库。源码直接只读挂载本工作树的 `services/api/investigation_http` 和 `services/api/app/socai2`。数据库映射单独只读挂载同版的 `services/api/app/models/socai2.py`，保留镜像内其余模型文件。站点配置仅挂载原服务环境引用的文件。原站、Docker 网络和工作树须保留。

## 准备和启动

在 socai2 根目录操作。先确认原站健康并核对已有服务，原服务已支持所需读取时直接复用。以下命令仅供[本次独立服务](../../../../docs/operations/evidence/investigation-v2-site-20261212-01/05.md)初次启动或复核使用。

```sh
P=.local/validation/investigation-v2-site-20261212-01
N=deploy/local-investigation/product/native
PY=.local/conda-envs/socai2/bin/python
"$PY" -B "$N/prepare.py" "$P" &&
docker compose --env-file "$P/native-compose.env" -f "$N/compose.yaml" up \
  --detach --no-deps --no-build --pull never --no-recreate --wait investigation-v2-http
```

私密批次目录须已存在且权限为 0700。`prepare.py` 在内存中比对渲染后的环境和原容器配置，按 0600 独占创建以下文件。复用时校验既有内容，不覆盖。不要输出环境文件、完整 Compose 展开结果、容器环境或业务响应。

| 文件 | 用途 |
| --- | --- |
| `native-compose.env` | 仅本层 Compose 和核对脚本使用，包含现有镜像、配置路径及连接选项 |
| `native.env` | 03 加载网络 origin、租户和受信 GET 开关。保持受信写入来源未配置 |
| `native-identity.json` | 04 读取原生上下文的用户和租户。平台负责真实登录及用户绑定，原生服务不签发个人令牌 |

## 常驻与只读复核

```sh
docker compose --env-file "$P/native-compose.env" -f "$N/compose.yaml" ps
"$PY" -B "$N/verify.py" "$P"
```

原生 HTTP 沿用独立应用的接口集合，未在本层增加鉴权或裁剪写路由。仅绑定本机回环和指定网络，产品读取须经过平台。核对脚本只发送 GET，依次检查健康、合同、路径校验和案件列表。仅当 06 提供私密 `service-case.json` 时继续核对同案详情和默认区间 War Room 的案号。缺少该文件会单列同案待验，不生成案号。

容器采用 `unless-stopped`。源码挂载没有开启热重载，源码更新后按本次授权范围单独重启本服务并重新核对。原站配置文件或镜像发生替换时，须先重新核对来源、身份交接和实际挂载。上面的 `--no-recreate` 保留已有容器，不应用新的容器配置。

## War Room 人工办理

原生接口及字段见 [05 合同](../../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/05-contract.md) 和 [OpenAPI 增量](../../../../docs/integration/case-war-room-actions.openapi.json)。通用人员投影沿用 `SOCAI2_OWNER_DIRECTORY_PROFILE_FILE`。原生目录无本机已映射操作者时，以下步骤仅为该身份准备分派选项。保留原站上下文、用户和数据库。平台的真实登录及三项写入白名单由平台单独配置。

在仓库根目录执行以下离线检查。脚本核对既有受控映射和原生上下文，输出本批私密 `05-assignee.json` 与 `05-native.env`。两份文件仅包含调查侧的用户与租户绑定或挂载路径。脚本在内存核对 Compose 合并结果，不启动服务。

```sh
P=.local/validation/investigation-v2-site-20261212-01
W=.local/validation/investigation-war-room-actions-20261213-01
N=deploy/local-investigation/product/native
.local/conda-envs/socai2/bin/python -B "$N/prepare_war_room.py" "$P" "$W"
```

经本批部署授权后，使用两份配置定向加载 `investigation-v2-http`。挂载变更需要更新容器定义。后续操作沿用两份配置，避免移除已验证的人员绑定。

```sh
docker compose --env-file "$P/native-compose.env" --env-file "$W/05-native.env" \
  -f "$N/compose.yaml" -f "$N/war-room.compose.yaml" \
  up -d --no-deps --no-build --pull never investigation-v2-http
```

加载后核对健康、真实挂载与两份 OpenAPI。产品只从同案 `GET /war-room/actions` 获取办理人。人员或绑定更换后须重新核对目录和映射，保留旧批文件。

[人工回应](../../../../docs/operations/evidence/investigation-war-room-actions-20261213-01/05-replies.md)随同一服务加载，另核对[回应 OpenAPI 片段](../../../../docs/integration/case-war-room-replies.openapi.json)。回应通过独立的 `GET/POST /war-room/replies` 读写，沿用原有可信上下文，无需候选、人员选项或外部工具。

## 启用人工整案研判

先按[数据库增量说明](../../../database/CURRENT.md#整案人工判断增量-137)核原库、执行 137 并查回两列、同案前版约束、自动采用保护和原记录。升级失败时不加载依赖新列的版本。旧镜像中的 ORM 不含人工判定与前版字段。使用上面的两份 Compose 定向更新 `investigation-v2-http`，不能仅重启旧容器。单文件来源更新后须复核容器内实际文件，文件被原子替换时按需定向重建。

- 检查 `services/api/app/models/socai2.py` 精确挂到 `/app/app/models/socai2.py`，类型为 bind、只读且不创建缺失的源路径。禁止用整个 `app/models` 或 `app` 目录替换。原配置、既有代码挂载、办理人、身份、网络和镜像保持一致。
- 核运行容器内同一解释器解析的 `app.models.socai2.__file__`、文件指纹以及 `CaseAssessments.__table__.c` 中 `human_verdict` 和 `previous_assessment_id` 的映射。容器内单独导入仅验证解释器环境。还要核服务进程启动时点、就绪和实际 OpenAPI，确认旧版判断从案件详情和判断历史可读且新增字段为空。沿原结果及 War Room 核对原来源、题答和回应。
- [人工判断 POST 合同](../../../../docs/integration/case-human-assessment.openapi.json)和[显式采用说明](../../../../docs/integration/result-adoption-http.md)仅供核对。加载验证不提交改判、不采用结果。保留原挂载组合与对应应用版本以便回退，已提交的 137 和业务记录应保留。

## 装配案件负责人目录

可单独选择 [Q04 人员目录](../../../http-service/CONFIGURATION.md)。原有本人办理绑定仍由 `war-room.compose.yaml` 管理。登录账号、业务操作者和可选择的负责人分别核对。不可将办理人自动加入目录，也不能从另一站复制真实用户或清单。

1. 先启动本站平台库和原生 HTTP。保留[人工办理步骤](#war-room-人工办理)的 `P`、`N`、`W` 与所有实际附加配置。按 [Q04 配置示例](../../../http-service/owner-directory.example.json) 在受控的 `.local/validation` 批次目录准备权限为 `0600` 的私密文件。仅列本站已获准的同租户、与启用平台 UUID 对应的不可登录调查人员投影。以下使用已指向该文件的绝对路径 `NATIVE_OWNER_DIRECTORY_FILE`。
2. 只读预检同时核平台启用账号、调查租户、来源、投影状态和显示名。未找到合格投影时停止装配，不挂空名单，不创建账号。未配置时原生 `/api/v1/socai2/people` 返回 503，未登录访问平台返回 401。原生仅本人办理仍使用独立绑定。

```sh
export NATIVE_OWNER_DIRECTORY_FILE
.local/conda-envs/socai2/bin/python -B "$N/verify_owner_directory.py" "$P" "$NATIVE_OWNER_DIRECTORY_FILE"
```

3. 预检通过后，在本机获准的切换窗口使用原 Compose 参数并在末尾加目录叠加文件。下例基于原两份配置。如现场还有其他叠加文件，保留其原顺序与参数。

```sh
docker compose --env-file "$P/native-compose.env" --env-file "$W/05-native.env" \
  -f "$N/compose.yaml" -f "$N/war-room.compose.yaml" -f "$N/owner-directory.compose.yaml" \
  up -d --no-deps --no-build --pull never investigation-v2-http
.local/conda-envs/socai2/bin/python -B "$N/verify_owner_directory.py" "$P" "$NATIVE_OWNER_DIRECTORY_FILE" --serving
```

4. 等 HTTP 就绪再做上述读回。另核已登录平台同源 Q04、列表“分配给我”及 War Room 本人和原题候选。核对非名单查空，不以空目录回退全量。撤销本步时只去掉 `owner-directory.compose.yaml`，沿用其余参数定向重建同一个 HTTP 服务，再核原生就绪与本人办理。当前目录为空缺时不执行任何切换。
