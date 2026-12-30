# 02 · 进行中的调查遇到新告警、事件重诊和人工改判

本步对应 [R1b 实施合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/alert-investigation-implementation-20261229.md)。[01](../incident-selection-r1a-20261229-01/README.md)处理下一轮如何选材。本步保护已经冻结输入的轮次，覆盖从首次模型调用到发布、读取及明确办理。实施与验收由两个会话分别完成，验收只针对本机版本。

## 页面和业务结果

| 调查中发生的变化 | 原轮与案件当前判断 | 记忆、建议和后续办理 |
|---|---|---|
| 同一事件有了独立新警，单警案未接收，原依据也未改变 | 案件成员不变。原轮仍可按既有条件采用 | 不因事件数量增加启动整案生成 |
| 整事件案通过跟随入口实际接收新警 | 同一新警只入案一次。原轮保留原成员清单、报告和完成状态，范围已过期。自动采用、人工采用都受阻 | 题级记忆未开始时记录停止原因。同一任务重复进入仍返回原停因，不产生新候选 |
| 已用事件结论、反证、待核问题或本案覆盖变化 | 按变化类型说明原因。旧报告仍可读，不能替新版本签收 | 不从过期判断生产当前建议。允许按历史来源查看 |
| 重诊仅换编号，或仅案外发现改变 | 记录事件版本变化，不声称本案结论反转。未证等价，旧轮不能重新签收 | 不凭换号额外调用模型。独立等价证明按[业务设计 §5.3](../../../design/alert-investigation-refactor-20261229.md#53-解释旧判断为何过期是否需要更新)只用于解释 |
| 案外成员曾被所用事件诊断选中，原件换版或撤回后又恢复 | 即使诊断指针未变，也要重核该来源。中间断开不能靠恢复旧指针消除。成员不会因此加入案件 | 原判断保留采用历史，现行时效及历史建议分别读取 |
| 单警人工反馈、案件适用的任务反馈改变 | 使用它的旧轮不能写成当前判断。仅管理字段变化和撤回已在案外的无效反馈不误伤本轮 | 新反馈只有在范围及引用适用时才纳入判断 |
| 办案人先作出新的案件判断 | 人工判断保留。旧模型轮可正常交报告，不能自动替换人工判断。之前打开的采用预览失效 | 仅有人工作出新判断且证据仍有效时，重新预览可按原办理条件显式选择模型报告。范围或证据失效时刷新也不能采用 |
| 办案人在调查进行期间结案 | 原轮不得自动重开或推动当前判断 | 重开仍走原有显式业务操作 |

## 依据如何核对

1. [冻结材料](../../../../services/api/app/socai2/baseline_context.py)按案件和轮次绑定实际采用的事件条目、事件入选成员、告警原件、时间来源和有效反馈。[来源目录](../../../../services/api/app/socai2/baseline_basis.py)用于校验。案外入选成员保留来源关系，不写成案内观察。
2. [增量 139](../../../../services/api/migrations/139_socai2_baseline_basis.sql)按租户、来源类别和来源标识记录引用变化。核对当前成员、运行清单所指的输入与策略、配对告警查询回执及有效反馈。旧版首次冻结时没有新版依据的结果保留历史，读取时标明无法核实，禁止静默补写旧快照。
3. 输入是否仍相同由 `baseline_input_freshness` 返回。自动写入另用 `baseline_write_freshness` 核新人工判断及结案状态。[人工提交](../../../../services/api/app/socai2/case_adoption.py)在锁内重核依据和预览令牌。[调查记忆](../../../../services/api/app/socai2/investigation_task_budget.py)、[证据目录](../../../../services/api/app/socai2/baseline_evidence_index.py)和[风险意见](../../../../services/api/app/socai2/subject_risk_opinions.py)也检查写入条件。
4. 新装经 `init_socai2_current.sql` 或 `init_socai2_current_reader.sql` 进入[同一迁移入口](../../../../deploy/database/baseline_basis.sql)。存量 138 经 [install_reader.py](../../../../deploy/database/install_reader.py) 的 `baseline-basis` 操作升级。先完成数据库增量，再启用依赖新函数的服务。保留 123–138 和 V1 原件。

## 主会话验收

隔离 PostgreSQL 16、真实事务和独立读会话。模型、外部查询使用替身。主验在首次案件模型请求期间，经另一笔事务完成变化，核对原轮 ID、成员、冻结材料摘要、结果、采用资格及案件当前指针，再从独立读连接核验。测试新警均用新身份。改动历史材料指针只用于模拟已有版本及撤回，不提供修改原警的业务入口。

修改前对照复现了两项缺陷。单警案遇到未入案新警时被误判过期。整事件案收到新警后，旧轮在题级记忆检查中断。中途验收还发现人工改判后刷新预览仍被拒绝，以及首次绑定前已停的题级任务重入后抛错或改变原停因。各项均按原行为要求回测。

### 复验入口和口径

主会话共验 **135 项，全部通过**。其中 72 项使用隔离 PostgreSQL，63 项离线。按最终测试入口和独立断言计数，同一业务场景可能有不同入口。未叠加修改前的对照、实施会话结果和中间复跑。临时 PostgreSQL 实例已移除，容器、网络和卷集合与开始前一致。

| 范围 | 主验入口与断言 |
|---|---|
| 本步仓库测试 | [在途调查](../../../../services/api/tests/test_socai2_baseline_basis_pg.py) 24 项，覆盖单警与整事件两种接收范围、原件及时间、诊断换版与本案变化、撤回和恢复、手工反馈、结案、判断与回执、原件目录缺失和旧快照。断言分别落到数据库、结果读取、自动采用、预览、人工提交、风险和建议 |
| 既有报告和任务 | [签收验证](../../../../services/api/tests/test_socai2_case_statement_support_pg.py) 5 项及[任务反馈](../../../../services/api/tests/test_socai2_investigation_task_feedback_pg.py) 4 项。核覆盖、报告签收、原题候选及后续人工确认 |
| 主会话独立构造 | 控制组、单警、整事件、换号、实质结论、单警人工反馈、管理字段、任务完成、在途案件改判、晚到查询回执共 10 项。另以隔离库角色连接适配运行[响应建议](../../../../services/api/tests/test_socai2_response_advice_case_pg.py)中当前版本切换及新采用才登记的 2 项。旧库补 1 项，用升级前实际保存的调查读取报告、原快照、摘要和预览 |
| 上一步关联回归 | [接收和版本](../../../../services/api/tests/test_socai2_activity_follow_material_pg.py)、[活动流](../../../../services/api/tests/test_socai2_activity_flow_pg.py)、[优先取材](../../../../services/api/tests/test_socai2_incident_priority_pg.py)、[分批](../../../../services/api/tests/test_socai2_incident_batch_execution_pg.py)合计 23 项 |
| 安装、清单与离线程序 | [安装](../../../../deploy/database/test_reader_install.py)、[清单](../../../../deploy/aisoc21/test_investigation_release.py)、基础上下文、执行、准备、重试、人工判断合同、题级记忆和执行组合共 66 项。主会话为 3 项安装测试提供独立建库配置，余 63 项为离线验证。组合运行中曾发现题级记忆替身被后续模块保留，修改前同顺序也复现 11 项失败。修正测试隔离后按原顺序全过 |

**安装与隔离。** 验证空库新装及存量库升级，同名函数定义一致。对新装后的离线授权再检查，写入角色可经业务触发器更新来源修订，无直接修改目录的权限。新目录的读取角色使用租户隔离。切换租户不能看到原目录或把旧轮核为当前有效。

复测时从仓库根目录运行。先用带 139 的隔离库配置设置 `SOCAI2_ACTIVITY_FLOW_PG`，配置放在本机受控的 `.local/validation` 目录。核对实际执行数，缺少配置会跳过 PG 用例。

```sh
PYTHONPATH="$PWD/services/api:$PWD/services:$PWD/services/api/tests" \
  .local/conda-envs/socai2/bin/python -m pytest -q \
  services/api/tests/test_socai2_baseline_basis_pg.py
```

本步从仓库根检查 20 个 Python 文件，Ruff 通过。切到 `services/api` 单独调用时，模块导入归类不同，4 个测试文件会报 6 条 I001 排序提示。保留仓库根目录的归类。

**接口与查阅。** 相对第 02 步开始时保存的源码快照，对外调查 OpenAPI 完整排序后相同，含 93 条路径、291 个结构。该比较不消除先前与旧发布合同的期限字段差异。通过只读一致快照与 `update_processing_audit.py` 更新[本机 4177 静态工作台](../../../../deliverables/investigation-validation-20261106/processing-audit/index.html)，按 `R1b-single`、`R1b-whole`、`R1b-changed`、`R1b-human` 查阅。新增四案均核到对应实际 Run 和步骤，原索引记录全部保留。页面标有隔离库和模型替身。没有发布到 21。

**未计通过的历史辅助程序。** `test_socai2_case_adoption_pg.exercise` 仍在读取旧建案回执字段，修改前已无法进入采用环节。`test_socai2_case_boundary_pg.run_checks` 的旧诊断替身也未适配当前结构化请求。实际办理经现有 HTTP 用例、原生案件服务及新测试验证，晚到查询已通过现行调查链复验并纳入本步 24 项。没有为旧夹具改业务接口。

**后续边界。** 第 03 步再核证据引用资格。独立等价证明、题级撤回重放、自动接收策略、统一积累变化和自动增量派发均不在本步。未运行真实模型、上游检测、生产告警接入、真实响应或正式站联调。端到端调用质量和 21 现场行为待相应批次验证。
