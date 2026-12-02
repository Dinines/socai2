#!/bin/sh
set -eu
umask 077
TOOL_DIR=$(CDPATH= cd -- "$(dirname -- "$0")" && pwd -P)
MEDIA=$(CDPATH= cd -- "$TOOL_DIR/.." && pwd -P)
. "$TOOL_DIR/site-tools.sh"
site_tools_init "$@" || { printf '%s\n' 'check_prerequisites_failed' >&2; exit 2; }
[ -d "$SITE/receipts" ] || { printf '%s\n' 'site_not_configured' >&2; exit 2; }
site_origin_check "$SITE" no
RECEIPT=$(mktemp -d "$SITE/receipts/site-check-XXXXXX")
current=configuration
finish() {
    code=$?
    # Native Compose interpolation contains credentials; retain only its check result.
    rm -f "$RECEIPT/compose.json"
    printf '%s\t%s\n' "$current" "$code" > "$RECEIPT/exit.tsv"
    if [ "$code" -eq 3 ] && [ "$current" = knowledge ]; then
        printf 'check_pending: knowledge/pending_index; private receipt: %s\n' "$RECEIPT" >&2
    elif [ "$code" -ne 0 ]; then
        if [ -t 2 ]; then printf '\033[31m'; fi
        printf 'check_failed: %s; private receipt: %s\n' "$current" "$RECEIPT" >&2
        if [ -t 2 ]; then printf '\033[0m'; fi
    fi
}
trap finish EXIT
site_python "$TOOL_DIR/site_check_plan.py" --site "$SITE" --stage "$STAGE" --receipt "$RECEIPT" \
    > "$RECEIPT/configuration.out" 2> "$RECEIPT/configuration.err"
# Export only verified Compose interpolation inputs, quoted by the file helper.
. "$RECEIPT/environment.sh"
site_compose config --format json > "$RECEIPT/compose.json" 2> "$RECEIPT/compose.err"
site_python "$TOOL_DIR/site_check_plan.py" --site "$SITE" --stage "$STAGE" --receipt "$RECEIPT" --check-compose \
    > "$RECEIPT/compose-check.out" 2> "$RECEIPT/compose-check.err"
rm -f "$RECEIPT/compose.json"
TAB=$(printf '\t')
while IFS="$TAB" read -r name service dependency init_required timeout endpoint; do
    current=$name
    pending=
    if [ "$dependency" != - ]; then
        site_compose ps --status running -q "$dependency" > "$RECEIPT/$name.container" 2> "$RECEIPT/$name.container.err"
        if [ ! -s "$RECEIPT/$name.container" ]; then pending=not_started; fi
        if [ -z "$pending" ] && [ "$init_required" = yes ] && [ ! -f "$SITE/receipts/initialized.json" ]; then pending=not_initialized; fi
    fi
    if [ -n "$pending" ]; then
        printf '%s\tpending\t%s\n' "$name" "$pending" >> "$RECEIPT/checks.tsv"
        printf 'PENDING %s: %s\n' "$name" "$pending"
        [ "$STAGE" = configured ] || exit 2
        continue
    fi
    if site_compose run --rm --no-deps -T --entrypoint python "$service" - "$name" "$timeout" "$endpoint" "$STAGE" \
        < "$TOOL_DIR/site_probe.py" > "$RECEIPT/$name.out" 2> "$RECEIPT/$name.err"; then
        printf '%s\tpassed\n' "$name" >> "$RECEIPT/checks.tsv"
        if [ "$name" = knowledge ] && [ "$STAGE" = configured ]; then
            printf '%s\n' 'PASS knowledge: saved native profile only; no inference or collection check'
        elif [ "$name" = graph ] && [ "$STAGE" = configured ]; then
            printf '%s\n' 'PASS graph: saved native profile only; no connection or graph-data check'
        else
            printf 'PASS %s\n' "$name"
        fi
    else
        code=$?
        if [ "$name" = knowledge ] && [ "$code" -eq 3 ]; then
            printf '%s\tpending\tpending_index\n' "$name" >> "$RECEIPT/checks.tsv"
            printf 'PENDING %s: pending_index\n' "$name"
            # Explicit connection checks do not certify an index that is absent.
            exit 3
        fi
        printf '%s\tfailed\t%s\n' "$name" "$code" >> "$RECEIPT/checks.tsv"
        exit "$code"
    fi
done < "$RECEIPT/checks-plan.tsv"
current=complete
printf 'Checks completed; pending items are not verified. Receipt: %s\n' "$RECEIPT"
