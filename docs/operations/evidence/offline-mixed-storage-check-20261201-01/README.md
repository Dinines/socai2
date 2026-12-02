# U9.1 混合存储检查单步

本记录对应 2026-12-01 获准续接的混合存储检查。首轮交互的结果单列在[交互配置记录](../offline-interactive-configuration-20261130-01/README.md#实际调用及候选边界)。准备机批次独立，旧候选、首批私密回执及半完成初始化项目保持。本步没有现场操作、发布、提交或清理入口开发。

## 修改及直接检查

`site_check_plan.py` 继续生成原有的 initialization 列。PG/ClickHouse/Kafka 全内置时仍要求全站初始化完成标记；混合站点在显式 storage/services 阶段改由实际只读客户端判断，configured 仍保留待初始化提示。任何包含存储的检查发现 initialization-start.json 已存在而 initialized.json 未形成，先以 `check.initialization_incomplete` 拒绝，既有标记和回执不改写。

本步不修改宿主 `check-site.sh` 的探针循环、`site_probe.py` 原生客户端或初始化入口，不增加配置开关，不自动补库、补表或补 Topic。未启动的组件仍为 pending；读取失败仍返回非零。单独 model 检查不作为存储通过证明。

定向文件检查 `test_mixed_storage_keeps_full_install_and_incomplete_boundaries` 通过，覆盖全内置/混合三个阶段的计划差异、半完成初始化在探针前拒绝、文件字节保持，以及单独 model 检查不包含存储项。此次只运行这一个新增检查；受影响两个 Python 文件 Ruff 通过。既有密码/更新与 U8 数据库检查沿原范围复用，没有重跑全仓或数据库初始化。

## 本地组件验证方法与边界

批次在 `.local/offline-image-validation-20261201/u9-mixed-storage-01/`，含固定安装源与依赖清单、`fixture.py`、`run-component.py`、派生宿主脚本及私密回执。以下四步是测试设计。第一批停在创建测试站点，第二批实际执行至 Kafka 的 Topic 存在性检查。

1. 复用本机已加载的固定 linux/amd64 镜像。测试宿主采用此前已验的无 Python Linux shell 夹具及现有 Docker 26.1.4 CLI/Compose 2.27.0，本次入口再次检查前提；纯 Python 3.11.17 容器只准备和核对文件，无网络、Docker CLI/socket。
2. 配置用原生生成器形成新的混合站点：PG 被配置为外部，Kafka 保留内置目标。本批不连接该 PG，也不启动 PG、湖库、Redis、业务消费者或模型。仅单列准备本批隔离 Kafka/ZooKeeper 和四个空测试 Topic。
3. 使用真实 `site_check_plan.py` 生成完整 storage 计划，再在测试夹具中保存全计划、只选 Kafka 一行。`probe-loop.sh` 逐字取自原 `check-site.sh` 的宿主探针循环，读取这一个真实计划行并调用原 `site_probe.py`，不重新实现该分支。
4. 正例要求没有全站完成标记时读回四个实际 Topic；反例通过原更新工具把其中一个配置改为未创建的 Topic，要求原探针返回失败。检查前后比较真实 Topic 集合和配置摘要，确认检查没有自动创建或修改；不投递消息、不移动消费位点。

这是**计划生成、原宿主循环和真实 Kafka 客户端的单组件验证**，不是整个 configure-site/check-site 的全量入口验收，也不是 PG/湖/Redis、真实模型或现场组合联验。Docker 服务镜像不重建；测试中用于提供宿主 Docker CLI 的隔离环境不进入正式离线 Python 包。

## source-03 限定独审

部署规划会话于 2026-12-01 独立核对 `.local/offline-image-validation-20261201/u9-mixed-storage-source-03/`：96 份公开文件与冻结清单/归档相符，11 份调用介质中的公开文件逐字节匹配，验证夹具中的原宿主探针循环逐字匹配。相对 source-02 唯一变化的产品文件是 `site_check_plan.py`。

源码复核确认，混合站点的显式存储检查计划会调度原生组件探针，完整内置及半完成初始化的保护条件保留。该结论只覆盖固定源码及验证方法，不代表 Kafka 实跑或整个入口通过。

- 基线：`b1e625f52ca8ffc649ebca6d51604dc32bfbd333`。
- `manifest.json` SHA-256：`ba532381176833f8ed83f454b9ca5fda7adf7031829fd8da854de2f399a94a8a`。
- `candidate-source.tar` SHA-256：`d8e27d6d395b0f2a5b1644020d8322cbbe14fa0be6f168e0467ba1e94324f038`。

冻结归档不变，本节是随后补记的复核回执；登记本回执没有触发重测、发布或清理。

## 本批实测停点

负责人确认脱敏后，规划与统筹分别复核了本批回执，并对照冻结源码确认了测试脚本的挂载范围。

| 顺序 | 阶段 | 结果 |
| --- | --- | --- |
| 1 | `no-host-python` | `0`，测试宿主的无 Python 前提通过 |
| 2 | `create-site` | `2`，首个意外失败 |
| 3 | `host-flow` / 外层驱动 | 宿主流程返回 `2`，外层报告退出 `1`，只记录 `RuntimeError`。本批的组件核对项为空 |

**原因定位。** 冻结的 `validation/host-flow.sh` 第 20 行要求 Python 打开 `$LAB/fixture.py`。外层测试宿主可见批次根目录，下一层 Python 容器只挂载其下的 `media/` 和 `sites/`。辅助脚本在这两个目录之外，按声明的挂载路径不可见。这一结论来自源码，获准回执只定位到 `create-site`，没有子进程错误文本。[Python 容器的挂载](../../../../deploy/offline/standalone/site-tools.sh#L43)

失败即停发生在 Kafka/ZooKeeper 启动之前。四个已有 Topic 的读回、对缺失 Topic 的拒绝及 Topic 集合保持均待实测。第一批原件保留。获准后另开第二批，只调整测试辅助脚本的可见路径，并收紧对预期失败位置的核对。

## 第二批复验停点

2026-12-01，准备机在独立项目执行一次混合 Kafka 组件测试。辅助脚本放入已有的 `sites/` 挂载，测试流程的六处调用统一使用 `$SITE_PARENT/fixture.py`。执行前的静态检查起初把调用数写成五处，在 Docker 启动前停止，按冻结源码更正为六处后通过。两批介质的 86 个清单项和 `SHA256SUMS` 本身逐字节相同，宿主探针循环相同。分区数和副本数都设为 1。

负责人确认脱敏后，规划与统筹分别核对了第二批的阶段、退出码、异常位置及核对项。下表按宿主脚本的执行顺序记录。参数中的变量沿用冻结脚本，实际连接配置保存在站点文件中。

| 顺序 | 命令或检查 | 实际结果 |
| --- | --- | --- |
| 1 | `no-host-python`，随后 `site_python "$SITE_PARENT/fixture.py" "$MEDIA" "$SITE" create` 和 `site_origin_check "$SITE" no` | 均退出 0。建站成功，上一批的路径问题已通过实测 |
| 2 | `site_check_plan.py --site "$SITE" --stage storage --receipt "$POSITIVE"`，随后用辅助脚本从完整计划中选取 Kafka 项 | `plan-positive` 和 `select-positive` 均退出 0 |
| 3 | `site_compose up -d --wait --wait-timeout 180 zookeeper kafka` | `prepare-components` 退出 0 |
| 4 | 对文件中的每个名称调用 `site_compose exec -T kafka kafka-topics --bootstrap-server "$BOOTSTRAP" --create --topic "$topic" --partitions 1 --replication-factor 1`，循环结束后执行 `kafka-topics --bootstrap-server "$BOOTSTRAP" --list` | 首次创建 `prepare-topic-1` 退出 0，第 2 至 4 次创建均无回执。`topics-before` 退出 0，只说明列举命令执行成功 |
| 5 | `sh "$LAB/probe-loop.sh" "$TOOL_DIR" "$SITE" "$POSITIVE"` | `positive` 意外退出 1。原生客户端取得 broker 元数据后，在比较四个配置名的 `expected <= actual` 处停止。分区、leader 和同步副本检查尚未执行。[探针源码](../../../../deploy/offline/standalone/site_probe.py#L59) |
| 6 | `host-flow` 和外层驱动 | 均退出 1，最终核对项为空。缺失 Topic 的反例、前后状态比对和 `stop-fixtures` 均未执行 |

**原因定位。** 测试宿主脚本第 30 至 34 行把 `topics.txt` 接到 `while read` 的标准输入。循环中的建 Topic 命令继承同一输入，`step` 只重定向标准输出和错误输出。Compose 2.27.0 的 `exec` 默认开启交互输入，`-T` 只关闭伪终端。首个子进程可能提前读走余下的行，这能解释只有一次创建回执。实测确定的是元数据中至少缺一个配置名，现有回执无法确定具体缺项或哪个进程读走了几行。[Compose 2.27.0 的 exec 参数与输入处理](https://github.com/docker/compose/blob/v2.27.0/cmd/compose/exec.go#L64-L102)

正式空库初始化显式遍历四个 Topic 参数，手册第 4 节也逐项检查四个配置名。两处均不从循环的标准输入读取名称。本次停在准备机测试，未操作 1.42。隔离 Kafka 和 ZooKeeper 的停止步骤在失败点之后，当前运行状态未经另行查询。[正式初始化循环](../../../../deploy/offline/standalone/initialize.sh#L114) · [部署指南第 4 节](../../offline-deployment-steps.md#4-用应用账号验证存储)

若继续复验，建议只在测试夹具的建 Topic 子命令上加 `< /dev/null`，并在运行正例前比对四个目标名称与实际列表。四个都在时再验分区，随后把一个配置名改为未创建的名称，核对预期失败及 Topic 集合保持。本批停点保留，混合 Kafka 和交互部署整体验收均待完成。

冻结脚本和来源核对见 `.local/offline-image-validation-20261201/u9-mixed-storage-02/` 下的 `host-flow.sh`、`source-handoff.json` 及 `source-preflight.json`。介质 `SHA256SUMS` 的 SHA-256 为 `32eb3433ae2fe759e74c2afc1b8228ab20bd5f0d69d1208714d9eb56dbbe85ea`。

## 第三批复验

第三批使用新的准备机项目，原始材料在 `.local/offline-image-validation-20261201/u9-mixed-storage-03/`。规划独立核对了 86 个清单项和 `SHA256SUMS` 本身，与第二批逐字节相同。原生探针、宿主探针循环和业务配置入口沿用同版文件。测试夹具的改动记录如下。

| 步骤 | 命令与参数 | 第三批实测结果 |
| --- | --- | --- |
| 准备 | `host-flow.sh` 第 33 行给每次 `kafka-topics --create --topic "$topic" --partitions 1 --replication-factor 1` 加上 `< /dev/null`。外层循环仍逐行读文件 | `prepare-topic-1` 至 `prepare-topic-4` 均退出 0 |
| 准备核对 | 第 37 行执行 `site_python "$SITE_PARENT/fixture.py" "$MEDIA" "$SITE" prepared-topics`。从 `site.json` 取四个不同的名称，逐一比对 `kafka-topics --list` 的本机输出 | `verify-topic-preparation` 退出 0，四个配置名全部存在 |
| 正例 | 第 38 行执行原探针，要求四个 Topic 的错误码为 0，有分区，各分区的错误码为 0、leader 有效、副本及同步副本非空。随后核对探针执行前后的站点配置 | `positive` 和 `verify-positive` 均退出 0，分区与配置核对通过 |
| 反例 | 将一个配置名改为未创建的 Topic，执行相同探针。第 52 行要求错误指向 `site_probe.py` 的 `expected <= actual`，并核对这次探针前后的站点配置 | `negative` 按预期退出 1，故障位置与存在性断言吻合。`verify-negative` 退出 0，探针执行前后的配置一致 |
| 收尾 | 对照前后两份实际 Topic 集合，核对本批启动的服务及全站初始化标记。第 55 行执行 `site_compose stop kafka zookeeper`，只涉及第三批的项目 | 前后 Topic 集合相同，缺失名称未被自动创建。未启动消费者或业务服务，未生成初始化标记。`stop-fixtures` 退出 0 |

负责人审阅脱敏后，规划与统筹分别核对了本批 `minimal-review.private.json`。第三批执行一次，`host-flow` 和外层驱动均退出 0。24 条阶段回执中，唯一非零项是预期的缺失 Topic 拒绝，最终 9 项核对全部通过。本站将 PostgreSQL 配为外部，实际连接测试只涉及内置 Kafka。宿主无 Python，探针用原生客户端从 Kafka 元数据读回。第二批的隔离服务仍按其原记录，第三批的停止命令只作用于本批项目。

由此完成混合配置下的 Kafka 单组件验收。交互入口整体及正式包仍待验收，本轮未操作 1.42。
