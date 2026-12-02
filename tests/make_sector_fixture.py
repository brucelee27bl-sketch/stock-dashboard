"""Save a trimmed real SEC sample for the industry tests: SIC 3674 (semiconductors) members' figures for
calendar years 2024–2025, from the SEC frames API. Usage: py -m tests.make_sector_fixture"""
import json
from pathlib import Path

from scripts import sectors

ROOT = Path(__file__).resolve().parent.parent


def main():
    members = sectors.sic_members("3674")
    figs = sectors.company_figures([2024, 2025])
    keep = {str(y): {str(c): d for c, d in per.items() if c in members} for y, per in figs.items()}
    out = {"members": sorted(members), "figs": keep}
    (ROOT / "tests" / "fixtures" / "sector_3674.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
    print(len(members), "members;", {y: len(v) for y, v in keep.items()}, "with data")


if __name__ == "__main__":
    main()
