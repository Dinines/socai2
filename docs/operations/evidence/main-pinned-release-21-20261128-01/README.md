# 两个固定 main 的 21 分步部署

来源：socai2 `789faaa365e1c291ca49069815cda19fd1320059`；SpiritHub `63688c2883c731cf78e5aff65e9b7b5c918e5556`。本批按负责人明确指令部署六组件，使用已有测试材料执行一笔 Case。完整安排见 [部署阶段计划](../../../../openspec/changes/complete-socai2-investigation-chain/main-pinned-release-21-20261128.md)。

## 已完成的调查 HTTP 步骤

完整包由固定 Git 源码生成，包含核心 app 与 investigation_http 的全部跟踪资源。先做无网络入口与注册合同核对，再沿原运行定义切换；旧容器、配置和镜像保留。统筹以独立清单读取实际新容器，核对镜像、包路径下全部文件、运行状态、readyz 以及 Q34/Q35/Case POST 注册均通过。

另外复用原已测试 Case，只读取得原任务对应的 Run，并核 Q34 目录、Q35 精确定位的 Case/Run 身份一致。该步没有提交任务或调用模型。

负责人已审阅脱敏并授权读取本批限定快照：`deployment-preflight-review-01/minimum.private.json` 与 `deployment-prerequisites-review-02/03/04/minimum.private.json`。原始读取、实际身份与配置均保存在 `.local/validation/main-pinned-release-21-20261128-01/`，不纳入此报告。

## 第 04 份获准快照中的未完成范围

核心/Fusion、LLM 代理与平台仍按本批准备和实际部署门分别推进。第 04 份获准快照确认 Fusion 候选依赖修复完成，最终源码、导入、约束、配置保持及显式加载检查通过。dispatcher 的源码、导入、约束和 profile 加载通过，配置保持检查未通过，这是当前核心切换阻断；不得跳过。受管代理已唯一定位且配置被捕获，但不位于当前调查调用路径；实际路由保持，不能为匹配而改写。

平台第 04 份快照确认旧新 0061 的升级定义、既有列及原生后续迁移链一致；直接按旧 revision 升级仍不兼容，须沿已审方案备份并规范化已实施编号。该快照中完整 API 候选的默认用户读取和 21 镜像证明仍未齐；后续准备回执只在本地程序内作为切换条件，不据源码文件或候选构建存在而声称正式运行通过。平台网页候选及原 Compose 的数据库、挂载、端口和公开 Origin 保持检查在该快照通过。

本批新 Case 尚未提交，8181 尚未切到新制品。不能据 HTTP 阶段通过宣称六组件或完整业务已通过；历史失败与模型质量未验边界保留。

## 配置校验修正与后续回执

源码审计确认递归盘点会将 `dispatch.lock_file` 也收入配置。它由执行器创建并持有排他锁，属于进程状态；本批有效配置选择按该明确角色分开，其他采集配置及指纹不变。单项复验要求旧失败差异集合严格等于该状态文件集合，并在原候选 image ID 上无网络、只读复验全部真实配置。未重建镜像，其他既有有效证明复用，新 D3 定义及状态绑定各自摘要，旧失败工件不覆盖。

统筹顺序执行入口经另一会话定点源码复核：显式候选证明与 D3 计划绑定，每组件固定执行源码和输入；仅在确认旧实例停止后尝试恢复当前组件，恢复时撤销本次对应绑定，保留其他组件。此项为源码审查，未开展竞态或恢复矩阵测试。

本次配置复验、逐组件入口、核心独立读回及原/候选当前状态均保存到私密批次，合并报告为 `deployment-step-review-05/minimum.private.json`。本份已获准限定读取，实际结论见下一段；不以入口执行完成追认部署完成。

第 05 份回执随后已获负责人确认限定读取。实际结果：配置差异完全由误收的进程锁解释，其他配置及其指纹保持，新定义通过；gateway 读回通过。Fusion 候选已创建且停止，但创建后核验在 `Labels` 比较失败；报告中的其他 Config 差异字段和 HostConfig 差异字段为空。旧 Fusion 和 dispatcher 仍运行、未重启，原镜像未变。dispatcher 没有执行切换，整组独立核验未通过，不能当作线上部署完成。平台 D1 的完整候选镜像、静态制品、原配置与迁移接续证明均已通过。

续接只修部署校验的 Docker 标签继承语义，严格核镜像标签叠加显式容器标签后的完整结果。新只读 verify 必须核原 create 保存的同一候选身份及停止状态，才允许跳过已执行的 create 接续后续动作。旧失败记录保持，新的独立读回另建目录，通过最新指针与摘要对接平台；不重建或重启已通过组件来满足记录形式。

