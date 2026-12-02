# 离线包的固定版本构建与交付

本文件供准备机打包使用。现场安装只使用随包的 `deployment/README.md`，源码为[唯一部署指南](offline-deployment-steps.md)。当前实装进度和未验项见 [PROGRESS](../../PROGRESS.md)，源码提交不代表现场已经升级。

## 1. 固定源码

准备机需要 Git、Python 3.11 或更新版本、Docker 和可构建 `linux/amd64` 镜像的环境。目标机需要已有 Docker/Compose；目标机 Python 使用单独交付的 [Python 3.11.17 镜像](offline-python-amd64.md)。

从已审阅的 Git 提交建立干净检出，不在含私密配置或未提交改动的活动目录出包。以下两个变量由本次交付记录指定：

```sh
: "${SOURCE_COMMIT:?请先设置本次已审阅的完整提交号}"
: "${BUILD_CHECKOUT:?请先设置新的准备机绝对目录}"
git clone --no-checkout https://github.com/Dinines/socai2.git "$BUILD_CHECKOUT"
git -C "$BUILD_CHECKOUT" checkout --detach "$SOURCE_COMMIT"
cd "$BUILD_CHECKOUT"
test "$(git rev-parse HEAD)" = "$SOURCE_COMMIT"
test -z "$(git status --porcelain)"
```

打包器也必须来自这个提交。部分安装材料由打包器相邻文件复制，其余用指定 revision 的 `git archive` 生成；只改镜像的版本参数不足以固定所有安装文件。

## 2. 构建一次并核包

```sh
python3 deploy/offline/package_images.py \
  --config deploy/offline/images-socai2.toml \
  --with-infrastructure
```

此配置默认 `linux/amd64`、`socai2.ref=HEAD`，从上述干净检出的固定提交取源。正常组合为六项应用及五项依赖：调查 HTTP、dispatcher、Fusion、UEBA、LiteLLM、4177，以及 PostgreSQL、Redis、ClickHouse、ZooKeeper、Kafka。第三方镜像按配置中的 digest 选择；准备机缓存不全时打包器可能下载，因此出包前备齐构建依赖。目标机不下载镜像或软件包。

成功输出目录位于检出的 `.local/offline-images-socai2/<release>/`。使用本次实际返回的目录，不自动选择“最近一个”旧包：

```sh
: "${MEDIA:?请先设置本次成功输出的完整目录}"
python3 deploy/offline/package_images.py --verify "$MEDIA"
```

核包包含文件 SHA-256、镜像架构/源码身份、镜像导入及适用的禁网入口检查。它不等于数据库、网络或业务验收。构建失败应留存命令和日志；未成功生成的临时构建目录可能被清理。核包失败保留已有介质，修正该步后另出新目录，不能覆盖旧包追认成功。

## 3. 交付与版本记录

整目录交付以下材料，保留目录结构：

- `images.tar`、`manifest.json`、`SHA256SUMS`、`litellm-offline.env`。
- `deployment/` 内的安装和配置工具、唯一指南、模板、SQL 和公开 schema/profile。
- 单独的 Linux x86-64 Python 离线补充包及其校验清单。

`manifest.json` 记录实际源码 revision、镜像标签和配置摘要；现场按 `SHA256SUMS` 核对全部文件，再沿 `deployment/README.md` 操作。新站点配置和密码存放在介质目录之外的受控站点文件中。不要把某次现场 `site.json` 打进公共安装包。

若用另一服务版本或只交安装文件修订，须分别记录工具提交和实际镜像 revision，不能修改清单谎称旧镜像来自新提交。常规交付使用上述同一干净提交完整打包。

## 4. Git 和大文件边界

Git 保存源码、配置模板、打包/安装方法、公开的验收边界和小型来源清单。镜像归档、Python 镜像、完整知识库、模型权重、向量集合、数据库转储、现场配置及原始回执留在受控交付存储，不提交 Git。

仓库仅提供[两篇知识示例及目录说明](../../examples/knowledge/README.md)。真实知识资料单独交付，由现场明确租户、模型、集合、文件摘要并按[知识接入步骤](offline-deployment-steps.md#7-按需接知识库图数据库和-spirithub)处理。示例不会随基础安装自动入库或影响模型结果。
