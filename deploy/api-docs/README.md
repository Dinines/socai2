# Swagger 与机器可读合同

1.2 沿用现行 [OpenAPI 与调用顺序](../../docs/integration/README.md)。已处理的状态说明和未生成建议的 `review_hint` 见[复核合同](../../docs/integration/response-advice.md)，以当前服务导出文件核对路径和 Schema。

## 选择调用哪个 API

从[接口目录](../../docs/integration/README.md)选择适合调用方的 OpenAPI。

| 用途 | 直接使用 |
|---|---|
| 平台页面和业务调用 | [平台调查操作](../../docs/integration/spirithub-socai2.openapi.json) |
| 调查 HTTP 服务 | [原生调查操作](../../docs/design/socai2-independent-api-v2.openapi.json) |
| 助手与经验管理 | [平台会话与知识操作](../../docs/integration/spirithub-assistant.openapi.json) |

## 后端在自己电脑启动 Swagger

在本地文档查看器中加载所选 JSON。若查看器支持 URL，只提供本地可访问的同源文件地址。平台合同使用平台身份。对照结构不需要连接业务库，也不会启动消费者。

## 更新调查服务合同

在仓库根目录，使用安装了调查 API 依赖的 Python 环境运行以下命令。

```sh
python -B docs/operations/export_socai2_independent_api_20261104.py
git diff -- docs/design/socai2-independent-api-v2.openapi.json
```

导出器从 `investigation_http.main:app` 读取 OpenAPI，不启动应用生命周期。更新时复核方法、路径、参数、请求、响应、引用和预留状态。平台合同需从平台单独核对，保留所选路由引用的 Schema 和认证定义。两个应用的接口数量和模型命名不同。

## 历史包

[build.py](build.py) 和 [publish.py](publish.py) 只处理早期 71 操作包。它们使用[冻结原件](../../deliverables/investigation-validation-20261106/http-handoff/sources)以便复现。旧包配置、旧端口和早期发布步骤见[历史说明](https://github.com/Dinines/socai2/blob/6a58c925cb55d2f7b03984746c5a0cdd7c1f1aa3/deploy/api-docs/README.md)。请勿用早期发布器覆盖当前合同。
