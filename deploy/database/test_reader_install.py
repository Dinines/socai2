"""Meaningful deployment checks. Set SOCAI2_READER_TEST_CONFIG for isolated PG tests."""

import json
import os
import subprocess
from pathlib import Path

import install_reader
import pytest


def test_one_increment_is_shared_by_new_and_existing_installs():
    increment = install_reader.render("reader_public_lookups_20261107.sql")
    for entry in ("init_socai2_v1_2_reader.sql", "upgrade_socai2_v1_2_reader.sql"):
        body = install_reader.render(entry)
        assert body.count(increment) == 1
        assert "reader_freshness_target_mismatch" in body
        assert "verified_socai2_v1_2_reader" in body
    with pytest.raises(ValueError, match="invalid_sql_include"):
        install_reader.render("../../secret.sql")


def test_password_profile_runs_without_inherited_certificate_configuration(monkeypatch):
    from types import SimpleNamespace
    cfg = install_reader.load_profile(install_reader.HERE / "reader-install.example.toml")
    assert cfg["environment"]["PGSSLMODE"] == "require"
    monkeypatch.setenv("PGSSLROOTCERT", "/missing/old-ca.crt")
    monkeypatch.setenv("PGSSLCERT", "/missing/old-client.crt")
    monkeypatch.setenv("PGSSLKEY", "/missing/old-client.key")
    calls = []
    def run(command, **kwargs):
        calls.append((command, kwargs))
        return SimpleNamespace(returncode=0)
    monkeypatch.setattr(install_reader.subprocess, "run", run)
    assert install_reader.execute(cfg, "verify").returncode == 0
    command, kwargs = calls[0]
    assert command[command.index("-d") + 1] == cfg["database"]
    assert kwargs["env"]["PGSSLMODE"] == "require"
    assert not {"PGSSLROOTCERT", "PGSSLCERT", "PGSSLKEY"} & kwargs["env"].keys()


@pytest.mark.parametrize("change", [{"environment": {}}, {"transport": ""}, {"psql_argv": ["psql"]}])
def test_missing_connection_never_uses_libpq_defaults(tmp_path, change):
    import tomllib
    raw = tomllib.loads((install_reader.HERE / "reader-install.example.toml").read_text())
    raw.update(change)
    path = tmp_path / "profile.toml"
    sections = {"environment", "cleanup", "analysis", "analysis_ingress"}
    body = "\n".join(f"{k} = {json.dumps(v)}" for k, v in raw.items() if k not in sections)
    for key in sections:
        if key in raw:
            body += f"\n[{key}]\n" + "\n".join(f"{k} = {json.dumps(v)}" for k, v in raw[key].items())
    path.write_text(body)
    with pytest.raises(ValueError):
        install_reader.load_profile(path)


