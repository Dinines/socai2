# U9.1 交互配置与分阶段检查

本记录对应 `complete-socai2-investigation-chain` 的 U9.1。当前是本地未发布候选，不表示阶段验收通过；没有提交、推送、接入现场或修改原 r2/Python v2 介质。服务清理和测试数据清理尚未进入实施。

## 实现与入口

```sh
sh deployment/configure-site.sh --site /absolute/site
sh deployment/check-site.sh --site /absolute/site --stage configured
```

两个入口共同接受 `--runtime-config <文件>`，默认沿用随包 `initialization-runtime.env`。宿主必须已有 Linux x86-64、Docker/Compose 和已加载的纯 Python 3.11.17 镜像。Python 容器无网络、无 Docker CLI/socket，只生成及核对文件；宿主调度 Compose 和同版应用的原生客户端。

常用新装路径只问一次是否自定义整组站点/存储/Kafka，不自定义就采用同版角色和分别生成的密码。按上游 URL/真实模型/认证、网关别名、同模型 tokenizer/窗口、任务/HTTP 和可选预算依次填写。已有站点保留密码和未修改配置。外部已有库需要应用及 UEBA 迁移身份，不要求交出未使用的 PG 超级管理员或 CH 管理员凭据。

`configured` 自动检查当前可测依赖，未起的内置服务标为 pending。`storage` 要求存储读回，`model` 要求上游/网关/tokenizer，`services` 合并前两类并追加 HTTP/4177 健康。它们不发送生成请求，不投递业务消息，不启动消费者；不把 pending 当作已经核验。

## 已完成的源码与文件检查

- `test_site_wizard.py` 三项：新装与非默认别名到实际策略、已有站点零变更及密码保持；必填密码/浮点数/已登记别名；同名资源与本站来源。卷判断包含较长的其他项目名前缀不误拒绝。
- 原 `test_site_update.py` 六项在模型策略同步后通过，复用原生成/更新及保留行为。
- 三个 shell 文件的逐文件 `sh -n`、受影响 Python 的 Ruff、现有 change 的 OpenSpec strict 通过。
- [固定来源归档核对](installation-source-archive.json)：临时 Git 仓库固定一个 revision，再改变夹具工作树，实际调用 `add_installation`，核七个新增入口及指南仍取固定字节，路径唯一并进入原安装文件校验枚举。Docker/OpenAPI 导出仅用固定返回替身，未调用 Docker、服务或网络。这不是正式发布提交或镜像验证。
- 规划要求唯一指南后，打包目标改为 `deployment/README.md`；不再同时复制旧 standalone README 或交付第二份操作单。U8.2 旧目标路径的回执保持历史原样。

首次归档检查脚本误用了不存在的 `sha` 辅助函数，未进入摘要断言；改为现有 `sha256` 后核对通过。这是临时核验脚本错误，非产品入口失败。随后因指南目标变更，定向核验新路径和唯一性；没有重复业务测试。

## 外部账号的交互填报与文件读回（2026-12-01）

在准备机将冻结候选的 `media/` 只读挂载为 `/media`，用同版 Linux amd64 Python 3.11.17 镜像经标准输入调用 `site_wizard.py --site <新路径> --candidate <候选路径>`。镜像关闭网络，临时配置只写容器的 tmpfs。当前工作树的两个 shell 入口、共用 shell、交互/探针/归属与配置模块、Compose、站点模板及运行默认共 12 个文件与 source-03 对应原件逐字相同。

| 输入 | 实际结果 |
| --- | --- |
| 选择外部 PG，首个必填的读角色密码按回车，再结束输入 | 同一必填问题再次出现，程序以 2 退出，目标路径与候选均未产生 |
| 外部 PG、ClickHouse、Redis、SASL Kafka、需认证的生成服务和外部网关 | PG 读密码及网关 key 首次留空均重问，补齐后成功生成候选。PG 四个应用/迁移角色、ClickHouse 两个角色、两条 Redis URL、Fusion/UEBA 的 Kafka 认证，以及上游和网关各自的 key 在调用方配置中一致。无需输入内置 PG / ClickHouse 管理员密码 |
| 核候选和主配置 | 调查别名与策略一致，数据库凭据及两份 ClickHouse 导出为 0600。主配置重新渲染的各文件与实际生成文件一致，检查脚本退出 0 |

输入域名均为保留的 `.invalid` 域名，凭据在进程内临时生成。该检查止于交互输入、取消和候选文件读回。宿主归属检查、应用登录、实际 Kafka 和模型探针仍按各自批次记录。

