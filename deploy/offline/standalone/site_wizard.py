"""Interactive, file-only front end to the native standalone configuration tools."""

import argparse
import copy
import math
import os
import shutil
import tempfile
import traceback
from pathlib import Path

import configure
from site_config import APPLIED, SiteImportError, read_json, require
from site_render import POLICY, read_file, render, sync_model_policy
from site_update import (
    apply_configuration,
    baseline_and_desired,
    check_derived,
    json_bytes,
    prepare_files,
    prepare_site,
    private_write,
)

HERE = Path(__file__).resolve().parent


def value_at(document, path):
    for key in path.split("/"):
        document = document[key]
    return document


def put(document, path, value):
    parts = path.split("/")
    for key in parts[:-1]:
        document = document[key]
    document[parts[-1]] = value


def ask(label, current=None, *, required=False, secret=False, choices=()):
    default = "保留" if secret and current else "必填" if required and current in (None, "") else "自动生成" if secret else current
    while True:
        answer = input(f"{label}" + (f" [{default}]" if default is not None else "") + ": ")
        if not answer:
            if required and current in (None, ""):
                print(f"必须填写：{label}")
                continue
            return current
        if type(current) in (int, float):
            try:
                number = type(current)(answer)
                if not math.isfinite(number):
                    raise ValueError
                return number
            except ValueError:
                print(f"请输入有效数值：{label}")
                continue
        if choices and answer not in choices:
            print(f"请选择 {', '.join(choices)}：{label}")
            continue
        return answer


def yes(label):
    return ask(label + " (y/n)", "n", choices=("y", "n")) == "y"


def edit_group(c, title, paths):
    print("\n" + title)
    for path in paths:
        print(f"  {path}: {value_at(c, path)}")
    if yes("修改以上设置"):
        for path in paths:
            put(c, path, ask(path, value_at(c, path)))


def storage(c, template, existing, *, postgres_checked=False):
    if not existing and not postgres_checked:
        c["project"] = ask("Compose 项目", c["project"], required=True)
    print("\n1. 站点、存储与 Kafka：" + ("保留已检查的 PostgreSQL、Redis 和 ClickHouse 组" if postgres_checked else "保留本站设置和密码" if existing else "采用整组内置默认；PostgreSQL 共用一个密码"))
    custom = yes("自定义站点、存储和 Kafka（回车保留整组）")
    if custom:
        edit_group(c, "1. 站点和身份", (
            "tenant_id", "actor_id", "actor_name", "actor_email",
            "source_namespace", "dispatch_namespace",
        ) if not existing else ("actor_name", "actor_email", "source_namespace", "dispatch_namespace"))
        if not postgres_checked:
            edit_group(c, "PostgreSQL / UEBA", (
                "connections/postgres/host", "connections/postgres/port",
                "connections/postgres/options/sslmode", "database", "ueba_database",
                *("roles/" + role for role in ("owner", "reader", "writer", "ueba_owner", "ueba")),
            ))
    if not existing and not postgres_checked:
        c["credentials"]["database_roles"]["owner"] = ask(
            "PostgreSQL 共用密码（管理员、调查读写、UEBA；明文输入）",
            required=True, secret=True,
        )
    if custom and not postgres_checked:
        edit_group(c, "Redis", (
            "connections/redis/scheme", "connections/redis/host", "connections/redis/port",
            "connections/redis/username", "connections/redis/databases/fusion",
            "connections/redis/databases/dispatcher",
        ))
    if not postgres_checked:
        clickhouse_questions(c, existing)
        kafka_questions(c, existing)
    if not custom:
        return
    if existing:
        print("已有认证与 TLS 配置保持；本入口不轮换密码。")
        return
    if not postgres_checked:
        redis_external = any(c["connections"]["redis"][k] != template["connections"]["redis"][k] for k in ("host", "port"))
        manual = yes("为内置 Redis 手工输入密码（明文；否则生成）")
        if redis_external or manual:
            c["credentials"]["redis_password"] = ask("Redis 密码", required=redis_external, secret=True)


