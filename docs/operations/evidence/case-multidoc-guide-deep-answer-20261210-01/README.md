# 硅基流动关系题超时定位与逐句引用核对

沿用上一批四篇知识文档的筛选结果、同一份告警材料和同一条关系题请求。独立批次只发出 1 次真实请求，在 7.762 秒收齐正文。整道关系题标为待核。原答只有一句判断，列出两条支持、零条反证。入选的关系题指引在输入中出现一次，第 1 句没有显式引用它。工作台关系题（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/4dd9d8b24897563b5033ce6dff2b81e2f6c1387d7d60d27fbc305c6a854fb690.html`）

## 上一批为什么在 300 秒结束

上一批调用耗时 300.02 秒，数据库请求与错误工件的采集时间相隔 300.124 秒。生效的单次模型时限为 300 秒。输入预算检查通过，预留 11,757 个 token，模型上下文上限为 65,536。调查服务使用非流式请求，HTTP 客户端在等待响应时抛出 `ReadTimeout`。错误工件里没有 HTTP 状态、供应商请求号或正文，用量未知。网关 Docker 日志驱动为 `none`，路由重试为 0，没有找到可恢复的该次原答或逐请求网关时间线。可以确定本地为何结束等待，上游排队、生成与网络各耗时多少仍未知。[上一批回执](../case-multidoc-guide-retrieval-20261209-01/README.md) · 本次诊断记录（本机留存 `checks.json`）

## 同一请求的实际耗时

在新 Case 和 Run 中复用冻结的告警原件、C2 工具结果以及四篇知识原行，C3 沿用相同的受控关系题回答。向量检索次数为 0。发出前核对了模型、消息、Schema、温度、输出额度、计量所用的请求摘要，以及 16 个来源标识所指的角色、原路径和可见原值。入选指引保留相同的文档身份与内容版本，案件工件分别归属各自的 Run。本次实际请求（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/4dd9d8b24897563b5033ce6dff2b81e2f6c1387d7d60d27fbc305c6a854fb690.html`）

| 调查服务到本机网关的传输事件 | 距本次调用开始 |
| --- | ---: |
| 请求正文发送完毕 | 0.016 秒 |
| 收到 HTTP 200 响应头 | 7.760 秒 |
| 收到首批正文 | 7.761 秒 |
| 收齐正文 | 7.762 秒 |

硅基流动回报输入 1,576、输出 293 个 token，结束原因是 `stop`。原答、普通响应工件及签收中定位的原文片段已比对一致。一次本地读回误取响应封装层，随后直接从已保存的阶段原件完成核验，未再调用模型。硅基流动原答（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/4dd9d8b24897563b5033ce6dff2b81e2f6c1387d7d60d27fbc305c6a854fb690.html`） · 阶段签收（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/4dd9d8b24897563b5033ce6dff2b81e2f6c1387d7d60d27fbc305c6a854fb690.html`）

## 第 1 句实际引用了什么

| 原答位置 | 引用方向 | 实际来源 | 从工作台点回 |
| --- | --- | --- | --- |
| 关系题第 1 句 | 支持 1 | C1 冻结的告警记录，来源角色为告警标签 | 冻结告警记录（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/4dd9d8b24897563b5033ce6dff2b81e2f6c1387d7d60d27fbc305c6a854fb690.html`） |
| 关系题第 1 句 | 支持 2 | C3 前序分析，原路径为 `$.analysis` | C3 前序原文（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/4dd9d8b24897563b5033ce6dff2b81e2f6c1387d7d60d27fbc305c6a854fb690.html`） |

该句的反证列表为空，整条回答保留 3 项待核。沿第二条支持继续查看 C3，被引用的分析有 7 处显式来源，其中一处指向知识查询执行回执。7 处都没有指向入选指引所在的 `$.rows.1`。从这句话能点回上述两条实际支持。入选指引的全文可从 C2 知识原行打开。程序没有给原句补挂指引引用。C2 入选指引原行（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/4dd9d8b24897563b5033ce6dff2b81e2f6c1387d7d60d27fbc305c6a854fb690.html`）

正式案件查询接口和本机 4177 工作台均已读回。Chrome 从第 1 句逐条点开两条支持，核对路径和原值，并单独打开了原答、签收、实际请求与 C2 文档原行。工作台新增一条，原有 110 个详情页保持一致。Deep 已签收，单题验证结束后整案 Run 按范围终止，状态为 `cancelled`。4 项定向测试通过，临时数据库已移除，未新建容器或向量集合。核对与清理记录（本机留存 `checks.json`）
