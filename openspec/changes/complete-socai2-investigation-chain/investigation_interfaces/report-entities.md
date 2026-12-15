# 05 · 阶段报告中的关键实体与逐题依据

## 本步范围

承接[报告草稿](stage-report.md)与[关键证据](report-evidence.md)，完成[需求 P244](../../../../docs/requirements/ai-soc2-requirements.md#p244)中可从正式引用定位的实体。分析员要知道某个对象在哪条告警中出现、哪项属性被哪道题用作支持或反证、当时的适用范围，以及原值还能否回查。后续时间线只取行为时间，关系和影响另需独立依据。此步不推断同一身份、IOC、风险或受影响资产，不从答复正文、检测名称、命令行或外部知识抽取对象。不改告警合同、草稿和记忆，不接新模型、外部 HTTP 或 4177。

## 选取规则

1. 只有报告时点有正式答复的题才可提供实体来源。对该版 `support / counter` 中角色为 `observation` 的字段，按项目已有的 OCSF 路径识别。保留正式未决的原始引用。待复核、未答、未引用、仅列入逐条核查以及 `source_label` 都不提供实体。
2. 沿用 `ocsf_json`、`raw_json/ocsf_event` 和 `raw_json/raw_event` 三种实际材料路径。字段表里的点号表示层级。只按字段结构取数，保留原值和类型。时间、命令行及端口不充当实体标识，仍可从证据栏目单独回查。
3. 同一告警、材料版本和原始对象路径下的已引用属性组合成一项，逐个属性保留用途。即使两个属性属于同一对象，也不能把题目对其中一个属性的引用扩大到另一个。不同来源记录、父子进程、主体和目标、源端与目的端均分开。不同材料根的镜像位置也不计作独立佐证。实体行数不代表真实对象总数。

| `kind` | 对象路径 | 允许进入该项的标识属性 |
| --- | --- | --- |
| `device` | `device` | `hostname / name / ip` |
| `user` | `user`、`actor.user` | `name` |
| `process` | `process`、`actor.process`、`process.parent_process` | `process` 可取 `pid / name`，另外两种按现有观察路径仅取 `pid` |
| `file` | `file`、`process.file` | `file` 可取 `name / path`，后者仅取 `path` |
| `endpoint` | `src_endpoint`、`dst_endpoint` | `ip` |

## 调用、输出与依赖

`CaseService.read_investigation_report_entities(tenant_id, case_id, report_id) → ReportEntities`。只读事务先 `read_stage_report` 校验原索引并还原固定序号，再由 `report_entities(store, draft)` 取[证据索引](report-evidence.md)。字段回查与单项展开共用来源核对，一次请求内复用同轮目录和同题范围校验，同一材料同一轮次只读取一次，按材料分组释放原件。多题共享的字段须按各自取材轮次全部核实，原值或角色有冲突时不拼接。

- `case_id, report_id, sequence` 标明历史位置。`entities[]` 依首次引用的顺序返回 `kind, alert_id, material_id, revision, object_path, attributes[]`。每个属性含 `name, value, field: BoundField, uses[]`，用途保留 `question_id, version, answer_sequence, direction`。
- `questions[]` 只列本次实体属性或未能回查字段实际涉及的题。包含 `question_id, version, answer_sequence, verdict, run_id, context_artifact_id, source_question_id, source_question_path, scope`。按题号回接正式答复的实际范围和来源，无需重复写入答复正文。
- `unavailable[]` 保留已引用但原值无法核实的 `field, uses, reason`，不返回未经核实的值。其余字段独立保留。`needs_review, unanswered` 沿用草稿证据栏目。没有合格字段时返回空列表，不推定案件没有实体。草稿或证据索引本身无效时沿用原错误，不伪装为空结果。

## 实施顺序与通过条件

严格校验现有 change 后，只做本步。先接共享的取材校验和内部读取入口，再在合成原题上核对五类路径、同物多属性、反向引用、零值、同名不同材料、标签和未引用字段排除、跨轮冲突及独立有效字段。保留证据单项展开原合同。复用[上批原稿验收](../../../../docs/operations/evidence/investigation-report-evidence-20261212-01/README.md)的隔离库恢复方式，按上次保存的更正前后两份原稿读取，逐项对照正式引用、适用范围、证据栏目和原版材料。确认旧稿可查、新稿不泄漏暂停的旧引用、重复查询不写入，清理隔离资源。记录放在 `docs/operations/evidence/investigation-report-entities-20261212-01`。本步仅验证按来源展示，不代表已认定恶意、已发布报告或已完成整个 P244。

## 当前接线与验证

[只读服务入口](../../../../services/api/app/socai2/case_service.py#L378)调用[实体投影](../../../../services/api/app/socai2/investigation_report_entities.py#L82)，按材料分组使用[逐项来源核对](../../../../services/api/app/socai2/investigation_report_evidence.py#L250)和[原版读取](../../../../services/api/app/socai2/investigation_context_inputs.py#L98)。[隔离库回查](../../../../docs/operations/evidence/investigation-report-entities-20261212-01/README.md)已验证两版的范围、引用和原值，合成测试另验跨轮原值冲突时单项不可用及同对象其他属性的保留。
