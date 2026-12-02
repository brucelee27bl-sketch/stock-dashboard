"""Insider trades (Form 4 / 144), large shareholders (13D/13G) and guidance quotes.
The XML snippets below are trimmed from real SEC filings (AMD Form 4 and Form 144, Nov 2026; Vanguard 13G)."""
from scripts.insiders import outlook_text, parse_13dg, parse_form4, parse_form144

FORM4 = """<?xml version="1.0"?><ownershipDocument><documentType>4</documentType>
<reportingOwner><reportingOwnerId><rptOwnerCik>0001267376</rptOwnerCik><rptOwnerName>Hahn Ava</rptOwnerName></reportingOwnerId>
<reportingOwnerRelationship><isDirector>0</isDirector><isOfficer>1</isOfficer><isTenPercentOwner>0</isTenPercentOwner>
<officerTitle>SVP, GC &amp; Corporate Secretary</officerTitle></reportingOwnerRelationship></reportingOwner>
<aff10b5One>1</aff10b5One>
<nonDerivativeTable><nonDerivativeTransaction><securityTitle><value>Common Stock</value></securityTitle>
<transactionDate><value>2026-11-17</value></transactionDate><transactionCoding><transactionFormType>4</transactionFormType>
<transactionCode>S</transactionCode></transactionCoding><transactionAmounts><transactionShares><value>34</value></transactionShares>
<transactionPricePerShare><value>511</value></transactionPricePerShare><transactionAcquiredDisposedCode><value>D</value></transactionAcquiredDisposedCode>
</transactionAmounts><postTransactionAmounts><sharesOwnedFollowingTransaction><value>12000</value></sharesOwnedFollowingTransaction></postTransactionAmounts>
</nonDerivativeTransaction>
<nonDerivativeTransaction><securityTitle><value>Common Stock</value></securityTitle><transactionDate><value>2026-11-15</value></transactionDate>
<transactionCoding><transactionCode>F</transactionCode></transactionCoding><transactionAmounts><transactionShares><value>500</value></transactionShares>
<transactionPricePerShare><value>505</value></transactionPricePerShare><transactionAcquiredDisposedCode><value>D</value></transactionAcquiredDisposedCode>
</transactionAmounts></nonDerivativeTransaction></nonDerivativeTable>
<footnotes><footnote id="F1">This sale was not made pursuant to a Rule 10b5-1 plan.</footnote></footnotes></ownershipDocument>"""


def test_form4_trades_roles_and_plan_flag():
    d = parse_form4(FORM4)
    assert d["owner"] == "Hahn Ava" and d["role"] == "SVP, GC & Corporate Secretary"   # &amp; decoded
    sale, tax = d["trades"]
    assert sale["label"] == "Open-market sale" and sale["shares"] == 34 and sale["value"] == 34 * 511
    assert sale["planned"] is True              # from the official checkbox
    assert tax["label"] == "Shares withheld for tax" and tax["planned"] is False


def test_form4_footnote_does_not_mark_plan():
    d = parse_form4(FORM4.replace("<aff10b5One>1</aff10b5One>", "<aff10b5One>0</aff10b5One>"))
    assert d["trades"][0]["planned"] is False   # a footnote saying "not made pursuant to 10b5-1" must not count


def test_form144_and_13g():
    f144 = parse_form144("""<edgarSubmission><formData><issuerInfo><nameOfPersonForWhoseAccountTheSecuritiesAreToBeSold>AVA HAHN
    </nameOfPersonForWhoseAccountTheSecuritiesAreToBeSold><relationshipsToIssuer><relationshipToIssuer>Officer</relationshipToIssuer>
    </relationshipsToIssuer></issuerInfo><securitiesInformation><noOfUnitsSold>34</noOfUnitsSold><aggregateMarketValue>17374.00
    </aggregateMarketValue><approxSaleDate>11/17/2026</approxSaleDate></securitiesInformation></formData></edgarSubmission>""")
    assert f144 == {"person": "AVA HAHN", "relationship": "Officer", "shares": 34, "value": 17374.0, "saleDate": "2026-11-17"}
    g = parse_13dg("""<edgarSubmission><issuerName>Advanced Micro Devices Inc</issuerName><reportingPersonName>Vanguard Capital
    Management</reportingPersonName><aggregateAmountOwned>122092206</aggregateAmountOwned><classPercent>7.48</classPercent>
    <eventDateRequiresFilingThisStatement>03/31/2026</eventDateRequiresFilingThisStatement></edgarSubmission>""")
    assert g["percent"] == 7.48 and g["shares"] == 122092206 and g["eventDate"] == "03/31/2026"


def test_outlook_picks_the_forecast_section():
    paras = ["Raises Full Year 2026 Financial Outlook",                      # headline: followed by the intro, not a forecast
             "LOS ANGELES — The Company today reported financial results for its third quarter.",
             "Third Quarter Highlights", "Revenue was $84.6 million.",
             "Current Outlook",
             "The following statements are forward-looking and actual results could differ materially.",
             "3",                                                             # page number
             "For the fourth quarter of 2026, the Company expects revenue to be approximately $17 billion, plus or minus 3%.",
             "Teleconference"]
    t = outlook_text(paras)
    assert t.startswith("The following statements are forward-looking") and "$17 billion" in t and "Teleconference" not in t


def test_outlook_none_when_absent():
    assert outlook_text(["Results", "Revenue was $10 billion, up 5%.", "About the Company"]) is None
