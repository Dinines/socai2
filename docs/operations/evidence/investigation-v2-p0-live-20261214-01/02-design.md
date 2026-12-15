# 02 · 提问与人工任务分工

**本项只做设计，未上线。** 主文档见[提出问题与人工任务怎样配合](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md#提出问题与人工任务怎样配合)，包含两个页面的线框、提问三条路径、默认跟进与改派、人工核实、状态和接口增量。

本机已加载的是[现有目录题、受理与进度、整案修改及核实记录](02-live.md)，自由题与关联人工任务仍待实施。

| 事项 | 本批边界 |
| --- | --- |
| 已有目录登记 | [方向登记](02.md)已做候选验证，仍要求有效目录 |
| 主动发起与进度 | [按题办理](02-investigate.md)独立验证，登记和发起分开 |
| 整案修改与核实记录 | [候选验证](02-review.md)已通过，沿用判断、题目各自的版本和保存合同 |
| 自由题、可选目录、追问、首任跟进、显式关联任务 | 仅本次设计，不计实现或部署。人工任务保留普通任务和同案提问跳转 |

核对入口为 SpiritHub 的 `CaseRoomActions.tsx`、`CaseRoomProgress.tsx`、`CaseRoomReplies.tsx`、`CaseReviewForm.tsx`、`CaseTasks.tsx`、`CaseTaskDrawer.tsx` 以及调查服务 `investigation_war_room_actions.py` 和 `investigation_memory_contracts.py`。只核页面代码与合同结构，未读取现场案件。
