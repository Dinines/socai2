\set ON_ERROR_STOP on
-- Apply once after 001_bdw.sql with -v bdw_schema=<the same schema>.
-- No historical relationship can be inferred from a device or license row.
-- Before cutover, reconcile existing installations against verified allocation
-- records and the already charged usage. Do not charge a legacy seat twice.
BEGIN;
SET LOCAL search_path TO pg_catalog;

CREATE TABLE :"bdw_schema".agent_license_binding (
    agent_guid varchar(100) PRIMARY KEY
        REFERENCES :"bdw_schema"."0508_device"(agent_guid) ON DELETE RESTRICT,
    license_guid varchar(100) NOT NULL
        REFERENCES :"bdw_schema"."0508_license_management"(license_guid) ON DELETE RESTRICT,
    bound_at timestamptz NOT NULL DEFAULT clock_timestamp(),
    revoked_at timestamptz,
    CHECK (btrim(agent_guid) <> '' AND btrim(license_guid) <> '')
);
CREATE INDEX ON :"bdw_schema".agent_license_binding (license_guid);

COMMIT;
