from pathlib import Path

import pytest
from flow_query_policy import upgrade

REFERENCE = (Path(__file__).resolve().parents[1] / "local-investigation" / "investigation-policy.toml").read_text()


def policy(alert, incident, rows, case=6):
    return f"""# keep site overrides
[case]
max_tool_calls = {case}
[alert_basic] # site
    max_tool_calls={alert} # query budget
max_rows_per_query = 87
seconds = 91
[incident_diagnosis]
max_tool_calls = {incident}
max_rows_per_query = {rows}
seconds = 92
[model]
endpoint = "https://model.invalid/#site"
""".replace("\n", "\r\n")


def test_release_floors_preserve_site_overrides_and_formatting():
    result = upgrade(policy(3, 0, 0, case=4), REFERENCE)
    assert result == policy(4, 1, 1)
    assert upgrade(result, REFERENCE) == result


def test_independent_increases_respect_higher_limits_and_custom_reference():
    assert upgrade(policy(9, 0, 7), policy(6, 3, 2)) == policy(9, 3, 7)
    assert upgrade(policy(9, 8, 7), REFERENCE) == policy(9, 8, 7)
    assert upgrade(policy(9, 8, 7, case=9), REFERENCE) == policy(9, 8, 7, case=9)


@pytest.mark.parametrize("bad", ["", "false", "-1", "1.5"])
def test_reject_missing_or_invalid_budget(bad):
    invalid = policy(3, 0, bad) if bad else "[alert_basic]"
    with pytest.raises(ValueError):
        upgrade(invalid, REFERENCE)
    with pytest.raises(ValueError):
        upgrade(REFERENCE, invalid)
