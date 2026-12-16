import sys, os; sys.path.insert(0, os.path.join(os.path.dirname(__file__), ".."))
from app.agent import RuleAgent
from app.report import build_pdf
a = RuleAgent()
qs = ["How much did Zomato pay us in October, and does it match our sales?", "and Swiggy?", "Which vendors haven't we paid, and how much do we owe them?",
      "Which outlet did best last month?", "Compare Zomato payouts to sales for each outlet in October. Which gap is biggest?",
      "Which vendors are overdue, and what happens to cash if we pay them all this week?", "send as PDF"]
for q in qs:
    r, s = a.ask(1, q); print("\nQ:", q, "\n", r[:700])
assert s.want_pdf; print(build_pdf(s.results[-4:], "out/test.pdf"))
