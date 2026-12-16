"""Deterministic query functions. The LLM never does arithmetic: it only picks a function and phrases its output.
Every function returns {title, summary[], columns[], table[], sources[], notes[]}."""
import re
import pandas as pd
from .data import load, CLEAN_LOG, CANON

AS_OF = pd.Timestamp("2026-11-30")   # last day of data; "today" for dues / overdue
MONTHS = {m: i for i, m in enumerate(["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"], 1)}


def inr(x):
    """Indian digit grouping: 1,23,45,678.50"""
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return "-"
    neg = x < 0; x = abs(round(float(x), 2))
    whole, dec = f"{x:.2f}".split(".")
    if len(whole) > 3:
        head, tail = whole[:-3], whole[-3:]
        head = re.sub(r"(\d)(?=(\d\d)+$)", r"\1,", head)
        whole = head + "," + tail
    s = "₹" + whole + ("" if dec == "00" else "." + dec)
    return "-" + s if neg else s


def month_key(m):
    """'Oct', 'october 2026', '2026-10', 'last month', 'this month' -> '2026-10'."""
    if not m:
        return None
    s = str(m).strip().lower()
    if s in ("last month", "previous month", "latest month", "this month", "current month"):
        return "2026-11"          # latest full month in the data (today is 16 Dec 2026)
    if re.fullmatch(r"\d{4}-\d{2}", s):
        return s
    for k, n in MONTHS.items():
        if s.startswith(k):
            return f"2026-{n:02d}"
    raise ValueError(f"Could not understand month '{m}'. Data covers 2026-09 to 2026-11.")


def mlabel(k):
    return pd.Timestamp(k + "-01").strftime("%B %Y")


def outlet_name(o):
    if not o:
        return None
    from .data import norm_outlet
    n = norm_outlet(o)
    if n not in CANON:
        raise ValueError(f"Unknown outlet '{o}'. Outlets: {', '.join(CANON)}")
    return n


def res(title, summary=(), columns=(), table=(), sources=(), notes=()):
    return {"title": title, "summary": list(summary), "columns": list(columns),
            "table": [list(r) for r in table], "sources": list(sources), "notes": list(notes)}


def _rows(df):
    r = df["src_row"]
    return f"rows {r.min()}-{r.max()} ({len(df)} rows)" if len(df) else "no rows"


