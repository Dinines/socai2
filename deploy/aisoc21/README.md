# 21 运行与部署

## 当前发布

[1.2 部署手册](release-1.2.md) · [配置入口](release-1.2.md#files) · [21 验收与保留项](../../docs/operations/evidence/release-v12-20261231-01/README.md)

[当前进度](../../PROGRESS.md) · [归并和调查发布记录](../../docs/operations/evidence/flow-enable-21-20261230-01/README.md) · [运行参数](flow-runtime.md) · [调查库 161](../database/CURRENT.md) · [两个服务的接口差异](../../docs/integration/README.md)

告警由 Fusion 按来源策略归并。平台生产者和调查接收侧分别检查投递与接收回执。调度器、模型、知识检索、历史与记忆按实际配置核对。站点接口可见只说明路由存在。

准备离线环境用[当前版本配置总清单](../../docs/operations/offline-deployment-configuration-20261129.md)，包含环境必填项、四份模块字典、各层容量/并发/超时及离线产物。本文下方日期回执用于追溯，不作为另一套运行配置。

## 本轮执行顺序

1. 从站点配置核对租户与来源、目标数据库及运行镜像。新装与升级分别按[数据库说明](../database/CURRENT.md)办理。
2. 先核对调查服务、调度器和 Fusion 的配置及实际载入结果，再核对平台的投递、接收回执和页面调用。
3. 使用平台规则生成合成活动前，按[两条接收路径](flow-runtime.md#平台投递和回执)核对湖侧投影。未通过时先修正测试输入。
4. 查询告警、事件和案件，核实实际成员、任务、覆盖和可读报告。各环节保留各自的失败与未验范围。

## 回退边界

<a id="11月25日发布记录"></a>
<a id="12-按需处理候选与配置文件"></a>
<a id="当前api2c-02-pg处理上下文"></a>
<a id="当前apiagents2b-02处理规则"></a>
<a id="当前apifusion2c-01本地ioc证据"></a>
<a id="当前fusion2b-01风险累计"></a>

配置、服务、数据库和业务状态分别处理。使用对应发布批次的备份和回退说明，保留业务原件与回执。只更新文档时不切换运行版本。日期较早的批次及原打包顺序见[历史部署记录](https://github.com/Dinines/socai2/blob/6a58c925cb55d2f7b03984746c5a0cdd7c1f1aa3/deploy/aisoc21/README.md)与[项目历史](../../docs/handoff/history/README.md)。
