#!/bin/sh
# Fixed fresh-install workflow. Docker/Compose/clients run on the host only.
set -eu
umask 077
DEPLOYMENT=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
MEDIA=$(CDPATH= cd -- "$DEPLOYMENT/.." && pwd -P)
RUNTIME=$DEPLOYMENT/initialization-runtime.env
SITE=
COMPONENT=all
while [ "$#" -gt 0 ]; do
    case "$1" in
        --site) SITE=${2:?missing site}; shift 2 ;;
        --runtime-config) RUNTIME=${2:?missing runtime configuration}; shift 2 ;;
        --component) COMPONENT=${2:?missing component}; shift 2 ;;
        --help) printf '%s\n' 'initialize.sh --site ABSOLUTE_SITE [--runtime-config FILE] [--component all|postgres|clickhouse|kafka]'; exit 0 ;;
        *) printf '%s\n' 'Unknown argument; use --help.' >&2; exit 2 ;;
    esac
done
case "$COMPONENT" in all|postgres|clickhouse|kafka) ;; *) printf '%s\n' 'Unknown component.' >&2; exit 2 ;; esac
case "$SITE" in /*) ;; *) printf '%s\n' 'Select an absolute site directory.' >&2; exit 2 ;; esac
SITE=$(CDPATH= cd -- "$SITE" && pwd -P)
test -d "$SITE/receipts"
RECEIPT=$(mktemp -d "$SITE/receipts/initialize-shell.XXXXXXXX")
STAGE=prerequisites
finish_status() {
    code=$?
    trap - EXIT
    printf 'stage=%s\nexit_code=%s\n' "$STAGE" "$code" >"$RECEIPT/status"
    if [ "$code" -eq 0 ]; then
        if [ "$COMPONENT" = postgres ]; then
            printf 'PostgreSQL initialized; other stores unchanged; private receipts: %s\n' "$RECEIPT"
        elif [ "$COMPONENT" = clickhouse ]; then
            printf 'ClickHouse initialized; other stores unchanged; private receipts: %s\n' "$RECEIPT"
        elif [ "$COMPONENT" = kafka ]; then
            printf 'Kafka topics created and summaries checked; health and external access require separate checks; private receipts: %s\n' "$RECEIPT"
        else
            printf 'Fresh stores initialized; private receipts: %s\n' "$RECEIPT"
        fi
    else
        printf 'Stopped at %s (exit %s); private receipts: %s\n' "$STAGE" "$code" "$RECEIPT" >&2
    fi
    exit "$code"
}
trap finish_status EXIT
trap 'exit 130' INT
trap 'exit 143' TERM
step() {
    STAGE=$1
    shift
    printf '%s\n' "$STAGE" >"$RECEIPT/current-stage"
    if "$@" >"$RECEIPT/$STAGE.out" 2>"$RECEIPT/$STAGE.err"; then
        printf '0\n' >"$RECEIPT/$STAGE.status"
    else
        code=$?
        printf '%s\n' "$code" >"$RECEIPT/$STAGE.status"
        exit "$code"
    fi
}
prerequisites() {
    test "$(uname -s)" = Linux || { printf '%s\n' 'Linux host required.' >&2; return 2; }
    test "$(uname -m)" = x86_64 || { printf '%s\n' 'x86-64 host required.' >&2; return 2; }
    command -v docker >/dev/null || { printf '%s\n' 'Host Docker required.' >&2; return 2; }
    test -r "$RUNTIME" || { printf '%s\n' 'Runtime configuration required.' >&2; return 2; }
    case "$SITE$MEDIA$RUNTIME" in *','*) printf '%s\n' 'Mount paths cannot contain commas.' >&2; return 2 ;; esac
}
step prerequisites prerequisites
RUNTIME=$(CDPATH= cd -- "$(dirname -- "$RUNTIME")" && pwd -P)/$(basename -- "$RUNTIME")
# Bootstrap only these two literal, non-secret values. Python validates all keys.
PYTHON_IMAGE=$(sed -n 's/^PYTHON_IMAGE=//p' "$RUNTIME")
DOCKER_CONTEXT=$(sed -n 's/^DOCKER_CONTEXT=//p' "$RUNTIME")
case "$PYTHON_IMAGE$DOCKER_CONTEXT" in ''|*[!a-zA-Z0-9_.:/@+-]*) exit 2 ;; esac
test -n "$PYTHON_IMAGE"
test -n "$DOCKER_CONTEXT"
unset DOCKER_HOST DOCKER_TLS_VERIFY DOCKER_CERT_PATH DOCKER_API_VERSION
docker_host() { docker --context "$DOCKER_CONTEXT" "$@"; }
step docker-version docker_host version
step compose-version docker_host compose version
step docker-context docker_host context inspect "$DOCKER_CONTEXT" --format '{{.Endpoints.docker.Host}}'
case "$(cat "$RECEIPT/docker-context.out")" in unix:///*) ;; *) STAGE=local-docker-required; exit 2 ;; esac
step python-image docker_host image inspect --format '{{.Os}}/{{.Architecture}}' "$PYTHON_IMAGE"
test "$(cat "$RECEIPT/python-image.out")" = linux/amd64
files() {
    docker_host run --rm --pull never --platform linux/amd64 --network none --read-only \
        --user "$(id -u):$(id -g)" \
        --mount "type=bind,src=$MEDIA,dst=$MEDIA,readonly" \
        --mount "type=bind,src=$SITE,dst=$SITE" \
        --mount "type=bind,src=$RUNTIME,dst=/run/initialization-runtime.env,readonly" \
        "$PYTHON_IMAGE" python -B "$DEPLOYMENT/initialize_files.py" "$1" \
        --site "$SITE" --receipt "$RECEIPT" --runtime-config /run/initialization-runtime.env --component "$COMPONENT"
}
step render-files files prepare
# This file contains only Python shlex-quoted exports from validated site fields.
# It binds Compose interpolation instead of inheriting another site's variables.
. "$RECEIPT/environment.sh"
if [ "$COMPONENT" != all ]; then
    TOOL_DIR=$DEPLOYMENT
    SITE_PARENT=$(dirname -- "$SITE")
    . "$TOOL_DIR/site-tools.sh"
    step site-origin site_origin_check "$SITE" no
fi
dc() {
    [ "${SOCAI2_KAFKA_COMPOSE_OVERRIDE+x}" = x ] || { printf '%s\n' 'verified_compose_selection_required' >&2; return 2; }
    if [ -n "$SOCAI2_KAFKA_COMPOSE_OVERRIDE" ]; then
        [ "$SOCAI2_KAFKA_COMPOSE_OVERRIDE" = "$DEPLOYMENT/compose.kafka-public.yaml" ] \
            && [ -f "$SOCAI2_KAFKA_COMPOSE_OVERRIDE" ] || { printf '%s\n' 'selected_compose_override_missing_or_invalid' >&2; return 2; }
        set -- -f "$SOCAI2_KAFKA_COMPOSE_OVERRIDE" "$@"
    fi
    docker_host compose --env-file "$SITE/compose.env" -f "$DEPLOYMENT/compose.yaml" "$@"
}
step compose-config dc config --quiet
services='postgres clickhouse kafka'
if [ "$COMPONENT" != all ]; then services=$COMPONENT; fi
for service in $services; do
    step "$service-container" dc ps -q "$service"
    container=$(cat "$RECEIPT/$service-container.out")
    test -n "$container"
    step "$service-identity" docker_host inspect --format '{{index .Config.Labels "com.docker.compose.project"}}/{{index .Config.Labels "com.docker.compose.service"}}' "$container"
    if [ "$(cat "$RECEIPT/$service-identity.out")" != "$INIT_PROJECT/$service" ]; then
        STAGE=$service-project-mismatch
        exit 2
    fi
done
if [ "$COMPONENT" != all ]; then
    step "$COMPONENT-compose-source" docker_host inspect --format '{{index .Config.Labels "com.docker.compose.project.config_files"}}' "$container"
    step "$COMPONENT-source-check" files check-origin
fi
pg() { dc exec -T postgres psql -XwAtq -v ON_ERROR_STOP=1 -U "$INIT_OWNER" -d "$1"; }
ch() {
    dc exec -T clickhouse sh -ec 'exec clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --multiquery "$@"' sh "$@"
}
kafka() { dc exec -T kafka kafka-topics --bootstrap-server "$INIT_BROKER" "$@"; }
SQL=$RECEIPT/sql
if [ "$COMPONENT" = all ] || [ "$COMPONENT" = postgres ]; then
    step check-pg-empty pg postgres <"$SQL/check-pg-empty.sql"
fi
if [ "$COMPONENT" = all ] || [ "$COMPONENT" = clickhouse ]; then
    step check-lake-empty ch <"$SQL/check-lake-empty.sql"
fi
if [ "$COMPONENT" = all ] || [ "$COMPONENT" = kafka ]; then
    step check-topics-empty kafka --list
fi
step check-empty files check-empty
step initialization-start files begin
if [ "$COMPONENT" = all ] || [ "$COMPONENT" = postgres ]; then
    step create-fresh-databases pg postgres <"$SQL/create-fresh-databases.sql"
    step ueba-grants pg "$INIT_UEBA" <"$SQL/ueba-grants.sql"
    for name in initialize-current business-identity-and-grants fusion-support fusion-dead-letter-coordinates verify-investigation; do
        step "$name" pg "$INIT_DATABASE" <"$SQL/$name.sql"
    done
    step verify-pg-databases pg postgres <"$SQL/verify-pg-databases.sql"
fi
if [ "$COMPONENT" = postgres ]; then
    step finish-readback files finish
    STAGE=postgres-complete
    exit 0
fi
if [ "$COMPONENT" = all ] || [ "$COMPONENT" = kafka ]; then
    index=0
    for topic in "$INIT_TOPIC_0" "$INIT_TOPIC_1" "$INIT_TOPIC_2" "$INIT_TOPIC_3"; do
        step "create-topic-$index" kafka --topic "$topic" --create --partitions "$INIT_PARTITIONS" --replication-factor "$INIT_REPLICAS" < /dev/null
        step "describe-topic-$index" kafka --topic "$topic" --describe
        index=$((index + 1))
    done
fi
if [ "$COMPONENT" = kafka ]; then
    step finish-readback files finish
    STAGE=kafka-complete
    exit 0
fi
for name in create-lake-schema create-lake-auxiliary apply-lake-migrations verify-lake-columns verify-lake-layout; do
    step "$name" ch <"$SQL/$name.sql"
done
step render-lake-ast files render-lake-ast
for query in "$SQL"/lake-ast-*.sql; do
    name=${query##*/}
    step "${name%.sql}" ch --format JSONEachRow <"$query"
done
step check-lake-schema files check-lake
for name in record-lake-migrations lake-application-accounts verify-lake-tables verify-lake-migrations verify-lake-users; do
    step "$name" ch <"$SQL/$name.sql"
done
step finish-readback files finish
if [ "$COMPONENT" = clickhouse ]; then STAGE=clickhouse-complete; else STAGE=complete; fi
