# 混合站 Kafka 单项初始化

基线为 V1.1 / `b1e625f52ca8ffc649ebca6d51604dc32bfbd333`，接续已修正的完整运行配置。范围为显式 Kafka `bundled`、PG/ClickHouse `existing`；不覆盖其它混合组合或清后重建。

## 本步合同

入口为 `deployment/initialize.sh --site <绝对路径> --component kafka`。操作前需按指南启动本站 Kafka 依赖；本入口不启动服务，仅在核定本站路径、有序 Compose 文件及 Kafka 容器后，对四个配置 Topic 做空目标检查、创建和描述读回。任一目标已存在就停止，不删除、不覆盖、不用 `--if-not-exists` 掩盖冲突。

Topic 名仍来自本站原四键，包含 Fusion 输入 `alerts.raw`；分区与副本数取原运行文件。宿主执行 `kafka-topics --list/--create/--describe`，创建调用标准输入隔离到 `/dev/null`；无 SQL、业务消息、消费或位点修改。纯 Python 只处理文件，不要求或创建 PG 安装 profile，共享归属检查可只读旧 profile 作证据。

独立开始/完成为 `receipts/kafka-initialization-start.json`、`kafka-initialized.json`，绑定 project、site、broker、topics。分区与副本期望冻结在本批 `expected.json`。半完成保留并阻断继续初始化；完成只解除 Kafka 等待，不写 PG/CH 或全站完成标记。

四个创建状态、描述中的名称/分区数/复制因子读回均符合期望，才表示 Topic 准备完成。逐分区 leader/ISR 仍由原 `storage/services` metadata 检查；发布方能否访问须从其网络验证，本步不把内部 broker 读回当作外部可达。

## 验证与交接边界

本步计划与规格在实施前通过 strict。直接检查复用完整正式 runtime 的介质夹具，使用真实 shell/文件 helper 和 Docker/Kafka 命令替身。无真实 Kafka、服务部署、新包、提交或私密报告读取，原宿主 listener 实测停点及旧批保留。

## 直接结果

3项新增方法及1项原 CH SQL 渲染方法首轮通过，共4方法，用时5.121秒，没有意外失败或追加重测：

- 原四个 Topic、运行文件默认分区/副本数及显式覆盖值，经过实际准备保存为环境和期望文件并读回一致。复用完整正式18项 runtime 模板，有序 base→public override 与内部 broker 都进入实际 shell 参数核对。
- 缺少显式 mode、复用模式但地址同名时，不能进入初始化。独立开始/完成目标、半完成拒绝和仅 Kafka 解除等待已核。任何创建状态非零或名称/分区数/复制因子描述不符都不能完成；原 all/PG/CH 和旧 Python 普通/DLQ 入口不能绕过 Kafka 标记。
- 原 shell 与文件 helper 实际运行，Docker/Kafka CLI 为替身。正常路径只有四次创建及各自描述读回；任一目标已存在时在 `check-empty` 退出，未写开始标记或发创建命令。未渲染 SQL、生成 PG profile 或全站标记，也没有消息/位点命令。
- 原 CH 渲染方法通过。真实 broker 状态、逐分区 leader/ISR、外部发布者可达及完整 Linux 入口不在这组替身结论内。

```sh
PYTHONPATH=deploy/offline/standalone/tests .local/conda-envs/socai2/bin/python -m unittest -f -v test_initialize_kafka_component.KafkaComponentTests.test_configured_topics_runtime_defaults_and_explicit_counts_read_back test_initialize_kafka_component.KafkaComponentTests.test_component_markers_and_topic_headers_guard_completion_and_pending test_initialize_kafka_component.KafkaComponentTests.test_shell_four_topics_and_existing_topic_stop_before_creation test_initialize_clickhouse_component.ClickhouseComponentTests.test_input_lake_sql_matches_all_and_native_policy_reads_back
```

4份产品 Python 与新测试 Ruff、两份 shell 语法首轮通过。产品只改 `initialize.sh`、`initialize_files.py`、`site_update.py`、`site_wizard.py`、`configure-site.sh`、`site_check_plan.py`；无新依赖、配置真值或权限体系。原全量流程复用同一个描述校验函数，并增加创建状态核对；PG/CH SQL 不改。

## 独审与交接

未参与实现者限定源码审核通过：核显式组合、写操作前归属、有序 Compose、空目标、创建标准输入、独立标记及跨入口约束；新测试确实走原 shell/helper，而不是复制一套安装器。完成含义与后续真实健康/发布方网络检查分开，原失败和未验边界保持。

127份公开来源冻结于 `.local/offline-image-validation-20261202/kafka-component-source-01/source/`，对应本目录 [source.sha256](source.sha256)；清单 SHA-256 为 `d16d7a8a459e023539c4b20a80553319c9871fea082563ef040268f4aa7538b5`。这是本地源码审计候选，不是安装包或新 Git revision。交规划按同一候选同步唯一指南与准备机实装安排。

最终独立绑定通过：127个唯一文件与冻结目录、活动源码及两份清单逐项相符，文件集合一致。相对前轮 runtime 的126份来源，仅上述6个产品文件变化，新增 Kafka 单项测试，无删除。沿用本轮4项直接结果，不追加测试或扩大真实服务结论。
