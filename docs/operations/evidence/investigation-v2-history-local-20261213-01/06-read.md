# 06 · 专用历史告警来源与原库回核

2026-12-13 · [直接验收合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/memory-context.md#06-专用历史来源) · [03 服务交接](03-service.md) · [操作说明](../../../../deploy/local-investigation/product/history-reference/README.md)

**专用来源可读，真实库内检索为 `partial`。** 真实嵌入和向量搜索均有可回到原库的有效历史引用，引用未完整返回。保留原用途的结果上限及适用条件冲突，未改窗口、改阈值或补搜。常驻站没有切换。

## 交接和执行

| 核对项 | 结果 |
| --- | --- |
| 文件和来源范围 | 范围核对（本机留存 `06_scope.py`）只接受前批受控指针，复核原采集回执、来源字段规则、冻结成员和版本。与 03 的 `ready`、容器版 `history.json` 原始字节指纹及清单绑定一致。取材、历史和清单各有独立指纹。未使用宿主版。 |
| 写前检查 | 独立进程（本机留存 `06_run.py`）核对运行租户、本机同库映射、只读事务、专用服务归属、模型、集合空间和空态。原配置中的端口由准备工具动态分配，首次比对预留参数时停止，未发写入。改按实际回环绑定和已交付的嵌入配置核对后通过。 |
| 专用索引 | [一次性索引](../../../../services/api/app/socai2/investigation_alert_index.py)只取批准清单内原件。按配置投影可比业务观察，写前再核原件和目标点，独占登记后仅发一次写入。精确数量、逐点引用及载荷读回通过。没有写共享知识表或共享索引。 |
| 独立检索 | [新进程](../../../../deploy/local-investigation/product/history-reference/operate.py#L81)以同一配置与清单执行按号核对，再按数据库核验时点与原回看窗做真实本机嵌入和向量搜索。输入投影指纹与索引一致。每次查询均得到通过[同租户原件重建](../../../../services/api/app/socai2/investigation_alert_reference.py#L192)和历史引用投影的结果。结果上限导致截断，条件冲突的候选被排除，整体保留 `partial`。 |
| 题级范围 | [题级入口](../../../../services/api/app/socai2/investigation_context_history.py#L116)仍按冻结窗口排除本案所有成员。定向替身验证了同案排除及越界点不会触发原件读取。真实核验是库内检索，未将同案拆成跨案，也未新建或重跑调查。真实跨案命中、常驻消费和当前周期批次效果均未验。 |

## 定向验证

- 实施前及清单合同更新后均通过 `openspec validate complete-socai2-investigation-chain --strict --no-interactive`。本机 API 与装配共 **52 项通过**，Ruff 通过。覆盖[告警引用与取材读回](../../../../services/api/tests/test_socai2_investigation_alert_reference.py)、原文档模式、关闭、历史选题取材、单包和分批相关取材、[选择与只读挂载](../../../../deploy/local-investigation/product/dispatcher/test_dispatcher_history.py)。
- [准备工具](../../../../deploy/local-investigation/product/dispatcher/prepare.py#L71)与[容器探针](../../../../deploy/local-investigation/product/dispatcher/probe.py#L29)用独立副本和缓存镜像断网验证。默认选择、文档模式、专用选择、可选密钥、真实工厂和原策略通过。缺清单、清单仅改空白、租户错配均停止。另以本批正式清单和实际容器文件通过断网工厂复核。站点标签和策略对照采用独立副本，未调用在用容器执行命令。
- 同网络检查、索引、查询均使用原用户的临时无消费者容器。退出后已核容器移除和原站网络成员、挂载、启动状态保持一致。未新增常驻消费者或临时业务网络。保留 03 专用持久服务、存储和集合，未触碰运行中的 dispatcher、调查 HTTP、Kafka 及原站配置。

私密清单、组合选择文件、指纹、原件引用及操作回执仅保留在本批 `.local/validation/investigation-v2-history-local-20261213-01/06-read/`。其中 `history.toml` 可供后续显式 `--history-config` 选择，包含 03 交接的原文件和额外清单挂载。单独使用 03 的选择文件缺清单，会被拒绝。未部署该覆盖、调用生成模型、写入调查记忆或修改前批记录。
