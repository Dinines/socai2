# P1-01 · 事件诊断在 Case 内的实际覆盖

2026-12-12，V1.1 工作树。本批仅验[方案第一步](../../../../openspec/changes/schedule-streaming-investigation-updates/investigation-audit-p1-20261212.md#p1-01-事件结论只关联实际分析过的本案成员)。[原审计 01](../investigation-independent-audit-20261212-01/README.md)及原探针保持不变。结论适用于本机工作树、隔离数据库和下述离线检查，未部署。

## 业务结果

| 本案成员与事件诊断的关系 | 本轮应有结果 | 验证 |
| --- | --- | --- |
| 仅含已分析成员，含分析后待核 | 整体结论只关联这些本案成员，保留待核语义 | 通过 |
| 同时含已分析和未审阅成员 | 保留全案调查范围及 I 原选入范围，仅已分析交集可作为总体结论归属 | 通过 |
| 只含未审阅成员 | 保留本案原件，无总体判断引用，不能用空归属作为共享依据 | 通过 |
| 覆盖分类缺失、交叠、成员不全或来源不匹配 | 排除相关总体判断，合法的独立发现仍保留原始范围 | 定向测试通过 |
| 旧 C1 或旧 C3 账本记录过宽的关联 | 后续新取材按同一冻结来源重新核对，不改原记录，不从原件兜底恢复无效判断 | 定向测试通过 |

成员范围的核定在 [case_incident_scope.py](../../../../services/api/app/socai2/case_incident_scope.py) 完成。新旧材料通过 [case_incident_material.py](../../../../services/api/app/socai2/case_incident_material.py) 的 `bindings` 共用原路径、适用性与关联范围。原选入和实际分析分别可查。跨成员发现与问题保留自己的声明范围，案外发现仅能按可核实的明确依赖带入，不绑定本案成员。未审阅的成员占位记录不作发现。未改变 I 原件、业务变化摘要、告警 HTTP 交接字段或历史 Run。

## 验证经过

1. 原有两组定向测试分别通过 110 和 52 项。增加覆盖目录核验用例后，修正前 9 项失败、2 项通过。材料路径首组 6 项均复现未审阅成员被带入或越界关联。独立复核指出旧格式分支仍信任缓存标志，新增旧目录冲突反例先失败，再统一校验旧取材和依赖恢复。
2. 最终直接回归 **184 项通过**。包括[成员目录](../../../../services/api/tests/test_socai2_case_diagnosis_coverage.py)、[新旧材料取材](../../../../services/api/tests/test_socai2_case_material_coverage.py)、原有跨成员、显式案外依赖和更新比较用例。等级意见测试仍核原选入范围，补核未审阅成员不得成为本案关联。没有更改模型提示样本或历史原答。
3. 复用本机 PostgreSQL，新建独立验证库。两个隔离批次分别用同一轮 I 的不同 Case 范围，合计六案。走实际任务、尝试、I 交付、C1 冻结、C3 请求与保存，模型和外部依赖使用受控替身。受控停止发生在 C3 完成之后，Case 任务与 Run 按测试停止记为失败，尝试已结束，无重试。随后生成新 I，以只读 ASGI HTTP 读取旧 Run 的清单、C1、模型视图和请求，对照数据库原件及摘要通过。专用库留存复核，未新增容器或网络。
4. 第二个有效批次包含表中前三种成员组合。用同批实际落库的 C1、C3 账本和原件离线重建 Deep 与 C6 输入，核对可引用成员、原范围、角色、工件身份和历史摘要，通过。此处验证构造出的请求，不包含 C4–C6 真库执行、真实模型正文质量或生产效果。
5. 以 `update_processing_audit.py` 分批导入本机 4177，新增六份隔离案例。既有索引记录逐项保持一致，临时回环 HTTP 校验首页与六份详情逐字节一致，校验后关闭临时服务。未发布到 21。中间调试批 `reviewed-02` 保留脚本环境及断言失败，未并入通过项。

## 扩展回归的两项未通过

扩围后共 265 项，其中 263 项通过，以下两项失败。用进程内加载的改动前 C3 相关实现单独运行两项，复现相同失败位置和原因。四个有原审计指纹的相关模块比对一致。未切换工作树或修改这两条断言。

- `test_socai2_case_program_output.py::test_overlong_original_is_rejected_and_partial_retains_independent_units` 预期超长原文触发拒绝，现有程序生成观察正文路径未抛出该异常。
- `test_socai2_previous_analysis.py::test_c3_actual_view_has_history_and_aliases_without_backend` 在 `selected_profile` 报 `case_input_profile_changed`，旧快照与当前配置身份不匹配，未进入本步选材。

保留以上失败，不能据此声称扩展回归全部通过。P1-02 至 P1-04 和整轮结束审计均未在本批实施。

## 复核入口

在仓库根目录使用项目 Python。下列命令仅执行定向测试或读取已有隔离导出，不重派旧任务。测试及原件留在受控本机，避免将具体记录或错误正文带入外部服务。

```sh
export PYTHONPATH="$PWD/services/api:$PWD/services/api/tests:$PWD/docs/operations:$PWD"
export SOCAI2_INVESTIGATION_POLICY="$PWD/deploy/local-investigation/investigation-policy-case-v1.toml"
.local/conda-envs/socai2/bin/python -m pytest -q --tb=no \
  services/api/tests/test_socai2_{case_material_coverage,case_diagnosis_coverage,severity_opinion,d4b_independent,case_incident_scope,case_model_boundary,case_followup_boundary,incident_terminal_material,case_update_inputs}.py
.local/conda-envs/socai2/bin/python docs/operations/evidence/case-incident-analysis-coverage-20261212-01/verify_frozen.py \
  .local/validation/p1-01-scope-pg-20261212-01/reviewed-03/page-ready
```

扩展组增加 `incident_delivery`、`case_question_evidence`、`case_program_output`、`case_citation_quality`、`c3_completion` 和 `previous_analysis` 六个同前缀测试文件。定向、扩展和对照记录在 `.local/validation/p1-01-coverage-20261212-01/`。隔离 PG 脚本、请求及读回保存在 `.local/validation/p1-01-scope-pg-20261212-01/`，有效导出为 `page-ready/` 和 `reviewed-03/page-ready/`。本机已有导出可使用[冻结核验脚本](verify_frozen.py)复查，外部无需获得任何原件。