负责人随后要求继续，统筹已执行平台首步的本机顺序检查，记录于 `coordinator-platform-sequence-01/`：仅当核心独立读回的实际 `verified` 为真且没有原因码时，才调用已源审的 `normalize` 入口；入口自身再次校验完整上游与平台候选证明。此处仅记录已执行的控制流程，不公开未获准的运行值。后续应先核本批已有回执，不能重新发起未知结果的规范化操作。

## 后续执行与单笔 Case 入口独审

第 05 份确认后，统筹执行 Fusion 同一候选续接 `coordinator-fusion-switch-04/`、dispatcher `coordinator-dispatcher-switch-04/`、核心独立读回 `coordinator-core-readback-02/`，再顺序调用平台 normalize/migration/api/web 条件入口、平台独立读回和 8181 切换条件入口。每个后项都核前项实际回执；此处仅记录控制流程，不能据本机命令返回推断服务切换通过。新增结果汇总为 `deployment-step-review-06/minimum.private.json`，负责人已审阅脱敏并允许统筹及对应执行会话读取限定字段。

独立 HTTP 验收会话随后完成 `prepare_single_case_execution.py` 的定向源码审查：四组实际就绪证明固定；dispatcher 与本批计划、共享绑定和核心实读身份/配置核等；正式平台 access 对应成功 web 回执，且实例与平台独立实读核等；所用来源保持同一捕获字节并在释放前复核。受审源码 SHA256 为 `ea1218ba93d557289740e6ea735e2bab9b59556969ca58de20ba69bc072d02ac`。冻结 sender/common 未变，单次业务 POST、独占 send-intent、无重试及私密输出保护保持。没有新增竞态或恢复矩阵测试。

该条件入口随后调用一次，回执另存 `coordinator-case-release-01/`，晚于报告 06 快照；尚未读取其运行结果，不声称已经受理或执行 Case。续接先查本目录以及 `case-d5/single-case-task-01/` 的 send-intent、follow/terminal 绑定；未知只按原 operation key 只读核对，不再次运行 sender。该次执行时 D3–D6 尚未勾选；随后报告 06 确认 D3 通过，D4–D6 仍未完成。两个固定部署提交和已保留失败记录未改变。

第 06 份实际核验确认：Fusion 原候选续接及 dispatcher 切换完成，唯一执行器成立，核心全源码/配置/运行状态及 gateway 独立核验通过；平台编号规范化、原生迁移和 API 切换 completed。Web 为 `PLATFORM_SWITCH_READINESS_TIMED_OUT`，整组平台独立核验因尚无完成绑定而未通过，8181 前置未满足；该快照无前端切换回执、业务 send-intent 或新任务跟踪绑定。当前只处理 Web 启动/健康原因及必要恢复，不能重放已完成的迁移/API 或创建第二个业务请求。其后本机条件释放/只读跟踪入口的独立目录保留，运行内容未经本次报告覆盖，后续按实际门禁结果核对。

统筹随后完成一次限定 Web 的只读状态/镜像/启动日志采集，保存于 `coordinator-web-diagnostic-01/`；原值不回传。平台会话准备 `platform/web-recovery/restore-web.py` 与已保存原配置的精确恢复计划，统筹独立源审后只调用一次 apply，回执在 `coordinator-web-restore-01/`。恢复只允许原 Compose project/service 的旧 Web 镜像与原配置，使用 `--no-deps --no-build --pull never web`；实际候选已健康则前置停止，候选失败或 Web 缺失可恢复，API 身份必须前后保持；不回退数据库迁移或其他服务。

负责人已审阅脱敏并授权读取合并的 `deployment-web-review-07/minimum.private.json`。诊断确认正式位置唯一 Web 加载候选镜像，但已退出；Nginx 为声明的 1.27.5，原因分类是 `NGINX_PERMISSION_DENIED`、`NGINX_CONFIGURATION_EMERGENCY`。恢复结果为 completed，原 API 绑定保持。此后不重放恢复入口，候选 runtime 版本不足的推测排除。下一步只检查包内公共文件/目录权限并修正打包；本份报告不能确定具体拒绝路径或证明后续候选已通过，逐文件元数据及新结果继续私存。

## 部署文档与打包修正的源码审查

负责人要求实际代码修正提交，并同步两边部署文档。调查 HTTP 验收会话只读审查手册第 12 节及对应源码，指出并已复核关闭两项文档问题：默认 processing prepare/upload/build 仅作既有入口参考，完整包须使用本批冻结适配与清单；`docker ps -a` 和失败即停是续接/运维检查要求，旧冻结平台入口尚未实现。其余六组件职责、完整包/配置、公共 Web 文件权限和定向恢复边界通过该次限定源审。没有为文档触发模型、数据库或服务验证。

