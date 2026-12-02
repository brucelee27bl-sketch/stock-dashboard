"""Create trimmed fixtures (only the XBRL tags the pipeline uses) from data/raw/.

Usage: py -m tests.make_fixtures   (after py -m scripts.fetch_raw)
"""
import json
from pathlib import Path

from scripts.financials import ADDITIVE, INSTANT, NON_ADDITIVE

ROOT = Path(__file__).resolve().parent.parent
EXTRA = ["PaymentsToAcquirePropertyPlantAndEquipment", "PaymentsForSoftware", "PaymentsToDevelopSoftware",
         "PaymentsToAcquireProductiveAssets", "DebtLongtermAndShorttermCombinedAmount", "LongTermDebt",
         "LongTermDebtNoncurrent", "LongTermDebtCurrent", "DebtCurrent", "ShortTermBorrowings",
         "LongTermDebtAndCapitalLeaseObligations", "LongTermDebtAndCapitalLeaseObligationsCurrent",
         "ConvertibleNotesPayable", "ConvertibleNotesPayableCurrent", "EntityCommonStockSharesOutstanding",
         "CommonStockSharesIssued", "TreasuryStockCommonShares", "TreasuryStockShares"]


def main():
    tags = set(EXTRA)
    for v in ADDITIVE.values():
        tags.update(v)
    for v, _ in NON_ADDITIVE.values():
        tags.update(v)
    for v in INSTANT.values():
        tags.update(v)
    meta = json.loads((ROOT / "data/raw/meta.json").read_text())
    for t in meta:
        f = json.loads((ROOT / f"data/raw/{t}_facts.json").read_text(encoding="utf-8"))
        out = {"cik": f["cik"], "entityName": f["entityName"], "facts": {}}
        for ns, g in f["facts"].items():
            keep = {k: {"units": {u: [{x: r[x] for x in ("start", "end", "val", "accn", "form", "filed") if x in r}
                                      for r in rows if r.get("form", "").startswith("10-")]
                                  for u, rows in v["units"].items()}}
                    for k, v in g.items() if k in tags}
            if keep:
                out["facts"][ns] = keep
        (ROOT / f"tests/fixtures/{t}_facts.json").write_text(json.dumps(out, separators=(",", ":")), encoding="utf-8")
        print(t, "ok")


if __name__ == "__main__":
    main()
