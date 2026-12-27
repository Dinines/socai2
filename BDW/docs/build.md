# 从源码构建 BDW

[工程入口](../README.md) · [安装与验收](install.md) · [后端接手范围](socai-handoff.md)

## 一次构建

在 **1.42 的 Linux x86_64 构建账号**下执行。用该账号原来的主目录，勿切成 root 后照抄。下文所有命令都在取出的 `BDW/` 内运行。只需这个目录及构建机已有缓存，不读取另一份 Agent、Server 源码，不要求 IntelliJ 或 CLion。

```bash
bash build.sh 42 all
```

只改 C++ 时用 `bash build.sh 42 agent`。只改 Scala 时用 `bash build.sh 42 server`。完整打包前确保两个目标都是这次成功构建的产物。失败后不能用以前留下的产物发布。建议每次正式交付从新的检出目录构建，避免混入旧缓存。

| 目标 | 输出 | 用来判断通过的证据 |
| --- | --- | --- |
| Agent | `out/agent/out/bin/` | 五个程序齐全，CTest 没有失败，`bdw_client`、`bdw_sch` 的 `--version` 均与安装器一致 |
| Server | `out/bdw.jar` | Maven 打包成功，JAR 中同时有 HTTP 入口和 ScalaPB 的 `AgentStatus` 类 |
| 私有站点交付 | `dist/` | 见下方打包步骤，核对 `SHA256SUMS`，按安装手册核对实际启动、注册与落库 |

[build.sh](../build.sh) 只编译和检查，不会安装、启停服务或连接业务库。脚本参数 `42` 选择[构建配置](../build/42.conf)，不发起 SSH。另一个构建账号或机器要先同步依赖和固定的镜像，复制 `build/42.conf` 为 `build/local.conf`，只改本机路径，运行 `bash build.sh local all`。首次构建需要 Docker、Bash、GNU coreutils 和充足的本地磁盘空间。服务端临时复制约 1 GiB Maven 缓存。

## C++ 路径和版本

[顶层 CMake](../agent/CMakeLists.txt) 使用 C++17、Release、Linux x86_64 和静态链接。只读挂载源码和依赖，构建容器不联网。项目里的 `arm-test` 是旧依赖目录名，本次只使用其中的 `install-x86_64`。

| 1.42 上的输入 | 容器内路径或构建用途 | 已核对的版本 |
| --- | --- | --- |
| `$HOME/CLionProjects/bdw-cross-compile/arm-test/install-x86_64` | `/deps`，即 `THIRD_PARTY_ROOT` | OpenSSL 3.0.0、RE2 CMake 包 9.0.0、Abseil 20211102、zlib 1.3.1 |
| `$HOME/CLionProjects/bdw-client-socai2-build/deps-rc10/third_party` | `/headers`，即 `BDW_HEADERS`，含 `http/include`、`json/include`、`spdlog/include` | cpp-httplib 0.19.0、nlohmann/json 3.11.3、spdlog 1.13.0 |
| 本地 Docker 镜像，完整 ID 见 `TOOLCHAIN_IMAGE` | `/src` 只读，`/build` 对应 `out/agent` | GCC/G++ 11.4.0、CMake 3.22.1 |
| `/usr/lib/llvm-15/bin/clang`、`/usr/local/sbin/bpftool` | 同路径，生成 BPF 目标和 skeleton。脚本用 `ldd` 找出工具所需的共享库 | Clang 15.0.7、bpftool 7.3.0 |
| `/usr/include/bpf`、`/usr/include/{elf,libelf,gelf}.h` | 对应系统头文件 | libbpf 1.3 头文件 |
| `/usr/lib64/libbpf.a`、`/usr/lib/x86_64-linux-gnu/libelf.a`、`/usr/local/lib/libz.a` | BPF 目标依赖，和上面普通 C++ 依赖下的 zlib 分开 | 以文件摘要为准 |

脚本先用 [cpp.sha256](../build/cpp.sha256) 核对七个静态库，用 [headers.sha256](../build/headers.sha256) 核对排序后的整套第三方头文件，再按 [host.sha256](../build/host.sha256) 核对主机提供的三个库和两个工具。版本号一致仍可能有编译选项差异。校验失败先恢复匹配版本，确认升级时再重新验证并更新清单。镜像使用完整 ID 和 `--pull never`，不会拉取其他版本。