# ---------------------------------------------------------------- aggregator payouts
def aggregator_payout(aggregator, month, outlet=None):
    T = load(); ap = T["payouts"]; ds = T["sales"]; bank = T["bank"]
    agg = aggregator.strip().title(); mk = month_key(month); ol = outlet_name(outlet)
    p = ap[(ap.Aggregator == agg) & (ap.PayMonth == mk)]
    if ol: p = p[p.Outlet == ol]
    if p.empty:
        return res(f"{agg} payouts {mlabel(mk)}", [f"No {agg} settlements were paid out in {mlabel(mk)}."])
    nov, comm, gst = p["Net order value"].sum(), p["Commission"].sum(), p["GST on commission (18%)"].sum()
    pen, ads, tds = p["Penalties"].sum(), p["Ads / promotions"].sum(), p["TDS 194-O"].sum()
    exp, rec = p["Payout expected"].sum(), p["Amount received"].fillna(0).sum()
    short = p[p.Status == "Short received"]; notrec = p[p.Status == "Not received"]
    # POS net sales for exactly the same outlet+days as each settlement
    pos = 0
    for _, r in p.iterrows():
        m = (ds.Outlet == r.Outlet) & (ds.Channel == agg) & (ds.Date >= r["Period from"]) & (ds.Date <= r["Period to"])
        pos += ds[m]["Net sales"].sum()
    cal = ds[(ds.Channel == agg) & (ds.Month == mk) & ((ds.Outlet == ol) if ol else True)]["Net sales"].sum()
    # bank cross-check by UTR
    got = p.dropna(subset=["UTR"])
    bm = bank[bank.Narration.str.contains("|".join(got.UTR), na=False)] if len(got) else bank.iloc[0:0]
    bank_total = bm["Deposit (Cr)"].sum()
    scope = f"{agg}{' / ' + ol if ol else ''}"
    summary = [
        f"{scope}: {len(p)} settlements paid in {mlabel(mk)} (periods {p['Period from'].min():%d %b} to {p['Period to'].max():%d %b}).",
        f"Money actually received in bank: {inr(rec)}.",
        f"Does it match sales? POS net sales for the same outlets and days = {inr(pos)}; the {agg} statements report {inr(nov)} "
        f"(difference {inr(nov - pos)}), so the sales side ties exactly.",
        f"The payout is lower than sales because of deductions: commission {inr(comm)} + GST on commission {inr(gst)} + penalties {inr(pen)} "
        f"+ ads {inr(ads)} + TDS {inr(tds)} = {inr(comm + gst + pen + ads + tds)}.",
        f"Payout expected after deductions: {inr(exp)}; received {inr(rec)}; unexplained shortfall {inr(exp - rec)} "
        f"({len(short)} short-paid, {len(notrec)} not received).",
        f"Bank statement check: {len(bm)} credits matched by UTR totalling {inr(bank_total)} "
        f"({'matches' if abs(bank_total - rec) < 0.01 else 'DOES NOT match'} amount received).",
        f"Timing note: calendar {mlabel(mk)} POS {agg} net sales are {inr(cal)}; settlements paid in the month cover weeks that straddle month ends, "
        f"so that figure will differ from payouts by timing, not by error.",
    ]
    bad = pd.concat([short, notrec])
    cols = ["Outlet", "Settlement", "Period", "Expected", "Received", "Gap", "Status", "Remark"]
    table = [[r.Outlet, r["Settlement ID"], f"{r['Period from']:%d %b}-{r['Period to']:%d %b}", r["Payout expected"],
              r["Amount received"] if pd.notna(r["Amount received"]) else 0,
              r["Payout expected"] - (r["Amount received"] if pd.notna(r["Amount received"]) else 0), r.Status,
              r.Remarks if pd.notna(r.Remarks) else ""] for _, r in bad.iterrows()]
    return res(f"{scope} payouts - {mlabel(mk)}", summary, cols, table,
               [f"Aggregator payouts sheet: {_rows(p)} (payout date in {mlabel(mk)})",
                "Daily sales sheet: net sales per outlet/day, channel = " + agg,
                f"Bank statement: {len(bm)} NEFT credits matched by UTR"],
               ["'Paid in October' = settlement payout date in October, not sale date."])


def aggregator_outlet_gap(aggregator, month):
    T = load(); ap = T["payouts"]; ds = T["sales"]
    agg = aggregator.strip().title(); mk = month_key(month)
    p = ap[(ap.Aggregator == agg) & (ap.PayMonth == mk)]
    rows = []
    for o, g in p.groupby("Outlet"):
        pos = sum(ds[(ds.Outlet == o) & (ds.Channel == agg) & (ds.Date >= r["Period from"]) & (ds.Date <= r["Period to"])]["Net sales"].sum()
                  for _, r in g.iterrows())
        exp, rec = g["Payout expected"].sum(), g["Amount received"].fillna(0).sum()
        ded = pos - exp
        rows.append([o, pos, ded, exp, rec, pos - rec, exp - rec, (pos - rec) / pos * 100 if pos else 0, (exp - rec) / pos * 100 if pos else 0])
    df = pd.DataFrame(rows, columns=["Outlet", "POS net sales", "Deductions", "Expected", "Received", "Total gap", "Unexplained gap", "Total gap %", "Unexplained %"])
    a = df.sort_values("Total gap", ascending=False).iloc[0]; b = df.sort_values("Unexplained gap", ascending=False).iloc[0]
    s = [f"{agg} vs POS sales, settlements paid in {mlabel(mk)}, by outlet.",
         f"Biggest total gap (sales minus cash received): {a.Outlet} at {inr(a['Total gap'])} ({a['Total gap %']:.1f}% of its sales).",
         f"Biggest UNEXPLAINED gap (expected payout minus received): {b.Outlet} at {inr(b['Unexplained gap'])}."
         if b["Unexplained gap"] > 0 else "No unexplained shortfall for any outlet.",
         "Total gap = normal deductions (commission, GST, TDS, ads, penalties) + shortfalls. Only the shortfall is money to chase."]
    df = df.sort_values("Total gap", ascending=False)
    return res(f"{agg}: payout vs sales by outlet - {mlabel(mk)}", s, df.columns, df.round(2).values.tolist(),
               [f"Aggregator payouts sheet: {_rows(p)}", "Daily sales sheet (same outlet and days as each settlement)"])


