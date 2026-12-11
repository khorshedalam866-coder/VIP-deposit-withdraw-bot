import logging
import os
import sqlite3
from telegram import InlineKeyboardButton, InlineKeyboardMarkup, Update
from telegram.ext import (
    ApplicationBuilder,
    CallbackQueryHandler,
    CommandHandler,
    ContextTypes,
    MessageHandler,
    filters,
)

logging.basicConfig(
    format="%(asctime)s - %(name)s - %(levelname)s - %(message)s",
    level=logging.INFO,
)

BOT_TOKEN = os.environ.get("BOT_TOKEN")
ADMIN_ID = int(os.environ.get("ADMIN_ID", "0"))
DB_PATH = "vip_wallet_bot.db"

MIN_DEPOSIT = float(os.environ.get("MIN_DEPOSIT", "50"))
MIN_WITHDRAW = float(os.environ.get("MIN_WITHDRAW", "50"))

# পেমেন্ট মেথডসমূহ (Environment Variable দিলে সেটি নেবে, না দিলে ডিফল্ট দেখাবে)
BKASH_NUMBER = os.environ.get("BKASH_NUMBER", "017XXXXXXXX (Personal)")
NAGAD_NUMBER = os.environ.get("NAGAD_NUMBER", "018XXXXXXXX (Personal)")
ROCKET_NUMBER = os.environ.get("ROCKET_NUMBER", "019XXXXXXXXX (Personal)")
UPAY_NUMBER = os.environ.get("UPAY_NUMBER", "016XXXXXXXX (Personal)")
MCASH_NUMBER = os.environ.get("MCASH_NUMBER", "015XXXXXXXX (Personal)")
CELLFIN_INFO = os.environ.get("CELLFIN_INFO", "017XXXXXXXX (CellFin AC/Number)")
BANGLA_QR_INFO = os.environ.get("BANGLA_QR_INFO", "Bangla QR Merchant/AC ID: QR-123456")

PAYMENT_NOTE = os.environ.get(
    "PAYMENT_NOTE",
    "পেমেন্ট করার পর পরিমাণ, মেথড এবং TrxID / রেফারেন্স লিখে পাঠান।",
)


def init_db() -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS users (
            user_id INTEGER PRIMARY KEY,
            username TEXT,
            balance REAL DEFAULT 0.0,
            is_vip INTEGER DEFAULT 0
        )
        """
    )
    cur.execute(
        """
        CREATE TABLE IF NOT EXISTS transactions (
            id INTEGER PRIMARY KEY AUTOINCREMENT,
            user_id INTEGER,
            tx_type TEXT,
            amount REAL,
            details TEXT,
            status TEXT DEFAULT 'pending'
        )
        """
    )
    conn.commit()
    conn.close()


def ensure_user(user_id: int, username: str | None) -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "INSERT OR IGNORE INTO users (user_id, username, balance, is_vip) VALUES (?, ?, 0.0, 0)",
        (user_id, username or ""),
    )
    conn.commit()
    conn.close()


def get_user_info(user_id: int) -> tuple[float, bool]:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("SELECT balance, is_vip FROM users WHERE user_id = ?", (user_id,))
    row = cur.fetchone()
    conn.close()
    if not row:
        return 0.0, False
    return float(row[0]), bool(row[1])


def set_vip_status(user_id: int, vip: bool) -> None:
    ensure_user(user_id, None)
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("UPDATE users SET is_vip = ? WHERE user_id = ?", (1 if vip else 0, user_id))
    conn.commit()
    conn.close()


def add_balance(user_id: int, delta: float) -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "UPDATE users SET balance = balance + ? WHERE user_id = ?",
        (delta, user_id),
    )
    conn.commit()
    conn.close()


def create_tx(user_id: int, tx_type: str, amount: float, details: str) -> int:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        INSERT INTO transactions (user_id, tx_type, amount, details, status)
        VALUES (?, ?, ?, ?, 'pending')
        """,
        (user_id, tx_type, amount, details),
    )
    tx_id = cur.lastrowid
    conn.commit()
    conn.close()
    return int(tx_id)


def get_tx(tx_id: int):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        "SELECT id, user_id, tx_type, amount, details, status FROM transactions WHERE id = ?",
        (tx_id,),
    )
    row = cur.fetchone()
    conn.close()
    return row


def update_tx_status(tx_id: int, status: str) -> None:
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute("UPDATE transactions SET status = ? WHERE id = ?", (status, tx_id))
    conn.commit()
    conn.close()


def get_recent_txs(user_id: int, limit: int = 5):
    conn = sqlite3.connect(DB_PATH)
    cur = conn.cursor()
    cur.execute(
        """
        SELECT id, tx_type, amount, status
        FROM transactions
        WHERE user_id = ?
        ORDER BY id DESC
        LIMIT ?
        """,
        (user_id, limit),
    )
    rows = cur.fetchall()
    conn.close()
    return rows