SpiritHub 持久候选只在 `web/offline.Dockerfile` 的 COPY 后整理公共静态目录/文件与两份公共 Nginx 配置权限，保留 USER 101 和原运行层；三个部署文档入口同步指向当前完整手册、保留旧 C173 适用范围。统筹审查 `platform/web-copy-permissions/prepare-web.py`：须先在本机将原错误对应公共路径与原模式核对，仍用受限原输入构建，原用户配置读取和完整文件 hash 验证结果私存。仅通过源码审查，候选构建或正式切换不能据此标为通过。

提交准备只读核对发现 SpiritHub main 已前进至 `0c130841b3930b412c3ad0a30a595be998928408`，新增助手/扫描修改没有覆盖本次四个父文件或 server。父补丁在基于该提交的普通独立工作树应用，保留远端新增内容；本批运行制品的业务静态来源仍固定 `63688c28`，打包修正以独立提交/recipe 摘要另记，不能把远端新功能顺带记为已部署。

两边部署文档与父四文件补丁随后完成限定独审。父 Dockerfile 仅改明确公共路径，保留原 USER 与内容/路由；历史指南与当前完整手册链接一致。socai2 文档先提交为 `1c53ae5b7`，其他未完成原型、私密材料及父树检出带来的 DIAGNOSTIC-INPUTS 变化均未纳入。

报告 08 已获负责人审阅脱敏并授权统筹/平台读取：`deployment-web-package-review-08/minimum.private.json`。公共权限缺陷已与固定文件及原错误核对，受限原输入保持；本机构建入口止于 `WEB_ORIGINAL_BASE_NOT_IN_LOCAL_CACHE`，独立读回未放行。该处位于构建及 nginx/静态检查之前，所以其余布尔项不能解释为已测试失败，也不能声称修复通过。下一步仅取得同一已绑定基础镜像、核对后使用新目录继续本地候选；不改 recipe 或版本，不重跑任何已完成远端服务步骤。

报告 09 随后获准限定读取。候选 `build-02` 的缓存来源/配置、原层、受限输入保持、原 UID 配置与静态文件读取、完整公共文件 hash 及 recipe 核对全部通过。统筹独立入口核实候选身份、原 UID、架构及对应补丁后，在完整文件读取比较项返回 `WEB_INDEPENDENT_PUBLIC_FILES_MISMATCH`。因此尚未确认独立验收通过，也未发布；原候选不重建。

源码定位到两个读取入口的差别：构建方用绑定候选引用，独立入口用 inspect 返回的 ID；共用读取器在 create 失败时直接返回，旧独立报告没有区分未取得文件与 hash 不一致。补核 `review_web_permissions_03.py` 仅在旧读取非零且没有取得文件摘要时启用已绑定引用，前后核同一镜像身份，再分别记录复制成功和内容匹配；若旧记录是真实内容差异则停止。结果另存 `deployment-web-package-review-10/minimum.private.json`，不重建候选、不改变任何服务。

负责人随后审阅脱敏并授权读取报告 10。实际确认旧复制在 hash 比较前失败、没有取得公共文件摘要；本次复制成功，全部公共文件摘要与冻结制品相等，前后镜像身份保持，独立候选读取通过，原因码为空。报告 09 的构建/权限/原 UID 直接验证继续有效。此时可提交持久修正并续接 Web 定向发布；尚不代表正式 Web、8181 或本批新 Case 已通过。


## 修正提交与正式 8080 续接

2026-11-29 已完成源码提交与远端读回：socai2 main/V1.1 为 `42d04c9f5e92b1ca7ebfaca8a9c56074ec96ee36`，SpiritHub main 为 `d7e2e3d98d268ba6b068906b9dd13dfb27e28416`，父 server 指向该子提交。父修正限定公共文件权限及三个部署文档；主线新增助手/扫描代码保留，本批静态制品不随之换源。调查运行源码、静态制品和打包 recipe 分别保留原来源与新修正绑定。

负责人随后要求“直接发布八零八零”。本批正式 Web 续接和页面验收改为 21 的 8080，沿已绑定 SSH 转发访问；不再执行本机 8181 切换。仅调整本轮部署与页面验收入口，业务源码、既有数据、单笔 operation key 和模型预算不变。该指令和源码交付不等于正式部署已通过；后续实际结果仍单独核验。

统筹已独立审查 Web 续接的导入、原 Compose Web 定义、已通过 API 的独立定义核对、退出状态识别、定向恢复及新回执关联。切换源码 SHA256 为 `f927abb7087731350b8141f4bf46f6ef003945471402fa3bca3fd5d0a6ae227b`，导入源码为 `9c1fd8bcf94acf697b1fc7ada5d1b3eaf9f09c87450bddc65bce9e71e2e2bdb2`。正式端口来自本批配置，浏览器 Origin 与 SSH 传输地址单独核对。原 8181 配置与进程不改，页面配置生成器只从新发布回执取值并独占保存。