def models(c, existing):
    from site_models import mode, prepare_config

    gateway = c["connections"]["llm_gateway"]
    selected = ask("模型网关：bundled 本站新建 / existing 已有服务", mode(c),
                   choices=("bundled", "existing"))
    if not existing or "mode" in gateway or selected != mode(c):
        gateway["mode"] = selected
    print("\n2. 模型提供方（上游真实模型）")
    for key in ("api_base", "served_model"):
        c["model"][key] = ask(key, c["model"][key] if existing else None, required=True)
    if not existing:
        if yes("上游需要 API 认证"):
            c["credentials"]["upstream_api_key"] = ask("上游 API key（明文）", required=True, secret=True)
        else:
            c["credentials"]["upstream_api_key"] = "no-upstream-auth"
    edit_group(c, "3. 调查网关（已登记别名）", (
        "connections/llm_gateway/OPENAI_BASE_URL", "connections/llm_gateway/OPENAI_MODEL",
        "connections/llm_gateway/SOCAI2_MODEL_PROTOCOL",
        "connections/llm_gateway/SOCAI2_MODEL_SCHEMA_PROFILE",
        "connections/llm_gateway/request_timeout_seconds",
    ))
    if selected == "existing" and not existing:
        if yes("外部网关需要 API 认证"):
            c["credentials"]["gateway_master_key"] = ask("外部网关 API key（明文）", required=True, secret=True)
        else:
            c["credentials"]["gateway_master_key"] = "no-upstream-auth"
    c["model"]["tokenizer_url"] = ask("同模型 tokenizer URL", c["model"]["tokenizer_url"] if existing else None, required=True)
    c["model"]["context_tokens"] = ask("同模型窗口 Tokens", c["model"]["context_tokens"], required=True)
    prepare_config(c, fresh=not existing)


def policy_questions(c):
    if not yes("调整原调查策略的调用次数、Token 和超时预算"):
        return
    policy = c["runtime"][POLICY]
    paths = ["single_model_timeout_seconds", "final_reserve_seconds"]
    for section in ("case", "alert_basic", "incident_diagnosis", "query_transport"):
        paths.extend(section + "/" + key for key, value in policy[section].items() if type(value) in (int, float))
    paths.extend("model/output_tokens/" + key for key in policy["model"]["output_tokens"])
    paths.extend("model/" + key for key in ("max_prepared_bytes", "final_reserved_input_tokens", "final_reserved_calls"))
    paths.extend("model/tokenizer/" + key for key in ("timeout_seconds", "safety_tokens"))
    for path in paths:
        put(policy, path, ask(path, value_at(policy, path)))


def write_candidate(c, target, stage):
    sync_model_policy(c)
    output = render(c, target)
    with tempfile.TemporaryDirectory(dir=stage.parent) as temporary:
        checked = Path(temporary)
        prepare_files(target, c, output, checked)
        for name in output:
            if not (stage / name).exists() or read_file(stage, name) != output[name]:
                (stage / name).parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                shutil.copyfile(checked / name, stage / name)
                (stage / name).chmod(0o600)
    private_write(stage / "site.json", json_bytes(c))
    private_write(stage / APPLIED, json_bytes(c))


def interact(target, candidate=None, *, draft=None, file_mode=False, models_checked=False):
    template = configure.load(HERE / "site.example.json")
    existing = target.exists()
    require(target.is_absolute() and not target.is_relative_to(HERE.parent), "wizard.site_path")
    require(target.parent.is_dir(), "wizard.site_parent")
    if existing:
        baseline, c = baseline_and_desired(target)
        check_derived(target, baseline)
    else:
        c = copy.deepcopy(template)
    if draft is not None:
        c = configure.load(draft)
    print("按回车采用默认值；密码明文输入但不回显保存值。取消可用 Ctrl-C。")
    if not file_mode:
        storage(c, template, existing, postgres_checked=draft is not None)
        if not models_checked:
            models(c, existing)
            knowledge_questions(c)
            graph_questions(c)
        edit_group(c, "4. 任务与 HTTP", (
            "max_running_tasks", "bind_address", "http_port", "workbench_port",
            "connections/investigation_http/base_url",
        ))
    if existing:
        if not file_mode:
            policy_questions(c)
        changed = apply_configuration(target, c)
        print("配置已更新。" if changed else "配置保持不变。")
    else:
        with tempfile.TemporaryDirectory(dir=target.parent) as temporary:
            stage = Path(temporary) / "site"
            stage.mkdir(mode=0o700)
            prepare_site(c, target, stage)
            c = read_json(stage, "site.json")
            if not file_mode:
                policy_questions(c)
            write_candidate(c, target, stage)
            stage.rename(candidate if candidate is not None else target)
        print("全套配置已生成。")
    if candidate is not None and not existing:
        return
    baseline, desired = baseline_and_desired(target)
    require(baseline == desired, "wizard.unapplied_configuration")
    check_derived(target, baseline)
    print("原生配置保存与读回通过；下一步由宿主检查连接。")


