# 从案件工作台读回 War Room · 本机联合验收

2026-12-12 · [接口与依赖](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md) · [原生合同增量](../../../integration/case-war-room.openapi.json) · [同案记忆交接](../investigation-handover-20261212-01/README.md) · [4177 独立验收](../4177-war-room-handover-20261212-01/README.md)

在本机浏览器中由案件资料点击 **协作与跟进 → War Room**，核对正式答复、上一版位置、依据字段、待跟进顺序、进展与分派，点击变化定位本题，再刷新案件。浏览器收到的整份 War Room 内容与同案数据库回放结果一致。临时站点、原生进程和隔离数据库均已关闭。

## 真实链路及范围

- 产品来源是 SpiritHub `codex/investigation-v2-war-room`。从本机可用、包含 SOC 工作台和 Python 代理的 `a4a255d0` 建立独立分支，保留其他工作树。socai2 来源为当前 `codex/investigation-v2`。此次未改父项目 server 引用、未提交、未推送或部署至 21。
- 浏览器实际运行 Vite 的 live 模式。平台为 `spirithub.api.main.create_app` 和真实 `SocBridge`。原生为 `investigation_http.main:app`。两层均有独立的本机 HTTP 监听。业务读取直达 PostgreSQL 16，经已登记案内记忆校验后返回，不拦截或替换任一案件请求。
- 复用[上批合成导出](../investigation-war-room-20261212-01/README.md)。用 SpiritHub 自带的 `FakeAuthenticationService` 提供隔离用户、会话和令牌，使用案件读权限、专用身份映射与已配置原生上下文。无关平台仓储没有启用。登录系统、生产身份和现场业务数据未验。无新模型请求、自动调查或处置动作。
- Node.js 24 与 npm 11。本机平台 Python 依赖运行在独立环境，联调使用 Python 3.12.14，未以此声称项目要求的 Python 3.13 环境已验。

## 检查结果

| 层次 | 核对与结果 |
| --- | --- |
| 原生合同 | 新增 `GET /api/v1/socai2/cases/{case_id}/war-room` 和 8 个组件，复用 3 个错误组件。扣除此增量后与改前导出完全一致，保留 78 条旧路径和 228 个旧组件。新增[原生端口测试](../../../../services/api/tests/test_socai2_war_room_http.py) 3 项通过，合计 16 项通过，另有一个既有历史兼容用例失败，详见下文 |
| 原生 HTTP / 服务 / PostgreSQL | 隔离验收（本机留存 `verify.py`）通过 40 项检查，含原交接回查，不与上批统计相加。实际 CaseDetail 另验通过。默认和指定区间经 HTTP 读取，与同案服务类型、字段和值相同。错误位置、反向区间、未知及重复参数被拒绝。整段联调前后原记录内容一致 |
| 平台 | 9 项定向测试通过，涵盖权限、契约、参数、状态与单次转发。真实 HTTP 联调检查（本机留存 `product.py`） 8 项通过，含未登录拒绝、默认和指定区间与案件详情、缺失序号、反向区间、未知和重复参数。平台与原生按不同区间读到对应内容 |
| 产品页 | SpiritHub 的 `CaseWarRoom.test.tsx` 7 项和 Web 类型检查通过。浏览器（本机留存 `product.cjs`）的 17 项检查通过，实际页面保留待跟进及其他问题，按序列出进展与分派，能从变化定位问题、查看原引用路径与下一步。刷新再次走真实链路。检查了 1440 与 960 像素宽度下的内容边界 |
| 4177 | 由专门会话单独实施，从同一导出回放共享投影。61 项直接回归、桌面和窄屏均通过。静态站不参与正式产品 API 链路 |

### 按独立复核意见补验

