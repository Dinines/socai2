# r2 版本升级时核对六个应用镜像

本页适用于 `20261130t073821731313z-amd64-manual-r2`，可在没有宿主 Python 的 Linux x86-64 主机上执行。准备机已从这个包的 OCI 索引逐标签核过镜像清单、配置内容和平台。随本页拷贝的表每行依次是 Compose 服务名、标签、平台、配置摘要和镜像清单摘要。[r2 的六项镜像对照表](r2-app-images.tsv)

## 1. 确认介质和站点

在 Bash 中设置 `MEDIA` 为 r2 业务包根目录，`IMAGE_TABLE` 为现场 `r2-app-images.tsv` 的绝对路径。先按升级章的原站点参数定义 `kept_dc`，使用本站的项目名、原 Compose 文件及原 `compose.env`。Python 补充镜像须已导入。以下命令均为只读检查。

```bash
set -euo pipefail
: "${MEDIA:?r2 业务包绝对路径}" "${IMAGE_TABLE:?r2-app-images.tsv 绝对路径}"
PY_IMAGE=socai2-offline/python:3.11.17-amd64
printf '%s  %s\n' \
  20bde1140f589faeed97ac64caf434586351ee80daffdc5f94835a94380567c5 "$MEDIA/manifest.json" \
  616f56748160606a2dad68b62c9c0639003753d84e70b15bd372b3e352d67221 "$MEDIA/images.tar" \
  fac391ff9409d38911831c39e5f7ba0498e65a6576ff25611b8a7cd91bf44128 "$IMAGE_TABLE" | sha256sum -c -
```

## 2. 选好镜像后、启动应用前

先在宿主核六个标签实际指向的 ID 和平台，再把原 Compose 的生效配置经标准输入送入禁网的 Python 镜像。终端只打印服务名和结果。Docker 26 和 29 都用普通 `docker image inspect`。

```bash
while IFS=$'\t' read -r service tag platform config_sha manifest_sha; do
  actual=$(docker image inspect --format '{{.Id}} {{.Os}}/{{.Architecture}}' "$tag" </dev/null)
  case "$actual" in
    "$config_sha $platform"|"$manifest_sha $platform") printf '%s 已加载并匹配\n' "$service" ;;
    *) printf '%s 的本地镜像或平台不匹配\n' "$service" >&2; exit 1 ;;
  esac
done < "$IMAGE_TABLE"
kept_dc config --format json | docker run --rm -i --pull never --platform linux/amd64 \
  --network none --read-only --user "$(id -u):$(id -g)" \
  --mount "type=bind,src=$IMAGE_TABLE,dst=/images.tsv,readonly" "$PY_IMAGE" python -B -c '
import json, sys
from pathlib import Path
services = json.load(sys.stdin)["services"]
for row in Path("/images.tsv").read_text().splitlines():
    service, tag, *_ = row.split("\t")
    if services[service]["image"].removeprefix("docker.io/") != tag.removeprefix("docker.io/"):
        sys.exit(f"{service} 的 Compose 生效标签不匹配")
    print(f"{service} 的 Compose 标签匹配")'
```

## 3. 每项应用启动后

在同一个 Bash 会话定义下列函数，按升级章逐个启动并核验。例如 LiteLLM 启动后运行 `check_running_image_id litellm`。只有六项均已启动时，才按表对六个服务完整核一遍。

```bash
check_running_image_id() {
  local service=$1 cid row wanted platform config_sha manifest_sha actual used id state
  row=$(awk -F '\t' -v s="$service" '$1==s {print; n++} END {if(n!=1) exit 1}' "$IMAGE_TABLE") || return 1
  IFS=$'\t' read -r service wanted platform config_sha manifest_sha <<< "$row"
  cid=$(kept_dc ps -q "$service") || return 1
  test -n "$cid" || { printf '%s 未运行\n' "$service" >&2; return 1; }
  [[ "$cid" != *$'\n'* ]] || { printf '%s 对应多个容器\n' "$service" >&2; return 1; }
  actual=$(docker container inspect --format '{{.Config.Image}} {{.Image}} {{.State.Status}}' "$cid" </dev/null) || return 1
  read -r used id state <<< "$actual"
  if [[ "$state" != running || "${used#docker.io/}" != "${wanted#docker.io/}" || ( "$id" != "$config_sha" && "$id" != "$manifest_sha" ) ]]; then
    printf '%s 的运行状态、标签或镜像 ID 不匹配\n' "$service" >&2; return 1
  fi
  printf '%s 的运行容器镜像匹配\n' "$service"
}
```

本页验证镜像身份。业务就绪、五项保留服务、密码及 Kafka 位点按原升级章分别核验。原 r2 手册自动执行的第 05、07 步仍含宿主 Python 调用，本页可单独用于现场读回。
