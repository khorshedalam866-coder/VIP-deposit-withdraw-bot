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
            [InlineKeyboardButton("📜 লেনদেনের ইতিহাস", callback_data="history")],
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
        f"আমাদের ডিপোজিট ও উইথড্র সার্ভিস **২৪/৭ চালু** রয়েছে (সর্বনিম্ন: *50*)।\n\n"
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
            "👑 *VIP Deposit & Withdraw সুবিধা (24/7)*\n\n"
            "• ২৪/৭ দ্রুত রিকোয়েস্ট রিভিউ ও প্রায়োরিটি সাপোর্ট\n"
            "• সর্বনিম্ন ডিপোজিট ও উইথড্র: *50*\n"
            "• ডিপোজিট ও উইথড্র স্ট্যাটাসের তাৎক্ষণিক আপডেট",
            parse_mode="Markdown",
            reply_markup=main_menu_keyboard(),
        )

    elif query.data == "deposit":
        context.user_data["awaiting_action"] = "deposit"
        await query.edit_message_text(
            f"📥 *24/7 ডিপোজিট রিকোয়েস্ট* ({badge})\n"
            f"সর্বনিম্ন ডিপোজিট: *{MIN_DEPOSIT:.2f}*\n\n"
            "নিচের ফরম্যাটে লিখুন:\n"
            "`পরিমাণ পেমেন্ট_তথ্য_বা_TrxID`\n\n"
            "উদাহরণ: `100 Bkash TrxID987654`",
            parse_mode="Markdown",
        )

    elif query.data == "withdraw":
        context.user_data["awaiting_action"] = "withdraw"
        await query.edit_message_text(
            f"📤 *24/7 উইথড্র রিকোয়েস্ট* ({badge})\n"
            f"ব্যালেন্স: *{balance:.2f}* | সর্বনিম্ন: *{MIN_WITHDRAW:.2f}*\n\n"
            "নিচের ফরম্যাটে লিখুন:\n"
            "`পরিমাণ মেথড_ও_অ্যাকাউন্ট_নম্বর`\n\n"
            "উদাহরণ: `100 Nagad 017XXXXXXXX`",
            parse_mode="Markdown",
        )

    elif query.data == "history":
        rows = get_recent_txs(user.id, limit=5)
        if not rows:
            text = "📜 আপনার এখনো কোনো লেনদেনের ইতিহাস নেই।"
        else:
            lines = ["📜 *সর্বশেষ ৫টি লেনদেন:*\n"]
            for tx_id, tx_type, amount, status in rows:
                t_label = "ডিপোজিট" if tx_type == "deposit" else "উইথড্র"
                lines.append(f"#{tx_id} | {t_label} | *{amount:.2f}* | `{status}`")
            text = "\n".join(lines)
        await query.edit_message_text(text=text, parse_mode="Markdown", reply_markup=main_menu_keyboard())

    elif query.data.startswith(("approve_", "reject_")):
        if user.id != ADMIN_ID:
            await query.message.reply_text("শুধুমাত্র অ্যাডমিন এই অ্যাকশন নিতে পারবেন।")
            return

        action, tx_id_str = query.data.split("_", 1)
        tx_id = int(tx_id_str)
        tx = get_tx(tx_id)

        if not tx:
            await query.edit_message_text("রিকোয়েস্টটি পাওয়া যায়নি।")
            return

        _, target_user_id, tx_type, amount, details, status = tx
        if status != "pending":
            await query.edit_message_text(f"এই রিকোয়েস্টটি ইতোমধ্যে `{status}` হয়ে গেছে।", parse_mode="Markdown")
            return

        if action == "approve":
            if tx_type == "deposit":
                add_balance(target_user_id, amount)
                update_tx_status(tx_id, "approved")
                await query.edit_message_text(f"✅ ডিপোজিট #{tx_id} অনুমোদিত হয়েছে (+{amount:.2f})।")
                await context.bot.send_message(
                    chat_id=target_user_id,
                    text=f"✅ আপনার *{amount:.2f}* ডিপোজিট (#{tx_id}) অনুমোদিত হয়েছে!",
                    parse_mode="Markdown",
                )
            elif tx_type == "withdraw":
                current_bal, _ = get_user_info(target_user_id)
                if current_bal < amount:
                    update_tx_status(tx_id, "rejected")
                    await query.edit_message_text(f"⚠️ ব্যালেন্স কম থাকায় উইথড্র #{tx_id} বাতিল করা হয়েছে।")
                    return
                add_balance(target_user_id, -amount)
                update_tx_status(tx_id, "approved")
                await query.edit_message_text(f"✅ উইথড্র #{tx_id} সম্পন্ন হয়েছে (-{amount:.2f})।")
                await context.bot.send_message(
                    chat_id=target_user_id,
                    text=f"✅ আপনার *{amount:.2f}* উইথড্র (#{tx_id}) সফলভাবে সম্পন্ন হয়েছে!",
                    parse_mode="Markdown",
                )

        elif action == "reject":
            update_tx_status(tx_id, "rejected")
            await query.edit_message_text(f"❌ রিকোয়েস্ট #{tx_id} বাতিল করা হয়েছে।")
            await context.bot.send_message(
                chat_id=target_user_id,
                text=f"❌ আপনার *{amount:.2f}* ({tx_type}, #{tx_id}) রিকোয়েস্টটি বাতিল করা হয়েছে।",
                parse_mode="Markdown",
            )


