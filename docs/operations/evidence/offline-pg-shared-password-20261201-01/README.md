# 新站 PostgreSQL 共用密码：准备机配置检查

范围对应 [U9.1 单步安排](../../../../openspec/changes/complete-socai2-investigation-chain/site-configuration-20261129.md#u91-新站-postgresql-一次输入共用密码2026-12-01)。在 `V1.1` 工作树、基线 `b1e625f52ca8ffc649ebca6d51604dc32bfbd333` 上完成；与前轮未提交内容分开，未打包、提交或操作现场。

负责人要求沿用既有账号，给它们同一个密码，不设计权限。本步只改新站 PG：文件及交互输入统一使用 `credentials.database_roles.owner`；已保存站点的 import/apply 路径不归并旧密码。其他组件密码保持原逻辑。

## 实现与依赖

- `site_update.prepare_site` 在新站生成时把 owner 的密码派生至五个 PG 角色，保存字段保持原合同。旧式模板同样通过此入口，不新增密码来源。
- `site_wizard.storage` 在 PG 组内只问一次；整组默认也共用这一次输入。保留既有角色名、SSL 和权限定义。
- `site.example.json` 与 `site-42.example.json` 的 PG 只留 owner 待填。HTTP、dispatcher、Fusion、UEBA、PG 环境和 dispatcher secret 继续由原渲染器生成。
- `initialize.py` 与 `initialize_files.py` 都从 `db-credentials.json` 读取四个应用/迁移角色的建角色密码，PG 管理员从 `postgres.env` 读取。本轮只核这条源码接线，不修改建库或权限 SQL，不实际建库。

## 直接检查

只运行本步两个文件级检查：

```sh
.local/conda-envs/socai2/bin/python -m unittest discover \
  -s deploy/offline/standalone/tests -p test_site_shared_postgres.py -v
```

| 检查 | 结果与边界 |
| --- | --- |
| `test_file_and_interactive_entries_use_one_pg_password` | 通过。两个公开文件模板经真实 `configure.py --config --site` CLI、交互经 `site_wizard.py --site` CLI 各自生成到临时目录。核五项保存密码、PG 环境、六项服务 DSN、dispatcher secret 与输入一致，主配置经 collect 读回一致；交互 PG 只问一次且先于 Redis。 |
| `test_existing_different_passwords_remain_unchanged` | 通过。受控旧站夹具具有五个不同 PG 密码，实际 import、零改 apply 和交互 CLI 后所有已存文件逐字节保持，不再询问 PG 密码。 |

测试使用公开模板、临时随机密码及保留域名，未向数据库或模型发请求。密码只进入临时配置和子进程标准输入，不进入命令行、报告或 Git；CLI 输出由测试捕获且断言不包含密码，测试结束移除临时目录。没有错误密码场景、真实连接、数据库写入、消息或 Case。

其他受影响的既有测试只补新的 owner 输入，未重复执行旧业务检查。Ruff 初次指出测试 subprocess 调用缺少显式 `check` 参数；补 `check=False`（与原默认行为相同）后静态检查通过，无功能重跑。OpenSpec strict 在实施前及完成后通过。

## 独审与交接

公开代码与直接依赖的 SHA-256 见 [source-manifest.json](source-manifest.json)。规划会话已对 16 份文件逐项核对摘要并完成限定独审：只在新站生成时复制 owner 至五项原键，向导只问一次且先于 Redis，import/apply 不归并旧密码；建库与应用都从同一键环读取。两项配置测试的覆盖范围与上述记录一致。复核未重复运行测试或操作现场，本 PG 子项可勾选。

规划维护唯一手册；其对已有介质手动命令的另行验证不混入本步源码/CLI 检查。本步配置成功不代表 PG 组内即时登录已实现，不代表外部账号实际能认证；U9.1 整体、其他组件简化、清理和发布仍分别保留各自状态。
