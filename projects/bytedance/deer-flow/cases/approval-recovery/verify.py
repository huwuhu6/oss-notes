"""Compare archived or newly collected traces with the observed failure baseline."""
from pathlib import Path
import json
import sys

baseline = json.loads(Path(__file__).with_name("results.json").read_text())
rows = {}
for line in Path(sys.argv[1]).read_text().splitlines():
    for key, value in json.loads(line).items():
        if key in rows:
            raise SystemExit(f"Duplicate case {key}")
        rows[key] = value
required = {f"{mode}-{case}" for mode in ("full", "delta") for case in ("pause", "admit", "consume")}
if not required.issubset(rows):
    raise SystemExit(f"Missing {sorted(required - rows.keys())}")
changed = []
for name, result in rows.items():
    if result != baseline[name]:
        changed.append(name)
    print(name, [(e["action"], e["http"]) for e in result["trace"] if e["event"] == "action"], result["file_bytes"])
if changed:
    raise SystemExit(f"Different from historical traces, inspect {changed}")
print(f"{len(rows)} traces match the historical baseline.")
