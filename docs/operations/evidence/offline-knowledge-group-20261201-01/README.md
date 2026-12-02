# 可选知识配置：本地保存、原生探针与交接

基线 `b1e625f52ca8ffc649ebca6d51604dc32bfbd333`。本批只推进 K2 的本地配置步骤，复用已完成 K1；没有真实 embedding、Qdrant、数据库、索引、告警或 Case 操作，没有提交、打包或部署。

## 已完成的入口

- `deployment/configure-site.sh --site <绝对路径> [--config <绝对JSON路径>]`：知识组在生成模型后、剩余设置前，文件与交互使用同一 `connections.knowledge = {enabled, profile}`。未启用不索取参数。
- 显式启用后，用同版客户端核原生 profile，发一条中性 embedding 并 GET 指定 Qdrant 集合。模型与维度沿 profile 校验，两个请求使用各自配置的超时。集合缺失返回 `3/pending_index`，向导允许保存但不记连接/索引全部通过；其它错误停止保存，不切协议、不建集合。
- 自动 `check-site.sh --stage configured` 只核保存后的原生 profile 和已配 key 的可读路径，不重复推理。显式 `--stage knowledge` 或 `--stage services` 才做真实请求，待索引保持非零 pending。
- 新站默认不启知识；启用时实际 embedding URL/模型/维度、Qdrant URL/集合由输入提供。默认 OpenAI 兼容、embedding 无鉴权、Qdrant key 为空、历史自动同步关闭。旧完整 profile 的显式选择不自动改写。
- 仅派生已知可选 `config/knowledge-profile.json`，不扩大必需 `FILES/runtime` 集合。旧站没有管理组不接管其 profile/env；已有组零改保留原文件字节/指纹和密码，关闭保留文件。
- dispatcher 沿原 config 挂载加载该文件，HTTP/dispatcher 的允许主机同源。受管 key 仅使用 `/app/config/` 下真实可读的预置文件；新站需要 key 时先不启知识，生成站点并放入 key 后再启用。没有新增通用挂载或凭据复制机制。

管理 API 不在基础11服务内。它需要显式取得同一文件、核原始字节 SHA-256，并沿自己的原生 PG/租户、允许主机和 key 挂载配置后使用原 ingest/index。文件生成不代表管理端已部署，集合存在和空间一致也不证明已有可用知识内容。

## 必要直接检查

8 个不同方法已通过：新增3项输入/保存/宿主检查、新增4项原生探针检查、1项直接受影响的原向导检查。

- 新增配置检查覆盖文件/交互同值、可选文件保存/派生/读回、计划服务与允许名单、旧无组不接管、零改字节/指纹、关闭保留，以及真实宿主知识段用命令替身核退出0/3/1和已有挂载。
- 首轮配置4项中的两处新装路径未通过：旧模板无 `connections` 时 helper 直接取键。公开源码定位后只将缺组视为未受管，显式 null/坏类型仍拒，定向复验失败2项通过；首轮另外2项不重复运行。
- 原生探针4项首轮通过。复用原生 load/Vectors 和 MockTransport，核保存文件未改、单条 POST embedding + GET collection、404无写、退出3、空间不符/HTTP失败、密钥与允许名单、原客户端显式创建行为保持。审核补齐知识独立超时和 configured 也核 key 后，只复验正常入口和 key 两项通过。
- Ruff、shell语法和 OpenSpec strict 通过；没有跑全仓回归、重跑其它存储组或再次执行 K1 全部矩阵。

直接测试入口（以各方法实际批次结果为准，不表示需要重跑）：

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=deploy/offline/standalone/tests .local/conda-envs/socai2/bin/python -m unittest test_site_knowledge_group test_site_wizard.WizardTests.test_fresh_alias_update_and_existing_password_preservation
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=deploy/offline/standalone/tests .local/conda-envs/socai2/bin/python -m unittest test_site_knowledge_probe
```

上述为本地临时配置、原生代码与测试替身，不是现场实际连接结果。完整 Linux 无宿主 Python 入口、现场 embedding/Qdrant、外部知识管理端和 K3 同租户索引查询仍待规划验收；K2 总任务未勾选。

## 固定公开源码与独审

公开候选位于 `.local/offline-image-validation-20261201/knowledge-configuration-source-01/source/`，70份代码、公开模板及直接依赖逐项列于 [source.sha256](source.sha256)。清单 SHA-256 为 `f4fe48dc97f5c9922045aa1d06526ad98cc6ad6878f5cad1b4b054e921210bc8`。这是一份源码交接，尚不是新 Git revision 或安装介质；正式打包器仍只取调用方明确传入的固定 revision。

未参与实现者已完成限定源码审核：输入→探针→保存→读回、旧文件保留、pending不记PASS、实际挂载/允许名单、固定版本材料清单未见剩余阻断。独审不替代上述直接测试或现场实连。Kafka 仍保留其原45份源码绑定的 preflight 停点，不以本候选追认；其新最小诊断尚未读取。

结束绑定复核确认清单70条均为唯一路径，冻结目录恰70份；每份文件在冻结副本和活动工作树都匹配上述清单 SHA-256，限定源码独审绑定同一候选。该步骤只核公开文件，不重跑测试或读取私密回执。
