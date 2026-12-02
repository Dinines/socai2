#!/bin/sh
set -eu
umask 077
TOOL_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
MEDIA=$(CDPATH= cd -- "$TOOL_DIR/.." && pwd -P)
. "$TOOL_DIR/site-tools.sh"
site_tools_init "$@" || { printf '%s\n' 'configuration_prerequisites_failed' >&2; exit 2; }
RECEIPT=$(mktemp -d "$SITE_PARENT/.site-pg-check-XXXXXX")
current=postgres-input
finish() {
    code=$?
    rm -f "$RECEIPT/postgres.json" "$RECEIPT/redis.json" "$RECEIPT/clickhouse.json" "$RECEIPT/kafka.json" "$RECEIPT/model.json" "$RECEIPT/knowledge.json" "$RECEIPT/knowledge-profile.json" "$RECEIPT/graph.json" "$RECEIPT/identity-graph.json" "$RECEIPT/draft.json"
    printf '%s\t%s\n' "$current" "$code" > "$RECEIPT/exit.tsv"
    if [ "$code" -ne 0 ]; then printf 'configuration_failed: %s; private receipt: %s\n' "$current" "$RECEIPT" >&2; fi
}
trap finish EXIT
if [ -e "$SITE" ]; then
    site_origin_check "$SITE" no
    FRESH=
else
    CANDIDATE_ROOT=$(mktemp -d "$SITE_PARENT/.site-candidate-XXXXXX")
    FRESH=--fresh
fi
# Only the wizard inherits operator input; native probes get their own script on stdin.
if [ -t 0 ] && [ -t 1 ]; then TTY=--tty; else TTY=; fi
wizard() {
    if [ -n "$CONFIG_INPUT" ]; then set -- "$@" --config /configuration-input.json; fi
    if [ -n "${CANDIDATE_ROOT:-}" ]; then set -- "$@" --candidate "$CANDIDATE_ROOT/site"; fi
    set -- --entrypoint python "$PYTHON_IMAGE" "$TOOL_DIR/site_wizard.py" --site "$SITE" --draft "$RECEIPT/draft.json" "$@"
    if [ -n "$CONFIG_INPUT" ]; then set -- --mount "type=bind,src=$CONFIG_INPUT,dst=/configuration-input.json,readonly" "$@"; fi
    docker --context "$DOCKER_CONTEXT" run --rm --pull never --network none --read-only \
        --interactive $TTY --user "$(id -u):$(id -g)" --env PYTHONDONTWRITEBYTECODE=1 \
        --tmpfs /tmp -v "$MEDIA:$MEDIA:ro" -v "$SITE_PARENT:$SITE_PARENT:rw" "$@"
}
wizard --phase postgres
site_python "$TOOL_DIR/site_postgres.py" --draft "$RECEIPT/draft.json" --receipt "$RECEIPT" $FRESH \
    > "$RECEIPT/prepare.out" 2> "$RECEIPT/prepare.err"
current=postgres-authentication
mode=$(cat "$RECEIPT/mode")
project=$(site_python -c 'import json,sys; print(json.load(open(sys.argv[1]))["project"])' "$RECEIPT/draft.json")
pending=
if [ "$mode" = bundled ]; then
    if [ -n "$FRESH" ]; then pending=not_started; else
        pg_state=$(site_python -c 'import json,sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from site_update import postgres_initialization_state; print(postgres_initialization_state(Path(sys.argv[2]),json.load(open(sys.argv[3]))))' "$TOOL_DIR" "$SITE" "$RECEIPT/draft.json")
        [ "$pg_state" != started ] || { printf '%s\n' 'postgres_initialization_incomplete' >&2; exit 2; }
        docker --context "$DOCKER_CONTEXT" ps -q --filter "label=com.docker.compose.project=$project" \
            --filter label=com.docker.compose.service=postgres > "$RECEIPT/postgres.ids"
        if [ ! -s "$RECEIPT/postgres.ids" ]; then pending=not_started; fi
        if [ -z "$pending" ] && [ ! -f "$SITE/receipts/initialized.json" ] && [ "$pg_state" != complete ]; then pending=not_initialized; fi
    fi
fi
if [ -n "$pending" ]; then
    printf 'PENDING PostgreSQL: %s\n' "$pending"
    printf 'pending\t%s\n' "$pending" > "$RECEIPT/result.tsv"
