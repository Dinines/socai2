# ES目标类别全量JSON导出

2026-11-19。负责人要求先从ES下载目标class_uid全部数据，再对JSON处理；本步承接5a设计，保持原调查change的3.7/3.10/3.30、IA04归属。实施前已在[当前设计](../../../../openspec/changes/complete-socai2-investigation-chain/lake-evidence-tools-design-20261119.md#5a当前落点es目标类全量json下载)写明范围、步骤及验收并通过strict。

**本步已完成**：ES初始快照的目标匹配集合全量导出、原地读回及本机下载/校验通过，搜索上下文已释放。完整文档、纯OCSF、分类NDJSON及JSON数组均已保存；实际数量与正文留私有目录。此结果关闭下载和基础JSON拆分步骤，不冒称具体工具已定稿。

## 来源、范围和文件

实际来源是21的OpenSearch既有测试副本索引`socai2-spirithub-ocsf-replay-20261118`。按根`ocsf.class_uid`查询`0、1001、1007、2003、2004、3002、4001、4002、4003`，不附加时间或is_alert筛选；目标名单来自当前工具条件方案，不表示每类都有数据。class0完整保留，包括partial声明及字段，不在导出时修正类别或覆盖原件。

使用初始查询的Scroll快照，全量读取匹配集合；不是Discover当前页或限定数量样本。每页检查超时、分片完整、精确total及唯一文档；末页必须为空且集合大小等于初始total。只释放本次搜索上下文，未操作其他搜索。[OpenSearch Scroll合同](https://docs.opensearch.org/latest/api-reference/search-apis/scroll/)说明其初始快照语义。

| 本地文件 | 用途 |
| --- | --- |
| `documents.ndjson` | 每行保留ES的_index、_id和完整_source；_source内kafka来源及ocsf正文保持 |
| `ocsf.ndjson` | 每行完整OCSF对象，方便后续流式处理 |
| `by-class/class-<uid>.ndjson` | 按根class_uid拆分的OCSF，字段、数组及原partial信息保持 |
| `json/class-<uid>.json` | 同类的标准JSON数组；没有匹配记录时为合法空数组，不能因此称已覆盖 |
| `pages/page-*.json.gz` | ES原始HTTP响应正文压缩留存，供原环境追溯；不等同Kafka原始字节 |
| `query.json`、`manifest.json`、`status.json` | 查询条件、私有数量/各文件摘要和固定执行状态 |

本机目标目录：`.local/exports/es-target-json-20261119-01/`；压缩包及传输校验文件在同级，均Git忽略且私有。21源导出目录为`/tmp/socai2-es-target-json-export-5a-20261119-01/private/`。实际记录、数量、文档ID、文件摘要及原始响应留在这两个受控位置，不进入仓库或Codex输出。

## JSON保存和验证

JSON用Decimal读取小数、Python整数读取长整数，再复用现有精确序列化器；每个源文档序列化后程序读回等值。字符串转义、数组、null、0/false不改义；JSON格式和键顺序可以规范化，原响应字节另有pages留存。导出不声称恢复了ES入库前已损失的信息。

导出结束后再读完整源文档及纯OCSF核一致性，核唯一文档集合、分类型数量、分类文件及文件摘要。生成JSON数组时流式写入并核文件摘要，避免为格式转换整批加载到内存。下载时核压缩包摘要，解包拒绝目录穿越/链接，再核本机文件集合、摘要及JSON读回。

6项直接检查通过：全量分页/精确数值及空类别文件、超时/分片失败/非精确总数拒绝、重复或越范围拒绝、缺页不能标完成且仅释放本次上下文。首次合成测试的hits参数重复导致一个测试构造错误，修正后6项通过；没有改写真实批次失败。Ruff和strict通过。

运行配置见profile（本机留存 `profile.json`）、runtime（本机留存 `runtime.json`），脚本见[export_opensearch_target_json.py](../../export_opensearch_target_json.py)，受验源码见source-manifest（本机留存 `source-manifest.json`）。固定结果在verification（本机留存 `verification.json`）；真实数量、类别分布和记录不随此文件保存。

## 后续JSON处理

原件保持，处理结果另存。先分离kafka来源元数据和ocsf业务正文，再按根类及partial声明识别候选语义；字段路径、数组关联、缺失/null、0/false及冲突分别保留。处理后的业务视图必须能回指原始文档和完整OCSF，不能整包透传模型，也不能把上游检测结论当独立活动事实。

本步是ES副本下载与本地文件准备，不代表新工具已接入，也没有证明ES副本与当前ClickHouse材料集合完全相同。最小覆盖清单此前尚未获准进入Codex；本次下载授权不扩大为原记录外传。具体工具及查询仍沿5a设计继续定稿。未重投Kafka、创建告警、执行模型或Case、迁移正式库、部署或推送。
