# C6 按题签收取证指引

2026-12-09 在本机修复了一个可重复的签收错误。上轮硅基流动收尾原答没有引用关系题指引，但只要在授权题的补查指令中加上这条指引的编号，旧签收就会接受。修复后，程序按本次请求冻结的用途、题号和成员核对显式引用。范围保存在后台，本次模型输入中的指引正文只出现一次。[原始模型批次](../case-final-authored-guidance-20261209-01/README.md) · 本轮核对结果（本机留存 `checks.json`）

## 同一份原答的三组回放

| 给签收程序的返回 | 修改前 | 修改后 |
| --- | --- | --- |
| 原样回放硅基流动原答 | 全部签收 | 全部签收 |
| 只给授权题原指令加上关系题指引编号 | 错引被签收 | 只拒收这一条指令 |
| 保留该编号，只把指令题号改为成员关系 | 引用被签收 | 引用被签收，能查到指引原版本 |

另在一个新 Run 中，用同一份材料和相同的 C3 已签收内容，将三条指令放进同一份受控 C6 返回，通过正常收尾入口落库。引用的 13 个来源编号都核对了角色与原路径，引用的告警材料原值、指引正文也一致。三条指令中，第 1 条和第 3 条被签收，第 2 条在 `$.analysis.followups[1]` 以 `c6_knowledge_question_outside_scope` 被拒收。原答保留全部三条。Run 完成并生成一份案件结果，C6 阶段签收和案件交付均为部分，案件业务判定为待复核。此次 C6 生成请求数为零。

## 从工作台查回什么

- 从授权题的补查建议打开签收回执，可以看到拒收位置和原因。再打开同题的原始回答，可与三个原始数组位置逐项对照。授权题签收的指令没有这条指引。授权题（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/e63b8fe63bf45886c743017f3ffc40116dabbe3355d89cce82f04415a28448b3.html`） · 签收回执（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/e63b8fe63bf45886c743017f3ffc40116dabbe3355d89cce82f04415a28448b3.html`） · 受控返回原件（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/e63b8fe63bf45886c743017f3ffc40116dabbe3355d89cce82f04415a28448b3.html`）
- 从关系题的补查建议打开所引知识行，正文、版本摘要、作者声明和本次适用范围均与冻结的 C2 原行一致。成员关系题（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/e63b8fe63bf45886c743017f3ffc40116dabbe3355d89cce82f04415a28448b3.html`） · C2 知识回执（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/e63b8fe63bf45886c743017f3ffc40116dabbe3355d89cce82f04415a28448b3.html`）
- 五题和总判断共有 7 句。事实题 1 句和总判断 1 句各有 5 处支持，两句引用了相同的 5 个原字段。其余 5 句待核，本次原答的反证引用为 0。外部业务 HTTP 从本机 PostgreSQL 读回结果和原件，Chrome 从 4177 工作台打开 7 句话，10 处支持全部核回原值。工作台新增 1 案，原有 102 个案件详情页的文件摘要一致。案件详情（本机留存 `../../../../deliverables/investigation-validation-20261106/processing-audit/cases/e63b8fe63bf45886c743017f3ffc40116dabbe3355d89cce82f04415a28448b3.html`）

两个直接相关测试模块共 53 项通过，覆盖将指引用作问题的支持或反证、指令指定一个或多个目标成员、多用途知识、前序依赖及旧请求的签收。原答中的重复编号仍保留在原始回执。此次只验证程序签收；该知识批次的受控 C3 使用共用待核占位文字，具体待核事项的传递须另沿实际深查原答核对。

本批复用本机联调站。验收后已释放专用 PostgreSQL 数据库和向量集合，核实站点原集合可读。本批新增容器为 0。
