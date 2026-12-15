# 09 · 跨案参考首波输入交接

本批只准备首波两条同名高危告警。**离线构造与字段投影通过，实际检索、模型请求、候选和产品确认待现场核验。** 09 未连接后台、投递或保存样本。

## 07 的入口与顺序

私密模块为 `.local/validation/investigation-v2-history-live-20261213-01/09/history_input.py`。将本批 `09/` 加入当前模块搜索路径，导入 `history_input`。沿用[上一批的离线构造接口](../investigation-v2-periodic-live-20261213-01/09-input.md)，仅加载其输入函数，未读取旧计划、原件、回执或运行旧投递脚本。

1. 06 准备通过、07 核实常驻装配后，使用本机原 profile 已核对的参数调用 `plan = history_input.new_plan(tenant_id, topic, endpoint)`。生成新来源、设备、账户和操作身份，核同租户下新主机关联键未占用。采集前缀不参与主机关联隔离。
2. 临投时一次调用 `entries = history_input.build_wave(plan, "first")`。冻结本批计划与返回列表，调用 `history_input.check_wave(plan, "first", entries)` 复核。仍支持原调用方的空 `prior`。拒绝传入旧波或生成续波。列表项仍为 `payload` 与 `alert_id`，只编码 `payload`。由 07 唯一投递，未知不重发。
3. 核两条独立原件、分诊与同一新事件诊断，核当前原件及事件、案均与历史来源隔离。人工带目标升案，原题选择成员关系，核对本案两条观察的进程名称是否一致，区分进程号与发生时间。用 `history_input.check_business(value)` 检查业务目标及派生业务字段。仅采集顶层 `source` 和 `connector_type` 使用 `lyc` 前缀。
4. 按[常驻调查合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/memory-context.md#常驻调查同轮取用跨案参考)核全案排除、原库版本与时间窗、题级请求实际携带的有效案外参考及按原任务读回。07 留同一原题的有效候选，核仍未确认，受控指针交 02 按[产品合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md#在办案件人工提问分派与确认候选)单独确认。不得将新题绑定原题候选。

## 离线核验与适用边界

- [采集合同](../../../../tools/testdata/alert_kafka.py)和 [Fusion 关联规则](../../../../services/fusion/app/models/alert.py)检查通过。已核内外等级、时间、OCSF 双表示、同一终端同名不同进程号、独立来源身份、冻结往返与跨计划异键。仅在内存使用新构造的对照输入。跨批混用、进程号重复、动作缺失、关联漂移、嵌套标记等异常均已验证拒绝。
- [专用来源配置样例](../../../../deploy/local-investigation/investigation-alert-reference.example.json)与[原生检索投影](../../../../services/api/app/socai2/investigation_alert_reference.py)检查通过。两条成员合并为同一检索主题，仅包含 `$.ocsf_json.process.name` 和 `$.ocsf_json.activity.action`。用内存对照核过[适用条件](../../../../services/api/app/socai2/knowledge_applicability.py)，仅具匹配进程名的历史观察可通过该项检查，已有条件冲突则排除。未查真实向量或调整阈值。
- [本案题级观察配置](../../../../deploy/local-investigation/investigation-memory-context.json)与[原生取材](../../../../services/api/app/socai2/investigation_context_inputs.py)已核到进程名与进程号。动作字段可供历史检索，当前默认直接观察清单未列该字段。原题正反依据只核本案实际入包的观察，`historical_reference` 不计本案证据、成员核查或覆盖。只有回核通过且真正进入该轮题级请求才计接入实证。
