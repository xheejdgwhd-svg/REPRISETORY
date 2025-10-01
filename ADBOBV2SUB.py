import requests
import time
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import Application, CommandHandler, ContextTypes, MessageHandler, filters, CallbackQueryHandler
from telegram import ReplyKeyboardMarkup, KeyboardButton
import threading
import asyncio
import re
from datetime import datetime, timedelta
import os
import asyncpg

# === НАСТРОЙКИ ===
DISCORD_CHANNEL_ID = "1407975317682917457"  # Discord канал
DISCORD_USER_TOKEN = os.getenv("DISCORD_USER_TOKEN")  # Токен Discord (env)
TELEGRAM_TOKEN = os.getenv("TELEGRAM_TOKEN")          # Токен Telegram (env)

# PostgreSQL
DB_URL = os.getenv("DATABASE_URL")  # Railway выдаст такую ссылку

# === НОВЫЕ НАСТРОЙКИ ДЛЯ ПОДПИСКИ ===
CHANNEL_USERNAME = "@PlantsVersusBrainrotsSTOCK"  # Канал Telegram
CHANNEL_ID = "-1003166042604"                     # ID Telegram-канала

# Растения
PLANTS_RARITY = {
    "Cactus": "RARE", "Strawberry": "RARE", "Pumpkin": "EPIC", "Sunflower": "EPIC",
    "Dragon Fruit": "LEGENDARY", "Eggplant": "LEGENDARY", "Watermelon": "MYTHIC",
    "Grape": "MYTHIC", "Cocotank": "GODLY", "Carnivorous Plant": "GODLY",
    "Mr Carrot": "SECRET", "Tomatrio": "SECRET", "Shroombino": "SECRET"
}

# Эмодзи для растений
PLANTS_EMOJI = {
    "Cactus": "🌵", "Strawberry": "🍓", "Pumpkin": "🎃", "Sunflower": "🌻",
    "Dragon Fruit": "🐉", "Eggplant": "🍆", "Watermelon": "🍉", "Grape": "🍇",
    "Cocotank": "🥥", "Carnivorous Plant": "🌿", "Mr Carrot": "🥕",
    "Tomatrio": "🍅", "Shroombino": "🍄"
}

# === TELEGRAM БОТ ===
telegram_app = Application.builder().token(TELEGRAM_TOKEN).build()
telegram_bot = telegram_app.bot

keyboard = ReplyKeyboardMarkup(
    [[KeyboardButton("🎯УЗНАТЬ СТОК🎯")]],
    resize_keyboard=True
)

# === DATABASE ===
async def init_db():
    conn = await asyncpg.connect(DB_URL)
    await conn.execute("""
        CREATE TABLE IF NOT EXISTS users (
            chat_id BIGINT PRIMARY KEY
        )
    """)
    await conn.close()

async def add_user(chat_id):
    conn = await asyncpg.connect(DB_URL)
    await conn.execute("INSERT INTO users (chat_id) VALUES ($1) ON CONFLICT DO NOTHING", chat_id)
    await conn.close()

async def get_users():
    conn = await asyncpg.connect(DB_URL)
    rows = await conn.fetch("SELECT chat_id FROM users")
    await conn.close()
    return [r["chat_id"] for r in rows]

async def remove_user(chat_id):
    conn = await asyncpg.connect(DB_URL)
    await conn.execute("DELETE FROM users WHERE chat_id = $1", chat_id)
    await conn.close()

# === ПРОВЕРКА ПОДПИСКИ ===
async def check_subscription(user_id):
    try:
        member = await telegram_bot.get_chat_member(CHANNEL_ID, user_id)
        return member.status in ['member', 'administrator', 'creator']
    except Exception as e:
        print(f"❌ Ошибка проверки подписки: {e}")
        return True

def create_subscription_message():
    text = """
🔒 Для доступа к стоку нужно подписаться на канал. В канале все уведомления о новостях Plants Vs Brainrots
    """
    keyboard = InlineKeyboardMarkup([
        [InlineKeyboardButton("📢 Подписаться на канал", url="https://t.me/PlantsVersusBrainrotsSTOCK")],
        [InlineKeyboardButton("✅ Проверить подписку", callback_data="check_subscription")]
    ])
    return text, keyboard

# === DISCORD ===
def get_latest_discord_message():
    headers = {'Authorization': DISCORD_USER_TOKEN, 'Content-Type': 'application/json'}
    url = f'https://discord.com/api/v9/channels/{DISCORD_CHANNEL_ID}/messages?limit=1'
    try:
        response = requests.get(url, headers=headers, timeout=10)
        if response.status_code == 200:
            messages = response.json()
            if messages:
                return messages[0]
        return None
    except Exception as e:
        print(f"❌ Ошибка Discord API: {e}")
        return None

def convert_to_msk(discord_time_str):
    try:
        if "@" in discord_time_str:
            date_part, time_part = discord_time_str.split('@')
            day, month, year = date_part.strip().split('/')
            hour, minute = time_part.strip().replace('GMT', '').strip().split(':')
            dt_utc = datetime(int(year), int(month), int(day), int(hour), int(minute))
            dt_msk = dt_utc + timedelta(hours=3)
            return dt_msk.strftime("%d/%m/%Y %H:%M")
        return discord_time_str
    except:
        return discord_time_str

