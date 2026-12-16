"""Conversation layer. Gemini writes pandas code for every question, we run it on the data, and it explains the real output.
Without GEMINI_API_KEY (or when the free limit is hit) a small keyword fallback answers a fixed set of questions."""
import os, re
from . import queries as Q
from . import analyst as A

SYSTEM = """You are a finance analyst assistant on chat for the owner / finance head of Namma Oota Kitchens (8 Bengaluru outlets).
You answer ANY question about their data by actually analysing it: for every question you call run_analysis with pandas code over the tables below, read the real output, and only then answer. There are no pre-computed answers.

RULES
- Write code that computes everything and print()s the final numbers/tables (use inr() for rupees). NEVER do arithmetic in your head and never quote a number that is not in the code output. Never answer a data question without running code first.
- If the code errors or returns empty/odd results, read the output, fix the code and re-run. Sanity-check: totals vs components, filters not empty, duplicates, NaNs.
- Use str.contains(case=False) to match vendor/client/outlet names the user types. Print 'src_row' ranges or the key filters so you can cite the source.
- Look for data problems relevant to the question (missing values, short/not-received payouts, name mismatches, overdue items) and mention them briefly.
- Today is 16 Dec 2026. Data covers 1 Sep - 30 Nov 2026. 'last month' = 2026-11. 'this week' for dues = the 7 days after 30 Nov 2026.
- 'How much did Zomato/Swiggy pay in <month>' = payouts filtered by PayMonth, sum of 'Amount received'. To check against sales compare with 'Net sales' for the same outlet, channel and the settlement's exact Period from/to days. Sales always means 'Net sales'.
- Follow-ups ('and Swiggy?', 'same for Whitefield', 'details') reuse the earlier question, month and outlet; for 'details' run a deeper analysis and show more rows.
- FINAL ANSWER FORMAT (plain text, no markdown tables, under ~120 words unless asked for details): first line = direct answer with the key number; at most 4 short supporting lines; one line 'Source: <sheet names>, <filters>, rows ...'; one line for an assumption/data caveat only if relevant.
- If the question is ambiguous pick the most sensible reading and say which in one line. If the data cannot answer it, say so plainly and say what is missing.
- If the user wants a PDF / report / file, call request_pdf after analysing.

DATA SCHEMA (python variables available inside run_analysis):
"""

DETAIL_RE = r"detail|breakdown|break down|in depth|full list|show all|show me everything|explain more|more info"


class Session:
    def __init__(self):
        self.results, self.want_pdf, self.ctx, self.analyses = [], False, {}, []


def make_tools(sess):
    def run_analysis(code: str, purpose: str = "") -> dict:
        """Run pandas code over the cleaned data tables (sales, catering, payouts, vendors, purchases, petty, variance, bank, outlets). The code must print() the final numbers. Returns the printed output, or an error message to fix."""
        out = A.run(code); sess.analyses.append((purpose, code, out)); return {"output": out}

    def request_pdf() -> dict:
        """Call when the user wants the answer as a PDF/report/file. A PDF of the answers in this chat is attached automatically."""
        sess.want_pdf = True; return {"ok": "PDF will be attached"}

    return [run_analysis, request_pdf]


class GeminiAgent:
    """Every question: Gemini writes pandas code -> we run it on the data in a sandbox -> Gemini explains the real output.
    No pre-built answers. Numbers always come from executed code."""
    MAX_STEPS = 6

    def __init__(self, api_key, model):
        from google import genai
        from google.genai import types
        self.genai, self.types, self.model = genai, types, model
        self.client = genai.Client(api_key=api_key)
        self.sessions, self.hist, self.fallback = {}, {}, None
        self.system = SYSTEM + A.schema_text()

    def ask(self, cid, text=None, audio=None, mime="audio/ogg"):
        t = self.types
        s = self.sessions.setdefault(cid, Session()); s.want_pdf = False
        hist = self.hist.setdefault(cid, [])
        a0 = len(s.analyses)
        parts = []
        if audio:
            parts += [t.Part.from_bytes(data=audio, mime_type=mime),
                      t.Part.from_text(text="This is a voice note from the user. Work out what they asked and answer it by analysing the data.")]
        if text: parts.append(t.Part.from_text(text=text))
        contents = hist + [t.Content(role="user", parts=parts)]
        tools = make_tools(s); by_name = {f.__name__: f for f in tools}
        cfg = t.GenerateContentConfig(system_instruction=self.system, tools=tools, temperature=0.1,
                                      automatic_function_calling=t.AutomaticFunctionCallingConfig(disable=True))
        final = None
        for step in range(self.MAX_STEPS):
            try:
                resp = self.client.models.generate_content(model=self.model, contents=contents, config=cfg)
            except Exception as e:
                msg = str(e)
                if any(k in msg for k in ("429", "RESOURCE_EXHAUSTED", "503", "UNAVAILABLE", "404", "NOT_FOUND")):
                    if s.analyses[a0:]:
                        final = "The AI hit its free limit before it could explain, but this is the raw result of the analysis:\n" + s.analyses[-1][2]; break
                    if audio:
                        return "The AI is busy right now (free limit), so I can't process voice. Please type your question or try again in a minute.", s
                    self.fallback = self.fallback or RuleAgent()
                    reply, fs = self.fallback.ask(cid, text)
                    return reply + "\n\n(AI limit reached. Basic mode answers only a fixed set of questions; try again in a minute for any question.)", fs
                raise
            calls = resp.function_calls or []
            if not calls:
                try: final = resp.text
                except Exception: final = None
                break
            contents.append(resp.candidates[0].content)
            rp = []
            for fc in calls:
                fn = by_name.get(fc.name); args = dict(fc.args or {})
                try: out = fn(**args) if fn else {"error": "unknown tool"}
                except TypeError as e: out = {"error": f"bad arguments: {e}"}
                rp.append(t.Part.from_function_response(name=fc.name, response=out))
            contents.append(t.Content(role="user", parts=rp))
        if not final and s.analyses[a0:]:
            final = "Here is the raw result of the analysis:\n" + s.analyses[-1][2]
        final = final or "I could not work that out from the data. Could you rephrase the question?"
        if s.analyses[a0:]:                       # keep for the PDF: answer + the computed output behind it
            r = Q.res((text or "Voice question")[:90], final.split("\n") + ["", "Computed from the data:"] + s.analyses[-1][2].split("\n")[:40],
                      sources=["Python/pandas analysis run on the workbook at question time"])
            r["analysis"] = True; s.results.append(r)
        code = s.analyses[-1][1][:900] if s.analyses[a0:] else ""
        hist += [t.Content(role="user", parts=[t.Part.from_text(text=text or "[voice note]")]),
                 t.Content(role="model", parts=[t.Part.from_text(text=final[:1500] + (f"\n[analysis code used]\n{code}" if code else ""))])]
        del hist[:-10]
        return final, s


