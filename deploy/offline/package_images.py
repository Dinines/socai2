"""Build selected commits and export Docker images for an offline installation."""

import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import tarfile
import tempfile
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path

import tomllib

HERE = Path(__file__).resolve().parent
BUNDLE_FILES = (
    "manifest.json",
    "images.tar",
    "package_images.py",
    "litellm-offline.env",
)
API_FILES = (
    "Dockerfile",
    "app",
    "investigation_http",
    "migrations",
    "clickhouse",
    "compliance_frameworks",
    "pyproject.toml",
    "poetry.lock",
)
API_TREE = "services/api"
PYTHON_SERVICE = ("Dockerfile", "app", "pyproject.toml", "poetry.lock")


@dataclass(frozen=True)
class Recipe:
    repository: str
    tree: str
    paths: tuple[str, ...]
    dockerfile: str = "Dockerfile"
    cmd: tuple[str, ...] = ()


RECIPES = {
    "investigation-http": Recipe(
        "socai2",
        API_TREE,
        API_FILES,
        cmd=("python", "-m", "uvicorn", "investigation_http.main:app"),
    ),
    "dispatcher": Recipe(
        "socai2",
        API_TREE,
        API_FILES,
        cmd=("python", "-m", "app.socai2.analysis_dispatch_runtime", "--help"),
    ),
    "fusion": Recipe("socai2", "services/fusion", PYTHON_SERVICE),
    "ueba": Recipe(
        "socai2", "services/ueba", (*PYTHON_SERVICE, "alembic", "alembic.ini")
    ),
    "workbench": Recipe(
        "socai2", "services/investigation_test", (".",), "workbench.Dockerfile"
    ),
    "platform-api": Recipe(
        "spirithub",
        "",
        (
            "pyproject.toml",
            "uv.lock",
            "backend/Dockerfile",
            "backend/src",
            "backend/alembic",
            "backend/alembic.ini",
            "detections",
            "docs/knowledge/cases-pilot.json",
            "docs/knowledge/evaluation",
        ),
        "backend/Dockerfile",
    ),
    "platform-web": Recipe(
        "spirithub",
        "",
        (
            "web",
            "deploy/nginx",
            "backend/tests/fixtures/assistant/detection_runs.json",
            "backend/tests/fixtures/assistant/query_answers.json",
        ),
        "web/Dockerfile",
    ),
}

# No runtime credentials, database, subscriptions or inference are needed for these image checks.
ENTRY_CHECKS = {
    "investigation-http": (
        "python",
        "-c",
        (
            "from investigation_http.main import app; "
            "assert '/api/v1/socai2/alerts' in app.openapi()['paths']"
        ),
    ),
    "dispatcher": (
        "python",
        "-c",
        (
            "from app.socai2.analysis_dispatch_runtime import load_profile; "
            "from app.socai2.analysis_case_executor import executors"
        ),
    ),
    "fusion": (
        "python",
        "-c",
        (
            "from app.main import app; "
            "assert any(getattr(r, 'path', None) == '/readyz' for r in app.routes)"
        ),
    ),
    "ueba": (
        "python",
        "-c",
        (
            "from app.services.kafka_consumer import UEBAKafkaConsumer; "
            "from app.main import app; assert any(getattr(r, 'path', None) == '/health' for r in app.routes)"
        ),
    ),
    "workbench": (
        "python",
        "-c",
        (
            "from investigation_test.api import create_app; "
            "from investigation_test.viewer import WEB; assert (WEB / 'index.html').is_file()"
        ),
    ),
    "litellm": (
        "python",
        "-c",
        (
            "from litellm.proxy.proxy_server import app; "
            "assert any(getattr(r, 'path', None) == '/health/liveliness' for r in app.routes)"
        ),
    ),
    "platform-api": (
        "/app/.venv/bin/python",
        "-c",
        (
            "from spirithub.api.main import app; "
            "assert '/health/ready' in app.openapi()['paths']"
        ),
    ),
    "platform-web": (
        "sh",
        "-ec",
        "test -r /usr/share/nginx/html/index.html && nginx -t",
    ),
    "postgres": ("postgres", "--version"),
    "redis": ("redis-server", "--version"),
    "zookeeper": (
        "java",
        "-cp",
        "/usr/share/java/kafka/*",
        "org.apache.zookeeper.Version",
    ),
    "clickhouse": ("clickhouse-client", "--version"),
    "kafka": ("kafka-topics", "--version"),
    "opensearch": ("/usr/share/opensearch/bin/opensearch", "--version"),
    "redpanda": ("redpanda", "--version"),
}


