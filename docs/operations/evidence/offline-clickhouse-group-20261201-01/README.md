# ClickHouse 分组配置：本地接线与限定独审

本批只实现 ClickHouse 配置组。基线为 `b1e625f52ca8ffc649ebca6d51604dc32bfbd333`，候选为当前工作树的限定文件；未提交、打包、部署或访问现场。Redis 第二批最小回执仍由规划统一处理，未读取或重跑。

## 实际行为

- `deployment/configure-site.sh --site <绝对路径>` 逐组交互；加 `--config <绝对JSON路径>` 时一次读取文件。顺序为 PostgreSQL → Redis → ClickHouse → 其余配置，两种输入共用 CH 草稿和原生检查。
- 新站明确选 `connections.clickhouse.mode=bundled|existing`。自建沿 `clickhouse:9000`，共用密码可手填或一次生成 `Ch` 加原随机长度；外部填写实际 Native 地址、端口、库和读写用户名，共用密码必填。原有账号及权限保持。
- 同一份草稿派生原读、写身份，宿主使用同版 Fusion 镜像的 ClickHouse 驱动，分别执行 `SELECT currentDatabase(), currentUser()`。两项都匹配才继续；这只验证认证、库名和身份，不证明表结构或写入。
- 自建未启／未初始化报告 pending；半完成初始化保持拒绝。已准备好的混合站仍可通过原 `check-site.sh --stage storage` 实际读取，不要求全内置初始化标记。
- 显式 existing 即使地址恰好等于内置默认，也不能自动生成外部密码或进入内置初始化。保存／读取保留 mode，原站无 mode 不补字段，多份旧密码和未修改文件不归并。
- 后续向导不改已经检查的 CH 字段。原生成器的角色名互异条件提前到新站 CH 组，避免相同用户名两次认证后才在保存时报错；没有新增权限设计。
- 新 helper 纳入固定 revision 的安装归档清单；新默认运行参数与原配置合并读取，临时 CH 凭据在退出时删除。未产生新安装介质。

## 直接验证

首轮代码检查发现新字段检查误把整数端口要求为字符串。已保持原 `_port` 的整数类型／范围，只对其他连接字段要求非空字符串；该次失败不归因数据库或环境。

修正后 10 项直接检查通过：CH 新增 3 项、原 PG 4 项和 Redis 3 项。覆盖文件／交互输入、共用值保存及两份导出、三个调用文件、旧站全文件保持、显式 existing 同名模式，以及宿主调用顺序、失败停止、pending 和临时凭据清除。Native Client 使用替身检查两个身份的参数、固定查询和断开；宿主 Docker 使用命令替身，不是真实服务运行。

随后补充新站角色重名拒绝断言，只复验该 1 项和原共用密码 2 项，3 项通过。原共用密码用例仅适配新增的 CH 模式选择回答，保留新旧模板、自动生成、手填和旧站多密码的已有检查。本轮共覆盖 12 个不同测试方法，没有全仓回归或新数据库实测。相关 Ruff、shell 语法和 OpenSpec strict 通过。

上述两次直接检查实际使用的命令（从仓库根目录运行）：

```sh
PYTHONDONTWRITEBYTECODE=1 .local/conda-envs/socai2/bin/python -m unittest discover -s deploy/offline/standalone/tests -p 'test_site_*_group.py'
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=deploy/offline/standalone/tests .local/conda-envs/socai2/bin/python -m unittest test_site_clickhouse_group.ClickHouseGroupTests.test_existing_same_endpoint_is_not_bundled_initialization test_site_shared_postgres.SharedPostgresTests
```

既有真实 Native 查询证据分别见 [离线升级第 11 步](../offline-release-42-20261130-01/README.md) 与 [现场应用连接核对](../offline-direct-check-20261201-01/README.md)。它们只支持原查询／账号连接方式，不证明本次新增宿主分组入口已经在 Linux 现场实跑。

## 独审及交接

未参与实现者已完成限定源码复核：端口阻断修正、两入口／同草稿、密码生成及旧值保持、显式模式与初始化隔离、pending、混合检查、固定归档、运行默认值和私密临时文件清理均通过。未执行测试、读取私密回执或接入实际服务。

完整 Linux 无宿主 Python 入口及实际加载由部署规划继续核验；不得以本批代码检查代替。公开源码快照位于 `.local/offline-image-validation-20261201/clickhouse-group-source-01/source/`，路径和摘要由同目录及本记录旁的 `source.sha256` 绑定；它是源码复核材料，不是安装包。唯一部署指南及进度由规划维护。

规划已完成同一候选的限定交接复核：27 份公开文件与冻结清单、工作树逐字节一致，清单摘要为 `82999466e7df3a36ab7e70c5883be33894b4879ee3f239b8d521c923b8edc434`。阶段顺序、重名提前拒绝、双身份、pending、显式模式、导出及旧值保持均已核对，代码检查与原现场记录的边界保持。规划已同步唯一指南和 `PROGRESS.md`；未重测、出包或接现场，Redis 新私密回执未读。本回执不新增验证要求，也不替代完整宿主部署验收。
