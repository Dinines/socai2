# Lossless Claw 本机接入实证

2026-12-12 · [试验口径](../../../../../openspec/changes/complete-socai2-investigation-chain/investigation_interfaces/open-source-trial.md) · [发行包](https://www.npmjs.com/package/@martian-engineering/lossless-claw/v/1.3.0) · [上游仓库](https://github.com/Martian-Engineering/lossless-claw)

**建议只借鉴摘要关联原件的机制。** 本机无需运行 OpenClaw 主程序即可完成压缩，组装和展开依赖插件内部接口。按案分会话时，旁题原文也进入了本题的压缩请求和当前上下文。由适配器按案、题分别分配会话后，本题仍能找回唯一反证，旁题在独立会话保存。两次更正后均能展开到已被替代的旧支持，调查服务仍需按当前有效版本核对来源。

## 本轮结果

Node 24.21.0，内置 SQLite，`@martian-engineering/lossless-claw@1.3.0`，`@sinclair/typebox@0.34.48`。通过 npm 锁文件（本机留存 `package-lock.json`）安装，未装 OpenClaw，未改写依赖包。以下均为独立新库，原始材料使用同一个本地合成输入。

| 本机目录 | 项目分会话规则 | 摘要生成 | 旁题原文进入压缩请求和更正后的上下文 | 重开从当前摘要展开到唯一反证 |
| --- | --- | --- | --- | --- |
| `controlled.TEIAoo2G` | 按案 | 固定文本替身 | 是 | 是 |
| `controlled.SYyHTyey` | 按案及题目 | 固定文本替身 | 否 | 是 |
| `real-01` | 按案 | 本机 Ollama 一次 | 是 | 是 |
| `real-02` | 按案及题目 | 本机 Ollama 一次 | 否 | 是 |

- 四次均实际调用插件写入、压缩和组装。插件估算的压缩后 token 数下降，生成一个叶摘要。另一个 Node 进程重开后读回相同摘要 ID 与正文，组装结果含该摘要和更正原文。异案保留在另一会话，未进入本题的压缩请求、摘要来源和组装结果。
- 两次真实模型输入均含旧支持和反证原文，采纳的输出与落库摘要逐字对应。反证全文在摘要及组装结果中均未逐字出现，**没有核验语义是否完整保留**。反证可追溯由原文反查证明。真实模型只执行摘要生成，未执行调查判定。
- 首次按案试验追加了同案旁题的重复观察。按案、题试验改为仅追加本题更正前的旧支持，旁题原件写入独立会话。两路重复内容不同，不能据此比较摘要质量、压缩率或推断原生分题能力。

## 接口与责任

1. 宿主适配（本机留存 `probe.mjs`）通过包默认导出的 `register(api)` 注册 `registerContextEngine` 并取得引擎。调用 `ingest` 时只传会话 ID 和观察视图。初次带 `sessionKey` 的尝试触发 OpenClaw 会话记录 SDK 依赖而失败，保留在 `controlled.q1G4Z7Aq`。
2. 适配器按冻结记录键拦截重复投递，原件 ID 保留在本机映射。模型只接收来源短标、题目、来源角色、观察原文、存在时的替代关系及重复观察序号。第一次以纯 JSON 文本写入时插件仅保留正文，来源核验失败，保留在 `controlled.140NBmCX`。现使用带观察类型前缀的文本，按字段回读并核对来源。
3. `compact` 使用插件本身的压缩逻辑与提示。`runtime.llm.complete` 在受控模式返回固定短文，在真实模式经本机桥接（本机留存 `../local-completion.mjs`）调用 Ollama。设置见 trial.json（本机留存 `trial.json`） 与模型调用策略（本机留存 `../completion-policy.json`）。每次真实调用的请求、可见回复、用量和完成状态只存本机。
4. `assemble` 传入空消息列表。公开包装器请求 OpenClaw 的 `buildMemorySystemPromptAddition` 时失败，仅针对这一项缺失调用 `engine.inner.assemble` 取回上下文。两批真实试验均依赖该内部接口。未验证完整 OpenClaw 会话、公开展开工具或无人干预的自动压缩。
5. 更正按新增观察写入。重开后从 `getContextItems` 取当前摘要，经 `getSummaryMessages` 和 `getMessageById` 展开叶摘要。离线核验脚本（本机留存 `verify.mjs`）比对当前组装中的同一份摘要、来源集合、原文、原始 ID 映射及更正原件。只验证一层，未验多层压缩、自动失效或跨批次持久去重。

## 复核

在仓库根目录执行。先准备上级批次的 `fixture.json` 与本机模型配置，运行文件仅存于被忽略的 `.local/validation/investigation-oss-20261212-01/lossless/`。旧批次只做离线读取。

```bash
base=docs/operations/evidence/investigation-oss-20261212-01
work=.local/validation/investigation-oss-20261212-01/lossless
node "$base/lossless/verify.mjs" "$work/real-01"
node "$base/lossless/verify.mjs" "$work/real-02"
```

离线脚本兼容首次按案模式尚无分题配置的回执。新试验须显式选择 case（本机留存 `case.json`） 或 case-topic（本机留存 `case-topic.json`），使用独立目录并保存脚本及配置副本。

```bash
bash "$base/lossless/run.sh" case
bash "$base/lossless/run.sh" case-topic
```

如需另行验证本机模型，使用上级的加锁入口和全新批次号，示例批次尚未执行。

```bash
.local/conda-envs/socai2/bin/python "$base/run_local_compression.py" case-topic real-topic-03
```
