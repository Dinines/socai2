# 07 · 按任务调查记忆的本机装配核对

2026-12-13，`codex/investigation-v2` 工作树，基点 `91eac7258`，含本轮未提交的应用入口。范围见[应用入口约定](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md#06-的应用入口)。本次完成配置比对、断网构造和本机网络可达性核对，尚未进行同案验收。

## 运行选择与结果

| 核对项 | 结果 |
| --- | --- |
| 当前站点 | 本机 dispatcher 发布标识 `23ecf146ab14`。与调查 HTTP 共用同一只读策略目录。dispatcher 镜像缺少题级应用所需的 LangGraph 运行环境。 |
| 仅用宿主版策略 | 不通过。分词器地址不同会改变原文件摘要和 `policy_id`。保留站点原文件，不改地址、预算和比对条件。 |
| 站点策略配工作树默认 JSON | 入口构造通过，完整策略快照比对失败。告警、事件、Case 三份随包配置均有差异。[题级额度检查](../../../../services/api/app/socai2/investigation_task_budget.py)还会核完整快照。 |
| 站点策略配站点原包 JSON | 通过。三份文件及 Case 引用的业务配置均与运行中 dispatcher 对应文件一致。两端重新加载配置，执行 profile 校验和 `active_policy().snapshot()` 全量比对通过。未读取存量 Run 或工件。 |
| 真实入口 | 断网构造 [InvestigationTaskMemory](../../../../services/api/app/socai2/investigation_task_application.py) 通过。已核工作树模块来源、Case 会话工厂装配、取材 profile、分析任务配置、[LangGraph 适配器](../../../../services/agents/app/investigation_v2/memory_graph.py)绑定、网关配置项和两个方法签名。 |
| 站点网络 | 在既有站点网络内对策略分词器和网关分别建立 TCP 连接通过，未发应用请求。独立装配容器使用断网模式，已移除。 |

## 复用方式

用本机已有 `socai2-agents` 镜像（核对 ID 前缀 `49643b84b8f7`，`linux/amd64`）作一次性 Python 运行环境。Compose 禁止拉取，使用站点调查 HTTP 同一非 root 用户，工作目录 `/srv`，入口 `python -B`，关闭跟踪，根文件系统和下表挂载均只读。无服务端口、消费命令或重启策略。业务运行时使用既有 `socai2-local-sf_default` 网络。此次仅渲染该网络配置，构造核对时改用 `network_mode: none`。

本机受控恢复目录记为 `H`（`.local/validation/local-recovery-siliconflow-20261208`）。通过 Compose 的 `env_file` 解析 `H/station/site/http.env`，已比对调查 HTTP 的 Case 读写配置和 dispatcher 的策略、模型配置。另在启动配置中显式指定 `SOCAI2_INVESTIGATION_MEMORY_PROFILE=/profiles/memory-context.json`。禁止向终端或日志输出解析后的环境。

| 只读来源 | 容器目标 |
| --- | --- |
| `services/api/app` | `/srv/app` |
| `services/agents/app/investigation_v2` | `/srv/agents/app/investigation_v2` |
| `H/station/site/config` | `/app/config` |
| [本机取材配置](../../../../deploy/local-investigation/investigation-memory-context.json) | `/profiles/memory-context.json` |
| `H/kit/socai2-offline-amd64/socai2-media/deployment/source/services/api/app/socai2/` 下的 `alert-input-v1.json`、`incident-input-v1.json`、`case-input-v1.json` | 在 `/srv/app/socai2/` 逐一同名挂载。保留当前工作树的 Python 模块。 |

## 同案调用条件

1. 由受信应用上下文提供租户与当前操作人。首轮用[建案回执](../../../../services/api/app/socai2/case_allocation.py)中本案的 `allocations[].initial_task.task_id`。普通检查取已提交的任务回执，周期检查沿用已登记任务。
2. 用 [AnalysisTaskService.read_task](../../../../services/api/app/socai2/analysis_tasks.py) 按租户、Case 和该任务读取 `attempts[]`。只取明确对应已完成尝试的 `run_id`，核任务完成、尝试 `ended / completed`。绑定缺失、多义或未知时停下，不按时间选轮。
3. 对同案、同任务、同轮次调用 `run(case_id, task_id, run_id)` 和 `read(case_id, task_id, run_id)`。参数签名已核，入口自行核对 Run、冻结策略、C1、题源、额度和范围。调用方无需提供题号、网关、操作键或工作流。

上述装配检查未调用业务方法，未查询数据库、投递消息、请求模型或变更常驻服务。用户鉴权、租户网关加载、实际冻结快照中的 `case_execution`、原轮剩余额度、交付、保存与读回均超出此次装配检查范围。后续[同案实证](07-run.md)选用了 06 关闭历史查询的配置，止于 C6 读取超时。

## 追加核对 · 题级调用移入 dispatcher 之前

本次只核对[同轮调用合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md#同轮调用合同)所需的装配。未执行调度、认领、模型、消息和业务操作，未构建镜像或修改站点。

| 项目 | 本机结果 |
| --- | --- |
| 既有 dispatcher | Python 3.11.17，可导入 Redis，缺 LangGraph、LangSmith 和 `agents` 适配器。当前 `dispatcher.env` 未指定 `SOCAI2_INVESTIGATION_MEMORY_PROFILE`。 |
| 可复用底座 | 本机 `socai2-agents` 镜像 `49643b84b8f7`，Python 3.11.17、Redis 8.1.0、LangGraph 1.2.13、LangSmith 0.9.3。异步 PostgreSQL、SQLAlchemy、HTTP 和 ClickHouse 驱动可加载。 |
| 断网装配 | 用原用户、原 `dispatcher.env` 和原只读 `/app/config`、`/run/secrets`，不挂现场锁、日志和状态写目录。断网读入站点 profile，复核策略全快照，构造未连接的 SQLAlchemy 和 Redis 客户端、分析任务服务及真实三类执行器。`validate_executors` 通过。未调用 `run`、`serve`、`tick`，容器已移除。 |
| 06 的后续检查点 | 当时工厂仍用 `BaselineService`，尚未挂入题级运行时或 C6 前的回调。站点 dispatcher 配置的任务写连接与 Case 写连接指向同库同角色，可复用 `task_service.sessions`。无需把 HTTP 的写连接和身份文件整套迁入。 |

最小装配在 `/app` 工作目录使用当前 `services/api/app` 对应 `/app/app`。适配器仅挂载 [memory_graph.py](../../../../services/agents/app/investigation_v2/memory_graph.py) 和同层 `__init__.py` 至 `/app/agents/app/investigation_v2/`。三个随包 JSON 仍逐个使用站点原包，按前文方法比对摘要。取材配置选用 [context.json](context.json)，由进程配置指定绝对路径。关停跟踪，未向外部追踪服务发送内容。此路径仅证明当前工厂装配可行。

### 后续文件归属

- **06 执行器**在 [analysis_case_executor.py](../../../../services/api/app/socai2/analysis_case_executor.py) 复用任务会话和题级配置装配，在 [baseline_executor.py](../../../../services/api/app/socai2/baseline_executor.py) 的 `C4.routing` 提交后、C6 前执行。旧站无取材选择时保留基础流程。
- **本机部署**保留 [dispatcher 服务](../../../../deploy/offline/standalone/compose.yaml)的原启动命令、网络、锁、日志和密钥路径。后续若获准切换，建议使用独立候选标签，固定已核对的代码与依赖，单独选择取材文件。只替换现有单个 dispatcher，保留原镜像、配置及回退入口。旧版仅覆盖 Python 模块的工具无法补足依赖。
- **正式打包**由 [package_images.py](../../../../deploy/offline/package_images.py) 处理 dispatcher 专用构建上下文与镜像自检。目前仅收录 API 树，须一并收录 agents 适配器和锁定依赖，并验证实际导入。常驻环境优先以 [原站生成器](../../../../deploy/offline/standalone/configure.py) 写入独立取材文件和 `dispatcher.env` 的选择项。若纳入站点配置，须同步 [site_render.py](../../../../deploy/offline/standalone/site_render.py) 的文件清单、[site_config.py](../../../../deploy/offline/standalone/site_config.py) 读回、原站兼容和 [site_probe.py](../../../../deploy/offline/standalone/site_probe.py) 的离线装配检查。`config/context.json` 已用于身份上下文，取材文件应另命名。

## 06 同轮接线后的本机装配复核

已新增[本机 dispatcher 配置及复用说明](../../../../deploy/local-investigation/product/dispatcher/README.md)。本次重新加载 06 当前工作树工厂，原先缺少的 `CaseService`、`TaskMemoryRuntime`、`run_memory_graph` 和 `before_finalize` 接口均已具备。三类执行器通过原生校验，Case 复用任务会话，完整策略快照一致，未新增 HTTP 写连接。

实际生成私密覆盖文件并独立展开。仅原 dispatcher 的依赖镜像、显式环境项和七个只读挂载变化。原服务配置项、状态与锁目录、密钥挂载、网络和其他服务保持不变。去掉覆盖文件后再次解析，完整结果与原配置一致。只核了配置回退，未实际切换或恢复进程。

断网探针和本次临时输出已清理，原项目容器标识未变。加载验证没有执行任务、消费、发送模型请求或改站点文件。实际业务顺序、C6 预算、A/I 真实运行和切换效果仍以各自直接验收为准。
