# 关系题深查待核在真实 C6 中的去向

同一份硅基流动深查原答有两句判断、一条单列待核。C6 在关系题第 2 句逐字保留了这条待核，整句状态也是待核。五题、总判断及其他已签收正文的逐段比对只在这里找到该项，未发现将它写成已证事实或已完成核查的段落。[深查原始批次](../case-deep-guide-use-20261209-01/README.md) · 本批核对结果（本机留存 `checks.json`）

| 深查签收位置 | 在 C6 输入中 | C6 落库后的位置 | 引用和状态 |
| --- | --- | --- | --- |
| 关系题 `$.answer.limitations[0]` | 随本题的深查原答进入，待核原文出现 1 次 | 关系题 `$.analysis.questions[1].statements[1].text`，整句相等 | `unresolved`，支持 0，反证 0 |

案件结果的关系题回答包含这一整句。该题单列的 `limitations` 有一项，文字与原待核不同。程序核对了签收原件、原答字符区间、案件结果及工作台文本。另用站点硅基流动对 22 个签收单元的 60 段文字做一次只读语义比对，逐一校验返回摘录确实出自相应段落。该比对未写入案件。C6 关系题第 2 句（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/78ccf1666c96ba38b057f84edc75b1112e0febf0a1dd4975269c701c7cfa01a0.html`）

## 从工作台回到深查

打开成员关系题，在「已保存回答」中可分别打开 C4.deep 和 C6 的原答及签收回执。Chrome 已逐个点开这四份原件。C6 的待核句没有填来源编号。两步的对应由同题冻结输入、深查签收和原句相等核实。成员关系题（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/78ccf1666c96ba38b057f84edc75b1112e0febf0a1dd4975269c701c7cfa01a0.html`） · 深查原答（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/78ccf1666c96ba38b057f84edc75b1112e0febf0a1dd4975269c701c7cfa01a0.html`） · C6 原答（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/78ccf1666c96ba38b057f84edc75b1112e0febf0a1dd4975269c701c7cfa01a0.html`）

- 深查第 1 句引用 5 处支持。1 处来自冻结告警标签，4 处来自同一条查询原始行，原路径为 `$.ocsf_json.time`、`$.event_time`、`$.action`、`$.outcome`。每处均从本句点开并与原值核对。
- 深查第 2 句引用 1 处支持，点回 C2 知识回执中的指引原行。两句的反证均为 0。深查的待核项自身没有单独的字段引用。
- 整份 C6 的 11 句和 23 处支持均从工作台核回；其中 8 处指向查询原行，13 处指向告警材料，2 处指向其他已存工件。反证引用为 0。工作台案件详情（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/78ccf1666c96ba38b057f84edc75b1112e0febf0a1dd4975269c701c7cfa01a0.html`）

## 本次运行

在新 Run 中原样回放已归档的真实深查返回，核对原始请求、23 个可见来源的位置与角色、相同的告警材料及查询行，再走正式 C6。C6 用硅基流动生成一次，149.74 秒返回。运行已完成，22 个 C6 单元全部签收并生成 1 份案件结果；案件交付状态为部分，业务判定为待复核。前序 C3 和知识查询沿用原验证条件。一轮本地准备因核对脚本读取空路径而退出，发生在模型发送前，随后在新 Run 完成验证。

工作台增加 1 案，已有 103 个案件详情页的文件摘要一致。验收后已释放专用 PostgreSQL 数据库。本批新增容器为 0。结构化回执（本机留存 `checks.json`）
