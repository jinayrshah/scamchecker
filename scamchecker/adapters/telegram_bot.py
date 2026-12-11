"""Telegram adapter: a thin layer over core.pipeline. No detection logic lives here."""

from __future__ import annotations

import asyncio
import contextlib
import html
import logging
import time
from dataclasses import dataclass

from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Message, Update
from telegram.constants import ChatAction, ParseMode
from telegram.ext import (
    Application,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

from scamchecker.adapters.ratelimit import RateLimiter
from scamchecker.core import explain, pipeline, vision
from scamchecker.core.extract import extract
from scamchecker.core.models import Verdict, VerdictLevel
from scamchecker.settings import get_settings
from scamchecker.storage.repo import Repo

log = logging.getLogger(__name__)

START_TEXT = (
    "Hi! I check messages for signs of scams common in India: fake investment advisers, "
    "illegal loan apps, KYC and account-block messages, and UPI payment tricks.\n\n"
    "Forward me a suspicious message or send a screenshot of it, or paste a link, UPI ID, "
    "phone number, app name or SEBI registration number. I'll reply with a verdict and the "
    "reasons.\n\n"
    'I never call anything "safe". I\'m an automated checker and can be wrong, so always '
    "verify through official channels before paying anyone.\n\n"
    "Commands: /help /privacy /delete"
)

HELP_TEXT = (
    "How to use me:\n"
    "• Forward any message you're unsure about, or paste its text.\n"
    "• Or send a screenshot, or a photo of a QR code: I read the text and decode UPI QR "
    "codes to show who a payment would go to.\n"
    "• Or send just a link, UPI ID (name@bank), phone number, app name or SEBI number.\n"
    "• /check <text> checks text; reply /check to a message to check that message.\n"
    '• /report: reply /report to a message (or tap "Report as scam") to report it. '
    "Reported UPI IDs, numbers and links warn other users.\n"
    "• /privacy: what I store. /delete: erase everything I have stored about you.\n\n"
    "Lost money? Call 1930 or report at cybercrime.gov.in right away."
)

PRIVACY_TEXT = (
    "What I store:\n"
    "• For each check: a one-way hash of the text, the verdict and which signals fired. "
    "Not the message itself.\n"
    "• The message text only if you tap a feedback button or report it.\n"
    "• Your Telegram id only as a salted one-way hash.\n\n"
    "What leaves the bot: when rules alone can't decide, the text goes to an AI model "
    "(Google Gemini, or Groq as backup) with phone numbers, UPI IDs, account, card, Aadhaar "
    "and PAN numbers masked first. These are free tiers, and the provider may use the text "
    "to improve its products. Links are checked with Google Safe Browsing.\n\n"
    "Screenshots are read on our own server and are not stored or sent to any AI model; "
    "only the text read from them is checked, as above.\n\n"
    "Send /delete to erase all checks, feedback and reports linked to you."
)

NO_TEXT_REPLY = (
    "I can check text, screenshots and photos of QR codes. Voice notes and videos aren't "
    "supported yet. Please paste the message text or send a screenshot."
)
IMAGE_UNREADABLE_REPLY = (
    "I couldn't read any text or QR code in that image. Please send a clearer screenshot, "
    "or paste the message text."
)
IMAGE_TOO_BIG_REPLY = "That image is too large. Please send a screenshot under 10 MB."
IMAGE_NOTE = "<i>I read this from your image. Reading screenshots can miss words.</i>"
MAX_IMAGE_BYTES = 10 * 1024 * 1024
# Render's free instance has 512 MB; one Tesseract run peaks around 100-150 MB.
_OCR_SLOTS = asyncio.Semaphore(2)
TOO_LONG_REPLY = (
    "That message is too long for me to check ({n} characters, limit {limit}). "
    "Please send the part with the link, number or request for money."
)
RATE_LIMIT_REPLY = (
    "You've reached the limit of {limit} checks an hour. Please try again a little later. "
    "If you've lost money, call 1930 now."
)
CHECK_USAGE = "Send /check followed by the text, or reply /check to the message you want checked."
REPORT_USAGE = "Reply /report to the message you want to report, or send /report <text>."


@dataclass
class BotDeps:
    repo: Repo | None
    limiter: RateLimiter
    max_chars: int
    blocked: frozenset[int] = frozenset()


def _deps(context: ContextTypes.DEFAULT_TYPE) -> BotDeps:
    deps = context.bot_data.get("deps")
    if not isinstance(deps, BotDeps):
        raise RuntimeError("bot deps not configured")
    return deps


def render_html(verdict: Verdict) -> str:
    text = explain.render(verdict)
    first, _, rest = text.partition("\n")
    return f"<b>{html.escape(first)}</b>\n{html.escape(rest)}"


def verdict_keyboard(check_id: str | None) -> InlineKeyboardMarkup | None:
    if not check_id:
        return None
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("👍 Right", callback_data=f"fb:1:{check_id}"),
                InlineKeyboardButton("👎 Wrong", callback_data=f"fb:0:{check_id}"),
            ],
            [InlineKeyboardButton("🚩 Report as scam", callback_data=f"rp:{check_id}")],
        ]
    )


