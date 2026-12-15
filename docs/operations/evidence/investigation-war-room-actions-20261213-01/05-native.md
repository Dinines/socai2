# 05 · 原生人工办理接线

2026-12-13 · [本步规格](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/war-room-product.md#在办案件人工提问分派与确认候选) 实施前及本步复核时严格校验通过。原生接线与离线装配检查通过。**尚未加载常驻服务，未访问或写入本批业务，未做真实库及浏览器验收。**

## 接线

- 04、02 采用 [字段和错误合同](05-contract.md) 与 [原生 OpenAPI 增量](../../../integration/case-war-room-actions.openapi.json)。保留原 War Room GET，新增操作能力 GET 和三条 POST。身份来自服务上下文，平台负责核实登录和调查映射。
- [用例入口](../../../../services/api/app/socai2/case_service.py) 在同一事务使用 [选项解析](../../../../services/api/app/socai2/investigation_war_room_options.py) 与 [记忆写入接线](../../../../services/api/app/socai2/investigation_war_room_actions.py)。选用同案当前范围内最新已冻结的运行中或已完成基线目录，排除程序覆盖项和该来源已登记题。候选定位只取同案单包或分包审查的题号、版本及来源元数据，预览与提交分别复核原候选。提交锁案并沿用既有命令、回执和记忆序号，无表变更、模型调用或告警字段调整。
- [办理范围](../../../../services/api/app/socai2/investigation_assignees.py) 优先沿用既有人员投影。另核实名单外本机操作者的专用映射，提交重验。平台及页面只消费 actions.assignees。原 /people 不变。

## 验证

| 范围 | 状态 |
| --- | --- |
| [新增定向测试](../../../../services/api/tests/test_socai2_war_room_actions.py) | 6 项通过。覆盖原生 ASGI、目录提问、分派改派清空、原题候选保留与确认、按号读回、同键、越案错题、版本、缺核、受控映射与分包定位 |
| 同步核对既有 GET、War Room、单包分包、原始确认及分层 | 连同上述测试共 47 项通过。使用隔离存储、候选来源替身与实际核心命令，未运行真实服务 |
| 原生 HTTP 全量合同 | 在离线进程移除本步四条路由生成对照，再叠加交接片段，与实际完整 OpenAPI 逐项相等。旧 GET 合同测试通过 |
| 既有历史基线测试 | `test_external_contract_preserves_compatibility_except_approved_list_delta` 仍失败。隔离移除本步路由及本步对照增量后仍有原三处差异，涉及案件列表 metric 和人工任务创建、修改描述。保留原差异，未放宽旧断言 |
| 静态与配置 | 新文件 Ruff、跟踪文件差异空白检查均通过。共用 contracts.py 还有既有三处 F401。私密映射、权限、忽略规则、原生写配置存在性、Compose 离线合并差异通过 |

## 交接

[本机装配步骤](../../../../deploy/local-investigation/product/native/README.md#war-room-人工办理) 已备。复用原站 `native-compose.env`，叠加本批私密 `05-native.env` 与 [war-room.compose.yaml](../../../../deploy/local-investigation/product/native/war-room.compose.yaml)。仅增加原生调查 HTTP 的 `SOCAI2_WAR_ROOM_ASSIGNEE_PROFILE_FILE` 和一份只读文件。原服务只重启无法加入挂载。等待 00 协调后仅更新该容器，再核健康、身份与目录、同案候选和原生合同。真实办理留给 02，若仅一位可办理人，保留改派现场未验。
