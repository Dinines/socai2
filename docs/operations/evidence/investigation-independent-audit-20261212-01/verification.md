# 独立审计复核说明

[审计报告](README.md) · 2026-12-12 · 从 socai2 仓库根目录执行。测试只用于本机复核。原始响应、样本、配置内容和失败堆栈均不随报告收录。

## 一、验证结论

| 顺序 | 既有测试范围 | 通过 | 失败 |
| --- | --- | ---: | ---: |
| 1 | Fusion 告警身份、交付、接收 | 63 | 0 |
| 2 | Fusion 入湖与交付查询限制 | 27 | 0 |
| 3 | A/I 输入、事件交付、阶段历史、调度、Case 范围与队列 | 149 | 10 |
| 4 | 告警受理、事件终结材料、知识、Case 输入、独立 HTTP | 79 | 1 |
| 5 | C3、补查与 Deep、C6 收尾重试、容量预检 | 74 | 4 |
| 6 | 4177 采用依据、交付、执行流程、问题和查询定位 | 41 | 0 |
| 合计 | 六组测试各计最终一次 | **433** | **15** |

首次选取知识测试时修正了文件名前缀，补充仓库根路径后解决 `tools` 模块导入。未显式选择调查策略时告警输入测试还会在 `runtime_policy.py:454` 被拒绝。最终统计使用下列本机策略文件，未修改运行策略。复跑失败小组和诊断断言不重复计数。

### 逐类核查 15 项失败

