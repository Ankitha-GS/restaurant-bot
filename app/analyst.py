"""Open-ended analyst mode: Gemini writes pandas code, we run it in a restricted sandbox, and the answer is built from the real output.
So ANY question about the data can be answered, and numbers still come from code, never from the model's head."""
import io, re, threading, contextlib
import numpy as np
import pandas as pd
from .data import load
from . import queries as Q

# python name -> (dataframe key in load(), original sheet name)
TABLES = {"sales": ("sales", "Daily sales"), "catering": ("catering", "Catering invoices"), "payouts": ("payouts", "Aggregator payouts"),
          "vendors": ("vendors", "Vendors"), "purchases": ("purchases", "Purchase invoices"), "petty": ("petty", "Petty cash"),
          "variance": ("variance", "Cash-UPI variance"), "bank": ("bank", "Bank statement"), "outlets": ("outlets", "Outlets")}

NOTES = """MEANINGS / CONVENTIONS (important):
- Dates: data covers 2026-09-01 to 2026-11-30. Today is 2026-12-16. Variable AS_OF = Timestamp('2026-11-30') is 'as of' for dues/overdue. 'Last month' = '2026-11'.
- Every df has a 'Month' text column like '2026-10' (payouts uses 'PayMonth' = month of Payout date). 'src_row' = Excel row number in the original sheet (use it to cite sources).
- sales: one row per outlet x channel x day. Channel in Dine-in, Takeaway, Swiggy, Zomato, Catering. 'Net sales' excludes GST (the standard sales number; matches the workbook Summary). 'Total billed' includes GST. Aggregator commission/GST on commission/Penalties columns only filled for Swiggy/Zomato.
- payouts: weekly Swiggy/Zomato settlements. 'Net order value' equals POS net sales for that outlet+period. 'Payout expected' = Net order value - Commission - GST on commission - Penalties - Ads - TDS. 'Amount received' is what hit the bank (NaN if not received/pending). Status in Reconciled / Short received / Not received / Pending - not yet due. 'Outlet' was mapped from Restaurant ID.
- purchases: vendor bills. 'Vendor' = canonical vendor name from vendor master (matched by Vendor ID); 'Vendor name (as on bill)' is the messy name typed on the bill. 'Bill to' is an outlet, 'Central Kitchen - Bommasandra' or 'Staff Canteen (CK)'. 'Balance due' > 0 means unpaid. Overdue = Balance due > 0 and 'Due date' < AS_OF.
- bank: one current account. 'Category' is DERIVED by us from the narration (Card settlement, UPI settlement, Swiggy payout, Zomato payout, Catering receipt, Cash deposit, Vendor payment, Salary, Rent, GST, Electricity, Bank charges, Opening balance, Other). Withdrawal (Dr) / Deposit (Cr) are already filled with 0. Narrations are truncated; vendor names there are cut short.
- Outlet names are already normalised to: Koramangala, Indiranagar, HSR Layout, Whitefield, Jayanagar, JP Nagar, Malleshwaram, Electronic City.
- Helper functions available: inr(x) formats rupees in Indian style; pd (pandas); np (numpy). No imports, no file/network access."""


def schema_text():
    T = load(); out = []
    for name, (key, sheet) in TABLES.items():
        df = T[key]
        out.append(f"\n### {name}  (sheet '{sheet}', {len(df)} rows)")
        cols = []
        for c in df.columns:
            d = str(df[c].dtype); desc = f"{c} [{d}]"
            if df[c].dtype == object or str(df[c].dtype) in ("str", "string"):
                u = df[c].dropna().unique()
                if 0 < len(u) <= 10: desc += " = " + "/".join(map(str, u))
            cols.append(desc)
        out.append("columns: " + "; ".join(cols))
    return "\n".join(out) + "\n\n" + NOTES


BLOCKED = re.compile(r"\b(import|open|exec|eval|compile|input|globals|locals|getattr|setattr|delattr|__\w+__|os\.|sys\.|subprocess|shutil|socket|requests|urllib|to_csv|to_excel|to_pickle|read_csv|read_excel|read_pickle|pickle)\b|__")
SAFE_BUILTINS = {k: __builtins__[k] if isinstance(__builtins__, dict) else getattr(__builtins__, k) for k in
                 ["abs", "all", "any", "bool", "dict", "enumerate", "filter", "float", "int", "len", "list", "map", "max", "min", "range",
                  "round", "set", "sorted", "str", "sum", "tuple", "zip", "print", "reversed", "isinstance", "repr", "divmod", "pow", "slice"]}


def run(code, timeout=25, max_chars=7000):
    """Execute model-written code. Returns the printed output (or the error text so the model can fix its code)."""
    if BLOCKED.search(code):
        return "ERROR: code uses a blocked keyword (imports, files, network, dunder access are not allowed). Use only pandas/numpy via pd/np and the given tables."
    T = load()
    env = {"__builtins__": SAFE_BUILTINS, "pd": pd, "np": np, "inr": Q.inr, "AS_OF": Q.AS_OF}
    for name, (key, _) in TABLES.items():
        env[name] = T[key].copy()                 # copies: analysis can never corrupt the loaded data
    buf, err = io.StringIO(), []

    def target():
        try:
            with contextlib.redirect_stdout(buf):
                exec(compile(code, "<analysis>", "exec"), env)
        except Exception as e:
            err.append(f"{type(e).__name__}: {e}")
    pd.set_option("display.width", 220); pd.set_option("display.max_columns", 30); pd.set_option("display.max_rows", 60)
    pd.set_option("display.max_colwidth", 50)
    th = threading.Thread(target=target, daemon=True); th.start(); th.join(timeout)
    if th.is_alive():
        return "ERROR: analysis timed out; simplify the code."
    out = buf.getvalue().strip()
    if err:
        return (out + "\n" if out else "") + "ERROR: " + err[0]
    if not out:
        return "ERROR: the code printed nothing. Use print(...) to output the final numbers/tables."
    return out if len(out) <= max_chars else out[:max_chars] + "\n...[output truncated; aggregate more or print fewer rows]"