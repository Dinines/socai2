# 原题按替代版人工复答

2026-12-12，本机 PostgreSQL 16 隔离验证。第二批 `run.42k2H3yJ` 以及加入暂停期引用跟踪后复验的 `run.Sf09sSUs` 各通过 32 项检查，含拒写后数据比对和四个时点的读回。首批 `run.QzctmXPn` 的脚本误以为待核时仍有当前答，改为核对当前答已清空、旧答序号留在历史，保留首批原档。三批均已确认对应容器和网络移除。

## 验证路径和结果

1. 初始化（本机留存 `seed.py`）用合成身份和 Fusion 接收端（本机留存 `deliver.py`）写入同事件告警，调用建案、成员调整，按真实范围版用原生表和触发器构造已冻结旧轮。三道中文题分别查整案编号、同告警同字段、同告警另一字段。
2. 同一告警换版后，`refresh_current` 使前两题待核。原件未变字段对应的第三题仍有效。使用 上批冻结入口（本机留存 `../investigation-recheck-20261212-01/recheck.py`） 调用 `prepare_baseline` 与 `claim`，核实同案版、新原件指针和显式续查映射。
3. 直接验证（本机留存 `replacement.py`）确认普通改答、过时题版、漏项均被拒绝。受派人逐字段提交反证，恢复原题并保留两版依据、原答序号和分配。共享另一题仍待核，独立题不变。原请求重放仅返回原回执。
4. 在成功复答后通过 单案导出（本机留存 `snapshot.py`） 执行工作台的 `detail_query`，按原生查询保留全部页面表，包括空的 `run_steps`。已用 `page_export` 校验 SHA-256 和原数据一致性。此后再次换版，扫描前冻结指针不符、扫描后目标版过旧均拒绝，逐次对照受影响表无写入。重新按序号读回初答、待核、复答、再次待核四个时点均一致。

## 定向核对

最终服务代码的 8 组定向用例共 121 项通过。新加的[替代版用例](../../../../services/api/tests/test_socai2_investigation_replacement.py)覆盖同次不同题、精确覆盖、未变字段方向、相同材料再次换版、标签不能作正反观察以及入案与换版同时待核。[旧历史回放](../../../../services/api/tests/test_socai2_investigation_revision.py)分别核对有无依赖策略标记。旧记录按当时的受影响问题逐条验证，新增批次暂停旧答后继续追踪其余引用。

```sh
PYTHONPATH=services/api:. .local/conda-envs/socai2/bin/python -B -m pytest -q --tb=no --disable-warnings -p no:cacheprovider services/api/tests/test_socai2_{investigation_memory,investigation_inflow,investigation_recheck,investigation_revision,investigation_replacement,investigation_catalog,case_question_continuation,case_material_coverage}.py
```

## 复跑与边界

从仓库根目录运行 `bash docs/operations/evidence/investigation-replacement-20261212-01/run.sh`。需要项目本机 Python、Docker Compose 和已缓存的 隔离库镜像（本机留存 `../memory-selection-20261212-01/baseline/compose.yaml`）。每次仅启动随机项目的回环临时库，加载 V1 及迁移 128、129、132–136，退出时定向清理。脚本、输入、命令、回执、读回和校验均在本机忽略目录 `.local/validation/investigation-replacement-20261212-01/run.*/`，本机页面选用最终批 `run.Sf09sSUs/export/` 下的数据库快照与清单。

仅覆盖无新增成员时的原件换版复核。旧轮为合成前置，新轮止于正式冻结，未执行分析任务、模型或远端服务。此处仅验收导出读回，页面显示另验。
