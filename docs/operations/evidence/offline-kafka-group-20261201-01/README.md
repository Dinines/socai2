# Kafka 分组与宿主监听：本地接线和准备阶段停点

本批基线为 `b1e625f52ca8ffc649ebca6d51604dc32bfbd333`，仅准备机实现和必要验证；没有提交、打包、部署到现场或投递业务消息。负责人本轮明确新 Kafka 免认证，并要求后续配置组由多个 agent 并行、最后统一对齐。

## 配置与实际入口

- `deployment/configure-site.sh --site <绝对路径>` 逐组交互；增加 `--config <绝对JSON路径>` 使用同一组文件输入。Kafka 位于 ClickHouse 之后、生成模型之前。
- 新站选择 `connections.kafka.mode=bundled|existing`，使用免认证 PLAINTEXT，不询问用户名、密码或证书。旧站零改保留已有传输、认证、Topic 与消费组。
- bundled 的 `public_listener` 包含 `bind_address`、`port` 和 `advertised_host`：监听默认 `0.0.0.0:9092`，实际可达 IP/主机名必填。公共监听必须显式 bundled，不能由相同 bootstrap 地址推断后开放端口。内部继续 `kafka:9092`。
- 复用服务用同版原生 Kafka Admin 请求全部 metadata，再核四个目标 Topic、分区及 leader；不建 Topic、不投递、不消费、不提交位点。自建未启或未初始化明确 pending。
- `site_kafka.py --site "$SITE" --compose-environment` 只读已保存配置，输出供宿主加载的已核插值和 `SOCAI2_KAFKA_COMPOSE_OVERRIDE`。输出仅写私密文件。所有产品 Compose 调用按基础文件→明确启用的 `compose.kafka-public.yaml` 排序，字段从本站 compose.env 绑定，覆盖文件缺失即停止。
- 四个 Topic 与两消费组沿原默认。标准告警入口为 `connections.kafka.topics["alerts.raw"]`，默认 `socai2.alerts.raw`。没有启用公共监听的旧站仍只用原 Compose 文件。

## 直接代码检查及独审

15 个直接受影响配置方法已覆盖：11 个首轮通过，4 个修正测试自身的临时路径归一化、旧模板无 connections 键后通过。旧站缺 mode 且使用 SASL 的兼容问题经独审发现，产品新建内置限制已收窄；在原旧站方法中定向核导入、默认问答、保存及两个调用方读回通过。新增免认证要求和显式 bundled 条件后，只重跑 Kafka 3 项，均通过。

直接检查覆盖文件/向导同源、保存读回、旧文件保持、显式 existing 同名地址、宿主调用顺序与失败/pending、全量元数据及缺分区拒绝。Docker 和客户端在代码测试中使用替身，不能据此报真实 Kafka 或完整 Linux 入口通过。相关 Ruff、shell 语法及 strict 已通过。

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=deploy/offline/standalone/tests .local/conda-envs/socai2/bin/python -m unittest test_site_kafka_group test_site_postgres_group test_site_redis_group test_site_clickhouse_group test_site_shared_postgres
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=deploy/offline/standalone/tests .local/conda-envs/socai2/bin/python -m unittest test_site_kafka_group.KafkaGroupTests.test_old_internal_site_without_mode_or_listener_retains_files test_site_kafka_group.KafkaGroupTests.test_public_listener_compose_selection_and_existing_same_endpoint test_site_shared_postgres.SharedPostgresTests
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=deploy/offline/standalone/tests .local/conda-envs/socai2/bin/python -m unittest test_site_kafka_group.KafkaGroupTests.test_old_internal_site_without_mode_or_listener_retains_files
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=deploy/offline/standalone/tests .local/conda-envs/socai2/bin/python -m unittest test_site_kafka_group
```

未参与实现者限定源码复核确认实际 Compose 接线、原站保持、显式模式、只读探针、固定来源归档和临时文件清理。随后按负责人要求收窄的新免认证及显式 listener 条件，也已完成独立源码续核和三项定向检查；最终指南有序文件启动和清理来源核对由规划同步。实际调用冻结源码共 45 份，见同目录 `source.sha256`，清单 SHA-256 为 `9680db9ea4e9817241ede1236921c0eabb3081d6eab5a6d7cff4734037f288b1`；它绑定私密批次中的公开 `source/`，不是已发布的安装包。

## 一次隔离实跑及停止边界

公开驱动为 [validate_public_listener.py](validate_public_listener.py)，只计划新建一个本机项目，使用固定缓存 ZK/Kafka 镜像与真实 base/override、生成器和原生探针；四个空 Topic 仅用于准备，宿主读取 metadata 和公布端点，不发业务消息。未启动的业务服务仅使用不可启动的测试镜像标签以解析完整 Compose，不是业务镜像验收。

实际只调用一次，私密批次为 `.local/offline-image-validation-20261201/kafka-public-listener-01/`。原件和原始命令输出留原处，未重跑。负责人经规划审阅脱敏后允许两会话读取同一最小报告的限定字段：

- `freeze-and-configure` 通过；`preflight` 失败，固定码 `preflight.failed`，异常类型 `CalledProcessError`，总通过标记为 false。
- 公开驱动的启动、Topic 创建、metadata 检查均位于 preflight 之后，本批未进入这些步骤。资源清理标记 false 不能推断有已启动资源遗留。
- preflight 包含 Docker context、Compose 版本、固定镜像检查、项目归属和 Compose 解析。最小报告不能区分失败子命令；未读取 argv/stdout/stderr，不把失败归因某一镜像或端口。

因此当前只能确认配置生成及代码接线，**公共监听实际连通尚未验收**，U9.1 Kafka 单项保持未完成。规划负责实际停点记录及后续受控诊断，其他独立配置组按负责人要求继续本地工作。本记录不改变旧批次、原站点或完整业务验收状态。

## 后续公开源码诊断

继续时仅对照冻结驱动和公开打包源码，没有调用 Docker、读取原始日志或重做验证。独立源码复核发现测试媒体生成没有带入 `deploy/offline/litellm-offline.env`，而真实 Compose 引用媒体根目录的该文件；正式打包器的 `BUNDLE_FILES` 会带入。此项是明确的测试夹具缺件，不能据此断言本次已执行到 `compose config --quiet` 或将它记为实际首个失败原因。

另一个待区分项是镜像引用：正式安装导入发布标签，本夹具检查公开上游 digest，前者存在不证明后者存在。本轮驱动的 `image inspect` 没有使用 `--platform`；架构比较失败应为 `RuntimeError`，不能拿它解释已获准的 `CalledProcessError`。

规划已在受控本地生成独立最小诊断，范围仅失败子命令类别、退出码、固定原因码及公开源码位置，待负责人审阅脱敏。统筹未读取新增结果，不从缺失证据推定认证、监听或部署故障，未修改或重跑原批。
