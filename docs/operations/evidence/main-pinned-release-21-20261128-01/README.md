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
