# 混合站 ClickHouse 单项初始化

本批沿 U9.1 的混合初始化安排，只处理显式 ClickHouse 本站新建、PostgreSQL 与 Kafka 复用已有服务的组合。源码基线 `b1e625f52ca8ffc649ebca6d51604dc32bfbd333`，活动分支 V1.1。原全内置初始化、PG 单项及已结束批次保留。

## 本步合同

入口为 `deployment/initialize.sh --site <绝对路径> --component clickhouse`，缺省仍为原全内置流程。新单项核本站目录、有序 Compose 来源、CH 容器及空目标：湖库无表且两个应用账号不存在。镜像启动已创建的空数据库不等于已有业务库表，不删除它。

沿原湖 SQL、迁移、列/布局、约束和 TTL 的 AST 回执、迁移台账及应用账号读回。开始后失败保留原回执，停止后续步骤，不自动清理或重做。单项开始/完成分别保存在 `receipts/clickhouse-initialization-start.json`、`clickhouse-initialized.json`，绑定本站、项目、湖库及原读写账号。

完成只解除 CH 两条检查的待初始化状态；不生成全站标记、PG 安装 profile 或 PG 标记，不执行 PG/Kafka 客户端。Docker/Compose 和 CH 客户端在宿主调度，纯 Python 容器只处理文件。无新权限体系、服务启动、业务消息、Case 或模型调用。

## 验证边界

本步实施前计划与 OpenSpec strict 已通过。直接验证复用完整公开介质夹具，核两种路径的湖 SQL 同源、配置及回执读回、状态约束和实际 shell 执行顺序。Docker、CH 和 AST 响应为明确的命令替身，不据此声称真实 ClickHouse 安装或 AST 语义已验。

真实混合 CH 安装、同版 Linux 完整入口和新介质交规划统一安排；本轮不访问现场、不提交或发布、不改旧批及私密报告。

## 直接结果

3项新增、1项原 AST 和1项受影响 PG SQL/profile 检查首轮通过，共5方法，用时7.303秒，没有意外失败或追加重测：

- CH 单项的11份湖 SQL 与默认 all 分支逐字节一致，原湖策略及统一配置保存/读回一致；没有 PG SQL 或安装 profile。
- 模式必须显式选择，缺 mode、即使同名 `clickhouse:9000` 的 existing 都拒绝。CH 半完成、目标不符及重复调用停止；旧 `initialize.py` 普通和 DLQ 维护入口也不能绕过。完成仅解除 lake-reader/lake-writer 的待初始化状态，不解除其它检查。
- 原 shell、文件 helper、源码校验和 AST 查询渲染实际执行，宿主 Docker/客户端使用替身。正常路径只调用 CH，最终独立完成记录保存/读回；将 TTL 一侧 AST 替身改为不同值后，在 `check-lake-schema` 返回非零，后续迁移台账、应用账号及完成记录均未执行。不生成或改写 PG profile，不生成全站标记，不调用 PG/Kafka 客户端。
- 原 AST 检查和原 PG 渲染/profile 检查复用通过。替身 AST 只验证相等/不等分支及文件读取，不模拟数据库解析器，不证明真实表达式等价。

```sh
PYTHONPATH=deploy/offline/standalone/tests .local/conda-envs/socai2/bin/python -m unittest -f -v test_initialize_clickhouse_component.ClickhouseComponentTests.test_input_lake_sql_matches_all_and_native_policy_reads_back test_initialize_clickhouse_component.ClickhouseComponentTests.test_component_markers_stop_partial_and_release_only_lake_plan test_initialize_clickhouse_component.ClickhouseComponentTests.test_shell_only_lake_success_and_ast_failure_stop test_initialize_files.InitializationFilesTests.test_lake_compares_ast_receipts_not_sql_text test_initialize_postgres_component.PostgresComponentTests.test_input_renders_same_pg_sql_and_original_profile
```

6个产品文件为 `initialize.sh`、`initialize_files.py`、`site_update.py`、`site_wizard.py`、`configure-site.sh`、`site_check_plan.py`。PG/湖渲染与湖完成读回只拆小函数，不修改原 SQL 或建立另一套权限；原 `initialize.py` 无需修改，通过共用模式/标记守卫保持边界。Python/Ruff 和两份 shell 语法通过；首轮 Ruff 仅有一处向导 import 折行，格式修正后该文件定向通过。

## 独审与交接

未参与实现者对6份产品差异及新测试做限定源码审核，通过。核对显式模式、本站归属与有序 Compose 先于写库，空数据库可保留但已有表/应用账号不可覆盖，标记与完成顺序及旧全量/PG/维护路径。共享归属检查仍可只读已有 `database-install.toml` 作为旧站证据；CH 初始化不要求、不创建、不改写该文件，也不据此执行 PG。

公开候选 `.local/offline-image-validation-20261202/ch-component-source-01/source/` 共125份，包含前批配置依赖、本步测试、原湖 schema/迁移/列定义及初始化 SQL，也绑定 PG 对照所需原生 SQL 递归来源。[source.sha256](source.sha256) 摘要 `8226b1ddd265b95122e1f32a96e13457027de3d16ca20f07a38be74a34826aea`。

结束绑定独审通过：125条路径唯一，冻结目录集合与清单精确匹配，冻结与活动源码逐文件摘要一致，两份清单字节一致，HEAD 保持本批基线。未重复执行测试。

候选仅为同版公开源码绑定，不是新 Git 提交或离线安装包。原候选和运行批次保持；同版真实 CH、Linux 完整入口及应用身份实连仍待规划验收。本步不核销整个 U9.1、其它混合组合或清后重建。
