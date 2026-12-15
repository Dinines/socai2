# 03 · 整案复核 Web 候选镜像

2026-12-14 · **本机独立生产构建与镜像离线核验通过，尚未部署。** 4188 仍运行[快速返回修正版](../investigation-war-room-actions-20261213-01/03-return.md)。本步按[第七步装载顺序](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/implementation-plan.md#第七步人工改判回迁与本机验收)仅准备 Web 候选，实施前严格校验通过。

## 构建依据

- 已核 [02 前端交接](02-ui.md#03-构建依据)、[04 桥接合同](04-bridge.md)与 [03 平台配置准备](03-prepare.md)。本批 `02-work/frontend-verified.json` 检查项均通过，平台合同指纹与前期候选一致。
- 用指定 SpiritHub 关联工作树，按 [build.py](../../../../deploy/local-investigation/product/web/build.py) 的实际输入范围复算，含未提交文件、未跟踪的复核组件及生成类型。分支、版本和源码指纹与 02 本批交接相符。复用本机依赖与已有 nginx 底座，使用 live API 模式离线构建，构建期 nginx 语法校验通过。
- 本批独立私密子目录 `03-web/` 保存 `before.json`、`web/web.toml`、`web/built.json` 和 `candidate.json`。候选选择为 `03-web/web/web-release.env`，紧邻上一版为 `03-web/web/rollback.env`。旧镜像仍在。两份 Compose 配置渲染后仅 Web 镜像不同，原网络、同源代理、端口及重启策略保持。

## 离线核验与实际边界

1. 只读导出本机候选镜像至内存，按 OCI 索引、目标架构清单、配置和镜像层逐级核摘要，复算整个站点静态文件指纹。镜像与本批交接和构建结果一致。入口文件与原版不同，引用的脚本与样式均在包内，nginx 配置逐字节一致。
2. 核对入口关联脚本，含保存人工判断、原 AI 和此前人工版本、最新 AI 判断对照、保留当前判断、预览及明确采用、操作与版本字段。原提问、候选复核和人工回应资源仍在。页面实点属于 02 的独立验收。
3. 构建前后，原 Web 容器、启动时间、镜像、配置和健康状态一致。未创建候选运行容器，未切换平台、Web、原生 HTTP、执行器或数据库，未登录或调用业务接口。

实际装载须等 05、07 完成相应前置并由 00 通知。届时复核本批源码、平台合同、候选镜像及旧版选择。如指纹变化，先核对交接差异。本步不代表运行站已具备整案改判、人工判断保护或显式采用能力。
