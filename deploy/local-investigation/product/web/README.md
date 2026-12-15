# 本机调查 V2 Web

入口为 [登录](http://127.0.0.1:4188/login) 和 [案件工作台](http://127.0.0.1:4188/cases)。打开旧标签页时刷新一次，以加载新的入口和分块资源。容器用 Docker 的 `unless-stopped` 策略常驻，依赖本机 Docker 引擎运行。健康检查只请求站内静态入口。

## 复用已构建版本

从 socai2 根目录执行。先将 `WEB_RELEASE` 指向已核对的私密版本文件。新构建使用本批的 `web-release.env`，回退使用已与运行版本核对的 `rollback.env`。切换文件后重新生成下面的命令数组。以下命令只涉及独立的 Web 项目。

```sh
W=deploy/local-investigation/product/web
: "${WEB_RELEASE:?请指定已核验的版本文件}"
web_stack=(env -u PRODUCT_WEB_IMAGE -u PRODUCT_WEB_PLATFORM docker --context orbstack compose --project-name investigation-v2-web --env-file "$WEB_RELEASE" -f "$W/compose.yaml")
"${web_stack[@]}" config --quiet
"${web_stack[@]}" ps --all
"${web_stack[@]}" config --images
docker --context orbstack ps --filter publish=4188 --format '{{.Names}} {{.Ports}}'
```

若 4188 空闲或已由上述项目独占，按需启动或应用已构建版本。其他进程占用时保留原服务。已有容器单纯重启可用 `"${web_stack[@]}" restart investigation-v2-web`，更换版本须使用下列 `up`。

```sh
"${web_stack[@]}" up --detach --no-deps --no-build --pull never --wait --wait-timeout 45 investigation-v2-web
```

## 版本与同源核查

核对运行镜像与配置指定的镜像 ID，查看实际发布端口、网络、重启策略、源码与静态资源摘要。再对照 nginx 配置和入口文件指纹。两条 API 检查不携带凭据且丢弃响应正文，平台就绪时依次应为 200 JSON、401 JSON。

```sh
web_id=$("${web_stack[@]}" ps -q investigation-v2-web)
docker --context orbstack image inspect -f '{{.Id}}' "$("${web_stack[@]}" config --images)"
docker --context orbstack inspect -f '{{.Image}} {{.State.Health.Status}} {{.HostConfig.RestartPolicy.Name}} {{json .NetworkSettings.Ports}} {{range $name, $_ := .NetworkSettings.Networks}}{{$name}}{{end}}' "$web_id"
docker --context orbstack inspect -f '{{index .Config.Labels "web.api.mode"}} {{index .Config.Labels "web.source.sha256"}} {{index .Config.Labels "web.dist.sha256"}}' "$web_id"
"${web_stack[@]}" exec -T investigation-v2-web nginx -t
"${web_stack[@]}" exec -T investigation-v2-web sha256sum /etc/nginx/nginx.conf /srv/product-web/index.html
shasum -a 256 "$W/nginx.conf"
curl --noproxy '*' -fsS http://127.0.0.1:4188/login | shasum -a 256
curl --noproxy '*' -sS -o /dev/null -w '%{http_code} %{content_type}\n' http://127.0.0.1:4188/api/v1/setup/status
curl --noproxy '*' -sS -o /dev/null -w '%{http_code} %{content_type}\n' http://127.0.0.1:4188/api/v1/auth/me
```

## 更新生产构建

每批使用独立的 0700 目录，按 [web.example.toml](web.example.toml) 建立 0600 的 `web.toml`。核对工作树、分支、本机 Docker 上下文、平台架构和已加载的 nginx 底座。保留上批配置和镜像，先将已核对的运行版本文件保存为本批的 `rollback.env`。Web 无需平台账户文件。本批人工办理沿用现有同源 `/api` 代理，平台专用写配置只给 API。

待 02 交付本批版本并安排构建后，核对交接中的实际源码范围，包含未跟踪文件和生成类型。不要沿用上批 `ui-ready` 或只比对 Git 版本。按[平台路由清单](../platform/README.md#装配前检查两项读取与五项写入)核 `web/src/shared/api/generated/live.ts`，尤其是 `/replies` 的 GET 只按 `limit`、`offset` 分页、POST 支持两种回应目标。回读时沿 `next_offset` 查找 `reply_id`，按返回的 `target` 分组，依 `is_current` 区分当前和旧版回应，不将对象或版本作为查询参数。整案「修改整案判断」和「核实记录 → 补充核实情况」分开，题下可「回应此问题」。核验目录方向登记、可选下一步、按题发起、受理后刷新、候选确认及[图谱入口](../../../../docs/operations/evidence/investigation-v2-p0-live-20261214-01/03-graph.md)。现有同源代理透传方法、查询参数和正文，不自动重试。构建成功后核对镜像上的源码指纹，再选用新版本文件执行上面的 `up` 与版本核查。

```sh
W=deploy/local-investigation/product/web
P=.local/validation/investigation-war-room-actions-20261213-01/03-deploy/web
.local/conda-envs/socai2/bin/python -B "$W/build.py" "$P/web.toml" && WEB_RELEASE="$P/web-release.env"
```

[build.py](build.py) 在本批私密目录临时复制构建输入，包含未提交的组件。它复用 Node 24、npm 11 和工作树已装依赖，单独放置 TypeScript 与 Vite 缓存，执行 `VITE_API_MODE=live npm run build`。构建输入摘要覆盖本次选取的 Web 源码、静态文件、脚本及构建配置。打包只送入 `dist/`、[Dockerfile](Dockerfile) 和 [nginx.conf](nginx.conf)，生成成功后才替换本机 `web-release.env`。旧镜像的页面、路由和启动脚本均不参与运行。

[compose.yaml](compose.yaml) 控制回环绑定、网络及重启策略。nginx 由 Docker DNS 按请求解析 `investigation-v2-api:8000`，只转发 `/api` 和其子路径。上游未就绪时可先加载静态站，待平台就绪后重新请求即可。平台错误按 HTTP 状态返回。Web 不直接连接调查 HTTP、数据库或回放站。
