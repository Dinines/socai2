# 事件分批综合怎样减少重复判断

2026-12-15 · [字段与版本](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/batch-analysis.md#事件综合复用判断原文) · [验收计划](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/implementation-plan.md#事件综合复用判断原文) · [旧版回放方法](../../../../tools/testdata/incident_synthesis_replay/README.md#怎样区分新旧综合结果)

**56 条仍逐条给出判断和依据。** 在同一份模拟答复中，53 条普通告警可引用同一段判断。1 条例外和 1 项跨批关系涉及的 2 条告警各自单列。最终是 56 条成员记录、4 条判断原文。原始告警、局部结果、整起事件的发现、问题和依据全部保留。

## 同一事件的生成量与输入开销

沿用[原合成批次](../investigation-v2-parallel-20261215-01/05.md)，两份已签收的局部结果分别覆盖 55 条和 1 条。按旧计划重建 V2，另走新计划产生 V3 请求。对同一份模拟答复重编码，统一按紧凑、键排序的 UTF-8 JSON 和同一 27B 分词器比较。两个输入项按[项目计量方式](../../../../services/api/app/socai2/token_budget.py)分开计算。

| 单次事件综合 | V2 | V3 | 变化 |
| --- | ---: | ---: | ---: |
| 对话消息及聊天模板，令牌 | 4,340 | 4,425 | +85 |
| 消息以外的请求字段，含输出格式，令牌 | 1,295 | 1,345 | +50 |
| 规范化模拟答复，令牌 | 1,970 | 1,162 | −808，减少 41.02% |
| 上述三项合计，令牌 | 7,605 | 6,932 | −673，减少 8.85% |
| 规范化模拟答复，字节 | 5,733 | 3,340 | −2,393 |

这些数字用于比较表示方式。没有计入前面 56 次分诊和两次局部分析，不代表厂商账单。该样本的普通判断高度重复。实际判断分散、模型没有复用文字时，新增结构可能增加总量。

**保守预算仍然足额。** [规划器](../../../../services/api/app/socai2/incident_batch_plan.py#L319)按每人独用一条判断、列出全部来源预留，原 V2 字节上界 10,715，新上界 11,236。展开仍受原 12,507 字节约束。最终综合单次上下文预留 18,947 → 19,082，包含安全量 1,024 和生成上限 12,288。两批局部加一次综合的整轮规划上界 64,319 → 64,454。输入多出的 135 个令牌已计入，未提前扣减可能节省的输出。

## 验收时逐项核对

- [版本选择](../../../../services/api/tests/test_socai2_incident_synthesis_compact.py)按本次各组夹具的实际预算判定。40 条沿用 V1，新 56 条走 V3，旧 56 条按冻结 V2 重建，64 条 V3 预留不足时保留 V2，72 条仍在首发前拒绝。这些数量只描述测试样本，不是按条数配置的阈值。
- [展开与验证](../../../../services/api/tests/test_socai2_incident_synthesis_templates.py)核每名成员、显式或继承的来源、共用条件、异常序号、反向依据、关系端点和两道长度限制。56 条样本没有非空反证，反证由单独的受控用例验证。
- [调查读取](../../../../services/api/tests/test_socai2_incident_template_receipt.py)按成员身份还原，不依赖返回顺序。每段判断原文都留位置和摘要，只随成员使用，不多算一份证据。
- [56 条独立对照](08.md)按同一身份逐条核对 56 份判断和 1 项跨批关系。两个版本还原后均有 64 处引用，涉及 56 个不同来源。原答可定位 70 个单元，其中 4 份判断文本用于追溯，其余 66 个单元可作为材料。
- [隔离 PostgreSQL 16](05.md)用四条告警验证实际保存、事件诊断采用和调查首步 C1 读回。两条普通告警共用一段判断，各自指向不同原件。另两条跨批告警单列。签收三段原文、四条成员记录，C1 读到四份逐人判断与依据。生成和计量由测试替身提供。只在测试进程调整预算以触发新协议，未改运行配置。
- 统筹独立复跑原版离线命令用时 2.543 秒，V2 请求与原轮匹配，核过成员 56/56、跨批关系 1/1，新增模型请求 0。该时间只是本机读取、构建和校验耗时。

## 复验入口

在仓库根目录运行。前一组 127 项覆盖回放、规划、两版编码、异常拒收和调查读回。后一组 35 项覆盖原有交付、事件适用范围、别名和兼容规则。第二组首跑漏选策略，4 项历史别名测试在读取配置时停止。显式指定项目现有事件策略后 35 项全部通过。隔离数据库另计。

```sh
export PYTHONPATH=services/api:services/api/tests:services
export PYTEST_DISABLE_PLUGIN_AUTOLOAD=1
.local/conda-envs/socai2/bin/python -B -m pytest -p no:cacheprovider -p pytest_asyncio.plugin -q --tb=no \
  tools/testdata/incident_synthesis_replay \
  services/api/tests/test_socai2_incident_batch_plan.py services/api/tests/test_socai2_incident_batch_synthesis.py \
  services/api/tests/test_socai2_incident_synthesis_compact.py services/api/tests/test_socai2_incident_synthesis_templates.py \
  services/api/tests/test_socai2_incident_template_receipt.py
SOCAI2_INVESTIGATION_POLICY="$PWD/deploy/local-investigation/investigation-policy-incident-v1.toml" \
  .local/conda-envs/socai2/bin/python -B -m pytest -p no:cacheprovider -p pytest_asyncio.plugin -q --tb=no \
  services/api/tests/test_socai2_incident_delivery.py services/api/tests/test_socai2_case_incident_scope.py \
  services/api/tests/test_socai2_incident_alias_namespace.py services/api/tests/test_socai2_delivery_compat.py
```

## 验收边界

本次为本机离线与隔离验证。未重新投递 Kafka，未修改 21、常驻服务或已有案件。没有再次调用硅基流动。[前次单次实调](../investigation-v2-incident-synthesis-replay-20261215-01/README.md#本机单次真实综合)仍为约 300 秒超时，无法由本次离线对照确定服务端原因、真实耗时、任务完成率、费用或模型质量。
