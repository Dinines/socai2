"""Count chat and envelope tokens from a verified, read-only local model snapshot."""

import argparse
import hashlib
import ipaddress
import os
import re
from pathlib import Path
from urllib.parse import urlsplit

import tomllib
import uvicorn
from fastapi import FastAPI, HTTPException
from jinja2 import TemplateError

ASSETS = {
    "source.toml", "REVISION", "config.json", "tokenizer_config.json",
    "tokenizer.json", "chat_template.jinja",
}
COMMON = {"model", "add_special_tokens", "return_token_strs"}


def read_config(path):
    path = Path(path).resolve(strict=True)
    config = tomllib.loads(path.read_text())
    model = tomllib.loads((path.parent / config["investigation_policy"]).read_text())["model"]
    meter = model["tokenizer"]
    url = urlsplit(meter["endpoint"])
    # The service is bound only in its dedicated container network. No host port.
    ipaddress.ip_address(config["listen_host"])
    if (url.scheme != "http" or url.hostname != config["service_host"]
            or not url.port or url.username is not None or url.password is not None
            or url.query or url.fragment or not re.fullmatch(r"/[a-zA-Z0-9_./-]+", url.path)
            or meter["authentication"] != "none"):
        raise ValueError("invalid private token meter endpoint")
    capacities = [model["context_tokens"], model.get("case_context_tokens", model["context_tokens"])]
    if (any(type(n) is not int or n <= 0 for n in [*capacities, config["max_model_len"]])
            or max(capacities) != config["max_model_len"]
            or type(config["enable_thinking"]) is not bool):
        raise ValueError("invalid token meter capacity or template options")
    directory = path.parent / config["tokenizer_directory"]
    hashes = config["sha256"]
    if (directory.is_symlink() or set(hashes) != ASSETS
            or {f.name for f in directory.iterdir()} != ASSETS):
        raise ValueError("incomplete or unexpected tokenizer assets")
    for name in ASSETS:
        item = directory / name
        if (item.is_symlink() or not item.is_file() or not item.stat().st_size
                or hashlib.sha256(item.read_bytes()).hexdigest() != hashes[name]):
            raise ValueError(f"invalid tokenizer asset: {name}")
    source = tomllib.loads((directory / "source.toml").read_text())
    if (not meter["served_model"] or source["model"] != meter["served_model"]
            or not re.fullmatch(r"[a-f0-9]{40}", config["revision"])
            or source["revision"] != config["revision"]
            or (directory / "REVISION").read_text().strip() != config["revision"]):
        raise ValueError("tokenizer model or version mismatch")
    return config, directory, meter["served_model"], url


def load_tokenizer(directory):
    os.environ["HF_HUB_OFFLINE"] = "1"
    os.environ["TRANSFORMERS_OFFLINE"] = "1"
    from transformers import AutoTokenizer

    return AutoTokenizer.from_pretrained(directory, local_files_only=True, trust_remote_code=False)


def make_app(config, directory, served_model, endpoint):
    tokenizer = load_tokenizer(directory)
    limit = config["max_model_len"]
    template = (directory / "chat_template.jinja").read_text()
    if not template.strip() or tokenizer.chat_template != template or tokenizer.model_max_length < limit:
        raise ValueError("chat template or tokenizer capacity mismatch")
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    @app.post(endpoint.path)
    def count(body: dict):
        if (body.get("model") != served_model or body.get("add_special_tokens") is not False
                or body.get("return_token_strs") is not False):
            raise HTTPException(422, "token meter model or options mismatch")
        try:
            if (set(body) == COMMON | {"messages", "add_generation_prompt"}
                    and isinstance(body["messages"], list) and body["messages"]
                    and body["add_generation_prompt"] is True):
                ids = tokenizer.apply_chat_template(
                    body["messages"], tokenize=True, add_generation_prompt=True,
                    return_dict=False, enable_thinking=config["enable_thinking"],
                )
            elif set(body) == COMMON | {"prompt"} and isinstance(body["prompt"], str):
                ids = tokenizer.encode(body["prompt"], add_special_tokens=False)
            else:
                raise ValueError
        except (ValueError, TypeError, KeyError, IndexError, RuntimeError, OverflowError, TemplateError):
            # Template errors may include message content.
            raise HTTPException(422, "invalid token meter input") from None
        return {"count": len(ids), "max_model_len": limit}

    return app


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", type=Path, required=True)
    params = read_config(parser.parse_args().config)
    uvicorn.run(make_app(*params), host=params[0]["listen_host"], port=params[3].port, access_log=False)
