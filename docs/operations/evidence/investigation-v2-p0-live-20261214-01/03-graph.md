# 03 · 调查历史里的重复 IP

2026-12-14，本机 SpiritHub 源码已落位。案件内「调查历史 → 调查关系图」的只读画布按同一来源范围合并显示重复 IP。可查各次出现和关系，随时切回原图。没有改变原工件、告警、保存布局、API、数据库、模型或权限。[本步设计](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/investigation-graph.md#调查历史中的重复-ip)

## 入口与边界

- `CaseInvestigationHistory → RunWorkspace → RunGraph → RelationGraph` 为案件内嵌的双行矩形画布。旧 `CaseEvidence → CaseInvestigations` 选择本案原轮时也读同一组件。只有案件调查的内嵌图启用。独立调查的圆形图、案件底图 `/attack`、告警和事件、探索图、War Room 题答依据及 4177 均沿用原行为。
- C5 [按记录保留两端](../../../../services/api/app/socai2/baseline_graph_projection.py#L141)。先按原条件筛选，在单张图内依 IP 类型、规范化地址、观察引用工件、材料成员或查询观察的来源类别及已有网络范围分组。工件的原行号和字段路径仍分别保存。跨工件、不同来源角色、显式网络范围不同、地址不明确、来源缺失或冲突、已有对象键的节点保留原状。未记录独立网络标识时只在同一引用工件与来源类别内归视图组。无法据此确认同一设备、同一活动或攻击路径。
- 连线区分起终点、关系种类、强度、观察来源和限制。重复项按原节点个数和原关系条数计数，不能当成告警、资产、连接或独立证据数。选中一项后可在右栏展开各原项、告警链接及字段引用。切换原图清空选择。没有新增业务请求或回写操作。

## 合成结构的直接核对

| 核对项 | 结果 |
| --- | --- |
| 同一材料内的重复端点 | 12 个原节点、6 条原关系折为 2 个显示节点、5 条线。两组分别保留 7 和 5 个节点，原方向相同的 2 条观察关系共用一条线。另有反向、其他关系种类、不同强度和自环各 1 条，5 条均能单独点击。 |
| 查来源与恢复 | 核过 7 项节点目录及末项的告警入口，2 条重复关系分别展开后各有 2 个字段引用和原告警链接。按强度筛选后剩 1 条线，取消筛选后恢复。切回原图读到 12 个节点、6 条关系，再次分组为 2 个节点、5 条线。组件核过输入不变，图工件只读一次。 |
| 查询来源与边界 | 同一查询工件下不同记录位置的两条同向关系可合并显示，两条引用仍按原记录保留。改为不同引用角色后保持两条线。另核不同工件、材料与查询隔离、命名空间、对象键、非 IP、无效地址、等价 IPv6、缺失引用以及独立页和普通共享组件不折叠。 |

## 验证和交接

1. 同一 change 实施前运行 `openspec validate complete-socai2-investigation-chain --strict --no-interactive` 通过。候选在隔离副本以 Node 24、npm 11 和产品已有依赖验证。首次新增用例把折叠区误选作画布，改为精确定位命名画布后通过。浏览器脚本的坐标序列化和下拉框定位也分别修正后复验。
2. 独立 Vite 构建用合成图和工件读取替身，在无头 Chrome 以 1480 和 390 两种宽度核过 31 项，包括显示数量、图形范围、宽屏逐线点击、两种详情、切换及筛选。页面只接隔离的本地资源。未登录在用站点，未读现场案件或原件内容。没有核验真实业务数据中的重复比例或点击原件后的服务返回。
3. 写入前核工作树、原始指纹、候选指纹及 02 文件交集，6 个文件落位后逐项读回匹配。用落位后重新复制的源码执行 `npm run typecheck` 及 `npm test -- src/features/investigations/RunGraph.test.tsx src/features/investigations/RunReading.test.tsx src/features/soc-workbench/RelationGraph.test.tsx src/features/soc-workbench/ReadViews.test.tsx`，类型检查通过，4 个文件 21 项均通过。未运行全仓回归。
4. 本机 4188 经核为独立 nginx 静态构建，未挂载该源码，未检测到该工作树开发服务器。此次只落位源码，不变更 4188 或其他服务。02 统一构建时需带上下表全部文件，无需为此调整挂载。未发布至 21，未提交或推送。

SpiritHub 分支 `codex/investigation-v2-war-room`，目录 `web/src/features/`。下表为本步落位时的文件 SHA-256 前 12 位。完整比对清单在本机 `.local/validation/investigation-v2-p0-live-20261214-01/graph/verified-files.json`。

| 路径 | 状态 | 指纹 |
| --- | --- | --- |
| `investigations/RunViews.tsx` | 修改 | `3e5bba732ac4` |
| `soc-workbench/RelationGraph.tsx` | 修改 | `31178a4c3e12` |
| `soc-workbench/RelationGraph.css` | 修改 | `9668ba59ec50` |
| `soc-workbench/runGraphGroups.ts` | 新增 | `22107c832655` |
| `soc-workbench/RunGraphEdges.tsx` | 新增 | `b8f5d64268d4` |
| `investigations/RunGraph.test.tsx` | 新增 | `4805c9124433` |
