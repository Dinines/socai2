#!/bin/bash
set -Eeuo pipefail
record() { printf "%s\t%s\t%s\n" "$(date -u +%FT%TZ)" "$1" "$STEP"; }
trap 'rc=$?; printf "%s\tSTOP\t%s\tline=%s\texit=%s\n" "$(date -u +%FT%TZ)" "$STEP" "$LINENO" "$rc" >&2' ERR
STEP=01-target
record START
# step 01-target
set -euo pipefail
umask 077
PROJECT=socai2-42-empty-01
ROOT="$HOME/$PROJECT"
SITE="$ROOT/site"
INPUT="$ROOT/site-input.json"
HTTP_PORT=28024
VIEWER_PORT=14177
MEDIA="$HOME/socai2-delivery-20261130-amd64-shell-01"
KIT="$HOME/socai2-python-3.11.17-linux-amd64-v2"
PY_IMAGE=socai2-offline/python:3.11.17-amd64
test "$(uname -s)/$(uname -m)" = Linux/x86_64
docker version --format '{{.Server.Version}}'
docker compose version
test "$(docker context inspect --format '{{.Endpoints.docker.Host}}' "$(docker context show)" | cut -d: -f1)" = unix
record PASS
STEP=02-empty-project
record START
# step 02-empty-project
test "$PROJECT" != socai2-42
test ! -e "$ROOT"
test -z "$(docker ps -aq --filter "label=com.docker.compose.project=$PROJECT")"
test -z "$(docker volume ls -q --filter "label=com.docker.compose.project=$PROJECT")"
test -z "$(docker network ls -q --filter "label=com.docker.compose.project=$PROJECT")"
# Docker 也可能有未贴项目标签的同名资源。
for v in pg-data redis-data ch-data zk-data zk-log zk-secrets kafka-data kafka-secrets; do
  if docker volume inspect "${PROJECT}_$v" >/dev/null 2>&1; then exit 1; fi
done
if docker network inspect "${PROJECT}_default" >/dev/null 2>&1; then exit 1; fi
sockets=$(ss -H -ltn)
published=$(docker ps --format '{{.Ports}}')
for p in "$HTTP_PORT" "$VIEWER_PORT"; do
  if awk -v p="$p" '$4 ~ (":"p"$") {used=1} END {exit !used}' <<<"$sockets"; then exit 1; fi
  if grep -Eq ":$p->" <<<"$published"; then exit 1; fi
done
record PASS
STEP=03-media
record START
# step 03-media
test -f "$MEDIA/deployment/initialize.sh"
test -f "$MEDIA/deployment/initialization-runtime.env"
test -f "$MEDIA/deployment/initialize_files.py"
(cd "$MEDIA" && sha256sum -c SHA256SUMS)
if [ ! -d "$KIT" ]; then
  (cd "$HOME" && tar -xf socai2-python-3.11.17-linux-amd64-offline-v2.tar)
fi
(cd "$KIT" && sha256sum -c SHA256SUMS)
docker image load -i "$MEDIA/images.tar"
docker image load -i "$KIT/python-3.11.17-linux-amd64.tar.gz"
test "$(docker image inspect --format '{{.Os}}/{{.Architecture}}' "$PY_IMAGE")" = linux/amd64
docker run --rm --pull never --platform linux/amd64 --network none --read-only \
  "$PY_IMAGE" python -B -c 'import platform,sys; print(platform.python_version(), platform.machine()); sys.exit((platform.python_version(), platform.machine()) != ("3.11.17","x86_64"))'
record PASS
STEP=04-template
record START
# step 04-template
mkdir -m 700 "$ROOT"
cp "$MEDIA/deployment/site.example.json" "$INPUT"
chmod 600 "$INPUT"
site_python() {
  docker run --rm -i --pull never --platform linux/amd64 --network none --read-only \
    --user "$(id -u):$(id -g)" \
    --mount "type=bind,src=$MEDIA,dst=$MEDIA,readonly" \
    --mount "type=bind,src=$ROOT,dst=$ROOT" "$PY_IMAGE" python -B "$@"
}
record PASS
STEP=04b-42-values
record START
# step 04b-42-values
ORIGINAL="$HOME/socai2-42-site/site.json"
docker run --rm -i --pull never --platform linux/amd64 --network none --read-only \
  --user "$(id -u):$(id -g)" --mount "type=bind,src=$ORIGINAL,dst=/original.json,readonly" \
  --mount "type=bind,src=$ROOT,dst=$ROOT" "$PY_IMAGE" python -B - \
  "$INPUT" "$PROJECT" "$HTTP_PORT" "$VIEWER_PORT" <<'PY'
import json, sys
from pathlib import Path
from urllib.parse import urlsplit
path = Path(sys.argv[1])
new = json.loads(path.read_bytes())
old = json.loads(Path("/original.json").read_bytes())
assert old["project"] == "socai2-42" and sys.argv[2] != old["project"]
for key in ("api_base", "served_model", "tokenizer_url", "context_tokens"):
    new["model"][key] = old["model"][key]
