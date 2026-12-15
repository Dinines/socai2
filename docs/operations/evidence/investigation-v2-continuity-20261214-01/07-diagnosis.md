# 07 普通 C3 初判在 HTTP 读取阶段超时

本次只读复核[前批 32 条告警的单案记录](../investigation-v2-p0-live-20261214-01/03.md)。原始调查没有重发，未查询模型服务、重算原答或改变站点。以下时间按同一运行内的本地请求与回执记录计算。

## 结论和边界

本次普通 C3 的本地错误是 `ReadTimeout`，对应 HTTPX 等待接收数据时超过通用 300 秒。模型步骤起点 `started_at` 与请求内容中的 `captured_at` 相同，到本地异常回执工件相隔 300.273 秒。若从请求工件落库的 `captured_at` 计算，当时整案余 1,490.335 秒，到异常回执工件相隔 300.241 秒。下表统一按模型步骤起点计算。

回执未记录 HTTP 状态、响应前缀、结束原因、请求编号或实际用量，无法进一步区分等待响应头与读取响应体，也不能断言模型服务已收到、执行或完成。派发证据 `request_dispatched` 为 `null`，模型步骤为 `unknown`，没有已知结束时间。回执时间只表示本地观测。

| 复核位置 | 同一次调用的证据与计算 |
| --- | --- |
| 输入和阶段 | 单次普通 C3，非流式，无分组、纠正或章节补答。请求体摘要与分词计量相符，预检 64,347，低于 65,536 |
| 整案与预留 | 该案上限 1,500 秒。模型步骤开始时距绝对截止 1,490.368 秒，减收尾预留 300 秒后可用约 1,190.368 秒 |
| HTTP 与外层 | HTTP 读等待取通用时限和剩余可用时间中的较小值，得到 300 秒。异常回执时整案仍余约 1,190.095 秒，扣除收尾后约 890.095 秒。外层整案截止尚未触发 |
| 失败记账 | `call_timeout` 保持未知，准入仍占 1 次并保留 64,347 令牌上界。预留不得作为已消耗用量或费用 |
| 后续 C6 | C6 首组为独立的非流式局部核查，116.245 秒后已有回答，出现正反来源重复而被拒。分组与初判超时分开处理。前批策略尚无后续新增的 C6 流式独立时限 |

## 怎样复核

在前批受控目录核 `first-locator.json` 的案件与运行、`ledger-case.json` 的阶段和两端工件指针。请求和本地回执分别重算工件摘要，请求体另与分词计量的摘要核对。收尾预留中的策略摘要与运行内冻结策略匹配，冻结原文与 `site07/policy/candidate.toml` 逐字节相同。加载版本对照 `site07/verified.json`，其中旧网关与旧策略模块另与后批切换前保留的原件核对。没有用当前站点参数替代原轮参数。

1. [剩余时间](../../../../services/api/app/socai2/baseline_capacity.py#L49)在尚未进入 C6 时扣除收尾预留。[ModelSteps.call](../../../../services/api/app/socai2/baseline_reasoning.py)完成计量再做准入，保存请求后将可用时间传给网关，绝对截止仍由外层约束。
2. 该轮走 [TenantChatGateway.complete](../../../../services/api/app/socai2/baseline_analysis_model.py) 的非流式路径。[安全请求助手](../../../../services/api/app/services/llm_safety.py#L92)将时限交给 HTTPX，等待完整响应。[错误分类](../../../../services/api/app/socai2/analysis_dispatch_types.py)保留传输异常类型。传输层的 `ReadTimeout` 可与外层 `TimeoutError` 区分。两者可能都归入 `call_timeout`，仅查归类码不足以定位。
3. [分组时间切分](../../../../services/api/app/socai2/case_group_plan.py#L62)仅对实际分组生效。[后批 C6 流式时限](../investigation-v2-war-room-kafka-20261214-02/07-fix.md)只覆盖受支持的流式收尾，不能用于解释本轮普通初判。

## 下一步

按[普通初判时限设计](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/batch-analysis.md#第二步-定位普通-c3-的有效时限)仅为普通 C3 首次请求单独配置读等待。本机拟用 600 秒。在该轮冻结时点复算可用上限为 600 秒，不能由此推断原调用在新上限内会成功。本页不计入实现、装载或新案生成验收。