async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE) -> None:
    user = update.effective_user
    ensure_user(user.id, user.username)
    action = context.user_data.get("awaiting_action")

    if not action:
        await update.message.reply_text("মেনু দেখতে /start চাপুন।", reply_markup=main_menu_keyboard())
        return

    parts = update.message.text.strip().split(maxsplit=1)
    if len(parts) < 2:
        await update.message.reply_text("সঠিক ফরম্যাটে লিখুন। উদাহরণ: `100 Bkash TrxID12345`", parse_mode="Markdown")
        return

    try:
        amount = float(parts[0])
    except ValueError:
        await update.message.reply_text("পরিমাণ অবশ্যই সংখ্যায় লিখতে হবে।")
        return

    if action == "deposit" and amount < MIN_DEPOSIT:
        await update.message.reply_text(f"সর্বনিম্ন ডিপোজিট *{MIN_DEPOSIT:.2f}* হতে হবে।", parse_mode="Markdown")
        return

    if action == "withdraw" and amount < MIN_WITHDRAW:
        await update.message.reply_text(f"সর্বনিম্ন উইথড্র *{MIN_WITHDRAW:.2f}* হতে হবে।", parse_mode="Markdown")
        return

    balance, is_vip = get_user_info(user.id)
    if action == "withdraw" and balance < amount:
        await update.message.reply_text(
            f"❌ আপনার পর্যাপ্ত ব্যালেন্স নেই। বর্তমান ব্যালেন্স: *{balance:.2f}*",
            parse_mode="Markdown",
            reply_markup=main_menu_keyboard(),
        )
        return

    details = parts[1].strip()
    context.user_data.pop("awaiting_action", None)

    tx_id = create_tx(user.id, action, amount, details)
    await update.message.reply_text(
        f"🕒 আপনার রিকোয়েস্ট *#{tx_id}* 24/7 কিউতে জমা হয়েছে। অনুমোদন হলে নোটিফিকেশন পাবেন।",
        parse_mode="Markdown",
        reply_markup=main_menu_keyboard(),
    )

    if ADMIN_ID:
        admin_keyboard = InlineKeyboardMarkup(
            [
                [
                    InlineKeyboardButton("✅ Approve", callback_data=f"approve_{tx_id}"),
                    InlineKeyboardButton("❌ Reject", callback_data=f"reject_{tx_id}"),
                ]
            ]
        )
        vip_tag = "👑 *VIP*" if is_vip else "🔹 *Standard*"
        tx_tag = "📥 24/7 ডিপোজিট" if action == "deposit" else "📤 24/7 উইথড্র"
        username_text = f"@{user.username}" if user.username else "নেই"
        await context.bot.send_message(
            chat_id=ADMIN_ID,
            text=(
                f"{tx_tag} রিকোয়েস্ট *#{tx_id}* | {vip_tag}\n"
                f"ইউজার: `{user.id}` ({username_text})\n"
                f"পরিমাণ: *{amount:.2f}*\n"
                f"বিস্তারিত: `{details}`"
            ),
            parse_mode="Markdown",
            reply_markup=admin_keyboard,
        )


def main() -> None:
    if not BOT_TOKEN:
        raise ValueError("BOT_TOKEN environment variable সেট করা হয়নি!")
    init_db()
    app = ApplicationBuilder().token(BOT_TOKEN).build()
    app.add_handler(CommandHandler("start", start))
    app.add_handler(CommandHandler("setvip", setvip_command))
    app.add_handler(CallbackQueryHandler(button_handler))
    app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, text_handler))

    print("VIP Deposit/Withdraw 24/7 bot (Min 50) is running...")
    app.run_polling()


if __name__ == "__main__":
    main()
