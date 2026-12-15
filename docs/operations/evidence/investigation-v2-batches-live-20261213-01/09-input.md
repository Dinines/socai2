# 09 · R4 首轮同题多包输入交接

**离线投影自然形成两包，必查字段覆盖完整，唯一反证在后包。** 本记录只覆盖[首轮同题多包实证](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/batch-analysis.md#本机首轮同题多包实证)的输入准备。预算与投递条件见 [06 容量核对](06-capacity.md)。

## 06 复用入口

仓库根目录下的受控模块为 `.local/validation/investigation-v2-batches-live-20261213-01/09/batch_input.py`。在本机将该 `09/` 目录加入模块搜索路径，导入 `batch_input`。模块仅复用前批的离线构造函数和原生校验器，不读取旧案、旧计划或旧回执。

| 调用 | 用途 |
| --- | --- |
| `plan = batch_input.new_plan(tenant_id, topic, endpoint)` | 使用本机已核对的参数创建独立计划，默认 40 条。参数不会触发连接。 |
| `entries = batch_input.build_wave(plan)` | 只构造首波。每项含 `payload` 与 `alert_id`，原始信封取 `payload`。 |
| `batch_input.check_wave(plan, "first", entries)` | 只读复核身份、内外层对应、标记、时序、关联键与唯一差异，通过返回 `True`。 |
| `goal = batch_input.opening_goal()` | 提供人工升案的成员关系题建议，含 `question_key / proposition / next_step`。目标与批次信息均留在告警信封外。 |

06 用同一组内存输入核对各步。09 未保存样本。只在采集顶层 `source / connector_type` 使用约定前缀。计划、原件和生成的中间材料仅限本批私密目录，不打印或写入公开回执。

## 分包依据与本次检查

同一终端向不同服务节点发起连接，进程号、时间、目标地址及原件身份各自独立。原题核查目标端口是否一致。先一次分配全部独立来源身份，用 [RawAlert 的规范身份](../../../../services/fusion/app/models/alert.py)稳定排序，再依序构造观察，末条为唯一异端口观察。未筛号、重抽、填充或指定包号。核到同一原生关联键，未指定事件归属。

离线使用 [Fusion 原件投影](../../../../services/fusion/app/services/socai2_projection.py#L85)、[原取材路径](../../../../deploy/local-investigation/investigation-memory-context.json)、[ContextWork](../../../../services/api/app/socai2/investigation_context_packets.py#L152) 和 [plan_batches](../../../../services/api/app/socai2/investigation_batch_projection.py#L265)。按反向输入顺序复核，实际按规范告警身份排序。同一成员的相同字段路径只计一次，不合并不同成员的相同观察值。历史参考未查询，不用于凑包。

| 检查项 | 本次离线结果 |
| --- | --- |
| 首波与覆盖 | 39 条高危、1 条低危。每条 9 个观察字段，共 360 个字段映射，必查缺口为空。 |
| 32 KiB 自然分包 | 首包 315 个字段，后包 45 个字段。唯一异端口观察仅在后包。 |
| 同题计划 | 两次 `packet` 和一次 `synthesis`。局部输入可投影，未生成局部答复或执行综合。 |

字段数分布是本次内存投影结果。新身份、现场冻结内容及实际题面可能改变边界，06 应按重新投影的结果核对各包必查字段、逐字段输出空间、综合与 C6 留量。07 另核现场加载和时限。尚未验证 Kafka 投递、事件归并、实际调查调用、跨包结论、候选、压缩与读回。未调用模型或启动业务任务。
