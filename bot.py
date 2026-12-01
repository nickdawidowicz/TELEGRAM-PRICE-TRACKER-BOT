import asyncio
import logging
import os
import sqlite3

from telegram.error import TelegramError
from telegram.ext import Application, CommandHandler, filters

from prices import PriceError, fetch_price, money, parse_amount, product_url

LOGGER = logging.getLogger(__name__)
CHECK_INTERVAL = 3 * 60 * 60
USAGE = (
    "/sledz link cena — dodaj produkt, próg w GBP\n"
    "/sledzone — pokaż śledzone produkty\n"
    "/przestan numer — zakończ śledzenie"
)

SCHEMA = """
CREATE TABLE IF NOT EXISTS watches (
    id INTEGER PRIMARY KEY,
    chat_id INTEGER NOT NULL,
    url TEXT NOT NULL,
    threshold INTEGER NOT NULL,
    active INTEGER NOT NULL DEFAULT 1,
    notified INTEGER NOT NULL DEFAULT 0
);
CREATE UNIQUE INDEX IF NOT EXISTS active_watch ON watches(chat_id, url) WHERE active = 1;

CREATE TABLE IF NOT EXISTS price_history (
    id INTEGER PRIMARY KEY,
    watch_id INTEGER NOT NULL REFERENCES watches(id),
    price INTEGER NOT NULL,
    checked_at TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP
);
CREATE INDEX IF NOT EXISTS history_by_watch ON price_history(watch_id, id);
"""


def database(context):
    return context.application.bot_data["db"]


async def notify(context, watch_id):
    db = database(context)
    async with context.application.bot_data["notifications"]:
        row = db.execute(
            """SELECT chat_id, url, threshold,
                      (SELECT price FROM price_history WHERE watch_id = watches.id
                       ORDER BY id DESC LIMIT 1) AS price
               FROM watches WHERE id = ? AND active = 1 AND notified = 0""",
            (watch_id,),
        ).fetchone()
        if row is None or row["price"] is None or row["price"] >= row["threshold"]:
            return
        try:
            await context.bot.send_message(
                chat_id=row["chat_id"],
                text=f"Cena {money(row['price'])} jest poniżej progu "
                     f"{money(row['threshold'])}.\n{row['url']}",
                disable_web_page_preview=True,
            )
        except TelegramError:
            LOGGER.warning("Nie udało się potwierdzić wysłania alertu dla produktu %s.", watch_id)
            return
        with db:
            db.execute("UPDATE watches SET notified = 1 WHERE id = ?", (watch_id,))


async def start(update, context):
    await update.message.reply_text(USAGE)


async def follow(update, context):
    message = update.message
    if len(context.args) != 2:
        await message.reply_text("Użycie: /sledz link cena")
        return
    try:
        url = product_url(context.args[0])
        threshold = parse_amount(context.args[1])
        if threshold <= 0:
            raise ValueError("Próg musi być większy od zera.")
    except (PriceError, ValueError) as exc:
        await message.reply_text(str(exc))
        return

    db = database(context)
    existing = db.execute(
        "SELECT id FROM watches WHERE chat_id = ? AND url = ? AND active = 1",
        (message.chat_id, url),
    ).fetchone()
    if existing:
        await message.reply_text(f"Już śledzisz ten produkt pod numerem {existing['id']}.")
        return

    try:
        price = await asyncio.to_thread(fetch_price, url)
    except PriceError as exc:
        price = None
        first_check = f"Pierwszy odczyt się nie udał. {exc} Bot spróbuje ponownie."
    else:
        first_check = f"Aktualna cena wynosi {money(price)}."

    with db:
        watch_id = db.execute(
            "INSERT INTO watches(chat_id, url, threshold) VALUES (?, ?, ?)",
            (message.chat_id, url, threshold),
        ).lastrowid
        if price is not None:
            db.execute("INSERT INTO price_history(watch_id, price) VALUES (?, ?)", (watch_id, price))

    await message.reply_text(
        f"Śledzę produkt #{watch_id} z progiem {money(threshold)}. {first_check}"
    )
    await notify(context, watch_id)


async def list_watches(update, context):
    message = update.message
    rows = database(context).execute(
        """SELECT id, url, threshold,
                  (SELECT price FROM price_history WHERE watch_id = watches.id
                   ORDER BY id DESC LIMIT 1) AS price
           FROM watches WHERE chat_id = ? AND active = 1 ORDER BY id""",
        (message.chat_id,),
    ).fetchall()
    if not rows:
        await message.reply_text("Nie śledzisz jeszcze żadnego produktu.")
        return
    batch = []
    size = 0
    for row in rows:
        price = "brak odczytu" if row["price"] is None else money(row["price"])
        item = f"#{row['id']} • {price} • próg {money(row['threshold'])}\n{row['url']}"
        if batch and size + len(item) + 2 > 4000:
            await message.reply_text("\n\n".join(batch), disable_web_page_preview=True)
            batch.clear()
            size = 0
        batch.append(item)
        size += len(item) + 2
    await message.reply_text("\n\n".join(batch), disable_web_page_preview=True)


async def unfollow(update, context):
    message = update.message
    if (
        len(context.args) != 1
        or not context.args[0].isascii()
        or not context.args[0].isdecimal()
        or len(context.args[0]) > 18
    ):
        await message.reply_text("Użycie: /przestan numer")
        return
    watch_id = int(context.args[0])
    db = database(context)
    async with context.application.bot_data["notifications"]:
        with db:
            changed = db.execute(
                "UPDATE watches SET active = 0 WHERE id = ? AND chat_id = ? AND active = 1",
                (watch_id, message.chat_id),
            ).rowcount
    await message.reply_text(
        f"Zakończono śledzenie #{watch_id}." if changed else "Brak produktu o tym numerze."
    )


async def check_prices(context):
    db = database(context)
    watches = db.execute("SELECT id, url FROM watches WHERE active = 1 ORDER BY id").fetchall()
    prices = {}
    for watch in watches:
        url = watch["url"]
        if url not in prices:
            try:
                prices[url] = await asyncio.to_thread(fetch_price, url)
            except PriceError as exc:
                LOGGER.warning("Odczyt ceny %s: %s", url, exc)
                prices[url] = None
        price = prices[url]
        if price is None:
            continue
        with db:
            db.execute(
                """INSERT INTO price_history(watch_id, price)
                   SELECT id, ? FROM watches WHERE id = ? AND active = 1""",
                (price, watch["id"]),
            )
        await notify(context, watch["id"])


def main():
    token = os.environ.get("TELEGRAM_BOT_TOKEN")
    if not token:
        raise SystemExit("Ustaw zmienną TELEGRAM_BOT_TOKEN.")
    logging.basicConfig(level=logging.WARNING, format="%(asctime)s %(levelname)s %(message)s")
    db = sqlite3.connect(os.environ.get("PRICE_BOT_DB", "prices.sqlite3"))
    db.row_factory = sqlite3.Row
    try:
        db.execute("PRAGMA foreign_keys = ON")
        db.executescript(SCHEMA)
        app = Application.builder().token(token).build()
        app.bot_data.update(db=db, notifications=asyncio.Lock())
        for command, handler in (
            ("start", start), ("sledz", follow), ("sledzone", list_watches), ("przestan", unfollow),
        ):
            app.add_handler(CommandHandler(command, handler, filters=filters.ChatType.PRIVATE))
        app.job_queue.run_repeating(check_prices, interval=CHECK_INTERVAL, first=1)
        app.run_polling()
    finally:
        db.close()


if __name__ == "__main__":
    main()
