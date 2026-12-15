"""One local check, one explicit index write or one independent library lookup."""

import argparse
import asyncio
import hashlib
import json
import os
from pathlib import Path

import history_probe
import httpx
from app.socai2 import investigation_alert_index as index
from app.socai2 import investigation_alert_reference as refs
from app.socai2 import investigation_alert_refresh as incremental
from app.socai2.baseline_optional_sources import SourceUnavailable
from app.socai2.case_service import CaseService
from app.socai2.investigation_context_history import _reference
from app.socai2.investigation_history_schedule import exclusive
from app.socai2.knowledge_vectors import Vectors
from sqlalchemy import text
from sqlalchemy.engine import make_url
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import NullPool


def require(ok):
    if not ok:
        raise ValueError("history_run_binding_invalid")


def save(path, result):
    with path.open("x") as stream:
        json.dump(result, stream, allow_nan=False)
        stream.flush()
        os.fsync(stream.fileno())


def reader(config):
    url = make_url(Path(config["database_url_file"]).read_text().strip())
    require(
        url.drivername in ("postgresql", "postgresql+asyncpg")
        and set(url.query) == {"sslmode"}
        and url.host == config["reader_origin"]
        and url.port == config["reader_port"]
        and url.database
        and url.username
    )
    ssl = url.query["sslmode"]
    return create_async_engine(
        url.set(
            drivername="postgresql+asyncpg",
            host=config["database_host"],
            port=config["database_port"],
            query={},
        ),
        poolclass=NullPool,
        hide_parameters=True,
        connect_args={
            "ssl": False if ssl == "disable" else ssl,
            "timeout": config["connect_timeout_seconds"],
            "command_timeout": config["command_timeout_seconds"],
            "server_settings": {"default_transaction_read_only": "on"},
        },
    )


async def read_clock(service, tenant, url):
    async with service.transaction(tenant, readonly=True) as store:
        valid = await store.db.scalar(
            text("""
                SELECT current_database()=:database AND current_user=:reader
                    AND current_setting('app.current_tenant_id')=:tenant
                    AND public.current_tenant_id()=CAST(:tenant AS uuid)
                    AND current_setting('transaction_read_only')='on'
                    AND current_setting('transaction_isolation')='repeatable read'
            """),
            {"database": url.database, "reader": url.username, "tenant": str(tenant)},
        )
        require(valid)
        return await store.now()


async def library_lookup(service, manifest, profile, path, now, plan):
    """Self-query the approved library at verification time. No case is simulated."""
    tenant = manifest.tenant_id
    sources = manifest.authorized(tenant, profile, manifest.profile_sha256)
    materials = {}
    gaps = list(plan["gaps"])
    for point in plan["points"]:
        aid = point["payload"]["source_alert_id"]
        row, card = await refs.current_card(service, tenant, sources[aid], profile)
        require(point == refs.point(tenant, card, profile, manifest.profile_sha256))
        materials[aid] = row["material"]
    keys = refs.selectors(materials, now, profile, gaps)
    queries = []
    seen = set()
    for key in keys[: profile.topics.max_queries]:
        key["filters"]["exclude_alert_ids"] = []
        key["profile_sha256"] = manifest.profile_sha256
        rows, receipt = await refs.query(service, tenant, key, path, manifest)
        references = []
        for row in rows:
            item = _reference(row, key, profile)
            require(item["view"]["role"] == "historical_reference")
            reference = item["reference"]
            require(reference["source_mode"] == refs.MODE)
            seen.add(reference["document_id"])
            references.append(reference)
        if receipt["truncated"]:
            gaps.append({"reason": "history_result_truncated"})
        gaps.extend(receipt["candidates"])
        queries.append({"receipt": receipt, "references": references})
    if len(queries) < len(keys):
        gaps.append({"reason": "knowledge_query_budget"})
    expected = {point["id"] for point in plan["points"]}
    require(seen <= expected)
    if not queries:
        state = "not_queried"
    elif not seen:
        state = (
            "excluded" if any(q["receipt"]["candidates"] for q in queries) else "empty"
        )
    else:
        state = "matched" if seen == expected and not gaps else "partial"
    return {
        "state": state,
        "checked_at": now.isoformat(),
        "queries": queries,
        "gaps": gaps,
    }