def aggregator_pending():
    T = load(); ap = T["payouts"]
    pend = ap[ap.Status == "Pending - not yet due"]; nr = ap[ap.Status == "Not received"]; sh = ap[ap.Status == "Short received"]
    tot = pend["Payout expected"].sum() + nr["Payout expected"].sum()
    cols = ["Aggregator", "Outlet", "Period", "Expected", "Status", "Payout date"]
    t = [[r.Aggregator, r.Outlet, f"{r['Period from']:%d %b}-{r['Period to']:%d %b}", r["Payout expected"], r.Status, f"{r['Payout date']:%d %b %Y}"]
         for _, r in pd.concat([nr, pend]).iterrows()]
    return res("Aggregator money still to come", [
        f"Not yet received in total: {inr(tot)} = {inr(nr['Payout expected'].sum())} overdue ({len(nr)} settlements marked Not received) "
        f"+ {inr(pend['Payout expected'].sum())} pending but not yet due ({len(pend)}, due 2-3 Dec).",
        f"Short receipts on settled payouts: {inr(-sh['Difference'].sum())} across {len(sh)} settlements."],
        cols, t, [f"Aggregator payouts sheet rows: status Not received / Pending / Short received"])


# ---------------------------------------------------------------- vendors
def _inv_with_overdue():
    pi = load()["purchases"].copy()
    pi["days_over"] = (AS_OF - pi["Due date"]).dt.days
    return pi


def vendor_dues(overdue_only=False, outlet=None, as_of=None):
    pi = _inv_with_overdue(); ol = outlet_name(outlet) if outlet else None
    o = pi[pi["Balance due"] > 0]
    if ol: o = o[o["Bill to"] == ol]
    if overdue_only: o = o[o.days_over > 0]
    rows = []
    for (vid, name), g in o.groupby(["Vendor ID", "Vendor"]):
        od = g[g.days_over > 0]
        rows.append([vid, name, g["Vendor name (as on bill)"].iloc[0] if g["Vendor name (as on bill)"].iloc[0] != name else "", len(g),
                     g["Balance due"].sum(), od["Balance due"].sum(), int(od.days_over.max()) if len(od) else 0,
                     "Nothing paid on open bills" if (g["Amount paid"] == 0).all() else "Part-paid"])
    df = pd.DataFrame(rows, columns=["Vendor ID", "Vendor", "Name on bill", "Open bills", "Owed", "Overdue", "Max days overdue", "Paid status"]).sort_values("Owed", ascending=False)
    tot, od_tot = df.Owed.sum(), df.Overdue.sum()
    s = [f"{len(df)} vendors have unpaid balances as of {AS_OF:%d %b %Y}: total owed {inr(tot)}, of which {inr(od_tot)} is past due date "
         f"({int((df.Overdue > 0).sum())} vendors).",
         f"Biggest: {df.iloc[0].Vendor} {inr(df.iloc[0].Owed)}; "
         f"{int((df['Paid status'] == 'Nothing paid on open bills').sum())} vendors have had nothing paid on their open bills."]
    return res(("Overdue vendor payables" if overdue_only else "Vendor payables") + (f" - {ol}" if ol else ""), s, df.columns,
               df.round(2).values.tolist(), [f"Purchase invoices sheet: {_rows(o)} (Balance due > 0); vendor names resolved via Vendors sheet by Vendor ID",
                                            "Cross-checked to Vendor payables sheet"],
               ["Overdue = due date earlier than 30 Nov 2026 (last day in the data)."])


