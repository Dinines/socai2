# 最终调查策略：保存前校验

本批承接 U9.1 统一配置入口，源码基线为 `b1e625f52ca8ffc649ebca6d51604dc32bfbd333`，活动分支 V1.1。只修最终预算/时限编辑后的保存顺序；不启动服务、不读取私密回执、不重跑连接或业务测试。

## 问题与本步范围

`configure-site.sh` 在模型组检查后仍允许 `remaining` 调整策略预算。此前临时文件只核编码和字段同源，完整原生 `load_policy` 在正式保存后的 `configured` 才执行，可能先覆盖旧配置再拒绝。

本步在共用 `site_update.prepare_files` 的临时文件阶段复用同版原生加载器，检查最终候选后才替换正式文件或显露新站目录。只使用 `load_policy`，不复制约束、不调用更严格的当前执行版本检查，也不改策略值。零修改更新保持原提前返回。

打包器从调用方传入的 Git revision 获取 `runtime_policy.py`、`alert-input-v1.json`、`incident-input-v1.json`、`case-input-v1.json`，保留在 `deployment/source/services/api/app/socai2/`。解析器仅依赖 Python 标准库；Case 的业务 profile 引用同一份 incident 文件。缺源应明确失败，不回落到宿主已安装包。

## 验证边界

直接测试覆盖有效预算保存/读取，以及非法最终输入不替换原文件、新站不落到目标。文件模式的外部输入与操作者先编辑 `$SITE/site.json` 后运行 `--apply` 有区别：后者的输入文件已被操作者修改，程序保证不覆盖已生效的派生文件和 applied 基线，不能声称撤销操作者的编辑。

固定来源验证使用本地临时 Git 公开夹具，Docker/OpenAPI 调用使用替身；不是实际构建镜像或发布新介质。同版 Linux 完整入口、应用镜像内容、真实连接和现场验收仍交规划统一进行。

## 直接结果和独审

3 项新增方法与 1 项受影响的原更新检查首轮全部通过：

- 最后一次交互修改有效预算后，实际保存与 `collect` 读回一致，凭据保持，随后零修改返回不变。
- 非法末尾交互、外部文件草稿和 `--apply` 输入都在替换前被拒；已有派生文件及 applied 基线逐字节保留，新站目标目录不出现。
- 临时 Git 仓库按指定 revision 归档四份源；在工作树故意改掉原生解析器后，归档仍与提交内原件一致。随包解析器实际加载策略成功，删除必需 profile 后明确拒绝，不能从环境补齐。四份文件均进入原 `install_files` 枚举。
- 原更新检查继续核各调用方接线及未改配置。共用测试夹具仅补原生公开来源的生命周期绑定，测试结束恢复，产品代码没有测试回退路径。

```sh
PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=deploy/offline/standalone:deploy/offline/standalone/tests .local/conda-envs/socai2/bin/python -m unittest -q test_site_policy_before_save test_site_update.SiteUpdateTests.test_update_connects_each_caller_and_keeps_unmodified_settings
```

随后临时 Git 夹具明确关闭提交签名以免依赖本机设置，仅定向复验该归档方法，通过；不是重复全部测试，没有功能失败。四份变更 Python 文件的 Ruff、受影响 diff 空白检查及 OpenSpec strict 通过。

未参与实现者限定源码和测试覆盖审核通过：核验位置先于备份/正式替换、纯标准库来源及三份 profile 闭包、零修改路径保留，以及测试替身和真实文件操作的区别；没有重跑测试或读取私密数据。

公开冻结候选为 `.local/offline-image-validation-20261202/policy-presave-source-01/source/`，沿前一图组候选保留实际配置依赖，并增加本步 profile 及测试，共87份文件。[source.sha256](source.sha256) 的摘要为 `eb90471173f1840f33721fe362d6628efeccaebb623a215f327eb10f5f3b1986`。这是公开源码交接，不是新 Git 提交或安装包；前批候选不改写。

结束绑定核对通过：两份清单逐字节一致，87条均为唯一路径，冻结目录恰87文件；冻结与工作树逐项摘要一致，HEAD 与上述基线一致。前述限定独审绑定本候选，没有重新执行测试。
