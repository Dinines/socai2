"""Generate one synthetic batch and validate with the actual Fusion adapters."""
from __future__ import annotations

import hashlib
import ipaddress
import json
import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from uuid import UUID, uuid5

from acceptance_clients import require
from acceptance_materials import read_json
from ocsf_acceptance_contract import Manifest, Profile

ROOT = Path(__file__).resolve().parents[2]


def encoded(value):
    def scalar(item):
        if isinstance(item, datetime):
            return (item.replace(tzinfo=UTC) if item.tzinfo is None else item).isoformat()
        if isinstance(item, UUID):
            return str(item)
        raise TypeError("unsupported evidence scalar")
    return (json.dumps(value, ensure_ascii=False, sort_keys=True, indent=2, default=scalar) + "\n").encode()


def digest(data):
    return hashlib.sha256(data).hexdigest()


def save(path, value, *, exclusive=False):
    """Private atomic snapshot; an exclusive intent is never rewritten."""
    path = Path(path)
    data = encoded(value)
    if exclusive:
        with path.open("xb") as stream:
            os.chmod(path, 0o600)
            stream.write(data)
        return
    temporary = path.with_suffix(path.suffix + ".tmp")
    with temporary.open("wb") as stream:
        os.chmod(temporary, 0o600)
        stream.write(data)
    os.replace(temporary, path)


def new_directory(path):
    path = Path(path)
    path.mkdir(parents=True, exist_ok=False, mode=0o700)
    return path


def load_profile(path):
    path = Path(path).resolve()
    profile = Profile.model_validate(read_json(path))
    for name in type(profile.policies).model_fields:
        setattr(profile.policies, name, str((path.parent / getattr(profile.policies, name)).resolve()))
    for config, names in ((profile.connections.kafka, ("producer_env_file",)),
                          (profile.connections.postgres, ("database_url_file",)),
                          (profile.connections.lake, ("password_file", "ca_certs"))):
        for name in names:
            if getattr(config, name):
                setattr(config, name, str((path.parent / getattr(config, name)).resolve()))
    return profile


class Native:
    def __init__(self, profile):
        root = ROOT / "services/fusion"
        if "app" in sys.modules:
            require(any(Path(p).resolve() == root / "app" for p in sys.modules["app"].__path__),
                    "foreign_app_module_use_standalone_cli")
        if str(root) not in sys.path:
            sys.path.insert(0, str(root))
        from app.services.lake_alert_receiver import ReceivePolicy, adapt_alert
        from app.services.lake_alert_selection import SelectionPolicy, ref_value, select_alert
        from app.services.lake_ingress import IngressProfile, KafkaPosition, adapt_ocsf
        from app.services.socai2_projection import material_id
        self.adapt, self.select, self.receive = adapt_ocsf, select_alert, adapt_alert
        self.ref, self.position, self.material_id = ref_value, KafkaPosition, material_id
        self.ingress = IngressProfile.load(profile.policies.ingress, database=profile.connections.lake.database)
        self.selection = SelectionPolicy.load(profile.policies.selection)
        self.receiver = ReceivePolicy.load(profile.policies.receive)
        scope = profile.scope
        require(all(getattr(self.ingress, k) == getattr(scope, k)
                    for k in ("tenant_id", "source_namespace", "connector_type", "mapping_version"))
                and scope.topic in self.ingress.topics, "ingress_scope_mismatch")
        require(self.selection.immutable and self.selection.body["database"] == self.ingress.database
                and self.selection.scope() == {k: getattr(scope, k) for k in ("tenant_id", "source_namespace", "mapping_version")},
                "selection_scope_mismatch")
        require(self.receiver.body["source"] == scope.source
                and self.receiver.body["connector_type"] == scope.receive_connector_type
                and self.receiver.body["postgres_database"] == profile.connections.postgres.expected_database,
                "receiver_scope_mismatch")
        query = read_json(Path(profile.policies.query))
        require(query.get("version") == "socai2.lake-query.v1" and query.get("database") == self.ingress.database
                and self.selection.scope() in query.get("scopes", []), "query_scope_not_configured")

    def validate(self, value, role, *, position=None):
        row = self.adapt(value, profile=self.ingress,
                         position=position or self.position(self.ingress.topics[0], 0, 0)).row
        require(row["parse_status"] == "ok", "native_ingress_rejected_record")
        selected = self.select(row, self.selection)
        require(selected["action"] == ("new_alert_candidate" if role == "alert" else "lake_only"),
                "native_selection_role_mismatch")
        alert = self.receive(row, self.selection, self.receiver, decision=selected) if role == "alert" else None
        return row, selected, alert


