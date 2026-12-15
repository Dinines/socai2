# 阶段报告关键实体 · 两版草稿回查

2026-12-12 · [调用合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/report-entities.md) · [服务入口](../../../../services/api/app/socai2/case_service.py#L378) · [实体读取](../../../../services/api/app/socai2/investigation_report_entities.py) · [定向测试](../../../../services/api/tests/test_socai2_investigation_report_entities.py)

分析员可以从一份已保存的草稿查到正式答复引用过哪些对象属性，逐项对应原告警、材料版、题目、适用范围和支持或反证方向。更正之后，打开旧稿仍能看见原来的引用，打开新稿不会把暂停的旧答当作现行依据。

## 核对结果

| 验证位置 | 直接结果 |
| --- | --- |
| 隔离 PostgreSQL 16 | 复用[已保存两版原稿](../investigation-stage-report-20261212-01/README.md)，先核对[证据栏目](../investigation-report-evidence-20261212-01/README.md)原有 18 项，再核对实体 12 项，全部通过。按原稿编号、实际取材轮次和题目范围读回，原件、字段、原始值类型和引用方向逐项一致 |
| 更正与重读 | 旧稿的正式未决题保留正反引用。该合成案更正后的新稿没有现行答复，实体、相关题和未核实属性均为空，待核状态单列。再次读取旧稿一致。恢复范围内的表内容未变化 |
| 合成测试 | 新增 4 项。五类对象、三种材料根、父子进程与两端、同值不同来源、逐属性引用、零值、标签和非标识字段排除均符合合同。两轮对同一字段读值不一致时，保留两题用途并标出无法核实。单个属性缺失时仍显示其余有效属性，同轮同份材料读一次 |
| 定向回归 | 报告证据与实体合计 13 项通过，含在本轮调查服务定向 511 项中。范围涉及案内记忆、取材、分批续查、候选、复核、压缩、War Room、草稿与历史查询等。未做全仓回归 |

## 复验范围

在仓库根目录运行 `bash docs/operations/evidence/investigation-report-entities-20261212-01/run.sh verify`。需要已有的本机合成快照、依赖环境和本机 PostgreSQL 16 容器镜像。启动和清理（本机留存 `run.sh`）在独立临时库恢复上批原稿，核对程序（本机留存 `verify.py`）在只读事务里逐项比对。预检 `run.3FVscd3g` 和验收 `run.zHaO6NC9` 的私有材料保存在 `.local/validation/investigation-report-entities-20261212-01/`，其中 `checks.json` 与 `entity-checks.json` 为分项结果。两次临时容器和网络均已清理。

数据库只验证合成快照实际含有的路径。完整类型覆盖来自合成测试。未读取现场业务数据、发起模型或插件调用、新建调查轮次、修改 4177 或部署至 21。对象出现本身不能证明同一身份、因果、恶意或实际影响，关系图及整份报告发布另行验收。
