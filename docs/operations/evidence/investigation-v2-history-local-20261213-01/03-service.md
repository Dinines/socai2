# 03 · 本机专用历史服务

本次只负责独立嵌入服务、独立 Qdrant、空集合与无消费者探针。已核对工作树、既有运行状态和上批隔离实测，`openspec validate complete-socai2-investigation-chain --strict --no-interactive` 通过。[部署目录](../../../../deploy/local-investigation/product/history/)。**03 服务已通过，私密 `ready` 已交付，06 可用专用来源。** 首建时为空，未验证历史召回。

## 给 06 的交接约定

- 私密位置为 `.local/validation/investigation-v2-history-local-20261213-01/03-service/`。只在此目录的 `ready` 出现后使用。不要把整个目录挂入容器。
- `history.toml` 按既有 dispatcher 选择器声明 `memory`、`history`、`vector_key` 的 `source` 和 `target`。对应 `memory.json`、`history.json`、`vector.key`。按目标路径逐文件只读挂载，`SOCAI2_INVESTIGATION_HISTORY_PROFILE` 选择历史配置，`SOCAI2_INVESTIGATION_MEMORY_PROFILE` 选择取材配置。保留原站及全局选择。
- **06 索引和查询只使用同一 `history.json` 原始字节。** 已显式设 `history.source=alert_reference`，`history.sync_after_adopted_triage=false`，`history.sha256` 留存原始字节指纹供清单核对。`history.host.json` 仅限 03 本机服务检查，不能用于索引或回核。
- [06 当前实现](../../../../services/api/app/socai2/investigation_alert_reference.py)通过独立的 `SOCAI2_INVESTIGATION_HISTORY_MANIFEST` 加载清单。已在 `03-service/reference.toml` 的 `manifest` 段交接 `source`、`target` 和环境变量名。06 在同批 `06-read/manifest.json` 自行准备清单，只读挂至该绝对目标。此额外挂载仅用于 06 的独立进程，无须修改 dispatcher。03 不读该清单。
- 03 先核原服务基线与资源归属，启动独立服务，再由与原 dispatcher 同网络的无消费者临时进程加载真实配置、试嵌入、检查集合缺失、首建空集合并独立读回。06 在通过后仅写此专用集合。原站、原索引、Kafka 周期批次及业务库均不在本步操作范围。
- **独立进程接法** 见 [verify.py](../../../../deploy/local-investigation/product/history/verify.py) 的 `container`。从私密 `runtime.json` 取 `network`、`probe_image`、`probe_platform`、`user`。一次性容器以 Python 替换默认入口，禁止拉取、只读根目录、关闭日志驱动、不带原站环境或启动命令。按两个 TOML 逐文件只读挂载。06 单独接获准的只读原件来源，不借用运行容器。03 的探针只挂载 `history.toml` 声明的三个文件和源码，没有清单、队列或数据库连接。

## 实际部署和核验

1. 使用 [本机部署工具](../../../../deploy/local-investigation/product/history/README.md) 新增独立 Qdrant 项目。镜像来自本机缓存并按摘要固定，关闭遥测。仅发布回环 HTTP，向量配置文件只读挂载，集合接口无密钥被拒、有密钥可达。专用 Docker bridge、服务和私密目录下的 `storage/`、`snapshots/` 持久挂载归本批保留。未复用在用知识服务或其卷。
2. 本机现有 Ollama 程序与原始缓存仍归原所有者。仅复制所选模型清单及依赖文件，逐文件核大小和摘要。隔离用户目录、模型缓存和临时目录，关闭云端及缓存修剪。宿主与容器侧均核到本地服务版本和同一缓存模型，实际嵌入通过原生模型名、维度及数值校验。无推理生成、下载或外发。宿主回环监听由本批独立用户进程维持，子进程退出后按配置重启。**未注册系统开机项**，宿主或守护进程退出后按部署说明恢复。
3. 初次 Docker 内部网络未能发布回环端口，连接被拒。改为独立 bridge，只发布本机回环并核实实际绑定。初次启动的初始化标记目录不可写，已将运行目录改为受控可写目录，存储和快照采用显式绝对挂载。初次用户 launchd 进程在文件访问阶段无响应，已卸载。改用上批验证过的沙箱外宿主进程方式。原站网络只供临时客户端探针使用，常驻服务没有加入该网络。
4. 原 dispatcher 同镜像、同用户、同网络的独立探针经宿主网关核过服务端点和私密容器文件。首次认证成功且实例无集合，指定目标返回缺失。只发出一次建集合请求，按原生 Cosine 和所选模型维数读回。第二个独立进程核过集合结构与精确空态，再发布 `ready`。后续只读 `check` 通过。未写点、读业务库或接触共享索引。服务不可达、缺集合、空集合三个状态分开记录，均不计为历史命中。
5. 探针退出自动移除，初次临时网络及未响应的用户任务已清理。首轮 Docker 挂载顺序不稳定，改按目标路径排序后核验。首轮网络成员与排序后基线一致，原容器均早于本轮部署启动。三次探针均核对原容器身份、启动时间、端口、挂载及网络，未改原调度、HTTP、Kafka 或全局选择。清理只限本批临时资源，持久服务及其数据保留。
