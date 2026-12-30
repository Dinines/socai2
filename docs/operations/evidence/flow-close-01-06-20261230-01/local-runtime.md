# 修订 05 本机运行记录

本机产品站使用 4188。51190 只读预览复用原案件和同一份前端构建，4177 只读运行记录另有快照。三个地址数据来源不同。私有装配、快照、原始收发和日志限本机 `.local/validation/flow-close-01-06-20261230-01/`，保留该目录和原站依赖。未对 21 作操作。

## 部署核对

1. 4188 的库在原站备份，51190 仅更新其专用 Unix socket 实例。两端分别从 146 增量执行至 161（含 152b，共 16 项），校验安装器及读权限。切换时分别对照 13 张业务表及 50 张预览既有表的指纹，核对后才开始新工作。未用清库替代升级。
2. `stack/deploy.py` 叠加原 Compose 和工作树，核对两个 API 的合同、类型及七个统计入口，定向重建调查 API、SpiritHub 后端和 Web。静态入口与构建文件逐字节核对。更新前端时保留两站原代理与认证约束。51190 通过 `preview/switch.sh` 核脚本、进程、原路径和健康状态后切换，保留原历史链接。
3. 保留旧卷、历史告警及任务。仅在产品测试租户未有受理、执行和等待工作时，备存原测试定时检查并解除这些旧到期时间，避免自动回放。未重派已结束或结果未知的任务。恢复原本机 ZooKeeper、Kafka、Redis 和 ClickHouse，替换 Fusion 进程，采用本批新主题、消费组和调度命名空间。[接入与隔离说明](../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/flow-close-05-ingress.md)。
4. `stack/worker.py` 沿用原项目的站点连接、执行器、模型路由及预算，加载工作树后端、现有记忆依赖和当前分析、归属、规划、风险及联合研判配置。仅调度连接使用 PostgreSQL `jit=off`，修复本机事件选材查询在原时限内不能完成的问题。核对 Redis、表访问、策略和执行器。联合研判仍需人工发起，自动升案和响应执行关闭。
5. 分词计量使用仓库 `deploy/aisoc21/investigation_tokenizer.py` 在宿主机本地启动，复用本地模型分词文件。核资产版本、摘要和服务容量，容量与当前策略 `serving_context_tokens` 一致。调度容器实测消息及文本两类计量。只运行这个本机程序，没有连接 21。

本机调查 HTTP 连接另有[响应建议读取调整](response-read.md)。重建服务时保留本批覆盖及 response-inquiry/ 下连接设置。两个网页站点均已换用修正按钮和刷新文案后的同版静态资源。

## 后续本机核查

从仓库根目录选用本批配置。以下只检查服务，不投递任务。完整输出只保存在私有目录。运行中使用的配置、日志与挂载目录不可当成普通临时文件清掉。

```sh
umask 077
export u="$PWD/.local/validation/flow-close-01-06-20261230-01"
export py="$PWD/.local/conda-envs/socai2/bin/python"
. "$u/stack.env"
"$py" "$stack/updatemeter.py" check > "$stack/meter-health.log" 2>&1
docker exec -i "$na" python - < "$stack/httpread.py" > "$stack/http-health.log" 2>&1
bash "$u/preview/switch.sh" status > "$u/preview/health.log" 2>&1
```

分词进程和 51190 为宿主进程，未配置开机自启。宿主重启后如计量器未在运行，在核对端口空闲、策略与资产未变后，用同一个 Python 在仓库根执行 `deploy/aisoc21/investigation_tokenizer.py --config "$stack/tokenizer-current.toml"` 并保留进程，再从调度端复验。不要调用旧服务启动脚本或重做数据初始化。重建容器前先核对当前站点、挂载、实际镜像和在途任务。避免只按原 Compose 文件重建丢失本机覆盖。消费仅面向本批配置的主题，原主题、外部湖采集与历史任务未恢复回放。
