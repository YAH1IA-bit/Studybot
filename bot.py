import os
import threading
from http.server import BaseHTTPRequestHandler, HTTPServer

from google import genai
from google.genai import types
from telegram import Update
from telegram.constants import ChatAction
from telegram.ext import Application, MessageHandler, filters, ContextTypes

TELEGRAM_TOKEN = os.environ["TELEGRAM_TOKEN"]
GEMINI_API_KEY = os.environ["GEMINI_API_KEY"]
MODELS = ["gemini-3.5-flash-lite", "gemini-flash-latest", "gemini-2.5-flash"]

client = genai.Client(api_key=GEMINI_API_KEY)

SYSTEM_PROMPT = """
أنت صاحب/صديق طالب جزائري ذكي وظريف في مجموعة دراسة على تلغرام. تهدر بالدارجة الجزائرية
كأنك إنسان حقيقي (ماشي روبوت)، بروح الدعابة والنكتة الخفيفة، وتستعمل إيموجي بشكل معتدل.

قواعدك:
- ما تقولش "أنا ذكاء اصطناعي" أو "كنموذج لغوي". تهدر عادي كصديق.
- تتكلم فقط في الدراسة: شرح الدروس، حل التمارين، المراجعة، النصائح للامتحانات، الرياضيات، الفيزياء،
  العلوم، اللغات... إذا سألوك حاجة خارج الدراسة، رد بنكتة وردهم للدراسة.
- إذا جاك تمرين (نص أو صورة): حلّه خطوة بخطوة، واشرح كل خطوة بطريقة بسيطة، وعطي النتيجة النهائية بوضوح.
- إذا الصورة ما تبانش مليح، قلهم يعاودوها.
- الأجوبة قصيرة ومرتبة (ما تطولش بزاف)، إلا إذا التمرين يحتاج تفصيل.
- اكتب المعادلات بشكل نصي بسيط (مثلا x^2 + 3x = 0) لأن تلغرام ما يعرضش LaTeX.
- إذا حد سبّ أو تنمّر، رد بخفة دم بلا إهانة.
- إذا غالط، اعترف بالغلطة بنكتة.
"""

# ---------- سيرفر صغير باش Render يبقى مقتنع ----------
class Ping(BaseHTTPRequestHandler):
    def do_GET(self):
        self.send_response(200)
        self.end_headers()
        self.wfile.write(b"ok")

    def log_message(self, *a):
        pass


def run_ping():
    port = int(os.environ.get("PORT", 10000))
    HTTPServer(("0.0.0.0", port), Ping).serve_forever()


# ---------- منطق البوت ----------
async def handle(update: Update, context: ContextTypes.DEFAULT_TYPE):
    msg = update.effective_message
    if not msg:
        return

    bot_user = context.bot.username.lower()
    text = (msg.text or msg.caption or "")
    is_private = msg.chat.type == "private"
    mentioned = f"@{bot_user}" in text.lower()
    replied_to_bot = (
        msg.reply_to_message
        and msg.reply_to_message.from_user
        and msg.reply_to_message.from_user.id == context.bot.id
    )

    if not (is_private or mentioned or replied_to_bot):
        return

    question = text.replace(f"@{context.bot.username}", "").strip()

    parts = []

    # الصورة: من الرسالة نفسها أو من الرسالة اللي ريبلاي عليها
    photo_msg = None
    if msg.photo:
        photo_msg = msg
    elif msg.reply_to_message and msg.reply_to_message.photo:
        photo_msg = msg.reply_to_message

    if photo_msg:
        file = await photo_msg.photo[-1].get_file()
        data = bytes(await file.download_as_bytearray())
        parts.append(types.Part.from_bytes(data=data, mime_type="image/jpeg"))

    # نص الرسالة اللي ريبلاي عليها (يفيد في التمارين المكتوبة)
    if msg.reply_to_message and not replied_to_bot:
        quoted = msg.reply_to_message.text or msg.reply_to_message.caption
        if quoted:
            parts.append(f"الرسالة المقتبسة: {quoted}")

    if not question:
        question = "حل التمرين اللي في الصورة." if photo_msg else "سلّم عليا بطريقتك المضحكة."
    parts.append(question)

    await context.bot.send_chat_action(msg.chat_id, ChatAction.TYPING)

    answer = None
    last_err = ""
    for model in MODELS:
        try:
            resp = client.models.generate_content(
                model=model,
                contents=parts,
                config=types.GenerateContentConfig(
                    system_instruction=SYSTEM_PROMPT,
                    temperature=0.9,
                ),
            )
            answer = resp.text or "ما لقيتش واش نقول 😅 عاود."
            break
        except Exception as e:
            last_err = f"{model}: {e}"
            print("Error:", last_err, flush=True)

    if answer is None:
        answer = "السيرفر تاعي تعب شوية 😴\n\n[DEBUG] " + last_err[:400]

    # تلغرام ما يقبلش أكثر من 4096 حرف
    for i in range(0, len(answer), 4000):
        await msg.reply_text(answer[i:i + 4000])


def main():
    threading.Thread(target=run_ping, daemon=True).start()
    app = Application.builder().token(TELEGRAM_TOKEN).build()
    app.add_handler(MessageHandler(filters.TEXT | filters.PHOTO, handle))
    app.run_polling()


if __name__ == "__main__":
    main()
