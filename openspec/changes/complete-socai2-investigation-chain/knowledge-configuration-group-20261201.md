# 可选知识与图配置组：源码核定及最小接线

本记录承接负责人要求按配置组并行推进，供统筹对齐统一入口。复用 [统一配置安排](site-configuration-20261129.md#知识-embedding-的-openai-兼容接入评估2026-12-01) 和既有 K1–K3，不新增任务树。首轮核公开源码及设计，随后按统筹指派仅完成 K1 的本地代码与直接检查，结果见末节。没有读取私密配置、联网、建集合、导入文档或运行调查。

## 完成后应有的行为

交互在生成模型组后，先询问是否使用知识、是否使用图；未选择不索取对应参数。文件模式一次提供同样的选择和配置，沿同一处理顺序。选择知识时填现场 embedding 和 Qdrant 连接，原文文件/租户在明确的资料导入步骤使用。选择图时复用既有独立图读取配置。配置保存与连接检查不自动导入知识、建索引、启用消费或发调查请求。

本站 embedding 已明确为 vLLM 内网 `/v1/embeddings`、无鉴权：不询问或生成 embedding API Key。Kafka 的免认证要求不改写已有图、Qdrant 或管理 HTTP 的真实连接方式，也不引入新的角色/权限设计。没有选择的能力保持关闭，不凭文件存在宣称接通。

## 现有接口和真实缺口

| 项目 | 已有实现 | 本组接线边界 |
| --- | --- | --- |
| 调查知识开关 | `baseline_optional_sources.enabled()` 读 `SOCAI2_SOURCE_KNOWLEDGE_ENABLED`；`knowledge_config.configured()` 读 `SOCAI2_KNOWLEDGE_PROFILE` | dispatcher 同时需要开关和可读 profile，不能只填 embedding URL |
| 知识 profile | `knowledge_config.Profile` 严格解析 profile，`load()` 对原文件字节计算 SHA-256 | 旧文件未修改时保持原字节、指纹；字段不得偷偷迁移或默认换模型 |
| 索引和调查查询 | 管理 API `POST /api/v1/kb/index` 调用 `knowledge_source.index()`；C2 查询调用 `knowledge_source.query()`，两者共用 `Vectors` | 管理进程和 dispatcher 必须使用同一模型、维度、集合和完整 profile；管理路由不迁入调查 HTTP |
| vLLM 协议 | `Embedding` 没有 protocol，且禁止额外字段；`Vectors.embed()` 仅发送/解析 Ollama 合同 | 先完成 K1 的显式协议适配，不能把现有 URL 换成 `/v1/embeddings` 就算支持 |
| 原文和分块 | `/kb/ingest` 将正文按现有分块逻辑写 `aisoc_kb_documents`；index/query 按 tenant 和分块 ID 读回，并校验 `content_hash` | 复用已有表及接口，不另建库；有完整 PG 分块可直接重建索引，不要求重复导入文件 |
| 索引一致性 | Qdrant payload 包含 tenant、分块 ID、用途、模型、维度和内容哈希；查询按同租户核 PG | 模型/权重变更用新集合；同名模型和同维度不能证明旧向量可复用 |
| standalone 文件 | `site_render.FILES` 是固定集合，`render()` 严格要求原 runtime 键集合；config 和 dispatch-secrets 已有只读目录挂载 | 不把可选 profile 直接加入全站必需 FILES；显式启用时接附加文件，旧站缺文件不因此失败 |
| 网络允许主机 | `http.env`、`dispatcher.env` 的允许主机目前由已有依赖及 `model.extra_allowed_hosts` 派生 | embedding/Qdrant 主机在启用时同源加入，不能要求人员复制到多个进程或依赖历史现场地址 |
| 图连接 | `app.db.neo4j._identity_read_config()` 只读 `AISOC_IDENTITY_GRAPH_CONFIG_FILE`，要求四字段且 database 为 `neo4j` | 沿现有独立读连接，不调用通用图初始化；当前不承诺任意数据库名 |

## 必填项与可用默认

以下是输入合同，不是已经交付的新向导字段。最终统一 JSON 层级由统筹与生成模型组一起接入，不在本文件另立配置真值。

| 选择 | 操作人员需要提供 | 保留的默认/既有来源 |
| --- | --- | --- |
| 不启用知识 | 否 | 不询问 embedding、Qdrant 或原文；原开关关闭 |
| 启用本站知识 | embedding 完整 URL、对外模型名/权重版本、服务输入限制；Qdrant URL、集合；目标租户沿本站 | protocol 明确为 openai，embedding 无鉴权；超时、分块、用途、召回上限沿当前 profile，原生维度在配置探测核实 |
| 沿用既有知识 | 现有完整 profile，以及现有 PG 正文分块或原文来源说明 | 原模型、维度、集合、密钥文件和 profile 字节不自动改写；默认保存旧值 |
| 新资料导入 | 本地原文文件及校验清单，title、doc_kind、source_url、tags；或明确选定现有 PG 分块 | 租户沿原管理 HTTP 身份；用途和适用范围标签遵守既有 index/query 合同，不为测试写特判 |
| 启用已有图 | URI、现有用户名/密码，database 使用实际受支持的 `neo4j` | 直接生成原四字段私密文件；不改角色、不建权限、不自动建图或导入 schema |

输入限制目前没有等价的 embedding profile 字段：现有 `max_chunk_characters` 及查询字符上限不是 tokenizer 计数。K1 不冒称可按服务 token 上限精确预算，也不增加本轮 tokenizer/截断框架；配置期记录服务给定限制，在实际超限时保留既有错误。若需运行前按 token 严格检查，须单列最小后续接线，不能拿字符限制等同 token 限制。

Qdrant 当前可选 `vector.api_key_file` 是已经存在的字段。无鉴权的服务将其设为 null，不生成假密钥；有既有配置的站点保留原值。本站 embedding 无鉴权和 Qdrant 是否需 key 是两个独立事实。

## 按现有 K1–K3 顺序实施

1. **K1：先补共享 embedding 协议。** 仅 `knowledge_config.py`、`knowledge_vectors.py` 和直接合同测试。新增显式 protocol，缺失仍为旧 Ollama；openai 使用 `model/input/encoding_format=float`，按 `data[].index` 还原向量，保留已有数量、维度、有限非零校验。本站无鉴权不发 Authorization，不自动换协议或重试。旧 profile 不改写，旧请求及指纹保持。
2. **K2：接文件、交互和配置探测。** 沿统一配置单一输入派生可选 profile 与既有 dispatcher 开关/路径、主机允许名单；对照知识管理端需要加载的同一文件与哈希。未启用/旧站零改保留原文件。生成模式不携带原文，不自动执行 ingest/index。显式配置检查只发一条中性文本 embedding，核模型和原生维度后保存；失败不替换原有效文件。Qdrant 只读核集合：新选未建集合标待索引，已有集合必须核维度/距离，不能将缺集合记为通过。
3. **K3：交规划做一次真实资料验收。** 用一份中性文档，经原 ingest/index 写现有 PG 和新集合；同租户一次调查知识查询核分块/正文哈希。不开告警或 Case、不调用生成模型、不清旧集合。配置探测与真实索引查询分别登记。
4. **图接线独立且简单。** 先实现四字段文件保存/读回和已有 dispatcher 环境接线，文件权限、原值保持沿现有工具；只读检查复用原独立连接。需要同租户一条已知关系才可报告业务读取通过，`RETURN 1` 或空结果只证明相应边界。没有现场数据不伪造命中。

K1 未通过前，K2 不把 OpenAI profile 选择记成可用能力；可先并行整理字段和挂载合同，但不在最终入口放行未支持的协议。完整知识管理服务、vLLM、Qdrant、Neo4j 和模型权重不由基础 11 镜像 Compose 自动部署。

## 直接验证保持最少

- K1 复用 `services/api/tests/test_case_purpose_knowledge.py` 的维度/失败/哈希边界；只补旧 Ollama profile/请求原样、OpenAI 正常浮点数组按 index 还原、直接影响的索引重复/维度错误拒收。使用 MockTransport，无网络，无模型质量结论。
- K2 只核两种输入同一 profile 保存读回、旧附加文件字节保持、两个调用端的路径/指纹同源、选择关闭不补文件；一条配置期中性 embedding 的真实执行归规划现场范围。
- 图不重做权限矩阵，仅文件合同、环境路径和旧值保持；真实登录与租户关系由规划按已选现场依赖验一次。
- 不重测已经通过的 PG/Redis/CH/Kafka，不运行全仓回归，不读取原件、向量或实际查询内容到 Codex。新实际回执沿用户审阅脱敏范围读取。

## 本次源码依据

- [知识配置与指纹](../../../services/api/app/socai2/knowledge_config.py)
- [共享 embedding / Qdrant 客户端](../../../services/api/app/socai2/knowledge_vectors.py)
- [索引及调查查询](../../../services/api/app/socai2/knowledge_source.py)
- [管理端 ingest/index](../../../services/api/app/api/v1/endpoints/knowledge_base.py)
- [可选来源开关](../../../services/api/app/socai2/baseline_optional_sources.py)
- [独立图连接](../../../services/api/app/db/neo4j.py)
- [原配置文件集合及保存](../../../deploy/offline/standalone/site_render.py)
- [原 Compose 目录挂载](../../../deploy/offline/standalone/compose.yaml)

## K1 本地实现与直接验证

统筹按本组设计接续已有 K1。先在 `investigation-runtime` 规格加入显式协议、旧配置/指纹保持、OpenAI index 还原、有限非零维度校验和失败不切换/重试，strict 通过后实施。只改 `knowledge_config.py`、`knowledge_vectors.py` 与一份直接测试；原 Ollama profile 示例、Qdrant 认证/存取、索引/查询编排和保存合同未改。

- `embedding.protocol` 可选 `ollama|openai`，缺省沿旧 Ollama。OpenAI 模式要求显式空 options，避免静默丢弃旧 Ollama 参数；本站请求不发送 Authorization，也未新增按需 embedding 密钥字段。
- OpenAI 请求使用 `model/input/encoding_format=float`；响应核对模型、数量、完整且唯一的整数 index，然后按 index 恢复输入顺序，沿原维度/有限非零向量检查。计量仅接有效非负整数 `usage.prompt_tokens`，缺失或非法保持未知。响应异常不解释为成功查空，不改协议、不重试。
- 旧 profile 加载仍按原始字节求指纹且不回写；旧请求的 `truncate=false/options` 及计量保持。Qdrant 的原 `api_key_file` 行为保留。

一次定向执行 5 项通过：新增 3 项覆盖旧文件字节/指纹/请求、OpenAI 有序还原与无鉴权/未知计量、直接受影响的非法响应/一次 HTTP 失败；复用既有 2 项维度与失败/陈旧内容不作成功查空检查。全部使用 MockTransport 或既有替身，没有网络、数据库、向量集合或真实 embedding 推理。Ruff 发现的新测试导入顺序/循环回调绑定问题已修正，静态复核通过；不是运行功能失败。

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=services/api:services/api/tests .local/conda-envs/socai2/bin/python -m unittest test_knowledge_embedding_protocol test_case_purpose_knowledge.RetrievalTests.test_native_vector_dimension_is_enforced test_case_purpose_knowledge.RetrievalTests.test_failure_and_stale_document_are_not_successful_empty_results
.local/conda-envs/socai2/bin/ruff check services/api/app/socai2/knowledge_config.py services/api/app/socai2/knowledge_vectors.py services/api/tests/test_knowledge_embedding_protocol.py
```

K1 已由未参与实现者限定源码独审通过：旧协议/指纹、OpenAI 请求和顺序还原、原向量检查、无鉴权及失败行为均核对，与上述直接测试范围一致。K1 收口时仅勾 K1，后续 K2 本地进展见下节；K3 实连和图接线不在 K1 结论内。本地合同通过不证明 vLLM 部署、知识索引或调查命中通过。本批没有提交、推送、打包或部署。

## K2 本轮落点：可选知识组的配置、保存和探针接线

负责人继续后，本轮只推进知识配置这一组；Kafka 原预检停点单独诊断，不借本组检查追认其通过。实施前复用上文 K1–K3 及三方公开源码预审，先 strict，再修改。

输入沿单一 `connections.knowledge = {enabled, profile}`，其中 profile 是已有原生完整 Profile 对象，不建立第二套模型/维度配置。文件模式内联该对象；交互在 model 后、remaining 前问是否启用，未启用不追问参数，启用时收齐 embedding 和 Qdrant 的实际项，其余沿原 profile 的公开默认。本站选择 openai、无 embedding 鉴权；旧 profile 缺 protocol 仍按 Ollama。正文、租户资料导入、图连接不在本步。

新向导的公开默认不沿用旧示例的现场 URL、集合或密钥路径；Qdrant 实际 URL/集合必填、无鉴权时 key 文件为 null。新默认 `history.sync_after_adopted_triage=false`，选择调查知识查询不顺带打开自动历史同步/索引；已有完整 profile 的显式选择保持原值。服务输入 token 限制没有等价原生字段，本步不将字符上限误当 token 预算。

实现和必要验证依次为：

1. 一个知识组 helper 归一选择并生成探针输入。原生 Profile 的完整校验由同版应用客户端执行，纯 Python 文件工具不复制另一份业务 Schema。配置阶段对已选 embedding 发一条中性文本，这是一次 embedding 推理；核模型和原生维度。Qdrant 仅只读核集合，缺集合保持待索引，其他错误拒绝，不创建集合或自动切协议。
2. 两种输入经同一保存链生成已知可选 `config/knowledge-profile.json`，派生 dispatcher 的开关/路径与两调用环境一致的允许主机。原 `FILES/runtime` 必需集合不扩大；遍历本次实际输出接入原保存、核对和备份。原 config 挂载直接复用。旧站没有该组时不接管旧 profile/env；已有组零改不重排文件字节；关闭保留已存资料且不删除集合。
3. 原生管理 API 不在基础 11 服务内，只交接同一保存文件、原始字节指纹和已有挂载/环境要求。不得新增管理路由到调查 HTTP，也不得据派生文件宣称管理服务已部署。生成模型网关、知识管理端和向量服务均不由本步自动启动。
4. 仅补本组必要直接检查：两输入同值、保存/派生/读回；旧无组及已有附加文件零改、关闭保留；原生探针的正常协议/维度/集合状态及一个失败拒绝。用临时公开配置、MockTransport/宿主替身，不实际联网；不重复既有存储组或 K1 的完整合同矩阵。固定公开源码候选交未参与实现者审核，记录实际通过范围。

通过证据须区分：本地文件/宿主接线与替身探针、现场真实 embedding/向量连接、K3 索引与同租户命中。后两项未执行时继续标待验；不发布、打包、访问 21/42/43、投递消息或运行 Case。配置/探针遇到新的程序阻断先停并记录，旧 Kafka 私密回执未获准的字段不读取。

## K2 本地配置步骤结果与外部管理端交接

本步代码和直接检查已完成，独立源码审核未见剩余阻断，详见[本地结果](../../../docs/operations/evidence/offline-knowledge-group-20261201-01/README.md)。8 个不同方法通过，包含7项新增和1项直接受影响的原向导检查；没有重跑其他存储组。首轮新装遇旧模板缺 `connections` 的兼容错误，仅将缺组按未受管处理，显式坏类型仍拒绝，修后定向复验失败的2项。原生探针首轮4项通过；审核补齐知识独立超时及 configured 阶段也核密钥可读后，只复验影响的2项。

- `configure-site.sh --site <绝对路径> [--config <绝对JSON路径>]` 在 model 后处理知识组。启用时保存前核原生 profile，再以原生客户端发一条中性 embedding 和一次 Qdrant GET。各请求遵守知识 profile 的超时，不借用生成模型/查询的20秒限额。不存在的集合以 `3/pending_index` 传回，向导允许保存但提示待索引；其它错误先于保存停止。
- 保存后的自动 `check-site.sh --stage configured` 对知识仅核原生 profile 和密钥路径，不重复 embedding 推理。显式 `--stage knowledge` 或 `--stage services` 才实际探测；待索引退出3、记录 pending，不能报告完整通过。未受管/未启用的组不增加知识探针。
- 受管 Qdrant key 文件如需使用，只沿现有 `/app/config/` 挂载。首次新站需要 key 时先不启用知识，生成站点后将真实 key 置于本站 config，再显式启用；没有搬运、生成或删除旧密钥。旧站未受管的任意 profile/env 路径不因此被接管，也不代表这些路径已获验证。
- 外部原生知识管理 API 的操作人员取得同一 `$SITE/config/knowledge-profile.json` 文件，在自己的进程内只读挂载到该路径并设置 `SOCAI2_KNOWLEDGE_PROFILE`；沿原 PG/租户合同、与 profile 两个服务主机一致的允许名单及实际 key 文件挂载。比较该文件原始字节 SHA-256 后才做明确的 ingest/index。基础11服务不包含这个管理进程，本步未新增服务或业务路由，也未替它配置/启动。

完整 K2 仍保留真实端点和部署包交接的待验边界，K3 资料索引、同租户调查命中及哈希读回仍未执行。配置保存、空间格式符合和集合存在均不证明已经有可用知识内容。规划会话负责最终指南、实际介质和现场验收；本步没有发布、推送或操作现场。

## 下一单步：可选身份图配置与只读连接检查

负责人继续后，沿既有可选来源安排只实施图连接组。K2 的70份冻结源保持，Kafka 待审诊断不读取、不重跑；本轮不扩其他配置组、现场或资料导入。规划已确认无新增图连接/schema/导入要求。

**预期效果与范围。** 文件和交互输入统一为 `connections.graph = {enabled, profile}`，profile 沿原生四字段 `uri/username/password/database`。交互在知识组后、remaining 前：默认不启，未启不追问；启用填外部服务实际 URI、现有账号和密码，数据库沿当前实现的 `neo4j`。不创建账号、修改权限、生成另一份密码、部署 Neo4j 或导入图数据。旧站无管理组不接管；已有组零改保留原文件字节/密码，关闭保留文件。

**配置与调用边界。** 沿现有指南将可选文件保存为 `dispatch-secrets/identity-graph.json`（0600），dispatcher 已有 `/run/secrets` 挂载，显式派生 `SOCAI2_SOURCE_GRAPH_ENABLED` 和 `AISOC_IDENTITY_GRAPH_CONFIG_FILE=/run/secrets/identity-graph.json`。不扩原 `FILES/runtime` 必需集合，保存/导入/读回只接这一已知附属文件。Bolt/Neo4j URI 不送进只接受 HTTP(S) 的主机允许名单解析。平台 `/api/v1/graph/identity-context` 在原 app 管理进程，不在 standalone 调查 HTTP；外部进程如需使用，显式接同一文件和路径，不新增路由或冒称已部署。schema 继续位于固定 revision 随包的 `deployment/source/schemas/graph-schema.yaml`，本步只给来源，不自动导入。

**实施顺序和依赖。**

1. 先 strict，新增一个图组 helper，接两种输入、已知可选文件和原保存/读回。密码只存私密站点/临时探针文件，默认回车保留，不在输出显示；已有多密码存储组不动。
2. 保存前用同版应用原生 `_identity_read_config()` 核四字段和权限，再通过 `get_identity_read_session()` 执行一次固定 `RETURN 1 AS ok`，结果需为1。只读驱动保持原连接设置，查询总时限沿现有探针配置，不新建超时/重试框架，不调用 global driver、初始化或迁移。失败停止保存，不以空库/查空充当失败或图业务通过。
3. 保存后 `configured` 仅核真实文件；显式 `graph` 或 `services` 才做只读实连。继承既有宿主 Docker 调用/纯 Python 文件处理边界，临时含密码配置收尾删除，原文件保留。所有连接失败只给固定状态/私密回执位置。
4. 最少直接验证：两输入同值、文件0600、dispatcher派生与保存读回；旧无组/零改/关闭保留；宿主失败先于保存；原生固定查询/READ_ACCESS/关闭以及一个错误配置或登录失败。用临时公开配置与驱动/宿主替身，不实连、不重跑知识及其它存储组，必要时仅复验受本步影响的原向导方法。
5. 未参与实现者按同一公开候选独审，绑定源码清单和直接结果，交规划更新唯一指南。真实 Neo4j 登录及同租户已知关系验证由规划现场执行；`RETURN 1` 只能证明相应连接，不代表schema、租户数据或调查命中通过。本步完成不勾销整体可选来源/全阶段安装。

### 本地图配置步骤结果

代码、直接测试和限定源码独审已完成，[本批记录](../../../docs/operations/evidence/offline-graph-group-20261201-01/README.md)绑定82份公开源码/依赖。3项配置与宿主检查、1项受影响原向导、3项原生探针共7个方法首轮通过；未重跑知识或其它存储组。实际图文件路径沿上文秘密目录，密码只存原受控位置，原配置零改/关闭保持已核；外部平台没有新增假接线。

`configure-site.sh` 在图组保存前执行一次原生只读连接检查，失败停止。`check-site.sh --stage configured` 只查文件；显式 `--stage graph` / `--stage services` 才核连接。查询总时限由同一调查策略 `query_transport.query_timeout_seconds` 派生，不新增配置真值。原驱动未改，schema不导入，真实 Neo4j 和已知租户关系仍待规划验收。本批未提交、出包或部署；整个可选来源和完整统一安装任务仍未完成。
