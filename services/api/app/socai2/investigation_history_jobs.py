"""Bounded maintenance of one explicitly handed off library. Never expand its approved scope."""

import hashlib
import json
import os
import re
from pathlib import Path
from uuid import UUID, uuid4

import httpx
from app.core.airgap import enforce_airgap_for_url
from sqlalchemy import text

from . import investigation_alert_reference as refs
from . import investigation_alert_refresh as delta
from . import investigation_history_schedule as schedule
from . import knowledge_config
from .baseline_optional_sources import SourceUnavailable
from .knowledge_vectors import Vectors

MEMORY = "SOCAI2_INVESTIGATION_MEMORY_PROFILE"


def checked(file, expected):
    path = Path(file)
    if not path.is_absolute():
        raise ValueError
    raw = path.read_bytes()
    if hashlib.sha256(raw).hexdigest() != expected:
        raise SourceUnavailable("history_handoff_mismatch")
    return raw


def previous(cfg, active):
    """The immutable seed also bounds all subsequent receipts, including dormant identities."""
    base = refs.load_manifest(expected_sha256=cfg["manifest_sha256"])
    seed = json.loads(
        checked(cfg["previous_receipt_file"], cfg["previous_receipt_sha256"])
    )
    if (
        seed["memory_sha256"] != cfg["memory_sha256"]
        or (seed.get("next_manifest_sha256") or seed["manifest_sha256"])
        != cfg["manifest_sha256"]
    ):
        raise SourceUnavailable("history_handoff_mismatch")
    if active is None:
        return base, seed
    folder = Path(cfg["state_directory"]) / UUID(active["batch"]).hex
    prior = json.loads(checked(folder / "refresh.json", active["receipt_sha256"]))
    authorized = seed.get("alert_ids", [str(s.alert_id) for s in base.sources])
    if (
        prior["alert_ids"] != authorized
        or prior["memory_sha256"] != cfg["memory_sha256"]
        or prior["next_manifest_sha256"] != active["manifest_sha256"]
    ):
        raise SourceUnavailable("history_handoff_mismatch")
    if active["manifest_sha256"] is None:
        if prior["points"]:
            raise SourceUnavailable("history_handoff_mismatch")
        return base, prior
    manifest = refs.Manifest.model_validate_json(
        checked(folder / "manifest.json", active["manifest_sha256"])
    )
    if not {str(s.alert_id) for s in manifest.sources} <= set(authorized):
        raise SourceUnavailable("history_handoff_mismatch")
    return manifest, prior


def selected_manifest(path):
    """A reader may use the old frozen contract or a fully verified generation, never an intent."""
    try:
        cfg, directory, binding = schedule.config(path)
        doc = schedule.read(directory, binding)
        if doc["intent"]:
            raise SourceUnavailable("history_refresh_unconfirmed")
        active = doc["active"]
        manifest, prior = previous(cfg, active)
        if not prior["points"]:
            raise SourceUnavailable("history_no_eligible_references")
        return manifest
    except (OSError, TypeError, KeyError, ValueError, AttributeError):
        raise SourceUnavailable("history_handoff_mismatch") from None


async def check_origin(service, tenant, cfg, profile):
    async with service.transaction(tenant, readonly=True) as store:
        ok = await store.db.scalar(
            text("""
            SELECT current_database()=:database AND current_user=:role
               AND current_setting('app.current_tenant_id')=:tenant
               AND public.current_tenant_id()=CAST(:tenant AS uuid)
               AND current_setting('transaction_read_only')='on'
               AND current_setting('transaction_isolation')='repeatable read'
        """),
            {
                "tenant": str(tenant),
                "database": cfg["database"],
                "role": cfg["database_role"],
            },
        )
        if not ok:
            raise SourceUnavailable("history_database_mismatch")
    url = httpx.URL(str(profile.embedding.url)).copy_with(path="/api/tags")
    enforce_airgap_for_url(str(url))
    async with httpx.AsyncClient(
        timeout=profile.embedding.timeout_seconds, trust_env=False
    ) as client:
        tags = await client.get(url)
        tags.raise_for_status()
        (model,) = tags.json()["models"]
        if model["digest"] != cfg["model_manifest_sha256"]:
            raise SourceUnavailable("history_embedding_mismatch")