构建调用顺序为 [x86_64 工具链](../agent/toolchains/toolchain-x86_64.cmake) → [平台定义](../agent/config/platform-x86_64.cmake) → [BPF 工具检查](../agent/cmake/BdwBpf.cmake) → 生成 BPF 对象、编译各模块 → CTest → 安装到构建输出目录。精确挂载、CMake 选项和 `-j` 并发度由脚本及配置统一维护。

| 程序 | 入口 | 作用 |
| --- | --- | --- |
| `bdw_client` | [bdw_client.cc](../agent/client/src/bdw_client.cc) | 网络、命令、目录、文件采集和告警上报 |
| `bdw_sch` | [bdw_sch.cc](../agent/schedule/src/bdw_sch.cc) | 登记、规则、心跳、周期清单和调查 |
| `bdw_maintenance` | [maintenance.cpp](../agent/maintenance/maintenance.cpp) | 本地管理、异常恢复和计划重启 |
| `bdw_preflight` | [preflight.cpp](../agent/preflight/preflight.cpp) | 安装时检查采集能力 |
| `bdw-install` | [installer.cpp](../agent/install/native/installer.cpp) | 安装、校验与本机管理，安装后提供 `bdwctl` |

发布版本取自 [settings.hpp](../agent/install/native/settings.hpp) 中的 `version`，CMake 将其写入 `BDW_CLIENT_VERSION`。勿分开替换采集、调度和安装器。不要拿旧配置里的版本当作实际二进制版本。更换工具链或依赖后使用全新输出目录。

## Scala 与 Maven 路径和版本

| 构建项 | 路径或版本 |
| --- | --- |
| JDK | `/usr/lib/jvm/java-11-openjdk-amd64`，1.42 实测 OpenJDK 11.0.24 |
| Maven | `$HOME/Environment/apache-maven-3.6.3/bin/mvn`，3.6.3 |
| 离线仓库 | `$HOME/Documents/bdw-svc-socai2-pg/.verification/m2`，只复制缓存。没有使用该目录上层的业务源码 |
| 项目 | [pom.xml](../server/pom.xml)，Scala 2.12.15，ZIO HTTP 3.0.1，PostgreSQL JDBC 42.7.15，Druid 1.2.20，Jedis 5.0.2 |
| 序列化 | protoc 3.19.4，protoc-jar-maven-plugin 3.11.4，ScalaPB 0.11.10，scalapb-json4s 0.11.1。Scala 依赖使用 `_2.12` |
| 编译与打包 | scala-maven-plugin 3.2.2、maven-shade-plugin 2.3。入口为 [com.bdw.http.HttpServer](../server/src/main/scala/com/bdw/http/HttpServer.scala) |

脚本在 `out/server.随机目录/` 创建干净的 Maven 工程，复制 `pom.xml`、`src/` 及本次专用仓库，执行 `mvn -o -B -Dmaven.repo.local=本次缓存目录 package`。离线缺件会失败，先核对配置路径及完整缓存，尤其是 Maven 插件、protoc 和 Unix 版 ScalaPB 生成器。成功后移除该次缓存副本，保留构建目录。共享仓库不被写入。

[bdw_report.proto](../server/src/main/resources/protobuf/bdw_report.proto) 在 `generate-sources` 阶段生成到 `target/generated-sources/scalapb/`，不手改生成文件。取带依赖的 `target/bdw-server-1.0-SNAPSHOT.jar`，脚本已复制为 `out/bdw.jar`。不要取 `original-*.jar`。协议变更时同步核对客户端 [HTTP 结构](../agent/structure/include/http_stru.h) 和两端实际请求回执，不以一端可编译作为兼容结论。

<a id="pack"></a>
## 从编译产物打包

**仅编译时到这里已经结束。** 打包在可信构建机执行，另需 GNU tar、binutils 中的 `readelf` 和两份经核准的私有文件。将两份文件放入仓库外同一个权限为 0700 的私有目录。示例用 `$HOME/bdw-site`。不要把站点包、原规则、授权或实际环境文件加入 Git。

