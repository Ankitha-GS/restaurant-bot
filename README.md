# Restaurant Finance Assistant: ask anything about your data on Telegram

Owners ask a question by text or voice note. The bot **analyses the workbook at that moment** and replies with the answer, its source, and an optional PDF. Nothing is pre-written. It is built on a free stack: Python, pandas, Telegram Bot API, Gemini free tier, reportlab.

## How it works
```
Telegram (text / voice) -> app/bot.py -> app/agent.py (Gemini) -> app/analyst.py (sandbox) -> cleaned workbook (app/data.py)
```
1. `data.py` loads the Excel file and cleans it: outlet spellings, mixed date formats, vendor names matched by Vendor ID, derived bank categories. Every row keeps its Excel row number (`src_row`) for citations.
2. For **every** question, Gemini reads the table schema and writes pandas code for that exact question.
3. `analyst.py` runs the code in a sandbox (no imports, files or network; 25 s timeout) on copies of the data.
4. If the code errors or looks wrong, Gemini sees the output and fixes it (up to 6 steps).
5. The reply is written only from the real output, with a source line. The model never does arithmetic itself.
6. `/how` shows the exact code and output behind the last answer. Say "send as PDF" for a file.
7. Follow-ups work because the previous question, answer and code are kept in the conversation.

Fallback: if Gemini is down or its free limit is hit, a small keyword mode (`queries.py`) answers a fixed set of common questions. It is not used when Gemini works.

## Run it (free)
## Live demo
Telegram: https://t.me/Restaurant_Finance_Assistant_bot
It is hosted on Render's free tier and kept awake by UptimeRobot, so it answers at any time. On the free tiers, the first answer after a long gap can take up to about 20 seconds, and heavy use may hit Gemini's free rate limit (the bot then retries, or answers common questions in basic mode).
```bash
python -m venv .venv && .venv\Scripts\activate      # Mac/Linux: source .venv/bin/activate
pip install -r requirements.txt
copy .env.example .env      # then fill TELEGRAM_BOT_TOKEN and GEMINI_API_KEY
python verify.py            # must print ALL CHECKS PASSED
python -m app.bot
```
Keys: Telegram via @BotFather (/newbot), Gemini via https://aistudio.google.com/apikey.

## How numbers are checked
* `python verify.py` recomputes headline figures from raw rows and compares them with the workbook's own Summary and Vendor payables sheets: net sales by outlet, month and channel; purchases and balances; open payables, catering receivable, pending and short aggregator money; bank closing balance; overdue buckets; every aggregator receipt matched to the bank statement by UTR; bank opening + credits - debits = closing.
* Every answer cites its sheet, filters and row numbers, and `/how` shows the code, so any figure can be traced to the sheet.

## Assumptions
* "Paid in October" = settlement **payout date** in October. Weekly settlements straddle month ends, so calendar-month sales and payouts differ by timing.
* Sales = Net sales (excl. GST), matching the Summary sheet.
* Overdue = due date before 30 Nov 2026 (last data day). Today is 16 Dec 2026; "last month" = November 2026.
* Bank "Category" (rent, salary, vendor payment, ...) is derived by me from narration keywords; it is not in the original sheet.

## Messy data handled
Outlet names in many spellings, mixed text/real dates in purchase invoices, vendor names on bills that differ from the master (matched by Vendor ID), missing GSTIN, paid bills without a payment reference, short / not-received aggregator payouts, UPI keyed as cash.

## Limits
* Answers depend on the AI writing correct code; the source line and `/how` exist so a wrong one can be spotted.
* The Gemini free tier is rate-limited, and each question uses 2-4 requests.
* The sandbox is meant for a trusted owner on a private bot, not for public use.

