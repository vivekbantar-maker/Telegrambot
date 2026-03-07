import requests
import time
import threading
import telebot
import uuid
import os
import random
from datetime import datetime, timedelta
from telebot import types
from tenacity import retry, stop_after_attempt, wait_fixed

# ===============================================================
# 1. CONFIGURATION (Apna Token Yahan Dalein)
# ===============================================================
TOKEN = "8391885535:AAHNB4jIGknJmAA2a7pwvshRYp4yZZah6oE"
ADMIN_PASS = "VVVOP786" 
API_URL = "https://draw.ar-lottery01.com/WinGo/WinGo_30S/GetHistoryIssuePage.json?ts={}"
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 10)",
    "Referer": "https://hgnice.biz"
}

bot = telebot.TeleBot(TOKEN)

# Databases
keys_db = {}           
active_sessions = {}    
running_loops = {}      
last_predictions = {}
user_state = {} 

# === STRATEGY DATABASE (Aapka Diya Hua Logic) ===
PATTERN_DB = [
    {"initial": "B B B B", "thinks": ["S","S","B","S"], "reality": ["B","B","S","B"]},
    {"initial": "B S B S", "thinks": ["B","B","S","B"], "reality": ["S","B","S","B"]},
    {"initial": "S S S S", "thinks": ["B","B","S","B"], "reality": ["S","S","B","S"]},
    {"initial": "B B S S", "thinks": ["B","S","B","B"], "reality": ["S","B","B","S"]},
    {"initial": "S B S B", "thinks": ["S","S","B","S"], "reality": ["B","S","B","S"]},
    {"initial": "B S S B", "thinks": ["S","B","S","B"], "reality": ["B","S","B","S"]},
    {"initial": "S B B S", "thinks": ["B","B","S","B"], "reality": ["S","B","S","B"]},
    {"initial": "B S S S", "thinks": ["B","B","S","B"], "reality": ["S","B","S","B"]},
    {"initial": "S B B B", "thinks": ["S","S","B","B"], "reality": ["B","S","B","S"]},
    {"initial": "S S B B", "thinks": ["S","B","S","B"], "reality": ["B","S","B","S"]},
    {"initial": "B B B S", "thinks": ["B","B","S","B"], "reality": ["S","B","B","S"]},
    {"initial": "S S S B", "thinks": ["S","B","S","B"], "reality": ["B","S","B","S"]},
    {"initial": "B S B B", "thinks": ["S","B","S","B"], "reality": ["B","S","B","S"]},
    {"initial": "S B S S", "thinks": ["B","S","B","S"], "reality": ["S","B","S","B"]},
    {"initial": "B B S B", "thinks": ["B","S","B","S"], "reality": ["S","B","S","B"]},
]

# ===============================================================
# 2. CORE LOGIC FUNCTIONS
# ===============================================================
def get_type(num):
    try: return 'B' if int(num) >= 5 else 'S'
    except: return None

@retry(stop=stop_after_attempt(3), wait=wait_fixed(2))
def fetch_data():
    ts = int(time.time() * 1000)
    resp = requests.get(API_URL.format(ts), headers=HEADERS, timeout=8)
    return resp.json().get("data", {}).get("list", [])

def get_prediction(data_list, chat_id):
    if chat_id not in user_state:
        user_state[chat_id] = {'current_pattern': None, 'index': 0, 'side': None}
    
    u = user_state[chat_id]
    size_seq = [get_type(x['number']) for x in reversed(data_list[:50]) if get_type(x['number'])]
    
    if len(size_seq) < 5: return "SKIP", 0, "Wait for Data"

    last4 = " ".join(size_seq[-4:])

    # CASE 1: Continue Sequence (Step 2, 3, 4)
    if u['current_pattern'] and u['index'] < 4:
        side = u['side']
        pred_char = u['current_pattern'][side][u['index']]
        prediction = "BIG" if pred_char == "B" else "SMALL"
        confidence = [90, 80, 70, 60][u['index']]
        return prediction, confidence, f"STEP {u['index']+1}/4"

    # CASE 2: Match New Pattern
    matched = next((p for p in PATTERN_DB if p["initial"] == last4), None)
    if not matched:
        user_state[chat_id] = {'current_pattern': None, 'index': 0, 'side': None}
        return "SKIP", 0, "Searching Pattern..."

    # CASE 3: Decision Thinks vs Reality
    t_wins, r_wins = 0, 0
    for i in range(5, len(size_seq)-4):
        if " ".join(size_seq[i-4:i]) == last4:
            actual_next = size_seq[i:i+4]
            for j in range(min(len(actual_next), 4)):
                if actual_next[j] == matched["thinks"][j]: t_wins += 1
                if actual_next[j] == matched["reality"][j]: r_wins += 1

    u['side'] = "thinks" if t_wins >= r_wins else "reality"
    u['current_pattern'] = matched
    u['index'] = 0
    
    pred_char = matched[u['side']][0]
    return ("BIG" if pred_char == "B" else "SMALL"), 98, f"NEW {u['side'].upper()}"

