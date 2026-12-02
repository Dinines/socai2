#!/bin/sh
# Shared host prerequisites and file-only Python invocation for the two site tools.
site_tools_init() {
    unset SOCAI2_KAFKA_COMPOSE_OVERRIDE
    SITE=; RUNTIME=; STAGE=configured; CONFIG_INPUT=
    while [ "$#" -gt 0 ]; do
        case "$1" in
            --site) [ "$#" -ge 2 ] || return 2; SITE=$2; shift 2 ;;
            --runtime-config) [ "$#" -ge 2 ] || return 2; RUNTIME=$2; shift 2 ;;
            --stage) [ "$#" -ge 2 ] || return 2; STAGE=$2; shift 2 ;;
            --config) [ "$#" -ge 2 ] || return 2; CONFIG_INPUT=$2; shift 2 ;;
            *) printf '%s\n' 'invalid_site_tool_argument' >&2; return 2 ;;
        esac
    done
    case "$SITE" in /*) ;; *) printf '%s\n' 'absolute_site_required' >&2; return 2 ;; esac
    case "$STAGE" in configured|storage|model|knowledge|graph|services) ;; *) return 2 ;; esac
    [ "$(uname -s)/$(uname -m)" = Linux/x86_64 ] || { printf '%s\n' 'linux_x86_64_required' >&2; return 2; }
    command -v docker >/dev/null 2>&1 || return 2
    SITE_PARENT=$(CDPATH= cd -- "$(dirname -- "$SITE")" && pwd -P) || return 2
    SITE="$SITE_PARENT/$(basename -- "$SITE")"
    case "$SITE/" in "$MEDIA/"*) printf '%s\n' 'site_must_be_outside_media' >&2; return 2 ;; esac
    if [ -n "$CONFIG_INPUT" ]; then
        case "$CONFIG_INPUT" in /*) ;; *) return 2 ;; esac
        [ -f "$CONFIG_INPUT" ] || return 2
    fi
    [ -n "$RUNTIME" ] || RUNTIME="$TOOL_DIR/initialization-runtime.env"
    [ -f "$RUNTIME" ] || return 2
    PYTHON_IMAGE=; PYTHON_VERSION=; DOCKER_CONTEXT=
    while IFS='=' read -r key value || [ -n "$key" ]; do
        case "$key" in
            PYTHON_IMAGE) PYTHON_IMAGE=$value ;;
            PYTHON_VERSION) PYTHON_VERSION=$value ;;
            DOCKER_CONTEXT) DOCKER_CONTEXT=$value ;;
        esac
    done < "$RUNTIME"
    [ -n "$PYTHON_IMAGE" ] && [ -n "$PYTHON_VERSION" ] && [ -n "$DOCKER_CONTEXT" ] || return 2
    docker --context "$DOCKER_CONTEXT" version >/dev/null 2>&1 || return 2
    docker --context "$DOCKER_CONTEXT" compose version >/dev/null 2>&1 || return 2
    socket=$(docker --context "$DOCKER_CONTEXT" context inspect --format '{{.Endpoints.docker.Host}}') || return 2
    case "$socket" in unix://*) ;; *) printf '%s\n' 'local_docker_context_required' >&2; return 2 ;; esac
    platform=$(docker --context "$DOCKER_CONTEXT" image inspect --format '{{.Os}}/{{.Architecture}}' "$PYTHON_IMAGE") || return 2
    [ "$platform" = linux/amd64 ] || return 2
    site_python -c 'import sys; sys.exit(".".join(map(str,sys.version_info[:3])) != sys.argv[1])' "$PYTHON_VERSION" || return 2
}

site_python() {
    docker --context "$DOCKER_CONTEXT" run --rm --pull never --network none --read-only \
        --user "$(id -u):$(id -g)" --env PYTHONDONTWRITEBYTECODE=1 --tmpfs /tmp \
        -v "$MEDIA:$MEDIA:ro" -v "$SITE_PARENT:$SITE_PARENT:rw" \
        --entrypoint python "$PYTHON_IMAGE" "$@"
}

site_compose() {
    [ "${SOCAI2_KAFKA_COMPOSE_OVERRIDE+x}" = x ] || { printf '%s\n' 'verified_compose_selection_required' >&2; return 2; }
    if [ -n "$SOCAI2_KAFKA_COMPOSE_OVERRIDE" ]; then
        [ "$SOCAI2_KAFKA_COMPOSE_OVERRIDE" = "$TOOL_DIR/compose.kafka-public.yaml" ] \
            && [ -f "$SOCAI2_KAFKA_COMPOSE_OVERRIDE" ] || { printf '%s\n' 'selected_compose_override_missing_or_invalid' >&2; return 2; }
        set -- -f "$SOCAI2_KAFKA_COMPOSE_OVERRIDE" "$@"
    fi
    docker --context "$DOCKER_CONTEXT" compose --env-file "$SITE/compose.env" \
        -f "$TOOL_DIR/compose.yaml" "$@"
}

site_origin_check() {
    source=$1
    fresh=$2
    ORIGIN_RECEIPT=$(mktemp -d "$SITE_PARENT/.site-origin-XXXXXX")
    project=$(site_python "$TOOL_DIR/site_ownership.py" --site "$SITE" --source "$source" --receipt "$ORIGIN_RECEIPT" --project-only) || return 2
    docker --context "$DOCKER_CONTEXT" ps -aq --filter "label=com.docker.compose.project=$project" > "$ORIGIN_RECEIPT/containers.ids" 2> "$ORIGIN_RECEIPT/containers.err" || return 2
    if [ -s "$ORIGIN_RECEIPT/containers.ids" ]; then
        # IDs originate only from Docker, and never contain shell syntax.
        ids=$(cat "$ORIGIN_RECEIPT/containers.ids")
        docker --context "$DOCKER_CONTEXT" inspect --format '{"Id":{{json .Id}},"Config":{"Labels":{{json .Config.Labels}}},"Mounts":{{json .Mounts}},"State":{"Status":{{json .State.Status}}}}' $ids > "$ORIGIN_RECEIPT/containers.jsonl" 2>> "$ORIGIN_RECEIPT/containers.err" || return 2
    else : > "$ORIGIN_RECEIPT/containers.jsonl"; fi
    docker --context "$DOCKER_CONTEXT" volume ls --format '{{json .}}' > "$ORIGIN_RECEIPT/volumes.jsonl" 2> "$ORIGIN_RECEIPT/volumes.err" || return 2
    docker --context "$DOCKER_CONTEXT" network ls --format '{{json .}}' > "$ORIGIN_RECEIPT/networks.jsonl" 2> "$ORIGIN_RECEIPT/networks.err" || return 2
    if [ "$fresh" = yes ]; then set -- --fresh --place; else set --; fi
    site_python "$TOOL_DIR/site_ownership.py" --site "$SITE" --source "$source" --receipt "$ORIGIN_RECEIPT" "$@" \
        > "$ORIGIN_RECEIPT/check.out" 2> "$ORIGIN_RECEIPT/check.err" || { printf 'site_ownership_failed; private receipt: %s\n' "$ORIGIN_RECEIPT" >&2; return 2; }
}