| 输入 | 说明 |
| --- | --- |
| `001_bdw.sql` | 已生成的本站新建库 SQL，包含授权及规则。不能将带有模板标记的 `.sql.in` 改名代替。已有正式 SQL 可直接使用 |
| `command.json` | 11 号调查对应的环境变量规则，非空 JSON 数组，格式见[安装手册 E 节](install.md)。普通命令匹配从数据库下发 |
| `$CPP_CACHE/bdw_shell` | 1.42 已留存的旧清单兼容文件。仅打包时校验固定摘要并按 0400 只读归档，终端禁用，不编译、不运行该组件。单独构建五个程序不需要它 |

```bash
bash package.sh 42 "$HOME/bdw-site"
(cd dist && sha256sum -c SHA256SUMS)
```

使用自定义构建配置时将 `42` 换成 `local`。脚本拒绝覆盖已有 `dist/`。Linux x86_64 ELF 必须没有解释器段和动态依赖项。交付前应在目标系统核实域名解析、内核支持和目录权限。包内不含站点 `.env`。服务端私有包只交给站点管理员，面向客户端只分发经核验的客户端文件。

- `bdw-server.tar.gz` 含应用、Compose、初始化、绑定表、验收查询、可选清理和安装手册。
- `bdw.run` 为现场直接运行的单文件。平台下载页使用同一批的 `bdw-client-linux-x86_64.tar.gz`，两个制品来自同一份客户端文件。
- `HANDOFF.md` 是现场手册，`SHA256SUMS` 用于核对四个文件。通过受控渠道交付并保存校验清单。

### 需要重新生成初始化 SQL 时

仅在制备新站材料时使用 [init_rules.py](../server/db/init_rules.py)，需 Python 3 标准库。两端现场安装均无需 Python。准备以下 0600 普通文件，放在上述私有目录中。脚本拒绝符号链接、重复字段、错误目录字段和覆盖已有输出。

| 文件 | 必需内容 |
| --- | --- |
| `site.json` | 从[数据库模板](../server/db/site.example.json)复制，只含专用 `schema` 和 `new_devices`。本文件与客户端向导生成的同名文件用途不同 |
| `license.json` | `license_guid` 字符串、`unvalid_timestamp` 未来的毫秒时间戳、`license_capacity` 正整数、`license_consumption` 初值 0 |
| `rules.json` | `default_black_ip` 为本站选定的单条 IPv4。新站白名单留空 |
| `rules/0508_file_black_list.json`、`rules/0508_command_rule_list.json` | 各一份经核准的 JSON 行数组，保留 ID、字段类型、启停状态和适用范围 |
| `rules/0511_investigation_module.json`、`rules/alert_template.json` | 调查模块及模板行数组，列名严格按脚本中 `COLUMNS`。旧探针专属范围不会自动变成全局规则 |

```bash
site="$HOME/bdw-site"
python3 -B server/db/init_rules.py --input "$site" --rules "$site/rules" --out "$site/001_bdw.sql"
```

输出只含 15 张基础表及 6 组初值。第 16 张表由单独的 [agent-registration-binding.sql](../server/db/agent-registration-binding.sql) 建立。打包后现场按[安装手册](install.md)顺序执行两份 SQL。首次部署无需访问旧 MySQL。

## 本次验收范围

1. 在 1.42 的独立工作目录使用上述配置和缓存重新编译。CTest 共 24 项，23 项通过，`bdw_packet_ebpf` 在无特权的构建容器中返回 77 跳过，未在本轮验证内核挂载。两个工作进程版本均为 `ebpf1.0.2-rc.10`。
2. 离线 Maven 构建通过。生成的 ScalaPB 源码与交接前的生成树一致。POM 跳过 Surefire 测试，本次用实际 JAR 做隔离联调。
3. 使用已有私有初始化 SQL、规则和新制品，在隔离环境验证建表、单应用 Compose、无 Python 的客户端向导立即启动、单次授权占用、心跳、只读查询、5 号告警与事件关联、停止和清理。SQL 生成器另用合成输入核对，未重放现场规则或升级既有站点。