assert all(urlsplit(new["model"][k]).hostname == "192.168.1.43" for k in ("api_base", "tokenizer_url"))
new["credentials"]["upstream_api_key"] = old["credentials"]["upstream_api_key"]
new.update(project=sys.argv[2], http_port=int(sys.argv[3]), workbench_port=int(sys.argv[4]),
           source_namespace=sys.argv[2], dispatch_namespace=sys.argv[2])
new["connections"]["kafka"]["groups"] = {k: sys.argv[2] + "-" + k for k in ("fusion", "ueba")}
path.write_text(json.dumps(new, indent=2, ensure_ascii=False) + "\n")
PY
record PASS
STEP=05-site-config
record START
# step 05-site-config
site_python "$MEDIA/deployment/configure.py" --config "$INPUT" --site "$SITE"
dc() { docker compose -p "$PROJECT" --env-file "$SITE/compose.env" -f "$MEDIA/deployment/compose.yaml" "$@"; }
dc config --quiet
dc config --services
test "$(stat -c %a "$SITE/site.json")" = 600
for role in lake_reader lake_writer; do
  test "$(stat -c %a "$SITE/clickhouse-access/$role.env")" = 600
done
record PASS
STEP=06-infrastructure
record START
# step 06-infrastructure
start_one() {
  dc up -d --no-deps --no-build --pull never --wait --wait-timeout 240 "$1" &&
    dc ps --all "$1"
}
start_one postgres
dc exec -T postgres sh -ec 'pg_isready -U "$POSTGRES_USER" -d postgres -t 5'
start_one redis
dc exec -T redis sh -ec 'test "$(redis-cli PING)" = PONG'
start_one clickhouse
dc exec -T clickhouse sh -ec 'test "$(clickhouse-client --user "$CLICKHOUSE_USER" --password "$CLICKHOUSE_PASSWORD" --query "SELECT 1")" = 1'
start_one zookeeper
dc exec -T zookeeper cub zk-ready localhost:2181 5
start_one kafka
dc exec -T kafka kafka-broker-api-versions --bootstrap-server kafka:9092 >/dev/null
record PASS
STEP=07-initialize
record START
# step 07-initialize
test ! -e "$SITE/receipts/initialization-start.json"
test ! -e "$SITE/receipts/initialized.json"
sh "$MEDIA/deployment/initialize.sh" --site "$SITE"
test -s "$SITE/receipts/initialized.json"
record PASS
STEP=08-application-connections
record START
# step 08-application-connections
probe() { local service=$1; shift; dc run --rm --no-deps -T --entrypoint python "$service" - "$@"; }
for svc in investigation-http fusion ueba; do
  printf 'CHECK PostgreSQL %s\n' "$svc"
  probe "$svc" "$svc" <<'PY'
import asyncio, os, sys
from urllib.parse import urlsplit, unquote
import asyncpg

async def check(key):
    url = os.environ[key].replace("postgresql+asyncpg://", "postgresql://", 1)
    parts = urlsplit(url)
    conn = await asyncpg.connect(url, timeout=6)
    try:
        actual = await conn.fetchrow("SELECT current_database(), current_user")
        assert tuple(actual) == (unquote(parts.path[1:]), unquote(parts.username))
        if key == "SOCAI2_CASE_DATABASE_URL":
            rows = await conn.fetch("""SELECT column_name, data_type, is_nullable,
                has_column_privilege(current_user, 'public.aisoc_dead_letters', column_name, 'INSERT')
                FROM information_schema.columns WHERE table_schema='public' AND table_name='aisoc_dead_letters'
                AND column_name IN ('topic_partition','kafka_offset')""")
            assert {tuple(r) for r in rows} == {("topic_partition","integer","YES",True),("kafka_offset","bigint","YES",True)}
    finally:
        await conn.close()
async def main():
    await check("DATABASE_URL")
    if sys.argv[1] == "investigation-http":
        await check("SOCAI2_CASE_DATABASE_URL")
asyncio.run(main())
PY
done
for svc in fusion dispatcher; do
  printf 'CHECK Redis %s\n' "$svc"
  probe "$svc" "$svc" <<'PY'
import os, sys
from pathlib import Path
from redis import Redis
url = os.environ["REDIS_URL"] if sys.argv[1] == "fusion" else Path("/run/secrets/analysis-redis-url").read_text().strip()
with Redis.from_url(url, socket_connect_timeout=5, socket_timeout=5) as client:
    assert client.ping() is True
PY
done
for svc in investigation-http fusion; do
  printf 'CHECK ClickHouse %s\n' "$svc"
  probe "$svc" <<'PY'
import os
from clickhouse_driver import Client
e = os.environ
c = Client(e["CLICKHOUSE_HOST"], port=int(e["CLICKHOUSE_PORT"]), database=e["CLICKHOUSE_DATABASE"],
           user=e["CLICKHOUSE_USER"], password=e["CLICKHOUSE_PASSWORD"], connect_timeout=5, send_receive_timeout=8)