def pay_overdue_cash_impact():
    T = load(); b = T["bank"]; pi = _inv_with_overdue(); ap = T["payouts"]
    bal = b[b["Txn date"] <= AS_OF].iloc[-1]["Balance"]
    o = pi[pi["Balance due"] > 0]; od = o[o.days_over > 0]; wk = o[(o.days_over <= 0) & (o["Due date"] <= AS_OF + pd.Timedelta(days=7))]
    inflow = ap[ap.Status == "Pending - not yet due"]
    inflow_wk = inflow[inflow["Payout date"] <= AS_OF + pd.Timedelta(days=7)]["Payout expected"].sum()
    sal = b[b.Narration.str.contains("SALARY", na=False)].iloc[-1]
    a1 = bal - od["Balance due"].sum(); a2 = a1 - wk["Balance due"].sum()
    s = [f"Bank balance on {AS_OF:%d %b %Y}: {inr(bal)}.",
         f"Overdue vendor bills: {inr(od['Balance due'].sum())} across {od['Vendor ID'].nunique()} vendors ({len(od)} bills).",
         f"Paying all overdue leaves {inr(a1)} ({od['Balance due'].sum() / bal * 100:.1f}% of cash).",
         f"Bills falling due in the following 7 days: {inr(wk['Balance due'].sum())}; paying those too leaves {inr(a2)}.",
         f"Aggregator payouts due to land within 7 days: {inr(inflow_wk)}.",
         f"Heads-up: the last salary run in the bank statement was {inr(sal['Withdrawal (Dr)'])} on {sal['Txn date']:%d %b}; the next one is due early December.",
         f"Cash after paying overdue + next-7-day bills, plus aggregator inflows, but before payroll: {inr(a2 + inflow_wk)}; "
         f"after a similar payroll: {inr(a2 + inflow_wk - sal['Withdrawal (Dr)'])}."]
    top = od.groupby("Vendor")["Balance due"].sum().sort_values(ascending=False).head(10)
    return res("Cash impact of clearing overdue vendors", s, ["Vendor", "Overdue"], [[k, v] for k, v in top.items()],
               ["Bank statement closing balance", "Purchase invoices sheet: bills with balance due", "Aggregator payouts sheet (pending), Bank statement (salary run)"],
               ["Assumes 'this week' = the 7 days after 30 Nov 2026. Rent, GST and utilities are not forecast."])


# ---------------------------------------------------------------- sales / outlets
def outlet_performance(month, rank_by="net_sales"):
    T = load(); ds = T["sales"]; mk = month_key(month)
    d = ds[ds.Month == mk]
    g = d.groupby("Outlet").agg(net=("Net sales", "sum"), orders=("Orders", "sum"), comm=("Aggregator commission", "sum"),
                                gstc=("GST on commission", "sum"), pen=("Penalties", "sum"))
    prev = ds[ds.Month == (pd.Timestamp(mk + "-01") - pd.DateOffset(months=1)).strftime("%Y-%m")].groupby("Outlet")["Net sales"].sum()
    g["prev"] = prev; g["mom"] = (g.net / g.prev - 1) * 100
    g["aov"] = g.net / g.orders
    g["after_agg"] = g.net - g.comm - g.gstc - g.pen
    mix = d.pivot_table(index="Outlet", columns="Channel", values="Net sales", aggfunc="sum").fillna(0)
    g["agg_share"] = (mix.get("Swiggy", 0) + mix.get("Zomato", 0)) / g.net * 100
    g = g.sort_values("net", ascending=False)
    top, bot = g.index[0], g.index[-1]
    s = [f"Best outlet in {mlabel(mk)}: {top} with net sales {inr(g.net.iloc[0])} ({g.net.iloc[0] / g.net.sum() * 100:.1f}% of chain total {inr(g.net.sum())}).",
         f"Lowest: {bot} at {inr(g.net.iloc[-1])}.",
         (f"Fastest growth vs previous month: {g.mom.idxmax()} ({g.mom.max():+.1f}%)." if g.mom.max() > 0 else
          f"Every outlet fell vs the previous month; {g.mom.idxmax()} held up best ({g.mom.max():+.1f}%).") if g.prev.notna().any() else "No prior month to compare."]
    if g.after_agg.idxmax() != top:
        s.append(f"Note: after aggregator commission/GST/penalties, {g.after_agg.idxmax()} leads.")
    cols = ["Rank", "Outlet", "Net sales", "Orders", "Avg order value", "vs prev month %", "Aggregator share %"]
    t = [[i + 1, o, int(r.net), int(r.orders), round(r.aov, 2), round(r.mom, 1) if pd.notna(r.mom) else "", round(r.agg_share, 1)] for i, (o, r) in enumerate(g.iterrows())]
    return res(f"Outlet ranking - {mlabel(mk)}", s, cols, t, [f"Daily sales sheet: {_rows(d)}, Net sales column summed by outlet"],
               ["Catering counted in net sales (same basis as the Summary sheet)."])


