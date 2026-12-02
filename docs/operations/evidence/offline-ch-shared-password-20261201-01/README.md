# 新站 ClickHouse 共用密码：准备机配置检查

对应 [U9.1 CH 单步安排](../../../../openspec/changes/complete-socai2-investigation-chain/site-configuration-20261129.md#u91-新站-clickhouse-一次输入共用密码2026-12-01)。工作树 `V1.1`，基线 `b1e625f52ca8ffc649ebca6d51604dc32bfbd333`；只改新站 ClickHouse 密码输入与派生，不改账号、权限、服务或现场。本步代码清单见 [source-manifest.json](source-manifest.json)。前一步 PG 的 16 份公开源码按原摘要保存于本机 `.local/offline-image-validation-20261201/u9-pg-shared-password-01-source/`，原验收记录不改写。

## 实现

- 两种文件模板和向导只使用 `credentials.database_roles.lake_admin`，新站派生原有 lake_admin、lake_reader、lake_writer。PG 仍使用自己的 owner 输入，其他组件不合并密码。
- 内置默认留空时只生成一次 `Ch` 加 `token_urlsafe(32)`，保存后供三账号复用；手填值原样使用，外部服务须提供实际共用密码。内置判别读取同版公开配置模板的地址/端口。
- 向导在 CH 组内只问一次，再问 Kafka；整组默认也可回车生成。已安装站点不询问或归并旧密码。
- 原渲染器将同一值写入管理员环境、HTTP/dispatcher 的读连接、Fusion 写连接，以及保持各自角色名的两个 `clickhouse-access` 导出文件。
- `initialize.py` 和 `initialize_files.py` 原有 CH 建用户语句均从 `db-credentials.json` 取值后生成密码哈希。本步只核源码依赖，未改建库/授权 SQL，也未连接或改写外部用户。

## 两项直接检查

复用前一步检查文件，只增加 CH 的保存/调用方断言；没有另建测试矩阵：

```sh
.local/conda-envs/socai2/bin/python -m unittest discover \
  -s deploy/offline/standalone/tests -p test_site_shared_postgres.py -v
```

| 检查 | 结果 |
| --- | --- |
| `test_file_and_interactive_entries_share_each_database_password` | 通过。统一模板手填、旧模板内置自动生成及实际交互 CLI 生成均读回一致；三个 CH 保存值、管理员/服务/导出文件一致，角色名保持。自动值保持 `Ch` 前缀及原总长度。向导 CH 只问一次且先于 Kafka。PG 独立输入及调用方值同时保持。 |
| `test_existing_different_passwords_remain_unchanged` | 通过。旧站夹具的 PG/CH 角色密码分别不同；实际 import、零改 apply 和交互后全部保存文件逐字节相同，没有再次询问 PG/CH 密码。 |

只运行这两项。其他受影响旧测试补同版模板、CH 输入或回车答案，没有重跑旧业务。六份受影响 Python 文件 Ruff 通过，OpenSpec strict 在实施前后通过。

所有测试使用公开模板、临时随机密码及保留域名；密码只在临时目录/子进程 stdin，输出不含密码。没有真实数据库连接、错误密码场景、消息、Case、打包、提交或部署。外部必填边界只核源码，配置读回不代表外部认证成功。

## 限定独审

规划限定独审已通过：16 份绑定文件摘要与源码逐一相符，新站三角色及两份导出同值、用户名保持，内置只生成一次且保留前缀/长度，手填原样；已有 import/apply 不归并旧值。两项 CLI 的覆盖与上述记录一致，未重测或发布，只勾本 CH 子项。规划对现有介质手册命令的另行验证不混入本批；整体 U9.1、依赖选择入口和 PG 组内即时登录仍各自待完成。