else
    PG_TIMEOUT=; PG_NETWORK=
    for config_path in "$TOOL_DIR/initialization-runtime.env" "$RUNTIME"; do
        while IFS='=' read -r key value || [ -n "$key" ]; do
            if [ "$key" = PG_CHECK_TIMEOUT_SECONDS ]; then PG_TIMEOUT=$value; fi
            if [ "$key" = PG_CHECK_NETWORK ]; then PG_NETWORK=$value; fi
        done < "$config_path"
    done
    [ -n "$PG_TIMEOUT" ] || { printf '%s\n' 'pg_check_timeout_required' >&2; exit 2; }
    [ -n "$PG_NETWORK" ] || { printf '%s\n' 'pg_check_network_required' >&2; exit 2; }
    image=$(site_python -c 'import json,sys; print(json.load(open(sys.argv[1]))["images"]["investigation-http"]["tag"])' "$MEDIA/manifest.json")
    network=$PG_NETWORK
    if [ -z "$FRESH" ] && docker --context "$DOCKER_CONTEXT" network inspect "$project"_default >/dev/null 2>&1; then network="$project"_default; fi
    set --
    if [ -d "$SITE/config" ]; then set -- -v "$SITE/config:/app/config:ro"; fi
    docker --context "$DOCKER_CONTEXT" run --rm --interactive --pull never --read-only --network "$network" \
        --user "$(id -u):$(id -g)" --env PYTHONDONTWRITEBYTECODE=1 --tmpfs /tmp \
        -v "$RECEIPT:/probe:ro" "$@" \
        --entrypoint python "$image" - pg-group "$PG_TIMEOUT" /probe/postgres.json configured \
        < "$TOOL_DIR/site_probe.py" > "$RECEIPT/authentication.out" 2> "$RECEIPT/authentication.err"
    printf '%s\n' passed > "$RECEIPT/result.tsv"
    printf '%s\n' 'PASS PostgreSQL: investigation reader/writer and UEBA runtime/migration'
fi
current=redis-input
wizard --phase redis
site_python "$TOOL_DIR/site_redis.py" --draft "$RECEIPT/draft.json" --receipt "$RECEIPT" \
    > "$RECEIPT/redis-prepare.out" 2> "$RECEIPT/redis-prepare.err"
current=redis-authentication
redis_mode=$(cat "$RECEIPT/redis-mode")
pending=
if [ "$redis_mode" = bundled ]; then
    if [ -n "$FRESH" ]; then pending=not_started; else
        docker --context "$DOCKER_CONTEXT" ps -q --filter "label=com.docker.compose.project=$project" \
            --filter label=com.docker.compose.service=redis > "$RECEIPT/redis.ids"
        if [ ! -s "$RECEIPT/redis.ids" ]; then pending=not_started; fi
    fi
fi
if [ -n "$pending" ]; then
    printf 'PENDING Redis: %s\n' "$pending"
    printf 'pending\t%s\n' "$pending" > "$RECEIPT/redis-result.tsv"
else
    REDIS_TIMEOUT=; REDIS_NETWORK=
    for config_path in "$TOOL_DIR/initialization-runtime.env" "$RUNTIME"; do
        while IFS='=' read -r key value || [ -n "$key" ]; do
            if [ "$key" = REDIS_CHECK_TIMEOUT_SECONDS ]; then REDIS_TIMEOUT=$value; fi
            if [ "$key" = REDIS_CHECK_NETWORK ]; then REDIS_NETWORK=$value; fi
        done < "$config_path"
    done
    [ -n "$REDIS_TIMEOUT" ] && [ -n "$REDIS_NETWORK" ] || { printf '%s\n' 'redis_check_runtime_required' >&2; exit 2; }
    image=$(site_python -c 'import json,sys; print(json.load(open(sys.argv[1]))["images"]["fusion"]["tag"])' "$MEDIA/manifest.json")
    network=$REDIS_NETWORK
    if [ -z "$FRESH" ] && docker --context "$DOCKER_CONTEXT" network inspect "$project"_default >/dev/null 2>&1; then network="$project"_default; fi
    set --
    if [ -d "$SITE/config" ]; then set -- -v "$SITE/config:/app/config:ro"; fi
    docker --context "$DOCKER_CONTEXT" run --rm --interactive --pull never --read-only --network "$network" \
        --user "$(id -u):$(id -g)" --env PYTHONDONTWRITEBYTECODE=1 --tmpfs /tmp \
        -v "$RECEIPT:/probe:ro" "$@" \
        --entrypoint python "$image" - redis-group "$REDIS_TIMEOUT" /probe/redis.json configured \
        < "$TOOL_DIR/site_probe.py" > "$RECEIPT/redis-authentication.out" 2> "$RECEIPT/redis-authentication.err"
    printf '%s\n' passed > "$RECEIPT/redis-result.tsv"
    printf '%s\n' 'PASS Redis: Fusion and dispatcher'
