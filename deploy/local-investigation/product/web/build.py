"""Build the existing SpiritHub Web app offline without touching its working tree."""

import hashlib
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

import tomllib

HERE = Path(__file__).resolve().parent


def output(*args, cwd=None, env=None):
    return subprocess.check_output(args, cwd=cwd, env=env, text=True).strip()


def digest(root):
    result = hashlib.sha256()
    for path in sorted(root.rglob("*")):
        if path.is_file():
            result.update(path.relative_to(root).as_posix().encode() + b"\0")
            result.update(hashlib.sha256(path.read_bytes()).digest())
    return result.hexdigest()


def build_dist(config, stage):
    source = Path(config["spirithub"]).expanduser().resolve(strict=True)
    if output("git", "branch", "--show-current", cwd=source) != config["branch"]:
        raise SystemExit("Unexpected SpiritHub branch")
    revision = output("git", "rev-parse", "HEAD", cwd=source)
    web = stage / "web"
    web.mkdir()
    for name in ("src", "public", "scripts"):
        for path in (source / "web" / name).rglob("*"):
            if path.is_file():
                target = web / path.relative_to(source / "web")
                target.parent.mkdir(parents=True, exist_ok=True)
                shutil.copyfile(path, target)
    for name in (
        "index.html",
        "package.json",
        "package-lock.json",
        "tokens.css",
        "tsconfig.json",
        "tsconfig.app.json",
        "tsconfig.node.json",
        "vite.config.ts",
    ):
        shutil.copyfile(source / "web" / name, web / name)
    # Same type-check inputs as web/Dockerfile. Neither fixture enters the image context.
    fixtures = Path("backend/tests/fixtures/assistant")
    (stage / fixtures).mkdir(parents=True)
    for name in ("detection_runs.json", "query_answers.json"):
        shutil.copyfile(source / fixtures / name, stage / fixtures / name)
    sources = digest(web)

    # Share installed packages, but keep TypeScript/Vite scratch directories private.
    modules = web / "node_modules"
    modules.mkdir()
    for dep in (source / "web/node_modules").iterdir():
        if dep.name == ".bin" or not dep.name.startswith("."):
            (modules / dep.name).symlink_to(dep)
    env = {
        "PATH": os.environ["PATH"],
        "HOME": str(stage),
        "TMPDIR": str(stage),
        "VITE_API_MODE": config["api_mode"],
        "NODE_ENV": "production",
        "npm_config_offline": "true",
        "npm_config_update_notifier": "false",
    }
    node = output("node", "--version", env=env)
    npm = output("npm", "--version", env=env)
    if (
        not node.startswith("v24.")
        or not npm.startswith("11.")
        or config["api_mode"] != "live"
    ):
        raise SystemExit("Node 24, npm 11 and live API mode required")
    print(
        f"Node {node}, npm {npm}, live, SpiritHub {revision[:12]}, web {sources[:12]}",
        flush=True,
    )
    build = subprocess.run(
        ["npm", "run", "build"],
        cwd=web,
        env=env,
        text=True,
        check=False,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    if build.returncode:
        for error in re.findall(
            r"^[\w./-]+\(\d+,\d+\): error TS\d+", build.stdout, re.MULTILINE
        ):
            print(error)
        raise SystemExit("npm run build failed")
    dist = web / "dist"
    if not (dist / "index.html").is_file() or not list((dist / "assets").glob("*.js")):
        raise SystemExit("Incomplete production assets")
    print("npm run build passed", flush=True)
    return dist, revision, sources


def package(config, stage, dist, revision, sources):
    docker = ["docker", "--context", config["docker_context"]]
    base = config["nginx_base"]
    base_id = output(*docker, "image", "inspect", "--format", "{{.Id}}", base)
    context = stage / "image"
    context.mkdir()
    dist = dist.rename(context / "dist")
    for name in ("Dockerfile", "nginx.conf"):
        shutil.copyfile(HERE / name, context / name)
    static_hash = digest(dist)
    config_hash = hashlib.sha256((context / "nginx.conf").read_bytes()).hexdigest()
    platform = config["platform"]
    image = f"{config['image_repository']}:{revision[:12]}-{sources[:12]}-{digest(context)[:16]}"
    subprocess.run(
        [
            *docker,
            "build",
            "--pull=false",
            "--network=none",
            "--platform",
            platform,
            "--build-arg",
            f"NGINX_BASE={base}",
            "--tag",
            image,
            "--label",
            f"org.opencontainers.image.revision={revision}",
            "--label",
            f"org.opencontainers.image.base.digest={base_id}",
            "--label",
            f"web.source.sha256={sources}",
            "--label",
            f"web.dist.sha256={static_hash}",
            "--label",
            f"web.nginx.sha256={config_hash}",
            "--label",
            f"web.api.mode={config['api_mode']}",
            str(context),
        ],
        check=True,
        env={**os.environ, "BUILDX_CONFIG": str(stage / "buildx")},
    )
    # Publish the Compose selector only after a successful build and nginx -t.
    release = stage / "web-release.env"
    release.write_text(f"PRODUCT_WEB_IMAGE={image}\nPRODUCT_WEB_PLATFORM={platform}\n")
    release.replace(stage.parent / release.name)
    print(f"Image {image}, dist {static_hash}", flush=True)


def main():
    os.umask(0o077)
    profile = Path(sys.argv[1]).resolve(strict=True)
    config = tomllib.loads(profile.read_text())
    with tempfile.TemporaryDirectory(prefix="web-build-", dir=profile.parent) as tmp:
        stage = Path(tmp)
        package(config, stage, *build_dist(config, stage))


if __name__ == "__main__":
    main()
