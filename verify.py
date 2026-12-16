"""Independent check: recompute headline numbers from raw sheets and compare to the workbook's own Summary / Vendor payables sheets
and to the bot's query functions. Run: python verify.py   (exit code 1 if anything fails)"""
import sys, pandas as pd
from app.data import load
from app import queries as Q

T = load(); S = T["summary_sheet"]; fails = 0


def check(name, got, want, tol=0.01):
    global fails
    ok = abs(float(got) - float(want)) <= tol
    fails += (not ok)
    print(f"{'PASS' if ok else 'FAIL'}  {name:<62} got {got:>16,.2f}  sheet {want:>16,.2f}")


def block(title_row, n):
    return S.iloc[title_row + 2: title_row + 2 + n]


# 1. monthly net sales by outlet vs Summary sheet (rows 4-11)
ds = T["sales"]
for i in range(4, 12):
    name = S.iloc[i, 0]
    for j, mk in zip((1, 2, 3), ("2026-09", "2026-10", "2026-11")):
        check(f"Net sales {name} {mk}", ds[(ds.Outlet == name) & (ds.Month == mk)]["Net sales"].sum(), S.iloc[i, j])
# 2. by channel (rows 16-20)
for i in range(16, 21):
    for j, mk in zip((1, 2, 3), ("2026-09", "2026-10", "2026-11")):
        check(f"Net sales channel {S.iloc[i,0]} {mk}", ds[(ds.Channel == S.iloc[i, 0]) & (ds.Month == mk)]["Net sales"].sum(), S.iloc[i, j])
# 3. purchases by location (rows 25-34)
pi = T["purchases"]
for i in range(25, 35):
    g = pi[pi["Bill to"] == S.iloc[i, 0]]
    check(f"Purchases invoice total {S.iloc[i,0]}", g["Invoice total"].sum(), S.iloc[i, 2]); check(f"Balance due {S.iloc[i,0]}", g["Balance due"].sum(), S.iloc[i, 4])
# 4. open balances
check("Vendor payables outstanding", pi["Balance due"].sum(), S.iloc[39, 1])
check("Catering receivable", T["catering"].Balance.sum(), S.iloc[40, 1])
ap = T["payouts"]
check("Aggregator payouts not yet received", ap[ap.Status.isin(["Pending - not yet due", "Not received"])]["Payout expected"].sum(), S.iloc[41, 1])
check("Aggregator short receipts", -ap[ap.Status == "Short received"].Difference.sum(), S.iloc[42, 1])
check("Bank closing balance", T["bank"].iloc[-1].Balance, S.iloc[43, 1])
# 5. vendor payables sheet vs recomputed overdue buckets
pay = T["payables_sheet"].dropna(subset=["Vendor ID"]); pay = pay[pay["Vendor ID"].astype(str).str.startswith("V")]
inv = pi[pi["Balance due"] > 0].copy(); inv["d"] = (Q.AS_OF - inv["Due date"]).dt.days
over_sheet = pay[["Overdue 1-30 days", "Overdue 31-60 days", "Overdue 61-90 days", "Overdue 90+ days"]].sum().sum()
check("Overdue total (Vendor payables sheet vs invoices)", inv[inv.d > 0]["Balance due"].sum(), over_sheet)
check("Not-yet-due total (Vendor payables sheet vs invoices)", inv[inv.d <= 0]["Balance due"].sum(), pay["Not yet due"].sum())
# 6. bank ties out: each settlement received amount appears in the bank by UTR
got = ap.dropna(subset=["UTR"]); bank = T["bank"]
amt = sum(bank[bank.Narration.str.contains(u, na=False)]["Deposit (Cr)"].sum() for u in got.UTR)
check("Aggregator received (sheet) vs bank credits by UTR", amt, got["Amount received"].sum())
# bank running balance consistent
b = T["bank"]; calc = b.iloc[0].Balance + b["Deposit (Cr)"].iloc[1:].sum() - b["Withdrawal (Dr)"].iloc[1:].sum()
check("Bank: opening + credits - debits == closing", calc, b.iloc[-1].Balance)
# 7. bot functions equal independent pandas
r = Q.aggregator_payout("Zomato", "Oct")
z = ap[(ap.Aggregator == "Zomato") & (ap["Payout date"].dt.month == 10)]["Amount received"].fillna(0).sum()
check("Bot: Zomato October received", float(r["summary"][1].split("₹")[1].rstrip(".").replace(",", "")), z)
r = Q.outlet_performance("last month"); check("Bot: Nov top outlet sales", r["table"][0][2], S.iloc[4, 3])
print("\nALL CHECKS PASSED" if not fails else f"\n{fails} CHECK(S) FAILED"); sys.exit(1 if fails else 0)