fi
current=clickhouse-input
wizard --phase clickhouse
site_python "$TOOL_DIR/site_clickhouse.py" --draft "$RECEIPT/draft.json" --receipt "$RECEIPT" \
    > "$RECEIPT/clickhouse-prepare.out" 2> "$RECEIPT/clickhouse-prepare.err"
current=clickhouse-authentication
clickhouse_mode=$(cat "$RECEIPT/clickhouse-mode")
pending=
if [ "$clickhouse_mode" = bundled ]; then
    if [ -n "$FRESH" ]; then pending=not_started; else
        clickhouse_state=$(site_python -c 'import json,sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from site_update import clickhouse_initialization_state; print(clickhouse_initialization_state(Path(sys.argv[2]),json.load(open(sys.argv[3]))))' "$TOOL_DIR" "$SITE" "$RECEIPT/draft.json")
        [ "$clickhouse_state" != started ] || { printf '%s\n' 'clickhouse_initialization_incomplete' >&2; exit 2; }
        docker --context "$DOCKER_CONTEXT" ps -q --filter "label=com.docker.compose.project=$project" \
            --filter label=com.docker.compose.service=clickhouse > "$RECEIPT/clickhouse.ids"
        if [ ! -s "$RECEIPT/clickhouse.ids" ]; then pending=not_started; fi
        if [ -z "$pending" ] && [ ! -f "$SITE/receipts/initialized.json" ] && [ "$clickhouse_state" != complete ]; then pending=not_initialized; fi
    fi
fi
if [ -n "$pending" ]; then
    printf 'PENDING ClickHouse: %s\n' "$pending"
    printf 'pending\t%s\n' "$pending" > "$RECEIPT/clickhouse-result.tsv"
else
    CLICKHOUSE_TIMEOUT=; CLICKHOUSE_NETWORK=
    for config_path in "$TOOL_DIR/initialization-runtime.env" "$RUNTIME"; do
        while IFS='=' read -r key value || [ -n "$key" ]; do
            if [ "$key" = CLICKHOUSE_CHECK_TIMEOUT_SECONDS ]; then CLICKHOUSE_TIMEOUT=$value; fi
            if [ "$key" = CLICKHOUSE_CHECK_NETWORK ]; then CLICKHOUSE_NETWORK=$value; fi
        done < "$config_path"
    done
    [ -n "$CLICKHOUSE_TIMEOUT" ] && [ -n "$CLICKHOUSE_NETWORK" ] || { printf '%s\n' 'clickhouse_check_runtime_required' >&2; exit 2; }
    image=$(site_python -c 'import json,sys; print(json.load(open(sys.argv[1]))["images"]["fusion"]["tag"])' "$MEDIA/manifest.json")
    network=$CLICKHOUSE_NETWORK
    if [ -z "$FRESH" ] && docker --context "$DOCKER_CONTEXT" network inspect "$project"_default >/dev/null 2>&1; then network="$project"_default; fi
    docker --context "$DOCKER_CONTEXT" run --rm --interactive --pull never --read-only --network "$network" \
        --user "$(id -u):$(id -g)" --env PYTHONDONTWRITEBYTECODE=1 --tmpfs /tmp \
        -v "$RECEIPT:/probe:ro" \
        --entrypoint python "$image" - clickhouse-group "$CLICKHOUSE_TIMEOUT" /probe/clickhouse.json configured \
        < "$TOOL_DIR/site_probe.py" > "$RECEIPT/clickhouse-authentication.out" 2> "$RECEIPT/clickhouse-authentication.err"
    printf '%s\n' passed > "$RECEIPT/clickhouse-result.tsv"
    printf '%s\n' 'PASS ClickHouse: reader' 'PASS ClickHouse: writer'
fi
current=kafka-input
wizard --phase kafka
site_python "$TOOL_DIR/site_kafka.py" --draft "$RECEIPT/draft.json" --receipt "$RECEIPT" \
    > "$RECEIPT/kafka-prepare.out" 2> "$RECEIPT/kafka-prepare.err"
