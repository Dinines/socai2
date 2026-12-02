# 混合站 PostgreSQL 单项初始化

本批沿 U9.1 的混合初始化安排，只处理 PostgreSQL 明确选择本站新建、ClickHouse 与 Kafka 明确选择复用已有服务的组合。源码基线 `b1e625f52ca8ffc649ebca6d51604dc32bfbd333`，活动分支 V1.1。原全内置初始化和已有批次保留。

## 本步合同

入口为 `deployment/initialize.sh --site <绝对路径> --component postgres`；缺省仍执行原全内置流程。新单项核定本站目录、有序 Compose 来源和实际 PG 容器，再沿原 PG 空目标检查、原生安装 SQL、安装 profile 与读取执行。未选择外部 PG 管理、删除旧表或清空数据。

开始和完成分别保存在 `receipts/postgres-initialization-start.json` 与 `receipts/postgres-initialized.json`，绑定本站、项目和两个 PG 库；不生成全站 `initialized.json`。未完成保留并停止，完成只能解除 PG 的等待状态，不能代替外部 ClickHouse/Kafka 的实际检查，也不代表 UEBA 应用迁移完成。

纯 Python 只处理文件；Docker/psql 仍从宿主发出。不会启动服务或消费者、发送告警、建立 Case、运行模型或改现场。

## 本地验证边界

本步直接文件与宿主命令替身检查核定输入选择、原 PG SQL/profile 保存及读取、完成范围和失败停止。原 U8 实际 PG 建表证据继续适用于原批，不冒称本批已做混合站真实安装。准备机隔离 PG、同版 Linux 完整入口和新包交由规划统一安排。

## 直接结果

本步 4 项新增方法及 1 项原 profile 检查通过：

- 混合输入实际生成配置并读回；PG 单项产生的9份 SQL 与原全内置分支逐字节一致，原 `install_reader.load_profile` 能读取保存的私密安装配置。
- 开始/完成标记绑定项目、绝对站点路径和两个 PG 库；半完成、目标不一致时拒绝。完成后只有 `pg-http`、`pg-ueba` 两行解除等待，其余检查计划保持，未生成全站开始/完成标记。
- 原宿主 `initialize.sh` 和文件 helper 实际执行，Docker/psql 使用命令替身；仅出现 PG 的9步查询/安装，完成回执和 profile 均保存。指定 PG 阶段返回失败时立即停止，保留开始回执，未执行后续 SQL 或写完成标记。
- 混合 PG 的 `--fusion-dlq-only` 在半完成时不调用 Docker；完成后沿原 profile 的 context/container、本站路径及有序 Compose 来源，仅执行同版 DLQ 增量。原全内置维护条件不额外收紧。
- 独立源码核明确模式守卫：只有显式 bundled PG + existing CH/Kafka 可进入单项，外部 PG 不可借此初始化。默认全量流程不能绕过 PG 单项标记重新建库。

```sh
PYTHONPATH=deploy/offline/standalone/tests .local/conda-envs/socai2/bin/python -m unittest -f -v test_initialize_postgres_component.PostgresComponentTests.test_input_renders_same_pg_sql_and_original_profile test_initialize_postgres_component.PostgresComponentTests.test_marker_target_partial_stop_and_pg_only_plan_release test_initialize_postgres_component.PostgresComponentTests.test_shell_runs_only_pg_and_saves_component_completion test_initialize_postgres_component.PostgresComponentTests.test_shell_failure_stops_before_later_sql_and_completion test_initialize_files.InitializationFilesTests.test_profile_loads_in_original_installer_and_refuses_overwrite
```

首次执行前后保留三处准备停点：调用未设置测试目录的 PYTHONPATH；全内置对照夹具缺少其必需的公共 listener；媒体夹具只提供2个镜像而未满足11个 Compose 插值项。均在当次停止后只修测试调用或夹具，没有修改产品来放行测试。之后上述5方法全部通过，未继续扩测。测试代理已逐项核对正式 helper 所需源码清单、运行字段、镜像插值及两种模式。Ruff、shell 语法和 OpenSpec strict 通过。

## 独审与交接

未参与实现者限定源码审核通过：核原7个产品文件与上批冻结源的差异、显式模式、本站归属先于写库、PG 独立回执、默认全量及维护路径边界；另核新增测试确实执行原 shell/文件 helper，未把 Docker/数据库替身表述成真实安装。没有重测或访问现场。

公开候选位于 `.local/offline-image-validation-20261202/pg-component-source-01/source/`，保留前批配置依赖，共89份。[source.sha256](source.sha256) 摘要 `44e2c40eab69f68ff9b1428f36033318fecf977f6d2881612951c5337f940c32`。这是未发布源码，不是新提交或离线介质，前批候选保持。

结束绑定核对通过：89条均为唯一路径，冻结目录恰89份文件；冻结与活动源码逐文件匹配清单，两份清单字节一致，HEAD 与本批基线一致。上述限定独审绑定这一候选，没有重复运行测试。

本次只支持这一种混合组合；其它混合组件初始化、清后重建和整套部署仍未完成。后续同版包应从包含本轮全部入口的固定提交和干净准备目录生成；现有基线提交缺少后续未提交文件，不能直接声称已包含最新版。安装工具与应用版本须明确绑定，原工具独立升级能力保留，不为此新增打包框架。
