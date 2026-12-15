# 本机历史告警引用

本工具只处理经单独交接的本机专用集合。使用[容器版历史文件](../../investigation-alert-reference.example.json)及明确的原件清单。默认知识文档模式继续走原知识入口。服务准备见 [history](../history/README.md)，题级选择见 [dispatcher](../dispatcher/README.md#可选的题级历史参考)。

## 文件与范围

- [清单合同](../../../../services/api/app/socai2/investigation_alert_reference.py)固定租户、集合、容器版历史文件的原始字节指纹及逐项原件引用。每项含告警、材料、修订、材料摘要和原有分诊、反馈引用。不得用采集前缀或时间范围代替清单。原件换版后旧点不再提供参考。
- 在新的本机私密目录准备 [run.toml](run.example.toml)。`reader_url_file` 指向已核过本机端口和数据库归属的只读连接文件。容器按既有网络内的同一数据库地址访问，保留原 TLS 选择。配置、清单及各输入均逐文件只读挂载。目录权限 0700，文件权限 0600。
- `SOCAI2_INVESTIGATION_MEMORY_PROFILE`、`SOCAI2_INVESTIGATION_HISTORY_PROFILE` 和 `SOCAI2_INVESTIGATION_HISTORY_MANIFEST` 各自指向容器绝对路径。取材、历史和清单分别验原始字节。历史选择启用 `history.source=alert_reference`，关闭分诊同步。与服务交接的 `ready`、模型和专用集合一致才继续。不能替用宿主版配置。

## 可选的网络活动主题

仅告警引用模式可选。复制[专用配置](../../investigation-alert-reference.example.json)到新的私有路径，把[配置片段](../../investigation-alert-reference-network.example.json)作为 `history.network_activity` 对象写入副本。原有 `history.observation_paths` 须授权源与目标端点，`applicability.facets` 须保留 `ocsf.class_uid` 的精确主题定义。片段明确许可可比的 OCSF 类别、动作、协议及结果范围。保留进程名和动作文本的首选规则。只有未取得原有主题时才检查网络条件。

先核原清单是否已批准可用网络来源。若有，另备新空集合和受控清单，绑定新配置原始字节指纹，按下节依次核查、写入和回查。旧配置、清单和集合仍能按原指纹使用。未获准的网络活动不得自动加入。仅有网络类型、同端口、同协议或向量命中均不能用作历史参考。具体启用条件和隔离结果见[网络活动验收](../../../../docs/operations/evidence/investigation-v2-closure-20261214-01/04.md)。

## 一次性操作

[operate.py](operate.py) 在无消费者的独立容器运行。由外层启动器核对服务归属、挂载[只读服务探针](../history/probe.py)和必要输入，生成私密运行配置。容器根目录只读，只有本次操作回执目录可写。每步均用一个新进程。以下为容器内调用形式，各路径由文件配置提供。

```sh
python -B "$OPERATOR" check --config "$CONFIG"
python -B "$OPERATOR" index --config "$CONFIG"
python -B "$OPERATOR" query --config "$CONFIG"
```

1. `check` 核对文件、端点、模型、集合维度、空态和目标点无冲突。在只读事务内按清单调用原库 `source_row → card_from`，提取可比业务观察，保存待写引用和缺口。此步没有点写入。须先审阅检查结果。
2. `index` 仅供已交接的新空集合及唯一写入者。两次核对空态与点号冲突，嵌入之后再读原件版本。写前独占创建 `intent.json`，只发送一次点写入，再核精确数量、点号及完整载荷。不得清理标记或对未知写入重发。
3. `query` 读取已确认的写入回执，按号复核后，按数据库核验时点和既定回看窗独立执行库内检索。逐个命中核原件、版本、时间、适用性和历史判断，再生成历史引用。只按号读点不能证明搜索成功。库内检索无在办 Case，不能替代真实题级查询。后者始终使用冻结窗口并排除全案成员。

私密回执区分 `matched`、`partial`、`empty`、`excluded`、`not_queried`、`failed` 与 `unknown`。原始卡片只在内存构建。向量库只保留向量、过滤元数据、版本引用与指纹。原库、共享索引和调查工件无写入。

本次范围核对（本机留存 `../../../../docs/operations/evidence/investigation-v2-history-local-20261213-01/06_scope.py`）和独立进程启动器（本机留存 `../../../../docs/operations/evidence/investigation-v2-history-local-20261213-01/06_run.py`）绑定已获准的批次，实际交接和停止位置见[回执](../../../../docs/operations/evidence/investigation-v2-history-local-20261213-01/06-read.md)。已执行的批次不重派。

## 维护已交接的题级历史告警

**何时运行**。一批获准的新告警已有可用判断，或原范围内出现分诊替换、人工反馈、更正、材料换版时，按批运行一次。工具根据原库当前指针找变化。没有新增范围时给一个空数组，无需逐条填分诊号、材料版、反馈号和点号。此步骤由本机运维显式执行。分诊仍关闭自动同步，保存回应和题级查询也不会启动维护。案件级人工判断另由新案 C1 读取。

**运行条件**。继续使用已核对的同一数据库、租户、历史配置、取材配置、模型和本机专用集合。暂停该集合的消费，保证只有一个写入者。每批用新的私有目录。原配置、旧清单、已确认的上次回执及其摘要均只读。初次建库仍执行上节三个命令。在传给容器的原运行 JSON 中加入 `refresh` 对象，字段如下。

| 字段 | 填写方式 |
| --- | --- |
| `previous_receipt_file` | 挂载的前次 `index.json` 或 `refresh.json` 的容器内绝对路径 |
| `previous_receipt_sha256` | 上一文件原始字节的 SHA-256，使用已核对的交接值 |
| `additional_alert_ids` | 本批新增且已准入的告警 UUID 字符串数组。仅处理原范围时填 `[]` |

保留 `manifest_sha256` 对当前清单原始字节的校验。先按上节同一容器条件执行以下三步。每步在独立进程运行，沿用同一批配置和输出目录，上一步通过再继续。

```sh
python -B "$OPERATOR" refresh-check --config "$CONFIG"
python -B "$OPERATOR" refresh --config "$CONFIG"
python -B "$OPERATOR" refresh-query --config "$CONFIG"
```

1. `refresh-check` 核准原范围和新增范围，逐项查原库最新有效材料及反馈，核实上次回执和实际点集完全一致。查看 `plan` 中的 `upsert`、`retire`、`kept` 和 `gaps`。缺主题、当前材料无有效判断等缺口不保留旧点。查不到对应告警、范围超限、清单或集合冲突时停止。
2. `refresh` 重新核准计划，仅对变化项嵌入观察值，登记独占意图再写新点。读回确认后仅按已经核准的旧点号退出，再核整个目标点集。无差异时无向量写入也不生成写入意图。若出现未知写入或意图已登记但缺少结果，保留现场，先按旧点、目标点和实际集合对账。不得删意图重发或清集合。
3. `refresh-query` 按既有主题和时间窗做独立库内检索，核准点集、原库和新清单。区分维护完成与检索命中。命中为 `matched`，部分命中时复核 `partial` 的范围和缺口。查空、排除、未查询、失败或未知均不能当作命中。只交接通过复核的 `next-manifest.json` 和 `next_manifest_sha256`。按[原调度配置](../dispatcher/README.md#可选的题级历史参考)切换文件和摘要，确认下一轮原题实际请求。工具不改正在运行的服务或已签收原题。

**下一批**。维护输入使用本批 `refresh.json` 和已核准的清单。若全无合格记录，`no_eligible_references` 表示集合已核为空，没有可以交接的清单。此时暂停提供该库参考，下一批仍使用原输入清单及本批 `refresh.json` 核回原授权范围，待材料与判断重新对齐后再纳入。索引与检索均不能证明模型采信，原题仍以当轮冻结和来源为准。

## 可选的定时维护

**用途**。在原调度器空闲时，按[已核准范围](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/02-history.md#题级历史告警的定时维护)重查最新分诊、人工反馈和材料换版。新来源仍须走上节一次性交接，定时任务不从业务库发现或扩展范围。保存反馈不会立即触发维护或调查。

**装配**。保留原调度器的历史、取材和初始清单文件及向量服务密钥挂载。单独准备本机只读覆盖配置，令 `SOCAI2_INVESTIGATION_HISTORY_SCHEDULE` 指向填妥的 [schedule.example.json](schedule.example.json) 副本。将原就绪文件、前次已签收的完整 `index.json` 或 `refresh.json` 只读挂载在相应路径。显式设置原数据库名、角色、租户、三个输入文件指纹、回执指纹和已核准嵌入模型摘要。配置不含连接串或凭据。私有状态目录需由原调度进程独占、可写、持久保存，权限 0700。启动前先核实只有这个调度器消费专用集合，所有写端使用同一份只读历史配置文件。多个副本、共享集合、无法核实单写或来源时不得启用。

**控制**。使用统一管理入口转交同一调度器。独立诊断时可在同一运行环境使用以下形式。只读状态不查询原库或向量库。未装配、程序未持有任务或写入未知时不受理新请求。

```sh
python -B "$SCHEDULE" status --config "$SOCAI2_INVESTIGATION_HISTORY_SCHEDULE"
python -B "$SCHEDULE" check --config "$SOCAI2_INVESTIGATION_HISTORY_SCHEDULE"
python -B "$SCHEDULE" run-now --config "$SOCAI2_INVESTIGATION_HISTORY_SCHEDULE"
python -B "$SCHEDULE" interval --config "$SOCAI2_INVESTIGATION_HISTORY_SCHEDULE" --seconds 3600
python -B "$SCHEDULE" enable --config "$SOCAI2_INVESTIGATION_HISTORY_SCHEDULE"
python -B "$SCHEDULE" disable --config "$SOCAI2_INVESTIGATION_HISTORY_SCHEDULE"
```

- 首次使用先保持暂停，执行 `check`。受理 `queued` 只表示排了一次检查。等待 `checked` 并查看待写、待退、缺口和保留数。检查不嵌入、不写点、不切换清单。确认具备维护前提再决定启用周期或单次 `run-now`。忙时保留原单，正常分析任务和回执优先。
- 开关和周期仅用配置初始化，后续由控制命令修改持久状态。间隔仅接受正整数秒。暂停不撤销已明确受理的手动单，不停用已核准的可用历史，也不释放集合所有权。暂停时执行单次仍保持暂停。状态区分上次检查时间、上次完整维护时间、最新动作及结果、下次自动到期、待办和当前可用操作。
- `unchanged` 表示点集无需变动。`completed` 或 `partial` 表示已完成核回和原子交接，后者有明确缺口。`empty` 表示所有来源已退出，保留原范围待恢复，不再提供本库参考。每次有变动时独立保留原计划、回执和新清单，写入窗口内暂停可选历史，业务调查继续。后续题目仍受时间窗、同案排除、主题、可用性和预算约束。
- 失败只查受控错误码和当前范围。`unknown` 表示登记写入意图后结果未核实。此时停写、停用不确定的历史、保留原指针和现场，重启、调频、启停及手动命令均不得补发。由运维核对原库和实际点集后另行交接，禁止删状态、复制旧清单覆盖或清集合。切回外部维护前先停止本任务所属进程和相关消费，核对最近有效回执和清单，确认无写入意图悬置。直接撤销挂载不会自动恢复已变更的点集。
