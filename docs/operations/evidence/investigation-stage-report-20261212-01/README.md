# 阶段报告草稿 · 更正前后读回

2026-12-12 · [接口与范围](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/stage-report.md) · [调查进度图](../../../../openspec/changes/complete-socai2-investigation-chain/alert-investigation-progress.svg) · [记忆进度图](../../../../openspec/changes/complete-socai2-investigation-chain/investigation-memory-progress.svg)

在独立 PostgreSQL 16 中恢复[逐题确认的合成案件](../investigation-confirm-20261212-01/README.md)。按当前序号请求阶段草稿，再更正已核新增告警使用的一项支持依据，以新序号取第二版。**旧稿原答可查，新稿对应题转待复核，其他题保持原样。** 同案报告只保存版本索引和校验值，原始材料和正式答复仍从各自的冻结来源读取。

## 核对结果

| 检查 | 结果 |
| --- | --- |
| 首稿与来源 | 对照全部登记题、整案成员、原题版本、答复、引用方向、缺口和下一步。正式未决与待复核分开，未决保留已给出的答复 |
| 支持依据撤回 | 对应批次退回待核。新稿该题没有现行答案，也无冒用的旧正反引用。另一批仍有核查记录，保留其原始核查方向 |
| 历史读取 | 更正后读回首稿与更正前逐项相同。新旧报告分别有自己的编号和记忆终点。两份草稿的索引、来源与报告摘要校验值和实际读回一致 |
| 重放与拒绝 | 同一请求在更正前后均返回原回执。新请求携带过期序号、沿用原操作号改参数均拒绝，未写入新工件 |
| 写入范围 | 比对本案演练前后的保存对象，新增两份索引及一次独立更正，另有相应操作回执。原工件、调查 Run、案件采用、结果与原件均未变。无模型或插件请求 |

隔离演练（本机留存 `report.py`）正式批 31 项检查全部通过，预检和正式批的隔离容器及网络均已清理并核实。[定向测试](../../../../services/api/tests/test_socai2_investigation_stage_report.py)共 7 项，覆盖多个题共用字段、限定成员、未答和未决、索引题版不符，以及原件已换版而记忆尚未更新。换版测试使用模拟的数据库读回，分别验证旧目录的材料指针不符、新目录与旧答的字段内容不同，两条路径均拒绝保存。含上述测试的服务定向回归共 498 项通过。

## 复验入口与限制

仓库根目录执行 `bash docs/operations/evidence/investigation-stage-report-20261212-01/run.sh verify`。依赖项目本机 Python、Docker 及上批受控合成导出。恢复脚本（本机留存 `verify.py`）在新隔离库还原冻结工件，调用真实服务并重新开事务读回。执行脚本（本机留存 `run.sh`）为每次演练分配独立目录。正式批位于本机 `.local/validation/investigation-stage-report-20261212-01/run.CNw0GYdw/`，保存两次请求和回执、两版草稿、更正后历史读回、拒绝结果、保存快照和检查记录。未复制原件到仓库。

本次是内部服务验证，沿用已冻结的模拟确认。未生成新的调查 Run，未发布完整报告、采用案件结论或触发处置。未测试真实模型的综合判断质量和现场环境。
