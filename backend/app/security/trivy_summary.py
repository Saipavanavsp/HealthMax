"""Summarise Trivy JSON reports (Phase 7, Stage 9): severity counts per image and target, and the HIGH/CRITICAL list.

python -m app.security.trivy_summary ../security-reports/stage9 [--detail]
"""

from __future__ import annotations

import json
import sys
from collections import Counter
from pathlib import Path

SEV = ("CRITICAL", "HIGH", "MEDIUM", "LOW", "UNKNOWN")


def main(folder: str, detail: bool = False) -> int:
    for f in sorted(Path(folder).glob("trivy-*.json")):
        data = json.loads(f.read_text(encoding="utf-8"))
        name = data.get("ArtifactName", f.stem)
        os_info = (data.get("Metadata") or {}).get("OS") or {}
        total: Counter[str] = Counter()
        fixable: Counter[str] = Counter()
        rows = []
        for res in data.get("Results") or []:
            vulns = res.get("Vulnerabilities") or []
            c = Counter(v["Severity"] for v in vulns)
            total.update(c)
            fixable.update(v["Severity"] for v in vulns if v.get("FixedVersion"))
            if vulns:
                counts = ", ".join(f"{s} {c[s]}" for s in SEV if c[s])
                rows.append(f"    {res.get('Type')}: {res.get('Target')} -> {counts}")
            for v in vulns:
                if detail and v["Severity"] in ("CRITICAL", "HIGH"):
                    rows.append(
                        f"      {v['Severity']:8} {v['PkgName']} {v.get('InstalledVersion')} {v['VulnerabilityID']} "
                        f"fix={v.get('FixedVersion') or '-'} status={v.get('Status', '')} "
                        f":: {(v.get('Title') or '')[:70]}"
                    )
        eosl = " EOSL" if os_info.get("EOSL") else ""
        print(f"{name}  [{os_info.get('Family', '?')} {os_info.get('Name', '')}{eosl}]")
        print(
            "  total: "
            + ", ".join(f"{s} {total[s]}" for s in SEV)
            + "  | with fix: "
            + ", ".join(f"{s} {fixable[s]}" for s in SEV if fixable[s])
        )
        print("\n".join(rows))
    return 0


if __name__ == "__main__":
    args = [a for a in sys.argv[1:] if not a.startswith("--")]
    raise SystemExit(main(args[0] if args else "../security-reports/stage9", "--detail" in sys.argv))