def frozen(profile_path, profile):
    files = {k: Path(getattr(profile.policies, k)) for k in type(profile.policies).model_fields}
    ingress = read_json(files["ingress"])
    files["storage"] = files["ingress"].parent / ingress["storage_policy_file"]
    return {"profile_sha256": digest(Path(profile_path).read_bytes()),
            "policy_sha256": {k: digest(p.read_bytes()) for k, p in files.items()}}


def generated(profile):
    """Only synthetic observations, never expected verdicts or cleanup markers."""
    s, namespace = profile.scenario, UUID(profile.batch_id)
    suffix = namespace.hex
    hostname, username = s.hostname_prefix + "-" + suffix, s.username_prefix + "-" + suffix
    network = ipaddress.ip_network(s.entity_network)
    address = str(network.network_address + (namespace.int % (network.num_addresses - 2) + 1))
    start = round(datetime.fromisoformat(s.event_time.replace("Z", "+00:00")).timestamp() * 1000)

    def base(key, cls, category, offset, alert=False):
        return {"class_uid": cls, "category_uid": category, "activity_id": 1, "type_uid": cls * 100 + 1,
                "time": start + offset * s.spacing_milliseconds,
                "severity_id": s.alert_severity_id if alert else s.context_severity_id,
                "is_alert": alert, "metadata": {"uid": str(uuid5(namespace, key)), "version": "1.9.0",
                    "product": {"name": s.product_name, "vendor_name": s.vendor_name}},
                "device": {"hostname": hostname, "ip": address},
                "src_endpoint": {"hostname": hostname, "ip": address}}

    login = base("context-auth", 3002, 3, 0)
    login.update(user={"name": username}, status_id=1)
    records = [("context-auth", "context", login)]
    for index, observation in enumerate(s.observations):
        process = {"name": observation.process_name, "cmd_line": observation.command_line}
        context = base(f"context-process-{index + 1}", 1007, 1, index + 1)
        context.update(process=process, actor={"user": {"name": username}})
        records.append((f"context-process-{index + 1}", "context", context))
    for index, observation in enumerate(s.observations):
        alert = base(f"alert-{index + 1}", 2004, 2, index + 3, True)
        alert.update(status_id=1, actor={"user": {"name": username},
                     "process": {"name": observation.process_name, "cmd_line": observation.command_line}},
                     finding_info={"title": observation.title, "desc": observation.description,
                         "analytic": {"uid": str(uuid5(namespace, f"analytic-{index + 1}")), "name": observation.analytic_name},
                         "attacks": [{"technique": {"uid": observation.technique_uid}, "tactic": {"uid": s.tactic_uid}}]})
        records.append((f"alert-{index + 1}", "alert", alert))
    return records


def prepare(profile_path, output):
    profile = load_profile(profile_path)
    native, records, wires = Native(profile), [], {}
    for key, role, value in generated(profile):
        data = encoded(value)
        require(len(data) <= profile.max_record_bytes, "wire_record_too_large")
        _, _, alert = native.validate(data, role)
        if alert:
            require(alert.mitre_tactics == [profile.scenario.tactic_uid]
                    and alert.mitre_techniques == [value["finding_info"]["attacks"][0]["technique"]["uid"]],
                    "native_attack_labels_mismatch")
        path = "wire/" + key + ".json"
        wires[path] = data
        records.append({"path": path, "uid": value["metadata"]["uid"], "role": role, "wire_sha256": digest(data)})
    manifest = Manifest(version="socai2.ocsf-acceptance-batch.v1", batch_id=profile.batch_id,
                        scope=profile.scope, records=records)
    output = new_directory(output)
    (output / "wire").mkdir(mode=0o700)
    for path, data in wires.items():
        target = output / path
        target.write_bytes(data)
        target.chmod(0o600)
    save(output / "profile.json", profile.model_dump())
    save(output / "frozen.json", frozen(profile_path, profile))
    save(output / "manifest.json", manifest.model_dump())
    return manifest


def load_batch(profile_path, directory):
    directory = Path(directory).resolve()
    profile = load_profile(profile_path)
    manifest = Manifest.model_validate(read_json(directory / "manifest.json"))
    require(profile.batch_id == manifest.batch_id and profile.scope == manifest.scope, "batch_profile_scope_mismatch")
    require(read_json(directory / "frozen.json") == frozen(profile_path, profile), "frozen_profile_or_policy_changed")
    native, wires = Native(profile), {}
    for record in manifest.records:
        path = directory / record.path
        require(path.resolve().is_relative_to(directory) and not path.is_symlink(), "wire_path_outside_batch")
        data = path.read_bytes()
        require(len(data) <= profile.max_record_bytes and digest(data) == record.wire_sha256, "frozen_wire_changed")
        require(read_json(path)["metadata"]["uid"] == record.uid, "manifest_uid_mismatch")
        native.validate(data, record.role)
        wires[record.uid] = data
    return profile, manifest, native, wires