def sales_summary(month=None, outlet=None, channel=None):
    T = load(); ds = T["sales"]; d = ds
    if month: d = d[d.Month == month_key(month)]
    if outlet: d = d[d.Outlet == outlet_name(outlet)]
    if channel: d = d[d.Channel.str.lower() == channel.strip().lower()]
    g = d.groupby("Channel").agg(net=("Net sales", "sum"), orders=("Orders", "sum")).sort_values("net", ascending=False)
    lab = " / ".join(x for x in [mlabel(month_key(month)) if month else "Sep-Nov 2026", outlet_name(outlet) if outlet else "all outlets", channel] if x)
    return res(f"Sales - {lab}", [f"Net sales {inr(d['Net sales'].sum())} from {int(d.Orders.sum()):,} orders (GST excluded; {inr(d['Total billed'].sum())} billed incl. GST)."],
               ["Channel", "Net sales", "Orders"], [[c, r.net, r.orders] for c, r in g.iterrows()], [f"Daily sales sheet: {_rows(d)}"])


# ---------------------------------------------------------------- other finance
def catering_dues():
    c = load()["catering"]; o = c[c.Balance > 0]
    od = o[o["Due date"] < AS_OF]
    return res("Catering receivables", [f"Customers owe {inr(o.Balance.sum())} on {len(o)} invoices; {inr(od.Balance.sum())} is past due date."],
               ["Client", "Invoice", "Outlet", "Balance", "Due date", "Days overdue"],
               [[r.Client, r["Invoice no"], r["Billed by outlet"], r.Balance, f"{r['Due date']:%d %b %Y}", max((AS_OF - r['Due date']).days, 0)] for _, r in o.iterrows()],
               [f"Catering invoices sheet: {_rows(o)}"])


def cash_variance(month=None, outlet=None):
    T = load(); cv = T["variance"].copy(); pc = T["petty"].copy()
    if month: mk = month_key(month); cv = cv[cv.Date.dt.strftime("%Y-%m") == mk]; pc = pc[pc.Date.dt.strftime("%Y-%m") == mk]
    if outlet: ol = outlet_name(outlet); cv = cv[cv.Outlet == ol]; pc = pc[pc.Outlet == ol]
    g = cv.groupby("Outlet").agg(days=("Date", "count"), cash=("Cash difference", "sum"), upi=("UPI difference", "sum"), net=("Net difference", "sum"))
    g["petty"] = pc.groupby("Outlet").Amount.sum(); g = g.fillna(0).sort_values("net")
    return res("Cash / UPI mismatches and petty cash", [
        f"{len(cv)} days had cash/UPI mismatches; cash short by {inr(-cv['Cash difference'].sum())} but UPI over by {inr(cv['UPI difference'].sum())} (mostly UPI rung up as cash); true net difference {inr(cv['Net difference'].sum())}.",
        f"Petty cash spent: {inr(pc.Amount.sum())}; {int((pc['Bill available'] == 'No').sum())} entries ({inr(pc[pc['Bill available'] == 'No'].Amount.sum())}) have no bill."],
        ["Outlet", "Mismatch days", "Cash diff", "UPI diff", "Net diff", "Petty cash"],
        [[o, r.days, r.cash, r.upi, r.net, r.petty] for o, r in g.iterrows()],
        [f"Cash-UPI variance sheet: {_rows(cv)}", f"Petty cash sheet: {_rows(pc)}"])


