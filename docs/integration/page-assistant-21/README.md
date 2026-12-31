# 安全助手三页接口历史验证 · R2

2026-12-23 · SpiritHub 后端联调

当前对接请看[安全助手功能场景](../backend-handoff-20261230/assistant-functional-scenarios.md)和[查询索引](../backend-handoff-20261230/assistant-scenarios.csv)。本目录只记录当批验证。[首次实测](../page-assistant-21-validation.md)与[同案追问复验](../page-assistant-21-question-check.md)分开保留。

| 文件 | 如何使用 |
| --- | --- |
| [routes.json](routes.json) | 按页面、方法和路径查输入字段、成功状态与响应类型。 |
| [openapi.json](openapi.json) | 用 routes 中的 openapiPath 匹配平台路由，解析参数、请求体和响应。4 种记录查询共用一个模板。 |
| [example-requests.json](example-requests.json) | 17 份请求示例。把示意值换成本次办理的最新版本、标识和人工确认内容。 |
| [verification.json](verification.json) | 用 method 和 path 对照 21 的成功响应、拒绝条件和隔离验证。原题调查的 taskHistory 分列两次独立任务。 |

37 种业务调用和 2 种配套人工任务操作均取得过正式站成功响应。202 只代表受理。正式站的阶段报告和关联案件返回空列表，有记录的场景在 21 隔离环境验证。助手聊天入口和旧题失败后的同 ID 重查仍待验证或完善。

21 受控交接目录为 `/opt/sting-aisoc-socai2/handoff/page-assistant-21-20261223-r2`。其中 `SpiritHub-Assistant-API-21-20261223-r2.zip` 包含离线 HTML、按页面拆分的 Markdown 和上述四份 JSON。压缩包 SHA-256 为 `101596bfe83ae028c5ad8cb25a766792c7354e867bf211d174301baab11c07d6`。

本批只交付接口说明、结构和联调记录。调查服务沿用已验证的 `ec07ebc37`，SpiritHub 运行版本为 `99dbb9e2`。同步文档及 server 引用不要求重启业务进程。
