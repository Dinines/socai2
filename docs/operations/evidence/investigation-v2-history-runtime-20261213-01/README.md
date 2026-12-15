# 06 · 本机题级历史参考独立接入

2026-12-13 · [本步合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/memory-context.md#本机题级历史召回的独立接入) · **真实隔离取材、保存与读回通过。** 本次用合成案和历史来源，运行本机 Ollama 嵌入、Qdrant、PostgreSQL 和 LangGraph。未启用常驻站历史召回，未接触现场业务库、共享集合或 Kafka。没有生成式分析、Hindsight 刷新或自动采用。

## 配置和调用

| 独立取材进程配置 | 本次选用方式 |
| --- | --- |
| `SOCAI2_INVESTIGATION_MEMORY_PROFILE` | 使用[取材文件](../../../../deploy/local-investigation/investigation-memory-context.json)的独立副本，`use_history=true`。关闭时跳过历史分支。 |
| `SOCAI2_INVESTIGATION_HISTORY_PROFILE` | 指定[专用示例](../../../../deploy/local-investigation/investigation-history-profile.example.json)派生的私密文件绝对路径。使用回环端点、独立集合和原生用途，关闭 `history.sync_after_adopted_triage`。示例中的地址和集合须按独立实例填写。 |
| `SOCAI2_KNOWLEDGE_PROFILE` | 题级进程未设置。仅隔离准备进程使用它向新建集合写入合成历史卡。常驻 C2、通用索引与分诊同步保留原配置。 |

[取材分支](../../../../services/api/app/socai2/investigation_context_history.py#L102)只选一次专用路径，通过内部关键字交给[原查询](../../../../services/api/app/socai2/knowledge_source.py#L101)。两处沿用[原生校验和文件字节指纹](../../../../services/api/app/socai2/knowledge_config.py#L108)。未声明专用路径时沿用共享入口。显式选择无效或指纹变化时不回退，缺历史用途时保留未查询。业务请求和模型参数不能选路径。工件保留来源指纹、引用、延后项及缺口，不保存配置原件、路径或凭据。

## 直接验收

实施前 `openspec validate complete-socai2-investigation-chain --strict --no-interactive` 通过。下列定向用例 **40 项通过**，涉及的 Python 文件 Ruff 检查通过。

```sh
PYTHONPATH=services/api:services:. .local/conda-envs/socai2/bin/python -B -m pytest -q \
  services/api/tests/test_socai2_investigation_context_history.py \
  services/api/tests/test_socai2_investigation_context_packets.py \
  services/api/tests/test_socai2_investigation_context.py \
  services/api/tests/test_case_purpose_knowledge.py \
  services/api/tests/test_historical_alert_knowledge.py
```

[文件选择和换版](../../../../services/api/tests/test_socai2_investigation_context_history.py#L130)使用真实文件及向量、原库替身，覆盖无共享配置、两者同时存在、仅旧配置、空路径、相对路径、文件不存在、错误协议、缺历史用途，以及选择后仅改变文件空白导致指纹不符。[关闭历史](../../../../services/api/tests/test_socai2_investigation_context_packets.py#L82)验证了不调用历史来源且保留必查材料。

## 隔离实测

1. 复用隔离实例定义（本机留存 `../memory-selection-20261212-01/baseline/compose.yaml`）、合成来源和原生导入（本机留存 `../investigation-context-20261212-01/seed.py`）及原题与正反依据检查（本机留存 `../investigation-context-20261212-01/scenario.py`）。新项目只启临时 PostgreSQL 与 Qdrant，使用本机已缓存的嵌入模型和独立临时目录。准备进程调用 `import_cards`，提交后由新租户事务调用 `index`。未重建旧索引。
2. 另一进程用 [task_memory_runtime](../../../../services/api/app/socai2/investigation_task_application.py#L15) 装配取材策略和真实工作流，从原题调用 `CaseService.prepare_investigation_context`。核过原生集合检查、嵌入、搜索回执，历史用途、同租户、活动窗口、冻结全案排除及[原库核验](../../../../services/api/app/socai2/knowledge_history.py#L161)。按取材号调用 `read_investigation_context`，核过 `history_status=matched`、文件指纹、原件绑定以及 `sources` 到 `packets[].view.history` 的题目和成员归属。
3. 调用原生人工反馈入口，使隔离历史来源形成新的反馈版本，保持索引不变。重新取材时旧卡因 `history_superseded` 被排除，`history_status=partial`，本案 `coverage=complete`。对照[单包分析输入映射](../../../../services/api/app/socai2/investigation_answer_review.py#L62)，历史只作 `historical_reference`，未成为本案字段引用，原题必查正反依据和正式记忆不变。旧工件原样保留，按号重读两份工件、原键重读已保存结果均未再次检索。
4. 先前两次隔离尝试因沙箱内嵌入后端无法分配 Metal 缓冲区停止。仅将离线嵌入进程移至沙箱外使用本机设备，仍只监听回环地址。另一次合成准备因事件和成员来源不一致被服务拒绝，修正本批私密准备脚本后使用新实例完成。原失败留档，未改业务限制。
5. 已停止本批嵌入进程，回环监听关闭。按项目标签逐一核过临时容器、网络和卷均已移除，临时模型副本已清理。常驻 dispatcher 仍关闭历史，未装配专用或共享知识选项。未重载服务。私密配置、调用记录和工件仅留在本机 `.local/validation/investigation-v2-history-runtime-20261213-01/`。

后续[dispatcher 可选装配](06-dispatcher.md)已通过离线配置和断网工厂验证。本步未验证常驻部署、真实业务历史命中质量、生成模型使用历史的效果或跨包综合。周期验收单独记录。
