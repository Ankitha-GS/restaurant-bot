"""Telegram bot (free). Text + voice notes in, text + PDF out."""
import os, logging, asyncio, threading
from http.server import BaseHTTPRequestHandler, HTTPServer
from dotenv import load_dotenv
load_dotenv()
from telegram import Update
from telegram.ext import Application, CommandHandler, MessageHandler, ContextTypes, filters
from .agent import get_agent
from .report import build_pdf

logging.basicConfig(level=logging.INFO); agent = get_agent()
WELCOME = ("Hi! Ask me about your restaurants by text or voice note, e.g.\n"
           "• How much did Zomato pay us in October, and does it match our sales?\n"
           "• Which vendors haven't we paid, and how much do we owe them?\n"
           "• Which outlet did best last month?\n"
           "• Compare Zomato payouts to sales for each outlet in October\n"
           "• Which vendors are overdue, and what happens to cash if we pay them all this week?\n"
           "Ask anything about your sales, outlets, vendors, bills, payouts, bank or cash.\n"
           "Say 'send as PDF' for a file. /how shows the exact calculation behind my last answer.")


async def start(u: Update, c: ContextTypes.DEFAULT_TYPE): await u.message.reply_text(WELCOME)


async def respond(u: Update, text=None, audio=None):
    cid = u.effective_chat.id
    await u.effective_chat.send_action("typing")
    try:
        reply, sess = await asyncio.to_thread(agent.ask, cid, text, audio)
    except Exception as e:  # keep the chat alive on API errors
        logging.exception("agent error"); await u.message.reply_text("Sorry, I hit an error answering that: " + str(e)[:200]); return
    reply = reply or "Sorry, I could not answer that. Please rephrase."
    for i in range(0, len(reply), 3900): await u.message.reply_text(reply[i:i + 3900])
    if sess.want_pdf and sess.results:
        path = build_pdf(sess.results[-6:], f"out/report_{cid}.pdf", u.effective_user.first_name or "Owner")
        await u.message.reply_document(open(path, "rb"), filename="finance_answer.pdf")


async def on_text(u, c): await respond(u, text=u.message.text)
async def quality(u, c): await respond(u, text="List the data quality problems you find in the data: outlet name variants, mixed date formats, vendor name mismatches, missing GSTIN, paid bills with no payment ref, short or not-received aggregator payouts. Give counts.")


async def how(u: Update, c: ContextTypes.DEFAULT_TYPE):
    s = getattr(agent, "sessions", {}).get(u.effective_chat.id)
    if not s or not getattr(s, "analyses", None):
        await u.message.reply_text("Ask me something first, then /how shows the calculation behind the answer."); return
    purpose, code, out = s.analyses[-1]
    await u.message.reply_text(("How I calculated it (code run on your workbook):\n\n" + code + "\n\nOutput:\n" + out)[:3900])
async def pdf(u, c): await respond(u, text="Send my last answer as a PDF")


async def on_voice(u, c):
    f = await (u.message.voice or u.message.audio).get_file()
    data = bytes(await f.download_as_bytearray()); await respond(u, audio=data)


class _Health(BaseHTTPRequestHandler):
    """Tiny web page so a free host (Render) sees an open port and an uptime pinger can keep the service awake."""
    def do_GET(self):
        self.send_response(200); self.send_header("Content-Type", "text/plain"); self.end_headers(); self.wfile.write(b"restaurant bot is running")
    def do_HEAD(self):
        self.send_response(200); self.end_headers()
    def log_message(self, *a):
        pass


def start_health_server():
    port = os.getenv("PORT")            # Render sets PORT; locally it is empty so nothing starts
    if port:
        srv = HTTPServer(("0.0.0.0", int(port)), _Health)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        print(f"Health server on port {port}")


def main():
    start_health_server()
    app = Application.builder().token(os.environ["TELEGRAM_BOT_TOKEN"]).build()
    app.add_handler(CommandHandler(["start", "help"], start)); app.add_handler(CommandHandler("quality", quality)); app.add_handler(CommandHandler("how", how)); app.add_handler(CommandHandler("pdf", pdf))
    app.add_handler(MessageHandler(filters.VOICE | filters.AUDIO, on_voice)); app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, on_text))
    print("Bot running. Ctrl+C to stop."); app.run_polling()


if __name__ == "__main__": main()