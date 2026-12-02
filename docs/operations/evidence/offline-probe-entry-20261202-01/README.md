# 配置探针的同包启动路径修正

## 范围与来源

基线为固定测试提交 `e983fd96e28920bbd99d6d6818066b16df16aef8`，已交付介质 `20261202t050057295187z-amd64`。规划从实际镜像归档确认 HTTP 的工作目录 `/app`、原生包 `/app/app` 和没有额外应用搜索路径。原 `python /site_probe.py` 的脚本目录为 `/`，模型组无法据此导入应用。此为包的源码/配置缺陷；1.42 仅获准读到 `file-configuration / 1`，尚不能把现场首错归于该子步骤。[原现场与静态核包记录](../offline-installation-preflight-20261202-01/README.md)

本步产品差异仅为 `configure-site.sh` 的七组启动命令：`--interactive`、`python -`、从同包脚本单独重定向标准输入，删除根目录脚本挂载。沿用 `check-site.sh` 的方式；`site_probe.py` 未变。镜像、客户端、配置、密码、权限、pending、退出状态和保存步骤不改。

## 直接检查

三个既有方法只验证宿主调用边界，Docker 使用命令替身：

- `test_site_postgres_group.PostgresGroupTests.test_host_shell_pg_gate_and_external_file_mount`：前五组收到完整脚本，下一组仍读到对应交互回答；原失败停止和 bundled 等待保留。
- `test_site_knowledge_group.KnowledgeGroupTests.test_host_group_preserves_pending_and_stops_before_save_on_failure`：脚本标准输入和参数保持，退出 3 仍是待索引，其他失败不保存。
- `test_site_graph_group.GraphGroupTests.test_host_failure_stops_before_save_and_cleans_temporary_secret`：脚本和参数保持，失败不进入保存，临时文件按原逻辑处理。

三个方法均通过。首次 unittest 命令在仓库根目录未加载到测试模块，没有执行方法；修正为测试目录运行后，前五组夹具因未包含后来新增的知识/图关闭状态失败。仅补该夹具的 disabled 接线和相应输入处理后，重跑失败的一个方法通过；另两项通过后不重跑。知识组测试片段止于下一图组，避免把图配置混入本组测试。Shell 语法、相关 Ruff、diff 与实施前 OpenSpec strict 通过。

## 实际镜像的前三批边界

定向脚本为 [validate_probe_entry_local.py](../../../../deploy/offline/standalone/tests/validate_probe_entry_local.py)。它从指定介质读取同版 HTTP 镜像，使用真实旧/新 shell 命令、只读挂载、原 UID 和 `--network none`。输入只有公开的空策略结构，预期旧启动命中缺失应用包，新启动进入原生策略校验并因字段未填停止；不发送网络请求、不检查真实连接、不保存站点。成功也只能证明启动/import 入口。

准备机命令参数：

```sh
.local/conda-envs/socai2/bin/python \
  deploy/offline/standalone/tests/validate_probe_entry_local.py \
  --media .local/offline-images-socai2/20261202t050057295187z-amd64 \
  --source deploy/offline/standalone \
  --docker-context orbstack \
  --receipt .local/offline-image-validation-20261202/probe-entry-02
```

第一次默认沙箱调用止于镜像预检，程序确认该停点及没有容器检查后，获准访问 Docker 的第二批调用仍返回验证失败，退出1。第二批的阶段、固定原因及旧/新预期停止标记保留在本机 `minimal-review.private.json`，未读取其实际值；具体原因尚未认定。

负责人再次要求继续后，仅按公开源码修正验证脚本过窄的旧入口判据：镜像 `/app` 可被 Python 识别为命名空间包，因此仅接受缺失 `app` 不够；现在严格接受缺失 `app` 或 `app.socai2` 两个整行异常，同时要求原生导入语句和退出1，其他错误仍不通过。产品启动修正未再改动。此前11份公开源及清单保存在 [修正前源码归档](source-before-matcher-fix.zip)，原 [source.sha256](source.sha256) 为归档内的历史身份。

第三批仅将上述命令的 receipt 改为 `probe-entry-03`，实际使用同包已加载镜像、禁网运行旧/新两条命令。脚本退出0并输出固定的启动检查通过结论：旧入口在原生导入处停止，新入口成功导入并进入原生策略校验。未读取前两批或第三批原始日志，未访问网络服务、生成模型、保存站点或触及42。3项已通过的宿主检查不重跑。第三批成功不追认第二批，也不能证明42当次首错就是该导入问题。

## 限定独审及交接

规划已核七处专属标准输入、原参数和不变探针。另一位未参与实现的独审者逐项对照 `e983fd96`，确认产品范围、镜像工作目录、参数、退出/pending、测试夹具边界和定向脚本均符合本步设计，源码未发现阻断；随后复核两个精确模块名、原生导入位置和退出码的最终判据，无扩大接受范围。独审没有重复测试、访问现场或读取私密回执。

本地启动/import 单项已通过。负责人随后要求将当前代码、进度及打包文档提交 GitHub，镜像和完整知识库不入Git；先固定正式来源，再交规划更新介质并续接42。原站、旧包及原失败保持，整套配置、连接和业务验收仍按各自实际进度记录。
