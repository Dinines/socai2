# 冻结调查材料的一次真实逐题作答

2026-12-12，本机单案、两道原题、整案一包。两批合计只发送一次生成请求。最终批的 35 项程序检查通过，**模型部分交付**。原始记忆、冻结包和原基线 Run 保持不变，没有自动采用或补采。

| 批次 | 状态 |
| --- | --- |
| `run.kHFHzwKF` | 取材读回后，验收脚本将取材结果与输入配置存为同名文件，独占写入失败。尚未进入分析入口，未发生成请求。保留原档并清理临时容器、网络。 |
| `run.IiMlSI5e` | 修正验收文件名，用新项目和独立库重新建案。执行返回，保存时仍有效。两题中一题形成候选，另一题退回。已核临时容器、网络均移除。 |

## 逐题与保存核对

- 第一题的答复覆盖本题全部字段，原先标明用途的依据方向一致，保留待人工核查的候选。
- 第二题可解析，但一项核查方向与已记用途冲突，另有一项遗漏。对应 `direction_conflict`、`missing_check`，未将该题作为候选。两题都能按分析编号查回原答。
- 验收脚本（本机留存 `scenario.py`）独立比对字段代号与冻结原件编号、版本、路径、值、所属题和用途。逐题验证核查完整性、已有证据方向及结论所需依据，结果与服务复核一致。相同操作键读回同一结果，未再次发起调用或写入。35 项检查包括保护退回题的逻辑，不计作模型答题正确率。
- 通过上批原生查询（本机留存 `../investigation-context-20261212-01/snapshot.py`）导出单案。另核对请求、可见原答、题级核验工件各一份，实际提交的消息和输出 Schema 与留档相同，可见原答与按号读回、数据库导出逐字一致。原基线步骤为空，本次独立分析未占用基线步骤。已增量登记[本机 4177](http://127.0.0.1:4177/#answers)，浏览器核对当前两道题和请求、原答、逐题核验三份工件均可打开，先前案件登记保持不变。

## 逐题核验与独立审查

[程序入口](../../../../services/api/app/socai2/investigation_answers.py)和[字段级校验](../../../../services/api/app/socai2/investigation_answer_review.py)按[本步合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/memory-answers.md)实现。请求按冻结包唯一登记，未知不得重发。先保存模型响应，再核验候选。重读时核对工件编号、长度、摘要和请求计量。

局部审查发现，异常角色正文可能在判错前进入回执，另有正文直接写入别题编号但结构化引用合法的情况。已补角色前置校验和明确字段编号的归属检查。修正后只读重放本批冻结包和已存返回，消息、代号映射、可见响应和逐题核验与原结果一致。未重复调用模型。编号检查不能证明模型已正确理解反证。

服务定向测试 211 项通过，其中[网关](../../../../services/api/tests/test_socai2_investigation_answer_gateway.py)、[按题核验](../../../../services/api/tests/test_socai2_investigation_answers.py)、[提交与读回](../../../../services/api/tests/test_socai2_investigation_answer_service.py)共 51 项。另有 10 项编排测试通过。越题、标签单独定性、迟到结果、发起后中断、同包换键、部分包拒绝等负例使用合成输入或替身。Ruff、shell 语法和 OpenSpec 严格校验通过。

## 复验路径与边界

从仓库根目录运行 `bash docs/operations/evidence/investigation-answers-20261212-01/run.sh` 会新建独立批次并尝试一次真实生成。已有批次只读保留。依赖项目本机 Python、Docker Compose、已缓存的 PostgreSQL 16 和 Qdrant 1.7.0（本机留存 `../memory-selection-20261212-01/baseline/compose.yaml`）、本机 Ollama 嵌入及生成模型。复用[上批原题和取材路径](../investigation-context-20261212-01/README.md)，经真实人工反馈、知识卡写入与索引、原生冻结和 LangGraph 取材后，调用 [CaseService](../../../../services/api/app/socai2/case_service.py) 的 `analyze_investigation_context` 和 `read_investigation_analysis`。

本机适配器（本机留存 `gateway.py`）核对忽略目录 `.local/validation/memory-scope-20261212-01/model.json` 与本机试验配置（本机留存 `../memory-scope-20261212-01/model/profile.json`），只访问回环地址。临时调查策略仅将模型别名绑定成本机实际模型。适配器按完整请求的 UTF-8 字节数加安全余量和 Deep 档输出上限保守预留，另核本机声明的上下文容量。模型请求沿用正式入口组装的消息、输出 Schema、温度与输出上限。只保存可见回答、结束状态和报告的用量，不保存隐藏推理。未验生产租户网关、正式后端分词器、分批综合、自动采用或现场质量。

受控原档在 `.local/validation/investigation-answers-20261212-01/run.*/`。最终批 `run.IiMlSI5e/export/` 中的单案快照及清单已通过 SHA-256 和 `page_export` 校验。
