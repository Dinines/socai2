# 本机题级历史来源

[本批 03 回执](../../../../docs/operations/evidence/investigation-v2-history-local-20261213-01/03-service.md)记录实际部署与交接。这里只提供独立 Qdrant、缓存嵌入和一次性无消费者探针。索引和回核由 06 使用受控清单完成。不要执行原站的 Compose、dispatcher、队列或共享索引命令。

## 在用站点

从 socai2 根目录执行。以下检查只读集合结构，不查询点、改写数据或触发索引。

```sh
umask 077
D=deploy/local-investigation/product/history
P=.local/validation/investigation-v2-history-local-20261213-01/03-service
PY=.local/conda-envs/socai2/bin/python
"$PY" -B "$D/verify.py" "$P" check
```

- Qdrant 使用专用项目、独立 Docker bridge、回环发布、私密配置及独立的 `storage/` 和 `snapshots/` 持久挂载。Docker 按配置重启。不要删除私密目录或复用现有知识库目录。
- 嵌入使用本机用户守护进程和离线模型副本，云端与缓存修剪均关闭。守护进程持有 `embedding.pid` 文件锁，子进程退出后按配置重启。没有添加系统开机项。用户会话、主机或守护进程退出后，按下方命令启动缺失的服务，保留现有配置和缓存。宿主机需要能访问本地计算设备。
- `local.toml` 记录生成选择。`runtime.json` 固定本机程序和镜像身份、网络与容器用户。`service.env`、`vector.yaml`、`embedding.json` 保存实际运行配置。专用文件及探针原始记录只留在 P，不打印内容，不挂载整个 P。

仅在对应服务已停且归属、回环端口与文件均已确认时恢复。服务正常时不重复运行。

```sh
docker compose --env-file "$P/service.env" -f "$D/compose.yaml" start history-vector
"$PY" -I -B "$D/embedding.py" "$P" start
"$PY" -B "$D/verify.py" "$P" check
```

## 仅首次安装

先核对 [local.example.toml](local.example.toml) 的本机安装位置和资源，使用全新的私密目录及未占用的项目。按配置选择本机镜像和模型缓存，端口自动选择后记入私密配置。既有安装沿用在用配置。

```sh
set -e
mkdir -m 700 "$P"
"$PY" -B "$D/prepare.py" "$P" "$D/local.example.toml"
docker compose --env-file "$P/service.env" -f "$D/compose.yaml" config --quiet
docker compose --env-file "$P/service.env" -f "$D/compose.yaml" up -d --no-build --pull never history-vector
"$PY" -I -B "$D/embedding.py" "$P" start
"$PY" -B "$D/verify.py" "$P" absent
"$PY" -B "$D/verify.py" "$P" create
"$PY" -B "$D/verify.py" "$P" empty
```

每次探针均使用独立容器，只复用 dispatcher 的镜像、用户与网络。探针以 Python 为入口，按实际路径逐文件只读挂载。无数据库、队列、锁目录或原站环境。探针原始输出进入本批 `logs/`。

1. `absent` 要求新实例无集合，目标明确返回缺失，并用无业务内容的输入验证嵌入。无响应、无权限和空集合均不符合首建条件。
2. `create` 记录单次尝试，复核缺失，按模型维数和 Cosine 创建并读回。已有集合、未知状态或创建结果不明时停止并检查私密回执，禁止清空、覆盖或重试创建。
3. `empty` 换容器读回空间和精确空态，核原网络内其他服务未变后才写 `ready`。06 接手后只使用 `check` 核服务。

## 交付 06

索引和查询均只读挂载 `history.toml` 声明的文件，按 `reference.toml` 另挂 06 的清单。取材开关仅在本批私密副本启用。`history.json` 显式指定 `history.source=alert_reference` 并关闭同步。以原始文件字节及 `history.sha256` 核对清单，不能重序列化、改写路径或改用 `history.host.json`。后者只供宿主检查，不参与写点或查询。