def previous(config, binding):
    source = config["refresh"]
    require(
        set(source)
        == {"previous_receipt_file", "previous_receipt_sha256", "additional_alert_ids"}
    )
    file = Path(source["previous_receipt_file"])
    require(file.is_absolute())
    raw = file.read_bytes()
    require(hashlib.sha256(raw).hexdigest() == source["previous_receipt_sha256"])
    prior = json.loads(raw)
    require(prior["memory_sha256"] == binding["memory_sha256"])
    target = prior.get("next_manifest_sha256") or prior["manifest_sha256"]
    require(target == binding["manifest_sha256"])
    return prior


async def update(mode, config, folder, service, now, path, profile, manifest, binding):
    """Run each action in a fresh process and recheck the exact same approved scope."""
    prior = previous(config, binding)
    scope = config["refresh"]
    additions = scope["additional_alert_ids"]
    plan, _, raw = await incremental.prepare(
        service, manifest, profile, prior, additions
    )
    origin = {**binding, "previous_receipt_sha256": scope["previous_receipt_sha256"]}
    check = {**origin, "plan": plan}
    if mode == "refresh-check":
        await incremental.verify_points(Vectors(profile), prior["points"])
        return {**check, "state": "checked"}
    require(
        json.loads((folder / "refresh-check.json").read_bytes())
        == {**check, "state": "checked"}
    )

    def reserve(value):
        require(value == plan and previous(config, binding) == prior)
        require(
            refs.load_manifest(expected_sha256=binding["manifest_sha256"]) == manifest
        )
        save(folder / "intent.json", check)

    if mode == "refresh":
        require(not (folder / "intent.json").exists())
        result = await incremental.refresh(
            service, path, manifest, prior, additions, plan, reserve=reserve
        )
        return {**origin, **result}
    require(mode == "refresh-query")
    saved = json.loads((folder / "refresh.json").read_bytes())
    require(saved["state"] in ("completed", "partial", "unchanged"))
    require(all(saved[k] == v for k, v in {**origin, **plan}.items()))
    vectors = Vectors(profile)
    await incremental.verify_points(vectors, plan["points"])
    if not raw:
        return {
            **origin,
            "state": "no_eligible_references",
            "point_readback": vectors.calls,
            "next_manifest_sha256": None,
            "gaps": plan["gaps"],
        }
    next_manifest = refs.Manifest.model_validate_json(raw)
    lookup = await library_lookup(service, next_manifest, profile, path, now, plan)
    require(refs.load_manifest(expected_sha256=binding["manifest_sha256"]) == manifest)
    require(previous(config, binding) == prior)
    require(refs.selected_profile(path, binding["profile_sha256"]) == profile)
    require(
        (await incremental.prepare(service, manifest, profile, prior, additions))[0]
        == plan
    )
    await incremental.verify_points(vectors, plan["points"])
    file = folder / "next-manifest.json"
    with file.open("xb") as stream:
        stream.write(raw)
        stream.flush()
        os.fsync(stream.fileno())
    require(
        hashlib.sha256(file.read_bytes()).hexdigest() == plan["next_manifest_sha256"]
    )
    return {
        **origin,
        "point_readback": vectors.calls,
        "next_manifest_sha256": plan["next_manifest_sha256"],
        **lookup,
    }


async def run(mode, config, folder):
    path = os.environ[refs.PROFILE]
    # The dispatcher holds this same read-only profile lock while it owns upkeep.
    with exclusive(path):
        return await _run(mode, config, folder, path)


