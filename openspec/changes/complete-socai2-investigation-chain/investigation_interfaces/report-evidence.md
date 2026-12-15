# 05 · 阶段报告的关键证据与来源

## 本步要解决的问题

沿用[报告阶段计划](stage-report.md)与[需求 P249](../../../../docs/requirements/ai-soc2-requirements.md#p249)。分析员应能从保存的报告查到每项正式判断引用了哪些观察、哪些是来源标签、哪项反证被哪些题引用，以及该字段当时的原值。上一版已经固定题答、材料范围及校验值，本步只从这些冻结来源读取证据栏目。原稿继续可用，不重存原件，不改既有草稿序列化和摘要。下一步才做实体、时间线等栏目，发布前仍要核对报告时效。

**关键证据的选取口径**是该报告时点正式答复明确列为支持或反证的字段，所有方向均保留。程序不替人评判重要性。正式未决仍可有正反依据。没有现行答复的题单列未答或待复核，暂停的旧答、无关核查、待核提示、模型候选、人工意见和历史卡都不能充当直接观察。保留人工答复、人工复核、方向复核与确认候选的区别。标签的判断用途与原字段角色分开，不能按用途升级成观察。此次不改告警合同、处置、模型计划、数据库、4177 或外部 HTTP。

## 接口与依赖

| 内部入口 | 输入和用途 | 返回 |
| --- | --- | --- |
| `CaseService.read_investigation_report_evidence` | `tenant_id, case_id, report_id`，只读核对草稿和序号 | `ReportEvidence(case_id, report_id, sequence, judgments, observations, source_labels, needs_review, unanswered)`。后两列为题号列表 |
| `CaseService.expand_investigation_report_evidence` | 同上再传 `field: FieldRef(material_id, path)`。只可展开该稿确实引用的一项，调用者不能另选 Run 或替换字段身份 | `ExpandedEvidence(case_id, report_id, sequence, field, uses, value)`。只返回该字段的原始标量和逐题用途，缺失或不符拒绝展开 |

1. 两个入口均先调用 `read_stage_report`。`report_evidence(draft)` 按原题登记顺序投影 `judgments[]`，保留原题、待核命题、判断、题版、答复序号、作答人、时间、方式、缺口和下一步，以及实际取证用的 Run、C1、题目和适用范围。每项 `observations[] / source_labels[]` 有 `field: BoundField` 和 `uses[]`。按材料 ID 和字段路径仅列一次，核对告警、版本及角色的一致性。`uses[]` 按题保留 `question_id, version, answer_sequence, direction`。原值相同的不同材料不合并。
2. `expand_report_evidence` 先检查索引成员资格，再沿每个用途回到答复实际取材的冻结目录。普通答复用原题，跨轮复核用答复内的目标 Run 和目标题，同时核对原题到目标题的连续关系和范围。报告本轮目录不替代这些目录。相同来源只在本次调用中复用，多个来源都要通过。
3. 核实冻结目录、成员、材料号、版本、原材料摘要（有登记时）、路径与字段角色。只读取所选材料的已保存版本，按 JSON Pointer 取值，保留数字零、布尔假和转义路径。引用不存在返回 404，绑定冲突或原件无法核实明确报错。不回落到最新材料，不把缺失记为查空。索引不加载原件，单项异常不妨碍其他项单独回查。
4. 数据沿 `草稿索引 → 原记忆终点 → 正式答复 → 实际取材目录 → 原版字段` 单向读取。不创建记忆、报告、操作或新的调查轮次，不请求模型、插件或响应动作。现行有效性和正式发布沿用后续步骤的独立检查。

## 本步顺序与验收

严格校验后实施上述两个配套入口。沿用合成原题测试，核对同一观察跨题正反引用、相同值的独立来源、标签、未决、暂停、越界、换版及原值类型。隔离 PostgreSQL 16 恢复[前一批已保存的两版草稿](../../../../docs/operations/evidence/investigation-stage-report-20261212-01/README.md)，直接用原编号读回。分别对照正式题答、索引、来源 Run 与逐字段原件。更正后新稿不再接受旧答的字段，旧稿仍能展开，核对前后无业务写入。清理隔离实例和网络，结果记入 `docs/operations/evidence/investigation-report-evidence-20261212-01`。通过只代表来源及字段回查成立。

## 落地与读回

- [读栏目](../../../../services/api/app/socai2/case_service.py#L362)复用原草稿读回，在 [report_evidence](../../../../services/api/app/socai2/investigation_report_evidence.py#L152) 对正式题答建立逐字段引用。设备、账号等具体对象的判断仍受原题范围约束。列表不会复制原始字段值。
- [展开一项](../../../../services/api/app/socai2/case_service.py#L369)在只读事务中按原稿取数。传 `field=FieldRef(material_id=item.field.material_id, path=item.field.path)`。[expand_report_evidence](../../../../services/api/app/socai2/investigation_report_evidence.py#L325) 仅为命中的字段建立用途列表，逐项检查[答复实际来源](../../../../services/api/app/socai2/investigation_report_evidence.py#L186)。同一轮内共用原件只读一次，不同轮各自核实。任何一个来源不符均拒绝拼接。
- [正式判断](../../../../services/api/app/socai2/investigation_report_evidence.py#L28)的 `method` 取 `manual`、`recheck`、`direction_review` 或 `candidate_confirmation`。候选经人工确认时，`actor_id` 对应确认人，不能因此把模型撰写的答复归为独立人工观察。若同时涉及新增成员核查，仍按复核轮次定位原件。
- [用途和字段合同](../../../../services/api/app/socai2/investigation_report_evidence.py#L50)按 `question_id, version, answer_sequence` 接回该题。`support / counter` 描述该题对该字段的引用方向，`observation / source_label` 描述字段角色。`source_label` 包括未被认定为直接观察的来源字段。`needs_review / unanswered` 列原题编号。只完成核查、未被正式答复引用为正反依据的字段不进入本栏目。
- `report_evidence_not_found`（404）表示该报告没有引用所选字段。`report_evidence_invalid`（409）表示同一引用的绑定冲突或重复。`report_evidence_source_mismatch`（409）表示实际取材目录、关联、原版本、路径、角色或原值核对失败。草稿本身缺失或校验失败时沿用[草稿读取错误](stage-report.md#已接入的调用与错误)。

[已保存两版报告的数据库验收](../../../../docs/operations/evidence/investigation-report-evidence-20261212-01/README.md)通过。程序可以证明引用来自何处，仍需分析员判断该字段能否支持相应结论。
