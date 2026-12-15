"""One-shot service checks. No dispatcher, ledger, model generation or point writes."""

import asyncio
import json
import os
import secrets
import sys
from pathlib import Path

import httpx
from app.core.airgap import is_host_allowed_for_airgap
from app.socai2 import knowledge_config
from app.socai2.knowledge_vectors import Vectors


def require(ok, code):
    if not ok:
        raise RuntimeError(code)


async def run(mode):
    path = os.environ["SOCAI2_INVESTIGATION_HISTORY_PROFILE"]
    cfg, fingerprint = knowledge_config.load(profile_path=path)
    memory = json.loads(
        Path(os.environ["SOCAI2_INVESTIGATION_MEMORY_PROFILE"]).read_bytes()
    )
    require(
        memory["use_history"]
        and not knowledge_config.configured()
        and cfg.history.source == "alert_reference"
        and not cfg.history.sync_after_adopted_triage
        and cfg.embedding.protocol == "ollama",
        "dedicated_profile",
    )
    for target in [cfg.embedding.url, cfg.vector.url]:
        require(
            target.host == os.environ["HISTORY_HOST"]
            and is_host_allowed_for_airgap(target.host)
            and not target.username
            and not target.password,
            "host",
        )
    vector = Vectors(cfg)
    result = {"fingerprint": fingerprint}
    async with httpx.AsyncClient(
        timeout=cfg.embedding.timeout_seconds, trust_env=False
    ) as client:
        for name, endpoint in [
            ("embedding_version", cfg.embedding.url),
            ("vector_version", cfg.vector.url),
        ]:
            url = httpx.URL(str(endpoint)).copy_with(
                path="/api/version" if name == "embedding_version" else "/"
            )
            response = await client.get(url)
            response.raise_for_status()
            result[name] = response.json()["version"]
        tags = await client.get(
            httpx.URL(str(cfg.embedding.url)).copy_with(path="/api/tags")
        )
        tags.raise_for_status()
        (model,) = tags.json()["models"]
        result["digest"] = model["digest"]
        response = await client.get(str(cfg.vector.url).rstrip("/") + "/collections")
        require(response.status_code in (401, 403), "vector_key")
    if mode == "check":
        await vector.check()
        result["state"] = "present"
        return result
    if mode in ("absent", "create"):
        listing = await vector.request("vector", "GET", "/collections")
        require(listing["result"]["collections"] == [], "nonempty_service")
        require(
            await vector.request("vector", "GET", vector.collection, absent=True)
            is None,
            "already_present",
        )
        if mode == "absent":
            vectors = await vector.embed([secrets.token_hex(12)])
            require(
                len(vectors) == 1 and len(vectors[0]) == cfg.embedding.dimension,
                "embedding",
            )
            result["state"] = "absent"
            return result
        # One explicit, non-replayed create only. Never upsert points or replace a collection.
        response = await vector.request(
            "vector",
            "PUT",
            vector.collection,
            {"vectors": {"size": cfg.embedding.dimension, "distance": "Cosine"}},
        )
        require(response["result"] is True, "collection_create")
    require(mode in ("create", "empty"), "mode")
    await vector.check()
    count = await vector.request(
        "vector", "POST", vector.collection + "/points/count", {"exact": True}
    )
    require(count["result"]["count"] == 0, "not_empty")
    result["state"] = "empty"
    return result


if __name__ == "__main__":
    print(json.dumps(asyncio.run(run(sys.argv[1]))))
