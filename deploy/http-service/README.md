# 独立调查 HTTP 部署

[应用入口及代码责任](../../services/api/investigation_http/README.md) · [调用顺序与合同](../../docs/integration/README.md) · [21 运行配置](../aisoc21/flow-runtime.md) · [数据库](../database/CURRENT.md)

## 当前包与运行

服务入口为 `investigation_http.main:app`，运行目录为 `services/api`。独立 HTTP 负责业务读写及受理，Fusion 负责告警接收和归并，调度器负责执行分析。业务请求从平台进入，平台与原生服务的合同分别核对。

## 显式配置

使用目标环境的配置文件。`SOCAI2_HTTP_CONTEXT_FILE` 对应调查租户与办理身份。核对数据库、租户、服务地址、知识与资产来源、模型和任务配置。不要把示例值当成站点默认值。接入知识、历史和记忆时同时检查 HTTP 与执行侧所需配置，详见[运行说明](../aisoc21/flow-runtime.md)。

## 打包、构建和切换

按[部署入口](../README.md)和[离线操作](../../docs/operations/offline-deployment-steps.md)准备当前产物。先确认[迁移状态](../database/CURRENT.md)，再检查实例加载配置和原生 OpenAPI。平台侧核对转发、操作状态和实际业务读回。服务启动不能替代一次受理和结果读取。

本目录中带日期的旧包和[原部署记录](https://github.com/Dinines/socai2/blob/6a58c925cb55d2f7b03984746c5a0cdd7c1f1aa3/deploy/http-service/README.md)只用于追溯。不从旧包还原运行配置。
