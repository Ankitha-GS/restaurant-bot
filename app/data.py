"""Load + clean the workbook. Every table keeps `src_row` (Excel row number) so answers can cite where a number came from."""
import os, re, difflib
from functools import lru_cache
import pandas as pd

DATA_FILE = os.getenv("DATA_FILE", "data/Restaurant_chain_dummy_data_Sep-Nov_2026.xlsx")

# canonical outlet names + every spelling seen in the sheets
CANON = ["Koramangala", "Indiranagar", "HSR Layout", "Whitefield", "Jayanagar",
         "JP Nagar", "Malleshwaram", "Electronic City"]
ALIASES = {"kormangala": "Koramangala", "indira nagar": "Indiranagar", "malleswaram": "Malleshwaram",
           "hsr": "HSR Layout", "jp nagar": "JP Nagar", "j p nagar": "JP Nagar", "ecity": "Electronic City",
           "e city": "Electronic City", "electronic city": "Electronic City"}
CODES = {f"BLR0{i+1}": n for i, n in enumerate(CANON)}  # BLR01..BLR08 (checked against Outlets sheet)
CLEAN_LOG = {}  # what we fixed, surfaced by data_quality()


def norm_outlet(x):
    if pd.isna(x):
        return x
    s = str(x).strip()
    if s.upper() in CODES:
        return CODES[s.upper()]
    low = re.sub(r"\s+", " ", s.lower())
    if low in ALIASES:
        return ALIASES[low]
    for c in CANON + ["Central Kitchen - Bommasandra", "Staff Canteen (CK)"]:
        if low == c.lower():
            return c
    m = difflib.get_close_matches(s, CANON, n=1, cutoff=0.75)
    return m[0] if m else s


def _fix_outlet_col(df, col, name):
    before = df[col].copy()
    df[col] = df[col].map(norm_outlet)
    CLEAN_LOG[f"{name}: outlet spellings normalised"] = int((before.astype(str) != df[col].astype(str)).sum())


def _parse_mixed(v):
    if isinstance(v, str):
        for f in ("%d-%m-%Y", "%d/%m/%y", "%d %b %Y", "%d/%m/%Y", "%Y-%m-%d"):
            try:
                return pd.to_datetime(v.strip(), format=f)
            except ValueError:
                pass
        return pd.NaT
    return pd.to_datetime(v)


def _bank_category(n):
    n = str(n).upper()
    for key, cat in [("OPENING BALANCE", "Opening balance"), ("MERCHANT SETTL", "Card settlement"), ("UPI SETTLEMENT", "UPI settlement"),
                     ("CR-SWIGGY", "Swiggy payout"), ("CR-ZOMATO", "Zomato payout"), ("NEFT CR-", "Catering receipt"),
                     ("CASH DEP", "Cash deposit"), ("SALARY", "Salary"), ("RENT", "Rent"), ("GST", "GST"),
                     ("BESCOM", "Electricity"), ("CHGS", "Bank charges"), (" DR-", "Vendor payment")]:
        if key in n:
            return cat
    return "Other"


@lru_cache(maxsize=1)
def load():
    f = DATA_FILE
    rd = lambda s, **k: pd.read_excel(f, sheet_name=s, **k)
    T = {}
    CLEAN_LOG.clear()

    T["outlets"] = rd("Outlets")
    # Daily sales
    ds = rd("Daily sales"); ds["src_row"] = ds.index + 2
    _fix_outlet_col(ds, "Outlet", "Daily sales")
    ds["Outlet"] = ds["Outlet code"].map(CODES).fillna(ds["Outlet"])
    ds["Month"] = ds["Date"].dt.strftime("%Y-%m")
    T["sales"] = ds
    # Catering
    c = rd("Catering invoices"); c["src_row"] = c.index + 2
    _fix_outlet_col(c, "Billed by outlet", "Catering invoices")
    c["Month"] = c["Invoice date"].dt.strftime("%Y-%m"); T["catering"] = c
    # Aggregator payouts
    ap = rd("Aggregator payouts"); ap["src_row"] = ap.index + 2
    om = {}
    for _, r in T["outlets"].dropna(subset=["Swiggy restaurant ID"]).iterrows():
        om[int(r["Swiggy restaurant ID"])] = r["Outlet"]; om[int(r["Zomato restaurant ID"])] = r["Outlet"]
    ap["Outlet"] = ap["Restaurant ID"].map(om)
    ap["PayMonth"] = ap["Payout date"].dt.strftime("%Y-%m")
    T["payouts"] = ap
    # Vendors / purchase invoices
    v = rd("Vendors"); T["vendors"] = v
    pi = rd("Purchase invoices"); pi["src_row"] = pi.index + 2
    nstr = int(pi["Invoice date"].map(lambda x: isinstance(x, str)).sum())
    pi["Invoice date"] = pi["Invoice date"].map(_parse_mixed)
    CLEAN_LOG["Purchase invoices: text dates parsed (3 formats mixed)"] = nstr
    CLEAN_LOG["Purchase invoices: unparseable dates"] = int(pi["Invoice date"].isna().sum())
    names = dict(zip(v["Vendor ID"], v["Vendor name"]))
    pi["Vendor"] = pi["Vendor ID"].map(names)  # identity = Vendor ID, never the name typed on the bill
    CLEAN_LOG["Purchase invoices: bill names differing from vendor master (matched by Vendor ID)"] = int(
        (pi["Vendor"] != pi["Vendor name (as on bill)"]).sum())
    CLEAN_LOG["Purchase invoices: missing vendor GSTIN"] = int(pi["Vendor GSTIN"].isna().sum())
    CLEAN_LOG["Purchase invoices: paid/part-paid with no payment ref"] = int(
        ((pi["Amount paid"] > 0) & pi["Payment ref"].isna()).sum())
    pi["Month"] = pi["Invoice date"].dt.strftime("%Y-%m")
    T["purchases"] = pi
    # Petty cash / variance
    pc = rd("Petty cash"); pc["src_row"] = pc.index + 2; _fix_outlet_col(pc, "Outlet", "Petty cash")
    pc["Month"] = pc["Date"].dt.strftime("%Y-%m"); T["petty"] = pc
    cv = rd("Cash-UPI variance"); cv["src_row"] = cv.index + 2; _fix_outlet_col(cv, "Outlet", "Cash-UPI variance")
    cv["Month"] = cv["Date"].dt.strftime("%Y-%m"); T["variance"] = cv
    # Bank
    b = rd("Bank statement"); b["src_row"] = b.index + 2
    b["Withdrawal (Dr)"] = b["Withdrawal (Dr)"].fillna(0); b["Deposit (Cr)"] = b["Deposit (Cr)"].fillna(0)
    b["Month"] = b["Txn date"].dt.strftime("%Y-%m")
    b["Category"] = b["Narration"].map(_bank_category)   # derived: not in the original sheet
    T["bank"] = b
    T["summary_sheet"] = rd("Summary", header=None)
    T["payables_sheet"] = rd("Vendor payables", header=2)
    T["as_of"] = pd.Timestamp("2026-11-30")
    return T