def payment_methods_text() -> str:
    return (
        f"📲 *সাপোর্টেড পেমেন্ট মেথডসমূহ:*\n"
        f"• *bKash:* `{BKASH_NUMBER}`\n"
        f"• *Nagad:* `{NAGAD_NUMBER}`\n"
        f"• *Rocket:* `{ROCKET_NUMBER}`\n"
        f"• *Upay:* `{UPAY_NUMBER}`\n"
        f"• *mCash:* `{MCASH_NUMBER}`\n"
        f"• *CellFin:* `{CELLFIN_INFO}`\n"
        f"• *Bangla QR:* `{BANGLA_QR_INFO}`"
    )


def main_menu_keyboard() -> InlineKeyboardMarkup:
    return InlineKeyboardMarkup(
        [
            [
                InlineKeyboardButton("💰 ব্যালেন্স ও VIP", callback_data="balance"),
                InlineKeyboardButton("👑 VIP সুবিধা", callback_data="vip_info"),
            ],
            [
                InlineKeyboardButton("📥 24/7 ডিপোজিট", callback_data="deposit"),
                InlineKeyboardButton("📤 24/7 উইথড্র", callback_data="withdraw"),
            ],
            [
                InlineKeyboardButton("💳 পেমেন্ট নম্বর / QR", callback_data="methods"),
                InlineKeyboardButton("📜 লেনদেনের ইতিহাস", callback_data="history"),
            ],
        ]
    )


async def start(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    ensure_user(user.id, user.username)
    context.user_data.pop("awaiting_action", None)
    _, is_vip = get_user_info(user.id)
    badge = "👑 VIP মেম্বার" if is_vip else "🔹 Standard মেম্বার"

    await update.message.reply_text(
        f"স্বাগতম, {user.first_name}! 🕒\n"
        f"স্ট্যাটাস: *{badge}*\n"
        f"আমাদের ডিপোজিট ও উইথড্র সার্ভিস **২৪/৭ চালু** রয়েছে (সর্বনিম্ন: *50*)।\n"
        f"মেথড: *bKash, Nagad, Rocket, Upay, mCash, CellFin & Bangla QR*\n\n"
        f"নিচের মেনু থেকে অপশন বেছে নিন:",
        parse_mode="Markdown",
        reply_markup=main_menu_keyboard(),
    )


async def setvip_command(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    if update.effective_user.id != ADMIN_ID:
        await update.message.reply_text("শুধুমাত্র অ্যাডমিন এই কমান্ড ব্যবহার করতে পারবেন।")
        return

    if len(context.args) != 2:
        await update.message.reply_text(
            "ব্যবহার: `/setvip USER_ID on` অথবা `/setvip USER_ID off`",
            parse_mode="Markdown",
        )
        return

    try:
        target_id = int(context.args[0])
    except ValueError:
        await update.message.reply_text("সঠিক Numeric User ID দিন।")
        return

    mode = context.args[1].lower()
    if mode not in ("on", "off"):
        await update.message.reply_text("দ্বিতীয় শব্দটি `on` অথবা `off` হতে হবে।", parse_mode="Markdown")
        return

    vip_bool = mode == "on"
    set_vip_status(target_id, vip_bool)
    status_label = "👑 VIP চালু করা হয়েছে" if vip_bool else "🔹 VIP বন্ধ করা হয়েছে"
    await update.message.reply_text(f"ইউজার `{target_id}` এর জন্য {status_label}।", parse_mode="Markdown")

    try:
        msg = (
            "🎉 অভিনন্দন! আপনাকে *VIP মেম্বার* হিসেবে আপগ্রেড করা হয়েছে। এখন আপনি VIP প্রায়োরিটি সুবিধা পাবেন!"
            if vip_bool
            else "ℹ️ আপনার অ্যাকাউন্টের VIP স্ট্যাটাস পরিবর্তন করে Standard করা হয়েছে।"
        )
        await context.bot.send_message(chat_id=target_id, text=msg, parse_mode="Markdown")
    except Exception:
        pass


async def button_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    query = update.callback_query
    await query.answer()
    user = query.from_user
    ensure_user(user.id, user.username)
    balance, is_vip = get_user_info(user.id)
    badge = "👑 VIP" if is_vip else "🔹 Standard"

    if query.data == "balance":
        await query.edit_message_text(
            f"💰 *অ্যাকাউন্ট তথ্য*\n\n"
            f"মেম্বারশিপ: *{badge}*\n"
            f"বর্তমান ব্যালেন্স: *{balance:.2f}*\n"
            f"সর্বনিম্ন ডিপোজিট/উইথড্র: *{MIN_DEPOSIT:.0f}*\n"
            f"সার্ভিস সময়: *24/7 Active*",
            parse_mode="Markdown",
            reply_markup=main_menu_keyboard(),
        )

    elif query.data == "vip_info":
        await query.edit_message_text(
            "👑 *VIP Deposit
