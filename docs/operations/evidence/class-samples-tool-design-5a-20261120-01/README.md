# 用户提供11类分布后的真实样本与工具设计

2026-11-20，沿主调查change的5a，负责人指出前轮报告只有字段状态、不够具体，并提供11类分布，要求各下载一条实际JSON讨论工具。实施前已补[本轮范围、步骤和验收](../../../../openspec/changes/complete-socai2-investigation-chain/lake-evidence-tools-design-20261119.md#5a当前落点按用户提供的11类各取一条真实样本)，OpenSpec strict通过。该工具/文档步骤不改变生产业务合同。

本步完成：11个配置类别各下载一条完整OCSF及完整ES来源文档，保留原始搜索响应，精确JSON保存/读回及私有文件校验通过；生成含真实字段值和完整JSON的本地HTML审阅页。程序stdout仅输出固定执行状态，原始值没有进入Codex。用户直接提供的类别/数量用于优先级设计，不重新索引或统计全库。

## 输入及实际交付

固定索引`socai2-spirithub-ocsf-replay-20261118`。目标根类按用户顺序为5001、2003、4001、3002、2004、4002、3004、1001、0、6007、1009；每类单独size=1，按Kafka分区和offset升序取第一条，完整_source，无时间/is_alert过滤。单条只是示例，不随机化、不挑最齐字段，不代表整个类别覆盖。11-19的9类目标导出没有涵盖5001/3004/6007/1009，原批证据保持，不能继续称其是全类型样本。

数据保存在本机`.local/exports/class-samples-20261120-01/`，目录0700、文件0600且Git忽略：

| 文件 | 内容 |
| --- | --- |
| `index.html` | 本机真实值审阅页，逐类工具用途、业务字段/partial实际值对照及完整JSON；静态、无外部请求，正文作HTML转义 |
| `ocsf/class-<uid>.json` | 各类独立的完整OCSF，便于实际查看和人工制作脱敏副本 |
| `documents/class-<uid>.json` | ES_index/_id/_source，包括Kafka来源及OCSF |
| `responses/class-<uid>.json` | 原始HTTP响应正文 |
| `queries.json`、`manifest.json`、`status.json` | 查询、私有内容摘要及固定执行状态；摘要不写入公开回执 |

本轮经可用SSH跳板临时转发29200到已核实OpenSearch容器，下载完成后关闭；独立5601访问任务保持。没有业务数据写入、消费位点提交或生产服务更新。

## 验证

脚本[sample_opensearch_classes.py](../../sample_opensearch_classes.py)复用既有精确JSON解析/序列化和来源检查；新增可读JSON格式保留大整数、小数、数组、null和0/false。逐类检查无超时/分片失败、恰一条、根类及索引匹配、文档ID不重复，再核来源与纯OCSF保存读回。静态审阅页保留完整内容；显示区滚动不是原文截断。

3项合成检查通过：11类完整取样/实际值页面/精确数值及HTML转义；错类/重复/超时/分片不完整/无样本拒绝；缺类保留失败而不能标全完成。首次Ruff提示字符串拼接格式，修正后通过。真实取样一次完成，未改写旧批失败。源码见source-manifest.json（本机留存 `source-manifest.json`），参数见profile.json（本机留存 `profile.json`），固定完成状态见verification.json（本机留存 `verification.json`）。

## 工具方向与待核边界

用户提供总数22580：5001约54.5%，5001/2003/4001前三类约92.0%，再加3002约96.8%。建议首个新增5001设备资产上下文，其次2003合规发现；4001网络和3002认证已有工具先核实际投影。其余按业务问题分步接，0保留原文诊断，不为每类机械新建工具。具体映射、as-of查询、对象歧义与完整原文关联见[本轮设计](../../../../openspec/changes/complete-socai2-investigation-chain/lake-evidence-tools-design-20261119.md#首个新增建议5001字段及查询合同)。

这些优先建议依据用户提供分布和公开OCSF 1.9语义，不声称已经读过样本正文。用户可在本机查看完整值；按根AGENTS，只有用户确认的脱敏副本才能提供给本次Codex进一步逐条分析。已请求该副本路径及确认，随后用户询问partial含义，未把问题当成授权。

partial在此指OCSF映射不完整；它不自动意味着正文截断。根类0、partial标记、声明类、实际缺项分别核对，不能把所有0都归为同类。原件保持，可靠字段可以按约定用于查询，冲突与缺失不能编造修复。

未执行新取证工具、ClickHouse查询、Case/模型、部署或推送；ES样本不是当前湖命中证据。5b必须以选定工具的实际湖查询及原文读回验收，再进入5c保存/HTTP。
