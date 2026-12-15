# 冻结调查目录的 PostgreSQL 读回验证

2026-12-12 · [验证范围](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/first-read.md) · [读取入口](../../../../services/api/app/socai2/case_service.py) · [冻结校验](../../../../services/api/app/socai2/baseline_store.py)

**本机 PostgreSQL 16 的 13 项检查全部通过。** 在告警材料版本和案件范围版本都已更新、同案另有较新未冻结轮次时，按指定旧轮次读回的目录与更新前完全一致。旧轮次能读原有材料，不能读取新版本。

| 核对项 | 结果 |
| --- | --- |
| 案号、运行号、上下文工件号、冻结时间，历史问题键、原文、范围与证据要求 | 与保存的合成快照一致，重复读取一致 |
| 在案材料身份、版本、原路径和可用性，原事件成员与案内成员 | 符合冻结范围，事件额外成员未进入案内，诊断缺项保留 |
| 更新后以新连接核对当前版本、旧快照和原件 | 当前指针和案件范围版本已变化，旧快照未变，原件按旧版读回 |
| 已存在的另一案搭配原运行号，或指定不存在的运行号 | 均返回 `baseline_not_found` |
| 较新轮次尚未冻结，或用旧轮次取新材料 | 分别返回 `frozen_c1_context_not_available` 和 `frozen_material_not_found` |

## 复验方法

在原验证机的仓库根目录执行 `bash .local/validation/investigation-catalog-20261212-01/run.sh`。脚本沿用本机临时库配置（本机留存 `../memory-selection-20261212-01/baseline/compose.yaml`），只启动独立项目的 `ledger`，数据放在 tmpfs，端口绑定回环。每次新建目录。原轮次为同目录下的 `run.7GvEQLmT`，保留初始化 SQL、脚本副本、合成输入、两次目录、原件读回与检查记录。退出时按项目清理，本轮再次核对容器和网络均无残留。

1. 使用[原生 V1 初始化](../../../../deploy/database/init_socai2_v1.sql)和[迁移](../../../../services/api/migrations/) 128、129、132–135，保留原表约束和触发器。仅在临时库用合成数据准备案件、成员、告警、材料及运行记录，使用 `save_input_artifact` 保存上下文和输入清单。
2. 提交后通过 `CaseService.read_investigation_catalog` 读取，独立事务更新材料、案件范围及后续轮次，再经新连接复查目录和 `read_frozen_material`。按原案和原轮次逐项断言，同时核对错误分支。

本轮仅验证已有冻结输入的读取。事件范围直接放入合成快照。未执行实际调查任务、模型、告警接收与自动更新，未验证完整站点部署、权限或 HTTP 路由。