随后调用一次 `execute_web_continuation.py`，并调用带实际前置检查的独立读回入口 `review_web_release_11.py`。前置不通过时后项停止，不据命令返回推断切换或页面读取完成。新运行内容合入私密 `deployment-web-release-review-11/minimum.private.json`，已申请限定字段读取，尚待负责人审阅脱敏确认；本轮没有因此提交新 Case。入口调用记录不能代替该报告的实际结论。


负责人要求“验证执行”后，统筹运行 `verify_web_after_switch.py`，直接取同一次已记录切换的远端回执；仅在回执证明成功时独立读取现役 Web/API 的镜像、源码/静态文件、配置和正式 8080 HTTP。回执缺失时入口只收集原切换状态，不调用新切换，也不写入平台访问绑定或业务数据。此步骤不依赖本机共享绑定文件来认定正式主机侧状态，不将正式 Origin 冒充经验证的本机连接地址。

新入口与 OpenSpec 严格校验已完成；运行结果合入私密 `deployment-web-independent-review-12/minimum.private.json`，包含原报告 11。已申请统筹和平台后端读取限定状态、程序码、布尔项及必要源码诊断；尚未获得本份审阅脱敏确认。仅记录核验入口已执行，不据此标记正式服务、浏览器或 Case 通过。


报告 12 随后获负责人审阅脱敏并允许统筹/平台读取限定字段。正式远端切换为 completed，候选导入、Web/API 现役运行状态、镜像、完整源码/静态文件、配置、正式 8080 发布及 health/index/setup 全部独立核验通过。此前本机切换入口返回未完成，原因是发布后本机 SSH 控制连接检查命中 `PLATFORM_TUNNEL_MASTER_UNAVAILABLE`，不是正式 Web 切换失败；API 身份保持。下一步只恢复现有 SSH 转发并沿原 collect 读取该笔成功回执，真实本机访问成立后再接页面与 Case。旧失败不覆盖，不重发部署。

## 本机访问恢复与离线配置交接

报告 13 `deployment-access-review-13/minimum.private.json` 已获负责人审阅脱敏并允许读取限定字段。恢复入口确认既有转发对应正式目标，但在 `SSH_RELAY_CONFIGURED_LOCAL_PORT_IN_USE` 停止；没有重复切换或新增 Case。该报告未区分具体占用端口。负责人报告本机 8080 仍不可访问后，按部署安排将后续恢复限定为既有正式 Web 单端口；由平台后端唯一执行，原监听及历史回执保留，结果另存。不能据调用已发起将本机入口写为通过。

报告 14 随后获准读取。正式目标及转发绑定通过；观测时原 master 未运行、Web 端口未监听、其他已配置端口存在监听，HTTP 未通过。单端口启动停在 `WEB_RELAY_SINGLE_FORWARD_START_UNCONFIRMED`。源码独审确认该码只表示 SSH 子进程正常结束且返回非零，不能用于判定具体网络或认证原因；原调用已声明 `require_escalated`。继续前先对该次已保存的启动日志做本地最小分类，保留原 intent/log，不重复启动或读取模型。

旧启动日志的最小分类报告随后获准读取，确认 `WEB_RELAY_LAUNCH_TARGET_CONNECTION_FAILED`。按已有接入文档转用 Windows SSH 跳板到 21 的既有路径，一次恢复并核对 Web 单端口；程序使用既有 host key，不改全局信任或业务服务。报告 15 `deployment-access-review-15/minimum.private.json` 获准读取后，状态为 completed、主原因码为空：路由/正式端口绑定、跳板已信任主机、跳板到 21 SSH 端口、同一远端发布回执和本机监听、health/index 与发布静态身份全部通过。旧路径明确为 `WEB_JUMP_OLD_RELAY_DIAL_REFUSED`。统筹独审 `restore-web-via-existing-jump.py` 及限定结果，通过本次访问恢复核对；没有因此执行新 Case，也未将旧 collect 的本机访问绑定冒充已更新。独立 SSH 进程未修改原 LaunchAgent，当前会话与重启后恢复边界已补入接入文档。

[离线配置总清单](../../offline-deployment-configuration-20261129.md)及四份附录已完成源码交叉审阅：核心复核模型/Token 约束，HTTP 复核监听、能力和数据库加载，平台复核 Fusion/Kafka 与离线材料，统筹整合修正。静态核对覆盖五份新文档的 182 个本地链接/锚点、Fusion 54 个配置别名及总表 16 项公开策略值，未发现缺失；各模块另按配置类/加载器核其字段覆盖。两边部署入口工作区已同步，文档差异空白检查和 OpenSpec strict 通过。本步骤无服务、数据库或模型调用，不将文档完成写成实际离线验收；完整打包入口的已知差距保留在总清单第 7 节。
