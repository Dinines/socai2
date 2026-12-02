"""Opt-in packaged-image probe startup check; no network or site configuration."""

import argparse
import hashlib
import json
import os
import re
import subprocess
from pathlib import Path


def model_command(source):
    text = (source / "configure-site.sh").read_text()
    start = text.index('\ndocker --context', text.index('model_stage=configured\n'))
    end = text.index('\nprintf', start)
    return text[start:end] + '\n'


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--media", type=Path, required=True)
    parser.add_argument("--source", type=Path, required=True)
    parser.add_argument("--docker-context", required=True)
    parser.add_argument("--receipt", type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    receipt = args.receipt.resolve()
    receipt.mkdir(parents=True, exist_ok=False)
    media, source = args.media.resolve(), args.source.resolve()
    original = media / "deployment"
    record = json.loads((media / "manifest.json").read_text())["images"]["investigation-http"]
    probe = (source / "site_probe.py").read_bytes()
    assert probe == (original / "site_probe.py").read_bytes(), "probe_source_changed"
    result = {"stage": "image-identity", "passed": False, "checks": {}}
    try:
        identity = subprocess.run(
            ["docker", "--context", args.docker_context, "image", "inspect", "--format",
             '{{.Os}}/{{.Architecture}}|{{index .Config.Labels "org.opencontainers.image.revision"}}',
             record["tag"]], capture_output=True, text=True, check=False, timeout=30,
        )
        (receipt / "image-inspect.err").write_text(identity.stderr)
        assert identity.returncode == 0, "image_inspection_failed"
        assert identity.stdout.strip() == "linux/amd64|" + record["revision"], "image_identity_mismatch"
        result["checks"]["same_release_image"] = True
        result["probe_sha256"] = hashlib.sha256(probe).hexdigest()
        result["image_revision"] = record["revision"]
        result["source_sha256"] = {}
        # An intentionally incomplete, public policy stops before any HTTP call.
        # Test the exact old/new shell command, including its stdin redirection.
        for label, tool, expected in (
            ("old", original, {"ModuleNotFoundError: No module named 'app'",
                               "ModuleNotFoundError: No module named 'app.socai2'"}),
            ("fixed", source, {"ValueError: model_policy_configuration_incomplete"}),
        ):
            result["stage"] = label + "-probe-startup"
            target = receipt / label
            target.mkdir()
            (target / "model.json").write_text('{"model": {}}\n')
            command = model_command(tool)
            result["source_sha256"][label] = hashlib.sha256((tool / "configure-site.sh").read_bytes()).hexdigest()
            script = target / "command.sh"
            script.write_text('set -eu\n' + command)
            execution = subprocess.run(
                ["sh", str(script)], input=b"", capture_output=True, check=False, timeout=60,
                env={**os.environ, "DOCKER_CONTEXT": args.docker_context,
                     "TOOL_DIR": str(tool), "RECEIPT": str(target), "image": record["tag"],
                     "network": "none", "MODEL_TIMEOUT": "1", "model_stage": "pending-gateway"},
            )
            (target / "host.err").write_bytes(execution.stderr)
            error = target / "model-checks.err"
            lines = error.read_text().splitlines() if error.exists() else []
            matched = bool(expected.intersection(lines))
            if label == "old":
                matched = matched and "from app.socai2.runtime_policy import ModelPolicy" in {
                    line.strip() for line in lines
                }
            result[label] = {"exit_code": execution.returncode, "expected_failure": matched}
            assert execution.returncode == 1 and matched, "unexpected_probe_startup_result"
            result["checks"][label + "_expected_stop"] = True
        result.update(stage="complete", passed=True)
    except (AssertionError, OSError, ValueError, KeyError, subprocess.SubprocessError) as exc:
        result["error_type"] = type(exc).__name__
        if isinstance(exc, AssertionError) and re.fullmatch(r"[a-z_]+", str(exc)):
            result["reason_code"] = str(exc)
        raise SystemExit("probe_entry_validation_failed; inspect local receipt") from None
    finally:
        (receipt / "result.json").write_text(json.dumps(result, indent=2) + "\n")
    print("Packaged-image probe startup check passed; no network requests or site writes.")


if __name__ == "__main__":
    main()