原有两个产品组件用例通过时，缺少序号仍可能被当成空案，丢失引用可能隐藏待办。先增加 5 个定向用例，改前这 5 个均失败。改后，缺序号、零序号有内容、遗漏待跟进题、进展序号无对应记录、变化引用未知问题时，页面均提示读取不完整，可以重试。重试收到零序号且集合与统计全空后才显示空案。分派和进展索引分别核对，显示顺序继续使用服务端结果。新批 `run.EL5DdTyL` 与 `product.wyd7mjxz` 沿原链复验，分别通过 40、8 和 17 项检查，原记录无变化，资源清理复核通过。此处列同一范围复验结果，不累加计数。

## 保留的既有差异

1. 原生 `test_external_contract_preserves_compatibility_except_approved_list_delta` 改前已经失败。排除新增 GET 与 8 个新增类型后仍在案件列表、任务列表及单任务这三条既有路径与历史基线不一致，组件一致。未更新旧基准。共享合同模块的三个既有未使用导入警告前后一致。
2. SpiritHub 既有全量 OpenAPI 校验有 18 项差异，前后清单一致。发布操作边界用例仍因旧的 `POST /cases/{case_id}/response-links` 未注册失败。页面已有的两个组件合计保留 6 条原有 lint 警告。`backend/tests/soc/test_bridge.py` 有既有的 Ruff 导入排序提示。新入口的定向结果和上述问题分开记录。

## 在 SpiritHub 同步增量合同

在 SpiritHub 根目录设置 `SOCAI2_ROOT` 指向本次 socai2 源码目录。先用第一条命令核对原生 GET 与平台合同、归属。已核对的工作树无需再写。更新原生片段后，去掉 `--check` 执行同步并用第二条命令生成 Web 类型，再次核对。

```sh
PYTHONPATH=backend/src .venv/bin/python -B scripts/sync_socai2_contract.py --war-room "$SOCAI2_ROOT/docs/integration/case-war-room.openapi.json" --check
node web/tools/openapi/node_modules/openapi-typescript/bin/cli.js schemas/platform-api.v1.json -o web/src/shared/api/generated/live.ts
```

平台路由 mypy 与增量核对均通过。以改前内容在临时副本重建三个 JSON 文件，与当前文件相同。重复同步未产生差异。旧固定合同全量同步仅在副本验证，保留此次操作及其依赖和归属。重新生成的 `live.ts` 全文件一致。

## 复核方式

在仓库根目录内，使用上批的本机合成导出、现有镜像与依赖。`PLATFORM` 指向含本轮更改的 SpiritHub 工作树。`CHROME_EXE` 和 `PLAYWRIGHT_LOCATION` 由本机环境提供。脚本只接受本批私有目录中的连接资料，动态绑定回环地址。两个终端分别执行，联调结束或失败后都应按本次生成的批号停止。不得复用已清理批次的运行身份。

```sh
CHECK=docs/operations/evidence/investigation-war-room-http-20261212-01
bash "$CHECK/run.sh" serve
```

等待第一终端的本批就绪标记，另一个终端设置 `BATCH` 为打印出的新目录名（仅 `run.*` 部分），再执行以下命令。结束后回第一终端核对退出和清理。

```sh
CHECK=docs/operations/evidence/investigation-war-room-http-20261212-01
PRIVATE=.local/validation/investigation-war-room-http-20261212-01
trap 'bash "$CHECK/run.sh" stop "$BATCH"' EXIT
PYTHONPATH="$PLATFORM/backend/src:$PLATFORM/backend" \
  "$PLATFORM/.venv/bin/python" -B "$CHECK/product.py" "$PRIVATE/$BATCH/connection.json" "$PLATFORM"
```

启动和停止（本机留存 `run.sh`）限定本批容器、网络和服务进程。首次联调批 `run.Oo5Dthq8` 的 `checks.json` 与清理回执、对应平台批 `product.v16jzwxe` 的 `platform-checks.json` 和 `browser-checks.json` 均只在本机受控目录。前端仅用默认区间，指定区间在两层 API 验证。应用显示证据路径，本轮没有新增跨版本原文展开、编辑分派、案情影响或报告发布。
