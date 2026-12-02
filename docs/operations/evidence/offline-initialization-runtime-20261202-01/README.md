# 随包运行配置与初始化兼容

基线为 V1.1 / `b1e625f52ca8ffc649ebca6d51604dc32bfbd333`。本步在 Kafka 单项实施前修正公开源码确定的共用阻断；不是从未获准的私密日志推断现场原因。

## 原因和范围

随包 `initialization-runtime.env` 已有原8个初始化字段和五组10个检查字段；`initialize_files.runtime_config` 却仅接受原8项，因此默认初始化会在准备阶段拒绝完整文件。此前 PG/CH 的已验夹具手写了8项，证据继续保留该范围，不能追认为正式默认文件已通过。

产品仅修改 `initialize_files.py`：显式识别已存在的10个组件检查键，原8项仍必需，版本、平台、正整数及字面值检查保持；未知、重复、空白或空值仍拒绝。返回值只含原8项，检查字段仍归各组原消费者解释，未新增配置来源或探针参数规则。

正式默认文件、密码、SQL、初始化流程及组检查均未修改。Kafka 单项尚未实施；旧 PG/CH 候选保持。

## 直接检查

2项新增方法和1项原 PG 正常 shell 方法首轮通过，共3方法，用时3.264秒：

- 实际读取正式18项模板，在模拟其指定平台/解释器版本下取得原8项且值完全一致；模板原字节保持。
- 原8项文件仍可读取；未知键、重复检查键或缺少必需字段拒绝。
- 原介质夹具改为从正式模板读全部字段，只替换本机命令替身所需 Python 镜像和版本。原 shell/文件 helper 实际执行，Docker/psql 为替身，PG 完成标记和原生安装 profile 保存后读取一致。

```sh
PYTHONPATH=deploy/offline/standalone/tests .local/conda-envs/socai2/bin/python -m unittest -f -v test_initialize_runtime.InitializationRuntimeTests.test_delivered_complete_runtime_preserves_defaults_and_returns_only_initializer_keys test_initialize_runtime.InitializationRuntimeTests.test_original_eight_keys_work_and_unknown_duplicate_or_missing_keys_fail test_initialize_postgres_component.PostgresComponentTests.test_shell_runs_only_pg_and_saves_component_completion
```

产品与两份测试 Ruff 通过，未重跑 CH、Kafka、业务或其它初始化流程。本步未使用真实 Docker/数据库、Linux 主机或现场，没有打包、提交或发布。正常路径证明完整运行文件可经过原宿主脚本和文件准备，不等于完整 Linux 或真实 PG/CH 实装验收。

## 独审与交接

未参与实现者限定源码审核通过：正式18字段与白名单逐项对应，未知/重复/缺核心拒绝，核心校验原样，初始化器只取得8项；原 SQL 和服务行为未变。新测试确实读取正式模板，原 shell 路径保存/读取断言齐全，替身与真实环境边界准确。

公开候选 `.local/offline-image-validation-20261202/initialization-runtime-source-01/source/` 共126份，沿上一批完整依赖仅增本次测试。[source.sha256](source.sha256) 摘要 `a094c3b817379a462ace5cfb7a842b657601b9fee47b85ff0c962796e7837dda`。候选不是新 Git revision 或部署包；既有密码、介质和现场均未改。

结束绑定独审通过：126份清单、冻结和活动源码逐一匹配，两份清单一致，HEAD保持基线。相对上批只修改初始化解析器和原PG测试，新增runtime测试，无删除；正式默认文件字节相同。限定回执交规划同步唯一指南与进度，没有重测或扩展验收结论。
