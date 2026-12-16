# Restaurant Finance Assistant

Ask a question about your restaurants in Telegram, by text or voice note, and get the answer built from the data at that moment. No dashboards and no pre-written reports.

**Try it:** https://t.me/Restaurant_Finance_Assistant_bot (press Start; hosted 24/7, no setup needed)

---

## What it does

- Answers any question about the 8-outlet workbook (sales, aggregator payouts, vendor bills, bank, cash/UPI, petty cash, catering).
- Replies in chat with the answer first, the key supporting numbers, and a **source line** (sheet, filters, row numbers).
- Remembers the conversation, so follow-ups work ("and Swiggy?", "same for Whitefield").
- Accepts voice notes and can send the answer as a **PDF** ("send as PDF").
- `/how` shows the exact code and output behind the last answer. `/quality` lists the messy-data problems found.

## Quick check for reviewers

Ask the bot these and compare with the sheet:

| Question | Answer |
|---|---|
| How much did Zomato pay us in October, and does it match our sales? | ₹23,00,066.65 received. Sales tie exactly (₹32,27,579); the gap is deductions plus ₹1,20,126.12 missing (2 settlements not received, 1 short-paid) |
| Which vendors haven't we paid, and how much do we owe them? | ₹42,11,215.50 across 41 vendors (₹18,60,082.70 overdue) |
| Which outlet did best last month? | Koramangala, ₹24,01,319 |
| Compare Zomato payouts to sales for each outlet in October. Which gap is biggest? | Whitefield (₹64,964.27 unexplained) |
| How much do we owe Amma Meat? | ₹2,32,970 |
| What was our total rent paid from the bank? | ₹55,35,000 (₹18,45,000 a month) |

Then send `/how` to see the calculation behind any answer.

## How it works

```
Telegram (text / voice)
        |
   app/bot.py        receives the message, sends back text / PDF
        |
   app/agent.py      Gemini reads the question and writes pandas code
        |
   app/analyst.py    runs that code in a sandbox on the real data
        |
   app/data.py       cleaned workbook, every row keeps its Excel row number
```

1. **Load and clean** (`data.py`): normalises outlet names, parses mixed date formats, matches vendors by Vendor ID, and derives bank categories (rent, salary, vendor payment, etc.) from narrations.
2. **Write the analysis**: for every question, Gemini sees the table schema and writes pandas code for that exact question. There are no pre-computed answers.
3. **Run it** (`analyst.py`): the code runs in a restricted sandbox (no imports, files or network; 25 second limit) on copies of the data.
4. **Self-correct**: if the code errors or returns something odd, Gemini reads the output and fixes it (up to 6 steps).
5. **Explain**: the reply is written only from the real output. The model never does arithmetic itself.

If Gemini is unavailable or its free limit is reached, a basic keyword mode (`queries.py`) answers a fixed set of common questions, so the bot still replies.

## How the numbers are checked

- Every answer cites its sheet, filters and rows, and `/how` shows the code, so any figure can be traced back to the sheet.
- `python verify.py` recomputes headline figures independently from the raw rows and compares them with the workbook's own **Summary** and **Vendor payables** sheets and with the **bank statement**:
  - net sales by outlet, month and channel
  - purchases and balance due by location
  - open vendor payables, catering receivable, pending and short aggregator money
  - bank closing balance, and opening + credits - debits = closing
  - overdue vs not-yet-due totals against the Vendor payables sheet
  - every aggregator "amount received" found in the bank statement by UTR

It ends with `ALL CHECKS PASSED`.

## Assumptions

- **"Paid in a month"** means the settlement's payout date falls in that month. Weekly settlements straddle month ends, so calendar-month sales and payouts differ by timing; the bot says so.
- **Sales** means net sales (excluding GST), matching the Summary sheet.
- **Matching payouts to sales:** each settlement is compared with POS net sales for the same outlet, channel and exact days.
- **Overdue** means due date before 30 Nov 2026 (last day of data). Today is 16 Dec 2026, so "last month" is November 2026.
- **Bank categories** are derived from narration keywords. They are not in the original sheet.

## Messy data handled

- Outlet names written many ways (codes, spelling variants).
- Invoice dates stored as mixed text formats and real dates.
- Vendor names on bills that differ from the vendor master (matched by Vendor ID).
- Missing GSTINs, paid bills without a payment reference.
- Short-paid and not-received aggregator settlements.
- UPI sales keyed as cash.

Counts are shown by `/quality`.

## Run it yourself

```bash
python -m venv .venv
.venv\Scripts\activate            # Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env            # Mac/Linux: cp .env.example .env
```

Fill in `.env`:

- `TELEGRAM_BOT_TOKEN`: create a bot with @BotFather on Telegram (free)
- `GEMINI_API_KEY`: https://aistudio.google.com/apikey (free)
- `GEMINI_MODEL`: for example `gemini-3.5-flash-lite`

```bash
python verify.py                  # check the numbers
python -m app.bot                 # start the bot
```

## Hosting (free)

Deployed as a Render web service (free tier). A small health page in `bot.py` lets an uptime monitor (UptimeRobot, every 5 minutes) keep it awake so it answers at any time.

- Build command: `pip install -r requirements.txt`
- Start command: `python -m app.bot`
- Environment variables: the three keys above and `PYTHON_VERSION=3.12.3`

## Limits

- Answers depend on the AI writing correct code. The source line and `/how` exist so a wrong answer can be spotted.
- Free tiers are rate-limited. A reply can take up to about 20 seconds, and heavy use may hit Gemini's free limit (the bot retries, then falls back to basic mode).
- The code sandbox is built for a trusted owner on a private bot, not for open public use.

## Project layout

```
app/
  bot.py       Telegram handlers, PDF replies, health page
  agent.py     Gemini analyst loop, memory, fallback
  analyst.py   schema for the model + sandboxed code runner
  data.py      loading and cleaning the workbook
  queries.py   basic fallback answers
  report.py    PDF builder
data/          the workbook
verify.py      independent number checks
```
