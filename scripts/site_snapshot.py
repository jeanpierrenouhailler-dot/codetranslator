#!/usr/bin/env python3
"""What the public site shows of the engine: src/site/snapshot.json.

The public site (site.html, npm run build:site) has no engine behind it. It shows the directions the engine declares,
read here from the engine itself (python3 -m engine.cli), and the published release they belong to: the version of
package.json and its dated heading in CHANGELOG.md. Nothing is written by hand.

    python3 scripts/site_snapshot.py           write the snapshot
    python3 scripts/site_snapshot.py --check   fail if the snapshot is not what the engine says now (tests)
"""

from __future__ import annotations

import json
import re
import subprocess
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SNAPSHOT = ROOT / "src/site/snapshot.json"
# What the home page reads: the directions the engine declares (not the "unavailable" pairs), the fields of an entry
# it uses, and the connectors by id. The rest (per-construct results, environment and dates of the conformance run,
# limitations of each connector) belongs to the dashboard of the application.
MATRIX_FIELDS = ("source", "target", "status", "conformance_tests_passed", "notes")
LANGUAGE_FIELDS = ("language_id", "display_name", "status")


def engine(command: str) -> dict:
    out = subprocess.run([sys.executable, "-m", "engine.cli", command], cwd=ROOT, input="", capture_output=True, text=True, check=True)
    reply = json.loads(out.stdout)
    if reply.get("http_status") != 200:
        raise SystemExit(f"engine.cli {command} : statut {reply.get('http_status')}")
    body: dict = reply["body"]
    return body


def snapshot() -> dict:
    version = json.loads((ROOT / "package.json").read_text(encoding="utf-8"))["version"]
    released = re.search(rf"^## {re.escape(version)} — (\d{{4}}-\d{{2}}-\d{{2}})\b", (ROOT / "CHANGELOG.md").read_text(encoding="utf-8"), re.M)
    if not released:
        raise SystemExit(f"CHANGELOG.md n'a pas de titre daté « ## {version} — AAAA-MM-JJ » : le site public ne montre qu'une version publiée.")
    capabilities = engine("capabilities")
    return {
        "release": {"version": version, "released_on": released[1]},
        "engine_version": capabilities["engine_version"],
        "ir_schema_version": capabilities["ir_schema_version"],
        "languages": [{field: entry[field] for field in LANGUAGE_FIELDS} for entry in engine("languages")["languages"]],
        "matrix": [{field: entry[field] for field in MATRIX_FIELDS} for entry in engine("compatibility")["matrix"] if entry["status"] != "unavailable"],
    }


def main() -> int:
    text = json.dumps(snapshot(), ensure_ascii=False, indent=1) + "\n"
    if "--check" in sys.argv[1:]:
        if not SNAPSHOT.is_file() or SNAPSHOT.read_text(encoding="utf-8") != text:
            print("src/site/snapshot.json ne correspond plus au moteur : lancez python3 scripts/site_snapshot.py", file=sys.stderr)
            return 1
        print("src/site/snapshot.json : à jour")
        return 0
    SNAPSHOT.parent.mkdir(parents=True, exist_ok=True)
    SNAPSHOT.write_text(text, encoding="utf-8")
    print(f"{SNAPSHOT.relative_to(ROOT)} écrit")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