def extract_stock_info_from_embed(embed, message_timestamp):
    stock_data = {}
    current_time = datetime.now().strftime("%d/%m/%Y %H:%M")
    author = embed.get('author', {})
    if author and 'name' in author and "⏳" in author['name']:
        current_time = convert_to_msk(author['name'].replace('⏳', '').strip())
    fields = embed.get('fields', [])
    for field in fields:
        clean_plant_name = re.sub(r'[^\w\s]', '', field.get('name', '')).strip()
        stock_match = re.search(r'\+\d+', field.get('value', ''))
        if stock_match:
            stock_count = int(stock_match.group(0).replace('+', ''))
            for known_plant in PLANTS_RARITY.keys():
                if known_plant.lower() in clean_plant_name.lower():
                    stock_data[known_plant] = stock_count
                    break
    return stock_data, current_time

def create_telegram_message(stock_data, time_info, is_alert=False):
    if not stock_data:
        return "📭 В последнем сообщении нет данных о стоке"
    msg = "🔥 **НОВЫЙ СТОК ОБНАРУЖЕН!** 🔥\n\n" if is_alert else "☔️ **АКТУАЛЬНЫЙ СТОК** ☔️\n\n"
    msg += f"⏰ *Обновлено: {time_info} МСК*\n\n"
    rarity_groups = {}
    for plant, stock in stock_data.items():
        rarity = PLANTS_RARITY.get(plant)
        rarity_groups.setdefault(rarity, []).append((plant, stock))
    for rarity in ["RARE","EPIC","LEGENDARY","MYTHIC","GODLY","SECRET"]:
        if rarity in rarity_groups:
            msg += f"🌟 **{rarity}**\n"
            for plant, stock in rarity_groups[rarity]:
                emoji = PLANTS_EMOJI.get(plant, "🌱")
                msg += f"├─ {emoji} {plant} ×{stock}\n"
            msg += "\n"
    msg += "⚡ Успей приобрести!\n\n📢 Канал: @PlantsVersusBrainrotsSTOCK\n💬 Чат: @PlantsVersusBrainrotSTOCKCHAT"
    return msg

async def send_telegram_alert_to_all(message):
    users = await get_users()
    for chat_id in users:
        try:
            if await check_subscription(chat_id):
                await telegram_bot.send_message(chat_id=chat_id, text=message, parse_mode='Markdown')
            else:
                await remove_user(chat_id)
        except:
            await remove_user(chat_id)

def monitor_discord():
    last_message_id = None
    while True:
        try:
            message = get_latest_discord_message()
            if message:
                current_message_id = message['id']
                if current_message_id != last_message_id:
                    last_message_id = current_message_id
                    for embed in message.get('embeds', []):
                        if embed.get('title') == 'SEEDS SHOP RESTOCK!':
                            stock_data, time_info = extract_stock_info_from_embed(embed, message.get('timestamp'))
                            if stock_data:
                                telegram_message = create_telegram_message(stock_data, time_info, is_alert=True)
                                loop = asyncio.new_event_loop()
                                asyncio.set_event_loop(loop)
                                loop.run_until_complete(send_telegram_alert_to_all(telegram_message))
                                loop.close()
            time.sleep(10)
        except Exception as e:
            print(f"❌ Ошибка мониторинга: {e}")
            time.sleep(30)

# === HANDLERS ===
async def handle_button_click(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not await check_subscription(user_id):
        text, reply_markup = create_subscription_message()
        await update.message.reply_text(text, reply_markup=reply_markup)
        return
    await add_user(user_id)
    latest_message = get_latest_discord_message()
    if latest_message:
        for embed in latest_message.get('embeds', []):
            if embed.get('title') == 'SEEDS SHOP RESTOCK!':
                stock_data, time_info = extract_stock_info_from_embed(embed, latest_message.get('timestamp'))
                if stock_data:
                    telegram_message = create_telegram_message(stock_data, time_info)
                    await update.message.reply_text(telegram_message, reply_markup=keyboard, parse_mode='Markdown')
                    return
        await update.message.reply_text("📭 В последнем сообщении нет стока", reply_markup=keyboard)
    else:
        await update.message.reply_text("❌ Не удалось получить сообщение", reply_markup=keyboard)

async def start_command(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not await check_subscription(user_id):
        text, reply_markup = create_subscription_message()
        await update.message.reply_text("👋 Добро пожаловать!\n\n" + text, reply_markup=reply_markup)
        return
    await add_user(user_id)
    await update.message.reply_text("🤖 Бот для отслеживания стока Plants Vs Brainrots\n\n📊 Автоматически отслеживает обновления\n🔔 Присылает уведомления при новом стоке\n🎯 Нажми кнопку чтобы узнать текущий сток", reply_markup=keyboard)

async def handle_message(update: Update, context: ContextTypes.DEFAULT_TYPE):
    user_id = update.effective_user.id
    if not await check_subscription(user_id):
        text, reply_markup = create_subscription_message()
        await update.message.reply_text(text, reply_markup=reply_markup)
        return
    await add_user(user_id)
    if update.message.text == "🎯УЗНАТЬ СТОК🎯":
        await handle_button_click(update, context)
    else:
        await update.message.reply_text("Используй кнопку 🎯", reply_markup=keyboard)

def run_telegram_bot():
    telegram_app.add_handler(CommandHandler("start", start_command))
    telegram_app.add_handler(MessageHandler(filters.TEXT & ~filters.COMMAND, handle_message))
    telegram_app.add_handler(CallbackQueryHandler(lambda u,c: None, pattern="check_subscription"))
    telegram_app.run_polling()

def main():
    loop = asyncio.get_event_loop()
    loop.run_until_complete(init_db())
    discord_thread = threading.Thread(target=monitor_discord, daemon=True)
    discord_thread.start()
    run_telegram_bot()

if __name__ == "__main__":
    main()
