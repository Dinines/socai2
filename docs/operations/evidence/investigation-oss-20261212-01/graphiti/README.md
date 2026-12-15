# Graphiti 本地关系与时序验证

2026-12-12 · [初步选型](../../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/open-source.md) · [验收范围](../../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/open-source-trial.md) · 脚本（本机留存 `trial.py`）

**结论**　可以用作需要按时间查关系的辅助索引。本机嵌入库能找回同题支持与反证，显式更正后保留原件和旧关系。项目仍须决定哪条记录属于哪道题、证据方向、替代哪条旧记录及何时失效。现阶段建议保留 PostgreSQL 题答和证据台账作为依据。仅凭这次单跳验证，没有新增在线图服务的必要。

## 实际接入

在 macOS arm64、Python 3.12.14 的独立虚拟环境使用 graphiti-core 0.32.1 和 relate-db 1.0.1（本机留存 `requirements.txt`）。通过 SDK 的 `RelateDriver.open` 直接打开本机文件。调用 `EntityNode`、`EpisodicNode`、`EntityEdge` 的保存及读取接口。时序查询使用该版本 `graphiti_core.search.search_utils.edge_bfs_search` 和 `SearchFilters`，属于包内较低层的搜索入口，升级版本时需重新验证。没有运行 Graphiti 服务、模型、嵌入服务或容器。关闭遥测，脚本在运行阶段禁用 Python 网络连接和地址解析。

| 直接核对 | 本批结果 | 决策由谁完成 |
| --- | --- | --- |
| 同一问题的支持和反证 | 初始查询两种依据均可取回，同案其他题未混入 | 脚本按案和主题指定题节点，原样使用输入提供的角色 |
| 重复投递反证 | 重用相同标识重新保存后，题下来源集合未变，分组查询没有多出同号边或原件 | 项目生成稳定键，SDK 按键保存。未测随机新键的语义去重 |
| 显式更正 | 更正后只替换旧支持，反证保留。按更正前时间仍能取回旧支持 | 项目解释 `replaces`，回写旧边 `invalid_at` 和 `expired_at`。SDK 执行时间过滤 |
| 生效时间与知悉时间 | 更正已生效但尚未登记的时点，按生效时间可见新依据，按知悉时间仍见旧依据 | 统一输入无原始时间，脚本按投递顺序设置相差一秒的合成时点。两条时间轴分开查 |
| 跨案与原件 | 混合多个案的起点后显式限定 `group_ids`，只返回指定案。另一进程重开后，逐条核对原文、角色、起止时间和来源标识通过 | SDK 实施分组和一跳搜索，脚本对照输入验收，没有在返回后裁掉未命中的边 |

每条原件以输入的来源编号作为 `EpisodicNode.uuid`，其 `content` 保存该条合成记录。题节点指向观察节点，边的 `episodes` 指回原件。更正记录自己的原文保留替代指针。直接按组读取能看见失效边，判断“当时可用”须显式给出开始时间不晚于查询时点、结束时间为空或晚于查询时点的过滤条件。本批没有用模型从文本抽取关系，没有测试自动判断矛盾、跨题多跳、向量召回、并发事务或生产规模。分组过滤也不代表访问控制。

## 受控回执

本批目录为 `.local/validation/investigation-oss-20261212-01/graphiti/`。原始标识、原文、库文件、依赖清单和日志均留在此处。对两个独立进程产生的回执另行核对了输入摘要、各时点准确来源集合、旧边结束与新边开始、反证持续可见和原文一致性。依赖及脚本 Ruff 检查通过。

| 位置 | 可复核内容 |
| --- | --- |
| `run-01/write.json` | `fixture_sha256`、`source_ids.old/counter/correction`、`observations.initial/replay`、更正后按两个时间轴的读回 |
| `run-01/reopen.json` | 独立进程再次查询 `observations.before/effective/not_yet_recorded/after/current/mixed_origins`，各项含 `source_ids` 和 `axis` |
| 两份回执的 `sources[来源号]` | `key, group, question, relation, role, replaces, valid_at, invalid_at, created_at, expired_at, original_verified` |
| `run-01/graph.db`、`installed.txt` | 本批嵌入库和实际安装清单 |

## 从仓库根目录独立重放

使用已授权的同一合成输入，并新建私有目录。两次启动之间关闭数据库，第二次只重查。保留失败日志，不覆盖已有批次。

```sh
set -eu
umask 077
base=.local/validation/investigation-oss-20261212-01
script=docs/operations/evidence/investigation-oss-20261212-01/graphiti
mkdir -p "$base/graphiti"
work=$(mktemp -d "$base/graphiti/repeat.XXXXXXXX")
.local/conda-envs/socai2/bin/python -m venv "$work/venv"
py="$work/venv/bin/python"
"$py" -m pip install -r "$script/requirements.txt" >"$work/install.log" 2>&1
"$py" -m pip check >"$work/pip-check.log" 2>&1
"$py" -m pip freeze >"$work/installed.txt"
for phase in write reopen
do
  "$py" -B "$script/trial.py" "$phase" "$base/fixture.json" "$work/trial" >"$work/$phase.log" 2>&1
done
```
