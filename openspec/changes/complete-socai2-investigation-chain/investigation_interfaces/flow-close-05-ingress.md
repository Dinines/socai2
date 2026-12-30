# 修订 05 本机告警接入核验

2026-12-30 · [本机执行范围](flow-close-01-06.md) · 批次 `flow-close-01-06-20261230-01`

- [x] 复用本机产品站 ZooKeeper、Kafka、ClickHouse 和原卷。Kafka 首次启动遇到原 ZooKeeper 注册节点仍占用，待租约失效后启动成功。三项健康检查均通过，未删卷或清空数据。
- [x] 保留旧 Fusion 容器为停止状态。本批沿用其镜像、网络和站点连接，以只读挂载加载工作树 `services/fusion/app`，入口为 `app.main`。使用 `deploy/local-investigation/` 的 `membership.example.json`、`analysis-tasks.json`、`subject-risk.json`。不配置可信归并来源，关闭旧检测、自动提升、UEBA、外部增强及记忆支路。宿主源码改动后须重新核对运行版本。
- [x] 新建本批输入、输出主题和消费组。就绪端点返回 200，实际分配仅含新告警及原始事件两类输入，投递前均为空。未启用独立湖消费，ClickHouse 当前角色可见表中未发现 Kafka 等队列引擎。Redis 连通、ClickHouse 只读查询、PG 写入角色相关权限检查通过。核验范围限新 Fusion 订阅，未清除历史缓存或核销旧消息。
- [x] 首批使用原站租户，仅投递一次独立合成直报告警。按 `source-v1` 使用独立来源和告警标识，无注册连接器时省略可选 `connector_id`。投递前校验结构和身份，投递后核对 Kafka 确认及消费组已提交、告警积压为零，原始事件输入仍为空。原生库只读核对告警、最新材料、归属决定及告警和事件首诊任务关联，设备标识与事件时间均命中预备资产窗口，两项任务已离开受理态。
- 平台已完成检测也走同一告警入口，由 `field_metadata.platform_detection` 选择检测合同，并验证检测证据及租户连接器。此项仅核代码和接线。本次未另发平台告警，未测试湖写入、历史回放、模型正文质量或自动升案。

首批私有材料位于 `ingress/`。启动和配置见 `setup.py`、`admin.py`，预检见 `verify.py`、`volumes.py`、`assignment.log`。一次性投递见 `sample.py`、`attempt`、`ack.log`。只读复核见 `read.py`、`receipt.jsonl`、`finish.py`、`after-assignment.log`。本批已投递，勿重复发送。


## 继续联验

第二、三批分别使用独立的合成材料、对象和事件，各投递一次，私有回执在同级 `ingress2/`、`ingress3/`。第三批验证消费组已提交、无积压、告警与事件首诊完成。原消息不重投。程序到调查、真实模型和页面验收分别见[05 回执](../../../../docs/operations/evidence/flow-close-01-06-20261230-01/README.md)。平台检测路径另在隔离库验证，平台原生发件箱到 Fusion 使用受控传输。
