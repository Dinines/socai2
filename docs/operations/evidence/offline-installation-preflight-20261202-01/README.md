# 同版离线安装的准备机预检（2026-12-02）

**第 2 节的输入分支已修订。** 首次预检在配置生成前发现了输入来源不一致。修订后，文件模式全程使用同一份现场工作副本，交互模式直接进入向导，两者均从保存的站点核对项目和端口。

## 已核材料

| 检查 | 操作与结果 |
| --- | --- |
| 固定来源 | 主项目执行 `git rev-parse HEAD refs/heads/main refs/remotes/origin/main`，三个本地引用均为 `b1e625f52ca8ffc649ebca6d51604dc32bfbd333`。新版配置入口和指南仍在工作树。最近的[128 份公开源码清单](../offline-mixed-components-20261202-01/source.sha256)摘要为 `3a4b42a03fc93639fbedfbb8c2e77310ef6298d758af7a1152e951e83a543479`，该清单用于源码复核。 |
| x86-64 服务介质 | 在准备机检查 `.local/offline-images-socai2/` 中 `20261130t073821731313z-amd64-manual-r2`、`20261130-amd64-shell-01` 两个目录。两者都有 `images.tar`、`manifest.json`、`SHA256SUMS`、`litellm-offline.env` 和 `deployment/README.md`。两者沿用相同的 11 个镜像，本次检查文件存在性，原镜像核验见[已交付介质记录](../offline-42-empty-site-20261130-01/README.md)。 |
| 离线 Python | 对准备机上 `socai2-python-3.11.17-linux-amd64-offline-v2.tar` 读取完整字节并计算 SHA-256，结果与指南中的 `4528389ad17b746dbdceafd68a87ed73240ecf34a2f1bb8887c36aa92b59a6d6` 相同。可继续单独交付这份运行时。宿主提供 Docker 和 Compose。 |

