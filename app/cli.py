"""Chat in the terminal with the same brain (great for testing and for the screen recording backup)."""
from dotenv import load_dotenv; load_dotenv()
from .agent import get_agent
from .report import build_pdf
a = get_agent(); print("Ask anything (Ctrl+C to quit)")
while True:
    q = input("\nYou: "); r, s = a.ask("cli", q); print("\nBot:", r)
    if s.want_pdf and s.results: print("PDF ->", build_pdf(s.results[-6:], "out/report_cli.pdf"))