class HistoryJob:
    def __init__(self, service, tenant):
        self.service, self.tenant = service, tenant
        self.profile_path = os.environ[refs.PROFILE]

    def validate(self, cfg):
        profile = refs.selected_profile(self.profile_path, cfg["profile_sha256"])
        memory = json.loads(checked(os.environ[MEMORY], cfg["memory_sha256"]))
        ready = Path(cfg["ready_file"])
        if (
            UUID(cfg["tenant_id"]) != self.tenant
            or not ready.is_absolute()
            or ready.read_text().strip() != cfg["profile_sha256"]
            or memory["use_history"] is not True
            or knowledge_config.configured()
            or profile.history.sync_after_adopted_triage
            or profile.embedding.protocol != "ollama"
            or profile.embedding.url.host != profile.vector.url.host
            or any(
                url.username or url.password
                for url in (profile.embedding.url, profile.vector.url)
            )
            or not re.fullmatch("[0-9a-f]{64}", cfg["model_manifest_sha256"])
            or not cfg["database"]
            or not cfg["database_role"]
        ):
            raise SourceUnavailable("history_handoff_mismatch")
        manifest, prior = previous(cfg, None)
        manifest.authorized(self.tenant, profile, cfg["profile_sha256"])
        delta._scope(manifest, profile, prior, [])
        return profile

    async def run(self, cfg, action, active, intent):
        profile = self.validate(cfg)
        await check_origin(self.service, self.tenant, cfg, profile)
        manifest, prior = previous(cfg, active)
        manifest.authorized(self.tenant, profile, cfg["profile_sha256"])
        plan, _, raw = await delta.prepare(self.service, manifest, profile, prior, [])
        vectors = Vectors(profile)
        await delta.verify_points(vectors, prior["points"])
        counts = {key: len(plan[key]) for key in ("upsert", "retire", "gaps", "points")}
        counts["kept"] = plan["kept"]
        if action == "check":
            return "checked", counts, active
        if not plan["upsert"] and not plan["retire"]:
            return "unchanged", counts, active

        folder = Path(cfg["state_directory"]) / uuid4().hex

        def reserve(value):
            self.validate(cfg)
            if previous(cfg, active) != (manifest, prior) or value != plan:
                raise SourceUnavailable("history_refresh_plan_changed")
            folder.mkdir(mode=0o700)
            schedule.save(folder / "plan.json", plan)
            intent(folder.name)

        result = await delta.refresh(
            self.service,
            self.profile_path,
            manifest,
            prior,
            [],
            plan,
            reserve=reserve,
            reload=lambda: previous(cfg, active)[0],
        )
        self.validate(cfg)
        if (
            previous(cfg, active) != (manifest, prior)
            or (await delta.prepare(self.service, manifest, profile, prior, []))[0]
            != plan
        ):
            raise SourceUnavailable("history_refresh_plan_changed")
        await delta.verify_points(vectors, plan["points"])
        if raw is not None:
            with (folder / "manifest.json").open("xb") as f:
                f.write(raw)
                f.flush()
                os.fsync(f.fileno())
        receipt = folder / "refresh.json"
        schedule.save(
            receipt,
            {
                **result,
                "memory_sha256": cfg["memory_sha256"],
                "manifest_sha256": cfg["manifest_sha256"],
            },
        )
        target = {
            "batch": folder.name,
            "manifest_sha256": plan["next_manifest_sha256"],
            "receipt_sha256": hashlib.sha256(receipt.read_bytes()).hexdigest(),
        }
        current, proof = previous(cfg, target)
        current.authorized(self.tenant, profile, cfg["profile_sha256"])
        delta._scope(current, profile, proof, [])
        if proof["points"] != plan["points"]:
            raise SourceUnavailable("history_handoff_mismatch")
        return result["state"] if raw else "empty", counts, target