# ===============================================================
# 3. BACKGROUND WORKER
# ===============================================================
def prediction_loop(chat_id):
    seen_periods = set()
    bot.send_message(chat_id, "🚀 **Vvvop Engine Started!**\nAnalyzing Human vs Reality Patterns...")
    
    while running_loops.get(chat_id):
        if datetime.now() > active_sessions[chat_id]["expiry"]:
            bot.send_message(chat_id, "🛑 **LICENSE EXPIRED!**")
            running_loops[chat_id] = False
            break

        try:
            data = fetch_data()
            if data:
                curr = data[0]
                period = curr["issueNumber"]
                actual_num = curr["number"]
                actual_bs = "BIG" if int(actual_num) >= 5 else "SMALL"

                # Result Handler (WIN/LOSS)
                if chat_id in last_predictions and last_predictions[chat_id]["period"] == period:
                    pred = last_predictions[chat_id]
                    is_win = (pred["bs"] == actual_bs)
                    status_emoji = "✅ WIN" if is_win else "❌ LOSS"
                    
                    bot.send_message(chat_id, f"📊 *Period {period} Result*: `{actual_num} ({actual_bs})`\nStatus: *{status_emoji}*", parse_mode="Markdown")
                    
                    if is_win:
                        user_state[chat_id]['index'] += 1
                        if user_state[chat_id]['index'] >= 4: # Pattern Completed
                            user_state[chat_id] = {'current_pattern': None, 'index': 0, 'side': None}
                    else: # RESET ON LOSS
                        user_state[chat_id] = {'current_pattern': None, 'index': 0, 'side': None}
                    del last_predictions[chat_id]

                # Next Period Signal
                if period not in seen_periods:
                    seen_periods.add(period)
                    next_p = str(int(period) + 1)
                    bs, conf, mode = get_prediction(data, chat_id)
                    
                    if bs != "SKIP":
                        last_predictions[chat_id] = {"period": next_p, "bs": bs}
                        bot.send_message(chat_id, f"🎯 **SIGNAL**: `{next_p}`\n✨ Predict: **{bs}**\n📈 Confidence: `{conf}%`\n🔍 Mode: `{mode}`", parse_mode="Markdown")
            
            time.sleep(3)
        except Exception: time.sleep(5)

# ===============================================================
# 4. TELEGRAM UI & ADMIN (5m, 10m ADDED)
# ===============================================================
@bot.message_handler(commands=['start'])
def start_cmd(message):
    markup = types.ReplyKeyboardMarkup(resize_keyboard=True, row_width=2)
    markup.add("🔑 License Start", "🛑 Stop", "📊 Status", "🔨 Create Key (Admin)")
    bot.send_message(message.chat.id, "💎 **Vvvop Premium Bot**\nHuman Thinks vs Reality Strategy", reply_markup=markup)

@bot.message_handler(func=lambda m: m.text == "🔨 Create Key (Admin)")
def admin_auth(message):
    msg = bot.send_message(message.chat.id, "🔐 Admin Password:")
    bot.register_next_step_handler(msg, process_admin)

def process_admin(message):
    if message.text == ADMIN_PASS:
        btn = types.InlineKeyboardMarkup(row_width=2)
        btn.add(
            types.InlineKeyboardButton("5 Min", callback_data="gk_5"),
            types.InlineKeyboardButton("10 Min", callback_data="gk_10"),
            types.InlineKeyboardButton("30 Min", callback_data="gk_30"),
            types.InlineKeyboardButton("1 Day", callback_data="gk_1440")
        )
        bot.send_message(message.chat.id, "✅ Select Key Duration:", reply_markup=btn)
    else: bot.send_message(message.chat.id, "❌ Wrong Password")

@bot.callback_query_handler(func=lambda call: call.data.startswith("gk_"))
def generate_key(call):
    mins = int(call.data.split("_")[1])
    key = "VVVOP-" + str(uuid.uuid4())[:6].upper()
    keys_db[key] = {"duration": mins}
    bot.send_message(call.message.chat.id, f"🔑 Key: `{key}`\nDuration: `{mins} Min`", parse_mode="Markdown")

@bot.message_handler(func=lambda m: m.text == "🔑 License Start")
def lic_flow(message):
    if message.chat.id in active_sessions and datetime.now() < active_sessions[message.chat.id]["expiry"]:
        running_loops[message.chat.id] = True
        threading.Thread(target=prediction_loop, args=(message.chat.id,), daemon=True).start()
        return
    msg = bot.send_message(message.chat.id, "Enter License Key:")
    bot.register_next_step_handler(msg, activate_key)

def activate_key(message):
    key = message.text.strip()
    if key in keys_db:
        dur = keys_db[key]["duration"]
        expiry = datetime.now() + timedelta(minutes=dur)
        active_sessions[message.chat.id] = {"expiry": expiry}
        running_loops[message.chat.id] = True
        bot.send_message(message.chat.id, f"✅ Activated! Valid until: `{expiry.strftime('%H:%M:%S')}`")
        threading.Thread(target=prediction_loop, args=(message.chat.id,), daemon=True).start()
        del keys_db[key]
    else: bot.send_message(message.chat.id, "❌ Invalid Key")

@bot.message_handler(func=lambda m: m.text == "🛑 Stop")
def stop_all(message):
    running_loops[message.chat.id] = False
    bot.send_message(message.chat.id, "🛑 Prediction Stopped.")

if __name__ == "__main__":
    print("Bot is alive...")
    bot.infinity_polling()
