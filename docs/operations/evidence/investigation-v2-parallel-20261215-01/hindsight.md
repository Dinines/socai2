# Hindsight 同案方向分歧 · 原生业务直验

[需求](../../../../openspec/changes/complete-socai2-investigation-chain/specs/socai2-investigation-data/spec.md#requirement-原题中的-hindsight-方向分歧须可发现和人工逐项复核) · [发现与逐项复核设计](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/direction-review.md) · [接口约定](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md#本批接口交接)

**结论**　独立 PostgreSQL 中，服务器能够按原题找回需复核的字段，保留未争议依据。显式提交追加一版人工答复。同案另一题、整案当前判断指针、原插件回执保持原样。下一份冻结取材包读到了新的正式答复和分别标记的依据。未提交、取消、漏项、错号或过期均不会生成复核答复。这里的取消指读取后未提交。桌面操作、跨案 HTTP 和正式装载按 02、04、07 各自验收。

**复核生效条件**　在办案件、同案原题及当前版本、最新一次可验证刷新、原题范围和依据仍适用，身份来自服务端。每个争议均须有唯一的人工决定与理由，答案及变化理由必填，未决另需缺口和下一步。服务器在案锁内重建选项、逐项绑定、核实原件与确定性结论的直接观察。只接受显式提交。任何旧选项不重新赋予写入资格，重放只返回原回执。

## 直验范围与步骤

本批 `investigation-v2-parallel-20261215-01` 在未挂载候选中完成。临时库使用 05 已建立的本批隔离实例与 Hindsight 专库。启动前用 05 的 `manage.py check` 核隔离身份，测试进程限制外连为该库，独立租户和新生成材料。测试结束释放本方连接。复核本专库无其他连接，核查连接也已关闭。共享隔离实例交原创建人回收。真实业务案、真实插件、模型、历史检索服务和正式站点未参与。

1. 先对照预览合同的字段、类型、必填、空值、枚举和约束，忽略展示用标题与说明。验证重复决定、额外来源或操作者字段、空答、错误题版类型、未知方向配确定结论、未决缺少下一步或缺口均被拒绝。
2. [合成案生成](../../../../services/api/tests/socai2_direction_fixture.py)沿既有告警、事件、调查替身流程生成原题，写正式正反依据，经原生取材、刷新、回执保存和签收形成分歧。插件替身提供完整字段答复及模拟用量，不代表任何真实生成质量、费用或时延。用内部已知来源入口核实分歧，再从新查询仅凭案号、题号读回。
3. [直接检查](../../../../services/api/tests/test_socai2_war_room_directions_pg.py)向同案追加无来源人工题，验证全案和按题两种读取。无来源题只给稳定原因。查询与错误操作后原状态逐项相等。对本题再次生成独立刷新，原题版不变，旧选项不能用于提交。
4. 新选项中模拟分析员分别保留原方向、采纳建议或明确暂不决定。未争议支持和反证原样保存。原反证改为未知有逐项明确选择及理由，进入后续取材的 `reviewed_unknown`，无法直接替代正反证。核对写后序号、题版、操作者、原答、模型意见、人工选择、答复、变化理由、缺口、下一步。旧版仍按原序号读取。相同键同意图取回原回执，改变理由或换键沿用旧题版被拒。
5. 再次使用原生取材工作流准备新包，核对该包按本题区分 `support`、`counter` 和 `reviewed_unknown`。另对原未争议反证明确提交更正，确认历史复核仍保留当时依据、同键仍重放原回执。对比前后两份插件刷新原件、模型请求及回复工件数量、当前整案判断指针。检验止于取材，未发起下一次真实模型请求。

## 候选与复验

| 目标和候选文件 | SHA-256 前 16 位 | 交接 |
| --- | --- | --- |
| [类型及输入校验](../../../../services/api/app/socai2/investigation_war_room_direction_contracts.py) | `b5209c1107759058` | 与 04 的原生路由和服务端口依赖一致 |
| [发现、重放与办理](../../../../services/api/app/socai2/investigation_war_room_directions.py) | `c58355485f6e80d2` | 使用原有案锁及逐项复核存储 |
| [替身和合成入口](../../../../services/api/tests/socai2_direction_fixture.py) | `c3e4ce9c4cb1bf98` | 测试专用，交 04 独立生成联验案 |
| [原生直验](../../../../services/api/tests/test_socai2_war_room_directions_pg.py) | `3449e689be971b92` | 测试专用，PG 需显式隔离配置 |

本地受控清单位于 `.local/validation/investigation-v2-parallel-20261215-01/hindsight/manifest.json`，四个目标均为新增。回退时与 04 的依赖入口一起恢复原版本。未改数据库结构，无需清理业务记录。网络和组件配置沿原站外测试边界。

初次启动因测试导入路径缺少 `services` 未进入用例，补齐路径后建新独立场景。首次直验中重复以同一目录题建题，原生正确拒绝。改用真正独立的无来源题验证隔离，保留原失败记录。最终使用配置明确指向该隔离库，在候选下运行新合同及 PG 检查，连同原 `direction_review`、`dispute_sources`、`hindsight_service`、`hindsight_projection`、`war_room_actions` 五个定向测试文件共 **94 项通过**。Ruff 和 OpenSpec 严格校验通过。上述验收不涉及人工替真实案件决定方向，未改变真实案件状态。
