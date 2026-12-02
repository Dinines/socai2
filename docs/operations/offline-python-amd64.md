# 离线使用 Python 3.11.17（Linux x86-64）

将 `socai2-python-3.11.17-linux-amd64-offline-v2.tar` 和 r2 业务包带到现场。补充包有 Python 镜像、配置与部署手册、r2 镜像对照表、镜像核对说明和原 Case 读回脚本。六项应用及五项基础服务使用原 r2 业务包。现场账号须能使用本机 Docker 和 Compose。

现场从[离线部署操作单](offline-deployment-steps.md)第 1 步开始。宿主运行 Docker 和 Compose，Python 由镜像提供。

## 1. 导入并确认版本

在目标机保存交付文件的目录执行。第一条 Docker 命令须返回服务端版本，Compose 须返回版本号。任一命令失败就停在该步。

```sh
set -eu
docker version --format '{{.Server.Version}}'
docker compose version
tar -xf socai2-python-3.11.17-linux-amd64-offline-v2.tar
cd socai2-python-3.11.17-linux-amd64-v2
sha256sum -c SHA256SUMS
docker image load -i python-3.11.17-linux-amd64.tar.gz
PY_IMAGE=socai2-offline/python:3.11.17-amd64
docker image inspect --format '{{.Os}}/{{.Architecture}}' "$PY_IMAGE"
docker run --rm --pull never --platform linux/amd64 --network none --read-only \
  "$PY_IMAGE" python -B -c 'import platform; print(platform.python_version(), platform.machine())'
```

六项文件校验均须显示 `OK`。最后两行命令应分别返回 `linux/amd64` 和 `3.11.17 x86_64`。保留 r2 业务包原目录。操作时阅读本补充包内的 `deployment-guide.md`，其中的 `$MEDIA/deployment/` 始终指向 r2 业务包。

## 2. 用 r2 的配置工具

在同一个 shell 中设置 `MEDIA` 为已校验的 r2 业务包绝对路径。下例假定现场将原目录拷到部署账号的家目录。`PY_SITE_MOUNT` 在下方的新站点或已有站点步骤中赋值。镜像只读挂载介质，用部署账号的 UID/GID 写入指定的站点目录。

```sh
MEDIA=${MEDIA:-"$HOME/20261130t073821731313z-amd64-manual-r2"}
test -f "$MEDIA/deployment/configure.py"
PY_IMAGE=socai2-offline/python:3.11.17-amd64
site_python() {
  docker run --rm --pull never --platform linux/amd64 --network none --read-only \
    --user "$(id -u):$(id -g)" \
    --mount "type=bind,src=$MEDIA,dst=$MEDIA,readonly" \
    --mount "type=bind,src=$PY_SITE_MOUNT,dst=$PY_SITE_MOUNT" \
    "$PY_IMAGE" python -B "$@"
}
```

### 新站点

选用部署账号专用的绝对路径。先复制模板到私密目录，已有的输入文件可直接编辑。

```sh
umask 077
SITE_PARENT=${SITE_PARENT:-"$HOME/socai2-sites"}
mkdir -p "$SITE_PARENT"
PY_SITE_MOUNT=$SITE_PARENT
SITE="$SITE_PARENT/new-site"
INPUT="$SITE_PARENT/site-input.json"
test ! -e "$SITE"
if [ ! -e "$INPUT" ]; then cp "$MEDIA/deployment/site.example.json" "$INPUT"; fi
```

编辑 `$INPUT`。接后端已有数据库时，填实际地址、库名、角色和已有密码。选用内置新库时可沿用容器服务名，密码留 `null` 会在首次生成时保存。先填 LiteLLM 的上游 `model.api_base` 和 `model.served_model`，再在 `connections.llm_gateway.OPENAI_MODEL` 填已登记的别名。`model.tokenizer_url` 与 `model.context_tokens` 对应该别名实际使用的模型。其他必填项和可用默认值见 `deployment-guide.md` 开头的配置表。

```sh
site_python "$MEDIA/deployment/configure.py" --config "$INPUT" --site "$SITE"
test -s "$SITE/site.json"
test -s "$SITE/compose.env"
docker compose --env-file "$SITE/compose.env" -f "$MEDIA/deployment/compose.yaml" config --quiet
```

