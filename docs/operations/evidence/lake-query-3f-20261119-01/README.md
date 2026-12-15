# 湖3f：基本查询与完整原文关联

2026-11-19，隶属 `complete-socai2-investigation-chain` 的湖3f限定步骤。使用3e已经入湖的数据做只读验证，不重新消费Kafka，不修改真实事件、正式表或服务，不执行模型或Case业务Run。

## 查询与原文合同

候选增加以下两个HTTP入口；OpenAPI（本机留存 `candidate-openapi.json`）包含82操作。与11-17最新正式合同的差异（本机留存 `openapi-diff.json`）确认原有80操作及Schema未变。候选文件不覆盖正式Swagger。

- `POST /api/v1/socai2/lake/events/search`：必填 `source_namespace`、`mapping_version`、`time_basis`、`start`、`end`；可选 `selector`、`class_uids`、`limit`、`cursor`。tenant来自服务已配置业务上下文，不能由查询任意切换。
- `GET /api/v1/socai2/lake/events/{event_id}/material`：直接使用搜索结果的 `material_url`。该URL包含来源、映射、source_version、event_time和class_uid，精确读取同一版本的完整 `ocsf_json` / `raw_payload`。

`selector` 为 `{role, kind, value}`：role是device/source/destination，kind是hostname/ip。设备不复制成源端点；ASCII主机名不区分大小写，IPv4和映射IPv6按同一地址比较。省略selector时按来源和时间有界浏览，包含没有可用对象字段的材料。C4 v2仍强制使用冻结对象，不提供模型自由浏览或SQL。

`time_basis=event`只使用可靠OCSF发生时间；`ingest`可查缺时、非法输入等记录。旧行须在profile显式允许空来源/映射，用`legacy_event`或`ingest`查询；旧混合主机列用`legacy_host`，不追认成设备或可靠源端点。

分页前先按事件排序身份选最近入湖版本，过滤对象和时间后分页；cursor绑定tenant、来源、条件及profile，不代表并发写入历史快照。结果提供原文引用、质量和对象列；完整材料返回编码及 `complete` / `legacy_unverified` / `preview`。旧preview保持如实标记，新正文不会为了展示长度而截断。

HTTP200空items是查空，422是参数/范围无效，404是精确版本不存在，502是明确失败，503是未配置或配置不匹配，504是执行结果未知。未知不能冒充查空或完整原文。查询继续复用已有可结束本地驱动的owned transport。

## 内部C4接线

现有进程1007、网络4001、认证3002工具通过 `socai2.c4-lake.v2` 共用来源、对象、时间和完整行查询。返回行保留版本身份与完整正文，既有C4原始工具回执保存这些材料；后续业务投影继续按字段选择，不整包送模型。冻结绑定和工具请求记录新版本、来源及profile摘要；候选模型视图仅展示对象角色与值，来源绑定留后台。C3目录含selector时标记v3，旧hostname目录和v1查询保留兼容。

此处验证查询网关和读回合同，不代表已执行C4→C6模型流程或Case完整联验；新增类别工具仍后置。

## 验证与证据

本地29项定向检查通过：查询范围/角色/IP/时间质量、严格class过滤、分页/引用、完整大正文、旧preview、查空/失败/未知、C4版本与目录、原有HTTP结构边界。真实库验证使用现有API依赖镜像、当前候选源码及一次性TCP HTTP进程，没有启动正式应用的PG调度或模型生命周期。

| 批次 | 结果与边界 |
| --- | --- |
| 01 | 候选包缺少SQL静态资源，启动失败，未进入业务验证；失败记录保留 |
| 02合成 | 原生ClickHouse与真实TCP HTTP通过：三角色、大小写/IP、分页去重、时间质量、大正文及三类C4查询一致 |
| 02真实 | `some_scoped_query_verified`检查未通过；不能据合成成功宣称真实主机/IP入口通过 |
| 03 | **合成及同批真实数据均通过**；补充无selector的来源/时间浏览，最终状态见固定状态回执（本机留存 `execution-status.json`）；未覆盖的实际角色/类别只记私有coverage，不冒充已验证 |

03候选源码见source manifest（本机留存 `source-manifest-03.json`），配置见实际只读profile（本机留存 `query-actual.json`）、合成profile（本机留存 `query-synthetic-03.json`）及runtime（本机留存 `runtime.json`）。验证程序verify_on_21.py（本机留存 `verify_on_21.py`）在受控环境内核对分页身份和选定完整材料；run_on_21.py（本机留存 `run_on_21.py`）仅回传固定状态。数值、角色/类别分布、对象、查询参数、正文、摘要和错误明细不进入Codex或Git。

21受控目录 `/tmp/socai2-lake-query-3f-20261119-03/` 保存 `private/actual-report.json`、`private/synthetic-report.json` 及runtime日志；目录700、私有文件600。真实只读目标为既有 `lyc_lake_3e_actual_20261119_01`，合成目标为新建 `lyc_lake_3f_synthetic_20261119_03`。01/02历史批次及3e数据均保留。

## 本步出口与后续

3f限定步骤已完成。3a–3f完成的是隔离候选链的“落湖、基础检索、完整材料关联”。正式持续消费和服务发布尚未执行，原信封路径的缓冲/preview限制也没有被本步改写。后续先依据已有私有类型盘点及本批查询覆盖，定稿已有告警的筛选/partial规则与稳定关联，随后再接A/I、必要工具及一条Case流程。主change的3.7/3.10/3.21整体任务、结束审计和统一交付仍保持未完成。