def message_text(msg: Message | None) -> str:
    if msg is None:
        return ""
    return (msg.text or msg.caption or "").strip()


async def _run_check(
    update: Update,
    context: ContextTypes.DEFAULT_TYPE,
    text: str,
    *,
    extra_html: str = "",
    limit_checked: bool = False,
) -> None:
    msg = update.effective_message
    user = update.effective_user
    if msg is None or user is None:
        return
    deps = _deps(context)
    if user.id in deps.blocked:
        log.info("ignoring blocked user")
        return
    if len(text) > deps.max_chars:
        await msg.reply_text(TOO_LONG_REPLY.format(n=len(text), limit=deps.max_chars))
        return
    if not limit_checked and not deps.limiter.allow(user.id):
        await msg.reply_text(RATE_LIMIT_REPLY.format(limit=deps.limiter.limit))
        return
    await context.bot.send_chat_action(chat_id=msg.chat_id, action=ChatAction.TYPING)
    started = time.monotonic()
    verdict = await pipeline.check(text)
    latency = int((time.monotonic() - started) * 1000)
    check_id = None
    if deps.repo is not None:
        try:
            check_id = deps.repo.record_check(user.id, text, verdict, latency)
        except Exception:  # noqa: BLE001 - storage trouble must not stop the reply
            log.exception("could not store check")
    body = render_html(verdict)
    if extra_html:
        body = f"{body}\n\n{extra_html}"
    await msg.reply_text(
        body,
        parse_mode=ParseMode.HTML,
        reply_markup=verdict_keyboard(check_id),
        do_quote=True,
        disable_web_page_preview=True,
    )


# ------------------------------------------------------------------ handlers


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_message:
        await update.effective_message.reply_text(START_TEXT)


async def help_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_message:
        await update.effective_message.reply_text(HELP_TEXT)