def postgres_group(target, draft, input_file=None):
    from site_postgres import mode, probe_document

    existing = target.exists()
    if existing:
        baseline, c = baseline_and_desired(target)
        check_derived(target, baseline)
        require(not (target / "receipts/initialization-start.json").exists()
                or (target / "receipts/initialized.json").is_file(), "check.initialization_incomplete")
        from site_update import (
            clickhouse_initialization_state,
            kafka_initialization_state,
            postgres_initialization_state,
        )

        require(postgres_initialization_state(target, baseline) != "started", "check.postgres_initialization_incomplete")
        require(clickhouse_initialization_state(target, baseline) != "started", "check.clickhouse_initialization_incomplete")
        require(kafka_initialization_state(target, baseline) != "started", "check.kafka_initialization_incomplete")
    else:
        c = configure.load(HERE / "site.example.json")
    if input_file is not None:
        c = configure.load(input_file)
        require(c.get("schema_version") == "socai2.site.v1", "postgres.unified_input_required")
        if existing:
            baseline_and_desired(target, c)
    else:
        if not existing:
            c["project"] = ask("Compose 项目", c["project"], required=True)
        pg = c["connections"]["postgres"]
        original_mode = mode(c)
        selected = ask("PostgreSQL：bundled 本站新建 / existing 已有服务", original_mode,
                       choices=("bundled", "existing"))
        # Merely accepting the old site's inferred selection is not a config change.
        if not existing or "mode" in pg or selected != original_mode:
            pg["mode"] = selected
        if selected == "existing":
            for key in ("host", "port"):
                pg[key] = ask("PostgreSQL " + key, pg[key], required=True)
            pg["options"]["sslmode"] = ask("PostgreSQL sslmode", pg["options"]["sslmode"], required=True)
            for path in ("database", "ueba_database", *("roles/" + r for r in ("reader", "writer", "ueba", "ueba_owner"))):
                put(c, path, ask(path, value_at(c, path), required=True))
        if not existing:
            c["credentials"]["database_roles"]["owner"] = ask(
                "PostgreSQL 共用密码（管理员、调查读写、UEBA；明文输入）", required=True, secret=True)
    probe_document(c, fresh=not existing)
    private_write(draft, json_bytes(c))


def redis_group(target, draft, input_file=None):
    from site_redis import mode, prepare_config

    c = configure.load(draft)
    existing = target.exists()
    if input_file is None:
        r = c["connections"]["redis"]
        old_mode = mode(c)
        selected = ask("Redis：bundled 本站新建 / existing 已有服务", old_mode,
                       choices=("bundled", "existing"))
        if not existing or "mode" in r or selected != old_mode:
            r["mode"] = selected
        if selected == "existing":
            for key in ("host", "port", "scheme", "username"):
                r[key] = ask("Redis " + key, r[key], required=key != "username")
        for caller in ("fusion", "dispatcher"):
            r["databases"][caller] = ask("Redis " + caller + " 逻辑库", r["databases"][caller], required=True)
        if not existing:
            c["credentials"]["redis_password"] = ask(
                "Redis 共用密码（明文输入）", c["credentials"].get("redis_password"),
                required=selected == "existing", secret=True)
    prepare_config(c, fresh=not existing)
    private_write(draft, json_bytes(c))