| 数量 | 文件、位置 | 已定位原因与结论 |
| ---: | --- | --- |
| 7 | [队列 SQLite 替身](../../../../services/api/tests/test_socai2_case_queue.py#L67) | 替身只建立五类表。[队列读取](../../../../services/api/app/socai2/case_reader.py#L198)还要连接告警、读取活动尝试。第一处报缺 `socai2.alerts`，对应行为未验完。不能由此判定真实 PostgreSQL 缺表。 |
| 1 | [手动启动策略断言](../../../../services/api/tests/test_socai2_case_queue.py#L259) | 测试把固定额度与显式策略的计算结果比较，第一条额度断言不一致。应按当前策略及授权上限核定预期。该用例走内部启动方法。 |
| 2 | [Case 提交](../../../../services/api/tests/test_socai2_case_submission_http.py#L48) | 两种普通模式已通过 202 和回执结构断言，精确调用参数断言未包含[适配器](../../../../services/api/investigation_http/adapters/analysis_submissions.py#L16)新增的空 `request_payload`。未证明真实任务已经执行。 |
| 1 | [独立 HTTP 合同](../../../../services/api/tests/test_socai2_http_boundary.py#L600) | 对归一化后的路径和组件递归对比，仅 GET 案件列表 `metric` 增加 `resolved_with_open_tasks`。已核对[已结案交班规格](../../../../openspec/changes/complete-socai2-investigation-chain/specs/socai2-case-investigation-workspace/spec.md#L113)。其余归一化后组件相同。 |
| 1 | [C3 调度](../../../../services/api/tests/test_socai2_case_grounding.py#L51) | 查询替身返回结构缺 `tool_name`，[活动记录器](../../../../services/api/app/socai2/followup_activity.py#L15)取值报错。当前真实回执装配有该字段，未据此认定实际调用失败。 |
| 1 | [历史补查兼容](../../../../services/api/tests/test_socai2_case_grounding.py#L80) | 由当前生成结构去掉 `max_followups` 后直接调用旧恢复入口，`ExecutionAnalysis.questions` 长度不足。断言停在问题数组校验，历史三条补查兼容仍未证实。 |
| 2 | [Deep、C6 背景回执](../../../../services/api/tests/test_socai2_case_grounding.py#L125) | 手工追加的输入条目缺 `original_value`，[选材函数](../../../../services/api/app/socai2/case_c3_input_selection.py#L112)直接读取报错。未到摘要断言。原断言还要求展示执行元数据，需对照当前模型输入规则后再定验收条件。 |

## 二、专门复现

每个脚本使用内存结构、占位内容和临时身份。零退出表示本轮观察到的行为仍可复现。修复后需要核对新的正确预期，脚本退出异常本身不能证明修复成功。脚本不加载现场业务快照，不启动数据库服务、消息系统或模型。

| 脚本 | 报告编号 | 替代边界 |
| --- | --- | --- |
| [incident_scope.py](probes/incident_scope.py) | 01、05 | 构造符合生成 Schema 的事件输出，执行真实接收、投影、C3 请求装配和发布前校验。未执行模型或提交结果。 |
| [incident_failure.py](probes/incident_failure.py) | 02 | 内存工件写入及控制组。执行真实拒绝回执、来源校验、材料冻结和业务变化比较。读取 SQL 检查条件，未在 PG 上跑查询。 |
| [case_members.py](probes/case_members.py) | 03、06、07 | 真实移动、替换、分配和 ORM 语句。SQLite 内存表不模拟 PostgreSQL 行锁、约束、触发器、租户策略与活动回执落账。容量检查限配置和结构。 |
| [human_sources.py](probes/human_sources.py) | 04 | 内存表执行版本写入和读取，替换人员核对和活动回执，调用 C1 资格函数。未跑完整调查。 |
| [interrupted_run.py](probes/interrupted_run.py) | 08 | 单行语句替身检查更新目标，读取使用真实 StageReader 及合成关联行。未模拟真实宕机或事务竞争。 |
| [queue_loss.py](probes/queue_loss.py) | 09 | 使用内存 SQLite、队列替身和单一待办，模拟两次调度之间丢项，未接触实际 Redis。 |

```sh
audit=docs/operations/evidence/investigation-independent-audit-20261212-01
python="$PWD/.local/conda-envs/socai2/bin/python"
shasum -a 256 -c "$audit/sources.sha256"
.local/conda-envs/socai2/bin/ruff check --no-cache "$audit/probes"
for script in "$audit"/probes/*.py
do
  PYTHONPATH=services/api "$python" -B "$script"
done
openspec validate complete-socai2-investigation-chain --strict --no-interactive
openspec validate schedule-streaming-investigation-updates --strict --no-interactive
```

## 三、既有测试的分组与调用

六组各自启动独立 Python 进程，避免两个服务的同名 `app` 包相互影响。以下命令用于本机复核，测试输出留在本地。测试说明只使用通过与失败状态、代码位置和结构差异，不向外转交夹具原件或错误堆栈。

```sh
python="$PWD/.local/conda-envs/socai2/bin/python"
export SOCAI2_INVESTIGATION_POLICY="$PWD/deploy/local-investigation/investigation-policy-case-v1.toml"
(
  cd services/fusion
  PYTHONPATH="../..:." "$python" -B -m pytest -q -p no:cacheprovider --tb=no --disable-warnings \
    tests/test_lake_alert_identity.py \
    tests/test_lake_alert_delivery.py \
    tests/test_lake_alert_receiver.py
)
(
  cd services/fusion
  PYTHONPATH="../..:." "$python" -B -m pytest -q -p no:cacheprovider --tb=no --disable-warnings \
    tests/test_lake_ingress.py \
    tests/test_lake_delivery_read_limits.py
)
(
  cd services/api
  PYTHONPATH="../..:." "$python" -B -m pytest -q -p no:cacheprovider --tb=no --disable-warnings \
    tests/test_socai2_alert_model_boundary.py \
    tests/test_socai2_incident_model_boundary.py \
    tests/test_socai2_stage_history_partial.py \
    tests/test_socai2_incident_delivery.py \
    tests/test_socai2_incident_saved_diagnosis.py \
    tests/test_socai2_analysis_dispatch.py \
    tests/test_socai2_case_allocation.py \
    tests/test_socai2_case_incident_scope.py \
    tests/test_socai2_case_question_continuation.py \
    tests/test_socai2_case_submission_http.py \
    tests/test_socai2_case_update_inputs.py \
    tests/test_socai2_case_page_data.py \
    tests/test_socai2_case_queue.py \
    tests/test_socai2_case_management_contracts.py \
    tests/test_case_knowledge_query_budget.py
)
(
  cd services/api
  PYTHONPATH="../..:." "$python" -B -m pytest -q -p no:cacheprovider --tb=no --disable-warnings \
    tests/test_socai2_alert_ingress.py \
    tests/test_socai2_incident_terminal_material.py \
    tests/test_historical_alert_knowledge.py \
    tests/test_historical_knowledge_sync.py \
    tests/test_case_purpose_knowledge.py \
    tests/test_socai2_case_read_gate.py \
    tests/test_socai2_case_allocation_http.py \
    tests/test_socai2_case_model_boundary.py \
    tests/test_socai2_http_boundary.py
)
(
  cd services/api
  PYTHONPATH="../..:." "$python" -B -m pytest -q -p no:cacheprovider --tb=no --disable-warnings \
    tests/test_socai2_case_final_retry.py \
    tests/test_socai2_case_question_evidence.py \
    tests/test_socai2_case_grounding.py \
    tests/test_socai2_case_preflight_retention.py \
    tests/test_socai2_case_followup_boundary.py
)
(
  cd docs/operations
  PYTHONPATH="../../services/api:../..:." "$python" -B -m pytest -q -p no:cacheprovider --tb=no --disable-warnings \
    test_processing_audit_assessment.py \
    test_processing_audit_delivery.py \
    test_processing_audit_flow.py \
    test_processing_audit_questions.py \
    test_processing_audit_question_queries.py
)
```

两个 change 的严格校验、脚本 Ruff 检查及关键源文件散列复核均通过。未跑全仓回归、现场升级、真实采集消费、真实模型、完整浏览器流程或模型正文质量评价。