准备机保留了本次驱动 `.local/offline-image-validation-20261201/u9-external-wizard-input-01/external-input-check.py`，SHA-256 为 `ec021272d126e95f46c9e4883235f7ff35b9b097370cb7dba646c8899891a041`。复现时在主项目根目录执行下列命令。

```bash
media="$PWD/.local/offline-image-validation-20261201/u9-mixed-storage-01/media"
driver="$PWD/.local/offline-image-validation-20261201/u9-external-wizard-input-01/external-input-check.py"
docker run --rm --pull never --network none --read-only --platform linux/amd64 \
  --user "$(id -u):$(id -g)" --tmpfs /tmp:rw,nosuid,nodev \
  --mount "type=bind,src=$media,dst=/media,readonly" \
  --mount "type=bind,src=$driver,dst=/check.py,readonly" \
  socai2-offline/python:3.11.17-amd64 python -B /check.py
```

## 实际调用及候选边界

负责人确认两份最小回执已脱敏后，规划与统筹分别核对了首轮交互，结论一致。准备机的无宿主 Python 测试以 `complete`、退出码 `0` 结束，9 项核对均通过。原件保留在 `.local/offline-image-validation-20261130/u9-interactive-config-01/`。

| 场景 | 回执和冻结测试脚本共同确认的结果 |
| --- | --- |
| 首次配置 | 站点保存并读回。策略、模拟上游模型列表和 tokenizer 通过。8 个尚未就绪的内置检查项标为 `pending`。宿主遗留的 Compose 参数没有覆盖本站设置，检查期间没有启动业务容器或发起生成请求 |
| 模拟上游故障 | `provider` 按预期退出 `1`，检查在 tokenizer 之前停止，各探针按预期仅请求一次，已保存的配置保持一致 |

本批验证的是首轮候选的 `configured` 流程，上游使用本机 HTTP 替身。混合 Kafka 在独立第三批完成单组件验收。现存四个 Topic 的分区检查通过，缺失 Topic 按预期拒绝，检查前后 Topic 集合保持一致。[第三批命令与结果](../offline-mixed-storage-check-20261201-01/README.md#第三批复验)

该次调用之后，按规划源码意见修正精确卷名匹配、来源检查仅保存容器 ID/标签/挂载/状态、Compose 临时展开文件检查后删除，并统一指南目标。`u9-interactive-config-source-02` 源码清单将这些差异与首批实跑候选分开绑定；没有重跑本批或覆盖原回执。

## source-02 限定独审

部署规划会话于 2026-11-30 独立核对 `.local/offline-image-validation-20261130/u9-interactive-config-source-02/`：91 份文件逐一与清单及归档相符，覆盖七个新增入口、Compose、原配置解析/生成/更新模块、初始化来源及直接检查。固定 revision 的单一指南落点成立，混合部署在读回前受全站标记阻断的源码结论一致。

- 基线：`b1e625f52ca8ffc649ebca6d51604dc32bfbd333`。
- `manifest.json` SHA-256：`fea692f8bad402bee571ce5f9d7d2bf2038b89171f9d73404ab1bb306322b25a`。
- `candidate-source.tar` SHA-256：`fc33c97b48116f4f804cd39ba93f400b2a5b307b3ccccb0aba7b3db63eff0e04`。

这份独审只确认上述固定源码候选、清单和边界。第一批实际执行结果见本页“实际调用及候选边界”，整体 U9.1 仍待验收。源归档保持不变，本节是随后补记的复核回执；U9.1 仍未勾选，清理未启动，没有为登记回执重测。

## 已知阻断：混合部署检查

`site_update.py` 的 `require_bundled_initialization` 只允许 PG、ClickHouse、Kafka 全部内置；`check-site.sh` 对已启动的内置依赖仍要求全站 `receipts/initialized.json`。混合部署无法通过全内置初始化取得该标记，因此即使实际内置组件已经由操作员按合同准备，storage/services 也会在客户端读回前返回未初始化。

这是规划与统筹共同核到的 source-02 源码条件。首轮交互回执的预期失败出现在上游模型探针。11-30 按要求登记并停止修正和重跑。全内置 U8 的既有实测与纯外部路径分别保留，不替代混合部署验收。

12-01 负责人经规划明确要求继续本阻断的修正与准备机定向验证。新代码只改变检查计划的标记要求，并新增半完成初始化拒绝；原宿主循环、客户端探针和初始化入口不变。文件级定向检查通过；实际单组件结果与 source-02 分批记录，未据此核销整体 U9.1 或启动清理。续接设计见 [U9.1 混合存储单步](../../../../openspec/changes/complete-socai2-investigation-chain/site-configuration-20261129.md#u91-混合存储单步续接2026-12-01)。