def clickhouse_questions(c, existing):
    from site_clickhouse import mode

    lake = c["connections"]["clickhouse"]
    old_mode = mode(c)
    selected = ask("ClickHouse：bundled 本站新建 / existing 已有服务", old_mode,
                   choices=("bundled", "existing"))
    if not existing or "mode" in lake or selected != old_mode:
        lake["mode"] = selected
    if selected == "existing":
        for path in ("connections/clickhouse/host", "connections/clickhouse/port",
                     "lake_database", "roles/lake_reader", "roles/lake_writer"):
            put(c, path, ask("ClickHouse " + path, value_at(c, path), required=True))
    if not existing:
        passwords = c["credentials"]["database_roles"]
        passwords["lake_admin"] = ask(
            "ClickHouse 共用密码（管理员、读、写；明文输入）", passwords.get("lake_admin"),
            required=selected == "existing", secret=True)


def clickhouse_group(target, draft, input_file=None):
    from site_clickhouse import prepare_config

    c = configure.load(draft)
    existing = target.exists()
    if input_file is None:
        clickhouse_questions(c, existing)
    prepare_config(c, fresh=not existing)
    private_write(draft, json_bytes(c))


def kafka_questions(c, existing):
    from site_kafka import mode

    print("\nKafka\n")
    kafka = c["connections"]["kafka"]
    old_mode = mode(c)
    selected = ask("Kafka：bundled 本站新建 / existing 已有服务", old_mode,
                   choices=("bundled", "existing"))
    if not existing or "mode" in kafka or selected != old_mode:
        kafka["mode"] = selected
    transport = kafka["transport"]
    if selected == "existing":
        if not existing or old_mode != selected:
            kafka.pop("public_listener", None)
        transport["KAFKA_BOOTSTRAP_SERVERS"] = ask("KAFKA_BOOTSTRAP_SERVERS", transport["KAFKA_BOOTSTRAP_SERVERS"], required=True)
        if not existing:
            bootstrap = transport["KAFKA_BOOTSTRAP_SERVERS"]
            transport.clear()
            transport.update(KAFKA_BOOTSTRAP_SERVERS=bootstrap)
            transport.update(KAFKA_SECURITY_PROTOCOL="PLAINTEXT", AISOC_ALLOW_CLEARTEXT_KAFKA="true")
            c["credentials"]["kafka"] = {}
    elif not existing or kafka.get("public_listener") is not None:
        if kafka.get("public_listener") is None:
            kafka["public_listener"] = copy.deepcopy(configure.load(HERE / "site.example.json")["connections"]["kafka"]["public_listener"])
        listener = kafka["public_listener"]
        listener["advertised_host"] = ask("Kafka 发布者可达的本站 IP／主机名", listener["advertised_host"], required=True)
        edit_group(c, "Kafka 宿主监听（默认供外部发布者访问）", (
            "connections/kafka/public_listener/bind_address", "connections/kafka/public_listener/port"))
    edit_group(c, "Kafka Topic 与消费组（默认从 alerts.raw 进入 Fusion）", (
        *("connections/kafka/topics/" + key for key in kafka["topics"]),
        "connections/kafka/groups/fusion", "connections/kafka/groups/ueba"))


def kafka_group(target, draft, input_file=None):
    from site_kafka import prepare_config

    c = configure.load(draft)
    if input_file is None:
        kafka_questions(c, target.exists())
    prepare_config(c, fresh=not target.exists())
    private_write(draft, json_bytes(c))


def model_group(target, draft, input_file=None):
    from site_models import prepare_config

    c = configure.load(draft)
    if input_file is None:
        models(c, target.exists())
    prepare_config(c, fresh=not target.exists())
    private_write(draft, json_bytes(c))


def knowledge_questions(c):
    from site_knowledge import default_profile, selection

    previous = selection(c)
    enabled = ask("启用调查知识查询 (y/n)", "y" if previous and previous["enabled"] else "n",
                  choices=("y", "n")) == "y"
    if previous is None and not enabled:
        return  # Importing an old site does not take over its optional runtime.
    group = c["connections"].setdefault("knowledge", {"enabled": False, "profile": None})
    group["enabled"] = enabled
    if not enabled:
        return
    if group["profile"] is None:
        group["profile"] = default_profile()
    profile = group["profile"]
    embedding = profile["embedding"]
    old_protocol = embedding.get("protocol", "ollama")
    protocol = ask("Embedding 协议", old_protocol, choices=("openai", "ollama"))
    if "protocol" in embedding or protocol != old_protocol:
        embedding["protocol"] = protocol
    if protocol == "openai" and embedding.get("options"):
        raise SiteImportError("knowledge.openai_requires_explicit_empty_options_in_complete_profile")
    for key in ("url", "model"):
        embedding[key] = ask("Embedding " + key, embedding[key], required=True)
    while True:
        dimension = ask("Embedding dimension（实际原生维度，正整数）", embedding["dimension"] or None, required=True)
        try:
            dimension = int(dimension)
            require(dimension > 0, "knowledge.dimension")
        except (ValueError, TypeError, SiteImportError):
            print("请填写 Embedding 的实际正整数维度。")
            continue
        embedding["dimension"] = dimension
        break
    vector = profile["vector"]
    for key in ("url", "collection"):
        vector[key] = ask("Qdrant " + key, vector[key], required=True)
    vector["api_key_file"] = ask("Qdrant key 文件（可选；仅 /app/config 下的预置文件）", vector["api_key_file"])
    selection(c)


