"""Private replay inputs and the production meter, run entirely in process."""

import hashlib
import json
import os
import re
from contextlib import asynccontextmanager
from pathlib import Path
from uuid import UUID, uuid4

import httpx


class ReplayError(RuntimeError):
    def __init__(self, code):
        self.code = code
        super().__init__(code)


def _digest(path):
    with path.open("rb") as f:
        return hashlib.file_digest(f, "sha256").hexdigest()


def _unique(pairs):
    if len(dict(pairs)) != len(pairs):
        raise ReplayError("duplicate_profile_key")
    return dict(pairs)


def timing_directory(profile):
    """Only a fresh, private directory isolated from the replay artifacts may be shared."""
    path = profile.get("gateway_timing_directory")
    if path is None:
        return None
    try:
        folder = path.resolve(strict=True)
        batch = (profile["output_directory"] / profile["batch_id"]).resolve()
        if (not path.is_symlink() and folder.is_dir() and folder.stat().st_uid == os.getuid()
                and folder.stat().st_mode & 0o777 == 0o700
                and not batch.is_relative_to(folder) and not folder.is_relative_to(batch)
                and not any(folder.iterdir())):
            return folder
    except (OSError, RuntimeError):
        pass
    raise ReplayError("fresh_gateway_timing_directory_required")


def load_profile(path, live=False):
    """Resolve relative paths against the config, never the caller's cwd."""
    required = {"batch_id", "tenant_id", "run_id", "snapshot_file", "snapshot_sha256",
                "policy_file", "policy_sha256", "tokenizer_file", "tokenizer_sha256",
                "output_directory", "local_source"}
    route = {"endpoint", "api_key_file"}
    try:
        path = Path(path).resolve(strict=True)
        if not path.is_file() or path.stat().st_mode & 0o077:
            raise ReplayError("private_profile_required")
        p = json.loads(path.read_bytes(), object_pairs_hook=_unique)
        if (not isinstance(p, dict) or not required <= p.keys()
                or p.keys() - required - route - {"frozen_synthesis_source", "gateway_timing_directory"}
                or (live or p.keys() & route) and not route <= p.keys()
                or not all(isinstance(v, str) and v.strip() for v in p.values())
                or not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]{0,119}", p["batch_id"])
                or p["local_source"] not in {"simulated", "real"}
                or p.setdefault("frozen_synthesis_source", "unknown") not in {"real", "simulated", "unknown"}):
            raise ReplayError("invalid_profile")
        for key in ("tenant_id", "run_id"):
            p[key] = str(UUID(p[key]))
        for key in ("snapshot", "policy", "tokenizer"):
            file = (path.parent / p[key + "_file"]).resolve(strict=True)
            if not file.is_file() or _digest(file) != p[key + "_sha256"]:
                raise ReplayError(key + "_digest_mismatch")
            p[key + "_file"] = file
        p["output_directory"] = (path.parent / p["output_directory"]).absolute()
        if "gateway_timing_directory" in p:
            p["gateway_timing_directory"] = path.parent / p["gateway_timing_directory"]
            timing_directory(p)
        if live:
            from .transport import validate_endpoint

            validate_endpoint(p["endpoint"])
            p["api_key_file"] = (path.parent / p["api_key_file"]).absolute()
        return p
    except ReplayError:
        raise
    except (OSError, TypeError, ValueError, RuntimeError):
        raise ReplayError("invalid_profile") from None


def write_once(path, value):
    """Exclusive create. An interrupted write still consumes the live claim."""
    body = json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode()
    fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    with os.fdopen(fd, "wb") as f:
        f.write(body)
        f.flush()
        os.fsync(fd)
    if path.read_bytes() != body:
        raise ReplayError("receipt_readback_failed")


def _directory(profile, live):
    root = profile["output_directory"]
    batch = root / profile["batch_id"]
    for path in (root, batch):
        path.mkdir(mode=0o700, parents=True, exist_ok=True)
        if path.is_symlink() or path.stat().st_mode & 0o077 or path.stat().st_uid != os.getuid():
            raise ReplayError("private_directory_required")
    name = ("live-" if live else "offline-") + uuid4().hex
    directory = batch / name
    directory.mkdir(mode=0o700)
    return directory


class Replay:
    def __init__(self, profile, live, policy, meter):
        self.profile, self.live, self.policy = profile, live, policy
        self.directory = _directory(profile, live)
        self.gateway = self
        self.model = policy.model.alias
        self.provider = policy.model.protocol
        self.schema_profile = policy.model.schema_profile
        self.meter = meter
        self.last = None
        self.synthesis_review = {}
        identity = {k: profile[k] for k in (
            "batch_id", "tenant_id", "run_id", "snapshot_sha256", "policy_sha256",
            "tokenizer_sha256", "local_source", "frozen_synthesis_source")}
        self.save("runtime.json", {**identity, "live": live})

    def save(self, name, value):
        if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9_.-]*\.json", name):
            raise ReplayError("invalid_receipt_name")
        write_once(self.directory / name, value)

    async def measure(self, body, stage):
        self.last = None
        if stage != "I":
            raise ReplayError("incident_only")
        result = await self.meter.measure(body, stage)
        self.last = dict(result)
        return result

    async def send(self, body, timeout):
        from .transport import send_once

        if not self.live:
            raise ReplayError("offline")
        return await send_once(self, body, timeout)

    def finish(self, summary):
        self.save("summary.json", summary)


@asynccontextmanager
async def session(profile, live=False):
    from app.socai2.runtime_policy import active_policy, execution_policy
    from app.socai2.token_budget import BackendTokenMeter

    from deploy.aisoc21.investigation_tokenizer import make_app, read_config

    keys = ("SOCAI2_INVESTIGATION_POLICY", "HF_HUB_OFFLINE", "TRANSFORMERS_OFFLINE",
            "TOKENIZERS_PARALLELISM")
    previous = {key: os.environ.get(key) for key in keys}
    try:
        os.environ[keys[0]] = str(profile["policy_file"])
        os.environ["TOKENIZERS_PARALLELISM"] = "false"
        active_policy.cache_clear()
        policy = execution_policy("incident_io")
        config, directory, served, endpoint = read_config(profile["tokenizer_file"])
        if (policy.sha256 != profile["policy_sha256"]
                or _digest(profile["tokenizer_file"]) != profile["tokenizer_sha256"]
                or (profile["tokenizer_file"].parent / config["investigation_policy"]).resolve()
                != profile["policy_file"] or policy.model.protocol != "chat_completions"
                or policy.model.tokenizer["served_model"] != served
                or policy.model.serving_context_tokens != config["max_model_len"]):
            raise ReplayError("tokenizer_policy_mismatch")
        app = make_app(config, directory, served, endpoint)
        meter = BackendTokenMeter(policy.model, transport=httpx.ASGITransport(app=app))
        replay = Replay(profile, live, policy, meter)
        try:
            yield replay
        except BaseException as exc:
            replay.save("failure.json", {"code": exc.code if isinstance(exc, ReplayError) else "replay_failed"})
            raise
    finally:
        active_policy.cache_clear()
        for key, value in previous.items():
            if value is None:
                os.environ.pop(key, None)
            else:
                os.environ[key] = value
