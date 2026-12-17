# 调查证据入口

当前状态见[PROGRESS](../../../PROGRESS.md)。本目录保存原始输入、请求、模型原答、错误、保存和读回回执；批次结束后不重派、不覆盖失败，也不把历史发布版本当作当前状态。

| 用途 | 批次 |
| --- | --- |
| 事件综合 V5 修订 3 部署 | [21 版本、单案和验收边界](investigation-v2-incident-v5-release-20261217-01/README.md) |
| 事件综合 V5 继承与局部保留 | [同源 56 条与隔离数据库验证](investigation-v2-incident-v5-reuse-20261216-01/README.md)，53 条沿用与 3 条完整单答。模拟综合输入加可见输出合计减少 12.7%。拆题仅保留复核材料 |
| 事件综合 V5 输入输出核对 | [可控问题、提示修正与离线重建](investigation-v2-incident-v5-io-review-20261216-01/README.md)，旧实答 JSON 排版空白为零，修正问题范围提示后新输入减少 115 个令牌。未调用真实模型 |
| 事件综合 V5 分段计时实测 | [56 条同源实调与独立核对](investigation-v2-incident-v5-timed-20261216-01/README.md)，210.750 秒返回，网关等上游响应头 209.767 秒。未决关系两端被拆到两道题，正式拒收 |
| 事件综合 V5 超时后怎样交付 | [正式调度和隔离读回](investigation-v2-incident-v5-timeout-20261216-01/README.md)，前两批保留，最后一步用量未知，不自动重发。[三次隔离网关验证](investigation-v2-incident-v5-timeout-20261216-01/08.md)区分等响应头与正文未完。另有同源模拟输出分解 |
| 事件综合 V5 单次真实请求 | [56 条同源实调](investigation-v2-incident-v5-live-20261216-01/README.md)，等待响应头 299.225 秒后超时，未进入签收，无重试 |
| 事件综合 V5 直接绑定判断范围 | [56 条同源模拟签收与隔离存读](investigation-v2-incident-v5-20261216-01/README.md)，56 条全单列，另验可共用判断、改判、反证和记忆变化 |
| 事件综合 V4 单次真实请求 | [56 条告警实测与原答复核](investigation-v2-incident-v4-live-20261216-01/README.md)，278.862 秒返回，52 段判断未被引用，拒收 |
| 事件综合 V4 独立判断和依据范围 | [56 条同源离线核验与四成员隔离存读](investigation-v2-incident-scopes-20261216-01/README.md)，旧实答仍拒收，新模拟答复通过 |
| 事件综合 V3 单次真实请求 | [56 条告警的耗时与验收](investigation-v2-incident-v3-live-20261216-01/README.md)，146.821 秒完整返回，特殊成员及证据覆盖未通过 |
| 事件综合减少重复输出 | [56 条模拟答复同源对照和四成员隔离存读](investigation-v2-incident-members-20261215-01/README.md)，保留全部成员与独立依据，未做新实调 |
| 当前评审及4177展示问题 | [11-14评审](investigation-current-review-20261114-01/README.md)，包含Schema差异、运行只读和RV12结论展示定位 |
| 当前4177三案 | [11-14固定调查](fixed-investigation-20261114-01/README.md)，4A/2I/3Case、19次生成，质量NOT_PASSED |
| 工作台保存快照模式 | [11-14展示修正](workbench-display-fix-20261114-01/README.md)，不代表本轮修复了RV12 |
| 现行核心发布 | [固定功能发布](fixed-investigation-release-20261113-01/README.md)、[发布基线10批](fixed-investigation-20261113-10/README.md) |
| 现行独立HTTP同步 | [两端源码及既有数据读回](investigation-http-sync-20261113-01/README.md) |
| 已归档的早期批次 | [32批历史数据与原件](../../handoff/history/2026-11-14-investigation-cleanup/evidence/)、[目录及路径映射](../../handoff/history/2026-11-14-investigation-cleanup/README.md) |

仍被测试、配置或核验工具引用的旧批次原位保留，引用方见归档manifest的`protected`。日期较早不代表可删除；程序交付、模型质量、真实数据库、测试替身和生产只读证据分别解释。
