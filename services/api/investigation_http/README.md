# 对外调查 HTTP 服务代码

[原生合同](../../../docs/design/socai2-independent-api-v2.openapi.json) · [平台合同](../../../docs/integration/spirithub-socai2.openapi.json) · [按模块查接口](../../../docs/integration/README.md) · [核心用例](../app/socai2/README.md)

这里仅维护供业务后端调用的告警、事件和调查HTTP接口，包括查询与完整业务操作。内部调查步骤、组件HTTP客户端、旧v2内部应用不在此挂载。

入口为 `investigation_http.main:app`；可运行目录仍为 `services/api`。本机/21分别使用[独立profile](../../../deploy/http-service/README.md)，显式选择环境，不在代码里配置地址和端口。

| 文件 | 修改责任 |
| --- | --- |
| `external_routes/` | 对外HTTP参数、返回、状态码；不得直接操作SQL、模型或消费者 |
| `ports.py` | 对外用例方法边界，不提供Session或Store |
| `dependencies.py`、`errors.py` | HTTP依赖装配、已有业务错误转换 |
| `contracts.py` | 共享业务DTO明确导出；HTTP专用请求定义 |
| `adapters/services.py` | 接入Case、任务、A/I查询和管理用例；异步提交经独立analysis_submissions适配接任务核心 |
| `adapters/identity.py` | 独立应用默认内部可信，用配置上下文；保留旧主API自己的身份依赖 |
| `adapters/runtime.py` | HTTP所需连接、健康及配置，不启动主API或后台消费者 |

调查核心位于 `app/socai2/`。告警入站自动登记分诊。`POST incidents/{incident_id}/diagnose`、`POST cases/{case_id}/investigations` 异步受理，按 `status_url` 读任务、尝试和轮次。普通案件由建案回执说明首次调查任务。`POST cases/proactive` 先准备材料与计划，`POST cases/{case_id}/plan-start` 在人工确认后启动。上述路径省略 `/api/v1/socai2`。

原生服务通过 `SOCAI2_HTTP_CONTEXT_FILE` 读取 `tenant_id`、`actor_id`、`actor_name` 对应的受控身份。页面通过平台获得会话和身份。HTTP 服务与调度器分开启动。运行配置见[21 说明](../../../deploy/aisoc21/flow-runtime.md)。

[完整边界及内部调用](../../../docs/design/investigation-http-boundary.md) · [前后端交接](../../../FRONTEND_BACKEND_HANDOFF.md)