def test_lifecycle_new_and_upgrade_share_guarded_increment():
    increment = install_reader.render(install_reader.ANALYSIS_MIGRATION)
    for entry in ("analysis_lifecycle.sql", "init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(entry)
        assert body.count(increment) == 1
        assert "socai2.migration.expected_database" in body
        assert ":'analysis_lock_timeout'" in body and ":'analysis_statement_timeout'" in body
    cfg = install_reader.load_profile(install_reader.HERE / "reader-install.example.toml")
    cfg.pop("analysis")
    with pytest.raises(ValueError, match="analysis_migration_configuration_required"):
        install_reader.execute(cfg, "analysis-lifecycle")


def test_initial_task_ingress_requires_explicit_role_and_same_new_install_grants():
    grants = install_reader.render("analysis_ingress_access.sql")
    assert install_reader.render("init_socai2_current_reader.sql").count(grants) == 1
    assert "GRANT SELECT,INSERT ON socai2.analysis_tasks,socai2.analysis_subject_state" in grants
    cfg = install_reader.load_profile(install_reader.HERE / "reader-install.example.toml")
    cfg.pop("analysis_ingress")
    with pytest.raises(ValueError, match="analysis_ingress_configuration_required"):
        install_reader.execute(cfg, "analysis-ingress")


def test_human_assessment_increment_shared_by_upgrade_and_fresh_install():
    increment = install_reader.render(install_reader.HUMAN_MIGRATION)
    for entry in (install_reader.ENTRIES["human-assessment"], "init_socai2_current.sql",
                  "init_socai2_current_reader.sql"):
        assert install_reader.render(entry).count(increment) == 1
    assert "human_verdict" in install_reader.render(install_reader.ENTRIES["verify"])
    assert "human_verdict" not in install_reader.render("init_socai2_v1.sql")


def test_response_advice_upgrade_and_fresh_install_share_scoped_grants():
    migration = install_reader.render(install_reader.ADVICE_MIGRATION)
    upgrade = install_reader.render(install_reader.ENTRIES["response-advice"])
    assert upgrade.count(migration) == 1
    assert "response_advice_migration_target_mismatch" in migration
    assert "137_socai2_human_assessment.sql" in migration
    assert "FORCE ROW LEVEL SECURITY" in migration
    assert "FOREIGN KEY (tenant_id,task_id)" in migration
    assert "UNIQUE (tenant_id,subject_type,subject_id,version_id,schema_version)" in migration
    assert ":'analysis_lock_timeout'" in upgrade and ":'analysis_statement_timeout'" in upgrade
    assert 'GRANT SELECT,INSERT,UPDATE ON socai2.response_advice_tasks,socai2.response_advice_attempts TO :"analysis_writer_role"' in upgrade
    assert 'GRANT SELECT ON socai2.response_advice_tasks TO :"reader_role"' in upgrade
    assert ('GRANT SELECT (tenant_id,task_id,attempt,started_at,ended_at,state,advice,sha256,error_code) '
            'ON socai2.response_advice_attempts TO :"reader_role"') in " ".join(upgrade.split())
    assert "GRANT SELECT ON socai2.response_advice_attempts" not in upgrade
    assert "socai2.case_alerts, socai2.case_assessment_members, socai2.run_members, socai2.result_members" in upgrade
    assert 'GRANT EXECUTE ON FUNCTION socai2.task_feedback_signature(jsonb) TO :"analysis_writer_role"' in upgrade
    assert "DELETE" not in upgrade
    for entry in ("init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(entry)
        assert body.count(upgrade) == 1
        assert body.index(install_reader.render(install_reader.HUMAN_MIGRATION)) < body.index(upgrade)
    assert "response_advice" not in install_reader.render("init_socai2_v1.sql")
    verification = install_reader.render(install_reader.ENTRIES["verify"])
    assert "CASE WHEN response_advice THEN 2 ELSE 0 END" in verification
    assert "CASE WHEN response_advice THEN 23 ELSE 0 END" in verification
    assert "a.attname NOT IN ('request','receipt')" in verification
    with pytest.raises(ValueError, match="analysis_migration_configuration_required"):
        install_reader.sql_variables({}, "response-advice")


def test_task_times_use_same_additive_migration_for_upgrade_and_fresh_install():
    increment = install_reader.render(install_reader.TASK_TIMES_MIGRATION)
    for entry in ("analysis_task_times.sql", "init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(entry)
        assert body.count(increment) == 1
        assert ":'analysis_lock_timeout'" in body and ":'analysis_statement_timeout'" in body
    cfg = install_reader.load_profile(install_reader.HERE / "reader-install.example.toml")
    cfg.pop("analysis")
    with pytest.raises(ValueError, match="analysis_migration_configuration_required"):
        install_reader.execute(cfg, "analysis-task-times")


def test_native_fusion_support_preserves_source_tables_without_legacy_alert_store():
    sql = install_reader.render(install_reader.ENTRIES["fusion-support"])
    sources = install_reader.HERE.parent.parent / "services/api/migrations"
    assert (sources / "053_dead_letters.sql").read_text() in sql
    assert (sources / "110_ai_assets.sql").read_text().split("DO $$")[0] in sql
    sessions = (sources / "102_sessions.sql").read_text()
    assert sessions.split("-- The alert side. Additive:")[0] in sql
    policy = sessions[sessions.index("-- Written out rather than looped"):]
    policy = policy[:policy.index("    IF EXISTS")] + "END\n$$;\n"
    assert policy in sql
    assert "aisoc_app" not in sql
    assert "REVOKE" not in sql
    assert "ALTER TABLE alerts" not in sql
    assert "CREATE TABLE IF NOT EXISTS alerts" not in sql
    assert "fusion_support_target_invalid" in sql
    cfg = install_reader.load_profile(install_reader.HERE / "reader-install.example.toml")
    cfg.pop("analysis_ingress")
    with pytest.raises(ValueError, match="analysis_ingress_configuration_required"):
        install_reader.execute(cfg, "fusion-support")


@pytest.fixture(scope="module")
def config():
    path = os.environ.get("SOCAI2_READER_TEST_CONFIG")
    if not path:
        pytest.skip("explicit isolated PG profile required")
    return json.loads(Path(path).read_text())


def profile(cfg, database):
    return {"database": database, "admin_role": cfg["admin"], "function_owner": cfg["owner"],
            "reader_role": cfg["reader"], "timeout_seconds": cfg["timeout_seconds"],
            "transport": "docker_socket",
            "psql_argv": [cfg["docker"], "--context", cfg["docker_context"], "exec", "-i", cfg["container"], "psql", "-XwAtq"], "environment": {}}


def sql(cfg, db, body, *, expected=0):
    result = subprocess.run([cfg["docker"], "--context", cfg["docker_context"], "exec", "-i", cfg["container"], "psql", "-XwAtq",
                             "-U", cfg["admin"], "-d", db, "-v", "ON_ERROR_STOP=1"],
                            input=body, capture_output=True, text=True, timeout=cfg["timeout_seconds"], check=False)
    assert (result.returncode == 0) == (expected == 0), result.stderr
    return result


@pytest.fixture(scope="module")
def installed(config):
    cfg = config
    role, owner = cfg["reader"], cfg["owner"]
    # Identifiers are the same validated configuration accepted by the installer.
    for db in (cfg["fresh_database"], cfg["upgrade_database"]):
        p = Path(cfg["state_root"]) / (db + ".toml")
        raw = profile(cfg, db)
        body = "\n".join(f"{k} = {json.dumps(v)}" for k, v in raw.items() if k != "environment") + "\n[environment]\n"
        p.write_text(body)
        install_reader.load_profile(p)
    sql(cfg, cfg["admin"], f'CREATE ROLE "{owner}" NOLOGIN NOSUPERUSER NOBYPASSRLS;\n'
        f'CREATE ROLE "{role}" LOGIN NOINHERIT NOSUPERUSER NOCREATEDB NOCREATEROLE NOBYPASSRLS;\n'
        + "\n".join(f'CREATE DATABASE "{db}" OWNER "{owner}";' for db in (cfg["fresh_database"], cfg["upgrade_database"])))
    # Two entry paths: fresh 1.2; exact original V1 + its original reader grants, then upgrade.
    fresh = install_reader.execute(profile(cfg, cfg["fresh_database"]), "initialize")
    assert fresh.returncode == 0, fresh.stderr
    old = f'SET ROLE "{owner}";\n' + install_reader.render("init_socai2_v1.sql") + '\nRESET ROLE;\n'
    old += f'GRANT USAGE ON SCHEMA socai2 TO "{role}"; GRANT SELECT ON ALL TABLES IN SCHEMA socai2 TO "{role}";'
    old += f'ALTER ROLE "{role}" IN DATABASE "{cfg["upgrade_database"]}" SET default_transaction_read_only=on;'
    sql(cfg, cfg["upgrade_database"], old)
    before = sql(cfg, cfg["upgrade_database"], catalog()).stdout
    upgrade = install_reader.execute(profile(cfg, cfg["upgrade_database"]), "upgrade")
    assert upgrade.returncode == 0, upgrade.stderr
    assert before == sql(cfg, cfg["upgrade_database"], catalog()).stdout, "upgrade changed tables/columns/RLS"
    for db in (cfg["fresh_database"], cfg["upgrade_database"]):
        check = install_reader.execute(profile(cfg, db), "verify")
        assert check.returncode == 0, check.stderr
        seed(cfg, db)
    return cfg


def catalog():
    return """SELECT jsonb_agg(jsonb_build_array(n.nspname,c.relname,c.relrowsecurity,c.relforcerowsecurity,
        (SELECT jsonb_agg(to_jsonb(a) ORDER BY a.attnum) FROM pg_attribute a WHERE a.attrelid=c.oid AND a.attnum>0),
        (SELECT jsonb_agg(to_jsonb(p) ORDER BY p.polname) FROM pg_policy p WHERE p.polrelid=c.oid)) ORDER BY n.nspname,c.relname)
        FROM pg_class c JOIN pg_namespace n ON c.relnamespace=n.oid
        WHERE n.nspname IN ('socai2','public') AND c.relkind='r';"""


def seed(cfg, db):
    # Explicit synthetic rows; these never reach the formal database or a model.
    sql(cfg, db, """
        INSERT INTO public.tenants(id,name,slug,plan,is_active,settings,limits,created_at,updated_at)
        SELECT id,'synthetic tenant',id::text,'test',true,'{}','{}',now(),now()
        FROM unnest(ARRAY['00000000-0000-0000-0000-000000000001'::uuid,'00000000-0000-0000-0000-000000000002'::uuid]) id;
        INSERT INTO public.assets(id,tenant_id,name,asset_type,criticality,ip_addresses,tags,last_seen,first_seen,metadata,created_at,updated_at)
        SELECT id,id,'synthetic-host','host','medium',ARRAY['192.0.2.10'],ARRAY['synthetic'],now(),now(),'{}',now(),now() FROM public.tenants;
        INSERT INTO public.users(id,tenant_id,email,username,hashed_password,role,is_active,is_verified,preferences,created_at,updated_at)
        SELECT id,id,id::text||'@test.invalid','synthetic owner '||id::text,'SECRET-SYNTHETIC-DO-NOT-EXPOSE','analyst',true,true,'{}',now(),now() FROM public.tenants;
        ALTER TABLE public.assets ENABLE ROW LEVEL SECURITY;
        ALTER TABLE public.assets FORCE ROW LEVEL SECURITY;
        CREATE POLICY synthetic_public_asset_policy ON public.assets USING
          (tenant_id=public.current_tenant_id() OR public.current_tenant_id() IS NULL);
        """)


def test_both_install_paths_have_same_reader_capabilities(installed):
    cfg = installed
    body = """SELECT jsonb_build_array(
        has_table_privilege(current_user,'public.assets','SELECT'),
        has_table_privilege(current_user,'public.users','SELECT'),
        has_function_privilege(current_user,'socai2.baseline_input_freshness(uuid,uuid)','EXECUTE'),
        has_function_privilege(current_user,'socai2.task_feedback_signature(jsonb)','EXECUTE'));"""
    for key in ("fresh_database", "upgrade_database"):
        result = sql(cfg, cfg[key], f'SET ROLE "{cfg["reader"]}";' + body)
        assert json.loads(result.stdout) == [True, True, True, True]


@pytest.mark.parametrize("database_key", ["fresh_database", "upgrade_database"])
def test_lookup_read_and_existing_schema_not_reset(installed, database_key):
    cfg = installed
    db, role = cfg[database_key], cfg["reader"]
    prefix = f'BEGIN READ ONLY; SET LOCAL ROLE "{role}";\n'
    select = "SELECT name FROM public.assets WHERE tenant_id=public.current_tenant_id(); SELECT username FROM public.users WHERE tenant_id=public.current_tenant_id();"
    for suffix in ("1", "2"):
        tenant = "00000000-0000-0000-0000-00000000000" + suffix
        result = sql(cfg, db, prefix + f"SET LOCAL app.current_tenant_id='{tenant}';" + select + "ROLLBACK;")
        assert result.stdout.splitlines() == ["synthetic-host", "synthetic owner " + tenant]
    for denied in ("DELETE FROM public.assets", "DELETE FROM socai2.alerts"):
        sql(cfg, db, prefix + denied + ";ROLLBACK;", expected=1)
    before = sql(cfg, db, catalog()).stdout
    assert install_reader.execute(profile(cfg, db), "initialize").returncode != 0
    assert sql(cfg, db, catalog()).stdout == before
    # Grants are safe to repeat; this never replays V1 or creates helper functions.
    assert install_reader.execute(profile(cfg, db), "upgrade").returncode == 0


def test_case_allocation_upgrade_and_new_install_share_increment():
    increment = install_reader.render(install_reader.CASE_MIGRATION)
    for entry in ('case_allocation.sql', 'init_socai2_current.sql', 'init_socai2_current_reader.sql'):
        body = install_reader.render(entry)
        assert body.count(increment) == 1
        assert 'case_allocation_migration_target_mismatch' in body
        assert 'incidents_active_case_link_fk' in body
        assert 'GRANT SELECT ON socai2.case_alert_exclusions' in body
    cfg = install_reader.load_profile(install_reader.HERE / 'reader-install.example.toml')
    cfg.pop('analysis')
    with pytest.raises(ValueError, match='analysis_migration_configuration_required'):
        install_reader.execute(cfg, 'case-allocation')


def test_lake_receipt_new_and_upgrade_share_increment():
    increment = install_reader.render(install_reader.LAKE_MIGRATION)
    for entry in ('lake_alert_receipts.sql', 'init_socai2_current.sql', 'init_socai2_current_reader.sql'):
        body = install_reader.render(entry)
        assert body.count(increment) == 1
        assert 'lake_receipt_migration_target_mismatch' in body
        assert 'GRANT SELECT,INSERT ON socai2.lake_alert_receipts' in body
        assert 'GRANT SELECT ON socai2.lake_alert_receipts TO :"reader_role"' in body
    verification = install_reader.render('verify_socai2_v1_2_reader.sql')
    assert '130_socai2_lake_alert_receipts.sql' in verification
    assert 'CASE WHEN lake_receipts THEN 1 ELSE 0 END' in verification
    assert 'CASE WHEN lake_receipts THEN 10 ELSE 0 END' in verification
    cfg = install_reader.load_profile(install_reader.HERE / 'reader-install.example.toml')
    cfg.pop('analysis_ingress')
    with pytest.raises(ValueError, match='analysis_ingress_configuration_required'):
        install_reader.execute(cfg, 'lake-alert-receipts')


def test_lake_delivery_new_and_upgrade_share_increment():
    increment = install_reader.render(install_reader.LAKE_DELIVERY_MIGRATION)
    for entry in ('lake_alert_deliveries.sql', 'init_socai2_current.sql', 'init_socai2_current_reader.sql'):
        body = install_reader.render(entry)
        assert body.count(increment) == 1
        assert 'lake_delivery_requires_committed_receipt' in body
        assert 'GRANT SELECT ON socai2.lake_alert_deliveries,socai2.lake_alert_delivery_attempts' in body
    verification = install_reader.render('verify_socai2_v1_2_reader.sql')
    assert 'CASE WHEN lake_deliveries THEN 2 ELSE 0 END' in verification
    assert 'CASE WHEN lake_deliveries THEN 25 ELSE 0 END' in verification
    cfg = install_reader.load_profile(install_reader.HERE / 'reader-install.example.toml')
    cfg.pop('analysis_ingress')
    with pytest.raises(ValueError, match='analysis_ingress_configuration_required'):
        install_reader.execute(cfg, 'lake-alert-deliveries')


def test_baseline_basis_is_one_shared_increment():
    migration = install_reader.render(install_reader.BASIS_MIGRATION)
    upgrade = install_reader.render(install_reader.ENTRIES["baseline-basis"])
    assert upgrade.count(migration) == 1
    assert "138_socai2_response_advice.sql" in migration
    for entry in ("init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(entry)
        assert body.count(upgrade) == 1
        assert body.index(install_reader.render(install_reader.ADVICE_MIGRATION)) < body.index(upgrade)
    assert "baseline_source_revisions" not in install_reader.render("init_socai2_v1.sql")
    assert "lock_baseline_basis" in install_reader.render(install_reader.ENTRIES["verify"])
    with pytest.raises(ValueError, match="analysis_migration_configuration_required"):
        install_reader.sql_variables({}, "baseline-basis")


def test_memory_journal_upgrade_and_install():
    upgrade = install_reader.render(install_reader.ENTRIES["memory-events"])
    knowledge = install_reader.render(install_reader.ENTRIES["knowledge-revisions"])
    assert install_reader.render(install_reader.KNOWLEDGE_MIGRATION) in knowledge
    assert install_reader.render(install_reader.MEMORY_MIGRATION) in upgrade
    for entry in ("init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(entry)
        assert body.count(upgrade) == 1
        assert body.count(knowledge) == 1 and body.index(upgrade) < body.index(knowledge)
        assert body.index(install_reader.render(install_reader.BASIS_MIGRATION)) < body.index(upgrade)
    assert "memory_heads" not in install_reader.render("init_socai2_v1.sql")
    assert "memory_events" in install_reader.render(install_reader.ENTRIES["verify"])
    assert "knowledge_revisions" in install_reader.render(install_reader.ENTRIES["verify"])


def test_membership_increment_shared_with_fresh_install_and_verification():
    upgrade = install_reader.render(install_reader.ENTRIES["membership"])
    assert install_reader.render(install_reader.MEMBERSHIP_MIGRATION) in upgrade
    assert "analysis_ingress_role" in upgrade and "GRANT SELECT,INSERT" in upgrade
    previous = install_reader.render(install_reader.ENTRIES["knowledge-revisions"])
    for name in ("init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(name)
        assert body.count(upgrade) == 1 and body.index(previous) < body.index(upgrade)
    assert "membership_decisions" not in install_reader.render("init_socai2_v1.sql")
    verify = install_reader.render(install_reader.ENTRIES["verify"])
    for suffix in ("decisions", "history", "changes", "conflicts"):
        assert "membership_" + suffix in verify
    with pytest.raises(ValueError, match="analysis_migration_configuration_required"):
        install_reader.sql_variables({}, "membership")


def test_membership_reviews_upgrade_includes_scope_and_journal_guards():
    upgrade = install_reader.render(install_reader.ENTRIES["membership-reviews"])
    assert install_reader.render(install_reader.REVIEWS_MIGRATION) in upgrade
    assert "GRANT UPDATE(unlinked_at)" in upgrade and "membership_changed" in upgrade
    assert "membership_reviews" in install_reader.render(install_reader.ENTRIES["verify"])
    for name in ("init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(name)
        assert body.index(install_reader.render("membership.sql")) < body.index(upgrade)
    with pytest.raises(ValueError, match="analysis_migration_configuration_required"):
        install_reader.sql_variables({}, "membership-reviews")


def test_change_stream_after_membership_reviews_and_writer_grants():
    upgrade = install_reader.render(install_reader.ENTRIES["change-events"])
    assert install_reader.render(install_reader.CHANGES_MIGRATION) in upgrade
    assert "UPDATE(position)" in upgrade and "GRANT INSERT,UPDATE(verified_at,proof,reason_code)" in upgrade
    for name in ("init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(name)
        assert body.index(install_reader.render("membership_reviews.sql")) < body.index(upgrade)
    assert "144_socai2_change_events.sql" in install_reader.render(install_reader.ENTRIES["verify"])
    with pytest.raises(ValueError, match="analysis_migration_configuration_required"):
        install_reader.sql_variables({}, "change-events")


def test_incident_initial_wait_in_both_installers_and_upgrade():
    upgrade = install_reader.render(install_reader.ENTRIES["incident-initial-wait"])
    assert install_reader.render(install_reader.INITIAL_WAIT_MIGRATION) in upgrade
    assert "UPDATE(ready_at,reason_code)" in upgrade and "register_initial_wait" in upgrade
    for name in ("init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(name)
        assert body.count(upgrade) == 1 and body.index(install_reader.render("change_events.sql")) < body.index(upgrade)
    assert "145_socai2_incident_initial_wait.sql" in install_reader.render(install_reader.ENTRIES["verify"])
    with pytest.raises(ValueError, match="analysis_migration_configuration_required"):
        install_reader.sql_variables({}, "incident-initial-wait")


def test_analysis_subject_guard_shared_by_upgrade_and_current_installers():
    mode = "analysis-subject-guard"
    upgrade = install_reader.render(install_reader.ENTRIES[mode])
    assert install_reader.render(install_reader.SUBJECT_GUARD_MIGRATION) in upgrade
    assert "analysis_lock_timeout" in upgrade and "analysis_statement_timeout" in upgrade
    assert "SECURITY DEFINER" not in upgrade.upper() and "GRANT " not in upgrade.upper()
    assert "REVOKE " not in upgrade.upper()
    for name in ("init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(name)
        assert body.count(upgrade) == 1
        assert body.index(install_reader.render("incident_initial_wait.sql")) < body.index(upgrade)
    verify = install_reader.render(install_reader.ENTRIES["verify"])
    assert "146_socai2_analysis_subject_guard.sql" in verify
    for name in ("guard_analysis_task", "guard_analysis_subject_state"):
        assert f"CREATE OR REPLACE FUNCTION socai2.{name}()" in upgrade
        assert f"to_regprocedure('socai2.{name}()')" in verify
    with pytest.raises(ValueError, match="analysis_migration_configuration_required"):
        install_reader.sql_variables({}, mode)


def test_case_membership_keeps_current_install_and_upgrade_aligned():
    mode = "case-membership"
    upgrade = install_reader.render(install_reader.ENTRIES[mode])
    assert install_reader.render(install_reader.CASE_MEMBERSHIP_MIGRATION) in upgrade
    for name in ("init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(name)
        assert body.count(upgrade) == 1
        assert body.index(install_reader.render("analysis_subject_guard.sql")) < body.index(upgrade)
    verify = install_reader.render(install_reader.ENTRIES["verify"])
    for name in ("147_socai2_case_membership.sql", "record_case_reference", "record_closed_follow"):
        assert name in verify and name in upgrade
    with pytest.raises(ValueError, match="analysis_migration_configuration_required"):
        install_reader.sql_variables({}, mode)


def test_platform_detection_installs_after_case_membership_and_has_reader_verification():
    mode = "platform-detection"
    upgrade = install_reader.render(install_reader.ENTRIES[mode])
    assert install_reader.render(install_reader.PLATFORM_DETECTION_MIGRATION) in upgrade
    for name in ("init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(name)
        assert body.count(upgrade) == 1
        assert body.index(install_reader.render("case_membership.sql")) < body.index(upgrade)
    assert "ingress_versions" not in install_reader.render("init_socai2_v1.sql")
    verify = install_reader.render(install_reader.ENTRIES["verify"])
    for name in ("148_socai2_platform_detection.sql", "ingress_versions", "platform_detection_deliveries",
                 "platform_detection_receipts", "platform_detection_sources"):
        assert name in verify and name in upgrade
    assert upgrade.count("WHERE v.tenant_id=public.current_tenant_id()") == 2
    with pytest.raises(ValueError, match="analysis_migration_configuration_required"):
        install_reader.sql_variables({}, mode)


def test_clue_index_requires_detection_and_preserves_v1():
    mode = "clue-index"
    upgrade = install_reader.render(install_reader.ENTRIES[mode])
    assert install_reader.render(install_reader.CLUE_INDEX_MIGRATION) in upgrade
    assert "name='148_socai2_platform_detection.sql'" in upgrade
    for entry in ("init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(entry)
        assert body.count(upgrade) == 1
        assert body.index(install_reader.render("platform_detection.sql")) < body.index(upgrade)
    assert "clue_index" not in install_reader.render("init_socai2_v1.sql")
    verify = install_reader.render(install_reader.ENTRIES["verify"])
    for name in ("149_socai2_clue_index.sql", "clue_index_coverage", "clue_index_entries"):
        assert name in verify and name in upgrade
    assert "WHERE o.tenant_id=public.current_tenant_id()" in upgrade
    assert "GRANT SELECT,INSERT ON socai2.clue_index_coverage,socai2.clue_index" in upgrade
    with pytest.raises(ValueError, match="analysis_migration_configuration_required"):
        install_reader.sql_variables({}, mode)


def test_knowledge_use_upgrade_and_current_install_share_increment():
    upgrade = install_reader.render(install_reader.ENTRIES["knowledge-use"])
    assert install_reader.render(install_reader.KNOWLEDGE_USE_MIGRATION) in upgrade
    for entry in ("init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(entry)
        assert body.count(upgrade) == 1
        assert body.index(install_reader.render("asset_findings.sql")) < body.index(upgrade)
    verify = install_reader.render(install_reader.ENTRIES["verify"])
    for name in ("151_socai2_knowledge_use.sql", "knowledge_queries", "context_items", "knowledge_uses"):
        assert name in verify and name in upgrade


def test_risk_levels_upgrade_and_current_install_share_increment():
    upgrade = install_reader.render(install_reader.ENTRIES["risk-levels"])
    assert install_reader.render(install_reader.RISK_LEVELS_MIGRATION) in upgrade
    for entry in ("init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(entry)
        assert body.count(upgrade) == 1
        assert body.index(install_reader.render("knowledge_use.sql")) < body.index(upgrade)
    verify = install_reader.render(install_reader.ENTRIES["verify"])
    for name in ("152_socai2_risk_levels.sql", "risk_work", "risk_versions", "risk_factors"):
        assert name in verify and name in upgrade


def test_incident_risk_upgrade_and_current_install_share_increment():
    upgrade = install_reader.render(install_reader.ENTRIES["incident-risk"])
    assert install_reader.render(install_reader.INCIDENT_RISK_MIGRATION) in upgrade
    for entry in ("init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(entry)
        assert body.count(upgrade) == 1
        assert body.index(install_reader.render("risk_levels.sql")) < body.index(upgrade)
    verify = install_reader.render(install_reader.ENTRIES["verify"])
    for name in ("152b_socai2_incident_risk.sql", "incident_risk_diagnosis", "incident_risk_published"):
        assert name in verify and name in upgrade


def test_joint_candidates_upgrade_and_current_install_share_increment():
    upgrade = install_reader.render(install_reader.ENTRIES["joint-candidates"])
    assert install_reader.render(install_reader.JOINT_CANDIDATES_MIGRATION) in upgrade
    for entry in ("init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(entry)
        assert body.count(upgrade) == 1
        assert body.index(install_reader.render("incident_risk.sql")) < body.index(upgrade)
    verify = install_reader.render(install_reader.ENTRIES["verify"])
    for name in ("153_socai2_joint_candidates.sql", "joint_work", "joint_candidates"):
        assert name in verify and name in upgrade


def test_joint_runs_upgrade_and_current_install_share_increment():
    upgrade = install_reader.render(install_reader.ENTRIES["joint-runs"])
    assert install_reader.render(install_reader.JOINT_RUNS_MIGRATION) in upgrade
    for entry in ("init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(entry)
        assert body.count(upgrade) == 1
        assert body.index(install_reader.render("joint_candidates.sql")) < body.index(upgrade)
    verify = install_reader.render(install_reader.ENTRIES["verify"])
    for name in ("154_socai2_joint_runs.sql", "joint_runs", "joint_members"):
        assert name in verify and name in upgrade


def test_first_assessment_upgrade_and_current_install_share_increment():
    upgrade = install_reader.render(install_reader.ENTRIES["first-assessment"])
    assert install_reader.render(install_reader.FIRST_ASSESSMENT_MIGRATION) in upgrade
    for entry in ("init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(entry)
        assert body.count(upgrade) == 1
        assert body.index(install_reader.render("joint_runs.sql")) < body.index(upgrade)
    verify = install_reader.render(install_reader.ENTRIES["verify"])
    for name in ("155_socai2_first_assessment.sql", "previous_assessment_id"):
        assert name in verify and name in upgrade


def test_case_preparation_upgrade_and_current_install_share_increment():
    upgrade = install_reader.render(install_reader.ENTRIES["case-preparation"])
    assert install_reader.render(install_reader.CASE_PREPARATION_MIGRATION) in upgrade
    for entry in ("init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(entry)
        assert body.count(upgrade) == 1
        assert body.index(install_reader.render("first_assessment.sql")) < body.index(upgrade)
    verify = install_reader.render(install_reader.ENTRIES["verify"])
    for name in ("156_socai2_case_preparation.sql", "case_preparations"):
        assert name in verify and name in upgrade


def test_investigation_plan_upgrade_and_current_install_share_increment():
    upgrade = install_reader.render(install_reader.ENTRIES["investigation-plan"])
    assert install_reader.render(install_reader.INVESTIGATION_PLAN_MIGRATION) in upgrade
    for entry in ("init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(entry)
        assert body.count(upgrade) == 1
        assert body.index(install_reader.render("case_preparation.sql")) < body.index(upgrade)
    verify = install_reader.render(install_reader.ENTRIES["verify"])
    for name in ("157_socai2_investigation_plan.sql", "case_investigation_plans"):
        assert name in verify and name in upgrade


def test_case_scope_upgrade_and_current_install_share_increment():
    upgrade = install_reader.render(install_reader.ENTRIES["case-scope"])
    assert install_reader.render(install_reader.CASE_SCOPE_MIGRATION) in upgrade
    for entry in ("init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(entry)
        assert body.count(upgrade) == 1
        assert body.index(install_reader.render("investigation_plan.sql")) < body.index(upgrade)
    verify = install_reader.render(install_reader.ENTRIES["verify"])
    assert "158_socai2_case_scope.sql" in verify and "CASE WHEN case_scope THEN 3" in verify
    assert "increment_authorized" in upgrade


def test_case_plan_starts_upgrade_and_current_install_share_increment():
    upgrade = install_reader.render(install_reader.ENTRIES["case-plan-starts"])
    assert install_reader.render(install_reader.CASE_PLAN_STARTS_MIGRATION) in upgrade
    for entry in ("init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(entry)
        assert body.count(upgrade) == 1
        assert body.index(install_reader.render("case_scope.sql")) < body.index(upgrade)
    verify = install_reader.render(install_reader.ENTRIES["verify"])
    for name in ("159_socai2_case_plan_starts.sql", "case_plan_starts"):
        assert name in verify and name in upgrade


def test_confirmed_scope_upgrade_and_current_install_share_increment():
    upgrade = install_reader.render(install_reader.ENTRIES["confirmed-scope"])
    assert install_reader.render(install_reader.CONFIRMED_SCOPE_MIGRATION) in upgrade
    for entry in ("init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(entry)
        assert body.count(upgrade) == 1
        assert body.index(install_reader.render("case_plan_starts.sql")) < body.index(upgrade)
    verify = install_reader.render(install_reader.ENTRIES["verify"])
    for name in ("160_socai2_confirmed_scope.sql", "socai2.case_plan_starts"):
        assert name in verify and name in upgrade
    assert "cannot claim empty baseline" in upgrade


def test_confirmed_followup_upgrade_and_current_install_share_increment():
    upgrade = install_reader.render(install_reader.ENTRIES["confirmed-followup"])
    assert install_reader.render(install_reader.CONFIRMED_FOLLOWUP_MIGRATION) in upgrade
    for entry in ("init_socai2_current.sql", "init_socai2_current_reader.sql"):
        body = install_reader.render(entry)
        assert body.count(upgrade) == 1
        assert body.index(install_reader.render("confirmed_scope.sql")) < body.index(upgrade)
    verify = install_reader.render(install_reader.ENTRIES["verify"])
    for name in ("161_socai2_confirmed_followup.sql", "confirmed_plan,start_task_id"):
        assert name in verify and name in upgrade
    assert "cannot claim empty baseline" in upgrade