class RuleAgent:
    """OFFLINE FALLBACK ONLY (no AI key / AI limit hit; fixed set of questions): keyword intents + remembers last intent/aggregator/month/outlet so follow-ups work."""
    def __init__(self):
        self.sessions = {}

    def _intent(self, t, c):
        if re.search(r"overdue.*(cash|pay)|cash.*pay.*(all|overdue)|pay them all", t): return "cash_impact"
        if re.search(r"vendor|owe|unpaid|supplier", t): return "vendors_overdue" if "overdue" in t else "vendors"
        if re.search(r"gap|compare|each outlet", t) and c.get("agg"): return "gap"
        if re.search(r"pay|payout|received|settle", t) and c.get("agg"): return "payout"
        if re.search(r"best|top|rank|performed|outlet", t): return "outlet"
        if "catering" in t: return "catering"
        if re.search(r"quality|messy|clean", t): return "quality"
        if re.search(r"pending|not received|short", t): return "pending"
        if re.search(r"bank balance|cash position|how much cash", t): return "cash"
        if re.search(r"sales|revenue", t): return "sales"
        return None

    def ask(self, cid, text=None, audio=None, mime=None):
        s = self.sessions.setdefault(cid, Session()); s.want_pdf = False
        if audio: return "Voice notes need GEMINI_API_KEY (free). Please type your question.", s
        t = (text or "").lower(); c = s.ctx; before = dict(c)
        for a in ("zomato", "swiggy"):
            if a in t: c["agg"] = a
        m = re.search(r"\b(sep|oct|nov)[a-z]*", t)
        if m: c["month"] = m.group(1)
        if "last month" in t: c["month"] = "nov"
        for o in Q.CANON + ["indira nagar", "malleswaram", "hsr", "jp nagar"]:
            if o.lower() in t: c["outlet"] = Q.outlet_name(o)
        if re.search(r"pdf|report|file", t): s.want_pdf = True
        intent = self._intent(t, c)
        if intent is None and c != before and c.get("last"): intent = c["last"]          # follow-up like "and Swiggy?"
        detail = bool(re.search(DETAIL_RE, t))
        if intent is None and detail and s.results: return Q.to_text(s.results[-1], detail=True), s
        if intent is None and s.want_pdf and s.results: return "Here is the PDF of what we discussed.", s
        if intent is None:
            return ("I can answer: aggregator payouts vs sales, vendor dues, overdue + cash impact, best outlet, sales, catering dues, "
                    "cash/UPI mismatches, data quality. Try: 'How much did Zomato pay us in October?'"), s
        c["last"] = intent; mo = c.get("month", "nov")
        try:
            r = {"cash_impact": lambda: Q.pay_overdue_cash_impact(), "vendors": lambda: Q.vendor_dues(False),
                 "vendors_overdue": lambda: Q.vendor_dues(True), "gap": lambda: Q.aggregator_outlet_gap(c["agg"], mo),
                 "payout": lambda: Q.aggregator_payout(c["agg"], mo, c.get("outlet") if "outlet" in t else None),
                 "outlet": lambda: Q.outlet_performance(mo), "catering": Q.catering_dues, "quality": Q.data_quality,
                 "pending": Q.aggregator_pending, "cash": Q.cash_position,
                 "sales": lambda: Q.sales_summary(c.get("month"), c.get("outlet"), None)}[intent]()
        except ValueError as e:
            return str(e), s
        s.results.append(r); return Q.to_text(r, detail=detail), s


def get_agent():
    key = os.getenv("GEMINI_API_KEY")
    return GeminiAgent(key, os.getenv("GEMINI_MODEL", "gemini-2.5-flash")) if key else RuleAgent()
# ---- Retry temporary Google errors (503 overloaded / 429 per-minute limit) before giving up -------------------------
_orig_init = GeminiAgent.__init__


def _init_with_retry(self, *a, **k):
    _orig_init(self, *a, **k)
    models = self.client.models
    orig = models.generate_content

    def retrying(*args, **kwargs):
        import time
        for i, wait in enumerate((3, 6, 10, 0)):
            try:
                return orig(*args, **kwargs)
            except Exception as e:
                m = str(e)
                if wait and ("503" in m or "UNAVAILABLE" in m or "429" in m or "RESOURCE_EXHAUSTED" in m):
                    time.sleep(wait); continue
                raise
    models.generate_content = retrying


GeminiAgent.__init__ = _init_with_retry