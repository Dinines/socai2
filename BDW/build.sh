#!/usr/bin/env bash
# Run on a trusted Linux x86_64 build host. No installation or live services.
set -euo pipefail
umask 077
cd -- "$(dirname -- "$0")"
base=$PWD
case "$*" in
    "42 agent"|"42 server"|"42 all"|"local agent"|"local server"|"local all") ;;
    *) echo "Usage: bash build.sh {42|local} {agent|server|all}" >&2; exit 2 ;;
esac
source "build/$1.conf"
[[ $(uname -sm) == "Linux x86_64" ]] || { echo "Need Linux x86_64" >&2; exit 1; }
mkdir -p out

build_agent() (
    sha256sum -c --quiet build/host.sha256
    (cd "$CPP_PREFIX"; sha256sum --quiet -c "$base/build/cpp.sha256")
    (cd "$CPP_CACHE"
     test -d third_party
     find third_party -type f -print0 | LC_ALL=C sort -z | xargs -0 sha256sum |
         sha256sum -c --quiet "$base/build/headers.sha256")
    docker image inspect "$TOOLCHAIN_IMAGE" >/dev/null
    mkdir -p out/agent
    args=(--rm --network none --cap-drop ALL --security-opt no-new-privileges
          --user "$(id -u):$(id -g)" --pull never --read-only --tmpfs /tmp:exec,mode=1777
          -v "$PWD/agent:/src:ro" -v "$CPP_PREFIX:/deps:ro" -v "$CPP_CACHE/third_party:/headers:ro"
          -v "$PWD/out/agent:/build" -w /build -e "JOBS=$JOBS")
    for path in /usr/include/bpf /usr/include/{elf,libelf,gelf}.h /usr/lib64/libbpf.a \
                /usr/lib/x86_64-linux-gnu/libelf.a /usr/local/lib/libz.a /usr/lib/llvm-15 \
                /usr/local/sbin/bpftool; do
        test -e "$path" || { echo "Missing $path" >&2; exit 1; }
        args+=(-v "$path:$path:ro")
    done
    # LLVM and bpftool are build tools. Their shared libraries are not shipped.
    while read -r path; do
        args+=(-v "$(realpath "$path"):/bpf-libs/$(basename "$path"):ro")
    done < <(ldd /usr/lib/llvm-15/bin/clang /usr/local/sbin/bpftool |
      awk '/=> \// && $1 !~ /^(libc\.so|libm\.so|libpthread|libdl|librt|libstdc|libgcc_s)/{print $3}' | sort -u)
    version=$(sed -n 's/^constexpr char version\[\]="\([^"]*\)";.*/\1/p' agent/install/native/settings.hpp)
    test -n "$version"
    docker run -e "EXPECTED_VERSION=$version" "${args[@]}" -e LD_LIBRARY_PATH=/bpf-libs "$TOOLCHAIN_IMAGE" bash -euc '
        cmake -S /src -B /build -DCMAKE_TOOLCHAIN_FILE=/src/toolchains/toolchain-x86_64.cmake \
          -DTHIRD_PARTY_ROOT=/deps -DBDW_HEADERS=/headers -DCMAKE_BUILD_TYPE=Release \
          -DBUILD_TESTING=ON -DBDW_ENABLE_EBPF=ON -DBDW_BPF_CLANG=/usr/lib/llvm-15/bin/clang \
          -DBDW_BPFTOOL=/usr/local/sbin/bpftool -DBDW_LIBBPF=/usr/lib64/libbpf.a \
          -DBDW_LIBELF=/usr/lib/x86_64-linux-gnu/libelf.a -DBDW_LIBZ=/usr/local/lib/libz.a
        cmake --build /build -j "$JOBS"
        ctest --output-on-failure --no-tests=error
        cmake --install /build --prefix /build/out
        for prog in bdw_client bdw_sch; do
            test "$("/build/out/bin/$prog" --version)" = "$prog $EXPECTED_VERSION"
            "/build/out/bin/$prog" --version
        done'
)

build_server() (
    export JAVA_HOME PATH="$JAVA_HOME/bin:$MAVEN_HOME/bin:$PATH"
    test -d "$MAVEN_CACHE" && test -x "$MAVEN_HOME/bin/mvn" && test -x "$JAVA_HOME/bin/javac" ||
        { echo "Check JDK, Maven and Maven cache in the build profile" >&2; exit 1; }
    versions=$("$MAVEN_HOME/bin/mvn" -v)
    printf '%s\n' "$versions"
    grep -q '^Apache Maven 3\.6\.3 ' <<<"$versions"
    grep -q '^Java version: 11\.' <<<"$versions"
    # Keep the shared offline repository intact. Start with a fresh source tree.
    work=$(mktemp -d "$base/out/server.XXXXXXXX")
    cp -a --reflink=auto "$MAVEN_CACHE" "$work/m2"
    cp -R server/pom.xml server/src "$work/"
    cd "$work"
    "$MAVEN_HOME/bin/mvn" -o -B -Dmaven.repo.local="$work/m2" package
    jarfile=target/bdw-server-1.0-SNAPSHOT.jar
    jar tf "$jarfile" > classes
    grep -Fxq com/bdw/http/HttpServer.class classes
    grep -Fxq bdw_report/bdw_report/AgentStatus.class classes
    install -m 0600 "$jarfile" "$base/out/bdw.jar.new"
    mv -f "$base/out/bdw.jar.new" "$base/out/bdw.jar"
    rm -rf -- "$work/m2"
    echo "JAR ready in out/bdw.jar"
)
case "$2" in
    agent) build_agent ;;
    server) build_server ;;
    all) build_agent; build_server ;;
esac