def knowledge_group(target, draft, input_file=None):
    from site_knowledge import selection

    c = configure.load(draft)
    if input_file is None:
        knowledge_questions(c)
    selection(c)
    private_write(draft, json_bytes(c))


def graph_questions(c):
    from site_graph import selection

    previous = selection(c)
    enabled = ask("启用调查身份图查询 (y/n)", "y" if previous and previous["enabled"] else "n",
                  choices=("y", "n")) == "y"
    if previous is None and not enabled:
        return
    group = c["connections"].setdefault("graph", {"enabled": False, "profile": None})
    group["enabled"] = enabled
    if not enabled:
        return
    if group["profile"] is None:
        group["profile"] = {"uri": "", "username": "neo4j", "password": "", "database": "neo4j"}
    profile = group["profile"]
    for key in ("uri", "username", "database"):
        profile[key] = ask("身份图 " + key, profile[key], required=True)
    profile["password"] = ask("身份图密码（明文输入；回车保留）", profile["password"], required=True, secret=True)
    selection(c)


def graph_group(target, draft, input_file=None):
    from site_graph import selection

    c = configure.load(draft)
    if input_file is None:
        graph_questions(c)
    selection(c)
    private_write(draft, json_bytes(c))


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--site", required=True, type=Path)
    parser.add_argument("--candidate", type=Path, help="host checks ownership before placing a fresh candidate")
    parser.add_argument("--phase", choices=("postgres", "redis", "clickhouse", "kafka", "model", "knowledge", "graph", "remaining"))
    parser.add_argument("--draft", type=Path)
    parser.add_argument("--config", type=Path)
    args = parser.parse_args()
    os.umask(0o077)
    try:
        if args.phase == "postgres":
            require(args.draft is not None, "wizard.draft_required")
            postgres_group(args.site, args.draft, args.config)
        elif args.phase == "redis":
            require(args.draft is not None, "wizard.draft_required")
            redis_group(args.site, args.draft, args.config)
        elif args.phase == "clickhouse":
            require(args.draft is not None, "wizard.draft_required")
            clickhouse_group(args.site, args.draft, args.config)
        elif args.phase == "kafka":
            require(args.draft is not None, "wizard.draft_required")
            kafka_group(args.site, args.draft, args.config)
        elif args.phase == "model":
            require(args.draft is not None, "wizard.draft_required")
            model_group(args.site, args.draft, args.config)
        elif args.phase == "knowledge":
            require(args.draft is not None, "wizard.draft_required")
            knowledge_group(args.site, args.draft, args.config)
        elif args.phase == "graph":
            require(args.draft is not None, "wizard.draft_required")
            graph_group(args.site, args.draft, args.config)
        else:
            if args.phase == "remaining":
                require(args.draft is not None, "wizard.draft_required")
            interact(args.site, args.candidate, draft=args.draft, file_mode=args.config is not None,
                     models_checked=args.phase == "remaining")
    except (EOFError, KeyboardInterrupt):
        parser.exit(2, "configuration_cancelled\n")
    except (SiteImportError, KeyError, TypeError, ValueError, OSError):
        receipt = Path(tempfile.mkdtemp(prefix=".site-configuration-error-", dir=args.site.parent))
        private_write(receipt / "error.txt", traceback.format_exc().encode())
        parser.exit(2, f"configuration_failed; private receipt: {receipt}\n")


if __name__ == "__main__":
    main()