已核的必需来源包括初始化 SQL、ClickHouse 结构及迁移、配置脚本、运行策略和 Compose 覆盖文件。打包器有 12 个核心安装文件和 1 个拒收表 SQL 直接取自身目录，其余安装来源按指定 Git revision 归档。后续从同一固定提交的干净检出运行打包器，并用该提交构建应用镜像，才能将两类来源绑定到同版。知识和图的客户端由业务镜像提供。本轮未发现需要新增的打包源码。[固定来源核对](../../../../openspec/changes/complete-socai2-investigation-chain/site-configuration-20261129.md#u91-同版整体验收前来源核对2026-12-02只读)

## 第 2 节首次预检的停点

逐行对照指南中的 `SITE_INPUT_FILE`、`INPUT`、`configure-site.sh` 和密码读回命令（[第 2 节](../../offline-deployment-steps.md#2-导入介质并生成整套配置)）。

- **交互填写。** 修订前要求先复制并编辑 `$INPUT`，用它检查项目、端口及 PG 密码。PG 密码为空时会在进入向导前退出。若向导中选了另一组参数，末尾密码核对仍读取原 `$INPUT`。仅替换生成命令无法完成一次纯交互安装。
- **文件传参。** 前面的编辑和预检使用 `$OPS/site-input.json`，两种入口表中的文件命令却传 `$SITE_INPUT_FILE`。修改过现场副本时，安装器收到的值可能不同于预检和最终比对使用的值。
- **修正后应达到的效果。** 在输入前选一种方式。文件模式从预检到生成和读回共用一份受控输入；交互模式不要求预填 JSON，保存后按本站 `site.json`、派生文件和应用身份核对结果。项目归属检查及启动前端口核对须使用本次实际选择。这里记录的是手册的执行顺序，尚未观察到新版产品在现场失败。

## 修订及本次验收范围

第 2 节的补丁通过应用检查、两个 Bash 操作块的语法检查及六段内嵌 Python 的解析检查。交互安装按同包向导采集参数；文件安装把预填 JSON 复制为 `0600` 工作副本，预检、实际配置和密码读回均使用该副本。两种方式统一读回保存后的项目、端口和角色连接。指南 SHA-256 为 `e054f4c775af13efb26113eaad17ee88ea216185b27f237884dc5539d6825b44`。[输入及命令](../../offline-deployment-steps.md#2-导入介质并生成整套配置)

本次选择 **1.42 上另建全自建空站、文件方式首次安装**。准备机从包含新指南和应用变更的固定提交运行打包器和 `--verify`。核包后在 1.42 使用独立项目、目录、端口、卷、网络和消费组；现场准备两个既有站点的配置、资源和 Kafka 位点只读对照。按同包手册依次生成新站配置、启动依赖、原生初始化、核存储和 Kafka、启动 LiteLLM、核上游模型清单与 tokenizer、核调查侧网关别名，再启应用并通过 HTTP 和 4177 验空态。逐步留存命令、参数文件与结果，首个新问题即停。业务消息、模型生成、Case 调查与数据清理均需各自的验收安排。历史现场记录见[独立空站](../offline-42-empty-site-20261130-01/README.md)和[原站保留核对](../offline-direct-check-20261201-01/README.md)。

## 本次离线包

准备机从测试提交 `e983fd96e28920bbd99d6d6818066b16df16aef8` 的干净目录运行同版打包器。实际命令和结果如下。[固定来源记录](../offline-42-candidate-20261202-01/README.md)

| 顺序 | 命令与参数 | 结果 |
| --- | --- | --- |
| 1 | 核 `git rev-parse HEAD`、`git status --porcelain`、`deployment` 指南来源文件摘要 | Git 目录干净，提交和上节指南摘要一致。 |
| 2 | `python deploy/offline/package_images.py --config deploy/offline/images-socai2.toml --with-infrastructure` | 退出 0，产出 `20261202t050057295187z-amd64`。包括 PostgreSQL、Redis、ClickHouse、ZooKeeper、Kafka、LiteLLM、Fusion、UEBA、调查 HTTP、dispatcher 和 4177。 |
| 3 | `python deploy/offline/package_images.py --verify <本次介质目录>`，对照 `manifest.json` 的来源、架构及包内 `deployment/README.md` | 退出 0。100 个文件校验条目通过，11 个镜像均可导入，平台为 `linux/amd64`。自有镜像对应本次提交，指南与定稿字节相同。 |

`images.tar` 大小为 1,932,622,848 字节，SHA-256 为 `2ec0601f4865621d0c4da461028f3bfadae278eb281d1a22bb35abd67e9fe715`。`SHA256SUMS` 文件自身摘要为 `374e8aec6a572fa53d19da5d430a5475edb4ae2a162aac300a8b791064d1a1c6`。可交付的完整目录在准备机 `.local/offline-images-socai2/20261202t050057295187z-amd64/`，Python v2 tar 在同级目录。

## 1.42 实际执行与停点

**第 2 节的文件配置阶段 `file-configuration` 返回 1，现场已停止。** 本次获准从准备机终端回执读取的字段是步骤名和退出码。这一阶段包括输入副本检查、项目和端口核对、调用分组配置脚本，以及配置保存后的读回。回执没有指出其中哪条命令首先失败。尚不能判断是连通、凭据、配置落盘还是其他具体原因。

| 实际顺序 | 命令及参数 | 结果 |
| --- | --- | --- |
| 1. 传输前预检 | `ssh -T -S none -o ProxyJump=none -o BatchMode=yes … socai2-42`。核 Linux/x86-64、宿主 Docker/Compose、本批目录及新站路径可用、传输空间足够 | 退出 0 |
| 2. 传输 | `rsync -rtp`，依次传本批介质、Python v2 tar、操作脚本到 1.42 的 `$HOME/socai2-field-20261202t050057295187z-amd64/` | 三项均退出 0 |
| 3. 导入并准备输入 | `bash run-42.bash` 在同一个 Bash 进程执行手册。按第 2 节校验介质、导入服务和 Python 镜像，采集两座已有站点的验前记录，再生成权限 `0600` 的本批输入 JSON | 已执行到下一阶段。此结论来自脚本的先后顺序和获准的停点，不包含私密结果值 |
| 4. 填报文件并检查 | 本次选择 `SITE_CONFIG_MODE=file`。操作单以本批 `input/site-input.json` 为来源，准备一份工作副本，使用 `sh "$MEDIA/deployment/configure-site.sh" --site "$SITE" --config "$INPUT"`（随同版运行配置），之后核对保存结果 | 所在阶段 `file-configuration` 返回 1。这条配置命令本身的退出码尚未确认 |
| 5. 建库及部署应用 | 按原顺序应先启动 PostgreSQL、Redis、ClickHouse、ZooKeeper/Kafka，再全量初始化，核存储、LiteLLM 模型元数据、六个应用及 HTTP/4177 空态，最终比较原站配置和位点 | 本次均未进入。没有重新投递告警、执行模型生成、启动 Case 或清理数据 |

指定的新项目为 `socai2-42-accept-20261202-01`；调查 HTTP 与 4177 工作台分别配置为回环端口 `38024` 和 `24177`，Kafka 宿主监听选用 1.42 的 `29092`。存储和 LiteLLM 均选本站自建，1.43 上游地址、对外模型名和 tokenizer 从既有站点受控配置取得。知识和图关闭。测试用 PostgreSQL 共用密码只生成一次作为文件输入，保存在 1.42 本批受控 JSON，五个既有角色由配置器派生；密码、内部模型密钥及配置正文均不入公开材料。现场效果以实际完成的阶段为准。

[本次实际使用的打包、传输和现场操作脚本](field-commands.zip) SHA-256 为 `c413349cc197d767e702e7ad15e4b87bfe030f4d8488b15d5057b94bd2ea6ae8`。准备机终端回执保存在 `/private/tmp/socai2-42-build-receipts.GlKMg7zT/42-deploy.log`。现场 `$HOME/socai2-42-accept-20261202-01/empty-site-operations.path` 指向本次私密操作目录，内有 `commands.log`、`stages.tsv`、`status.tsv`。自动审批拒绝通过 SSH 读取本批私密日志提取更细诊断，原因是缺少对该批原件的限定读取许可。随后只核对了负责人单独批准的准备机回执两项。现场进程没有重跑，保留了首个失败和现有材料。

## 用已交付材料复核文件配置步骤

对照本次命令归档中的 `field/02-site.bash` 和包内指南，预填 JSON 复制、预检、配置器参数和最终密码读回均使用同一份 `$INPUT`。脚本另核对了新项目、组件模式、四个 Topic 和可选功能开关，这些条件与本批公开输入生成器一致。[现场命令归档](field-commands.zip)

已从本次 `images.tar` 的清单定位调查 HTTP 镜像，只读检查其配置和九个文件层。该镜像的工作目录为 `/app`，策略模块位于 `/app/app/socai2/runtime_policy.py`，镜像没有设置 `PYTHONPATH`，已安装的包及 Python 启动文件也没有把 `/app` 加入脚本搜索路径。安装器将模型探针挂到 `/site_probe.py`，用 `python /site_probe.py model-group …` 运行。按文件名启动时，Python 把脚本所在的 `/` 放在搜索路径首位。因此这一入口无法导入 `app.socai2.runtime_policy`；导入发生在请求模型清单和 tokenizer 之前。可由统筹沿用现有 `check-site.sh` 的标准输入运行方式，在同一镜像中用禁网检查验证修正。[安装器](../../../../deploy/offline/standalone/configure-site.sh) · [模型探针](../../../../deploy/offline/standalone/site_probe.py)

工作树已修订七组探针的启动命令。同一份探针经宿主文件重定向供容器内的 `python -` 读取，每组仍收到原四个参数，交互向导可以继续读取操作员回答。启动脚本 SHA-256 为 `adc37b5a75cf916ba9ad0cb4776e9108a7b74a669876c883e68f0754ff60be0b`。三项定向脚本检查已通过；独立复核已核实七处实际调用、输出位置和知识集合待索引的处理。准备机第 02 批禁网验证返回非零，该批详细回执未读取。第 03 批修正验证脚本对缺失模块名称的匹配后，在同版镜像中执行一次旧入口和修订入口的禁网检查，验证命令退出 0。该结果核实 Python 模块导入与进入原生策略校验的路径。上述 1.42 交付包仍是修订前的版本。[修订及准备机验证记录](../offline-probe-entry-20261202-01/README.md)

本项为交付包静态发现。1.42 已获准读取的现场结果仍限于 `file-configuration / 1`；实际首错是否发生在模型探针，仍须以该次子步骤回执核对。此次未进入现场、读取新的私密回执或重跑安装。
