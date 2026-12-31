# socai2 1.2 部署、配置与回退

适用于 SpiritHub 的 `server` 子模块及本次 21 联调站点。使用父项目记录的子模块提交。以 `v1.2.0` 为程序与配置基线，允许该标签之后的 Markdown 文档修订。1.2 冻结现有功能，修复告警归并、调查取数、风险留痕和复核提示。数据库沿用调查 161、平台 0095。已在这两个版本的站点无需重建库、修改表、重置位点或重跑历史任务。

[21 实测记录](../../docs/operations/evidence/release-v12-20261231-01/README.md) · [归并与知识接线](flow-runtime.md) · [数据库安装与增量](../database/CURRENT.md) · [业务接口](../../docs/integration/README.md)

昇腾旧站下一次按[清理旧版并全新安装](../../docs/operations/ascend-1.2.md#clean-install)执行。下文的增量升级及回退适用于 21。

## 1. 选择部署方式

| 现场 | 操作 |
|---|---|
| 已运行 12 月 30 日处理链的 21 | 按第 2–6 节做增量升级。沿用模型路由、队列、租户、库和已登记来源。平台 API 和 projector 合同未变，本次只更新调查 HTTP、调度器、Fusion、湖投递及前端。 |
| 旧站点 | 先核实两个数据库实际迁移和每个组件的部署提交。按[数据库说明](../database/CURRENT.md)在备份副本演练缺失增量，平台按其迁移链升级。先接入既有业务链，再按本手册核对 1.2。 |
| 空站点或离线环境 | 按[离线配置总表](../../docs/operations/offline-deployment-configuration-20261129.md)准备依赖，按[单机安装步骤](../offline/standalone/README.md)生成站点、初始化空库和启动。另配平台、projector、湖接收与来源绑定。单机包不自带 21 的账户、模型、知识索引和受控文件。 |

在父项目的干净检出目录核对前后端。父项目的 `web` 是控制台，`server` 是调查仓库。下文无特别说明的命令在 `server` 根目录执行。

```sh
git submodule update --init -- server
test "$(git rev-parse HEAD:server)" = "$(git -C server rev-parse HEAD)"
git -C server merge-base --is-ancestor 'v1.2.0^{commit}' HEAD
git -C server diff --quiet 'v1.2.0^{commit}' HEAD -- . ':(exclude,glob)**/*.md'
npm ci --prefix web
npm run build --prefix web
```

离线交付时在构建机上用已核对的服务端提交打包。以下配置使用当前提交，构建前检查 `images-socai2.toml` 的目标架构、镜像和输出位置。需要新装基础设施时才追加 `--with-infrastructure`。校验命令会在构建机加载归档镜像。21 本次采用原镜像和只读代码挂载，未重建这套离线镜像。

```sh
python3 deploy/offline/package_images.py --config deploy/offline/images-socai2.toml
python3 deploy/offline/package_images.py --verify "$BUNDLE"
```

<a id="files"></a>

## 2. 对照现用配置文件

先记录每个进程的镜像摘要、启动参数、有效挂载和配置文件指纹。将现用文件复制到受控候选目录，新增文件用只读挂载。凭据只保留文件引用。下表中模板用于核对字段，升级从现用配置生成。完整离线安装源内的模板在 `deployment/source/deploy` 下，现场加载的是生成后的文件。

| 文件或加载入口 | 哪些进程用 | 本次要核对的内容 |
|---|---|---|
| `--profile` 指定的调度 JSON，见[完整模板](../local-investigation/analysis-aic-dispatch.example.json) | dispatcher | `enabled`、租户、数据库与 Redis 文件、`dispatch`、执行器、风险、计划、联合研判和建议配置。保留 Redis 库、前缀、锁与回执卷。 |
| [任务生命周期](../local-investigation/analysis-tasks.json)、[执行器](../local-investigation/analysis-aic-executors.example.json) | 调度器和受理端按各自用途读取 | 调度器的 `lifecycle_policy_file` 与受理端 `SOCAI2_ANALYSIS_TASKS_CONFIG_FILE` 对齐，核对 `executor_config_file`。保留重试、初诊等待和自动更新策略。 |
| `SOCAI2_INVESTIGATION_POLICY`，见[完整调查模板](../local-investigation/investigation-policy-case-v1.toml) | 调查 HTTP、dispatcher、使用该配置的 Fusion | 21 的 HTTP 与调度器共用同一份。Fusion 保留自己的运行配置。只对涉及查询的配置使用[升级函数](flow_query_policy.py)。 |
| `SOCAI2_MEMBERSHIP_CONFIG_FILE`，见[来源模板](../local-investigation/membership.example.json)和[站点规则](flow-membership.json) | Fusion、湖投递、调查 HTTP、dispatcher | 四端必须选用同一份已登记来源文件。空 `sources` 不能代替平台和湖来源。 |
| `risk_policy`、[初始风险映射](../local-investigation/subject-risk.json) | dispatcher、创建事件或案件的服务 | 前者是评估参数，后者通过 `SOCAI2_SUBJECT_RISK_CONFIG_FILE` 加载。两者分开保留。 |
| `SOCAI2_LAKE_QUERY_PROFILE_FILE`，见[查询配置](lake-query-3f/query.example.json) | 使用新版湖查询的调查服务、Fusion | 21 已启用新版。校验对应数据库、来源映射和超时。旧查询只在明确提供 `SOCAI2_LAKE_DATABASE` 时可用，若同时设置 `CLICKHOUSE_DATABASE` 必须一致。 |
| [知识配置](../local-investigation/knowledge-profile.json)、[资产时效](../local-investigation/asset-local-policy.json)、[历史组装](flow_history.py) | 调查 HTTP、dispatcher | 按[加载顺序](flow-runtime.md#配置与发布顺序)核对向量索引、密钥文件、资产来源域、调查记忆和历史文件的指纹。保留审批状态与原索引。 |
| [建议策略](../local-investigation/response-advice.example.toml) | dispatcher 和查询端 | `response_advice_policy_file` 与 `SOCAI2_RESPONSE_ADVICE_POLICY_FILE` 选择同版。三层开关和预算独立。只生成建议或复核说明，不执行响应操作。 |
| 平台投递、湖选取、湖接收 | projector、湖接收、Fusion | 核对 `SPIRITHUB_DETECTION_DELIVERY`、调查目标租户、连接器、来源、主题、消费组、湖命名空间。保留平台原账户及共用服务。 |

<a id="queue"></a>

## 3. 队列与模型耗时

**队列保留。** PostgreSQL 的 `analysis_tasks` 和 `analysis_attempts` 保存任务和每次尝试。Redis 按租户与类别维护候选队列和运行标记。启动时调度器先核对本地回执、处理上次未结束的尝试，再重建本实例的运行标记并从数据库补充候选。不要手工清 Redis、复制待执行 ID 或重发结果未知的调用。

| 21 实际配置 | 数值 | 解释 |
|---|---|---|
| `dispatch.max_running_tasks` | 1 | 同时运行的主分析任务上限。建议、风险和调查准备另有消费逻辑。 |
| `dispatch.poll_interval_seconds` | 60 秒 | 每轮调度后的等待间隔，空闲到下一轮可能有等待。 |
| `dispatch.replenish_limit` | 100 | 每轮从数据库补充的批量上限，队列容量另计。 |
| `dispatch.execution_timeout_seconds` | 3600 秒 | 调度器对任务执行的外层时限。 |
| `dispatch.priorities` | 案件、分诊、诊断、知识同步 | 先检查 pending，再按该顺序取普通队列。出现队列名不能证明对应执行器已启用。 |

| 环节 | 21 模型次数上限 | 21 工具次数上限 | 本轮时限 | 模板差异 |
|---|---:|---:|---:|---|
| 告警分诊 | 2 | 4 | 300 秒 | 与完整模板一致 |
| 事件诊断 | 8 | 1 | 300 秒 | 与完整模板一致 |
| 案件调查 | 10 | 6 | 1500 秒 | 完整模板为 6 次模型调用，升级保留站点的 10 次 |

`single_model_timeout_seconds` 为 300 秒。C3 读取与 C6 流式调用另有 600 秒的专用设置，最终等待还受调用路径和剩余期限限制。C6 预留 300 秒。工具上限 6 为四路背景和两次后续取证留出空间，不保证每次都查询或查到结果。

从受理结果的 `status_url` 读任务。等待看 `pending_queue_seconds`，已开始看尝试的 `enqueued_at`、`started_at`、`queue_seconds` 和 `execution_seconds`，模型请求另查对应运行步骤。无法取得时保留空值。业务队列不会保存服务商内部排队位置，调用发出后到达时限也不能归因为本地队列拥堵。先核实执行回执，保留未知状态。

## 4. 生成候选配置并验证

以下命令从服务端源码根目录执行。设置 `CURRENT` 为受控输入目录，`CANDIDATE` 为不存在的输出目录。按以下文件名准备当前配置副本。投递 `delivery.json` 对应平台调查路由，`selection.json` 和 `receive.json` 取自湖接收端，`membership.json` 与 `policy.toml` 取自现用成员和调查配置。此命令只写候选文件，不启动消费者。使用 Python 3.11 以上和 Fusion 对应的依赖环境。

```sh
umask 077
export CURRENT CANDIDATE
PYTHONPATH=services/fusion:deploy/aisoc21 python3 - <<'PY'
import json, os, tomllib
from pathlib import Path
from app.services.membership_preview.policy import MembershipPolicy
from flow_membership import bind
from flow_query_policy import upgrade

current, out = (Path(os.environ[k]).resolve() for k in ("CURRENT", "CANDIDATE"))
def read(name):
    return json.loads((current / name).read_bytes())

rules = json.loads(Path("deploy/aisoc21/flow-membership.json").read_bytes())
selected = bind(read("membership.json"), rules, read("delivery.json"),
                read("selection.json"), read("receive.json"))
encoded = json.dumps(selected, ensure_ascii=False, indent=2)
MembershipPolicy.model_validate_json(encoded)
reference = Path("deploy/local-investigation/investigation-policy.toml").read_text()
policy = upgrade((current / "policy.toml").read_text(), reference)
tomllib.loads(policy)
out.mkdir(mode=0o700)
(out / "membership.json").write_text(encoded + "\n")
(out / "policy.toml").write_text(policy)
PY
```

- 将输出文件授权给对应服务身份只读，核对容器内可读性。原始站点的其他密钥和路径按原挂载保留。HTTP 与调度器若原先各有策略，应分别升级并复核差异。
- 归并使用 `membership-v2-activity.2`。平台来源显式选择 `platform_detection`，只信任 `event_time` 与 `raw_event.trigger_event_id`，还需要通过平台信封校验。OCSF 来源选择 `ocsf`。仅允许在现有规则中通过 `enabled_rules` 选择 `group`、`process`、`session`、`composite`，未指定时沿用内置规则。额外来源逐条核对。出现来源冲突或字段不足时修正真实来源登记。
- 调查策略只抬升查询下限，保留模型、时限、计量和其他站点覆盖。确认 `case.max_tool_calls ≥ 6`、`alert_basic.max_tool_calls ≥ 4`、事件的工具和单次查询行数均至少为 1。没有明确库选择时，旧查询标记不可用，依赖该查询的必需入口可返回 503。案件可选背景保留缺口。
- 风险参数沿用完整模板中的 `risk_policy` 键，未知键会拒绝加载。1.2 只配置现有阈值、时间窗和开关。模型与人工的优先顺序、等级规则及组合条件在程序中固定，随规则版本记录在新快照。历史快照不重写。
- 用候选镜像分别加载调查 `active_policy()`、调度 `load_profile()`、来源 `load_membership_policy()` 和建议配置。探针仅做加载检查。确认只有预期的路径和参数变化，核对数据库名、租户、角色、模型路由和各凭据文件可读性。不要输出环境变量全集。

## 5. 切换与验收

1. 记录切换前镜像、服务名、网络、挂载、端口、配置摘要及备份位置。检查调度器在途任务、待确认回执、Fusion 两路消费组分区和积压、湖投递状态。先完成在途任务或对账，保留原实例。不要并行启动同租户调度器。
2. 按角色准备候选。切换 Fusion 和湖投递时保持原消费组，先停旧角色再启同名候选，核对真实加载的程序文件和成员配置摘要。确认就绪、分区分配和消费位点。调查 HTTP 和 dispatcher 同步采用新调查策略，确认 HTTP 可读且调度锁只有一个持有者。每个角色通过才继续。
3. 平台 API、projector 如无改动只读核实。新站点待接收端就绪后再启用生产者。页面用父项目 `web/dist`，检查 Nginx 所有实际生效的根目录及挂载，访问 `/cases` 并比对 HTML 和实际加载的建议脚本。页面返回 200 后仍需检查脚本内容。
4. 用独立的 `lyc` 测试来源投放一次。先校验平台规则和湖侧 `select_alert`、`adapt_alert`。同一活动上的两条平台命中应可按合同归到同一事件，不同活动仅共享地址时分开。按投递 ID 核对成员、任务和回执，不按历史总量推断。
5. 平台投递已为 `sent` 且 Fusion 已保存接收回执时，在有受控只读连接 `SPIRITHUB_DETECTION_RECEIPTS_DATABASE_URL` 的平台后端执行下列核对。命令验证匹配后在平台记录 `consumed`。21 目前无常驻回执对账任务。若无匹配，保留待查，不能盲重发。

```sh
python -m spirithub.detections.receipts "$DELIVERY_ID"
```

6. 从告警和事件详情核对分诊与诊断。对同一主体读取 `response-advice`，确有失败或结果未知又没有正式判断时，应能读到 `review_hint`。当前没有依据时不能显示旧建议。排队中不能显示失败。页面刷新不会重派。
7. 用双成员事件的最新行版本只升案一次。按案件和运行标识核对调查记录、报告、引用、缺口和当前判断。部分交付仍需能读到有效结论及依据，初判未覆盖、引用不合格和未查询等原因要能区分。验证历史页与建议，保存脱敏验收记录。受控单案快照可在本机追加到 4177。

```sh
python3 docs/operations/update_processing_audit.py --folder "$CASE_EXPORT"
```

## 6. 出现问题时

| 现象 | 优先核查 |
|---|---|
| 任务迟迟未开始 | `status_url`、首诊等待、调度锁、Redis 前缀、优先级和任务槽。以 PostgreSQL 主任务和尝试为准。 |
| 已开始但模型超时 | 核实步骤的剩余期限和调用回执。未知执行保持未知，避免重复计费。 |
| 诊断无有效判断 | 核对同轮签收原因及各成员的引用范围。程序复核说明和正式诊断分别展示。 |
| 调查有结论但部分交付 | 先看初判成员覆盖、C6 逐条声明、实际影响依据及来源可用性。不要改状态来补齐缺失的证据。 |
| 新服务未就绪或文件摘要不一致 | 停止继续切换，停掉该候选，按原服务名、镜像和挂载恢复旧实例。检查网络、就绪、队列和页面后再处理其他角色。 |

整版回退时冻结新写入，保留升级期间的任务、原件和回执。先恢复生产者兼容状态，再按依赖关系恢复服务端与控制台。程序和配置成对回退，特别是成员策略、查询策略、模板和前端资源。复核独占调度锁、位点、待确认投递与已建案记录。相同数据库版本的本轮回退无需还原数据库。跨迁移回退先在隔离副本验证，不能直接覆盖现库。