try:
    assert c.execute("SELECT currentDatabase(), currentUser()") == [(e["CLICKHOUSE_DATABASE"],e["CLICKHOUSE_USER"])]
finally:
    c.disconnect()
PY
done
site_field() {
  site_python -c 'from pathlib import Path; import json,sys
x=json.loads(Path(sys.argv[1]).read_bytes())
for key in sys.argv[2:]: x=x[key]
print(x)' "$SITE/site.json" "$@"
}
broker=$(site_field connections kafka transport KAFKA_BOOTSTRAP_SERVERS)
for key in alerts.raw alerts.fused raw_events ueba.anomalies; do
  topic=$(site_field connections kafka topics "$key")
  dc exec -T kafka kafka-topics --bootstrap-server "$broker" --describe --topic "$topic"
done
record PASS
STEP=09-model-provider
record START
# step 09-model-provider
probe litellm <<'PY'
import json, os, urllib.request
e = os.environ
url = e["AISOC_LLM_API_BASE"].rstrip("/") + "/models"
model = e["AISOC_LLM_MODEL_DEEP"].removeprefix("openai/")
headers = {"Authorization":"Bearer " + e["OPENAI_API_KEY"]} if e.get("OPENAI_API_KEY") else {}
request = urllib.request.Request(url, headers=headers)
with urllib.request.build_opener(urllib.request.ProxyHandler({})).open(request, timeout=12) as r:
    assert model in {row["id"] for row in json.load(r)["data"]}
PY
start_one litellm
record PASS
STEP=10-investigation-model
record START
# step 10-investigation-model
probe dispatcher <<'PY'
import os, tomllib
from pathlib import Path
import httpx
e = os.environ
p = tomllib.loads(Path(e["SOCAI2_INVESTIGATION_POLICY"]).read_text())["model"]
assert (e["OPENAI_MODEL"],e["SOCAI2_MODEL_PROTOCOL"],e["SOCAI2_MODEL_SCHEMA_PROFILE"]) == (p["alias"],p["protocol"],p["schema_profile"])
with httpx.Client(timeout=10, trust_env=False) as c:
    r = c.get(e["OPENAI_BASE_URL"].rstrip("/")+"/models",headers={"Authorization":"Bearer "+e["OPENAI_API_KEY"]})
    r.raise_for_status()
    assert e["OPENAI_MODEL"] in {row["id"] for row in r.json()["data"]}
    t = p["tokenizer"]
    r = c.post(t["endpoint"],json={"model":t["served_model"],"prompt":"hello"})
    r.raise_for_status()
    data = r.json()
    assert type(data.get("count")) is int and data["count"] > 0 and data["max_model_len"] == p["context_tokens"]
    r = c.post(e["OPENAI_BASE_URL"].rstrip("/")+"/chat/completions",
               headers={"Authorization":"Bearer "+e["OPENAI_API_KEY"]},
               json={"model":e["OPENAI_MODEL"],"messages":[{"role":"user","content":"Reply with the single word OK."}],
                     "max_tokens":128,"temperature":0}, timeout=120)
    r.raise_for_status()
    assert (r.json()["choices"][0]["message"].get("content") or "").strip()
PY
record PASS
STEP=11-http
record START
# step 11-http
HTTP="http://127.0.0.1:$HTTP_PORT"
VIEWER="http://127.0.0.1:$VIEWER_PORT"
web_ok() { test "$(curl --noproxy '*' -sS --max-time 12 -o /dev/null -w '%{http_code}' "$1")" = 200; }
start_one investigation-http
web_ok "$HTTP/readyz"
web_ok "$HTTP/api/v1/socai2/alerts?limit=1"
curl --noproxy '*' -fsS --max-time 12 "$HTTP/api/v1/socai2/alerts?limit=1" |
  site_python -c 'import json,sys; p=json.load(sys.stdin); sys.exit(not (p["total"] == 0 and p["items"] == []))'
record PASS
STEP=12-ueba
record START
# step 12-ueba
start_one ueba
dc exec -T ueba python -c "import urllib.request as u; assert u.urlopen('http://127.0.0.1:8004/readyz',timeout=5).status == 200"
record PASS
STEP=13-fusion
record START
# step 13-fusion
start_one fusion
dc exec -T fusion python -c "import urllib.request as u; assert u.urlopen('http://127.0.0.1:8003/readyz',timeout=5).status == 200"
record PASS
STEP=14-dispatcher
record START
# step 14-dispatcher
start_one dispatcher
test "$(docker inspect -f '{{.State.Status}}' "$(dc ps -q dispatcher)")" = running
record PASS
STEP=15-workbench
record START
# step 15-workbench
start_one workbench
web_ok "$VIEWER/viewer/"
dc ps --all
record PASS