def command_output(*args):
    return subprocess.check_output(args, text=True).strip()


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def install_files(directory):
    return sorted(
        f.relative_to(directory).as_posix()
        for f in (directory / "deployment").rglob("*")
        if f.is_file()
    )


def add_installation(stage, repository, revision, platform, http_image, workspace):
    dest = stage / "deployment"
    dest.mkdir()
    for name in (
        "compose.yaml",
        "configure.py",
        "site_config.py",
        "site_render.py",
        "site_update.py",
        "initialize.py",
        "initialize.sh",
        "initialize_files.py",
        "initialization-runtime.env",
        "behavior_smoke.py",
        "site-42.example.json",
        "site.example.json",
    ):
        shutil.copyfile(HERE / "standalone" / name, dest / name)
    # This incremental installer also upgrades media built from an older application commit.
    coordinate_sql = "fusion_dead_letter_coordinates.sql"
    shutil.copyfile(HERE.parent / "database" / coordinate_sql, dest / coordinate_sql)
    sources = [
        "docs/operations/offline-deployment-steps.md",
        "docs/operations/ascend-1.2.md",
        "deploy/offline/standalone/site-ascend.example.json",
        "deploy/offline/standalone/configure-site.sh",
        "deploy/offline/standalone/check-site.sh",
        "deploy/offline/standalone/site-tools.sh",
        "deploy/offline/standalone/site_wizard.py",
        "deploy/offline/standalone/site_postgres.py",
        "deploy/offline/standalone/site_redis.py",
        "deploy/offline/standalone/site_clickhouse.py",
        "deploy/offline/standalone/site_kafka.py",
        "deploy/offline/standalone/site_models.py",
        "deploy/offline/standalone/site_knowledge.py",
        "deploy/offline/standalone/site_graph.py",
        "deploy/offline/standalone/compose.kafka-public.yaml",
        "deploy/offline/standalone/compose.postgres-public.yaml",
        "deploy/offline/standalone/site_check_plan.py",
        "deploy/offline/standalone/site_probe.py",
        "deploy/offline/standalone/site_ownership.py",
        "schemas/graph-schema.yaml",
        "deploy/database/install_reader.py",
        ":(glob)deploy/database/*.sql",
        ":(glob)services/api/migrations/1[23][0-9]_socai2_*.sql",
        ":(glob)services/api/migrations/14[0-9]_socai2_*.sql",
        ":(glob)services/api/migrations/15*_socai2_*.sql",
        ":(glob)services/api/migrations/16[01]_socai2_*.sql",
        "deploy/aisoc21/streaming-candidate-20261115-01/database-access.sql",
        "deploy/aisoc21/litellm.config.yaml",
        "deploy/aisoc21/flow-membership.json",
        "deploy/aisoc21/flow_membership.py",
        "deploy/aisoc21/flow_query_policy.py",
        "deploy/aisoc21/flow_history.py",
        "deploy/local-investigation/investigation-policy.toml",
        "deploy/local-investigation/asset-local-policy.json",
        "deploy/aisoc21/compose.embedding.yml",
        "deploy/aisoc21/lake-storage-3b/storage.example.json",
        "deploy/aisoc21/lake-query-3f/query.example.json",
        "deploy/http-service/run-records.json",
        "deploy/local-investigation/analysis-aic-dispatch.example.json",
        "deploy/local-investigation/response-advice.example.toml",
        "deploy/local-investigation/analysis-aic-executors.example.json",
        "deploy/local-investigation/investigation-policy-case-v1.toml",
        "deploy/local-investigation/case-allocation.json",
        "deploy/local-investigation/analysis-tasks.json",
        "deploy/local-investigation/subject-risk.json",
        "deploy/local-investigation/membership.example.json",
        "deploy/local-investigation/knowledge-profile.json",
        "deploy/local-investigation/operational-logging.example.json",
        "deploy/local-investigation/clickhouse-local.xml",
        "services/api/clickhouse/001_init.sql",
        "services/api/app/db/lake_schema.py",
        "services/api/app/db/lake_columns_v1.json",
        "services/api/app/db/lake_migrations.py",
        "services/api/app/socai2/runtime_policy.py",
        "services/api/app/socai2/alert-input-v1.json",
        "services/api/app/socai2/incident-input-v1.json",
        "services/api/app/socai2/case-input-v1.json",
        "deploy/investigation-test/read-only.example.json",
        "deploy/investigation-test/upstream.example.json",
        "deploy/investigation-test/viewer.example.json",
    ]
    archive = Path(workspace) / "install-source.tar"
    subprocess.run(
        ["git", "-C", repository, "archive", "-o", archive, revision, *sources],
        check=True,
    )
    with tarfile.open(archive) as files:
        files.extractall(dest / "source", filter="data")
    (dest / "source/docs/operations/offline-deployment-steps.md").replace(
        dest / "README.md"
    )
    (dest / "source/docs/operations/ascend-1.2.md").replace(dest / "ascend-1.2.md")
    (dest / "source/deploy/offline/standalone/site-ascend.example.json").replace(
        dest / "site-ascend.example.json"
    )
    for name in (
        "configure-site.sh", "check-site.sh", "site-tools.sh",
        "site_wizard.py", "site_postgres.py", "site_redis.py", "site_clickhouse.py", "site_kafka.py", "site_models.py", "site_knowledge.py", "site_graph.py", "compose.kafka-public.yaml", "compose.postgres-public.yaml", "site_check_plan.py", "site_probe.py", "site_ownership.py",
    ):
        (dest / "source/deploy/offline/standalone" / name).replace(dest / name)
    with (dest / "openapi.json").open("wb") as out:
        subprocess.run(
            [
                "docker",
                "run",
                "--rm",
                "--pull",
                "never",
                "--network",
                "none",
                "--platform",
                platform,
                "--entrypoint",
                "python",
                http_image,
                "-c",
                "import json; from investigation_http.main import app; print(json.dumps(app.openapi(),ensure_ascii=False))",
            ],
            stdout=out,
            check=True,
        )
    if (
        "/api/v1/socai2/cases"
        not in json.loads((dest / "openapi.json").read_bytes())["paths"]
    ):
        raise ValueError("packaged investigation contract is incomplete")
    for folder, _, names in os.walk(dest):
        Path(folder).chmod(0o755)
        for name in names:
            (Path(folder) / name).chmod(0o644)


