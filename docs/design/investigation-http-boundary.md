# 对外业务接口与内部调查调用

[平台和原生接口差异](../integration/README.md) · [完整调查服务合同](socai2-independent-api-v2.openapi.json) · [运行配置](../../deploy/aisoc21/flow-runtime.md)

## 按调用用途划分

| 类别 | 调用者与用途 | 例子 | 归属 |
| --- | --- | --- | --- |
| 对外查询 | 业务后端取页面/业务需要的数据 | 告警列表、事件详情、调查结论、任务记录 | 对外HTTP与业务Swagger |
| 对外操作 | 业务后端发出完整的业务指令 | 人工判定、管理、提交告警反馈、诊断事件、创建/启动/关闭调查 | 对外HTTP与业务Swagger |
| 内部步骤 | 调查程序完成一次调查的各环节 | 背景查询、分析、补查、综合、保存 | 调查核心的直接方法调用 |
| 内部组件HTTP | 调查程序访问必要组件 | 模型请求、token计数、嵌入、向量查询 | 核心组件客户端及其配置 |
| 内部服务HTTP | 独立内部服务之间的协议 | 旧v2查询、Agents内部启动和结果读取 | 各内部应用、内部合同和配置 |

“对外”指供业务后端集成使用，不等于公网开放。分类不按GET/POST、是否调用模型或是否使用HTTP来决定。后端调用“启动调查”属于对外操作；启动之后逐步执行调查属于内部实现。

“显式发起”指后端发送一次启动请求，可以来自页面按钮，也可以来自后端业务逻辑，不表示调查的每一步都要人工操作。

```mermaid
flowchart LR
  B[业务后端] -->|查询或业务指令 HTTP| E[对外 HTTP 接口]
  E -->|用例端口和适配层| C[调查业务核心]
  W[内部调度或处理入口] -->|内部调用| C
  C -->|直接方法调用| P[背景 分析 补查 综合 保存]
  C -->|内部组件 HTTP| M[模型 Token计数 嵌入 向量服务]
```

这张图描述代码责任；不表示自动调度已经启用。当前业务后端显式启动后的调查由程序执行，自动分析消费者仍保持原状态。

## 代码边界

对外代码在 [`services/api/investigation_http/`](../../services/api/investigation_http/README.md)，独立入口 `investigation_http.main:app`。

- `external_routes/`：HTTP参数、响应和状态码，只调用用例端口；不写SQL、模型编排或消费者逻辑。
- `ports.py`、`dependencies.py`：对外路由能调用哪些业务方法，以及怎样获得这些服务。
- `adapters/`：接现有调查核心、可信业务上下文和运行配置；数据库Session不传给路由。A/I执行后的结果读取也在适配层完成。
- `contracts.py`：HTTP专用请求；共享业务DTO明确导出，保持单一字段定义，避免维护两份告警合同。

内部业务保留在 `app/socai2/`，既有处理服务直接调用这些业务方法，不导入对外HTTP包。旧 `app.socai2_main` 和7个 `socai2_*` 端点模块保留兼容转接，同一套实现，不复制逻辑。原主API挂载范围保持。

本批仍共享现有Python运行依赖和业务核心，构建上下文仍为 `services/api`。代码责任和应用入口已分开；没有把它描述成已拆成两个独立业务进程，也没有新增内部RPC层。

## 当前内部调用核对

| 能力 | 实际调用方式/代码依据 | 处理原则 |
| --- | --- | --- |
| A/I/Case主流程 | `StageResultService`、`CaseService`、`BaselineService`、`BaselineExecutor` | 直接调用业务方法，不要求经对外查询HTTP |
| 模型 | `baseline_analysis_model.TenantChatGateway` → 模型网关HTTP | 保留；从模型配置读取目标 |
| token计数 | `token_budget.BackendTokenMeter` → 配置中的tokenizer HTTP | 保留；不是给业务后端的接口 |
| 知识嵌入/向量 | `knowledge_vectors.Vectors` → embedding/Qdrant HTTP | 保留；不挂进对外路由 |
| 日志及部分背景来源 | `baseline_evidence_tools.LakeGateway` 调用ClickHouse；其他适配器查询PG | 保持原方式；不为了分层新增HTTP |
| 旧v2调查查询 | Agents `investigation_v2/activity_records.py` → `/api/v2/investigation/query`；独立 `query_api.create_app` 接收 | 保留原独立应用；不进入业务服务 |
| 旧v2内部执行/结果 | API gateway → Agents `/internal/investigation-v2/...` 独立应用 | 保留原内部协议；未因本次代码检查宣称线上启用 |

旧v2源码存在不等于当前A/I/Case主流程正在使用。对外返回的材料URL只是给调用方的读取链接，不能据此认定调查内部通过该URL获取材料。

后续新增内部HTTP能力应进入内部应用并维护内部合同；不得直接挂到 `external_routes/` 或混入业务Swagger。新增对外功能在HTTP层接用例；内部规则与持久化归核心，调用共同能力不绕回对外列表接口。

## 兼容与验证

[平台与原生](../integration/README.md)分别核对路径、参数、返回与错误。验证时从任务追到执行尝试、结果和报告。部署及历史版本见[进度](../../PROGRESS.md)。

采用已有调查结果的E21/E63/E64也属于对外业务接口：`external_routes/cases.py`通过CaseOperations调用CaseService核心，路由只作请求校验、身份和错误转换。资格、预览摘要、幂等及保存均由核心处理；内部调查继续直接调用核心，不依赖外部HTTP。

E65案件故事也是对外只读查询：`external_routes/story.py`经CaseStory端口与适配器调用独立`case_story.py`。只读事务聚合已有事实/Run/Result/H修订，调查执行不反向调用此HTTP接口；没有增加模型、内部HTTP或保存流程。

E66案件候选通过`external_routes/exploration.py`→CaseExploration端口→独立核心`exploration.py`读取。匹配策略与配置独立于旧related_alerts和C5构图；没有内部HTTP、模型或保存流程。

## 执行边界

新告警入站由 Fusion 登记分诊，已存在事件检查成员变化。事件诊断和案件调查经外部业务操作持久受理，执行由调度器接手。普通案按分配回执登记首轮。主动案先准备计划，再通过 `plan-start` 确认。内部调查步骤和知识组件不单独注册为外部启动操作。

查询任务、运行、报告及响应建议只读取已保存记录。助手对话使用平台通用会话。独立案件问答和保存仍为预留操作。见[案件调查与复核](../integration/README.md#案件调查与复核)。
