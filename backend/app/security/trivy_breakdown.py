"""Break down Trivy findings for one report: by fix status, by package, and the CRITICAL / fixable ones.

python -m app.security.trivy_breakdown ../security-reports/stage9/trivy-healthmax-backend_local.json
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path


def main(path: str) -> int:
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    vulns = [v for r in data.get("Results") or [] for v in r.get("Vulnerabilities") or []]
    hc = [v for v in vulns if v["Severity"] in ("CRITICAL", "HIGH")]
    print(f"{data.get('ArtifactName')}: {len(vulns)} findings, {len(hc)} HIGH/CRITICAL")
    print("HIGH/CRITICAL by fix status:", dict(Counter(v.get("Status", "?") for v in hc)))
    print("HIGH/CRITICAL by source package:")
    for pkg, n in Counter(v.get("PkgName") for v in hc).most_common(12):
        print(f"  {n:3}  {pkg}")
    for v in vulns:
        if v["Severity"] == "CRITICAL" or (v.get("FixedVersion") and v["Severity"] == "HIGH"):
            print(
                f"  {v['Severity']:8} {v['PkgName']} {v.get('InstalledVersion')} {v['VulnerabilityID']} "
                f"status={v.get('Status')} fix={v.get('FixedVersion') or '-'} :: {(v.get('Title') or '')[:90]}"
            )
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1]))
