# 4177 分层与调查记忆页面验收

范围为本机静态运行记录页。只核对结构和本地断言，未修改既有站点、服务或历史批次。[展示依据和验收顺序](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/4177-memory-view.md)。

## 六步与逐轮记录

隔离渲染检查 `test_processing_audit_{overview,flow,delivery,subjects}.py` 共 17 项通过。六步先于本案记录，空快照不推断执行。分诊失败、诊断取消、调查交付与跳过步骤分别保留，同案记录未混入其他事件和处置关联。原步骤与输入输出工件的目标锚点均可在生成页定位。此处为离线结构检查。

## 题级变化与浏览器验收

2026-12-12，页面会话的渲染版本前缀为 `dc3207556021`。使用隔离构造的单案工件、正式 `memory_view(data)`、`update_processing_audit.update` 和独立临时目录。先保存无记忆的旧批，追加新批，再读回索引和详情。旧索引项及其引用的详情字节保持一致。未连接数据库或调用模型，未启动常驻站点。

| 入口 | 核对内容 |
| --- | --- |
| `#case-path`、`#flow-map` | 六步走向与本案记录分开。点击本案轮次后选中同一 Run，逐步查看输入、输出和原始记录。 |
| `#memory-changes`、`#memory-change-N` | 末次变化与各序号。新告警摘要和依据都标明调查范围。变化前后按问题身份匹配，变化原件直接跳转。 |
| `#memory-basis-N` | 打开对应变化及「核查依据与来源」，保留原始标识、完整理由、来源路径及复核结果。 |
| `#memory-current`、`#memory-question-N` | 当前题目按快照内顺序编号。支持依据、反证、待核和处理人分开，短标识展开可看完整 ID。待复核题按本题保存的上次回答序号返回，当前回答不被旧答替代。 |
| `#memory-history` | 从历史变化或本题时间线往返当前题目。未影响具体题目的案级变化仍可查阅。 |

Chrome 在 1366、390、320 像素宽度下通过交互断言。请求仅在浏览器内映射到临时文件。检查了目录切换、上表入口、核查详情默认折叠、处理人展开、原题与原件定位、换版、新告警和复核后的对照。桌面并排、窄屏上下排列，展开后无页面横向溢出。无记忆、损坏记忆均可继续查看步骤的输入输出，未显示虚构的当前回答。

定向检查共 85 项通过，包含第一步的 17 项。Ruff 与 OpenSpec 严格校验通过。复验命令在仓库根目录执行。

```sh
.local/conda-envs/socai2/bin/python -m pytest -q docs/operations/test_processing_audit_{memory,memory_data,overview,flow,delivery,subjects,questions,question_queries,assessment,knowledge,logs,import}.py docs/operations/test_update_processing_audit.py
openspec validate complete-socai2-investigation-chain --strict --no-interactive
```

独立源码审查发现只按标识链接冻结原题可能错引其他轮次。现复用原题读取器的核验结果。隔离复验中，正确绑定可跳转，轮次、案件、租户或摘要不符时均不生成该原题链接。另核对了处理人首尾相同的短标识可区分。测试初版对暂停字段的假设已改为按实际投影分开断言，临时浏览器构造输入也已改用合同中的原题路径。

以上限页面与隔离快照。实际 PostgreSQL 新批、原站追加、服务启动及最终联调由主会话另行记录。
