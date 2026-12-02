# 两项自建混合站的顺序初始化

基线为 V1.1 / `b1e625f52ca8ffc649ebca6d51604dc32bfbd333`，接续三个单项入口和正式运行文件兼容。本步处理两项 bundled、一项 existing 的组合；全内置沿 all，全部复用不执行初始化。

## 输入、执行与保存

仍使用 `deployment/initialize.sh --site <绝对路径> --component postgres|clickhouse|kafka`，每次指定一个自建组件。三项模式必须显式；已有服务即使地址与内置名称相同，也不能作为初始化目标。指南顺序为 PG → ClickHouse → Kafka 中实际自建的子集，本入口不自动启动或遍历其它服务。

另一组件已完成时，复用原状态读取函数核对本站目标，只有模式仍为 bundled 且开始/完成记录均匹配才继续。半完成、孤立完成或目标变化会停止。当前组件仍由原 prepare/begin/finish 判定自己是否可开始、是否已读回，不重新初始化已完成目标。

各组件继续保存自己的回执，不生成全站完成标记；前项文件与复用服务配置保留。SQL、四 Topic 和创建参数、容器归属、有序 Compose、读回检查和权限均沿原实现。PG 定向维护仍使用已完成 PG 的原生 profile，不能越过另一组件的半完成记录。

## 验证边界

实施前已在原 change 登记范围、步骤、直接验证和停止条件，OpenSpec strict 通过。仅本地文件/helper 及命令替身，不连接数据库或 Kafka、不读私密诊断、不投消息、不启动消费者、不改位点、不清理旧批或发布。本批结论不替代真实混合服务、完整 Linux 入口和业务链验收。

## 直接结果

2项新增方法及1项原 PG 渲染方法首轮通过，共3方法、0.315秒。产品和新测试 Ruff 通过；新测试静态检查前移除了一项无用 import，没有功能失败或追加重测。

- 原文件 helper 实际执行 PG → Kafka 的 prepare/begin/finish：PG SQL 生成、原生 profile 解析、两个组件的保存/读取及检查计划均沿原实现。PG 完成后的全部已有文件逐字节保留，外部 ClickHouse 配置不变，只有 PG/Kafka 的等待解除，没有全站完成标记。
- 三种两自建组合可选择对应目标；同名地址但 existing 的组件仍不能初始化。其它组件半完成、目标变化、孤立完成或已改为 existing 时拒绝；三项全 bundled 仍使用 all，全量入口不能绕过单项记录。
- 新测试禁止客户端子进程，数据库和 Topic 读回由既有夹具构造。原 PG 渲染方法通过。这里证明文件流程和状态接线，不是宿主 shell、数据库、Kafka 或混合站实装通过。

```sh
PYTHONPATH=deploy/offline/standalone/tests .local/conda-envs/socai2/bin/python -m unittest -f -v test_initialize_mixed_components.MixedComponentTests.test_postgres_then_kafka_reads_back_and_preserves_prior_files test_initialize_mixed_components.MixedComponentTests.test_pair_selection_and_other_component_receipts_cannot_bypass_guards test_initialize_postgres_component.PostgresComponentTests.test_input_renders_same_pg_sql_and_original_profile
```

## 独审与交接

未参与实现者的产品和测试源码限定审核通过。产品只改 `site_update.require_bundled_initialization`：保留 all 原推断及标记拒绝，单项核显式模式和原内部端点，通过原 state 函数校验另一组件的完整目标。本组件自己的 started 继续由原 prepare/finish 分别处理；不改 shell、SQL、标记结构或检查框架。新增测试实际使用原 helper、profile 读取和检查计划，没有另写安装器。

128份公开来源冻结于 `.local/offline-image-validation-20261202/mixed-components-source-01/source/`，对应本目录 [source.sha256](source.sha256)，清单 SHA-256 为 `3a4b42a03fc93639fbedfbb8c2e77310ef6298d758af7a1152e951e83a543479`。这是本地源码审计候选，不是新安装包或 Git revision。交规划同步唯一指南和实装范围；本地通过不核销整体 U9.1。

最终独立绑定通过：128个唯一文件与冻结目录、活动源码和两份清单逐一匹配，文件集合及 HEAD 基线一致。相对前轮 Kafka 的127份来源，仅 `site_update.py` 修改和新增 `test_initialize_mixed_components.py`，没有删除。独审复用本轮3项直接结果，没有重复测试或扩大到真实服务。