async def privacy(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_message:
        await update.effective_message.reply_text(PRIVACY_TEXT)


async def on_message(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Plain text, forwarded messages and captions."""
    msg = update.effective_message
    if msg is None:
        return
    text = message_text(msg)
    if not text:
        await msg.reply_text(NO_TEXT_REPLY)
        return
    await _run_check(update, context, text)


async def on_image(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    """Screenshots and photos (sent as photo or as an image file)."""
    msg = update.effective_message
    user = update.effective_user
    if msg is None or user is None:
        return
    deps = _deps(context)
    if user.id in deps.blocked:
        return
    if msg.photo:
        media = msg.photo[-1]
    elif msg.document and (msg.document.mime_type or "").startswith("image/"):
        media = msg.document  # type: ignore[assignment]
    else:
        await msg.reply_text(NO_TEXT_REPLY)
        return
    if (media.file_size or 0) > MAX_IMAGE_BYTES:
        await msg.reply_text(IMAGE_TOO_BIG_REPLY)
        return
    if not deps.limiter.allow(user.id):  # before OCR, which is the expensive part
        await msg.reply_text(RATE_LIMIT_REPLY.format(limit=deps.limiter.limit))
        return
    await context.bot.send_chat_action(chat_id=msg.chat_id, action=ChatAction.TYPING)
    data = bytes(await (await media.get_file()).download_as_bytearray())
    async with _OCR_SLOTS:
        image = await asyncio.to_thread(vision.read_image, data)
    caption = (msg.caption or "").strip()
    text = "\n".join(t for t in (caption, image.text) if t)
    if image.empty and not caption:
        await msg.reply_text(IMAGE_UNREADABLE_REPLY)
        return
    extra = [html.escape(u.summary) for u in image.upi]
    if not image.empty:
        extra.append(IMAGE_NOTE)
    await _run_check(
        update, context, text[: deps.max_chars], extra_html="\n".join(extra), limit_checked=True
    )


async def on_non_text(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_message:
        await update.effective_message.reply_text(NO_TEXT_REPLY)


async def check_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    if msg is None:
        return
    text = " ".join(context.args or []).strip() or message_text(msg.reply_to_message)
    if not text:
        await msg.reply_text(CHECK_USAGE)
        return
    await _run_check(update, context, text)


async def report_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    user = update.effective_user
    if msg is None or user is None:
        return
    text = " ".join(context.args or []).strip() or message_text(msg.reply_to_message)
    if not text:
        await msg.reply_text(REPORT_USAGE)
        return
    await _report(context, user.id, text, None, msg)


async def _report(
    context: ContextTypes.DEFAULT_TYPE,
    user_id: int,
    text: str,
    check_id: str | None,
    reply_to: Message | None,
) -> None:
    deps = _deps(context)
    n = 0
    if deps.repo is not None:
        # Only the entities are needed, so skip lookups and the LLM (saves free quota).
        verdict = Verdict(level=VerdictLevel.NOT_ENOUGH, entities=extract(text))
        n = deps.repo.record_report(user_id, text, verdict, check_id)
    reply = (
        "Thanks for reporting. "
        + (
            f"I saved {n} UPI ID{'s' if n != 1 else ''}, number{'s' if n != 1 else ''} or "
            "link" + ("s" if n != 1 else "") + " from it to warn others. "
            if n
            else ""
        )
        + "If you lost money, call 1930 or report at cybercrime.gov.in, and report the "
        "number on Sanchar Saathi (sancharsaathi.gov.in)."
    )
    if reply_to is not None:
        await reply_to.reply_text(reply)


async def delete_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    msg = update.effective_message
    user = update.effective_user
    if msg is None or user is None:
        return
    deps = _deps(context)
    n = deps.repo.delete_user(user.id) if deps.repo is not None else 0
    await msg.reply_text(
        f"Done. I erased {n} stored record{'s' if n != 1 else ''} linked to you."
        if n
        else "I had nothing stored about you."
    )


async def on_button(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    user = update.effective_user
    if query is None or user is None or not query.data:
        return
    deps = _deps(context)
    original = query.message.reply_to_message if isinstance(query.message, Message) else None
    text = message_text(original) or None
    parts = query.data.split(":")
    if parts[0] == "fb" and len(parts) == 3:
        ok = (
            deps.repo.record_feedback(user.id, parts[2], parts[1] == "1", text)
            if deps.repo
            else False
        )
        await query.answer("Thanks, that helps me improve." if ok else "Thanks!")
        if isinstance(query.message, Message):
            keep = [[InlineKeyboardButton("🚩 Report as scam", callback_data=f"rp:{parts[2]}")]]
            await query.edit_message_reply_markup(InlineKeyboardMarkup(keep))
    elif parts[0] == "rp" and len(parts) == 2:
        await query.answer("Reported. Thank you.")
        if text:
            reply_to = query.message if isinstance(query.message, Message) else None
            await _report(context, user.id, text, parts[1], reply_to)
        if isinstance(query.message, Message):
            await query.edit_message_reply_markup(None)
    else:
        await query.answer()


async def on_error(update: object, context: ContextTypes.DEFAULT_TYPE) -> None:
    log.exception("handler error", exc_info=context.error)
    if isinstance(update, Update) and update.effective_message:
        with contextlib.suppress(Exception):
            await update.effective_message.reply_text(
                "Sorry, something went wrong while checking. Please try again in a minute."
            )


# ------------------------------------------------------------------ wiring


def register_handlers(app: Application, deps: BotDeps) -> None:  # type: ignore[type-arg]
    app.bot_data["deps"] = deps
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("help", help_cmd))
    app.add_handler(CommandHandler("privacy", privacy))
    app.add_handler(CommandHandler("check", check_cmd))
    app.add_handler(CommandHandler("report", report_cmd))
    app.add_handler(CommandHandler("delete", delete_cmd))
    app.add_handler(CallbackQueryHandler(on_button))
    app.add_handler(MessageHandler(filters.PHOTO | filters.Document.IMAGE, on_image))
    app.add_handler(MessageHandler((filters.TEXT | filters.CAPTION) & ~filters.COMMAND, on_message))
    app.add_handler(MessageHandler(~filters.COMMAND & ~filters.StatusUpdate.ALL, on_non_text))
    app.add_error_handler(on_error)


def build_application(token: str, deps: BotDeps | None = None, **builder_kwargs: object):  # type: ignore[no-untyped-def]
    builder = Application.builder().token(token)
    for name, value in builder_kwargs.items():
        builder = getattr(builder, name)(value)
    app = builder.build()
    s = get_settings()
    register_handlers(
        app,
        deps
        or BotDeps(
            repo=None, limiter=RateLimiter(s.checks_per_hour), max_chars=s.max_message_chars
        ),
    )
    return app


def make_deps() -> BotDeps:
    from scamchecker.storage.db import default_engine
    from scamchecker.wiring import configure_engine

    s = get_settings()
    configure_engine()
    if s.user_hash_salt == "dev-only-salt-change-me":
        log.warning("USER_HASH_SALT is the default; set a random value in production")
    return BotDeps(
        repo=Repo(default_engine(), s.user_hash_salt),
        limiter=RateLimiter(s.checks_per_hour),
        max_chars=s.max_message_chars,
        blocked=s.blocked_ids,
    )


def main() -> None:
    from scamchecker.logging_setup import setup_logging

    setup_logging()
    token = get_settings().telegram_bot_token
    if not token:
        raise SystemExit("TELEGRAM_BOT_TOKEN is not set. Get one from @BotFather.")
    build_application(token, make_deps()).run_polling()


if __name__ == "__main__":
    main()
