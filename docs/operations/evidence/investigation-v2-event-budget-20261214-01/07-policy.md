# 07 事件诊断调用上限离线核验

2026-12-14 · [R4 仓内策略调整](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/implementation-plan.md#仓内事件调用上限与离线验证)

**本步通过。** [仓内本机策略](../../../../deploy/local-investigation/investigation-policy-case-v1.toml#L29)的 `incident_diagnosis.max_model_calls` 从 2 改为 8。相对修改前的工作树，TOML 仅这一项的值变化，另修正次数与令牌关系的注释。[本机说明](../../../../deploy/local-investigation/README.md)补充了生效边界。保留原有并行修改。

## 验证方式

实施前 `openspec validate complete-socai2-investigation-chain --strict --no-interactive` 通过。独立离线进程在修改前后分别调用 [load_policy](../../../../services/api/app/socai2/runtime_policy.py#L337) 和 `require_execution_profiles()`。沿用 [事件轮默认限额路径](../../../../services/api/app/socai2/stage_results.py#L183)，固定同一时点生成限额，读回序列化结果及策略快照。旧快照和旧限额仅在内存中保留作对照。

按[事件执行器](../../../../services/api/app/socai2/incident_diagnosis_executor.py#L121)的调用方式核对 [budget_reason](../../../../services/api/app/socai2/baseline_analysis.py#L58)。[计量器](../../../../services/api/app/socai2/token_budget.py#L68)通过内存传输接收计数，[用量解析](../../../../services/api/app/socai2/baseline_analysis_model.py#L100)使用内存用量字段。未请求实际分词或模型服务。

## 判定结果

| 核验项 | 通过条件与结果 |
| --- | --- |
| 策略冻结 | 新策略身份随文件内容变化，新事件轮限额及快照均为 8。旧快照和限额仍为 2，第 2 次可用，第 3 次拒绝。 |
| 申请与扣次 | [StagePolicy.allows](../../../../services/api/app/socai2/runtime_policy.py#L275) 允许申请 8 次，拒绝 9 次。其他条件满足时，已计 7 次允许第 8 次，已计 8 次则第 9 次返回 `model_call_budget_exhausted`。计划中和跳过的步骤不扣次。 |
| 已报用量与预留 | 已报用量按实际报告值累计。下一次所需预留恰好等于余额时可用，超过 1 个令牌时拒绝。缺失用量时按已有预留计入，两者都缺失时拒绝。 |
| 独立限制 | 缺少计量、超出上下文或到达截止时间均拒绝。单条消息字符上限处允许，超过 1 个字符即被[原保护](../../../../services/api/app/_vendor/llm_contract_rules.py#L181)拦截。 |
| 其他配置 | 告警 2 次、Case 6 次不变。事件共用 131072 个令牌、300 秒，工具调用与查询行数上限仍为 0。上下文 65536、事件输出 12288、输入准备上限 1048576 字节及各输入合同保持原值。 |

**未验范围。** 未修改常驻配置或进程，未访问业务库、重放旧轮或执行分批。若采用每批一次加一次综合，8 次仅在尚未扣次时给出最多 7 批的次数上界。实际还受材料容量、令牌和时限约束。原单条消息超限与 R4 大案流程仍未通过。