current=kafka-metadata
kafka_mode=$(cat "$RECEIPT/kafka-mode")
pending=
if [ "$kafka_mode" = bundled ]; then
    if [ -n "$FRESH" ]; then pending=not_started; else
        kafka_state=$(site_python -c 'import json,sys; from pathlib import Path; sys.path.insert(0,sys.argv[1]); from site_update import kafka_initialization_state; print(kafka_initialization_state(Path(sys.argv[2]),json.load(open(sys.argv[3]))))' "$TOOL_DIR" "$SITE" "$RECEIPT/draft.json")
        [ "$kafka_state" != started ] || { printf '%s\n' 'kafka_initialization_incomplete' >&2; exit 2; }
        docker --context "$DOCKER_CONTEXT" ps -q --filter "label=com.docker.compose.project=$project" \
            --filter label=com.docker.compose.service=kafka > "$RECEIPT/kafka.ids"
        if [ ! -s "$RECEIPT/kafka.ids" ]; then pending=not_started; fi
        if [ -z "$pending" ] && [ ! -f "$SITE/receipts/initialized.json" ] && [ "$kafka_state" != complete ]; then pending=not_initialized; fi
    fi
fi
if [ -n "$pending" ]; then
    printf 'PENDING Kafka: %s\n' "$pending"
    printf 'pending\t%s\n' "$pending" > "$RECEIPT/kafka-result.tsv"
else
    KAFKA_TIMEOUT=; KAFKA_NETWORK=
    for config_path in "$TOOL_DIR/initialization-runtime.env" "$RUNTIME"; do
        while IFS='=' read -r key value || [ -n "$key" ]; do
            if [ "$key" = KAFKA_CHECK_TIMEOUT_SECONDS ]; then KAFKA_TIMEOUT=$value; fi
            if [ "$key" = KAFKA_CHECK_NETWORK ]; then KAFKA_NETWORK=$value; fi
        done < "$config_path"
    done
    [ -n "$KAFKA_TIMEOUT" ] && [ -n "$KAFKA_NETWORK" ] || { printf '%s\n' 'kafka_check_runtime_required' >&2; exit 2; }
    image=$(site_python -c 'import json,sys; print(json.load(open(sys.argv[1]))["images"]["fusion"]["tag"])' "$MEDIA/manifest.json")
    network=$KAFKA_NETWORK
    if [ -z "$FRESH" ] && docker --context "$DOCKER_CONTEXT" network inspect "$project"_default >/dev/null 2>&1; then network="$project"_default; fi
    set --
    if [ -d "$SITE/config" ]; then set -- -v "$SITE/config:/app/config:ro"; fi
    docker --context "$DOCKER_CONTEXT" run --rm --interactive --pull never --read-only --network "$network" \
        --user "$(id -u):$(id -g)" --env PYTHONDONTWRITEBYTECODE=1 --tmpfs /tmp \
        -v "$RECEIPT:/probe:ro" "$@" \
        --entrypoint python "$image" - kafka-group "$KAFKA_TIMEOUT" /probe/kafka.json configured \
        < "$TOOL_DIR/site_probe.py" > "$RECEIPT/kafka-metadata.out" 2> "$RECEIPT/kafka-metadata.err"
    printf '%s\n' passed > "$RECEIPT/kafka-result.tsv"
    printf '%s\n' 'PASS Kafka: configured topics and partitions'
fi
current=model-input
wizard --phase model
site_python "$TOOL_DIR/site_models.py" --draft "$RECEIPT/draft.json" --receipt "$RECEIPT" \
    > "$RECEIPT/model-prepare.out" 2> "$RECEIPT/model-prepare.err"
current=model-checks
model_mode=$(cat "$RECEIPT/model-mode")
pending=
if [ "$model_mode" = bundled ]; then
    if [ -n "$FRESH" ]; then pending=not_started; else
        docker --context "$DOCKER_CONTEXT" ps -q --filter "label=com.docker.compose.project=$project" \
            --filter label=com.docker.compose.service=litellm > "$RECEIPT/model.ids"
        if [ ! -s "$RECEIPT/model.ids" ]; then pending=not_started; fi
    fi
fi
MODEL_TIMEOUT=; MODEL_NETWORK=
for config_path in "$TOOL_DIR/initialization-runtime.env" "$RUNTIME"; do
    while IFS='=' read -r key value || [ -n "$key" ]; do
        if [ "$key" = MODEL_CHECK_TIMEOUT_SECONDS ]; then MODEL_TIMEOUT=$value; fi
        if [ "$key" = MODEL_CHECK_NETWORK ]; then MODEL_NETWORK=$value; fi
    done < "$config_path"
