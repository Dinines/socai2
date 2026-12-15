# 05 · 只补核有遗漏或方向冲突的题

[补核入口](../../../../services/api/app/socai2/case_service.py#L252) · [按号读回](../../../../services/api/app/socai2/case_service.py#L259) · [输入输出](../../../../services/api/app/socai2/investigation_answer_contracts.py) · [选题和合并](../../../../services/api/app/socai2/investigation_followup.py) · [隔离验证](../../../../docs/operations/evidence/investigation-followup-20261212-01/README.md)

## 本步目标

上次模型一包回答两题，第一题可留候选，另一题漏核原件字段且有方向冲突。允许在相同材料上显式发起一次独立补核，在原分析旁查到每个待核字段之前和之后的判断、理由、来源和未解决的问题。原整案请求、可见原答、旧候选、正式题答和基线均保持原样。只接内部服务。本步不增加自动重派、分批综合、正式采用、外部操作或新的数据库表。

## 输入、处理和读回

1. `CaseService.supplement_investigation_analysis(tenant_id, case_id, MemoryFollowupRequest(operation_key, analysis_id), *, actor, gateway=None)`。根据原分析号找同案的完整单包。读取原答、计量和字段绑定，重建题目、字段集合并复核原检查。原分析已正常返回、存在核验结果、仍适用且有可补题时才会发送。只处理退回原因全是 `missing_check` 或 `direction_conflict` 的题。没有可补题、整份不可解析、执行未知、过时、补核的补核都不发起。
2. `prepare_followup` 由程序确定每题需要重查的字段。模型需要独立解释证据相对于命题的方向，并结合全题观察给出新答案。只给退回题的原问题、命题、证据要求和范围。待补字段提供局部代号、对象、时间、字段路径、原值及来源角色。同题其余字段只作判断整题的只读参照。省去其他题、历史卡、旧答、旧判断方向及原校验提示。每个待补代号在输出 Schema 中是一个必填键，均可答支持、反驳、背景或不明，须说明理由。
3. 以父分析号唯一认领一次补核，换操作键不能增加次数。同键读取旧回执。补核是独立命令，使用本次显式操作的时限，按当前策略将父分析的已用调用和 token 一起计入上限。复用正式网关、完整请求计量、发送前持久化及完成后时效核对。复核时先核案内记忆位置、范围和原件指针。模型调用在事务外执行。未知不自动重派。
4. `review_followup` 核验应查和实际键集合、方向、角色和理由。只合并按原答逐字保留的非目标核查项与实际返回的目标项，重新核验本题完整候选。不能用旧方向填补遗漏。模型提出异议时保留新理由并待人工复核，不能直接覆盖原答。初答的合格题原样带入。不得将补齐字段当作已经解决方向冲突。
5. 返回 `MemoryAnalysisReceipt`，用新 `analysis_id` 调 `read_investigation_analysis`。复用请求、可见响应和核验工件，`parent_analysis_id` 定位原分析。`changes[]` 保存 `question,ref,issue,before,after,status`，`mapping` 查原件和路径。`questions` 展示两轮合并后的题级候选和退回原因，`delivery` 按合并覆盖计算。`freshness` 是提交核验当时的状态，迟到仅留历史。若补核中断仍可按父分析号查原题。

核验完整字段代号的存在性和题目归属，网关错误不得送入候选，凭据回显即使经过 JSON 转义也不入可见原答。本机 4177 在当前记忆下按题只读展示补核前后的核查方向、理由、异议和原件入口。只使用可核对的同案记录，标记当时的题版和未自动采用的状态，不改写正式答案。

## 实施与验收

先严格校验，再并行实现题级补核、服务和保存读回、隔离库脚本及定向测试。先验不提示原方向、受限字段集合、独立候选不变、异议保留、不可重发、过期拦截和额度。再从[上轮冻结单案](../../../../docs/operations/evidence/investigation-answers-20261212-01/README.md)的原生导出在新隔离库还原。核对当时案内原件和工件、题版及旧答，保留原时间和来源身份。只发起新的补核，实测一次本机生成并按新旧分析号读回。分开记录程序核验、字段完整性、方向和模型交付情况。原档保留，本机 4177 追加本批，定向清理临时服务。证据目录 `docs/operations/evidence/investigation-followup-20261212-01`。
