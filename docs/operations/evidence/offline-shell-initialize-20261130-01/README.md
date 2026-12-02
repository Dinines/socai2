# 无宿主 Python 的空库初始化：本地验收与交接

本批对应 [U8.1](../../../../openspec/changes/complete-socai2-investigation-chain/site-configuration-20261129.md#u8-空库初始化取消宿主-python-前提2026-11-30)。只修改空库初始化路径；旧 U7 合并工具保持停止，不访问现场，不投 Kafka 消息、不建 Case、不调用模型。

## 使用边界与文件

目标为 Linux x86-64，宿主须已有 Docker 和 Compose，并已按 Python 补充包手册导入 Python 3.11.17。新入口不安装这些前置、不启动基础服务或应用。业务配置及密码仍由本站 `site.json` 和派生文件提供。仅适用本版内置 Compose 管理的新站点空库；外部依赖、未应用配置、已有目标库/湖表/Topic、半完成或已完成初始化不能直接执行。

入口为 `sh "$MEDIA/deployment/initialize.sh" --site "$SITE"`，默认读取同目录 `initialization-runtime.env`；不要求重填密码、Python 版本、SQL 时限或 Topic 默认值。仅本机 context 或明确运行参数不同时复制默认文件并用 `--runtime-config` 指定。

随新介质接线：

- `deployment/initialize.sh`：宿主固定流程，调用 Docker/Compose 及数据库容器内原生客户端。
- `deployment/initialize_files.py`：纯 Python 配置/来源核对、SQL 渲染及读回文件检查，不派生客户端、不挂 socket、不建立连接。
- `deployment/initialization-runtime.env`：可直接沿用的普通默认文件，不含密码。
- `deployment/source/deploy/database/install_reader.py`：提取同一组 SQL 变量，原执行入口继续使用这些变量。
- `deployment/source/services/api/app/db/lake_schema.py`、`lake_columns_v1.json`、`lake_migrations.py`：按打包的固定 Git revision 取得现有湖表/迁移定义；不在安装脚本复制另一版业务表结构。

PG 与湖表 SQL、辅助表来源及应用代码均未改动。原 `initialize.py` 保留兼容；本步未替换原 r2 介质、未形成发布包。完整初始化回执仍使用原开始/完成标记，新增独立阶段回执目录保留输出、错误和退出码；错误即停，不清库或自动重做。

## 已完成的源码与直接检查

实施前 OpenSpec strict 通过。限定 Ruff、`sh -n` 和修改范围 diff 检查通过。对 `initialize-current` 与 `fusion-support` 的原生安装路径做定向调用对照，抽取变量前后的命令、变量及渲染 SQL 完全相同；该项拦截客户端调用，只证明原入口保持，不代表数据库验收。

规划独审指出 POSIX shell 在条件调用函数中会忽略隐式 `set -e`。前置条件已逐项显式返回失败；在本机实际非 Linux shell 和独立临时目录验证，停在 `prerequisites`、退出 2，没有 Docker 调用回执或初始化开始标记。这一检查没有调用 Docker 或数据库。

环境导出已限定为本版 Compose 实际插值字段，保留的额外站点变量不会覆盖宿主 PATH 或选定的 Docker context。

规划对 `media-source-02` 的进一步源码复核发现原 `database-install.toml` 运维合同缺失，以及湖约束/TTL 比较未沿用原 AST 方式。已在开始标记后补同版 profile 的排他保存及原 `load_profile` 读回，数据库、角色、容器和 context 均取本站已核结果；180 秒客户端时限放在随包默认配置中。保留原 profile 时拒绝覆盖。

湖约束/TTL 现由 Python 按原解析规则生成 `EXPLAIN AST` 查询，宿主 ClickHouse 客户端执行并保存 JSONEachRow，Python 只比较 AST 文件。原字符串包含判断已移除。两项文件级定向检查通过：生成 profile 被原安装器读取，坐标升级所需变量齐全且重复保存不覆盖；SQL 显示形式不同但 AST 相同时接受，AST 不同时拒绝。该检查使用受控文件和测试替身，不调用数据库，也不证明 ClickHouse 实际运行结果。

## 本机实跑与实际停点

基线为 `b1e625f52ca8ffc649ebca6d51604dc32bfbd333`，复用原 `20261130t073821731313z-amd64-manual-r2` 的业务及基础镜像。独立介质候选只复制安装材料，并明确叠加本轮源码；不覆盖原 r2，不把候选当完整新发布包。

已发起一轮独立空 Compose 项目的调用，由已具备 Docker 26.1.4 CLI/Compose 2.27.0、没有 Python 的 Linux 测试宿主执行。Python 均使用已交付的纯镜像，容器不包含 Docker CLI 或 socket。调用已结束，原始结果保存在 `.local/offline-image-validation-20261130/u8-shell-initialize-01/`，限定诊断为同目录 `minimal-review.private.json`。负责人在规划会话明确更正选择并允许两边读取本份脱敏报告的阶段、退出码、程序码、异常类型和源码位置；该授权仅用于判断，不授权重跑或继续新步骤。

限定报告确认总退出码为 1，首个失败阶段为 `check-lake-schema`，程序码 `initialization.lake_constraint`、异常类型 `SiteImportError`，源码位置为首版 `initialize_files.py:420`。此前 PG 安装、验证和库读回、四个 Topic 创建/describe、湖表 DDL/迁移、列和布局读取命令均返回 0。这些命令状态不等于最终结构或完整初始化验收通过。

源码核对：该位置将源码约束表达式与 ClickHouse 返回的建表文本做压缩字符串包含比较，未保留原 `verify_schema` 的 AST 等价比较。候选 03 已补正该比较方式，但没有真实复验；仅凭本份限定回执不能排除约束实际不同，也不能宣称误报已确认或整体修复通过。首版 shell 在该失败后退出，不执行后续迁移台账、湖应用账号和最终读回/完成标记。本项目现为半完成初始化，保留库、Topic、开始标记和原回执，不重跑完整入口；后续须明确限定复验安排。

首版实跑候选为该目录的 `media/`；随后的 `media-source-02/` 只补显式前置返回及 Compose 环境键筛选，单独保存清单，未覆盖首版或重复实跑。源码审查和非 Linux 检查不代替 PG、湖表、Topic 的真实保存/读回，也不代表 U8.1 已独立验收完成。本次限定结果读取后停止在诊断和记录，不继续执行；本轮不提交或发布。

`media-source-03/` 在 02 上仅更新 `initialize.sh`、`initialize_files.py`、`initialization-runtime.env`，补上述两项兼容问题；`candidate-source-03.json` 绑定来源与清单。03 未重跑真实初始化，首轮回执及原 r2 均保持。运维 profile 缺口与本次湖约束失败分开记录。

## 规划限定源码复核回执

2026-11-30，未参与实现的「梳理调查服务部署依赖」按 `media-source-03` 核对上述三份文件，与活动源码逐字节一致。两项源码发现闭合：原安装 profile 以排他方式生成，取已核 PG 身份和实际 context，原 `load_profile` 可读；湖约束及 TTL 经宿主客户端 `EXPLAIN AST` 后由纯 Python 比较，失败先于迁移台账与完成标记。

本回执仅为限定源码结论。复核时首轮报告尚待读取，后续已按负责人限定许可定位上述停点；完整空库实跑仍未通过，不把 U8.1 勾为完成，不将候选纳入本次已验 Python v2 包。未新增测试或部署。

## 第二批准备机复验通过

负责人随后授权规划开展 42 清空验证，规划将现场前置限定交给统筹：在准备机用全新独立空项目复验 `media-source-03`，保留首个半完成项目。第二批目录为 `.local/offline-image-validation-20261130/u8-shell-initialize-02/`；其中 `media/` 与已独审候选 03 的清单及相关活动源码逐字节一致，来源记于 `candidate-source.json`。没有改原 r2 或首轮项目。

负责人在规划会话明确回复“已审阅脱敏，允许两边读取这些项”，限本批 `minimal-review.private.json` 的阶段/退出码、固定程序原因码、异常类型/源码位置及通过标记。统筹仅按此范围读回，没有读取原始日志、配置值或密码。

实际总调用及宿主最终阶段均退出 0，正常初始化全部已记录阶段退出 0。PG 原生建库、调查/Fusion/拒收坐标校验与数据库读回、四个 Topic 创建及 describe、ClickHouse 原生 DDL/迁移、约束及 TTL 的实际 `EXPLAIN AST`、迁移台账、应用账号和最终 `finish-readback` 均完成。另以下八项核对全部为 true：

| 核对项 | 直接证据范围 |
| --- | --- |
| `configuration_and_passwords_preserved` | 原站点配置与密码文件前后保持 |
| `pg_auth_reader_writer` | 以 PG 读写两种应用身份实际登录并读回身份/库 |
| `pg_dlq_coordinates` | 原生拒收坐标字段与写入权限核对 |
| `clickhouse_auth_and_grants` | 两种湖应用身份实际认证并读取各自授权 |
| `native_profile_readback` | 新生成运维 profile 可由原安装器加载 |
| `initialized_readback` | 原完成标记及结构读回核对 |
| `repeat_stopped_before_database` | 重复入口在数据库调用前停止 |
| `completed_marker_preserved` | 重复拒绝后原完成标记保持 |

重复调用的 `render-files` 退出 1，程序码 `initialization.already_started`、异常 `SiteImportError`，属于预期拒绝；尚未到 Compose 配置或数据库阶段，不是第二批初始化失败。首轮失败/半完成项目与原 r2 均保留。

本批用无宿主 Python 的 Linux 隔离 shell、Docker CLI 26.1.4、Compose 2.27.0 和纯 Python 3.11.17 镜像实际运行；准备机 daemon 为 Docker 29.4.0，不等于目标机 Docker daemon 实测。所有客户端从宿主调度，Python 容器不含 CLI 或 socket。本步没有访问 1.42/1.43/21、发送业务消息、建 Case 或请求模型。已交规划核同一候选及结束审计；尚未发布、推送或将候选加入正式介质。

### 第二批独立核对与交接

规划在同一授权范围内独立核对报告：正常路径到 `finish-readback` 全部通过，八项核对为 true，重复调用在 `render-files` 按预期拒绝。另逐文件核候选 03 与第二批 `media` 的 80 份候选文件 SHA-256 相同，包含 77 份 `deployment/` 安装文件和三份顶层文件；`SHA256SUMS` 自身摘要为 `473860167aa6058689bbe022d1ecf0ad98bc71d2433faf2b49331db31d4d07f1`。未重测或把结论外推到 42 和业务链。

可交规划复制的安装材料目录为 `.local/offline-image-validation-20261130/u8-shell-initialize-02/media/deployment/`；候选完整 80 份相对路径、逐文件摘要及代码基线见[公开来源清单](source-manifest.json)。目录是固定基线加已核候选覆盖的安装材料，不含新的镜像归档，也不是正式发布包。交接清单首次生成误将总文件数用于安装子目录，断言停止后按上述范围更正；没有修改候选或重跑初始化。U8.1 的准备机实现、必要实际验证及限定独审已完成；后续成包、目标现场及业务验证仍由规划安排。首轮半完成项目和旧介质保持。

## 现场操作单归档（独立材料验证）

`package_images.py` 将 `docs/operations/offline-deployment-steps.md` 加入原 `git archive <revision>` 来源，解包后移到 `deployment/offline-deployment-steps.md`。仍由原 `install_files` 递归枚举和 `SHA256SUMS` 生成/验包规则覆盖；不改变镜像集合或旧包。

直接文件检查通过：在临时 Git 夹具中冻结公开安装来源及操作单，修改夹具工作副本后调用实际 `add_installation`，归档仍为冻结提交的字节，指定目标仅出现一次，原校验清单经 `shasum -c` 通过。本次仅把不相干的 OpenAPI 导出替换为占位文件，没有调用 Docker、构建镜像或运行数据库。结果与源摘要见[操作单归档回执](deployment-document-archive.json)。

检查时操作单尚未进入活动项目 HEAD，临时夹具提交不作为发布基线；正式新包须使用同时包含操作单与接线的已提交 revision。指定提交没有文件时原 `git archive` 报错，不回落到工作树。此前第二批数据库结论只绑定上面的 80 份材料，本次文档增量不混写为该批已验内容；新包及旧 Python v2 均未改动。此材料步骤已交规划单独源码复核。

规划随后完成 U8.2 限定复核：传入 revision 的归档清单、解包后的唯一目标和原校验枚举一致，五项夹具检查通过；操作单摘要 `5a15e0acec4817b1d5a603b7aa0e570c7b1e2920cfe6feac80f60634d571d5b6` 与规划本次交付原件相同。认可本步固定来源文档归档，不把临时夹具或未提交现场组合包当成新 Git revision。U8.2 材料接线、直接验证与限定独审完成，未触发业务或数据库重测。