async def _run(mode, config, folder, path):
    binding = {
        "profile_sha256": config["history_sha256"],
        "manifest_sha256": config["manifest_sha256"],
        "memory_sha256": config["memory_sha256"],
    }
    memory_path = Path(os.environ["SOCAI2_INVESTIGATION_MEMORY_PROFILE"])
    require(
        hashlib.sha256(memory_path.read_bytes()).hexdigest() == binding["memory_sha256"]
    )
    manifest = refs.load_manifest(expected_sha256=binding["manifest_sha256"])
    profile = refs.selected_profile(path, binding["profile_sha256"])
    manifest.authorized(manifest.tenant_id, profile, binding["profile_sha256"])
    require(Path(config["ready_file"]).read_text().strip() == binding["profile_sha256"])
    result = await history_probe.run("check")
    require(result["fingerprint"] == binding["profile_sha256"])
    require(result["digest"] == config["model_manifest_sha256"])
    engine = reader(config)
    try:
        service = CaseService(async_sessionmaker(engine, expire_on_commit=False))
        now = await read_clock(service, manifest.tenant_id, engine.url)
        if mode.startswith("refresh"):
            return await update(
                mode, config, folder, service, now, path, profile, manifest, binding
            )
        if mode == "check":
            points, _, gaps = await index.prepare(service, manifest, profile)
            vectors = Vectors(profile)
            if points:
                await index.inspect_points(vectors, points, empty=True)
            return {
                **binding,
                "state": "not_attempted"
                if not points
                else "partial"
                if gaps
                else "checked",
                "points": points,
                "gaps": gaps,
                "calls": vectors.calls,
            }
        prior = json.loads((folder / "check.json").read_bytes())
        require(prior["state"] in ("checked", "partial"))

        def same_plan(value):
            require(all(value[name] == prior[name] for name in ("points", "gaps")))
            require(all(prior[k] == v for k, v in binding.items()))

        def reserve(value):
            same_plan(value)
            require(
                refs.load_manifest(expected_sha256=binding["manifest_sha256"])
                == manifest
            )
            save(folder / "intent.json", {**binding, **value})

        same_plan(prior)
        if mode == "index":
            require(not (folder / "intent.json").exists())
            result = await index.index_once(service, path, manifest, reserve=reserve)
            return {**binding, **result}
        require(mode == "query")
        saved = json.loads((folder / "index.json").read_bytes())
        require(saved["state"] in ("completed", "partial"))
        require(all(saved[k] == v for k, v in binding.items()))
        same_plan(saved)
        vectors = Vectors(profile)
        await index.inspect_points(vectors, saved["points"], empty=False)
        lookup = await library_lookup(service, manifest, profile, path, now, saved)
        return {**binding, "point_readback": vectors.calls, **lookup}
    finally:
        await engine.dispose()


def main(mode, config):
    folder = Path(config["state_directory"])
    output = folder / (mode + ".json")
    require(folder.is_absolute() and folder.is_dir() and not output.exists())
    try:
        result = asyncio.run(run(mode, config, folder))
    except Exception as exc:
        unknown = (
            mode in ("index", "refresh") and (folder / "intent.json").exists()
        ) or isinstance(exc, (TimeoutError, httpx.TransportError))
        result = {
            "state": "unknown" if unknown else "failed",
            "reason": str(exc)
            if isinstance(exc, SourceUnavailable)
            else type(exc).__name__,
        }
        save(output, result)
        raise
    save(output, result)


if __name__ == "__main__":
    os.umask(0o077)
    parser = argparse.ArgumentParser()
    parser.add_argument(
        "mode",
        choices=(
            "check",
            "index",
            "query",
            "refresh-check",
            "refresh",
            "refresh-query",
        ),
    )
    parser.add_argument("--config", type=Path, required=True)
    args = parser.parse_args()
    main(args.mode, json.loads(args.config.read_bytes()))
