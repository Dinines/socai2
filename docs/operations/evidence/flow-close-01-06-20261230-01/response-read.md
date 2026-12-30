# 事件建议读取与案情页面联验

## 事件建议与诊断查询

本机产品站指定合成事件实测。事件详情读取约 24 毫秒，单独的建议 GET 在测试端等候 46 秒超时。调查流中的 HTTP 连接沿用原数据库 JIT，调度器原有的连接设置不影响 HTTP。对照走同一调查服务会话、同一事件、同一业务层、只读事务。继承原设置时建议与诊断分别约 58 秒、57 秒后取消。该连接设为关闭 JIT 后分别约 0.33 秒和 0.16 秒完成。核查入口为 response_advice_sources._stage、StageReader.entry 和 stage_inputs.incident_freshness。未改成员验证、冻结材料校验、来源和采用状态。

仅本机调查服务 asyncpg 连接使用 `SOCAI2_POSTGRES_JIT=off`，读写池复用相同连接正规化。配置见 deploy/local-investigation/product/native/compose.updates.yaml。未设置时沿用数据库默认值，未调整全局、角色或其他驱动。原生 API 定向重建，保留本机其他覆盖项。11 项连接设置测试通过。

| 本机原生 GET，省略 /api/v1/socai2 | 切换后单次用时 |
|---|---:|
| /incidents/{id}/response-advice | 366 ms |
| /incidents/{id}/analysis | 161 ms |
| /incidents/{id}/analysis/runs/{run_id} | 149 ms |
| /incidents/{id}、/records/cases、/records/members、/analysis-tasks | 11–73 ms |
| /alerts/{id}、/analysis、/response-advice | 9–23 ms |
| /cases/{id}、/plan-start、/update-status、两案 /response-advice | 5–216 ms |
| /statistics/models?limit=2 | 110 ms |

共 16 个请求，均为 HTTP 200。仅为当前样本，非端到端浏览器延迟或容量承诺。初次探索中曾试用不存在的事件 update-status，返回 404，已按事件 analysis-tasks 合同核对，不计为已通过操作。单事件发布前核对也复用同一函数，本次没有写入、重派或启用自动化。

事件建议与发布诊断标识匹配，来源有效，未登记建议。所示主动案件的确认轮已完成，部分交付，未采用判断。另查已采用判断的普通案仍无建议任务。本站 HTTP 与调度均未加载建议生成策略，历史任务不补造，读取不会触发生成。实际执行处置继续后置。本机隔离配置及验证日志仅保存在本批 response-inquiry/ 下。

## 案情终态和「填写人工判断」

原按钮复用只在协作页容器生效的样式，案情页图标与文字会分行。案情页改用公共同行按钮样式，保持协作页原操作。确认后按对应调查轮次显示进度或结果。完成时显示「主动立案 · 调查已完成」「刷新调查结果」。准备、执行和结果采用分别取值，刷新只重读，不改变判断。

前端三个文件 33 项直接测试和生产构建通过。用两个站点同版资源验证。4188 本机产品站入口、匿名限制和资源通过。指定主动案按本机保存的接口应答做浏览器回放，1440 与 390 像素下修前都复现，修后均核对图标与文字中心在同一行、标题和刷新文案正确。并核普通案和待确认案。指定事件页面同法读到「尚未生成响应建议」，结束加载。51190 的原历史案通过只读浏览器核查。未代替用户在 4188 登录操作，没有提交人工判断。未对 21 部署。
