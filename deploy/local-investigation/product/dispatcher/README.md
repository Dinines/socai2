# 本机调查 dispatcher 的同轮装配

适用于 [同轮调用合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/task-memory.md#同轮调用合同) 的本机验证。以 [站点选择](../service/local-sf.toml) 定位正在运行的唯一 dispatcher。复用已固定的站点、原策略和现有镜像。只生成该服务的 Compose 覆盖文件，工具没有切换或启动调度的操作。

## 只检查装配

在仓库根执行，使用本机 Docker 的 Unix 套接字和已缓存的镜像。

```sh
D=deploy/local-investigation/product/dispatcher
PY=.local/conda-envs/socai2/bin/python
"$PY" -B "$D/prepare.py"
```

[本机选择文件](local-sf.toml) 指定 agents 依赖镜像及镜像 ID 前缀、[取材配置](../../../../docs/operations/evidence/investigation-v2-task-memory-20261213-01/context.json)和原包内的三份 JSON。当前取材关闭跨案历史检索，保留正常容量、并发与材料路径。进程读 `SOCAI2_INVESTIGATION_MEMORY_PROFILE` 指向的专用绝对路径，不占用站点身份上下文文件。关闭外部跟踪。

1. [准备工具](prepare.py) 从原容器标签取得 Compose 文件顺序、项目目录和环境文件。对比原配置与叠加配置，其他服务须完全相同。保留原命令、非 root 用户、网络、密钥、数据库连接、队列、锁、日志和生命周期配置。只更换 dispatcher 依赖镜像、增加显式环境项和七个只读挂载。解析后的环境仅在本进程内比对。
2. 以只读方式挂载工作树 `services/api/app`、[工作流文件](../../../../services/agents/app/investigation_v2/memory_graph.py)及其包初始化文件、取材文件和原安装包内三份与站点策略配套的 JSON。工作树的同名 JSON 与站点原包可能不同。对照常驻镜像重新加载的完整策略快照，任何差异均停止。
3. [断网探针](probe.py) 用选定镜像和原 `dispatcher.env` 在独立的无网络、只读容器内加载真实工厂，核验分诊、事件、Case 三类执行器、共享会话、图适配器和取材配置。不挂锁、回执或日志的写目录，不连接数据库和 Redis，不运行 `serve`、`tick` 或业务方法。探针容器自动移除。通过只代表可装配，回调实际顺序和额度由 06 直接验证，真实调用由后续获准批次验收。

## 可选的题级历史参考

仅在需要为原 dispatcher 准备历史参考时指定 `--history-config`。未指定时保留原检查和关闭历史的取材文件。已安装原记忆覆盖的站点，使用下述显式选择生成替换文件。工具读取现有站点标签并对照在用容器的策略，真正的执行器工厂只在断网探针中构造。若仅做离线检查且不能操作现场容器，使用[定向检查](#定向检查)。

在仓库 `.local/validation/` 下新建本机私密目录，目录权限 0700，选择文件和各输入文件权限 0600。请使用独立副本，保留在用站点文件。

| 文件 | 准备方法 |
| --- | --- |
| [history.toml](history.example.toml) | 从示例复制。各 `source` 相对于选择文件，或使用私密目录内的绝对路径。`target` 是容器内绝对路径。取材目标沿用原路径，其他文件使用独立目标，不能遮挡已有挂载。 |
| `memory.json` | 复制[原装配取材文件](../../../../docs/operations/evidence/investigation-v2-task-memory-20261213-01/context.json)，只将 `use_history` 改为 `true`。容量、并发和材料字段必须保持一致。 |
| `history.json` | 复制[原生历史配置示例](../../investigation-history-profile.example.json)。按实际本机隔离服务填写容器可访问的嵌入与向量地址、协议、模型空间及集合。宿主进程示例中的回环地址在容器中指向容器自身，需要替换为容器能解析且符合既有访问规则的地址。保留原生必需用途、`historical_case_reference` 和 `history`，关闭 `history.sync_after_adopted_triage`。 |
| 可选 `vector.key` | 仅在需要向量服务密钥时启用选择文件的 `[vector_key]`，将 `history.json` 的 `vector.api_key_file` 设为完全相同的容器目标路径。不使用密钥时该字段为 `null`，省略整个绑定段。密钥正文只存放在独立文件中。 |
| 告警引用模式的 `manifest.json` | 使用[告警引用配置](../../investigation-alert-reference.example.json)时，`history.source` 为 `alert_reference`，必须在同一份 `history.toml` 启用 `[manifest]`。指向获准的原件版本清单，容器目标独立且只读。原生文档模式省略这一段。 |

按本机实际配置设置 `PRIVATE_DIR`。以下命令只检查并写入一份新的私密覆盖文件。

```sh
"$PY" -B "$D/prepare.py" \
  --history-config "${PRIVATE_DIR:?}/history.toml" \
  --output "${PRIVATE_DIR:?}/compose.dispatcher.history.json"
```

取材文件和专用历史文件分别由 `SOCAI2_INVESTIGATION_MEMORY_PROFILE`、`SOCAI2_INVESTIGATION_HISTORY_PROFILE` 选择。告警引用模式另外通过 `SOCAI2_INVESTIGATION_HISTORY_MANIFEST` 传递容器内清单路径。探针以原用户验证各文件的只读挂载、原生配置、可选密钥可读性和完整策略。取材、历史、清单按原始字节分开验指纹。清单还必须匹配 dispatcher 租户、容器版历史文件指纹、专用集合和原件版本约束。缺失或漂移即停止。宿主版的地址不同，不能替用。

共享 `SOCAI2_KNOWLEDGE_PROFILE` 保留原选择。该工具不创建集合、不写索引、不查询历史。实际召回仍需可达的服务、对应的集合和同租户原库可回核的历史材料。参见[专用来源的写前检查和独立查询](../history-reference/README.md)。

### 定向检查

```sh
"$PY" -B -m pytest -q "$D/test_dispatcher_history.py"
```

定向用例只核文件选择与覆盖内容，无需 Docker。另见[断网真实工厂验证](../../../../docs/operations/evidence/investigation-v2-history-runtime-20261213-01/06-dispatcher.md)。

## 保留原站和回退

需要留存覆盖文件时，为 `--output` 指定仓库 `.local/validation/` 下本机私密目录中的新文件。目录权限 0700，输出文件权限 0600。文件含绝对挂载路径，不含站点密钥。原 Compose、镜像选择、站点配置、旧版本及数据均不改写。

```sh
"$PY" -B "$D/prepare.py" --output "${PRIVATE_DIR:?}/compose.dispatcher.json"
```

后续获准切换时，先核对 06 已完成直接验证、工作树内容和原镜像选择未变、没有执行中或待收尾的任务，沿用原项目及站点配置。保留切换前容器标签中 `project.working_dir`、`project.environment_file`、`project.config_files` 对应的原始参数和顺序。

- 首次加装记忆覆盖时，将新覆盖文件作为最后一个 `-f`。
- 原记忆覆盖已经生效时，工具要求末项与原生成内容一致，并核对原只读挂载。看到 `Replace the final file` 提示后，**只替换末项的文件路径**。保留旧文件，不把两份记忆覆盖叠加。未知覆盖或漂移会终止准备。

仅对原服务执行 `up -d --no-deps --no-build --pull never dispatcher`。不得另起项目、第二个消费者或执行全站 `up`。核对项目内仍只有一个 dispatcher，其他服务实例未变。

回退时按同一空闲条件恢复原项目、原环境文件及原文件列表。若原先已有记忆覆盖，恢复原末项以保留同轮核题。若首次加装，去掉最后追加的覆盖。仅重建原 dispatcher 并重新核对原镜像、挂载和进程。常规 Compose 若漏传覆盖文件，会再次选择原版。此方式依赖本机工作树，后续源文件修改可在重启时生效，切换前需重核。正式离线包不在本工具范围内。
