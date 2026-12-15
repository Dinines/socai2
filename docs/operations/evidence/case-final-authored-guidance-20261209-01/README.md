# 一次真实 C6 如何使用带题号的取证指引

2026-12-09 在本机使用上一批的受控告警材料、同文指引及 C3 签收问题重建新 Run。两份指引均进入向量候选，带成员关系题声明的一份被选中。五道业务题均待核，C3 没有派发深查。C6 实际请求出现一次指引正文，并注明适用成员关系题。硅基流动在 89.3 秒后返回，正常签收 20 个单元，Run 完成。案件结果为部分交付、待复核，业务结论仍不确定。隔离库的租户凭据表读取受限，本次通过已核对的站点网关访问硅基流动。结构化核对结果（本机留存 `checks.json`）

## 哪句话用了哪些字段

| 收尾位置 | 签收状态 | 支持 | 反证 | 浏览器实查 |
| --- | --- | ---: | ---: | --- |
| 原始事实 · 第 1 句（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/fd3c639d0452fc463541ae7d08db08fe6681c73117925959ff4873b2175533f8.html`） | 有依据 | 5 | 0 | 同一份材料的五个原字段 |
| 成员关系 · 第 1 句（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/fd3c639d0452fc463541ae7d08db08fe6681c73117925959ff4873b2175533f8.html`） | 待核 | 0 | 0 | 无引用 |
| 行为性质 · 第 1 句（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/fd3c639d0452fc463541ae7d08db08fe6681c73117925959ff4873b2175533f8.html`） | 待核 | 0 | 0 | 无引用 |
| 授权 · 第 1 句（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/fd3c639d0452fc463541ae7d08db08fe6681c73117925959ff4873b2175533f8.html`） | 待核 | 0 | 0 | 无引用 |
| 影响 · 第 1 句（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/fd3c639d0452fc463541ae7d08db08fe6681c73117925959ff4873b2175533f8.html`） | 待核 | 0 | 0 | 无引用 |
| 总判断 · 第 1 句（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/fd3c639d0452fc463541ae7d08db08fe6681c73117925959ff4873b2175533f8.html`） | 有依据 | 5 | 0 | 同一份材料的五个原字段 |
| 总判断 · 第 2 句（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/fd3c639d0452fc463541ae7d08db08fe6681c73117925959ff4873b2175533f8.html`） | 待核 | 0 | 0 | 无引用 |

两句有依据的判断引用了完全相同的五个 OCSF 字段，包括`activity_name`、`device.hostname`、`dst_endpoint.hostname`、`src_endpoint.hostname`、`time`。其余四道业务题各有一句待核，总判断另有一句待核，均未列支持或反证。五道业务题之间没有两题引用相同的非空字段集。正文的判断共 10 处支持、0 处反证。签收另在一条发现的支持清单记到重复来源，后台回执保留了位置。

正式 HTTP 读回结果、已签收原句及原字段。Chrome 实际打开全部 7 句，逐一比较 10 处原值；5 句待核均展示未引来源。工作台新增 1 个批次，原有 101 个详情页校验一致。工作台整案收尾（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/fd3c639d0452fc463541ae7d08db08fe6681c73117925959ff4873b2175533f8.html`）

## 方法是否用在正确的问题

原答整份 JSON 和所有已签收单元都没有引用该指引的来源编号。另用同一硅基流动路由做了一次只读文义比对，标出三个方法相近的位置，分别是授权题后续指令的所需证据，以及影响部分的两条下一步。三处均复核为已签收的原文片段，位于计划字段。它们只支持“有相近写法”；本次未取得将这些文字归因到该指引的明确引用。该次比对独立于案件生成和落库。

## 待核能验证到哪一步

C3 的五道题使用了相同的测试回答和相同的待核占位文字，均已和生成前序的测试函数逐项核实。关系题状态在 C6 仍为待核。独立文义比对对占位内容同时返回“缺失”和六处匹配，缺口判定未通过一致性校验。此前同材料的真实 Deep 另有两句判断和一条待核；本 Run 没有该 Deep 的来源记录，这条待核也没有逐字进入 C6。因此本次只核实待核状态，具体事项是否承接仍未验收。本轮关系题（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/fd3c639d0452fc463541ae7d08db08fe6681c73117925959ff4873b2175533f8.html`） · [已有真实 Deep 回执](../case-deep-guide-use-20261209-01/README.md)

## 可以由程序修的签收缺口

在冻结请求上，用正式 C6 签收函数回放原答，再在内存副本里只给授权题后续指令增加关系指引的引用。原答通过；副本的授权题指令也被保留，且该引用被签收为已解析。再把副本的题号换成作者声明的关系题，同样通过。三次均无模型调用和数据库写入。错题引用可被签收已复现，真实原答没有选择这个引用。

后续指令已有整条指令的 `source_ids`，影响部分的 `next_steps` 为字符串列表，仅有整段的 `support_ids`。目前可以验证显式选了哪条资料，无法从整段引用倒推出某一条下一步使用了哪篇指引。已把优先工作登记为按冻结的题号和成员核对题级显式引用，先用本批原答和正反对照验证。

逐句签收／无来源待核、作者题号／同出处成员两项定向测试均通过。OpenSpec 严格校验通过。本批临时 PostgreSQL 库和向量集合已删除，原站点向量集合仍在。PostgreSQL、ClickHouse、Kafka、Redis 和 Qdrant 各有 1 个本机运行实例。
