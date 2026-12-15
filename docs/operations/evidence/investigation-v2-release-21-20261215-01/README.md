# 调查 V2 两仓发布与 21 验收

**提交前的原生单案、两仓兼容和打包入口检查已通过。** 本页按[实施顺序](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/implementation-plan.md#调查-v2-发布到-21-的验收顺序)区分合并候选、远端引用与实际部署。当前尚未以本批候选完成 21 验收。

| 检查 | 结论和证据 |
| --- | --- |
| 调查链和兼容性 | [07 单案](../investigation-v2-precommit-20261215-01/07.md)从 Kafka 到同题确认，真实隔离库，两轮调查均完成并签收。生成和分词使用替身，背景缺口仍使两轮部分交付。[08 合同与 4177](../investigation-v2-precommit-20261215-01/08.md)核实全部工件与查阅文件。 |
| 合并候选 | [09 独审](09.md)核提交范围、源文件、题版和旧轮。21 专项的文件筛选覆盖单案业务运行模块，目标制品按推送后的实际提交另验。旧分支失败留在原批。 |
| 版本与站点 | 待核 socai2 主线与版本分支同提交、SpiritHub 主线 `server` 引用、21 数据库增量、Fusion、原生服务、调度与记忆、平台桥和 Web。部署核原应用私网代理保持，调查单独通过获准硅基流动账号接入 27B。 |
| 人员与写入 | [4188 目录](../investigation-v2-precommit-20261215-01/02.md)缺合格投影，保留 503。[产品隔离双库](02.md)已核同案办理和审计。平台登录人、同租户负责人投影及受信办理人分开核对。沿用原有全局绑定，仅在[调查专用路径](../../../../openspec/changes/complete-socai2-investigation-chain/design.md#21-的调查专用办理人绑定)绑定已核实的一对一身份。现场只读验证和隔离办理单列。 |

[原变更任务](../../../../openspec/changes/complete-socai2-investigation-chain/tasks.md#当前范围与顺序) · [后续事项](../../../investigation/v2-follow-up.md)。一次交付不代表全部调查功能、外部依赖和真实生成效果已经验收。
