#!/usr/bin/env bash
# Package only from a successful build and an approved private site directory.
set -euo pipefail
umask 077
[[ $# == 2 && ( $1 == 42 || $1 == local ) ]] || {
    echo 'Usage: bash package.sh {42|local} /path/to/private-site' >&2
    exit 2
}
site=$(realpath -e "$2")
cd -- "$(dirname -- "$0")"
base=$PWD
source "build/$1.conf"
for name in 001_bdw.sql command.json; do
    [[ -s "$site/$name" && -f "$site/$name" && ! -L "$site/$name" ]] ||
        { echo "Missing private input: $name" >&2; exit 1; }
done
[[ ! -e dist && ! -L dist ]] || { echo "Choose a fresh release directory. dist exists." >&2; exit 1; }
tmp=$(mktemp -d "$base/out/pack.XXXXXXXX")
trap 'rm -rf -- "$tmp"' EXIT
mkdir -m 0700 "$tmp"/{client,client/bin,server,server/retention,release}
cd "$tmp"
install -m 0644 "$base/out/bdw.jar" "$site/command.json" "$base/server/deploy/console.xml" server/
install -m 0600 "$base/server/deploy/"{compose.yaml,.env.example} "$site/001_bdw.sql" server/
install -m 0600 "$base/server/db/"{agent-registration-binding.sql,acceptance.sql,acceptance-chain.sql} server/
install -m 0600 "$base/server/deploy/retention/"{compose.yaml,config.sql,external.sql,routines.sql,candidates.sql} server/retention/
install -m 0600 "$base/docs/install.md" server/README.md
tar -czf release/bdw-server.tar.gz server

install -m 0500 "$base/out/agent/out/bin/"{bdw_client,bdw_sch,bdw_preflight,bdw_maintenance} client/bin/
install -m 0500 "$base/out/agent/out/bin/bdw-install" client/
# The existing monitor manifest requires this retired, non-executable component.
install -m 0400 "$CPP_CACHE/bdw_shell" client/bin/
echo '450a2a02f82d111a753050b503e5e62f1ae8b20bc5a636cc490d47f180b512d0  client/bin/bdw_shell' | sha256sum --check --quiet
export LC_ALL=C
for elf in client/bdw-install client/bin/*; do
  header=$(readelf -hW "$elf")
  segments=$(readelf -lW "$elf")
  dynamic=$(readelf -dW "$elf")
  if ! grep -Eq 'Class:[[:space:]]+ELF64' <<<"$header" ||
     ! grep -Eq 'Machine:[[:space:]]+Advanced Micro Devices X86-64' <<<"$header" ||
     ! grep -Eq '^[[:space:]]+LOAD[[:space:]]' <<<"$segments" ||
     grep -Eq '^[[:space:]]+INTERP[[:space:]]' <<<"$segments" ||
     grep -Fq '(NEEDED)' <<<"$dynamic"; then
    echo "expected a static x86-64 program: $elf" >&2
    exit 3
  fi
done
install -m 0500 "$base/agent/install/"{install-offline.sh,install.sh,service.sh} client/
install -m 0600 "$base/agent/install/"{site.example.json,schedule.json} client/
install -m 0600 "$base/docs/install.md" client/README.md
(cd client/bin; sha256sum bdw_client bdw_sch bdw_shell bdw_maintenance bdw_preflight > ../SHA256SUMS)
tar -czf release/bdw-client-linux-x86_64.tar.gz client
(cd client; find . -type f -print0 | sort -z | xargs -0 sha256sum > ../bundle.sha256)
mv bundle.sha256 client/
tar -czf payload client
digest=$(sha256sum < payload)
manifest=$(sha256sum < client/bundle.sha256)
sed -e "s/@ARCHIVE@/${digest%% *}/" -e "s/@MANIFEST@/${manifest%% *}/" \
    "$base/agent/install/run-header.sh.in" > release/bdw.run
cat payload >> release/bdw.run
chmod 0700 release/bdw.run
install -m 0600 "$base/docs/install.md" release/HANDOFF.md
(cd release; sha256sum bdw-server.tar.gz bdw-client-linux-x86_64.tar.gz bdw.run HANDOFF.md > SHA256SUMS
 sha256sum --check SHA256SUMS)
mv -T release "$base/dist"
