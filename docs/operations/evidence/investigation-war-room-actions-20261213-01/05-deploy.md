# 05 · 本机原生调查 HTTP 部署交接

2026-12-13（北京时间）· 07 原任务已终态，原生入口连续检查无在途连接。仅定向更新 `investigation-v2-http`，22:44:35 新容器启动，22:44:42 健康及版本核对通过。切换在暂停指令前完成，随后仅做只读收尾。未动 dispatcher、平台、其他服务或 21。

**实际版本。** 复用原镜像、数据库、受信上下文、回环端口和网络。按[装配方案](../../../../deploy/local-investigation/product/native/README.md#war-room-人工办理)增加已核实的办理人配置和只读挂载。切换前后容器内调查源码与本工作树选定版本逐文件一致。运行中 OpenAPI 与[原 GET](../../../integration/case-war-room.openapi.json)、[三项办理增量](../../../integration/case-war-room-actions.openapi.json)及[人工回应增量](../../../integration/case-war-room-replies.openapi.json)逐项一致，新增两读四写。

**同案只读。** 依[07 交接](../investigation-v2-history-live-20261213-01/07-run.md)定位原案。War Room 与交接快照一致，actions 的记忆序号、题版与分派版相符。可提题目录、受信办理人、原题待确认候选与当前已采用判断的回应目标均已核实。replies 可读，两个新增读口未暴露内部工件或候选来源指针。

**现场边界。** 原生读口具备平台对接条件。实际仅一位可办理人，无法现场验证改派或多人查阅。提问、分派与清空、确认候选、两类人工回应均未现场提交。平台登录、浏览器实点和真实写后读回待协调。隔离验证见[前三项](05-native.md)和[人工回应](05-replies.md)。
