# 4177 War Room 首屏交接验收

2026-12-12 · [本机入口](http://127.0.0.1:4177/#war-room) · [本步设计](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/4177-war-room-overview.md) · [共享投影合同](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-handover.md)

## 交接结果

[页面生成器](../../processing_audit_war_room.py)从同一冻结导出的 `war_room.handover` 读取进展、分派、涉及的问题和跟进顺序。最新进展与分工单列。正式答复可回查上次原答，同方向仍需读两次正文。下一步回接本题当前回答、处理人、待核、分歧、反证与原有建议。没有下一步时明示缺失。旧投影保留原卡片、筛选和历史，不在页面重新判断。

| 核对项 | 本机结果 |
| --- | --- |
| 规格与代码 | 实施前 `openspec validate complete-socai2-investigation-chain --strict --no-interactive` 通过。本次页面与新增测试 Ruff 通过 |
| [新增页面测试](../../test_processing_audit_war_room_handover.py) | 7 项通过。覆盖同批多题、仅分派与空区间、暂停原答、跨区间逐次方向对比、跟进次序和原文转义、入案未涉及题、旧版兼容 |
| 直接回归 | 连同原入口、导入、更新、记忆、确认、批次和来源测试共 61 项通过，无跳过 |
| 保存与读回 | 复用既有冻结导出，先核对现有站点与索引，随后用 [update_processing_audit.update](../../update_processing_audit.py) 生成新详情。同一登记仅详情地址改变，其他登记、退役清单和原有附属文件保持。索引和新旧详情经本机 HTTP 读回，内容指纹核对通过 |
| 首屏浏览器检查（本机留存 `browser.cjs`） | Chrome 桌面及窄屏通过。核对两栏及单栏、展开余项、进展和分派分列、实际点击原变化、题目、返回、正式答复、依据、案件流程与采用详情。另打开更新前的静态详情，确认仍能进入原题 |
| 原入口检查（本机留存 `../4177-war-room-navigation-20261212-01/browser.cjs`） | 两种屏宽通过。覆盖首页与旧直链、四项筛选、无记录、原件、确认来源、历史批次与单独打开 |

第一次实点对折叠目标的检查早于浏览器完成定位。复验同时等待目标地址、可见位置和祖先折叠项展开。最终两组检查均在更新后的站点上通过。

## 本机复验

在仓库根目录使用本机项目 Python、Chrome 和已可解析的 `playwright-core`。第一条命令末尾的路径指向更新前留在本机的索引，只用于核验旧链接。浏览器只读访问回环站点，输出仅含检查项及通过状态。

```sh
node docs/operations/evidence/4177-war-room-handover-20261212-01/browser.cjs \
  http://127.0.0.1:4177/ .local/validation/4177-war-room-handover-20261212-01/live-before.html
node docs/operations/evidence/4177-war-room-navigation-20261212-01/browser.cjs http://127.0.0.1:4177/
```

本步限 4177 同一份导出的查阅。未补案级影响、采用或执行事实，未重写历史详情、连接数据库、调用模型、发起处置或发布至其他环境。服务验证由主会话另记，本页不替代全变更结束审计。