def build_image(name, repo, revision, platform, tag, temp):
    recipe = RECIPES[name]
    tree = f"{revision}:{recipe.tree}" if recipe.tree else revision
    with tempfile.TemporaryDirectory(dir=temp) as directory:
        context = Path(directory) / "context"
        context.mkdir()
        archive = Path(directory) / "source.tar"
        subprocess.run(
            ["git", "-C", repo, "archive", "-o", archive, tree, *recipe.paths],
            check=True,
        )
        with tarfile.open(archive) as source:
            source.extractall(context, filter="data")
        # Public, tracked build sources must be readable by the image's runtime user
        # even when the build operator uses umask 077.
        for folder, _, files in os.walk(context):
            Path(folder).chmod(0o755)
            for filename in files:
                path = Path(folder) / filename
                if not path.is_symlink():
                    path.chmod(0o755 if path.stat().st_mode & 0o100 else 0o644)
        dockerfile = context / recipe.dockerfile
        if name == "workbench":
            dockerfile = HERE / recipe.dockerfile
        if recipe.cmd:
            # The upstream API image defaults to the generic platform API.
            # Both investigation processes share its locked dependency layers.
            with dockerfile.open("a") as file:
                file.write("\nUSER 10001:10001\nCMD " + json.dumps(recipe.cmd) + "\n")
        subprocess.run(
            [
                "docker",
                "buildx",
                "build",
                "--platform",
                platform,
                "--load",
                "--provenance=false",
                "--label",
                f"org.opencontainers.image.revision={revision}",
                "--tag",
                tag,
                "--file",
                dockerfile,
                context,
            ],
            check=True,
        )


