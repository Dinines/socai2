# P1-02a 已保存的事件失败回执进入 Case

2026-12-12 本机分步验收通过。[设计及条件](../../../../openspec/changes/schedule-streaming-investigation-updates/investigation-audit-p1-20261212.md#02a-先读懂已有回执) · [原审计](../investigation-independent-audit-20261212-01/README.md)

## 复现与修正

原查询只找带 `received_analysis` 的响应。修前在本机专库用真实 I 执行器、替身网关复现了明确未发送、远端未知两个漏跟随。前者只验至跟随，后者保存至 Case。合法等待重试的对照未跟随。

现在同一条 C1 查询按任务、最后一次尝试、Run、I 父子步骤及输出指针取回真实响应。核对本地终结、冻结输入、请求、原件哈希、解析索引或失败事实。调用失败只冻结实际来源、缺口与稳定输入信号，保留发送三态。没有分析单元或诊断可用时，不给错误正文分析角色，结果保存也拒绝把这些来源改引为分析。正常解析保留独立单元，已发布的父步骤沿原发布指针核验。未改写历史、告警交接字段或重试机制。

## 直接验收

| 环节 | 通过条件及结果 |
| --- | --- |
| 写入与冻结 | 修后独立租户验证未发出、收到无效响应、已知调用失败、远端未知。四条路径均沿真实执行器、任务收尾和 PostgreSQL 读写，已有回执能让活跃 Case 跟随。远端未知保持未知，等待重试单独保留等待状态且不跟随。 |
| 可用性与去重 | 完整、仅独立部分、解析后无单元均按实际交付取材。核当前输入重选、变化比较、跟随、同输入复扫、C1 保存、C3 来源映射及只读 ASGI GET。无结论时诊断不可用，重复错误元数据不单独触发。 |
| 反例 | 从只读副本验证跨 Run、输入摘要和原件不符、索引缺失均被拒绝。额外回归覆盖指针、请求关联、错误码、发送事实、空壳结论、解析正文篡改及结果保存角色。未改动数据库原件。 |
| 定向回归 | 原四模块基线 75 项通过。首批新增断言修前 12 项失败，保存引用反例及独立复核补充的 8 项反例也分别先失败。修后 222 项通过，涉及的 8 个 Python 文件 Ruff 通过。严格校验补齐后对修后八案做真实专库只读复核，均通过。第一次只读脚本误把新查询采集时刻当成旧时刻，相应失败保留，复核仅排除语句重新生成的采集时间。 |
| 本机 4177 | 按项目脚本追加修前两案、修后八案，校验旧目录项摘要不变、首页及十份详情经环回 HTTP 读取与文件一致。未起 Case Run 的探针未列入。 |

定向测试使用 `services/api/tests/test_socai2_{incident_failure_material,incident_terminal_material,d4b_independent,case_update_inputs,case_material_coverage,case_diagnosis_coverage,severity_opinion,case_incident_scope,case_model_boundary,case_followup_boundary}.py`。私有记录位于 `.local/validation/p1-02a-terminal-20261212-01/` 和 `.local/validation/p1-02a-terminal-pg-20261212-01/`，后者含独立子批、原件、导出及 `readback_2.py`。复用本机隔离库，未新建服务。

本步模型与网关使用受控替身，Case 到 C3 后按测试原因收尾。未覆盖真实模型质量、完整调查发布、容量预检写入及调度竞态，未部署至 21。P1-01 两项扩展回归既有失败仍见[原记录](../case-incident-analysis-coverage-20261212-01/README.md)。
