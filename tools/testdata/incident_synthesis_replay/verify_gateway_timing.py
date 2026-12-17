"""Run once per scenario inside a disposable, network-disabled LiteLLM image.

Mount only gateway_timing.py, this file, runtime.py and transport.py as one
package. The output directory must be empty. No vendor endpoint or credentials.
"""

import asyncio
import hashlib
import json
import os
import shutil
import sys
from pathlib import Path
from tempfile import TemporaryDirectory
from uuid import uuid4

import httpx
import uvicorn
from aiohttp import web

from .runtime import write_once
from .transport import _MILESTONES, read_gateway_timing


async def verify(scenario, root, temp):
    assert scenario in {"headers", "body", "complete"}
    assert os.listdir("/sys/class/net") == ["lo"] and not any(root.iterdir())
    directory = root / "shared"
    directory.mkdir(mode=0o700)
    os.environ["SOCAI_GATEWAY_TIMING_DIR"] = str(directory)
    os.environ["CONFIG_FILE_PATH"] = str(temp / "config.yaml")
    shutil.copyfile(Path(__file__).with_name("gateway_timing.py"), temp / "gateway_timing.py")
    key = "sk-" + uuid4().hex
    identifier = str(uuid4())
    digest = hashlib.sha256(identifier.encode("ascii")).hexdigest()
    write_once(directory / "expected-call.json", {"call_sha256": digest})
    calls = 0
    release = asyncio.Event()
    received = asyncio.Event()
    token = uuid4().hex

    async def upstream(request):
        nonlocal calls
        calls += 1
        raw = await request.read()
        assert token.encode() in raw and identifier.encode() not in raw
        assert "x-litellm-call-id" not in request.headers
        received.set()
        content = json.dumps({
            "id": uuid4().hex, "object": "chat.completion", "created": 1, "model": "loopback",
            "choices": [{"index": 0, "message": {"role": "assistant", "content": token}, "finish_reason": "stop"}],
        }).encode()
        if scenario == "headers":
            await release.wait()
        response = web.StreamResponse(headers={"Content-Type": "application/json", "Content-Length": str(len(content))})
        await response.prepare(request)
        await response.write(content[:2])
        if scenario == "body":
            await release.wait()
        await response.write_eof(content[2:])
        return response

    app = web.Application()
    app.router.add_post("/v1/chat/completions", upstream)
    runner = web.AppRunner(app, access_log=None)
    await runner.setup()
    await web.TCPSite(runner, "127.0.0.1", 0).start()
    config = {
        "model_list": [{"model_name": "loopback", "litellm_params": {
            "model": "openai/loopback", "api_base": f"http://127.0.0.1:{runner.addresses[0][1]}/v1",
            "api_key": key, "max_retries": 0,
        }}],
        "router_settings": {"num_retries": 0, "fallbacks": []},
        "litellm_settings": {"callbacks": ["gateway_timing.callback"], "turn_off_message_logging": True,
                             "num_retries": 0, "telemetry": False},
        "general_settings": {"master_key": key},
    }
    (temp / "config.yaml").write_text(json.dumps(config))
    from litellm.proxy.proxy_server import app as gateway

    server = uvicorn.Server(uvicorn.Config(gateway, host="127.0.0.1", port=0, access_log=False, log_level="critical"))
    task = asyncio.create_task(server.serve())
    stages = []

    async def trace(name, _info):
        if name in _MILESTONES:
            stages.append(_MILESTONES[name][0])

    try:
        while not server.started:
            assert not task.done()
            await asyncio.sleep(0.01)
        port = server.servers[0].sockets[0].getsockname()[1]
        status = None
        async with httpx.AsyncClient(timeout=3, trust_env=False) as client:
            try:
                result = await client.post(
                    f"http://127.0.0.1:{port}/v1/chat/completions",
                    headers={"Authorization": "Bearer " + key, "x-litellm-call-id": identifier},
                    json={"model": "loopback", "messages": [{"role": "user", "content": token}], "stream": False},
                    extensions={"trace": trace},
                )
                status = result.status_code
                assert status == 200 and result.json()["choices"][0]["message"]["content"] == token
            except httpx.ReadTimeout:
                assert scenario != "complete"

        receipt = root / "transport.json"
        write_once(receipt, {"call_sha256": digest, "timing": {"last_stage": stages[-1]}, "http_status": status})
        timing = read_gateway_timing(receipt, directory)
        observed = [name for name, elapsed in timing.items() if elapsed is not None]
        wanted = ["gateway_pre", "upstream_request_started", "upstream_body_written"]
        if scenario != "headers":
            wanted.extend(["upstream_headers_received", "upstream_first_body_chunk"])
        if scenario == "complete":
            wanted.extend(["upstream_body_completed", "gateway_success"])
        assert received.is_set() and calls == 1
        assert stages[-1] == ("body_received" if scenario == "complete" else "waiting_headers")
        assert observed == wanted
        lines = directory / "timings.jsonl"
        assert lines.stat().st_mode & 0o777 == 0o600
        assert [json.loads(line)["stage"] for line in lines.read_bytes().splitlines()] == wanted
        write_once(root / "at_client_end.json", timing)
    finally:
        release.set()
        server.should_exit = True
        await task
        await runner.cleanup()
    assert calls == 1


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit(1)
    with TemporaryDirectory() as work:
        asyncio.run(verify(sys.argv[1], Path(sys.argv[2]), Path(work)))