最后一条在宿主解析 Compose 配置，成功时退出码为 0。新站点的统一配置和已生成密码保存在 `$SITE/site.json`。

### 已有站点

将 `SITE` 设为已有站点绝对路径。若沿用上一节刚建的站点，可保留当前 `SITE`。只有首次纳管或缺少基准时才按部署手册的条件执行 `site_python "$MEDIA/deployment/configure.py" --site "$SITE" --import-existing`，这一步在设置好挂载路径后、编辑配置前执行。

```sh
PY_SITE_MOUNT=${SITE:?请先设置已有站点绝对路径}
test -d "$SITE"
```

已有应用基准时，编辑 `$SITE/site.json` 后执行 `--apply`。其他模块需要 ClickHouse 连接时，可单独执行 `--export-clickhouse-access`。

```sh
site_python "$MEDIA/deployment/configure.py" --site "$SITE" --apply
site_python "$MEDIA/deployment/configure.py" --site "$SITE" --export-clickhouse-access
test -s "$SITE/clickhouse-access/lake_reader.env"
test -s "$SITE/clickhouse-access/lake_writer.env"
```

按读写职责提供相应的 `.env` 文件。两份文件权限均应为 `0600`，密码保存在站点私密目录。

## 3. 接下来从哪一步部署

| 要做的事 | 执行位置与通过条件 |
| --- | --- |
| 检查和启动服务 | 在宿主执行 `deployment-guide.md` 的 Docker 与 Compose 命令。复用已有依赖先探测，第 2、3 节列出新站点逐服务启动和验收的顺序。 |
| 新建空库 | 依照操作单校验含 `deployment/initialize.sh` 的安装介质。五项依赖健康后，在宿主执行 `sh "$MEDIA/deployment/initialize.sh" --site "$SITE"`。宿主调 Docker，Python 镜像渲染和核文件。旧 r2 及 v2 补充包均未包含这个入口，只持有这两份时停在介质检查。 |
| 升级保留原库的六项应用 | 原 r2 的整段自动升级使用宿主 `SITE_PYTHON`。单独验镜像时，按 `r2-upgrade-image-check.md` 用宿主 Docker 读取 ID，再按该包的 `r2-app-images.tsv` 核对。原 Case 读回可直接用下面的第 4 节。 |

每一步记录命令、非敏感参数、退出码和检查结果。现场凭据留在受控文件中。出错即停，保留原站点和回执。

## 4. 单独读回已有 Case（版本升级第 18 步）

前提是调查 HTTP 和 4177 都已就绪，原单案回执仍在站点。`HTTP`、`VIEWER` 分别取升级第 11、17 步已探通的宿主访问地址，包括协议和端口。`SITE` 为本站绝对路径。`CASE_RECEIPT` 填已有回执 JSON 的绝对路径；或只设 `CASE_BATCH` 为原单案批次目录，程序会检查所有带 `case_id` 的 JSON 是否指向同一案件。

在已解开的补充包目录运行以下命令。它新建这一轮的私密回执目录。整段升级按第 6 章已在执行时，直接使用章内的本步命令即可。

```sh
set -eu
umask 077
: "${SITE:?本站目录}" "${HTTP:?调查 HTTP 地址}" "${VIEWER:?4177 地址}"
if [ -z "${CASE_RECEIPT:-}" ]; then : "${CASE_BATCH:?原单案批次目录}"; fi
UPGRADE=$(mktemp -d "$SITE/receipts/original-case-check.XXXXXXXX")
export UPGRADE HTTP VIEWER CASE_RECEIPT CASE_BATCH
CASE_PYTHON_IMAGE=socai2-offline/python:3.11.17-amd64 bash ./case-readback.bash
test -s "$UPGRADE/original-chain-readback.private.json"
```

通过条件为宿主四个 GET 均返回 200，两端 Case、成员告警、事件、调查 Run 和状态均匹配。`$UPGRADE/case-readback.*/http-status.tsv` 记录每次 GET 的端点标签、curl 退出码和 HTTP 状态。通过后 `original-chain-readback.private.json` 为 0600。失败停在本步，过程文件留在本站。
