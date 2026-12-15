"""Read or control the one local dispatcher, without opening a service connection."""

import argparse
import json
import sys
from pathlib import Path

api = (
    Path(__file__).resolve().parents[4] / "services/api"
    if len(Path(__file__).resolve().parents) > 4
    else None
)
if api and (api / "app/socai2/investigation_history_schedule.py").is_file():
    sys.path.insert(0, str(api))
from app.socai2.investigation_history_schedule import ACTIONS, control


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=ACTIONS)
    parser.add_argument("--config", required=True)
    parser.add_argument("--seconds", type=int)
    args = parser.parse_args()
    try:
        result = control(args.config, args.action, seconds=args.seconds)
    except (KeyError, TypeError, ValueError, OSError, OverflowError):
        parser.error("Invalid control or schedule unavailable")
    print(json.dumps(result, allow_nan=False))
    return 0 if result.get("accepted", True) else 1


if __name__ == "__main__":
    raise SystemExit(main())
