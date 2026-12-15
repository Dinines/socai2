# 09 · 两波输入与投递前核验

本批仅由 07 操作与投递。09 已完成本机离线合同检查，未落盘样本，未连接后台或投递。部署、现场关联、自然周期及业务结果以 07 的分步实证为准。

## 07 调用顺序

在本批私密目录下，将 `09/` 加入 07 进程的模块搜索路径，导入 `periodic_input`。文件为 `.local/validation/investigation-v2-periodic-live-20261213-01/09/periodic_input.py`。沿用 07 已核对的本机 profile，模块不自行选环境或读取凭据。以下返回内容只在本机使用。

1. `plan = periodic_input.new_plan(tenant_id, topic, endpoint)` 仅调用一次。三个参数分别取自原 profile 的租户、原始告警主题、已核对的本机 Kafka 地址。保留原有计划字段结构。07 在首波前核新来源、主机关联键及来源身份未占用。来源前缀本身不能隔离事件。
2. 首波临投时调用 `first = periodic_input.build_wave(plan, "first")`。同一终端两条同名高危，进程号、来源身份和发生时刻各异。冻结计划与返回列表，用 `periodic_input.check_wave(plan, "first", first)` 复核。每项保持 `payload` 与 `alert_id` 两个字段，沿用原编码与确认逻辑，只编码 `payload`。业务目标及派生业务输入另用 `periodic_input.check_business(value)` 递归检查。
3. 核首波逐条确认、分诊、同事件诊断、人工升案、原题、正式首答和首稿读回。复核原案在办、事件与案均有容量、关联索引仍指向原事件且索引及摘要未临期。可复用 acknowledged、prior_case 和 live_index 的核验逻辑（本机留存 `../investigation-opening-20261212-01/checks.py`）。容量须单独核对。
4. 续波临投时传回原计划和已确认的冻结首波，调用 `delta = periodic_input.build_wave(plan, "next", prior=first)`。仅生成一条同键异名低危反证。用 `periodic_input.check_wave(plan, "next", delta, prior=first)` 复核，07 只投增量。两个构造调用均按当时系统时钟取时，复核不会重新生成。结果未知时保留现场，不重建重投。
5. 按[自然周期验收合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md#部署通过后走同一案)观察事件诊断与同案跟随。核两层周期来源、扫描登记凭据、实际尝试与轮次、旧答暂停和同题候选。不得人工提交事件或 Case 检查、修改到期时间或补发题级请求。旧批对人工来源和同进程号的断言不适用。

## 离线检查状态

- 已复用 source.message 和 validate_fields（本机留存 `../investigation-opening-20261212-01/source.py`）、[source_wire](../../../../tools/testdata/alert_kafka.py)、[接收信封校验](../../../../services/fusion/app/services/event_schema.py)和 [RawAlert 的身份及关联计算](../../../../services/fusion/app/models/alert.py)。已核内外等级、OCSF 双表示、设备与账户、进程与文件、发生与生成时间、来源身份、三条同键、新计划异键及序列化往返。
- 只有采集顶层 `source` 与 `connector_type` 使用 `lyc` 前缀，后缀和其他业务字段逐层检查，覆盖字段名、嵌套对象及序列化 JSON。计划、批次与验收信息留在信封外。缺首波、跨批混用、重复身份、进程号重用、反证消失、关联漂移、等级或时间冲突、双表示不一致和标记污染均已离线验证可拒绝。
- 复核通过返回 `True`，失败抛出不含业务值的异常。检查未使用现场数据，未验证运行 profile、实际占用、剩余容量、投递或自动触发。