def cached_platform(ref, platform):
    result = subprocess.run(
        [
            "docker",
            "image",
            "inspect",
            "--platform",
            platform,
            "--format",
            "{{.Os}}/{{.Architecture}}",
            ref,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    return result.returncode == 0 and result.stdout.strip() == platform


def vendor_image(ref, platform, tag):
    if not re.fullmatch(r"[^\s@]+@sha256:[0-9a-f]{64}", ref):
        raise ValueError(f"third-party image requires a registry digest: {ref}")
    if not cached_platform(ref, platform):
        subprocess.run(["docker", "pull", "--platform", platform, ref], check=True)
    if not cached_platform(ref, platform):
        raise ValueError(f"missing {platform} content for {ref}")
    subprocess.run(["docker", "image", "tag", ref, tag], check=True)


def check_archive(path, platform, images):
    """Record portable image config digests from the actual exported archive."""
    wanted = {record["tag"]: record for record in images.values()}
    found = set()
    with tarfile.open(path, "r:") as archive:
        entries = json.load(archive.extractfile("manifest.json"))
        for entry in entries:
            raw = archive.extractfile(entry["Config"]).read()
            config = json.loads(raw)
            if f"{config['os']}/{config['architecture']}" != platform:
                raise ValueError(
                    "exported architecture differs from the selected platform"
                )
            for tag in entry["RepoTags"] or ():
                if tag not in wanted or tag in found:
                    raise ValueError(f"unexpected or duplicate exported tag: {tag}")
                record = wanted[tag]
                if "revision" in record:
                    labels = config["config"]["Labels"]
                    if (
                        labels.get("org.opencontainers.image.revision")
                        != record["revision"]
                    ):
                        raise ValueError(f"source revision differs in {tag}")
                digest = "sha256:" + hashlib.sha256(raw).hexdigest()
                if record.get("config_digest", digest) != digest:
                    raise ValueError(f"exported image config digest differs for {tag}")
                record["config_digest"] = digest
                found.add(tag)
    if found != set(wanted):
        raise ValueError(
            "missing exported image tags: " + ", ".join(sorted(set(wanted) - found))
        )


def verify_bundle(directory):
    manifest = json.loads((directory / "manifest.json").read_text())
    if manifest["format"] not in (1, 2, 3):
        raise ValueError("unsupported image bundle format")
    names = BUNDLE_FILES if manifest["format"] >= 2 else BUNDLE_FILES[:2]
    if manifest["format"] == 3:
        names += tuple(install_files(directory))
    paths = [directory / name for name in names]
    sums = "".join(f"{sha256(p)}  {name}\n" for name, p in zip(names, paths))
    if (directory / "SHA256SUMS").read_text() != sums:
        raise ValueError("bundle checksum mismatch")
    platform = manifest["platform"]
    check_archive(paths[1], platform, manifest["images"])
    subprocess.run(
        ["docker", "image", "load", "--platform", platform, "-i", paths[1]], check=True
    )
    for name, record in manifest["images"].items():
        tag = record["tag"]
        if not cached_platform(tag, platform):
            raise ValueError(f"loaded image has no {platform} payload: {tag}")
        if name in ENTRY_CHECKS:
            entry, *args = ENTRY_CHECKS[name]
            options = []
            if name == "litellm":
                settings = directory if manifest["format"] >= 2 else HERE
                options = ["--env-file", settings / "litellm-offline.env"]
            if name == "workbench" and "runtime_files" in record:
                args = [
                    "-c",
                    (
                        "import hashlib,json,sys; from investigation_test.viewer import WEB; "
                        "files=json.loads(sys.argv[1]); "
                        "sys.exit(0 if all(hashlib.sha256((WEB.parent/p).read_bytes()).hexdigest()==v "
                        "for p,v in files.items()) else 'installed workbench files differ from manifest')"
                    ),
                    json.dumps(record["runtime_files"]),
                ]
            subprocess.run(
                [
                    "docker",
                    "run",
                    "--rm",
                    "--pull",
                    "never",
                    "--network",
                    "none",
                    *options,
                    "--platform",
                    platform,
                    "--entrypoint",
                    entry,
                    tag,
                    *args,
                ],
                check=True,
            )
            print(f"[{name}] offline entry check passed", flush=True)
        else:
            print(f"[{name}] image load and architecture checked", flush=True)


def workbench_snapshot(repo, base, files, workspace):
    """Freeze the handoff's explicit file list in a separate Git object store and index."""
    paths = []
    for name in files:
        path = Path(name)
        source = repo / RECIPES["workbench"].tree / path
        if (
            path.is_absolute()
            or ".." in path.parts
            or not source.is_file()
            or source.is_symlink()
        ):
            raise ValueError("invalid workbench handoff path")
        paths.append(str(Path(RECIPES["workbench"].tree) / path))
    snapshot = Path(workspace) / "workbench.git"
    subprocess.run(
        ["git", "clone", "--quiet", "--bare", "--shared", repo, snapshot], check=True
    )
    git = ["git", "-C", snapshot]
    subprocess.run([*git, "read-tree", base], check=True)
    # Pathspecs are relative to the source root, even when the temporary Git directory
    # lives inside it. The clone owns the index and the objects created by this add.
    subprocess.run(
        [
            "git",
            "-C",
            repo,
            f"--git-dir={snapshot}",
            f"--work-tree={repo}",
            "add",
            "--",
            *paths,
        ],
        check=True,
    )
    tree = command_output(*git, "write-tree")
    if tree == command_output(*git, "rev-parse", base + "^{tree}"):
        return repo, base, None
    date = command_output(*git, "show", "-s", "--format=%cI", base)
    env = dict(os.environ)
    for role in ("AUTHOR", "COMMITTER"):
        env.update(
            {
                f"GIT_{role}_NAME": "socai2 offline build",
                f"GIT_{role}_EMAIL": "offline-build@socai2.invalid",
                f"GIT_{role}_DATE": date,
            }
        )
    revision = subprocess.check_output(
        [
            *git,
            "commit-tree",
            tree,
            "-p",
            base,
            "-m",
            "Package selected 4177 runtime changes",
        ],
        env=env,
        text=True,
    ).strip()
    ref = "refs/heads/offline-workbench"
    subprocess.run([*git, "update-ref", ref, revision], check=True)
    bundle = Path(workspace) / "workbench-source.bundle"
    subprocess.run([*git, "bundle", "create", bundle, ref, "^" + base], check=True)
    return snapshot, revision, bundle


def package(config_file, with_infrastructure, *, include_workbench_handoff=False):
    config = tomllib.loads(config_file.read_text())
    root = config_file.parent
    platform = config["platform"]
    if platform not in {"linux/amd64", "linux/arm64"}:
        raise ValueError("select linux/amd64 or linux/arm64")
    vendor = dict(config["vendor"])
    components = list(config["components"])
    if with_infrastructure:
        if set(config["infrastructure"]) & (set(RECIPES) | set(vendor)):
            raise ValueError("infrastructure names overlap another image")
        vendor.update(config["infrastructure"])
        components.extend(config["infrastructure"])
    if (
        not components
        or len(set(components)) != len(components)
        or set(components) - RECIPES.keys() - vendor.keys()
    ):
        raise ValueError("select unique known components")
    if set(vendor) & set(RECIPES):
        raise ValueError("a vendor reference cannot replace a source build")
    repositories = {}
    for name in sorted({RECIPES[c].repository for c in components if c in RECIPES}):
        source = config[name]
        repo = (root / source["repository"]).resolve(strict=True)
        revision = command_output(
            "git",
            "-C",
            repo,
            "rev-parse",
            "--verify",
            "--end-of-options",
            source["ref"] + "^{commit}",
        )
        print(f"[source] {name} {source['ref']} -> {revision}", flush=True)
        repositories[name] = (repo, revision)

    output = (root / config["output_directory"]).resolve()
    output.mkdir(parents=True, exist_ok=True)
    release = (
        datetime.now(timezone.utc).strftime("%Y%m%dT%H%M%S%fZ").lower()
        + "-"
        + platform.split("/")[1]
    )
    destination = output / release
    images = {}
    with tempfile.TemporaryDirectory(prefix=".building-", dir=output) as workspace:
        stage = Path(workspace) / release
        stage.mkdir()
        handoff_bundle = None
        if include_workbench_handoff and (
            "workbench" not in components or not config.get("workbench_handoff_files")
        ):
            raise ValueError(
                "select the workbench image and its approved source files in the profile"
            )
        for name in components:
            print(f"[{name}] {platform}", flush=True)
            tag = f"{config['repository_prefix']}/{name}:{release}"
            if name in RECIPES:
                repository = RECIPES[name].repository
                repo, revision = repositories[repository]
                base = revision
                if name == "workbench" and include_workbench_handoff:
                    repo, revision, handoff_bundle = workbench_snapshot(
                        repo, base, config["workbench_handoff_files"], workspace
                    )
                build_image(name, repo, revision, platform, tag, workspace)
                images[name] = {
                    "tag": tag,
                    "repository": repository,
                    "revision": revision,
                }
                if name == "workbench" and handoff_bundle:
                    images[name]["base_revision"] = base
                    images[name]["source_bundle"] = "deployment/workbench-source.bundle"
                if name == "workbench" and include_workbench_handoff:
                    images[name]["runtime_files"] = {
                        path: hashlib.sha256(
                            subprocess.check_output(
                                [
                                    "git",
                                    "-C",
                                    repo,
                                    "show",
                                    f"{revision}:{RECIPES[name].tree}/{path}",
                                ]
                            )
                        ).hexdigest()
                        for path in config["workbench_handoff_files"]
                        if not path.startswith("tests/")
                    }
            else:
                vendor_image(vendor[name], platform, tag)
                images[name] = {"tag": tag, "source_image": vendor[name]}
        tar_path = stage / "images.tar"
        print("Exporting images.tar", flush=True)
        subprocess.run(
            [
                "docker",
                "image",
                "save",
                "--platform",
                platform,
                "-o",
                tar_path,
                *(image["tag"] for image in images.values()),
            ],
            check=True,
        )
        check_archive(tar_path, platform, images)
        standalone = with_infrastructure and config.get("installation") == "standalone"
        if standalone:
            add_installation(
                stage,
                *repositories["socai2"],
                platform,
                images["investigation-http"]["tag"],
                workspace,
            )
        if handoff_bundle:
            (stage / "deployment").mkdir(exist_ok=True)
            shutil.copyfile(
                handoff_bundle, stage / images["workbench"]["source_bundle"]
            )
        manifest = stage / "manifest.json"
        manifest.write_text(
            json.dumps(
                {
                    "format": 3 if standalone or handoff_bundle else 2,
                    "release": release,
                    "platform": platform,
                    "repositories": {
                        name: {"ref": config[name]["ref"], "revision": revision}
                        for name, (_, revision) in repositories.items()
                    },
                    "images": images,
                },
                indent=2,
            )
            + "\n"
        )
        for filename in BUNDLE_FILES[2:]:
            shutil.copyfile(HERE / filename, stage / filename)
        (stage / "SHA256SUMS").write_text(
            "".join(
                f"{sha256(stage / name)}  {name}\n"
                for name in (*BUNDLE_FILES, *install_files(stage))
            )
        )
        stage.rename(destination)
    return destination


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--config", type=Path, default=HERE / "images.toml")
    mode.add_argument(
        "--verify",
        type=Path,
        metavar="BUNDLE",
        help="verify checksums, load the archive and check entries without container networking",
    )
    parser.add_argument(
        "--with-infrastructure",
        action="store_true",
        help="also export the infrastructure images selected in the profile",
    )
    parser.add_argument(
        "--include-workbench-handoff",
        action="store_true",
        help="freeze the selected workbench source and tests, including new files, and include their Git bundle",
    )
    args = parser.parse_args()
    try:
        if args.verify:
            if args.with_infrastructure or args.include_workbench_handoff:
                parser.error("image build options cannot be used with --verify")
            verify_bundle(args.verify.resolve(strict=True))
        else:
            print(
                package(
                    args.config.resolve(strict=True),
                    args.with_infrastructure,
                    include_workbench_handoff=args.include_workbench_handoff,
                )
            )
    except (OSError, ValueError, KeyError, subprocess.CalledProcessError) as exc:
        sys.exit(f"Image packaging failed: {exc}")