done
[ -n "$MODEL_TIMEOUT" ] && [ -n "$MODEL_NETWORK" ] || { printf '%s\n' 'model_check_runtime_required' >&2; exit 2; }
image=$(site_python -c 'import json,sys; print(json.load(open(sys.argv[1]))["images"]["investigation-http"]["tag"])' "$MEDIA/manifest.json")
network=$MODEL_NETWORK
if [ -z "$FRESH" ] && docker --context "$DOCKER_CONTEXT" network inspect "$project"_default >/dev/null 2>&1; then network="$project"_default; fi
model_stage=configured
if [ -n "$pending" ]; then model_stage=pending-gateway; fi
docker --context "$DOCKER_CONTEXT" run --rm --interactive --pull never --read-only --network "$network" \
    --user "$(id -u):$(id -g)" --env PYTHONDONTWRITEBYTECODE=1 --tmpfs /tmp \
    -v "$RECEIPT:/probe:ro" \
    --entrypoint python "$image" - model-group "$MODEL_TIMEOUT" /probe/model.json "$model_stage" \
    < "$TOOL_DIR/site_probe.py" > "$RECEIPT/model-checks.out" 2> "$RECEIPT/model-checks.err"
printf '%s\n' 'PASS model provider and tokenizer'
if [ -n "$pending" ]; then
    printf 'PENDING model gateway: %s\n' "$pending"
    printf 'pending\t%s\n' "$pending" > "$RECEIPT/model-result.tsv"
else
    printf '%s\n' 'PASS model gateway'
    printf '%s\n' passed > "$RECEIPT/model-result.tsv"
fi
current=knowledge-input
wizard --phase knowledge
site_python "$TOOL_DIR/site_knowledge.py" --draft "$RECEIPT/draft.json" --receipt "$RECEIPT" \
    > "$RECEIPT/knowledge-prepare.out" 2> "$RECEIPT/knowledge-prepare.err"
knowledge_mode=$(cat "$RECEIPT/knowledge-mode")
if [ "$knowledge_mode" = enabled ]; then
    current=knowledge-checks
    set --
    if [ -d "$SITE/config" ]; then set -- -v "$SITE/config:/app/config:ro"; fi
    # Reuse the selected application image/network; Python-only rendering never networks.
    # The native client performs one embedding inference and reads collection metadata.
    if docker --context "$DOCKER_CONTEXT" run --rm --interactive --pull never --read-only --network "$network" \
        --user "$(id -u):$(id -g)" --env PYTHONDONTWRITEBYTECODE=1 --tmpfs /tmp \
        -v "$RECEIPT:/probe:ro" "$@" \
        --entrypoint python "$image" - knowledge-group "$MODEL_TIMEOUT" /probe/knowledge.json knowledge \
        < "$TOOL_DIR/site_probe.py" > "$RECEIPT/knowledge-checks.out" 2> "$RECEIPT/knowledge-checks.err"; then
        printf '%s\n' passed > "$RECEIPT/knowledge-result.tsv"
        printf '%s\n' 'PASS knowledge embedding and existing collection'
    else
        code=$?
        if [ "$code" -ne 3 ]; then exit "$code"; fi
        printf 'pending\tpending_index\n' > "$RECEIPT/knowledge-result.tsv"
        printf '%s\n' 'PENDING knowledge: pending_index; no collection was created'
    fi
fi
current=graph-input
wizard --phase graph
site_python "$TOOL_DIR/site_graph.py" --draft "$RECEIPT/draft.json" --receipt "$RECEIPT" \
    > "$RECEIPT/graph-prepare.out" 2> "$RECEIPT/graph-prepare.err"
graph_mode=$(cat "$RECEIPT/graph-mode")
if [ "$graph_mode" = enabled ]; then
    current=graph-checks
    GRAPH_TIMEOUT=$(cat "$RECEIPT/graph-timeout")
    # Use only the native isolated read session; no graph initialization or writes.
    docker --context "$DOCKER_CONTEXT" run --rm --interactive --pull never --read-only --network "$network" \
        --user "$(id -u):$(id -g)" --env PYTHONDONTWRITEBYTECODE=1 --tmpfs /tmp \
        -v "$RECEIPT:/probe:ro" \
        --entrypoint python "$image" - graph-group "$GRAPH_TIMEOUT" /probe/graph.json graph \
        < "$TOOL_DIR/site_probe.py" > "$RECEIPT/graph-checks.out" 2> "$RECEIPT/graph-checks.err"
    printf '%s\n' passed > "$RECEIPT/graph-result.tsv"
    printf '%s\n' 'PASS graph: read connection only; graph data not checked'
fi
current=remaining-configuration
wizard --phase remaining
if [ -n "${CANDIDATE_ROOT:-}" ]; then site_origin_check "$CANDIDATE_ROOT/site" yes; fi
current=configured-checks
sh "$TOOL_DIR/check-site.sh" --site "$SITE" --runtime-config "$RUNTIME" --stage configured
current=complete
