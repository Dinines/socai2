# 阶段报告 · 从正式答复回查原始依据

2026-12-12 · [设计和查询接口](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/report-evidence.md) · [前一批保存的两版草稿](../investigation-stage-report-20261212-01/README.md) · [记忆进度图](../../../../openspec/changes/complete-socai2-investigation-chain/investigation-memory-progress.svg)

## 使用效果

同一原始字段可以在不同题中有不同用途。报告把字段列一次，保留各题的题版、答复序号和支持或反驳的方向。可用材料编号和路径逐项展开。来源标签和实际观察分开，正式答复标明是直接作答、复核，还是由人确认的候选。未决仍能查证，暂停的旧答只能在对应历史版本查。

## 直接核对

| 环节 | 通过情况 |
| --- | --- |
| 恢复原稿 | 直接恢复上一批隔离库保存的两份合成草稿和依赖。原编号、版本、摘要和正式记忆均匹配，未重建调查 |
| 定位取材轮次 | 首稿正式未决题的复核轮次与原题登记轮次不同。按人工确认时的目标题、取材轮次、冻结目录和范围回查，能对上原答和逐项引用方向 |
| 先查更正后再查原稿 | 本例更正后整份草稿没有现行答复，逐个查询前稿的引用均返回 `report_evidence_not_found`（404）。对前稿单独展开每个字段均成功，原告警、版本、字段路径、原始 JSON 类型和值逐一相符 |
| 只读 | 两份索引重读一致。对照恢复时与读取后的本案保存记录，没有新增调查轮次或业务写入。无模型与插件请求 |

隔离 PostgreSQL 16 正式批和优化后复验分别通过同样的 18 项检查，两次读回结果一致，预检和两次验收的临时容器、网络均已清理。单项展开只构建该字段的引用列表，取原件之前先核对冻结目录中的材料编号和版本。

[定向测试](../../../../services/api/tests/test_socai2_investigation_report_evidence.py)共 9 项。合成双轮测试用同一字段支持全案复核题、反驳限定范围题，逐个验证两个轮次的来源。改变关联、版本、字段角色或跨轮原值，均拒绝展开。另验同值不同原件不合并、零与布尔假保留类型、转义路径、未答和更正隔离、错版不读其他材料。含本步的服务定向回归共 507 项通过。

## 复验和边界

从仓库根目录运行 `bash docs/operations/evidence/investigation-report-evidence-20261212-01/run.sh verify`。依赖本机项目 Python、Docker 和上一批 `run.CNw0GYdw/stored.json`。见启动和清理脚本（本机留存 `run.sh`）与实际核对流程（本机留存 `verify.py`）。冻结输入、索引、展开结果和错误回执留在受控目录 `.local/validation/investigation-report-evidence-20261212-01/`。首次验收为 `run.InifFCua`，优化后复验为 `run.7JCfjF30`。

只验证内部服务的来源和字段读回。未核定答复语义是否正确，未评测真实模型，未生成实体、时间线、完整报告或处置建议。没有新调查执行或对外接口变动。