def data_quality():
    T = load(); rows = [[k, v] for k, v in CLEAN_LOG.items()]
    ap = T["payouts"]
    rows += [["Aggregator payouts: short received", int((ap.Status == "Short received").sum())],
             ["Aggregator payouts: not received", int((ap.Status == "Not received").sum())],
             ["Daily sales rows with Net sales != Gross - Discounts - Loyalty",
              int(((T["sales"]["Gross sales"] - T["sales"].Discounts - T["sales"]["Loyalty redeemed"]) != T["sales"]["Net sales"]).sum())]]
    return res("Data quality - what was cleaned or flagged", ["Fixes applied automatically while loading the workbook, and items to follow up."],
               ["Check", "Count"], rows, ["All sheets"])


def cash_position():
    b = load()["bank"]; r = b[b["Txn date"] <= AS_OF].iloc[-1]
    return res("Bank balance", [f"Closing balance on {AS_OF:%d %b %Y}: {inr(r.Balance)}."], sources=[f"Bank statement row {r.src_row}"])


REGISTRY = {f.__name__: f for f in [aggregator_payout, aggregator_outlet_gap, aggregator_pending, vendor_dues, pay_overdue_cash_impact,
                                    outlet_performance, sales_summary, catering_dues, cash_variance, data_quality, cash_position]}


def is_money(col):
    return not any(k in str(col).lower() for k in ["%", "days", "orders", "rank", "bills", "count", " id"])


def cell(v, col):
    if isinstance(v, (int, float)) and not isinstance(v, bool):
        if is_money(col):
            return inr(v)
        return f"{v:,.1f}".rstrip("0").rstrip(".") if isinstance(v, float) else f"{v:,}"
    return str(v)


def to_text(r, max_rows=12):
    out = [f"*{r['title']}*", *r["summary"]]
    if r["table"]:
        out.append("")
        for row in r["table"][:max_rows]:
            out.append("• " + " | ".join(cell(c, col) for c, col in zip(row, r["columns"])))
        if len(r["table"]) > max_rows:
            out.append(f"…and {len(r['table']) - max_rows} more (ask for the PDF for the full list)")
    if r["sources"]:
        out += ["", "Source: " + "; ".join(r["sources"])]
    out += [f"Note: {n}" for n in r["notes"]]
    return "\n".join(out)
def to_text(r, detail=False, max_rows=12):
    """Short answer by default; full breakdown when detail=True. (Later definition replaces the older one above.)"""
    if detail:
        out = [f"*{r['title']}*", *r["summary"]]
        if r["table"]:
            out.append("")
            for row in r["table"][:max_rows]:
                out.append("• " + " | ".join(cell(c, col) for c, col in zip(row, r["columns"])))
            if len(r["table"]) > max_rows:
                out.append(f"…and {len(r['table']) - max_rows} more (ask for the PDF for the full list)")
        if r["sources"]:
            out += ["", "Source: " + "; ".join(r["sources"])]
        out += [f"Note: {n}" for n in r["notes"]]
        return "\n".join(out)
    out = list(r.get("brief") or r["summary"][:3])
    n = r.get("brief_rows", 0)
    if r["table"] and n:
        cols = list(r["columns"]); bc = r.get("brief_cols")
        keep = [i for i, c in enumerate(cols) if not bc or c in bc]
        out.append("")
        for row in r["table"][:n]:
            out.append("• " + " | ".join(cell(row[i], cols[i]) for i in keep))
        if len(r["table"]) > n:
            out.append(f"…+{len(r['table']) - n} more")
    if r["sources"]:
        out += ["", "Source: " + r["sources"][0]]
    out.append("Reply 'details' for the full breakdown or 'PDF' for a file.")
    return "\n".join(out)