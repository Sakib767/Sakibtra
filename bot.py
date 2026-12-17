# bot.py — Kick Bot v5.24 (Live End → Immediate Stop + End Message Guaranteed)
import os
import re
import hmac
import sys
import hashlib
import asyncio
import random
import time
from collections import deque
from datetime import datetime
from functools import lru_cache
from urllib.parse import quote, unquote

from aiohttp import web
from telegram import Update, InlineKeyboardButton, InlineKeyboardMarkup
from telegram.ext import (
    ApplicationBuilder, CommandHandler,
    CallbackQueryHandler, MessageHandler, filters,
    ContextTypes,
)

from config import (
    BOT_TOKEN, ADMIN_CHAT_ID, EXTRA_ADMINS,
    MAX_ACCOUNTS, MAX_MESSAGES, MAX_CHANNELS,
    LIVE_CHECK_INTERVAL, LIVE_CHECK_ENABLED,
    HEALTH_TEST_CHANNEL, HEALTH_TEST_CHATROOM_ID,
    CUSTOM_SEND_MIN_DELAY, CUSTOM_SEND_MAX_DELAY,
    is_admin_user,
    SPECIAL_BLOCK_SECONDS, SPECIAL_MESSAGE_COOLDOWN, SPECIAL_MAX_MESSAGES,
)
from accounts import (
    load_accounts, get_account, add_account, remove_account,
    remove_all_accounts, count_accounts,
    pause_account, resume_account, pause_all_accounts,
    resume_all_accounts, get_active_accounts, get_paused_count,
    update_account_session, rename_account, is_paused,
    set_stake_username, get_stake_username,
    set_ticket_paused, is_ticket_paused, get_ticket_accounts,
    set_addy_name, get_addy_name, get_all_addy_names,
)
from messages import (
    load_messages, add_message, remove_message_by_index,
    clear_messages, random_message, count_messages,
    load_custom_commands, add_custom_command, remove_custom_command,
    clear_custom_commands, count_custom_commands,
)
from stats import (
    record_message, get_account_stats, get_today_stats,
    get_global_summary, clear_stats,
)
from delay_config import (
    load_mode, save_mode, get_delay_range, get_mode_info,
    DELAY_PRESETS,
)
from health import (
    check_all_accounts_with_delay,
    get_health, get_all_health, clear_health,
)
from channels import (
    load_channels, add_channel, remove_channel_by_id,
    count_channels, get_channel_by_id, clear_channels,
    is_auto_live_enabled, toggle_auto_live, get_auto_live_channel,
    list_auto_live_channels,
    get_channel_delay, set_channel_delay, clear_channel_delay,
    has_custom_delay,
    get_delay_mode, set_delay_mode, toggle_delay_mode,
    sync_to_worker, get_worker_channels,
    get_account_mode, set_account_mode, toggle_account_mode,
    get_selected_accounts, set_selected_accounts, toggle_selected_account,
    get_message_mode, set_message_mode, toggle_message_mode,
)
from follow import follow_channel
from kick import send_kick_message
from backup import (
    save_backup, restore_backup, auto_backup_loop,
)
from events import (
    log_event, get_events, clear_events, count_events,
    format_events,
)
from settings import (
    load_settings, get_setting, set_setting,
    get_notification_mode, set_notification_mode, cycle_notification_mode,
    is_antiban_enabled, toggle_antiban,
    is_schedule_enabled, set_schedule, get_schedule_status,
    is_within_schedule,
)
from custom_send import (
    load_target_channel, save_target_channel, clear_target_channel,
    send_command_to_all,
)
from ip_tracker import (
    now_str, get_render_ip, log_ip,
    get_ip_log_summary, get_last_ip, detect_ip_change,
)
from curl_parser import (
    parse_curl, parse_curl_with_name, extract_account_name,
)
from triggers import *
import special as sp


# ==================== CONSTANTS ====================

LINE = "━━━━━━━━━━━━━━━━━━━━━"
PENDING_TTL = 300
CALLBACK_DATA_MAX = 64
MSG_TEXT_MAX = 4000
TRIGGER_COOLDOWN = 10        
TRIGGER_TAIL = 20            
PROGRESS_TAIL = 10           
BOT_STATUS_MAX_CHARS = 3500  

GLOBAL_EMOTES = [
    "[emote:4147910:BBoomer]", "[emote:4147900:catKISS]", "[emote:4147914:duckPls]",
    "[emote:37226:KEKW]", "[emote:37227:peepoHappy]", "[emote:37228:peepoSad]",
    "[emote:37231:widepeepoHappy]", "[emote:39629:catJAM]", "[emote:5756671:GIGACHAD]",
    "[emote:37234:Prayge]",
]

FAST_EMOTES = {
    "[emote:5757560:classybeefAsteak]", "[emote:5757562:classybeefAgoldensteak]",
    "[emote:5791909:classybeefAfullmenu]", "[emote:5757557:classybeefAdiamondsteak]",
}

_NAME_RE = re.compile(r"^[A-Za-z0-9 _\-.]+$")
_SLUG_RE = re.compile(r"[^a-z0-9]+")

try:
    CMD_DELAY = {
        "min": float(get_setting("cmd_delay_min", 1.0)),
        "max": float(get_setting("cmd_delay_max", 3.0)),
        "label": str(get_setting("cmd_delay_label", "1-3s")),
    }
    TRIGGER_ENABLED = bool(get_setting("trigger_enabled", True))
    TRIGGER_DELAY = {
        "value": float(get_setting("trigger_delay_value", 0.5)),
        "label": str(get_setting("trigger_delay_label", "0.5s")),
    }
except Exception:
    CMD_DELAY = {"min": 1.0, "max": 3.0, "label": "1-3s"}
    TRIGGER_ENABLED = True
    TRIGGER_DELAY = {"value": 0.5, "label": "0.5s"}

# ==================== HELPERS ====================

def bold(text: str) -> str:
    normal = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789"
    bolded = (
        "𝐀𝐁𝐂𝐃𝐄𝐅𝐆𝐇𝐈𝐉𝐊𝐋𝐌𝐍𝐎𝐏𝐐𝐑𝐒𝐓𝐔𝐕𝐖𝐗𝐘𝐙"
        "𝐚𝐛𝐜𝐝𝐞𝐟𝐠𝐡𝐢𝐣𝐤𝐥𝐦𝐧𝐨𝐩𝐪𝐫𝐬𝐭𝐮𝐯𝐰𝐱𝐲𝐳"
        "𝟎𝟏𝟐𝟑𝟒𝟓𝟔𝟕𝟖𝟗"
    )
    return "".join(bolded[normal.find(c)] if normal.find(c) != -1 else c for c in text)

def name_to_slug(name: str) -> str:
    s = (name or "").lower().strip()
    s = _SLUG_RE.sub("-", s)
    return s.strip("-")

def _msg_hash(m: str) -> str:
    return hashlib.md5((m or "").encode("utf-8")).hexdigest()[:10]

def _cmd_hash(c: str) -> str:
    return hashlib.md5((c or "").encode("utf-8")).hexdigest()[:10]

def _truncate(text: str, limit: int = MSG_TEXT_MAX) -> str:
    if text is None: return ""
    if len(text) <= limit: return text
    return text[:limit - 20] + "\n... [truncated]"

async def safe_edit(query, text, kb=None):
    try: await query.edit_message_text(_truncate(text), reply_markup=kb)
    except Exception: pass

async def safe_answer(query, text="", show_alert=False):
    try: await query.answer(text, show_alert=show_alert)
    except Exception: pass

async def safe_send(bot, chat_id, text, kb=None):
    try: return await bot.send_message(chat_id=chat_id, text=_truncate(text), reply_markup=kb)
    except Exception: return None

def _managed_task(coro, label="task"):
    task = asyncio.create_task(coro)
    def _on_done(t):
        try:
            exc = t.exception()
            if exc: print(f"[{label}] unhandled: {exc}")
        except (asyncio.CancelledError, Exception):
            pass
    task.add_done_callback(_on_done)
    return task

@lru_cache(maxsize=1)
def _extra_admins_cached():
    if not EXTRA_ADMINS: return ()
    if isinstance(EXTRA_ADMINS, str):
        return tuple(int(p) for p in EXTRA_ADMINS.split(",") if p.strip().isdigit())
    if isinstance(EXTRA_ADMINS, (list, tuple, set)):
        return tuple(int(p) for p in EXTRA_ADMINS if str(p).isdigit())
    return ()

def is_admin(update: Update) -> bool:
    user = update.effective_user
    if user is None: return False
    return user.id == ADMIN_CHAT_ID or user.id in _extra_admins_cached()

def is_admin_cb(query) -> bool:
    user = query.from_user
    if user is None: return False
    return user.id == ADMIN_CHAT_ID or user.id in _extra_admins_cached()

def is_valid_name(name: str, max_len: int = 30) -> bool:
    if not name or len(name) > max_len or len(name) < 1: return False
    return bool(_NAME_RE.fullmatch(name))


# ========== PER-CHANNEL INDEPENDENT TASKS ==========

AUTO_TASK = {
    "tasks": {}, "channel_state": {}, "live_status": {},
    "last_start_click": 0.0, "last_stop_click": 0.0,
    "shuffle_by_channel": {},
}

SPECIAL_TASK = {
    "tasks": {},
    "states": {},
}

PENDING = {}
TRIGGER_LOCK = {}
BOT_INSTANCE = None

def is_running() -> bool: return len(AUTO_TASK["tasks"]) > 0

def is_channel_running(ch_id: int) -> bool:
    task = AUTO_TASK["tasks"].get(ch_id)
    if task is None: return False
    if task.done():
        AUTO_TASK["tasks"].pop(ch_id, None)
        return False
    return True

def get_channel_state(ch_id: int) -> dict:
    if ch_id not in AUTO_TASK["channel_state"]:
        AUTO_TASK["channel_state"][ch_id] = {
            "current_account": None, "last_sent": None,
            "next_delay": 0, "started_at": None,
        }
    return AUTO_TASK["channel_state"][ch_id]

def _cleanup_task(ch_id: int, task):
    if AUTO_TASK["tasks"].get(ch_id) is not task: return
    AUTO_TASK["tasks"].pop(ch_id, None)
    state = AUTO_TASK["channel_state"].get(ch_id)
    if state:
        state["current_account"] = None
        state["next_delay"] = 0

def start_channel_loop(bot, chat_id: int, chatroom_id: int) -> bool:
    existing = AUTO_TASK["tasks"].get(chatroom_id)
    if existing is not None and not existing.done(): return False
    if existing is not None: AUTO_TASK["tasks"].pop(chatroom_id, None)

    state = get_channel_state(chatroom_id)
    state["started_at"] = datetime.now().isoformat(timespec="seconds")
    task = asyncio.create_task(channel_loop(bot, chat_id, chatroom_id))
    AUTO_TASK["tasks"][chatroom_id] = task
    task.add_done_callback(lambda t, cid=chatroom_id: _cleanup_task(cid, t))
    return True

def stop_channel_loop(chatroom_id: int) -> bool:
    task = AUTO_TASK["tasks"].pop(chatroom_id, None)
    if task is None: return False
    try: task.cancel()
    except Exception: pass
    state = get_channel_state(chatroom_id)
    state["current_account"] = None
    state["next_delay"] = 0
    return True

def stop_all_loops():
    for ch_id in list(AUTO_TASK["tasks"].keys()):
        stop_channel_loop(ch_id)

# ==================== SPECIAL LOOP CONTROL ====================

def is_special_running(chatroom_id: int = None) -> bool:
    if chatroom_id is not None:
        t = SPECIAL_TASK["tasks"].get(chatroom_id)
        if t is None: return False
        if t.done():
            SPECIAL_TASK["tasks"].pop(chatroom_id, None)
            return False
        return True
    for cid in list(SPECIAL_TASK["tasks"].keys()):
        t = SPECIAL_TASK["tasks"].get(cid)
        if t is None or t.done():
            SPECIAL_TASK["tasks"].pop(cid, None)
    return len(SPECIAL_TASK["tasks"]) > 0

def start_special_loop(bot, chat_id, chatroom_id):
    if is_special_running(chatroom_id): return False
    task = asyncio.create_task(special_loop(bot, chat_id, chatroom_id))
    SPECIAL_TASK["tasks"][chatroom_id] = task
    def _cleanup(t):
        if SPECIAL_TASK["tasks"].get(chatroom_id) is t:
            SPECIAL_TASK["tasks"].pop(chatroom_id, None)
    task.add_done_callback(_cleanup)
    return True

def stop_special_loop(chatroom_id: int = None):
    if chatroom_id is not None:
        t = SPECIAL_TASK["tasks"].pop(chatroom_id, None)
        if t is not None:
            try: t.cancel()
            except Exception: pass
        if chatroom_id in SPECIAL_TASK["states"]:
            _reset_special_state(False, chatroom_id)
        return t is not None
    else:
        for cid in list(SPECIAL_TASK["tasks"].keys()):
            t = SPECIAL_TASK["tasks"].pop(cid, None)
            if t is not None:
                try: t.cancel()
                except Exception: pass
        for cid in list(SPECIAL_TASK["states"].keys()):
            _reset_special_state(False, cid)
        return True

def get_special_state(chatroom_id: int) -> dict:
    if chatroom_id not in SPECIAL_TASK["states"]:
        SPECIAL_TASK["states"][chatroom_id] = {
            "started_at": None, "is_live": False, "sent": 0, "failed": 0,
            "last_msg": None, "last_at": None, "current_block": 0,
            "next_in": 0, "timer_text": "Offline",
        }
    state = SPECIAL_TASK["states"][chatroom_id]
    if state.get("is_live"):
        task = SPECIAL_TASK["tasks"].get(chatroom_id)
        if task is None or task.done():
            state["is_live"] = False
            state["timer_text"] = "Offline"
            state["next_in"] = 0
            state["current_block"] = 0
    return state

def _reset_special_state(is_live: bool, chatroom_id: int):
    SPECIAL_TASK["states"][chatroom_id] = {
        "started_at": time.time() if is_live else None,
        "is_live": is_live, "sent": 0, "failed": 0,
        "last_msg": None, "last_at": None, "current_block": 0,
        "next_in": 0, "timer_text": "Waiting..." if is_live else "Offline",
    }


# ==================== KEYBOARDS ====================

def main_menu_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("▶️ Start All", callback_data="menu_start"),
         InlineKeyboardButton("⏹️ Stop All", callback_data="menu_stop")],
        [InlineKeyboardButton("👤 Accounts", callback_data="menu_accounts"),
         InlineKeyboardButton("💬 Messages", callback_data="menu_messages")],
        [InlineKeyboardButton("📢 Channels", callback_data="menu_channels"),
         InlineKeyboardButton("⏱ Delay Mode", callback_data="menu_delay")],
        [InlineKeyboardButton("📤 Manual Send", callback_data="menu_manual"),
         InlineKeyboardButton("🚀 Custom Send", callback_data="menu_custom")],
        [InlineKeyboardButton("👥 Follow All", callback_data="menu_follow"),
         InlineKeyboardButton("🩺 Health", callback_data="menu_health")],
        [InlineKeyboardButton("📊 Stats", callback_data="menu_stats"),
         InlineKeyboardButton("📜 Events", callback_data="menu_events")],
        [InlineKeyboardButton("📡 Auto Trigger", callback_data="menu_trigger")],
        [InlineKeyboardButton("⭐ Special", callback_data="menu_special")],
        [InlineKeyboardButton("🟢 Bot Status", callback_data="menu_bot_status")],
        [InlineKeyboardButton("⚙️ Settings", callback_data="menu_settings"),
         InlineKeyboardButton("❌ Close", callback_data="menu_close")],
    ])

def manual_menu_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📤 Send from All Accounts", callback_data="manual_all")],
        [InlineKeyboardButton("📩 Send from One Account", callback_data="manual_one")],
        [InlineKeyboardButton("🔙 Back", callback_data="menu_back")],
    ])

def accounts_kb():
    accs = load_accounts()
    rows = []
    row = []
    for i, a in enumerate(accs, 1):
        paused_marker = "⏸ " if a.get("paused", False) else ""
        stake_marker = " 💎" if a.get("stake_username") else ""
        addy_marker = " 🏷" if a.get("addy_name") else ""
        display_name = a['name'] if len(a['name']) <= 12 else a['name'][:10] + ".."
        row.append(InlineKeyboardButton(
            f"{paused_marker}{i}. {display_name}{stake_marker}{addy_marker}",
            callback_data=f"acc_view:{a['name']}",
        ))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row: rows.append(row)
    if len(accs) < MAX_ACCOUNTS:
        rows.append([InlineKeyboardButton("➕ Add Account", callback_data="acc_add")])
    if accs:
        rows.append([
            InlineKeyboardButton("⏸ Pause All", callback_data="acc_pause_all"),
            InlineKeyboardButton("▶️ Resume All", callback_data="acc_resume_all"),
        ])
    rows.append([
        InlineKeyboardButton("📊 Stats", callback_data="menu_stats"),
        InlineKeyboardButton("🗑️ Clear All", callback_data="acc_clearall_confirm"),
    ])
    rows.append([InlineKeyboardButton("🔙 Back", callback_data="menu_back")])
    return InlineKeyboardMarkup(rows)

def manual_one_accounts_kb():
    accs = load_accounts()
    rows = []
    row = []
    for i, a in enumerate(accs, 1):
        display_name = a['name'] if len(a['name']) <= 12 else a['name'][:10] + ".."
        row.append(InlineKeyboardButton(f"📩 {i}. {display_name}", callback_data=f"manual_one_acc:{a['name']}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row: rows.append(row)
    rows.append([InlineKeyboardButton("🔙 Back", callback_data="menu_manual")])
    return InlineKeyboardMarkup(rows)

def manual_channel_kb(prefix: str):
    chans = load_channels()
    rows = [[InlineKeyboardButton(f"📢 {i}. {c['name']}", callback_data=f"{prefix}:{c['chatroom_id']}")] for i, c in enumerate(chans, 1)]
    rows.append([InlineKeyboardButton("🔙 Back", callback_data="menu_manual")])
    return InlineKeyboardMarkup(rows)

def manual_channel_kb_with_account(prefix: str, account_name: str):
    chans = load_channels()
    rows = []
    for i, c in enumerate(chans, 1):
        rows.append([InlineKeyboardButton(f"📢 {i}. {c['name']}", callback_data=f"{prefix}:{c['chatroom_id']}:{account_name}")])
    rows.append([InlineKeyboardButton("🔙 Back", callback_data="menu_manual")])
    return InlineKeyboardMarkup(rows)

def account_detail_kb(name: str):
    acc = get_account(name)
    paused = acc.get("paused", False) if acc else False
    stake = acc.get("stake_username", "") if acc else ""
    addy = acc.get("addy_name", "") if acc else ""

    stake_label = f"💎 Stake: {stake}" if stake else "💎 Set Stake Username"
    addy_label = f"🏷 Addy: {addy[:15]}..." if addy else "🏷 Set Addy Name"

    buttons = [
        [InlineKeyboardButton("📊 View Stats", callback_data=f"stat_view:{name}")],
        [InlineKeyboardButton(stake_label, callback_data=f"acc_set_stake:{name}")],
        [InlineKeyboardButton(addy_label, callback_data=f"acc_set_addy:{name}")],
        [InlineKeyboardButton("🔄 Update Session", callback_data=f"acc_update_session:{name}")],
        [InlineKeyboardButton("✏️ Update Name", callback_data=f"acc_rename:{name}")],
    ]
    if paused:
        buttons.append([InlineKeyboardButton("▶️ Resume Account", callback_data=f"acc_resume:{name}")])
    else:
        buttons.append([InlineKeyboardButton("⏸ Pause Account", callback_data=f"acc_pause:{name}")])
    buttons.append([InlineKeyboardButton("🗑️ Remove Account", callback_data=f"acc_remove_confirm:{name}")])
    buttons.append([InlineKeyboardButton("🔙 Back to Accounts", callback_data="menu_accounts")])
    return InlineKeyboardMarkup(buttons)


# ==================== RENDERERS ====================

def render_main_menu():
    accs = load_accounts()
    msgs = load_messages()
    total_msgs = sum(len(v) for v in msgs.values() if isinstance(v, list))
    chans = load_channels()
    auto_channels = list_auto_live_channels()
    running_channels = [c for c in auto_channels if is_channel_running(c["chatroom_id"])]
    paused_count = get_paused_count()
    mode, preset = get_mode_info()

    status = f"🟢 Running ({len(running_channels)} channels)" if is_running() else "🔴 Stopped"
    trigger_status = "🟢 ON" if TRIGGER_ENABLED else "🔴 OFF"

    if not auto_channels:
        auto_block = "  ▸ Auto Live : ❌ None\n"
    else:
        auto_block = ""
        shown = auto_channels[:5]
        for c in shown:
            ch_id = c["chatroom_id"]
            is_live = AUTO_TASK["live_status"].get(ch_id)
            is_run = is_channel_running(ch_id)
            run_icon = "▶️" if is_run else "⏸"
            live_icon = "🔴" if is_live is True else ("⚫" if is_live is False else "⚪")
            auto_block += f"  {run_icon}{live_icon} #{c['name']}\n"
        if len(auto_channels) > 5:
            auto_block += f"  ... and {len(auto_channels) - 5} more\n"

    paused_line = f"  ▸ Paused    : ⏸ {paused_count}\n" if paused_count > 0 else ""

    return (
        f"👋  {bold('KICK  BOT')}  v5.24\n"
        f"{LINE}\n\n"
        f"  ▸ Status    : {status}\n"
        f"{auto_block}"
        f"  ▸ Accounts  : {len(accs)}/{MAX_ACCOUNTS}\n"
        f"{paused_line}"
        f"  ▸ Channels  : {len(chans)}/{MAX_CHANNELS}\n"
        f"  ▸ Messages  : {total_msgs}\n"
        f"  ▸ Trigger   : {trigger_status}\n"
        f"  ▸ Delay     : {preset['icon']} {preset['label']}\n\n"
        f"👇 Button থেকে select করো:"
    )

def render_manual_menu():
    accs = load_accounts()
    chans = load_channels()
    return (
        f"📤  {bold('MANUAL  SEND')}\n"
        f"{LINE}\n\n"
        f"  ▸ Accounts  : {len(accs)}\n"
        f"  ▸ Channels  : {len(chans)}\n\n"
        f"  👇 কোন option চাও select করো:"
    )

def render_manual_all_prompt():
    return f"📤  {bold('SEND  FROM  ALL')}\n{LINE}\n\n  👇 Channel select করো:"

def render_manual_one_account_prompt():
    return f"📩  {bold('SEND  FROM  ONE')}\n{LINE}\n\n  👇 Account select করো:"

def render_manual_one_channel_prompt(account_name: str):
    return (
        f"📩  {bold('SEND  FROM  ONE')}\n{LINE}\n\n"
        f"  ▸ Account : {account_name}\n\n"
        f"  👇 Channel select করো:"
    )

def render_accounts():
    accs = load_accounts()
    if not accs:
        return f"👤  {bold('ACCOUNTS')}\n{LINE}\n\n  ❌ No accounts yet"
    paused = get_paused_count()
    stake_set = sum(1 for a in accs if a.get("stake_username"))
    addy_set = sum(1 for a in accs if a.get("addy_name"))
    paused_info = f"  ▸ Paused : ⏸ {paused}\n" if paused > 0 else ""
    return (
        f"👤  {bold('ACCOUNTS')}  ({len(accs)}/{MAX_ACCOUNTS})\n"
        f"{LINE}\n"
        f"{paused_info}"
        f"  ▸ Stake set: 💎 {stake_set}/{len(accs)}\n"
        f"  ▸ Addy set : 🏷 {addy_set}/{len(accs)}\n\n"
        f"  Click করে details দেখো"
    )

def render_account_detail(name: str):
    acc = get_account(name)
    if not acc:
        return "❌ Account not found"
    added = (acc.get("added_at") or "—").replace("T", " ")
    updated = acc.get("updated_at") or "—"
    if updated != "—": updated = updated.replace("T", " ")
    today = get_today_stats(name)
    overall = get_account_stats(name)
    h = get_health(name)
    paused = acc.get("paused", False)
    stake = acc.get("stake_username", "") or "—"
    addy = acc.get("addy_name", "") or "—"
    ticket_paused = acc.get("ticket_paused", False)

    if not h: health_line = "⚪ Not checked"
    elif h["ok"]: health_line = f"✅ {h['msg']}"
    else: health_line = f"❌ {h['msg']}"

    status_line = "⏸ Paused" if paused else "✅ Active"
    ticket_line = "⏸ Paused (Only Tickets)" if ticket_paused else "✅ Active (Tickets)"
    last_sent = (overall.get("last_sent") or "—")
    if isinstance(last_sent, str): last_sent = last_sent.replace("T", " ")

    return (
        f"👤  {bold('ACCOUNT  DETAIL')}\n{LINE}\n\n"
        f"  ▸ Name        : {acc['name']}\n"
        f"  ▸ Status      : {status_line}\n"
        f"  ▸ Ticket      : {ticket_line}\n"
        f"  ▸ Stake       : 💎 {stake}\n"
        f"  ▸ Addy        : 🏷 {addy}\n"
        f"  ▸ Added       : {added}\n"
        f"  ▸ Updated     : {updated}\n"
        f"  ▸ Health      : {health_line}\n\n"
        f"  {bold('TODAY')}\n"
        f"  ▸ Sent        : {today['sent']}\n"
        f"  ▸ Failed      : {today['failed']}\n\n"
        f"  {bold('TOTAL')}\n"
        f"  ▸ Sent        : {overall['total_sent']}\n"
        f"  ▸ Failed      : {overall['total_failed']}\n"
        f"  ▸ Last Sent   : {last_sent}"
    )

def render_messages(ch_name=None):
    if not ch_name:
        return (
            f"💬  {bold('MESSAGES  SELECT')}\n"
            f"{LINE}\n\n"
            f"  👇 কোন চ্যানেলের বা জেনারেল মেসেজ ম্যানেজ করতে চাও select করো:"
        )
    msgs_data = load_messages()
    if ch_name == "global":
        count = len(msgs_data.get("global", []))
        title = "GENERAL"
    else:
        count = len(msgs_data.get(ch_name.lower(), []))
        title = ch_name.upper()
    return (
        f"💬  {bold('MESSAGES')} — {title}\n"
        f"{LINE}\n\n"
        f"  ▸ Emotes    : {count}\n"
        f"  ▸ Commands  : {count_custom_commands()}\n\n"
        f"  🗑️ remove, ➕ add"
    )

def render_stats():
    summary = get_global_summary()
    return (
        f"📊  {bold('STATS  OVERVIEW')}\n{LINE}\n\n"
        f"  ▸ Total Accounts : {summary['accounts']}\n"
        f"  ▸ Total Sent     : {summary['total_sent']}\n"
        f"  ▸ Total Failed   : {summary['total_failed']}"
    )

def render_all_stats():
    accs = load_accounts()
    if not accs: return "❌ No accounts"
    lines = [f"📊  {bold('ALL  STATS')}", LINE, ""]
    for a in accs:
        name = a["name"]
        today = get_today_stats(name)
        total = get_account_stats(name)
        paused = "⏸ " if a.get("paused", False) else ""
        lines.append(
            f"  ▸ {paused}{bold(name)}\n"
            f"      Today: {today['sent']} / Fail: {today['failed']}\n"
            f"      Total: {total['total_sent']} / Fail: {total['total_failed']}\n"
        )
    return "\n".join(lines)

def render_delay_menu():
    mode, preset = get_mode_info()
    d_min, d_max, _ = get_delay_range()
    return (
        f"⏱  {bold('DELAY  MODE')}\n{LINE}\n\n"
        f"  ▸ Current  : {preset['icon']} {preset['label']}\n"
        f"  ▸ Range    : {d_min}-{d_max} seconds\n\n"
        f"  ⚡ Fast  : 25-30 seconds\n"
        f"  🐢 Slow  : 50-60 seconds\n"
        f"  🐌 V.Slow: 300-400 seconds"
    )

def render_health():
    accs = load_accounts()
    health = get_all_health()
    if not accs: return f"🩺  {bold('HEALTH')}\n{LINE}\n\n  ❌ No accounts"
    lines = [f"🩺  {bold('ACCOUNT  HEALTH')}", LINE, ""]
    active = 0; expired = 0; unknown = 0
    for a in accs:
        name = a["name"]
        h = health.get(name)
        if not h:
            icon = "⚪"; status = "Not checked"; unknown += 1
        elif h["ok"]:
            icon = "✅"; status = h["msg"]; active += 1
        else:
            icon = "❌"; status = h["msg"]; expired += 1
        lines.append(f"  {icon} {name}")
        lines.append(f"      {status}")
        lines.append("")
    lines.append(LINE)
    lines.append(f"  ✅ Active  : {active}")
    lines.append(f"  ❌ Dead    : {expired}")
    lines.append(f"  ⚪ Unknown : {unknown}")
    return "\n".join(lines)

def render_channels():
    chans = load_channels()
    auto_channels = list_auto_live_channels()
    if not chans: return f"📢  {bold('CHANNELS')}\n{LINE}\n\n  ❌ No channels"
    running_count = sum(1 for c in chans if is_channel_running(c["chatroom_id"]))
    return (
        f"📢  {bold('CHANNELS')}  ({len(chans)}/{MAX_CHANNELS})\n"
        f"{LINE}\n\n"
        f"  {bold('Auto Live ON')} : 📡 {len(auto_channels)}\n"
        f"  {bold('Running')}      : ▶️ {running_count}\n\n"
        f"  📡 = auto-live ON   ⏱ = custom delay   ▶️ = running\n\n"
        f"  Channel এ click → Toggle auto-live\n"
        f"  🟢 Auto Live ON থাকলে independent message যাবে\n"
        f"  🔄 Sync → Cloudflare Worker এ update"
    )

def render_channel_detail(chatroom_id: int):
    ch = get_channel_by_id(chatroom_id)
    if not ch: return "❌ Channel not found"
    added = (ch.get("added_at") or "—").replace("T", " ")
    is_special = sp.is_special_channel(chatroom_id)
    auto_live = is_auto_live_enabled(chatroom_id)
    if is_special: auto_status = "⭐ SPECIAL MODE (normal loop ignored)"
    else: auto_status = "✅ ON (Messages যাবে)" if auto_live else "❌ OFF (Messages যাবে না)"

    delay_mode = get_delay_mode(chatroom_id)
    custom = get_channel_delay(chatroom_id)
    if is_special: delay_line = "⭐ Special timer (1 msg per 5-min block)"
    elif delay_mode == "custom":
        delay_line = f"⏱ {custom[0]}-{custom[1]}s (CUSTOM)" if custom else f"⏱ CUSTOM (no value set)"
    else:
        d_min, d_max, _ = get_delay_range()
        delay_line = f"🌐 {d_min}-{d_max}s (GENERAL)"

    acc_mode = get_account_mode(chatroom_id)
    sel_accs = get_selected_accounts(chatroom_id)
    msg_mode = get_message_mode(chatroom_id)
    if acc_mode == "specific":
        acc_mode_text = f"👤 Specific ({len(sel_accs)} selected)"
    else:
        acc_mode_text = "👤 All Accounts"
    msg_mode_text = "💬 Custom (channel only)" if msg_mode == "custom" else "💬 All (global+channel)"

    live_st = AUTO_TASK["live_status"].get(chatroom_id, None)
    if live_st is True: live_line = "🔴 LIVE"
    elif live_st is False: live_line = "⚫ Offline"
    else: live_line = "⚪ Unknown"

    is_run = is_channel_running(chatroom_id)
    state = get_channel_state(chatroom_id)
    if is_special:
        sp_state = get_special_state(chatroom_id)
        if sp_state.get("is_live"):
            run_line = "⭐ Special loop running"
            if sp_state.get("next_in"): run_line += f"\n  ▸ Next      : {sp_state['next_in']}s"
        else: run_line = "⏸ Special idle"
    elif is_run:
        run_line = "▶️ Running"
        if state["current_account"]: run_line += f" — {state['current_account']}"
        if state["next_delay"] > 0: run_line += f"\n  ▸ Next      : {state['next_delay']}s"
        if state["last_sent"]:
            ls = state["last_sent"]
            run_line += f"\n  ▸ Last      : {ls['emote']} ({ls.get('at', '—')})"
    else: run_line = "⏸ Not running"

    return (
        f"📢  {bold('CHANNEL  DETAIL')}\n{LINE}\n\n"
        f"  ▸ Name        : {ch['name']}\n"
        f"  ▸ Chatroom ID : {ch['chatroom_id']}\n"
        f"  ▸ Slug        : {name_to_slug(ch['name'])}\n"
        f"  ▸ Added       : {added}\n"
        f"  ▸ Auto Live   : {auto_status}\n"
        f"  ▸ Delay       : {delay_line}\n"
        f"  ▸ Account Mode: {acc_mode_text}\n"
        f"  ▸ Message Mode: {msg_mode_text}\n"
        f"  ▸ Stream      : {live_line}\n"
        f"  ▸ Loop        : {run_line}"
    )

def render_follow_menu():
    accs = load_accounts()
    chans = load_channels()
    return (
        f"👥  {bold('FOLLOW  ALL')}\n{LINE}\n\n"
        f"  ▸ Accounts  : {len(accs)}\n"
        f"  ▸ Channels  : {len(chans)}\n\n"
        f"  👇 কোন channel এ follow করতে চাও select করো:"
    )

def render_settings_menu():
    notif = get_notification_mode()
    antiban = "ON ✅" if is_antiban_enabled() else "OFF ❌"
    sched = get_schedule_status()
    sched_str = f"ON ({sched['start']}:00-{sched['end']}:00)" if sched["enabled"] else "OFF"
    return (
        f"⚙️  {bold('SETTINGS')}\n{LINE}\n\n"
        f"  ▸ Notification : {notif.upper()}\n"
        f"  ▸ Anti-ban     : {antiban}\n"
        f"  ▸ Schedule     : {sched_str}\n\n"
        f"  👇 Setting select করো:"
    )

def render_ip_status():
    summary = get_ip_log_summary()
    change = detect_ip_change()
    if not summary.get("total"): return f"🌐  {bold('IP  STATUS')}\n{LINE}\n\n  ❌ No IP logged yet"
    change_line = ""
    if change and change.get("changed"):
        old = (change.get("old") or "")[:20]
        new = (change.get("new") or "")[:20]
        change_line = f"\n  ⚠️ IP CHANGED recently\n     {old}... → {new}..."
    last_ip = summary.get("last") or "—"
    if isinstance(last_ip, str) and len(last_ip) > 30: last_ip = last_ip[:30]
    last_seen = summary.get("last_seen") or "—"
    return (
        f"🌐  {bold('IP  STATUS')}\n{LINE}\n\n"
        f"  ▸ Total Entries : {summary.get('total', 0)}\n"
        f"  ▸ Unique IPs    : {summary.get('unique', 0)}\n"
        f"  ▸ Last IP       : {last_ip}\n"
        f"  ▸ Last Seen     : {last_seen}"
        f"{change_line}"
    )

def render_trigger_menu():
    triggers = load_triggers()
    total = sum(len(v) for v in triggers.values())
    status = "🟢 ON" if TRIGGER_ENABLED else "🔴 OFF"
    return (
        f"📡  {bold('AUTO  TRIGGER')}\n{LINE}\n\n"
        f"  ▸ Status         : {status}\n"
        f"  ▸ Delay          : {TRIGGER_DELAY['label']}\n"
        f"  ▸ Total Triggers : {total}\n"
        f"  ▸ Channels       : {len(triggers)}\n\n"
        f"  👇 Channel select করো:"
    )

def render_trigger_detail(ch_name):
    triggers = get_triggers(ch_name)
    lines = [f"📡  {bold('TRIGGER  LIST')}", LINE, ""]
    lines.append(f"  ▸ Channel : #{ch_name}\n")
    lines.append(f"  ▸ Rules   : {len(triggers)}")
    if not triggers: lines.append("\n  ❌ No triggers set.")
    else: lines.append("\n  👇 Click a trigger to Edit:")
    return "\n".join(lines)

def render_trigger_edit(ch_name, idx):
    t = get_triggers(ch_name)[idx]
    return (
        f"⚙️  {bold('EDIT  TRIGGER')}\n{LINE}\n\n"
        f"  ▸ Name    : {t.get('name')}\n\n"
        f"  ▸ Receive : {t.get('receive') or '❌ Not set'}\n"
        f"  ▸ Send    : {t.get('send') or '❌ Not set'}\n\n"
        f"  👇 Click the buttons below to set them:"
    )

def render_bot_status():
    accs = load_accounts()
    paused = get_paused_count()
    chans = load_channels()
    auto_channels = list_auto_live_channels()
    running_channels = [c for c in auto_channels if is_channel_running(c["chatroom_id"])]
    status = f"🟢 Running ({len(running_channels)} loops)" if is_running() else "🔴 Stopped"
    summary = get_global_summary()
    sent = summary.get("total_sent", 0)
    errors = summary.get("total_failed", 0)

    ch_blocks = []
    shown_chans = auto_channels[:8]
    if not auto_channels:
        ch_blocks.append("  ❌ No Auto Live channel")
    else:
        for c in shown_chans:
            ch_id = c["chatroom_id"]
            is_run = is_channel_running(ch_id)
            is_live = AUTO_TASK["live_status"].get(ch_id)
            state = get_channel_state(ch_id)
            run_icon = "▶️" if is_run else "⏸"
            live_icon = "🔴" if is_live is True else ("⚫" if is_live is False else "⚪")
            block = f"  {run_icon} {live_icon} #{c['name']}"
            custom = get_channel_delay(ch_id)
            if custom: delay_str = f"{custom[0]}-{custom[1]}s (C)"
            else:
                d_min, d_max, _ = get_delay_range()
                delay_str = f"{d_min}-{d_max}s (G)"
            block += f"\n      ⏱ {delay_str}"
            if is_run:
                if state["current_account"]: block += f"\n      👤 {state['current_account']}"
                if state["next_delay"] > 0: block += f"\n      ⏳ {state['next_delay']}s"
            ch_blocks.append(block)
        if len(auto_channels) > 8:
            ch_blocks.append(f"  ... and {len(auto_channels) - 8} more channels")
    ch_block_str = "\n\n".join(ch_blocks)

    sp_chans = sp.get_all_special_channels()
    sp_blocks = []
    if not sp_chans:
        sp_blocks.append("  ⭐ Special: ❌ not set")
    else:
        for sc in sp_chans[:8]:
            ch_id = sc.get("chatroom_id")
            chn = sc.get("channel_name", "?")
            acc_names = sc.get("account_names", [])
            acc_display = f"{len(acc_names)} acc" if acc_names else "❌ no acc"
            msg_cnt = len(sc.get("messages", []))
            is_paused = sc.get("paused", False)
            state = get_special_state(ch_id)
            is_live = state.get("is_live", False)
            live_icon = "🔴" if is_live else "⚪"
            pause_icon = "⏸ " if is_paused else ""
            block = f"  ⭐ {live_icon} {pause_icon}#{chn}\n"
            block += f"      👤 {acc_display}\n"
            block += f"      💬 {msg_cnt} msgs\n"
            block += f"      ✅ {state.get('sent',0)} | ❌ {state.get('failed',0)}"
            if is_live and state.get("timer_text"):
                block += f"\n      ⏱ {state['timer_text']}"
            sp_blocks.append(block)
        if len(sp_chans) > 8:
            sp_blocks.append(f"  ... and {len(sp_chans) - 8} more special")
    sp_block_str = "\n\n".join(sp_blocks)

    text = (
        f"🤖  {bold('BOT  STATUS')}\n"
        f"{LINE}\n\n"
        f"  {bold('STATE')}\n"
        f"  ▸ Status       : {status}\n\n"
        f"  {bold('TOTALS')}\n"
        f"  ▸ Accounts     : {len(accs)}  (⏸ {paused})\n"
        f"  ▸ Channels     : {len(chans)}\n"
        f"  ▸ Auto Live    : 📡 {len(auto_channels)}\n"
        f"  ▸ Sent         : ✅ {sent}\n"
        f"  ▸ Errors       : ❌ {errors}\n\n"
        f"  {bold('PER  CHANNEL')}\n"
        f"{LINE}\n"
        f"{ch_block_str}\n\n"
        f"  {bold('SPECIAL')}\n"
        f"{LINE}\n"
        f"{sp_block_str}"
    )
    return _truncate(text, BOT_STATUS_MAX_CHARS)

def render_special_menu():
    chans = sp.get_all_special_channels()
    if not chans:
        return (
            f"⭐  {bold('SPECIAL  SECTION')}\n"
            f"{LINE}\n\n"
            f"  ▸ No special channels added yet.\n\n"
            f"  👇 Click below to add one:"
        )

    lines = [f"⭐  {bold('SPECIAL  CHANNELS')}", LINE, ""]
    for c in chans:
        ch_id = c.get("chatroom_id")
        ch_name = c.get("channel_name")
        accs = c.get("account_names", [])
        acc_display = f"{len(accs)} acc" if accs else "❌ no acc"
        msg_mode = c.get("message_mode", "both")
        
        if msg_mode == "special": mode_lbl = "Special"
        elif msg_mode == "channel": mode_lbl = "Channel"
        elif msg_mode == "channel_general": mode_lbl = "Ch+Gen"
        else: mode_lbl = "Both"

        is_paused = c.get("paused", False)
        state = get_special_state(ch_id)
        is_live = state.get("is_live", False)
        live_icon = "🔴" if is_live else "⚪"
        pause_icon = "⏸ " if is_paused else ""
        lines.append(f"  {live_icon} {pause_icon}#{ch_name}  —  👤 {acc_display}  —  💬 {mode_lbl}")

    lines.append("\n  👇 Click a channel to manage:")
    return "\n".join(lines)

def render_special_channel_detail(chatroom_id: int):
    ch = sp.get_special_channel(chatroom_id)
    if not ch: return "❌ Channel not found in special list."

    state = get_special_state(chatroom_id)
    accs = ch.get("account_names", [])
    acc_display = ", ".join(accs) if accs else "❌ Not set"
    
    msg_mode = ch.get("message_mode", "both")
    if msg_mode == "special": mode_text = "Special Only"
    elif msg_mode == "channel": mode_text = "Channel Only"
    elif msg_mode == "channel_general": mode_text = "Channel + General"
    else: mode_text = "Both (Special + Channel)"

    total_msgs = len(ch.get("messages", []))
    is_paused = ch.get("paused", False)
    is_letter_chan = sp.get_letter_channel(chatroom_id)
    end_msg = ch.get("end_message", "")
    end_msg_display = end_msg if end_msg else "❌ Not set"

    status = "🔴 LIVE — timer running" if state.get("is_live") else "⚪ Offline"
    if is_paused:
        status = "⏸ PAUSED (No messages will be sent)"

    if state.get("is_live") and state.get("timer_text"):
        status += f"\n               ⏱ {state['timer_text']}"
        
    letter_status = "✅ ON (Only this channel)" if is_letter_chan else "❌ OFF"

    return (
        f"⭐  {bold('SPECIAL  CHANNEL')}\n"
        f"{LINE}\n\n"
        f"  ▸ Channel  : #{ch.get('channel_name')}\n"
        f"  ▸ Accounts : {len(accs)} selected\n"
        f"  ▸ Mode     : {mode_text}\n"
        f"  ▸ Messages : {total_msgs}/{SPECIAL_MAX_MESSAGES}\n"
        f"  ▸ Letter   : {letter_status}\n"
        f"  ▸ End Msg  : {end_msg_display}\n"
        f"  ▸ Status   : {status}\n\n"
        f"  ▸ Sent     : {state.get('sent', 0)}  |  Failed: {state.get('failed', 0)}\n\n"
        f"  👇 Select option:"
    )


# ==================== COMMANDS ====================

async def start_cmd(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if not is_admin(update): return
    if update.effective_user is None or update.message is None: return
    user_id = update.effective_user.id
    PENDING.pop(user_id, None)
    await update.message.reply_text(render_main_menu(), reply_markup=main_menu_kb())


# ==================== TRIGGER HELPERS ====================

async def _fire_trigger(bot, ch_name, ch_obj, send_msg):
    try:
        accs = get_active_accounts()
        if not accs:
            await safe_send(bot, ADMIN_CHAT_ID, f"❌ Trigger fired for #{ch_name} but no active accounts.")
            return
        accs = list(accs)
        random.shuffle(accs)
        total = len(accs)
        success = 0
        fail = 0
        results = deque(maxlen=TRIGGER_TAIL)
        msg = await safe_send(
            bot, ADMIN_CHAT_ID,
            f"🚨  {bold('TRIGGER FIRED')}\n{LINE}\n\n"
            f"  ▸ Channel : #{ch_name}\n  ▸ Message : {send_msg[:40]}\n"
            f"  ▸ Accounts: {total}\n  ▸ Delay   : {TRIGGER_DELAY['label']}\n\n  Starting..."
        )
        for i, acc in enumerate(accs):
            if i > 0: await asyncio.sleep(TRIGGER_DELAY["value"])
            try:
                res = await send_kick_message(
                    kick_session=acc["kick_session"], session_token=acc["session_token"],
                    cf_clearance=acc["cf_clearance"], authorization=acc["authorization"],
                    chatroom_id=ch_obj["chatroom_id"], content=send_msg,
                )
                ok_flag = bool(res.get("ok", False))
                status_code = res.get("status", 0)
            except Exception as e:
                ok_flag = False
                status_code = 0
                res = {"msg": str(e)[:50]}
            if ok_flag:
                success += 1
                results.append(f"✅ {acc['name']} → {send_msg[:25]}")
            else:
                fail += 1
                if status_code in (401, 403):
                    results.append(f"❌ {acc['name']} → Session Dead ({status_code})")
                else:
                    results.append(f"❌ {acc['name']} → Failed ({status_code})")
            if msg and ((i + 1) % 3 == 0 or i == total - 1):
                try:
                    await msg.edit_text(_truncate(
                        f"🚨  {bold('TRIGGER FIRED')}  [{i+1}/{total}]\n{LINE}\n\n"
                        f"  ▸ Channel : #{ch_name}\n  ▸ Message : {send_msg[:30]}\n\n"
                        f"  ✅ Success: {success} | ❌ Fail: {fail}\n\n" + "\n".join(list(results)[-PROGRESS_TAIL:])
                    ))
                except Exception: pass
        if msg:
            try:
                await msg.edit_text(_truncate(
                    f"✅  {bold('TRIGGER COMPLETE')}\n{LINE}\n\n"
                    f"  ▸ Channel : #{ch_name}\n  ▸ Total   : {total}\n"
                    f"  ✅ Success : {success}\n  ❌ Failed  : {fail}\n\n"
                    f"  {bold('DETAILS')}\n" + "\n".join(list(results)[-TRIGGER_TAIL:])
                ))
            except Exception: pass
    except Exception as e: print(f"[TRIGGER] Error: {e}")


async def _fire_stake_trigger(bot, ch_name, ch_obj):
    try:
        accs = get_ticket_accounts()
        if not accs:
            await safe_send(bot, ADMIN_CHAT_ID, f"❌ Trigger fired for #{ch_name} but no active accounts (all ticket_paused).")
            return
        accs = list(accs)
        random.shuffle(accs)
        total = len(accs)
        success = 0
        fail = 0
        results = deque(maxlen=TRIGGER_TAIL)
        msg = await safe_send(
            bot, ADMIN_CHAT_ID,
            f"🚨  {bold('STAKE USERNAME TRIGGER')}\n{LINE}\n\n"
            f"  ▸ Channel : #{ch_name}\n  ▸ Accounts: {total}\n  ▸ Delay   : {TRIGGER_DELAY['label']}\n\n  Starting..."
        )
        for i, acc in enumerate(accs):
            if i > 0: await asyncio.sleep(TRIGGER_DELAY["value"])
            stake = acc.get("stake_username", "").strip()
            if not stake:
                fail += 1
                results.append(f"❌ {acc['name']} → No stake username set")
                continue
            try:
                res = await send_kick_message(
                    kick_session=acc["kick_session"], session_token=acc["session_token"],
                    cf_clearance=acc["cf_clearance"], authorization=acc["authorization"],
                    chatroom_id=ch_obj["chatroom_id"], content=stake,
                )
                ok_flag = bool(res.get("ok", False))
                status_code = res.get("status", 0)
            except Exception as e:
                ok_flag = False
                status_code = 0
                res = {"msg": str(e)[:50]}
            if ok_flag:
                success += 1
                results.append(f"✅ {acc['name']} → {stake}")
            else:
                fail += 1
                if status_code in (401, 403):
                    results.append(f"❌ {acc['name']} → Session Dead ({status_code})")
                else:
                    results.append(f"❌ {acc['name']} → Failed ({status_code})")
            if msg and ((i + 1) % 3 == 0 or i == total - 1):
                try:
                    await msg.edit_text(_truncate(
                        f"🚨  {bold('STAKE USERNAME TRIGGER')}  [{i+1}/{total}]\n{LINE}\n\n"
                        f"  ▸ Channel : #{ch_name}\n\n"
                        f"  ✅ Success: {success} | ❌ Fail: {fail}\n\n" + "\n".join(list(results)[-PROGRESS_TAIL:])
                    ))
                except Exception: pass
        if msg:
            try:
                await msg.edit_text(_truncate(
                    f"✅  {bold('TRIGGER COMPLETE')}\n{LINE}\n\n"
                    f"  ▸ Channel : #{ch_name}\n  ▸ Total   : {total}\n"
                    f"  ✅ Success : {success}\n  ❌ Failed  : {fail}\n\n"
                    f"  {bold('DETAILS')}\n" + "\n".join(list(results)[-TRIGGER_TAIL:])
                ))
            except Exception: pass
    except Exception as e: print(f"[TRIGGER] Error: {e}")


# ==================== TEXT INPUT HANDLER ====================

async def text_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    if update.message is None or update.effective_user is None: return
    user_id = update.effective_user.id
    _is_admin = is_admin(update)
    _chat_type = update.effective_chat.type if update.effective_chat else ""
    _is_group = _chat_type in ("group", "supergroup")
    msg_text_raw = update.message.text or update.message.caption or ""

    # 👈 Fix: _is_admin সরানো হয়েছে, শুধু গ্রুপ চেক
    if TRIGGER_ENABLED and _is_group and user_id not in PENDING and msg_text_raw:
        text_lower = msg_text_raw.lower()
        all_triggers = load_triggers()
        if all_triggers:
            channels = load_channels()
            now = time.time()
            for ch_name, t_list in all_triggers.items():
                ch_obj = None
                for c in channels:
                    if c["name"].lower() == ch_name.lower():
                        ch_obj = dict(c)
                        break
                if not ch_obj: continue
                for t in t_list:
                    receive_msg = (t.get("receive") or "").lower()
                    send_msg = t.get("send") or ""
                    if receive_msg and send_msg:
                        if receive_msg in text_lower: # 👈 'in' ব্যবহার
                            lock_key = f"{ch_name}:{t.get('name')}"
                            if now - TRIGGER_LOCK.get(lock_key, 0) < TRIGGER_COOLDOWN:
                                return
                            TRIGGER_LOCK[lock_key] = now
                            
                            # 👈 Auto-Reply লজিক
                            if send_msg.strip().startswith("[AUTO_REPLY]"):
                                reply_text = send_msg.replace("[AUTO_REPLY]", "").strip()
                                try:
                                    await update.message.reply_text(reply_text)
                                except Exception: pass
                                return
                                
                            if send_msg.strip() == "[STAKE]":
                                _managed_task(_fire_stake_trigger(context.bot, ch_name, ch_obj), "trigger-stake")
                            else:
                                _managed_task(_fire_trigger(context.bot, ch_name, ch_obj, send_msg), "trigger")
                            return
    if not _is_admin: return
    chat_id = update.effective_chat.id if update.effective_chat else None
    text = msg_text_raw.strip()
    if not text: return
    state = PENDING.get(user_id)
    if not state: return
    if time.time() - state.get("at", 0) > PENDING_TTL:
        PENDING.pop(user_id, None)
        await update.message.reply_text("⏱ Input timeout (5 min)। /start আবার দাও", reply_markup=back_kb())
        return
    action = state["action"]
    data = state.get("data", {})
    PENDING.pop(user_id, None)

    if action == "add_account":
        text_lower = text.lower()
        is_curl = ("curl " in text_lower or "\ncurl" in text_lower or text_lower.startswith("curl") or ("authorization:" in text_lower and "cookie:" in text_lower) or ("-h 'authorization" in text_lower))
        if is_curl:
            auto_name = extract_account_name(text) or f"ac_{random.randint(100000, 999999)}"
            if not is_valid_name(auto_name):
                auto_name = re.sub(r"[^A-Za-z0-9_.-]", "", auto_name)[:30] or f"ac_{random.randint(100000, 999999)}"
            try: result = parse_curl_with_name(text, auto_name)
            except Exception as e:
                await update.message.reply_text(f"❌ Parser error: {str(e)[:150]}", reply_markup=back_kb())
                return
            if result.get("ok"):
                name = result["name"]
                if not is_valid_name(name):
                    await update.message.reply_text("❌ Invalid account name.", reply_markup=back_kb())
                    return
                if get_account(name):
                    await update.message.reply_text(f"❌ Account '{name}' already exists.", reply_markup=back_kb())
                    return
                ok, msg = add_account(name, result["kick_session"], result["session_token"], result["cf_clearance"], result["authorization"])
                if ok:
                    log_event("account_added", f"Account added via curl: {name}")
                    await update.message.reply_text(f"✅  {bold('ACCOUNT  ADDED')}\n{LINE}\n\n  ▸ Name    : {name}\n  ▸ Token   : {result['session_token'][:25]}...\n  ▸ Cookies : ✅ Extracted\n  ▸ Total   : {count_accounts()}/{MAX_ACCOUNTS}", reply_markup=back_kb())
                    try: await save_backup()
                    except Exception: pass
                else: await update.message.reply_text(f"❌ {msg}", reply_markup=back_kb())
            else: await update.message.reply_text(f"❌ Curl parse failed: {result.get('msg', 'unknown error')}", reply_markup=back_kb())
            return
        parts = text.split()
        if len(parts) < 5:
            await update.message.reply_text("❌ Format:\n\n1️⃣ Curl command paste করো\n2️⃣ Manual: <name> <kick_session> <session_token> <cf_clearance> <authorization>", reply_markup=back_kb())
            return
        name, ks, st, cf, auth = parts[0], parts[1], parts[2], parts[3], parts[4]
        if not is_valid_name(name):
            await update.message.reply_text("❌ Invalid name.", reply_markup=back_kb())
            return
        if get_account(name):
            await update.message.reply_text(f"❌ Account '{name}' already exists.", reply_markup=back_kb())
            return
        if not auth.lower().startswith("bearer "): auth = f"Bearer {auth.strip()}"
        ok, msg = add_account(name, ks, st, cf, auth)
        if ok:
            log_event("account_added", f"Account added: {name}")
            await update.message.reply_text(f"✅ Account added: {name}\nTotal: {count_accounts()}/{MAX_ACCOUNTS}", reply_markup=back_kb())
            try: await save_backup()
            except Exception: pass
        else: await update.message.reply_text(f"❌ {msg}", reply_markup=back_kb())

    elif action == "update_account_session":
        account_name = data.get("account_name", "")
        text_lower = text.lower()
        is_curl = ("curl " in text_lower or "\ncurl" in text_lower or text_lower.startswith("curl") or ("authorization:" in text_lower and "cookie:" in text_lower) or ("-h 'authorization" in text_lower))
        if is_curl:
            try: result = parse_curl(text)
            except Exception as e:
                await update.message.reply_text(f"❌ Parser error: {str(e)[:150]}", reply_markup=back_kb())
                return
            if result.get("ok"):
                ok, msg = update_account_session(account_name, result["kick_session"], result["session_token"], result["cf_clearance"], result["authorization"])
                if ok:
                    log_event("account_resumed", f"Session updated via curl: {account_name}")
                    await update.message.reply_text(f"✅  {bold('SESSION  UPDATED')}\n{LINE}\n\n  ▸ Account : {account_name}\n  ▸ Token   : Fresh ✅\n  ▸ Cookies : ✅ Updated", reply_markup=back_kb())
                    try: await save_backup()
                    except Exception: pass
                else: await update.message.reply_text(f"❌ {msg}", reply_markup=back_kb())
            else: await update.message.reply_text(f"❌ Curl parse failed: {result.get('msg', 'unknown error')}", reply_markup=back_kb())
            return
        parts = text.split()
        if len(parts) < 4:
            await update.message.reply_text("❌ Format: <kick_session> <session_token> <cf_clearance> <authorization>", reply_markup=back_kb())
            return
        ks, st, cf, auth = parts[0], parts[1], parts[2], parts[3]
        if not auth.lower().startswith("bearer "): auth = f"Bearer {auth.strip()}"
        ok, msg = update_account_session(account_name, ks, st, cf, auth)
        if ok:
            log_event("account_resumed", f"Session updated: {account_name}")
            await update.message.reply_text(f"✅ Session updated for {account_name}", reply_markup=back_kb())
            try: await save_backup()
            except Exception: pass
        else: await update.message.reply_text(f"❌ {msg}", reply_markup=back_kb())

    elif action == "rename_account":
        old_name = data.get("account_name", "")
        new_name = text.strip()
        if not is_valid_name(new_name):
            await update.message.reply_text("❌ Name must be 1-30 chars.", reply_markup=back_kb())
            return
        if new_name != old_name and get_account(new_name):
            await update.message.reply_text(f"❌ Name '{new_name}' already in use.", reply_markup=back_kb())
            return
        ok, msg = rename_account(old_name, new_name)
        if ok:
            log_event("account_resumed", f"Renamed: {old_name} → {new_name}")
            await update.message.reply_text(f"✅ Renamed: {old_name} → {new_name}", reply_markup=back_kb())
            try: await save_backup()
            except Exception: pass
        else: await update.message.reply_text(f"❌ {msg}", reply_markup=back_kb())

    elif action == "set_stake_username":
        account_name = data.get("account_name", "")
        stake = text.strip().split()[0] if text.strip() else ""
        stake = "".join(c for c in stake if c.isalnum() or c in "_-.")
        if len(stake) < 2 or len(stake) > 40:
            await update.message.reply_text("❌ Stake username 2-40 characters", reply_markup=back_kb())
            return
        try: ok, msg = set_stake_username(account_name, stake)
        except Exception as e:
            await update.message.reply_text(f"❌ {str(e)[:150]}", reply_markup=back_kb())
            return
        if ok:
            log_event("account_resumed", f"Stake set: {account_name} → {stake}")
            await update.message.reply_text(f"✅  {bold('STAKE  USERNAME  SET')}\n{LINE}\n\n  ▸ Account : {account_name}\n  ▸ Stake   : 💎 {stake}", reply_markup=back_kb())
            try: await save_backup()
            except Exception: pass
        else: await update.message.reply_text(f"❌ {msg}", reply_markup=back_kb())

    elif action == "set_addy_name":
        account_name = data.get("account_name", "")
        addy_text = text.strip()
        if not addy_text or len(addy_text) > 100:
            await update.message.reply_text("❌ Addy must be 1-100 characters", reply_markup=back_kb())
            return
        try: ok, msg = set_addy_name(account_name, addy_text)
        except Exception as e:
            await update.message.reply_text(f"❌ {str(e)[:150]}", reply_markup=back_kb())
            return
        if ok:
            log_event("account_resumed", f"Addy set: {account_name} → {addy_text[:20]}")
            await update.message.reply_text(f"✅  {bold('ADDY  NAME  SET')}\n{LINE}\n\n  ▸ Account : {account_name}\n  ▸ Addy    : 🏷 {addy_text}", reply_markup=back_kb())
            try: await save_backup()
            except Exception: pass
        else: await update.message.reply_text(f"❌ {msg}", reply_markup=back_kb())

    elif action == "add_message":
        ch_name = data.get("channel", "global")
        try: ok, msg, count = add_message(ch_name, text)
        except Exception as e: ok, msg, count = False, str(e)[:150], 0
        if ok:
            preview = text if len(text) <= 300 else text[:300] + "..."
            await update.message.reply_text(f"✅ Added: {count} message(s)\nChannel: {ch_name.upper()}\n\n📝 {preview}", reply_markup=back_kb())
            try: await save_backup()
            except Exception: pass
        else: await update.message.reply_text(f"❌ {msg}", reply_markup=back_kb())

    elif action == "add_channel":
        parts = text.split()
        if len(parts) < 2:
            await update.message.reply_text("❌ Format: <channel_name> <chatroom_id>", reply_markup=back_kb())
            return
        ch_name = parts[0]
        if not is_valid_name(ch_name, max_len=40):
            await update.message.reply_text("❌ Channel name invalid.", reply_markup=back_kb())
            return
        try: ch_id = int(parts[1])
        except ValueError:
            await update.message.reply_text("❌ Chatroom ID must be number", reply_markup=back_kb())
            return
        ok, msg = add_channel(ch_name, ch_id)
        if ok:
            log_event("channel_added", f"Channel added: {ch_name}")
            await update.message.reply_text(f"✅ Channel added: {ch_name} ({ch_id})\nTotal: {count_channels()}/{MAX_CHANNELS}", reply_markup=back_kb())
            try: await save_backup()
            except Exception: pass
        else: await update.message.reply_text(f"❌ {msg}", reply_markup=back_kb())

    elif action == "set_channel_delay":
        ch_id = data.get("chatroom_id")
        parts = text.split()
        if len(parts) != 2:
            await update.message.reply_text("❌ Format: <min> <max>", reply_markup=back_kb())
            return
        try: d_min, d_max = int(parts[0]), int(parts[1])
        except ValueError:
            await update.message.reply_text("❌ Both must be numbers", reply_markup=back_kb())
            return
        if d_min < 5 or d_max < d_min:
            await update.message.reply_text("❌ min >= 5 and max >= min", reply_markup=back_kb())
            return
        ok, msg = set_channel_delay(ch_id, d_min, d_max)
        if ok:
            await update.message.reply_text(f"✅ Delay set: {d_min}-{d_max}s (CUSTOM)", reply_markup=back_kb())
            try: await save_backup()
            except Exception: pass
        else: await update.message.reply_text(f"❌ {msg}", reply_markup=back_kb())

    elif action == "add_custom_command":
        cmd = text.strip().split()[0] if text.strip() else ""
        if not cmd or len(cmd) > 100:
            await update.message.reply_text("❌ Command 1-100 chars.", reply_markup=back_kb())
            return
        ok, msg = add_custom_command(cmd)
        if ok:
            await update.message.reply_text(f"✅ Command added: {cmd}\nTotal: {count_custom_commands()}", reply_markup=back_kb())
            try: await save_backup()
            except Exception: pass
        else: await update.message.reply_text(f"❌ {msg}", reply_markup=back_kb())

    elif action == "cmd_delay_custom":
        parts = text.split()
        if len(parts) != 2:
            await update.message.reply_text("❌ Format: <min> <max>", reply_markup=back_kb())
            return
        try: d_min, d_max = int(parts[0]), int(parts[1])
        except ValueError:
            await update.message.reply_text("❌ Both must be numbers", reply_markup=back_kb())
            return
        if d_min < 1 or d_max < d_min:
            await update.message.reply_text("❌ min >= 1 and max >= min", reply_markup=back_kb())
            return
        CMD_DELAY["min"], CMD_DELAY["max"], CMD_DELAY["label"] = float(d_min), float(d_max), f"{d_min}-{d_max}s"
        try:
            set_setting("cmd_delay_min", CMD_DELAY["min"]); set_setting("cmd_delay_max", CMD_DELAY["max"]); set_setting("cmd_delay_label", CMD_DELAY["label"])
        except Exception: pass
        try: await save_backup()
        except Exception: pass
        await update.message.reply_text(f"✅ Command Delay set: {d_min}-{d_max}s", reply_markup=back_kb())

    elif action == "set_trigger_delay":
        try:
            val = float(text.strip())
            if val < 0.1 or val > 300: raise ValueError
        except ValueError:
            await update.message.reply_text("❌ Invalid. Enter a number between 0.1 and 300.", reply_markup=back_kb())
            return
        TRIGGER_DELAY["value"], TRIGGER_DELAY["label"] = val, f"{val}s"
        try:
            set_setting("trigger_delay_value", val); set_setting("trigger_delay_label", f"{val}s")
        except Exception: pass
        try: await save_backup()
        except Exception: pass
        await update.message.reply_text(f"✅ Trigger delay set to {val}s", reply_markup=back_kb())
        return

    elif action == "ticket_send":
        account_name = data.get("account_name", "")
        stake = data.get("stake", "")
        number = text.strip()
        if not number or not number.isdigit() or len(number) > 5:
            await update.message.reply_text("❌ Number 1-5 digits", reply_markup=back_kb())
            return
        target = load_target_channel()
        if not target or (target.get("name") or "").lower() != "classybeef":
            await update.message.reply_text("❌ Target classybeef নয়", reply_markup=back_kb())
            return
        acc = get_account(account_name)
        if not acc:
            await update.message.reply_text("❌ Account not found", reply_markup=back_kb())
            return
        payload = f"!ticket {number} {stake}"
        msg = await update.message.reply_text(f"🎫  {bold('SENDING  TICKET')}\n{LINE}\n\n  ▸ Account : {account_name}\n  ▸ Message : {payload}\n  ▸ Channel : #{target['name']}\n\n  Sending...")
        try:
            result = await send_kick_message(kick_session=acc["kick_session"], session_token=acc["session_token"], cf_clearance=acc["cf_clearance"], authorization=acc["authorization"], chatroom_id=target["chatroom_id"], content=payload)
            ok_flag = bool(result.get("ok", False))
        except Exception as e:
            ok_flag = False
            result = {"msg": str(e)[:100]}
        record_message(account_name, ok_flag)
        if ok_flag:
            try: await msg.edit_text(f"✅  {bold('TICKET  SENT')}\n{LINE}\n\n  ▸ Account : {account_name}\n  ▸ Message : {payload}")
            except Exception: pass
        else:
            try: await msg.edit_text(f"❌  {bold('TICKET  FAILED')}\n{LINE}\n\n  ▸ Account : {account_name}\n  ▸ Message : {payload}\n  ▸ Error   : {str(result.get('msg', '?'))[:150]}")
            except Exception: pass
        log_event("custom_send", f"Ticket custom: {payload}")
        try: await save_backup()
        except Exception: pass
        return

    elif action == "ticket_all_send":
        number = text.strip()
        if not number or not number.isdigit() or len(number) > 5:
            await update.message.reply_text("❌ Number 1-5 digits", reply_markup=back_kb())
            return
        target = load_target_channel()
        if not target or (target.get("name") or "").lower() != "classybeef":
            await update.message.reply_text("❌ Target classybeef নয়", reply_markup=back_kb())
            return
        accs = get_ticket_accounts()
        with_stake = [(a, (a.get("stake_username") or "").strip()) for a in accs if (a.get("stake_username") or "").strip()]
        if not with_stake:
            await update.message.reply_text("❌ কোনো active account এ stake username নেই", reply_markup=back_kb())
            return
        random.shuffle(with_stake)
        msg = await update.message.reply_text(f"🎫  {bold('TICKET  ALL')}\n{LINE}\n\n  ▸ Channel : #{target['name']}\n  ▸ Number  : {number}\n  ▸ Accounts: {len(with_stake)}\n  ▸ Delay   : {CMD_DELAY['label']}\n\n  Starting...")
        success, fail, results = 0, 0, []
        for i, (acc, stake) in enumerate(with_stake):
            payload = f"!ticket {number} {stake}"
            try:
                result = await send_kick_message(kick_session=acc["kick_session"], session_token=acc["session_token"], cf_clearance=acc["cf_clearance"], authorization=acc["authorization"], chatroom_id=target["chatroom_id"], content=payload)
                ok_flag = bool(result.get("ok", False))
            except Exception as e:
                ok_flag = False
                result = {"msg": str(e)[:80]}
            record_message(acc["name"], ok_flag)
            icon = "✅" if ok_flag else "❌"
            if ok_flag: success += 1
            else: fail += 1
            results.append(f"{icon} {acc['name']} → {payload[:40]}")
            try: await msg.edit_text(_truncate(f"🎫  {bold('TICKET  ALL')}\n{LINE}\n\n  Progress: {i+1}/{len(with_stake)}\n  ✅ {success} | ❌ {fail}\n\n" + "\n".join(results[-PROGRESS_TAIL:])))
            except Exception: pass
            if i < len(with_stake) - 1:
                wait_sec = random.uniform(CMD_DELAY["min"], CMD_DELAY["max"])
                await asyncio.sleep(wait_sec)
        try: await msg.edit_text(_truncate(f"🎫  {bold('TICKET  ALL  DONE')}\n{LINE}\n\n  ▸ Channel : #{target['name']}\n  ▸ Number  : {number}\n  ▸ Total   : {len(with_stake)}\n  ✅ Success : {success}\n  ❌ Failed  : {fail}\n\n" + "\n".join(results[-15:])))
        except Exception: pass
        log_event("custom_send", f"Ticket all ({number}): {success}/{len(with_stake)}")
        try: await save_backup()
        except Exception: pass
        return

    elif action == "ticket_range_send":
        parts = text.split()
        if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
            await update.message.reply_text("❌ Format: `<min> <max>` numbers only", reply_markup=back_kb())
            return
        min_val, max_val = int(parts[0]), int(parts[1])
        if min_val > max_val: min_val, max_val = max_val, min_val
        target = load_target_channel()
        if not target or (target.get("name") or "").lower() != "classybeef":
            await update.message.reply_text("❌ Target classybeef নয়", reply_markup=back_kb())
            return
        accs = get_ticket_accounts()
        with_stake = [(a, (a.get("stake_username") or "").strip()) for a in accs if (a.get("stake_username") or "").strip()]
        if not with_stake:
            await update.message.reply_text("❌ কোনো active account এ stake username নেই", reply_markup=back_kb())
            return
        random.shuffle(with_stake)
        total_accounts = len(with_stake)
        msg = await update.message.reply_text(f"🎫  {bold('TICKET  RANGE')}\n{LINE}\n\n  ▸ Channel : #{target['name']}\n  ▸ Range   : {min_val}-{max_val} (Cycle per acc)\n  ▸ Accounts: {total_accounts}\n  ▸ Delay   : {CMD_DELAY['label']}\n\n  Starting...")
        success, fail, results, num_pool = 0, 0, [], []
        for i, (acc, stake) in enumerate(with_stake):
            if not num_pool:
                num_pool = list(range(min_val, max_val + 1))
                random.shuffle(num_pool)
            acc_number = str(num_pool.pop(0))
            payload = f"!ticket {acc_number} {stake}"
            try:
                result = await send_kick_message(kick_session=acc["kick_session"], session_token=acc["session_token"], cf_clearance=acc["cf_clearance"], authorization=acc["authorization"], chatroom_id=target["chatroom_id"], content=payload)
                ok_flag = bool(result.get("ok", False))
            except Exception as e:
                ok_flag = False
                result = {"msg": str(e)[:80]}
            record_message(acc["name"], ok_flag)
            icon = "✅" if ok_flag else "❌"
            if ok_flag: success += 1
            else: fail += 1
            results.append(f"{icon} {acc['name']} → {payload[:40]}")
            try: await msg.edit_text(_truncate(f"🎫  {bold('TICKET  RANGE')}\n{LINE}\n\n  Progress: {i+1}/{total_accounts}\n  ✅ {success} | ❌ {fail}\n\n" + "\n".join(results[-PROGRESS_TAIL:])))
            except Exception: pass
            if i < total_accounts - 1:
                wait_sec = random.uniform(CMD_DELAY["min"], CMD_DELAY["max"])
                await asyncio.sleep(wait_sec)
        try: await msg.edit_text(_truncate(f"🎫  {bold('TICKET  RANGE  DONE')}\n{LINE}\n\n  ▸ Channel : #{target['name']}\n  ▸ Total   : {total_accounts}\n  ✅ Success : {success}\n  ❌ Failed  : {fail}\n\n" + "\n".join(results[-15:])))
        except Exception: pass
        log_event("custom_send", f"Ticket cycle range: {success}/{total_accounts}")
        try: await save_backup()
        except Exception: pass
        return

    elif action == "custom_ticket_rand_only_send":
        parts = text.split()
        if len(parts) != 2 or not parts[0].isdigit() or not parts[1].isdigit():
            await update.message.reply_text("❌ Format: `<min> <max>` numbers only", reply_markup=back_kb())
            return
        min_val, max_val = int(parts[0]), int(parts[1])
        if min_val > max_val: min_val, max_val = max_val, min_val
        target = load_target_channel()
        if not target:
            await update.message.reply_text("❌ Target not set", reply_markup=back_kb())
            return
        accs = get_ticket_accounts()
        if not accs:
            await update.message.reply_text("❌ No active accounts", reply_markup=back_kb())
            return
        random.shuffle(accs)
        total_accounts = len(accs)
        msg = await update.message.reply_text(f"🎲  {bold('RANDOM TICKET ONLY')}\n{LINE}\n\n  ▸ Channel : #{target['name']}\n  ▸ Range   : {min_val}-{max_val}\n  ▸ Accounts: {total_accounts}\n  ▸ Delay   : {CMD_DELAY['label']}\n\n  Starting...")
        success, fail, results = 0, 0, []
        for i, acc in enumerate(accs):
            rand_num = random.randint(min_val, max_val)
            payload = f"!ticket {rand_num}"
            try:
                result = await send_kick_message(kick_session=acc["kick_session"], session_token=acc["session_token"], cf_clearance=acc["cf_clearance"], authorization=acc["authorization"], chatroom_id=target["chatroom_id"], content=payload)
                ok_flag = bool(result.get("ok", False))
            except Exception as e:
                ok_flag = False
                result = {"msg": str(e)[:80]}
            record_message(acc["name"], ok_flag)
            icon = "✅" if ok_flag else "❌"
            if ok_flag: success += 1
            else: fail += 1
            results.append(f"{icon} {acc['name']} → {payload}")
            try: await msg.edit_text(_truncate(f"🎲  {bold('RANDOM TICKET ONLY')}\n{LINE}\n\n  Progress: {i+1}/{total_accounts}\n  ✅ {success} | ❌ {fail}\n\n" + "\n".join(results[-PROGRESS_TAIL:])))
            except Exception: pass
            if i < total_accounts - 1:
                wait_sec = random.uniform(CMD_DELAY["min"], CMD_DELAY["max"])
                await asyncio.sleep(wait_sec)
        try: await msg.edit_text(_truncate(f"🎲  {bold('RANDOM TICKET ONLY DONE')}\n{LINE}\n\n  ▸ Channel : #{target['name']}\n  ▸ Total   : {total_accounts}\n  ✅ Success : {success}\n  ❌ Failed  : {fail}\n\n" + "\n".join(results[-15:])))
        except Exception: pass
        log_event("custom_send", f"Random Ticket Only ({min_val}-{max_val}): {success}/{total_accounts}")
        try: await save_backup()
        except Exception: pass
        return

    elif action == "add_trigger_name":
        ch_name = data.get("channel", "")
        t_name = text.strip()
        if not t_name:
            await update.message.reply_text("❌ Name cannot be empty", reply_markup=back_kb())
            return
        if add_trigger(ch_name, t_name):
            try: await save_backup()
            except Exception: pass
            await update.message.reply_text(f"✅ Trigger '{t_name}' created!", reply_markup=trigger_detail_kb(ch_name))
        else:
            await update.message.reply_text("❌ Trigger name already exists", reply_markup=back_kb())
        return

    elif action == "set_trigger_receive":
        ch_name, idx, t_name = data.get("channel"), data.get("idx"), data.get("name")
        update_trigger(ch_name, t_name, "receive", text.strip())
        try: await save_backup()
        except Exception: pass
        await update.message.reply_text("✅ Receive message set!", reply_markup=trigger_edit_kb(ch_name, idx))
        return

    elif action == "set_trigger_send":
        ch_name, idx, t_name = data.get("channel"), data.get("idx"), data.get("name")
        update_trigger(ch_name, t_name, "send", text.strip())
        try: await save_backup()
        except Exception: pass
        await update.message.reply_text("✅ Send message set!", reply_markup=trigger_edit_kb(ch_name, idx))
        return

    elif action == "special_add_msg":
        ch_id = data.get("chatroom_id")
        msg_text = text.strip()
        if not msg_text or len(msg_text) > 500:
            await update.message.reply_text("❌ Message must be 1-500 chars", reply_markup=back_kb())
            return
        ok, msg = sp.add_special_message(ch_id, msg_text)
        if ok:
            try: await save_backup()
            except Exception: pass
            await update.message.reply_text(f"✅ Added (total {sp.count_special_messages(ch_id)}/{SPECIAL_MAX_MESSAGES})", reply_markup=special_msgs_kb(ch_id))
        else:
            await update.message.reply_text(f"❌ {msg}", reply_markup=back_kb())
        return

    elif action == "manual_all_message":
        chatroom_id, channel_name = data.get("chatroom_id"), data.get("channel_name", "")
        await send_manual_to_all(context.bot, chat_id, chatroom_id, channel_name, text)
        return

    elif action == "manual_one_message":
        chatroom_id, channel_name, account_name = data.get("chatroom_id"), data.get("channel_name", ""), data.get("account_name", "")
        await send_manual_from_one(context.bot, chat_id, account_name, chatroom_id, channel_name, text)
        return

    elif action == "set_end_message":
        ch_id = data.get("chatroom_id")
        msg_text = text.strip()
        if not msg_text:
            await update.message.reply_text("❌ Message cannot be empty", reply_markup=back_kb())
            return
        ok, msg = sp.set_end_message(ch_id, msg_text)
        if ok:
            try: await save_backup()
            except Exception: pass
            await update.message.reply_text(f"✅ End Message set to: {msg_text}", reply_markup=special_channel_detail_kb(ch_id))
        else:
            await update.message.reply_text(f"❌ {msg}", reply_markup=back_kb())
        return


# ==================== MANUAL SEND ====================

async def send_manual_to_all(bot, chat_id, chatroom_id, channel_name, message):
    accs = get_active_accounts()
    if not accs:
        await safe_send(bot, chat_id, "❌ No active accounts")
        return
    accs = list(accs)
    random.shuffle(accs)
    channel = get_channel_by_id(chatroom_id)
    if not channel:
        await safe_send(bot, chat_id, "❌ Channel not found")
        return
    msg = await safe_send(bot, chat_id, (f"📤  {bold('SENDING  TO  ALL')}\n{LINE}\n\n  ▸ Channel : #{channel_name}\n  ▸ Message : {message}\n  ▸ Accounts: {len(accs)}\n\n  Starting..."))
    if msg is None: return
    success, fail, results = 0, 0, []
    for i, acc in enumerate(accs):
        try:
            result = await send_kick_message(kick_session=acc["kick_session"], session_token=acc["session_token"], cf_clearance=acc["cf_clearance"], authorization=acc["authorization"], chatroom_id=chatroom_id, content=message)
        except Exception as e:
            result = {"ok": False, "status": 0, "msg": str(e)[:100]}
        ok_flag = bool(result.get("ok", False))
        record_message(acc["name"], ok_flag)
        icon = "✅" if ok_flag else "❌"
        if ok_flag: success += 1
        else: fail += 1
        results.append(f"{icon} {acc['name']}")
        if (i + 1) % 2 == 0 or i == len(accs) - 1:
            try: await msg.edit_text(_truncate(f"📤  {bold('SENDING  TO  ALL')}\n{LINE}\n\n  Progress: {i+1}/{len(accs)}\n\n" + "\n".join(results[-PROGRESS_TAIL:])))
            except Exception: pass
        if i < len(accs) - 1:
            await asyncio.sleep(random.uniform(CMD_DELAY["min"], CMD_DELAY["max"]))
    try: await msg.edit_text(f"📤  {bold('SEND  COMPLETE')}\n{LINE}\n\n  ▸ Channel : #{channel_name}\n  ▸ Message : {message}\n  ▸ Total   : {len(accs)}\n\n  ✅ Success : {success}\n  ❌ Failed  : {fail}")
    except Exception: pass

async def send_manual_from_one(bot, chat_id, account_name, chatroom_id, channel_name, message):
    acc = get_account(account_name)
    if not acc:
        await safe_send(bot, chat_id, "❌ Account not found")
        return
    channel = get_channel_by_id(chatroom_id)
    if not channel:
        await safe_send(bot, chat_id, "❌ Channel not found")
        return
    msg = await safe_send(bot, chat_id, (f"📩  {bold('SENDING')}\n{LINE}\n\n  ▸ Account : {account_name}\n  ▸ Channel : #{channel_name}\n  ▸ Message : {message}\n\n  Sending..."))
    if msg is None: return
    try:
        result = await send_kick_message(kick_session=acc["kick_session"], session_token=acc["session_token"], cf_clearance=acc["cf_clearance"], authorization=acc["authorization"], chatroom_id=chatroom_id, content=message)
    except Exception as e:
        result = {"ok": False, "status": 0, "msg": str(e)[:100]}
    ok_flag = bool(result.get("ok", False))
    record_message(account_name, ok_flag)
    if ok_flag:
        try: await msg.edit_text(f"✅  {bold('SENT')}\n{LINE}\n\n  ▸ Account : {account_name}\n  ▸ Channel : #{channel_name}\n  ▸ Message : {message}")
        except Exception: pass
    else:
        try: await msg.edit_text(f"❌  {bold('FAILED')}\n{LINE}\n\n  ▸ Account : {account_name}\n  ▸ Status  : {result.get('status')}\n  ▸ Error   : {str(result.get('msg', '?'))[:150]}")
        except Exception: pass


# ==================== STAKE & NUMBER & ADDY BROADCAST ====================

async def broadcast_to_all(bot, chat_id, chatroom_id, channel_name, mode):
    if mode == "stake":
        accs = get_ticket_accounts()
        title, label = "💎  STAKE  BROADCAST", "Stake Username"
    elif mode == "addy":
        accs = get_active_accounts()
        title, label = "🏷  ADDY  BROADCAST", "Addy Text"
    else:
        accs = get_active_accounts()
        title, label = "🔢  NUMBER  BROADCAST", "Random Number"

    if not accs:
        await safe_send(bot, chat_id, "❌ No active accounts")
        return
    accs = list(accs)
    random.shuffle(accs)
    channel = get_channel_by_id(chatroom_id)
    if not channel:
        await safe_send(bot, chat_id, "❌ Channel not found")
        return

    tasks, skipped = [], []
    for acc in accs:
        if mode == "stake":
            stake = (acc.get("stake_username") or "").strip()
            if not stake:
                skipped.append(acc["name"])
                continue
            tasks.append((acc, stake))
        elif mode == "addy":
            addy = (acc.get("addy_name") or "").strip()
            if not addy:
                skipped.append(acc["name"])
                continue
            tasks.append((acc, addy))
        else:
            tasks.append((acc, str(random.randint(1, 5))))

    if not tasks:
        await safe_send(bot, chat_id, f"❌ কোনো account এ {label} set নেই।\n\nSkipped: {', '.join(skipped)}")
        return

    skip_note = f"\n  ⏭ Skipped : {len(skipped)} (not set)" if skipped else ""
    msg = await safe_send(bot, chat_id, (f"{title}\n{LINE}\n\n  ▸ Channel : #{channel_name}\n  ▸ Type    : {label}\n  ▸ Accounts: {len(tasks)}{skip_note}\n  ▸ Delay   : {CMD_DELAY['label']}\n\n  Starting..."))
    if msg is None: return

    success, fail, results = 0, 0, []
    for i, (acc, payload) in enumerate(tasks):
        try:
            result = await send_kick_message(kick_session=acc["kick_session"], session_token=acc["session_token"], cf_clearance=acc["cf_clearance"], authorization=acc["authorization"], chatroom_id=chatroom_id, content=payload)
            ok_flag = bool(result.get("ok", False))
        except Exception as e:
            ok_flag = False
            result = {"ok": False, "status": 0, "msg": str(e)[:100]}
        record_message(acc["name"], ok_flag)
        icon = "✅" if ok_flag else "❌"
        if ok_flag:
            success += 1
            results.append(f"{icon} {acc['name']} → {payload[:20]}")
        else:
            fail += 1
            results.append(f"{icon} {acc['name']} — {str(result.get('msg', '?'))[:40]}")
        if (i + 1) % 3 == 0 or i == len(tasks) - 1:
            try: await msg.edit_text(_truncate(f"{title}\n{LINE}\n\n  Progress: {i+1}/{len(tasks)}\n\n" + "\n".join(results[-12:])))
            except Exception: pass
        if i < len(tasks) - 1:
            await asyncio.sleep(random.uniform(CMD_DELAY["min"], CMD_DELAY["max"]))

    try:
        final_lines = [f"{title}  —  DONE", LINE, "", f"  ▸ Channel : #{channel_name}", f"  ▸ Total   : {len(tasks)}", f"  ▸ Success : ✅ {success}", f"  ▸ Failed  : ❌ {fail}"]
        if skipped: final_lines.append(f"  ▸ Skipped : ⏭ {len(skipped)}")
        final_lines.append("")
        final_lines.extend(results[-15:])
        await msg.edit_text(_truncate("\n".join(final_lines)))
    except Exception: pass


# ==================== FOLLOW ALL ====================

async def follow_all_to_channel(bot, chat_id, chatroom_id):
    accs = get_active_accounts()
    channel = get_channel_by_id(chatroom_id)
    if not accs or not channel:
        await safe_send(bot, chat_id, "❌ Missing data")
        return
    accs = list(accs)
    slug = name_to_slug(channel["name"])
    msg = await safe_send(bot, chat_id, f"👥 Following #{slug} from {len(accs)} accounts...")
    if msg is None: return
    success, already, fail, results = 0, 0, 0, []
    for i, acc in enumerate(accs):
        try:
            result = await follow_channel(kick_session=acc["kick_session"], session_token=acc["session_token"], cf_clearance=acc["cf_clearance"], authorization=acc["authorization"], channel_slug=slug)
        except Exception as e:
            result = {"ok": False, "msg": str(e)[:80]}
        if result.get("ok"):
            if "already" in str(result.get("msg", "")).lower():
                icon = "ℹ️"
                already += 1
            else:
                icon = "✅"
                success += 1
        else:
            icon = "❌"
            fail += 1
        results.append(f"{icon} {acc['name']} — {result.get('msg', '?')}")
        if (i + 1) % 3 == 0 or i == len(accs) - 1:
            try: await msg.edit_text(_truncate(f"👥 Following #{slug}\n{LINE}\n\n  Progress: {i+1}/{len(accs)}\n\n" + "\n".join(results[-8:])))
            except Exception: pass
        if i < len(accs) - 1:
            await asyncio.sleep(2)
    try: await msg.edit_text(f"👥  {bold('FOLLOW  COMPLETE')}\n{LINE}\n\n  ▸ Channel : #{slug}\n  ▸ Total   : {len(accs)}\n\n  ✅ Success : {success}\n  ℹ️ Already : {already}\n  ❌ Failed  : {fail}")
    except Exception: pass


# ==================== SPECIAL LOOP (Multi-Account) — v5.24 ====================

async def special_account_worker(bot, chat_id, chatroom_id, acc_name):
    ch_name = sp.get_special_channel(chatroom_id).get("channel_name", "")
    print(f"[SPECIAL-DEBUG] Worker started for #{ch_name}, acc={acc_name}")
    start_time = time.time()
    
    # 👈 প্রতি ১০ ব্লকে ৫-৭ বার লেটার, বাকিগুলো মেসেজ
    def _make_plan():
        letter_count = random.randint(5, 7)
        msg_count_plan = 10 - letter_count
        plan = ["msg"] * msg_count_plan + ["letter"] * letter_count
        random.shuffle(plan)
        return plan
    
    base_plan = _make_plan()
    print(f"[SPECIAL] #{ch_name}: New 10-block plan → {base_plan}")
    
    try:
        block_no = 0
        while True:
            ch = sp.get_special_channel(chatroom_id)
            if not ch or ch.get("paused", False) or acc_name not in ch.get("account_names", []):
                print(f"[SPECIAL-DEBUG] Worker exiting: ch={bool(ch)}, paused={ch.get('paused') if ch else 'N/A'}, acc_in_list={acc_name in ch.get('account_names', []) if ch else False}")
                return
            
            block_no += 1
            cycle_pos = (block_no - 1) % 10
            
            # 👈 প্রতি 10 ব্লকে নতুন প্ল্যান
            if cycle_pos == 0 and block_no > 1:
                base_plan = _make_plan()
                print(f"[SPECIAL] #{ch_name}: New 10-block plan → {base_plan}")
            
            # 👈 Drift Fix: প্রতিটি ব্লকের জন্য বর্তমান সময় থেকে হিসাব
            now = time.time()
            if block_no == 1:
                block_start_time = now
                pick_min, wait_sec = 0, 0
            else:
                block_start_time = now
                pick_min = random.randint(1, 5)
                wait_sec = pick_min * 60
            
            block_end_time = block_start_time + SPECIAL_BLOCK_SECONDS
            target_send_time = block_start_time + wait_sec
            
            # Timer আপডেট (UI-তে দেখানোর জন্য)
            state = get_special_state(chatroom_id)
            
            while time.time() < target_send_time:
                ch = sp.get_special_channel(chatroom_id)
                if not ch or ch.get("paused", False) or acc_name not in ch.get("account_names", []): return
                remaining = target_send_time - time.time()
                state["next_in"] = max(0, int(remaining))
                state["timer_text"] = f"Block #{block_no} — {pick_min}min wait"
                await asyncio.sleep(min(5, max(0.1, remaining)))
                
            current_type = base_plan[cycle_pos]
            
            # 👈 নতুন লজিক: Letter OFF থাকলে msg-এ ফলব্যাক
            if current_type == "letter" and not sp.get_letter_channel(chatroom_id):
                print(f"[SPECIAL] #{ch_name}: Letter OFF → falling back to msg (block #{block_no})")
                current_type = "msg"
            
            # 👈 প্রতি ব্লকে ঠিক ১টি মেসেজ/লেটার
            msg = None
            if current_type == "msg":
                mode = sp.get_message_mode(chatroom_id)
                ch_name_raw = ch.get("channel_name", "") if ch else ""
                
                special_pool = sp.get_special_messages(chatroom_id)
                channel_pool = load_messages().get(ch_name_raw.lower(), [])
                general_pool = load_messages().get("global", [])
                
                if mode == "special": all_msgs = special_pool
                elif mode == "channel": all_msgs = channel_pool
                elif mode == "channel_general": all_msgs = channel_pool + general_pool 
                else: all_msgs = special_pool + channel_pool
                
                all_msgs = list(set(all_msgs))
                last_map = sp.get_last_sent_map(chatroom_id)
                now2 = time.time()
                eligible = [m for m in all_msgs if now2 - float(last_map.get(m) or 0) >= SPECIAL_MESSAGE_COOLDOWN]
                
                if eligible:
                    msg = random.choice(eligible)
                else:
                    print(f"[SPECIAL] #{ch_name}: No eligible msgs in pool (all in cooldown) — block #{block_no}")
            else:
                # current_type == "letter" এবং Letter ON
                msg = sp.generate_random_letters()
            
            if msg:
                acc = get_account(acc_name)
                if acc:
                    ok = False
                    for attempt in range(3):
                        try:
                            res = await send_kick_message(
                                kick_session=acc["kick_session"], session_token=acc["session_token"], 
                                cf_clearance=acc["cf_clearance"], authorization=acc["authorization"], 
                                chatroom_id=chatroom_id, content=msg
                            )
                            ok = bool(res.get("ok", False))
                        except Exception: ok = False
                        
                        if ok: break
                        await asyncio.sleep(5)
                        
                    if ok:
                        sp.mark_special_sent(chatroom_id, msg)
                        try: 
                            await bot.send_message(
                                chat_id=chat_id, 
                                text=_truncate(f"⭐  SPECIAL SENT  [#{ch_name_raw} #{block_no}]\n  ▸ Account : {acc_name}\n  ▸ Text: {msg}")
                            )
                        except Exception: pass
                        
            while time.time() < block_end_time:
                ch = sp.get_special_channel(chatroom_id)
                if not ch or ch.get("paused", False) or acc_name not in ch.get("account_names", []): return
                remaining = block_end_time - time.time()
                await asyncio.sleep(min(5, max(0.1, remaining)))

    except asyncio.CancelledError:
        print(f"[SPECIAL-DEBUG] Worker cancelled: #{ch_name}, acc={acc_name}")
        return
    except Exception as e:
        import traceback
        print(f"[SPECIAL-ERROR] Worker crashed: #{ch_name}, acc={acc_name} → {e}")
        traceback.print_exc()
        return

async def special_loop(bot, chat_id, chatroom_id):
    state = get_special_state(chatroom_id)
    state["started_at"] = time.time()
    state["is_live"] = True
    
    ch = sp.get_special_channel(chatroom_id)
    if not ch:
        state["is_live"] = False
        return
        
    accounts = ch.get("account_names", [])
    print(f"[SPECIAL-DEBUG] special_loop: #{ch.get('channel_name')} accounts={accounts}")
    if not accounts:
        print(f"[SPECIAL-DEBUG] No accounts for #{ch.get('channel_name')} — exiting")
        state["is_live"] = False
        return
        
    tasks = []
    for acc_name in accounts:
        task = asyncio.create_task(special_account_worker(bot, chat_id, chatroom_id, acc_name))
        tasks.append(task)
        
    try:
        while state.get("is_live"):
            await asyncio.sleep(5)
    except asyncio.CancelledError:
        for t in tasks: t.cancel()
        raise
    finally:
        state["is_live"] = False


# ==================== CHANNEL LOOP (Per-Channel Account & Message) ====================

async def channel_loop(bot, chat_id, chatroom_id):
    state = get_channel_state(chatroom_id)
    try:
        while True:
            if chatroom_id not in AUTO_TASK["tasks"]: return
            ch = get_channel_by_id(chatroom_id)
            if not ch or not ch.get("auto_live", False): return
            if not is_within_schedule():
                await asyncio.sleep(60)
                continue
            live_st = AUTO_TASK["live_status"].get(chatroom_id)
            if live_st is not True:
                await asyncio.sleep(60)
                continue

            now = time.time()
            shuf = AUTO_TASK["shuffle_by_channel"].setdefault(
                chatroom_id, {"order": [], "at": 0}
            )
            all_accs = get_active_accounts()
            if now - shuf["at"] > 7200 or not shuf["order"]:
                names = [a["name"] for a in all_accs]
                random.shuffle(names)
                shuf["order"] = names
                shuf["at"] = now
                print(f"[LOOP] #{ch['name']}: 2-hour rotation shuffle")

            current_accs = get_active_accounts()
            acc_mode = get_account_mode(chatroom_id)
            selected_accs = get_selected_accounts(chatroom_id)
            if acc_mode == "specific":
                if not selected_accs:
                    await asyncio.sleep(60)
                    continue
                filtered = []
                for name in selected_accs:
                    for a in current_accs:
                        if a["name"] == name:
                            filtered.append(a)
                            break
                if not filtered:
                    try:
                        await bot.send_message(chat_id=chat_id, text=f"❌ Channel #{ch['name']} — All selected accounts paused. Skipping.")
                    except Exception: pass
                    await asyncio.sleep(60)
                    continue
                accs = filtered
            else:
                accs = []
                order = shuf["order"]
                for name in order:
                    for a in current_accs:
                        if a["name"] == name:
                            accs.append(a)
                            break
                for a in current_accs:
                    if a["name"] not in order: accs.append(a)
            if not accs:
                await asyncio.sleep(30)
                continue

            for i, account in enumerate(accs):
                if chatroom_id not in AUTO_TASK["tasks"]: return
                ch = get_channel_by_id(chatroom_id)
                if not ch or not ch.get("auto_live", False): return
                if AUTO_TASK["live_status"].get(chatroom_id) is not True:
                    await asyncio.sleep(60)
                    break
                ch_name = ch["name"]
                custom = get_channel_delay(chatroom_id)
                if custom:
                    d_min, d_max = custom
                    d_label = f"Custom {d_min}-{d_max}s"
                else:
                    d_min, d_max, _ = get_delay_range()
                    d_label = f"Global {d_min}-{d_max}s"
                if is_antiban_enabled():
                    jitter = random.randint(-3, 3)
                    d_min = max(5, min(d_min + jitter, d_max))
                state["current_account"] = account["name"]
                msg_mode = get_message_mode(chatroom_id)
                if msg_mode == "custom":
                    msg_text = random_message(ch_name) or "🔥"
                else:
                    channel_msgs = load_messages().get(ch_name.lower(), [])
                    global_msgs = load_messages().get("global", [])
                    all_msgs = channel_msgs + global_msgs
                    msg_text = random.choice(all_msgs) if all_msgs else "🔥"
                status_code = 0
                ok_flag = False
                try:
                    result = await send_kick_message(kick_session=account["kick_session"], session_token=account["session_token"], cf_clearance=account["cf_clearance"], authorization=account["authorization"], chatroom_id=chatroom_id, content=msg_text)
                    ok_flag = bool(result.get("ok", False))
                    status_code = result.get("status", 0)
                except Exception as e:
                    print(f"[LOOP] Send error {account['name']}: {e}")
                    ok_flag = False
                record_message(account["name"], ok_flag)
                status_icon = "✅" if ok_flag else "❌"
                extra = f" | {status_code}" if not ok_flag and status_code else ""
                delay = random.randint(d_min, d_max)
                state["last_sent"] = {"channel": ch_name, "emote": msg_text, "at": datetime.now().strftime("%H:%M:%S")}
                state["next_delay"] = delay
                try: await bot.send_message(chat_id=chat_id, text=_truncate(f"{status_icon}  #{ch_name}  [{i+1}/{len(accs)}]  {account['name']}\n     💬 {msg_text}\n     ⏱ {delay}s ({d_label}){extra}"))
                except Exception: pass
                remaining = delay
                while remaining > 0:
                    if chatroom_id not in AUTO_TASK["tasks"]: return
                    step = min(5, remaining)
                    await asyncio.sleep(step)
                    remaining -= step
                    state["next_delay"] = max(0, remaining)
            state["current_account"] = None
    except asyncio.CancelledError:
        state["current_account"] = None
        state["next_delay"] = 0
        raise
    except Exception as e:
        print(f"Channel loop error for {chatroom_id}: {e}")
        state["current_account"] = None
        state["next_delay"] = 0


# ==================== LIVE CHECK ENDPOINT ====================

async def live_check_endpoint(request):
    secret = request.headers.get("x-secret", "")
    expected = os.getenv("LIVE_CHECK_SECRET", "")
    if not expected or not hmac.compare_digest(secret, expected):
        return web.Response(status=403, text="Forbidden")
    try:
        data = await request.json()
    except Exception:
        return web.Response(status=400, text="Invalid JSON")
    channel_slug = (data.get("channel") or "").lower().strip()
    raw_live = data.get("is_live")
    if isinstance(raw_live, bool): is_live = raw_live
    else: is_live = str(raw_live).strip().lower() in ("1", "true", "yes", "on")
    try:
        viewers = int(data.get("viewers") or 0)
    except (ValueError, TypeError):
        viewers = 0
    title = data.get("title") or ""
    try:
        source_ip = request.headers.get("cf-connecting-ip") or request.remote or ""
        if source_ip: log_ip(source_ip, "live_check")
    except Exception: pass
    slug_norm = name_to_slug(channel_slug)
    matches = [c for c in load_channels() if name_to_slug(c["name"]) == slug_norm]
    if not matches:
        return web.Response(status=404, text="Channel not found")
    if len(matches) > 1:
        print(f"[LIVE-CHECK] Ambiguous slug '{slug_norm}' matches {len(matches)} channels; using first")
    ch = matches[0]
    ch_id = ch["chatroom_id"]

    if sp.is_special_channel(ch_id):
        state = get_special_state(ch_id)
        task_running = is_special_running(ch_id)
        was_live_special = state.get("is_live", False)
        
        if was_live_special and not task_running:
            _reset_special_state(False, ch_id)
            was_live_special = False
            state = get_special_state(ch_id)

        sp_ch = sp.get_special_channel(ch_id)
        is_paused = sp_ch.get("paused", False) if sp_ch else False

        if is_live and not was_live_special:
            if not is_paused:
                _reset_special_state(True, ch_id)
                if BOT_INSTANCE is not None:
                    started = start_special_loop(BOT_INSTANCE, ADMIN_CHAT_ID, ch_id)
                    if started:
                        ch_obj = sp.get_special_channel(ch_id)
                        accs_list = ch_obj.get("account_names", [])
                        acc2 = f"{len(accs_list)} accounts" if accs_list else "❌ not set"
                        total_msgs = len(ch_obj.get("messages", []))
                        try:
                            await BOT_INSTANCE.send_message(
                                chat_id=ADMIN_CHAT_ID,
                                text=(f"⭐  {bold('SPECIAL LIVE DETECTED')}\n{LINE}\n\n"
                                      f"  ▸ Channel  : #{channel_slug}\n"
                                      f"  ▸ Accounts : {acc2}\n"
                                      f"  ▸ Messages : {total_msgs}\n"
                                      f"  ▸ Pattern  : 1 msg per 5-min block\n"
                                      f"  ▸ Cooldown : 30 min per message\n\n"
                                      f"  ▶ Timer started")
                            )
                        except Exception: pass
            else:
                try:
                    if BOT_INSTANCE:
                        await BOT_INSTANCE.send_message(chat_id=ADMIN_CHAT_ID, text=f"⏸ Special #{channel_slug} is LIVE but PAUSED. Skipping auto-start.")
                except Exception: pass
            log_event("live_start", f"[SPECIAL] #{channel_slug} live ({viewers} viewers)")
            
        elif not is_live and was_live_special:
            st = get_special_state(ch_id)
            duration = int(time.time() - st["started_at"]) if st.get("started_at") else 0
            sent, failed = st.get("sent", 0), st.get("failed", 0)
            last_msg, last_at = st.get("last_msg"), st.get("last_at")
            
            # 👈 CRITICAL FIX: End Message শুরুর আগেই loop stop
            # এতে কোনো নতুন ব্লক start হবে না এবং কোনো মেসেজ যাবে না
            stop_special_loop(ch_id)
            
            # 👈 End Message লজিক (রিট্রাই সহ, পজ চেক ছাড়া)
            end_msg = sp.get_end_message(ch_id)
            end_status = "❌ Not Set"
            
            if end_msg:
                accs = sp.get_special_accounts(ch_id)
                if accs:
                    acc = get_account(accs[0])
                    if acc:
                        success = False
                        retries = 5
                        for attempt in range(retries):
                            try:
                                res = await send_kick_message(
                                    kick_session=acc["kick_session"], session_token=acc["session_token"], 
                                    cf_clearance=acc["cf_clearance"], authorization=acc["authorization"], 
                                    chatroom_id=ch_id, content=end_msg
                                )
                                if res.get("ok", False):
                                    success = True
                                    break
                            except Exception:
                                pass
                            
                            if attempt < retries - 1:
                                await asyncio.sleep(3)
                        
                        if success:
                            end_status = f"✅ Sent: {end_msg}"
                        else:
                            end_status = f"❌ Failed after {retries} tries"
                    else:
                        end_status = "❌ Account not found"
                else:
                    end_status = "❌ No accounts selected"

            if BOT_INSTANCE is not None:
                try:
                    await BOT_INSTANCE.send_message(
                        chat_id=ADMIN_CHAT_ID,
                        text=(f"⭐  {bold('SPECIAL LIVE ENDED')}\n{LINE}\n\n"
                              f"  ▸ Channel  : #{channel_slug}\n"
                              f"  ▸ Duration : {duration // 60} min\n"
                              f"  ▸ Sent     : {sent}\n"
                              f"  ▸ Failed   : {failed}\n"
                              f"  ▸ Last     : {last_msg or '—'} ({last_at or '—'})\n"
                              f"  ▸ End Msg  : {end_status}")
                    )
                except Exception: pass
            log_event("live_end", f"[SPECIAL] #{channel_slug} ended")
        return web.Response(text="Special OK")

    if not is_auto_live_enabled(ch_id):
        return web.Response(text="Auto-live OFF")
    was_live = AUTO_TASK["live_status"].get(ch_id, False)
    AUTO_TASK["live_status"][ch_id] = is_live
    if BOT_INSTANCE is None:
        return web.Response(text="Bot not ready")
    if is_live and not was_live:
        log_event("live_start", f"#{channel_slug} live ({viewers} viewers)")
        if not is_channel_running(ch_id):
            started = start_channel_loop(BOT_INSTANCE, ADMIN_CHAT_ID, ch_id)
            if started:
                try:
                    await BOT_INSTANCE.send_message(
                        chat_id=ADMIN_CHAT_ID,
                        text=(f"🔴  {bold('LIVE  DETECTED')}\n{LINE}\n\n"
                              f"  ▸ Channel  : #{channel_slug}\n"
                              f"  ▸ Viewers  : {viewers}\n"
                              f"  ▸ Title    : {title[:80]}\n\n"
                              f"  ✅ Loop started")
                    )
                except Exception: pass
    elif not is_live and was_live:
        log_event("live_end", f"#{channel_slug} ended")
        if is_channel_running(ch_id):
            stop_channel_loop(ch_id)
            try:
                await BOT_INSTANCE.send_message(
                    chat_id=ADMIN_CHAT_ID,
                    text=(f"⚫  {bold('STREAM  ENDED')}\n{LINE}\n\n  ▸ Channel  : #{channel_slug}\n\n  🛑 Loop stopped")
                )
            except Exception: pass
    return web.Response(text="OK")


# ==================== CALLBACK HANDLER ====================

async def callback_handler(update: Update, context: ContextTypes.DEFAULT_TYPE):
    query = update.callback_query
    if query is None or query.from_user is None: return
    if not is_admin_cb(query):
        await safe_answer(query, "Access denied", show_alert=True)
        return
    data = query.data or ""
    chat_id = query.message.chat_id if query.message else None
    user_id = query.from_user.id
    PENDING.pop(user_id, None)

    if data.startswith("confirm:"):
        parts = data.split(":", 2)
        action, extra = parts[1] if len(parts) > 1 else "", parts[2] if len(parts) > 2 else ""
        await safe_answer(query)
        await handle_confirm(query, action, extra)
        return
    if data == "noop":
        await safe_answer(query)
        return

    # ---- Message Menu ----
    if data == "menu_messages":
        chans = load_channels()
        rows = [[InlineKeyboardButton("🌐 General Messages", callback_data="msg_chan:global")]]
        for i, c in enumerate(chans, 1):
            rows.append([InlineKeyboardButton(f"📢 {i}. {c['name']}", callback_data=f"msg_chan:{c['name']}")])
        rows.append([InlineKeyboardButton("🔙 Back", callback_data="menu_back")])
        await safe_answer(query)
        await safe_edit(query, render_messages(), InlineKeyboardMarkup(rows))
        return
    if data.startswith("msg_chan:"):
        ch_name = data.split(":", 1)[1]
        await safe_answer(query)
        await safe_edit(query, render_messages(ch_name), messages_kb(ch_name))
        return
    if data.startswith("msg_remove:"):
        parts = data.split(":", 2)
        ch_name, idx = parts[1], int(parts[2])
        ok, removed = remove_message_by_index(ch_name, idx)
        if ok:
            try: await save_backup()
            except Exception: pass
        await safe_answer(query, "✅ Removed" if ok else f"❌ {removed}", show_alert=True)
        await safe_edit(query, render_messages(ch_name), messages_kb(ch_name))
        return
    if data.startswith("msg_add:"):
        ch_name = data.split(":", 1)[1]
        PENDING[user_id] = {"action": "add_message", "data": {"channel": ch_name}, "at": time.time()}
        await safe_edit(query, f"➕  {bold('ADD  MESSAGE')}\n{LINE}\n\n  ▸ Channel : {ch_name.upper()}\n\n  Multi-line message দাও", back_kb())
        return
    if data.startswith("msg_reset_confirm:"):
        ch_name = data.split(":", 1)[1]
        await safe_edit(query, f"⚠️  {bold('CONFIRM')}\n{LINE}\n\n  #{ch_name.upper()} এর Messages reset?", confirm_kb(f"msg_reset:{ch_name}"))
        return

    # ---- Account view ----
    if data.startswith("acc_view:"):
        name = data.split(":", 1)[1]
        await safe_answer(query)
        await safe_edit(query, render_account_detail(name), account_detail_kb(name))
        return
    if data.startswith("acc_set_stake:"):
        name = data.split(":", 1)[1]
        acc = get_account(name)
        if not acc:
            await safe_answer(query, "❌ Not found", show_alert=True)
            return
        current = acc.get("stake_username", "") or "—"
        await safe_answer(query)
        PENDING[user_id] = {"action": "set_stake_username", "data": {"account_name": name}, "at": time.time()}
        await safe_edit(query, f"💎  {bold('SET  STAKE  USERNAME')}\n{LINE}\n\n  ▸ Account : {name}\n  ▸ Current : {current}\n\n  👇 Stake.com এর username type করো:\n\n  Example: john_doe\n  Min: 2 chars | Max: 40 chars", back_kb())
        return
    if data.startswith("acc_set_addy:"):
        name = data.split(":", 1)[1]
        acc = get_account(name)
        if not acc:
            await safe_answer(query, "❌ Not found", show_alert=True)
            return
        current = acc.get("addy_name", "") or "—"
        await safe_answer(query)
        PENDING[user_id] = {"action": "set_addy_name", "data": {"account_name": name}, "at": time.time()}
        await safe_edit(query, f"🏷  {bold('SET  ADDY  NAME')}\n{LINE}\n\n  ▸ Account : {name}\n  ▸ Current : {current}\n\n  👇 Type Addy text (max 100 chars):", back_kb())
        return
    if data.startswith("acc_pause:"):
        name = data.split(":", 1)[1]
        ok, msg = pause_account(name)
        if ok:
            log_event("account_paused", f"Paused: {name}")
            try: await save_backup()
            except Exception: pass
            await safe_answer(query, f"⏸ Paused: {name}", show_alert=True)
        else: await safe_answer(query, f"❌ {msg}", show_alert=True)
        await safe_edit(query, render_account_detail(name), account_detail_kb(name))
        return
    if data.startswith("acc_resume:"):
        name = data.split(":", 1)[1]
        ok, msg = resume_account(name)
        if ok:
            log_event("account_resumed", f"Resumed: {name}")
            try: await save_backup()
            except Exception: pass
            await safe_answer(query, f"▶️ Resumed: {name}", show_alert=True)
        else: await safe_answer(query, f"❌ {msg}", show_alert=True)
        await safe_edit(query, render_account_detail(name), account_detail_kb(name))
        return
    if data == "acc_pause_all":
        ok, msg = pause_all_accounts()
        log_event("account_paused", f"All paused: {msg}")
        try: await save_backup()
        except Exception: pass
        await safe_answer(query, f"⏸ {msg}", show_alert=True)
        await safe_edit(query, render_accounts(), accounts_kb())
        return
    if data == "acc_resume_all":
        ok, msg = resume_all_accounts()
        log_event("account_resumed", f"All resumed: {msg}")
        try: await save_backup()
        except Exception: pass
        await safe_answer(query, f"▶️ {msg}", show_alert=True)
        await safe_edit(query, render_accounts(), accounts_kb())
        return
    if data.startswith("acc_update_session:"):
        name = data.split(":", 1)[1]
        acc = get_account(name)
        if not acc:
            await safe_answer(query, "❌ Account not found", show_alert=True)
            return
        await safe_answer(query)
        PENDING[user_id] = {"action": "update_account_session", "data": {"account_name": name}, "at": time.time()}
        await safe_edit(query, f"🔄  {bold('UPDATE  SESSION')}\n{LINE}\n\n  ▸ Account : {name}\n\n  👇 Curl paste করো (auto-parse)", back_kb())
        return
    if data.startswith("acc_rename:"):
        name = data.split(":", 1)[1]
        await safe_answer(query)
        PENDING[user_id] = {"action": "rename_account", "data": {"account_name": name}, "at": time.time()}
        await safe_edit(query, f"✏️  {bold('UPDATE  NAME')}\n{LINE}\n\n  ▸ Current : {name}\n\n  👇 নতুন name type করো:", back_kb())
        return

    # ---- Channel view ----
    if data.startswith("chan_view:"):
        try: ch_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        await safe_answer(query)
        await safe_edit(query, render_channel_detail(ch_id), channel_detail_kb(ch_id))
        return
    if data.startswith("chan_toggle_live:"):
        try: ch_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        if sp.is_special_channel(ch_id):
            await safe_answer(query, "⭐ This channel is in Special mode", show_alert=True)
            return
        ok, new_state = toggle_auto_live(ch_id)
        if ok:
            try: await save_backup()
            except Exception: pass
            is_live = AUTO_TASK["live_status"].get(ch_id, False)
            if new_state and is_live and not is_channel_running(ch_id):
                start_channel_loop(context.bot, chat_id, ch_id)
            elif not new_state and is_channel_running(ch_id):
                stop_channel_loop(ch_id)
            state_text = "ON ✅" if new_state else "OFF ❌"
            await safe_answer(query, f"📡 Auto Live: {state_text}", show_alert=True)
        else: await safe_answer(query, "❌ Failed", show_alert=True)
        await safe_edit(query, render_channel_detail(ch_id), channel_detail_kb(ch_id))
        return
    if data.startswith("chan_delay_set:"):
        try: ch_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        ch = get_channel_by_id(ch_id)
        if not ch:
            await safe_answer(query, "❌ Not found", show_alert=True)
            return
        custom = get_channel_delay(ch_id)
        current_str = f"{custom[0]}-{custom[1]}s" if custom else "Global"
        await safe_answer(query)
        PENDING[user_id] = {"action": "set_channel_delay", "data": {"chatroom_id": ch_id}, "at": time.time()}
        await safe_edit(query, f"⏱  {bold('SET  CUSTOM  DELAY')}\n{LINE}\n\n  ▸ Channel : #{ch['name']}\n  ▸ Current : {current_str}\n\n  Send: `<min> <max>` seconds\n\n  Example: `120 180`", back_kb())
        return
    if data.startswith("chan_delay_clear:"):
        try: ch_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        ok, msg = clear_channel_delay(ch_id)
        if ok:
            try: await save_backup()
            except Exception: pass
            await safe_answer(query, "✅ Reset to Global", show_alert=True)
        else: await safe_answer(query, f"❌ {msg}", show_alert=True)
        await safe_edit(query, render_channel_detail(ch_id), channel_detail_kb(ch_id))
        return
    if data.startswith("chan_delay_toggle:"):
        try: ch_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        ok, new_mode = toggle_delay_mode(ch_id)
        if ok:
            try: await save_backup()
            except Exception: pass
            label = "⏱ CUSTOM" if new_mode == "custom" else "🌐 GENERAL"
            await safe_answer(query, f"✅ Delay Mode: {label}", show_alert=True)
        else: await safe_answer(query, "❌ Failed", show_alert=True)
        await safe_edit(query, render_channel_detail(ch_id), channel_detail_kb(ch_id))
        return
    if data.startswith("chan_acc_mode:"):
        try: ch_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        ok, new_mode = toggle_account_mode(ch_id)
        if ok:
            try: await save_backup()
            except Exception: pass
            await safe_answer(query, f"👤 Account Mode: {new_mode.upper()}", show_alert=True)
        else: await safe_answer(query, "❌ Failed", show_alert=True)
        await safe_edit(query, render_channel_detail(ch_id), channel_detail_kb(ch_id))
        return
    if data.startswith("chan_sel_accs:"):
        try: ch_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        await safe_answer(query)
        await safe_edit(query, f"👤  {bold('SELECT  ACCOUNTS')}\n{LINE}\n\n  ▸ Channel : #{get_channel_by_id(ch_id)['name']}\n\n  👇 Click to toggle accounts:", channel_select_accounts_kb(ch_id))
        return
    if data.startswith("chan_tgl_acc:"):
        parts = data.split(":")
        try: ch_id, acc_name = int(parts[1]), parts[2]
        except (ValueError, IndexError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        ok, _ = toggle_selected_account(ch_id, acc_name)
        if ok:
            try: await save_backup()
            except Exception: pass
            await safe_answer(query, "✅ Updated", show_alert=False)
        else: await safe_answer(query, "❌ Failed", show_alert=True)
        await safe_edit(query, f"👤  {bold('SELECT  ACCOUNTS')}\n{LINE}\n\n  ▸ Channel : #{get_channel_by_id(ch_id)['name']}\n\n  👇 Click to toggle accounts:", channel_select_accounts_kb(ch_id))
        return
    if data.startswith("chan_msg_mode:"):
        try: ch_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        ok, new_mode = toggle_message_mode(ch_id)
        if ok:
            try: await save_backup()
            except Exception: pass
            label = "💬 Custom Only" if new_mode == "custom" else "💬 Custom + General"
            await safe_answer(query, f"✅ {label}", show_alert=True)
        else: await safe_answer(query, "❌ Failed", show_alert=True)
        await safe_edit(query, render_channel_detail(ch_id), channel_detail_kb(ch_id))
        return
    if data == "chan_sync":
        await safe_answer(query, "🔄 Syncing...")
        try:
            ok, info = await sync_to_worker()
            if ok:
                count = info.get("count", 0)
                channels = info.get("channels", [])
                ch_list = "\n".join(f"  ✅ #{c}" for c in channels) if channels else "  —"
                await safe_edit(query, f"🔄  {bold('SYNC  COMPLETE')}\n{LINE}\n\n  ▸ Status   : ✅ Synced\n  ▸ Count    : {count}\n\n  {bold('CHANNELS  IN  WORKER')}\n{ch_list}", channels_kb())
            else:
                err = info.get("error") or info.get("response") or info
                await safe_edit(query, f"❌  {bold('SYNC  FAILED')}\n{LINE}\n\n  Error: {str(err)[:200]}", channels_kb())
        except Exception as e:
            await safe_edit(query, f"❌ Sync error: {str(e)[:200]}", channels_kb())
        return

    # ---- Stats view ----
    if data.startswith("stat_view:"):
        name = data.split(":", 1)[1]
        await safe_answer(query)
        acc = get_account(name)
        today = get_today_stats(name)
        total = get_account_stats(name)
        added = (acc or {}).get("added_at", "—").replace("T", " ")
        stake = (acc or {}).get("stake_username", "") or "—"
        text = (f"📊  {bold('STATS')}  —  {name}\n{LINE}\n\n  ▸ Added : {added}\n  ▸ Stake : 💎 {stake}\n\n  {bold('TODAY')}\n  ▸ Sent  : {today['sent']}\n  ▸ Fail  : {today['failed']}\n\n  {bold('ALL TIME')}\n  ▸ Sent  : {total['total_sent']}\n  ▸ Fail  : {total['total_failed']}")
        await safe_edit(query, text, account_detail_kb(name))
        return

    # ---- Delay mode set ----
    if data.startswith("delay_set:"):
        new_mode = data.split(":", 1)[1]
        ok, msg = save_mode(new_mode)
        if ok:
            preset = DELAY_PRESETS[new_mode]
            try: await save_backup()
            except Exception: pass
            await safe_answer(query, f"✅ Set to {preset['icon']} {preset['label']}", show_alert=True)
        else: await safe_answer(query, f"❌ {msg}", show_alert=True)
        await safe_edit(query, render_delay_menu(), delay_kb())
        return

    # ---- Health Check ----
    if data == "health_check_all":
        accs = load_accounts()
        if not accs:
            await safe_answer(query, "❌ No accounts", show_alert=True)
            return
        await safe_answer(query, "🔄 Starting...")
        try: msg = await query.edit_message_text(f"🩺  {bold('REAL  HEALTH  CHECK')}\n{LINE}\n\n  ▸ Total: {len(accs)}\n\n  🔄 Starting...")
        except Exception: return
        status_list = []
        edit_lock = asyncio.Lock()
        async def progress_callback(idx, total, account, result):
            icon = "✅" if result.get("ok") else "❌"
            status_list.append(f"{icon} {account['name']} — {result.get('msg', '?')}")
            lines = [f"🩺  {bold('REAL  HEALTH  CHECK')}", LINE, "", f"  Progress: {idx}/{total}", ""]
            for s in status_list[-8:]: lines.append(f"  {s}")
            async with edit_lock:
                try: await msg.edit_text(_truncate("\n".join(lines)))
                except Exception: pass
        await check_all_accounts_with_delay(accs, progress_callback)
        try: await save_backup()
        except Exception: pass
        try: await msg.edit_text(render_health(), reply_markup=health_kb())
        except Exception: pass
        log_event("health_check", f"Checked {len(accs)} accounts")
        all_h = get_all_health()
        dead = [n for n, h in all_h.items() if not h.get("ok")]
        if dead:
            try: await context.bot.send_message(chat_id=chat_id, text=_truncate(f"🚨  {bold('DEAD  ACCOUNTS')}\n{LINE}\n\n" + "\n".join(f"  ❌ {n}" for n in dead)))
            except Exception: pass
        return

    # ---- Manual menu ----
    if data == "menu_manual":
        accs = load_accounts()
        chans = load_channels()
        if not accs:
            await safe_answer(query, "❌ No accounts", show_alert=True)
            return
        if not chans:
            await safe_answer(query, "❌ No channels", show_alert=True)
            return
        await safe_edit(query, render_manual_menu(), manual_menu_kb())
        return
    if data == "manual_all":
        chans = load_channels()
        if not chans:
            await safe_answer(query, "❌ No channels", show_alert=True)
            return
        await safe_edit(query, render_manual_all_prompt(), manual_channel_kb("manual_all_chan"))
        return
    if data.startswith("manual_all_chan:"):
        try: ch_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        channel = get_channel_by_id(ch_id)
        if not channel:
            await safe_answer(query, "❌ Not found", show_alert=True)
            return
        accs = load_accounts()
        await safe_answer(query, "📝 Send message now")
        PENDING[user_id] = {"action": "manual_all_message", "data": {"chatroom_id": ch_id, "channel_name": channel["name"]}, "at": time.time()}
        await safe_edit(query, f"📤  {bold('SEND  FROM  ALL')}\n{LINE}\n\n  ▸ Channel : #{channel['name']}\n  ▸ Accounts: {len(accs)}\n\n  👇 message type করো:", back_kb())
        return
    if data == "manual_one":
        accs = load_accounts()
        if not accs:
            await safe_answer(query, "❌ No accounts", show_alert=True)
            return
        await safe_edit(query, render_manual_one_account_prompt(), manual_one_accounts_kb())
        return
    if data.startswith("manual_one_acc:"):
        acc_name = data.split(":", 1)[1]
        acc = get_account(acc_name)
        if not acc:
            await safe_answer(query, "❌ Not found", show_alert=True)
            return
        await safe_answer(query)
        await safe_edit(query, render_manual_one_channel_prompt(acc_name), manual_channel_kb_with_account("manual_one_chan", acc_name))
        return
    if data.startswith("manual_one_chan:"):
        parts = data.split(":", 2)
        if len(parts) < 3:
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        try: ch_id = int(parts[1])
        except ValueError:
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        acc_name = parts[2]
        channel = get_channel_by_id(ch_id)
        if not channel:
            await safe_answer(query, "❌ Not found", show_alert=True)
            return
        await safe_answer(query, "📝 Send message now")
        PENDING[user_id] = {"action": "manual_one_message", "data": {"chatroom_id": ch_id, "channel_name": channel["name"], "account_name": acc_name}, "at": time.time()}
        await safe_edit(query, f"📩  {bold('SEND  FROM  ONE')}\n{LINE}\n\n  ▸ Account : {acc_name}\n  ▸ Channel : #{channel['name']}\n\n  👇 message type করো:", back_kb())
        return

    # ---- Follow ----
    if data == "menu_follow":
        accs = load_accounts()
        chans = load_channels()
        if not accs or not chans:
            await safe_answer(query, "❌ Need accounts + channels", show_alert=True)
            return
        await safe_edit(query, render_follow_menu(), follow_kb())
        return
    if data.startswith("follow_chan:"):
        try: ch_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        channel = get_channel_by_id(ch_id)
        if not channel:
            await safe_answer(query, "❌ Not found", show_alert=True)
            return
        accs = load_accounts()
        await safe_answer(query, "🔄 Following...")
        await safe_edit(query, f"👥  {bold('FOLLOWING')}\n{LINE}\n\n  Channel : #{channel['name']}\n  Accounts: {len(accs)}\n\n  Starting...")
        await follow_all_to_channel(context.bot, chat_id, ch_id)
        return

    # ---- Custom Send ----
    if data == "menu_custom":
        accs = load_accounts()
        chans = load_channels()
        if not accs or not chans:
            await safe_answer(query, "❌ Need accounts + channels", show_alert=True)
            return
        target = load_target_channel()
        target_name = f"#{target['name']}" if target else "❌ Not set"
        cmds = load_custom_commands()
        await safe_answer(query)
        await safe_edit(query, f"🚀  {bold('CUSTOM  SEND')}\n{LINE}\n\n  ▸ Target Ch : {target_name}\n  ▸ Commands  : {len(cmds)}\n\n  👇 Option select করো:", custom_send_kb())
        return
    if data == "custom_change_target":
        chans = load_channels()
        if not chans:
            await safe_answer(query, "❌ No channels", show_alert=True)
            return
        await safe_answer(query)
        await safe_edit(query, f"📢  {bold('SELECT  TARGET')}\n{LINE}\n\n  👇 Channel select করো:", custom_target_kb())
        return
    if data.startswith("custom_set_target:"):
        try: ch_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        ch = get_channel_by_id(ch_id)
        if not ch:
            await safe_answer(query, "❌ Not found", show_alert=True)
            return
        save_target_channel(ch_id, ch["name"])
        await safe_answer(query, f"✅ Target: #{ch['name']}", show_alert=True)
        try: await save_backup()
        except Exception: pass
        target = load_target_channel()
        cmds = load_custom_commands()
        await safe_edit(query, f"🚀  {bold('CUSTOM  SEND')}\n{LINE}\n\n  ▸ Target Ch : #{target['name']}\n  ▸ Commands  : {len(cmds)}\n\n  👇 Option select করো:", custom_send_kb())
        return

    # ---- Command Delay Menu ----
    if data == "cmd_delay_menu":
        await safe_answer(query)
        await safe_edit(query, f"⏱  {bold('COMMAND  DELAY')}\n{LINE}\n\n  ▸ Current : {CMD_DELAY['label']}\n\n  👇 Delay Range select করো:", cmd_delay_kb())
        return
    if data.startswith("cmd_delay_set:"):
        val = data.split(":", 1)[1]
        if val == "1": CMD_DELAY["min"], CMD_DELAY["max"], CMD_DELAY["label"] = 1.0, 1.0, "1s"
        elif val == "1-3": CMD_DELAY["min"], CMD_DELAY["max"], CMD_DELAY["label"] = 1.0, 3.0, "1-3s"
        elif val == "30-60": CMD_DELAY["min"], CMD_DELAY["max"], CMD_DELAY["label"] = 30.0, 60.0, "30-60s"
        elif val == "60-120": CMD_DELAY["min"], CMD_DELAY["max"], CMD_DELAY["label"] = 60.0, 120.0, "60-120s"
        try:
            set_setting("cmd_delay_min", CMD_DELAY["min"]); set_setting("cmd_delay_max", CMD_DELAY["max"]); set_setting("cmd_delay_label", CMD_DELAY["label"])
        except Exception: pass
        try: await save_backup()
        except Exception: pass
        await safe_answer(query, f"✅ Delay set: {CMD_DELAY['label']}", show_alert=True)
        await safe_edit(query, f"⏱  {bold('COMMAND  DELAY')}\n{LINE}\n\n  ▸ Current : {CMD_DELAY['label']}\n\n  👇 Delay Range select করো:", cmd_delay_kb())
        return
    if data == "cmd_delay_custom":
        await safe_answer(query)
        PENDING[user_id] = {"action": "cmd_delay_custom", "at": time.time()}
        await safe_edit(query, f"✏️  {bold('CUSTOM  DELAY')}\n{LINE}\n\n  👇 Format: `<min> <max>` (seconds)\n\n  Example: `15 30`", back_kb())
        return

    # ---- Auto Trigger Menu ----
    if data == "menu_trigger":
        await safe_answer(query)
        try:
            text = render_trigger_menu()
            kb = trigger_channel_kb()
            await safe_edit(query, text, kb)
        except Exception as e:
            print(f"[TRIGGER MENU ERROR] {e}")
            await safe_edit(query, f"❌ Error: {str(e)[:100]}", back_kb())
        return
    if data == "trigger_delay_menu":
        await safe_answer(query)
        await safe_edit(query, f"⏱  {bold('TRIGGER  DELAY')}\n{LINE}\n\n  ▸ Current : {TRIGGER_DELAY['label']}\n\n  👇 Select delay:", trigger_delay_kb())
        return
    if data.startswith("trigger_set_delay:"):
        try: val = float(data.split(":", 1)[1])
        except (ValueError, IndexError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        TRIGGER_DELAY["value"], TRIGGER_DELAY["label"] = val, f"{val}s"
        try:
            set_setting("trigger_delay_value", val); set_setting("trigger_delay_label", f"{val}s")
        except Exception: pass
        try: await save_backup()
        except Exception: pass
        await safe_answer(query, f"✅ Delay set to {val}s", show_alert=True)
        await safe_edit(query, render_trigger_menu(), trigger_channel_kb())
        return
    if data == "trigger_custom_delay":
        await safe_answer(query)
        PENDING[user_id] = {"action": "set_trigger_delay", "at": time.time()}
        await safe_edit(query, f"✏️  {bold('CUSTOM  DELAY')}\n{LINE}\n\n  👇 Type delay in seconds (e.g., `2.5` or `1.5`):", back_kb())
        return
    if data.startswith("trigger_view:"):
        ch_name = data.split(":", 1)[1]
        await safe_answer(query)
        await safe_edit(query, render_trigger_detail(ch_name), trigger_detail_kb(ch_name))
        return
    if data.startswith("trigger_add:"):
        ch_name = data.split(":", 1)[1]
        await safe_answer(query)
        PENDING[user_id] = {"action": "add_trigger_name", "data": {"channel": ch_name}, "at": time.time()}
        await safe_edit(query, f"➕  {bold('ADD  TRIGGER')}\n{LINE}\n\n  ▸ Channel : #{ch_name}\n\n  👇 Type a name for this trigger (e.g., `Giveaway`):", back_kb())
        return
    if data.startswith("trigger_edit:"):
        parts = data.split(":")
        try: ch_name, idx = parts[1], int(parts[2])
        except (IndexError, ValueError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        await safe_answer(query)
        await safe_edit(query, render_trigger_edit(ch_name, idx), trigger_edit_kb(ch_name, idx))
        return
    if data.startswith("trigger_set_receive:"):
        parts = data.split(":")
        try: ch_name, idx = parts[1], int(parts[2]); t_name = get_triggers(ch_name)[idx]["name"]
        except (IndexError, ValueError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        await safe_answer(query)
        PENDING[user_id] = {"action": "set_trigger_receive", "data": {"channel": ch_name, "idx": idx, "name": t_name}, "at": time.time()}
        await safe_edit(query, f"📥  {bold('SET  RECEIVE')}\n{LINE}\n\n  👇 Paste the EXACT message that will come from Telegram:\n  (e.g., `!addpoints all 1`)", back_kb())
        return
    if data.startswith("trigger_set_send:"):
        parts = data.split(":")
        try: ch_name, idx = parts[1], int(parts[2]); t_name = get_triggers(ch_name)[idx]["name"]
        except (IndexError, ValueError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        await safe_answer(query)
        PENDING[user_id] = {"action": "set_trigger_send", "data": {"channel": ch_name, "idx": idx, "name": t_name}, "at": time.time()}
        await safe_edit(query, f"📤  {bold('SET  SEND')}\n{LINE}\n\n  👇 Paste the EXACT message to send to Kick from all accounts:\n  (e.g., `[emote:5757560:classybeefAsteak]`)", back_kb())
        return
    if data.startswith("trigger_set_stake:"):
        parts = data.split(":")
        try: ch_name, idx = parts[1], int(parts[2]); t_name = get_triggers(ch_name)[idx]["name"]
        except (IndexError, ValueError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        update_trigger(ch_name, t_name, "send", "[STAKE]")
        try: await save_backup()
        except Exception: pass
        await safe_answer(query, "✅ Set to [STAKE]", show_alert=True)
        await safe_edit(query, render_trigger_edit(ch_name, idx), trigger_edit_kb(ch_name, idx))
        return
    if data.startswith("trigger_set_reply:"):
        parts = data.split(":")
        try: ch_name, idx = parts[1], int(parts[2]); t_name = get_triggers(ch_name)[idx]["name"]
        except (IndexError, ValueError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        update_trigger(ch_name, t_name, "send", "[AUTO_REPLY] I am here!")
        try: await save_backup()
        except Exception: pass
        await safe_answer(query, "✅ Set to Auto-Reply", show_alert=True)
        await safe_edit(query, render_trigger_edit(ch_name, idx), trigger_edit_kb(ch_name, idx))
        return
    if data.startswith("trigger_remove:"):
        parts = data.split(":", 2)
        try: ch_name, idx = parts[1], int(parts[2])
        except (IndexError, ValueError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        triggers = get_triggers(ch_name)
        if 0 <= idx < len(triggers):
            remove_trigger(ch_name, idx)
            try: await save_backup()
            except Exception: pass
            await safe_answer(query, f"🗑️ Removed", show_alert=True)
        await safe_edit(query, render_trigger_detail(ch_name), trigger_detail_kb(ch_name))
        return
    if data == "trigger_toggle":
        global TRIGGER_ENABLED
        TRIGGER_ENABLED = not TRIGGER_ENABLED
        try: set_setting("trigger_enabled", TRIGGER_ENABLED)
        except Exception: pass
        try: await save_backup()
        except Exception: pass
        status = "ON 🟢" if TRIGGER_ENABLED else "OFF 🔴"
        await safe_answer(query, f"Auto Trigger: {status}", show_alert=True)
        await safe_edit(query, render_trigger_menu(), trigger_channel_kb())
        return

    # ---- Ticket menu ----
    if data == "ticket_menu":
        target = load_target_channel()
        if not target or (target.get("name") or "").lower() != "classybeef":
            await safe_answer(query, "❌ Ticket only for classybeef", show_alert=True)
            return
        accs = get_ticket_accounts()
        with_stake = [a for a in accs if (a.get("stake_username") or "").strip()]
        if not with_stake:
            await safe_answer(query, "❌ No account has stake username set", show_alert=True)
            return
        await safe_answer(query)
        await safe_edit(query, f"🎫  {bold('TICKET  MENU')}\n{LINE}\n\n  ▸ Channel    : #{target['name']}\n  ▸ With stake : 💎 {len(with_stake)}/{len(accs)}\n\n  👇 Option select করো:", ticket_menu_kb())
        return
    if data == "ticket_acc_settings":
        accs = get_active_accounts()
        rows, row = [], []
        for a in accs:
            is_paused = a.get("ticket_paused", False)
            icon = "⏸ " if is_paused else "▶️ "
            display_name = a['name'] if len(a['name']) <= 12 else a['name'][:10] + ".."
            row.append(InlineKeyboardButton(f"{icon} {display_name}", callback_data=f"ticket_toggle_acc:{a['name']}"))
            if len(row) == 2:
                rows.append(row)
                row = []
        if row: rows.append(row)
        rows.append([InlineKeyboardButton("🔙 Back", callback_data="ticket_menu")])
        await safe_answer(query)
        await safe_edit(query, f"⚙️  {bold('TICKET  ACCOUNTS')}\n{LINE}\n\n  ▸ এই মেনু থেকে অ্যাকাউন্ট পজ/রিজিউম করলে\n    শুধু টিকিট সেকশনে প্রভাব পড়বে।\n\n  👇 ক্লিক করে চেঞ্জ করুন:", InlineKeyboardMarkup(rows))
        return
    if data.startswith("ticket_toggle_acc:"):
        name = data.split(":", 1)[1]
        current = is_ticket_paused(name)
        set_ticket_paused(name, not current)
        status = "Resumed ▶️" if current else "Paused ⏸"
        await safe_answer(query, f"✅ {name}: {status}", show_alert=True)
        accs = get_active_accounts()
        rows, row = [], []
        for a in accs:
            is_p = a.get("ticket_paused", False)
            icon = "⏸ " if is_p else "▶️ "
            display_name = a['name'] if len(a['name']) <= 12 else a['name'][:10] + ".."
            row.append(InlineKeyboardButton(f"{icon} {display_name}", callback_data=f"ticket_toggle_acc:{a['name']}"))
            if len(row) == 2:
                rows.append(row)
                row = []
        if row: rows.append(row)
        rows.append([InlineKeyboardButton("🔙 Back", callback_data="ticket_menu")])
        await safe_edit(query, f"⚙️  {bold('TICKET  ACCOUNTS')}\n{LINE}\n\n  ▸ এই মেনু থেকে অ্যাকাউন্ট পজ/রিজিউম করলে\n    শুধু টিকিট সেকশনে প্রভাব পড়বে।\n\n  👇 ক্লিক করে চেঞ্জ করুন:", InlineKeyboardMarkup(rows))
        return
    if data == "ticket_all":
        target = load_target_channel()
        if not target or (target.get("name") or "").lower() != "classybeef":
            await safe_answer(query, "❌ Only classybeef", show_alert=True)
            return
        accs = get_ticket_accounts()
        with_stake = [a for a in accs if (a.get("stake_username") or "").strip()]
        if not with_stake:
            await safe_answer(query, "❌ No stake usernames", show_alert=True)
            return
        await safe_answer(query)
        PENDING[user_id] = {"action": "ticket_all_send", "data": {}, "at": time.time()}
        await safe_edit(query, f"🎫  {bold('TICKET  ALL')}\n{LINE}\n\n  ▸ Channel    : #{target['name']}\n  ▸ Accounts   : {len(with_stake)} (with stake)\n  ▸ Delay      : {CMD_DELAY['label']}\n\n  👇 Number/Amount type করো:\n\n  Example: 2\n  Message হবে (প্রতি account):\n  !ticket 2 <username>", back_kb())
        return
    if data == "ticket_custom_range":
        target = load_target_channel()
        if not target or (target.get("name") or "").lower() != "classybeef":
            await safe_answer(query, "❌ Only classybeef", show_alert=True)
            return
        accs = get_ticket_accounts()
        with_stake = [a for a in accs if (a.get("stake_username") or "").strip()]
        if not with_stake:
            await safe_answer(query, "❌ No stake usernames", show_alert=True)
            return
        await safe_answer(query)
        PENDING[user_id] = {"action": "ticket_range_send", "data": {}, "at": time.time()}
        await safe_edit(query, f"🎫  {bold('TICKET  RANGE')}\n{LINE}\n\n  ▸ Channel    : #{target['name']}\n  ▸ Accounts   : {len(with_stake)} (with stake)\n  ▸ Delay      : {CMD_DELAY['label']}\n\n  👇 Range type করো `<min> <max>`:\n\n  Example: `5 10`\n  Bot randomly 1 number pick korbe\n  Message হবে: !ticket <random> <username>", back_kb())
        return
    if data == "custom_ticket_rand_only":
        target = load_target_channel()
        if not target:
            await safe_answer(query, "❌ Target set করা নেই", show_alert=True)
            return
        accs = get_ticket_accounts()
        if not accs:
            await safe_answer(query, "❌ No active accounts", show_alert=True)
            return
        await safe_answer(query)
        PENDING[user_id] = {"action": "custom_ticket_rand_only_send", "data": {}, "at": time.time()}
        await safe_edit(query, f"🎲  {bold('RANDOM TICKET ONLY')}\n{LINE}\n\n  ▸ Target  : #{target['name']}\n  ▸ Accounts: {len(accs)}\n  ▸ Format  : !ticket <random_number>\n\n  👇 Range type করো `<min> <max>`:\n\n  Example: `2 4`", back_kb())
        return
    if data == "ticket_custom":
        target = load_target_channel()
        if not target or (target.get("name") or "").lower() != "classybeef":
            await safe_answer(query, "❌ Only classybeef", show_alert=True)
            return
        accs = get_ticket_accounts()
        with_stake = [a for a in accs if (a.get("stake_username") or "").strip()]
        if not with_stake:
            await safe_answer(query, "❌ No stake usernames", show_alert=True)
            return
        await safe_answer(query)
        await safe_edit(query, f"🎫  {bold('TICKET  CUSTOM')}\n{LINE}\n\n  👇 Account select করো:", ticket_accounts_kb())
        return
    if data.startswith("ticket_acc:"):
        acc_name = data.split(":", 1)[1]
        acc = get_account(acc_name)
        if not acc:
            await safe_answer(query, "❌ Account not found", show_alert=True)
            return
        stake = (acc.get("stake_username") or "").strip()
        if not stake:
            await safe_answer(query, "❌ No stake username", show_alert=True)
            return
        await safe_answer(query)
        PENDING[user_id] = {"action": "ticket_send", "data": {"account_name": acc_name, "stake": stake}, "at": time.time()}
        await safe_edit(query, f"🎫  {bold('TICKET  SEND')}\n{LINE}\n\n  ▸ Account : {acc_name}\n  ▸ Stake   : 💎 {stake}\n\n  👇 Number type করো:\n\n  Example: 2\n  Message হবে: !ticket 2 {stake}", back_kb())
        return

    # ---- Random Emote ----
    if data == "custom_random_emote":
        target = load_target_channel()
        if not target:
            await safe_answer(query, "❌ Target set করা নেই", show_alert=True)
            return
        accs = get_active_accounts()
        if not accs:
            await safe_answer(query, "❌ No active accounts", show_alert=True)
            return
        accs = list(accs)
        random.shuffle(accs)
        await safe_answer(query, "🎲 Sending unique emote per account...")
        try: msg = await query.edit_message_text(f"🎲  {bold('RANDOM  EMOTE')}\n{LINE}\n\n  ▸ Target  : #{target['name']}\n  ▸ Accounts: {len(accs)}\n  ▸ Mode    : ✅ Unique per account\n  ▸ Delay   : {CMD_DELAY['label']}\n\n  Starting...")
        except Exception: return
        pool = random.sample(GLOBAL_EMOTES, len(GLOBAL_EMOTES))
        pool_idx = 0
        success, fail, results = 0, 0, []
        for i, acc in enumerate(accs):
            if pool_idx >= len(pool):
                pool = random.sample(GLOBAL_EMOTES, len(GLOBAL_EMOTES))
                pool_idx = 0
            emote = pool[pool_idx]
            pool_idx += 1
            try:
                r = await send_kick_message(kick_session=acc["kick_session"], session_token=acc["session_token"], cf_clearance=acc["cf_clearance"], authorization=acc["authorization"], chatroom_id=target["chatroom_id"], content=emote)
                ok = bool(r.get("ok", False))
            except Exception as e:
                ok = False
                r = {"msg": str(e)[:80]}
            record_message(acc["name"], ok)
            if ok: success += 1
            else: fail += 1
            results.append(f"{'✅' if ok else '❌'} {acc['name']} → {emote[:28]}")
            if (i + 1) % 3 == 0 or i == len(accs) - 1:
                try: await msg.edit_text(_truncate(f"🎲  {bold('RANDOM  EMOTE')}\n{LINE}\n\n  Progress: {i+1}/{len(accs)}\n  ✅ {success} | ❌ {fail}\n\n" + "\n".join(results[-8:])))
                except Exception: pass
            if i < len(accs) - 1:
                await asyncio.sleep(random.uniform(CMD_DELAY["min"], CMD_DELAY["max"]))
        log_event("custom_send", f"Random Emote per-account → #{target['name']}")
        try: await save_backup()
        except Exception: pass
        try: await msg.edit_text(_truncate(f"✅  {bold('RANDOM  EMOTE  DONE')}\n{LINE}\n\n  ▸ Channel : #{target['name']}\n  ▸ Success : {success}\n  ▸ Failed  : {fail}\n\n" + "\n".join(results[-15:])))
        except Exception: pass
        return

    # ---- Stake broadcast ----
    if data == "custom_stake":
        target = load_target_channel()
        if not target:
            await safe_answer(query, "❌ Target set করা নেই", show_alert=True)
            return
        accs = get_ticket_accounts()
        if not accs:
            await safe_answer(query, "❌ No active accounts", show_alert=True)
            return
        with_stake = [a for a in accs if (a.get("stake_username") or "").strip()]
        if not with_stake:
            await safe_answer(query, "❌ কোনো active account এ stake username নেই", show_alert=True)
            return
        await safe_answer(query, f"💎 Broadcasting {len(with_stake)} accounts...")
        try: await query.edit_message_text(f"💎  {bold('STAKE  BROADCAST')}\n{LINE}\n\n  ▸ Target  : #{target['name']}\n  ▸ Accounts: {len(with_stake)}\n  ▸ Delay   : {CMD_DELAY['label']}\n\n  Starting...")
        except Exception: pass
        log_event("custom_send", f"Stake broadcast → #{target['name']}")
        try: await save_backup()
        except Exception: pass
        await broadcast_to_all(context.bot, chat_id, target["chatroom_id"], target["name"], "stake")
        return

    # ---- Addy broadcast ----
    if data == "custom_addy":
        target = load_target_channel()
        if not target:
            await safe_answer(query, "❌ Target set করা নেই", show_alert=True)
            return
        accs = get_active_accounts()
        if not accs:
            await safe_answer(query, "❌ No active accounts", show_alert=True)
            return
        with_addy = [a for a in accs if (a.get("addy_name") or "").strip()]
        if not with_addy:
            await safe_answer(query, "❌ কোনো active account এ addy set নেই", show_alert=True)
            return
        await safe_answer(query, f"🏷 Broadcasting {len(with_addy)} accounts...")
        try: await query.edit_message_text(f"🏷  {bold('ADDY  BROADCAST')}\n{LINE}\n\n  ▸ Target  : #{target['name']}\n  ▸ Accounts: {len(with_addy)}\n  ▸ Delay   : {CMD_DELAY['label']}\n\n  Starting...")
        except Exception: pass
        log_event("custom_send", f"Addy broadcast → #{target['name']}")
        try: await save_backup()
        except Exception: pass
        await broadcast_to_all(context.bot, chat_id, target["chatroom_id"], target["name"], "addy")
        return

    # ---- Number broadcast ----
    if data == "custom_number":
        target = load_target_channel()
        if not target:
            await safe_answer(query, "❌ Target set করা নেই", show_alert=True)
            return
        accs = get_active_accounts()
        if not accs:
            await safe_answer(query, "❌ No active accounts", show_alert=True)
            return
        await safe_answer(query, f"🔢 Broadcasting {len(accs)} accounts...")
        try: await query.edit_message_text(f"🔢  {bold('NUMBER  BROADCAST')}\n{LINE}\n\n  ▸ Target  : #{target['name']}\n  ▸ Accounts: {len(accs)}\n  ▸ Delay   : {CMD_DELAY['label']}\n\n  Starting...")
        except Exception: pass
        log_event("custom_send", f"Number broadcast → #{target['name']}")
        try: await save_backup()
        except Exception: pass
        await broadcast_to_all(context.bot, chat_id, target["chatroom_id"], target["name"], "number")
        return

    # ---- Custom command send ----
    if data.startswith("custom_send:"):
        h = data.split(":", 1)[1] if ":" in data else ""
        if not h:
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        cmds = load_custom_commands()
        command = None
        for c in cmds:
            if _cmd_hash(c) == h:
                command = c
                break
        if command is None:
            await safe_answer(query, "❌ Command no longer exists", show_alert=True)
            await safe_edit(query, render_main_menu(), main_menu_kb())
            return
        target = load_target_channel()
        if not target:
            await safe_answer(query, "❌ Target not set", show_alert=True)
            return
        accs = get_active_accounts()
        if not accs:
            await safe_answer(query, "❌ No active accounts", show_alert=True)
            return
        accs = list(accs)
        random.shuffle(accs)
        await safe_answer(query, f"🚀 Sending {command[:40]}...")
        try: msg = await query.edit_message_text(f"🚀  {bold('CUSTOM  SEND')}\n{LINE}\n\n  ▸ Command : {command[:60]}\n  ▸ Channel : #{target['name']}\n  ▸ Accounts: {len(accs)}\n\n  Sending...")
        except Exception: return
        if command.strip() in FAST_EMOTES: delay_min, delay_max = 0.5, 0.5
        else: delay_min, delay_max = CMD_DELAY["min"], CMD_DELAY["max"]
        result = await send_command_to_all(command, target["chatroom_id"], target["name"], context.bot, chat_id, send_kick_message, accs, delay_min, delay_max)
        log_event("custom_send", f"{command[:40]} → #{target['name']}")
        try: await save_backup()
        except Exception: pass
        try: await msg.edit_text(f"✅  {bold('CUSTOM  SEND  DONE')}\n{LINE}\n\n  ▸ Command : {command[:60]}\n  ▸ Channel : #{target['name']}\n  ▸ Success : {result.get('success', 0)}\n  ▸ Failed  : {result.get('fail', 0)}")
        except Exception: pass
        return
    if data == "custom_manage":
        cmds = load_custom_commands()
        rows = []
        for i, c in enumerate(cmds):
            rows.append([InlineKeyboardButton(f"🎯 {c[:35]}", callback_data="noop"), InlineKeyboardButton("🗑️", callback_data=f"custom_remove:{_cmd_hash(c)}")])
        rows.append([InlineKeyboardButton("➕ Add Command", callback_data="custom_add")])
        rows.append([InlineKeyboardButton("🔄 Reset Default", callback_data="custom_reset_confirm")])
        rows.append([InlineKeyboardButton("🔙 Back", callback_data="menu_custom")])
        await safe_answer(query)
        await safe_edit(query, f"⚙️  {bold('MANAGE  COMMANDS')}\n{LINE}\n\n  ▸ Total: {len(cmds)}", InlineKeyboardMarkup(rows))
        return
    if data == "custom_add":
        await safe_answer(query)
        PENDING[user_id] = {"action": "add_custom_command", "at": time.time()}
        await safe_edit(query, f"➕  {bold('ADD  COMMAND')}\n{LINE}\n\n  👇 Command type করো:\n\n  Example: !daily\n  Emote: [emote:ID:name]", back_kb())
        return
    if data.startswith("custom_remove:"):
        h = data.split(":", 1)[1]
        cmds = load_custom_commands()
        removed = None
        for c in cmds:
            if _cmd_hash(c) == h:
                removed = c
                break
        if removed is not None:
            remove_custom_command(removed)
            try: await save_backup()
            except Exception: pass
            await safe_answer(query, f"🗑️ Removed: {removed[:40]}", show_alert=True)
        else:
            await safe_answer(query, "❌ Command not found (list changed)", show_alert=True)
        cmds = load_custom_commands()
        rows = []
        for i, c in enumerate(cmds):
            rows.append([InlineKeyboardButton(f"🎯 {c[:35]}", callback_data="noop"), InlineKeyboardButton("🗑️", callback_data=f"custom_remove:{_cmd_hash(c)}")])
        rows.append([InlineKeyboardButton("➕ Add Command", callback_data="custom_add")])
        rows.append([InlineKeyboardButton("🔄 Reset Default", callback_data="custom_reset_confirm")])
        rows.append([InlineKeyboardButton("🔙 Back", callback_data="menu_custom")])
        await safe_edit(query, f"⚙️  {bold('MANAGE  COMMANDS')}\n{LINE}\n\n  ▸ Total: {len(cmds)}", InlineKeyboardMarkup(rows))
        return
    if data == "custom_reset_confirm":
        await safe_answer(query)
        await safe_edit(query, f"⚠️  {bold('CONFIRM')}\n{LINE}\n\n  Reset commands?", confirm_kb("custom_reset"))
        return

    # ---- Events ----
    if data == "menu_events":
        await safe_answer(query)
        await safe_edit(query, format_events(), events_kb())
        return
    if data == "events_refresh":
        await safe_answer(query, "🔄 Refreshed")
        await safe_edit(query, format_events(), events_kb())
        return
    if data == "events_clear_confirm":
        await safe_answer(query)
        await safe_edit(query, f"⚠️  {bold('CONFIRM')}\n{LINE}\n\n  Clear events?", confirm_kb("events_clear"))
        return

    # ---- Settings ----
    if data == "menu_settings":
        await safe_answer(query)
        await safe_edit(query, render_settings_menu(), settings_kb())
        return
    if data == "settings_notif_cycle":
        new_mode = cycle_notification_mode()
        await safe_answer(query, f"✅ Notification: {new_mode.upper()}", show_alert=True)
        await safe_edit(query, render_settings_menu(), settings_kb())
        return
    if data == "settings_antiban":
        ok, new_state = toggle_antiban()
        await safe_answer(query, f"✅ Anti-ban: {'ON' if new_state else 'OFF'}", show_alert=True)
        await safe_edit(query, render_settings_menu(), settings_kb())
        return
    if data == "settings_schedule":
        status = get_schedule_status()
        new_enabled = not status["enabled"]
        set_schedule(new_enabled, status["start"], status["end"])
        await safe_answer(query, f"✅ Schedule: {'ON' if new_enabled else 'OFF'}", show_alert=True)
        await safe_edit(query, render_settings_menu(), settings_kb())
        return
    if data == "settings_ip":
        await safe_answer(query)
        await safe_edit(query, render_ip_status(), back_kb())
        return
    if data == "settings_reset_confirm":
        await safe_answer(query)
        await safe_edit(query, f"⚠️  {bold('CONFIRM')}\n{LINE}\n\n  Reset settings?", confirm_kb("settings_reset"))
        return
    if data == "bot_restart":
        await safe_answer(query, "🔄 Restarting Bot...", show_alert=True)
        try: await save_backup()
        except Exception: pass
        import sys, os
        os.execv(sys.executable, ['python'] + sys.argv)
        return

    # ---- Navigation ----
    if data == "menu_close":
        await safe_answer(query)
        try: await query.message.delete()
        except Exception: pass
        return
    if data == "menu_back":
        await safe_answer(query)
        await safe_edit(query, render_main_menu(), main_menu_kb())
        return

    # ---- START ALL ----
    if data == "menu_start":
        now = time.time()
        if now - AUTO_TASK.get("last_start_click", 0) < 2:
            await safe_answer(query, "⏳ Please wait...", show_alert=False)
            return
        AUTO_TASK["last_start_click"] = now
        accs = get_active_accounts()
        auto_channels = list_auto_live_channels()
        if not accs:
            await safe_edit(query, "❌ No active accounts.", back_kb())
            return
        if not auto_channels:
            await safe_edit(query, "❌ No Auto Live channel!", back_kb())
            return
        already_running = all(is_channel_running(c["chatroom_id"]) for c in auto_channels)
        if already_running:
            await safe_edit(query, "⚠️ All Auto Live channels already running", back_kb())
            return
        started, skipped, special_skipped = [], [], []
        for c in auto_channels:
            ch_id = c["chatroom_id"]
            if sp.is_special_channel(ch_id):
                AUTO_TASK["live_status"][ch_id] = None
                special_skipped.append(c["name"])
                continue
            if AUTO_TASK["live_status"].get(ch_id) is False:
                skipped.append(c["name"])
                continue
            if ch_id not in AUTO_TASK["live_status"]:
                AUTO_TASK["live_status"][ch_id] = None
            if start_channel_loop(context.bot, chat_id, ch_id):
                started.append(c["name"])
        log_event("rotation_start", f"Started {len(started)} channels, skipped {len(skipped)}")
        names = "\n".join(f"  ▶️ #{n}" for n in started) if started else "  (none)"
        skip_note = ""
        if skipped: skip_note += f"\n  ⏭ Skipped (offline): {len(skipped)}"
        if special_skipped: skip_note += f"\n  ⭐ Special (auto-managed): {len(special_skipped)}"
        await safe_edit(query, f"🚀  {bold('ROTATION  STARTED')}\n{LINE}\n\n  ▸ Accounts     : {len(accs)}\n  ▸ Started      : {len(started)}{skip_note}\n\n  {bold('RUNNING  LOOPS')}\n{names}\n\n  ⭐ Special channels live detect হলে auto-start হবে", back_kb())
        return

    # ---- STOP ALL ----
    if data == "menu_stop":
        now = time.time()
        if now - AUTO_TASK.get("last_stop_click", 0) < 2:
            await safe_answer(query, "⏳ Please wait...", show_alert=False)
            return
        AUTO_TASK["last_stop_click"] = now
        if not is_running():
            await safe_edit(query, "⚠️ Nothing running", back_kb())
            return
        running = list(AUTO_TASK["tasks"].keys())
        stop_all_loops()
        for c in sp.get_all_special_channels():
            ch_id = c.get("chatroom_id")
            if ch_id:
                stop_special_loop(ch_id)
                AUTO_TASK["live_status"][ch_id] = None
        log_event("rotation_stop", f"Stopped {len(running)} channels")
        await safe_edit(query, f"🛑  {bold('ALL  STOPPED')}\n{LINE}\n\n  ▸ Stopped loops : {len(running)}", back_kb())
        return

    if data == "menu_accounts":
        await safe_edit(query, render_accounts(), accounts_kb())
        return
    if data == "menu_stats":
        await safe_edit(query, render_stats(), stats_kb())
        return
    if data == "menu_delay":
        await safe_edit(query, render_delay_menu(), delay_kb())
        return
    if data == "menu_health":
        await safe_edit(query, render_health(), health_kb())
        return
    if data == "menu_channels":
        await safe_edit(query, render_channels(), channels_kb())
        return
    if data == "menu_bot_status":
        await safe_edit(query, render_bot_status(), bot_status_kb())
        return
    if data == "bot_status_refresh":
        await safe_answer(query, "🔄 Refreshed")
        await safe_edit(query, render_bot_status(), bot_status_kb())
        return
    if data == "acc_add":
        PENDING[user_id] = {"action": "add_account", "at": time.time()}
        await safe_edit(query, f"➕  {bold('ADD  ACCOUNT')}\n{LINE}\n\n  👇 Curl paste করো (auto-parse)", back_kb())
        return
    if data == "chan_add":
        PENDING[user_id] = {"action": "add_channel", "at": time.time()}
        await safe_edit(query, f"➕  {bold('ADD  CHANNEL')}\n{LINE}\n\n  Format: <channel_name> <chatroom_id>", back_kb())
        return
    if data == "stat_all":
        await safe_edit(query, render_all_stats(), stats_kb())
        return
    if data == "acc_clearall_confirm":
        await safe_edit(query, f"⚠️  {bold('CONFIRM')}\n{LINE}\n\n  সব account delete?", confirm_kb("acc_clearall"))
        return
    if data == "stat_reset_confirm":
        await safe_edit(query, f"⚠️  {bold('CONFIRM')}\n{LINE}\n\n  Stats reset?", confirm_kb("stat_reset"))
        return
    if data == "health_clear_confirm":
        await safe_edit(query, f"⚠️  {bold('CONFIRM')}\n{LINE}\n\n  Clear health?", confirm_kb("health_clear"))
        return
    if data.startswith("acc_remove_confirm:"):
        name = data.split(":", 1)[1]
        await safe_edit(query, f"⚠️  Remove account: {name}?", confirm_kb("acc_remove", name))
        return
    if data.startswith("chan_remove_confirm:"):
        ch_id = data.split(":", 1)[1]
        try: ch = get_channel_by_id(int(ch_id))
        except (ValueError, TypeError): ch = None
        ch_name = ch["name"] if ch else ch_id
        await safe_edit(query, f"⚠️  Remove channel: {ch_name}?", confirm_kb("chan_remove", ch_id))
        return

    # ==================== SPECIAL SECTION (Multi-Channel) ====================
    if data == "menu_special":
        await safe_answer(query)
        await safe_edit(query, render_special_menu(), special_menu_kb())
        return
    if data == "special_add_chan":
        chans = load_channels()
        rows = []
        for c in chans:
            if not sp.is_special_channel(c["chatroom_id"]):
                rows.append([InlineKeyboardButton(f"📢 {c['name']}", callback_data=f"special_add_chan_do:{c['chatroom_id']}")])
        if not rows:
            rows.append([InlineKeyboardButton("❌ No channels available", callback_data="noop")])
        rows.append([InlineKeyboardButton("🔙 Back", callback_data="menu_special")])
        await safe_answer(query)
        await safe_edit(query, f"➕  {bold('ADD  SPECIAL  CHANNEL')}\n{LINE}\n\n  👇 Select a channel:", InlineKeyboardMarkup(rows))
        return
    if data.startswith("special_add_chan_do:"):
        try: ch_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        ch = get_channel_by_id(ch_id)
        if not ch:
            await safe_answer(query, "❌ Not found", show_alert=True)
            return
        ok, msg = sp.add_special_channel(ch_id, ch["name"])
        if ok:
            try: await save_backup()
            except Exception: pass
            await safe_answer(query, f"✅ Added #{ch['name']} to Special", show_alert=True)
        else: await safe_answer(query, f"❌ {msg}", show_alert=True)
        await safe_edit(query, render_special_menu(), special_menu_kb())
        return
    if data.startswith("special_view_chan:"):
        try: ch_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        await safe_answer(query)
        await safe_edit(query, render_special_channel_detail(ch_id), special_channel_detail_kb(ch_id))
        return
    if data.startswith("special_rm_chan:"):
        try: ch_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        sp.remove_special_channel(ch_id)
        if is_special_running(ch_id): stop_special_loop(ch_id)
        AUTO_TASK["live_status"].pop(ch_id, None)
        try: await save_backup()
        except Exception: pass
        await safe_answer(query, "🗑️ Removed", show_alert=True)
        await safe_edit(query, render_special_menu(), special_menu_kb())
        return
    if data.startswith("special_pick_acc:"):
        try: ch_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        await safe_answer(query)
        await safe_edit(query, f"👤  {bold('SELECT  ACCOUNTS')}\n{LINE}\n\n  ▸ Channel : #{get_channel_by_id(ch_id)['name']}\n\n  👇 Click to toggle accounts:", special_acc_list_kb(ch_id))
        return
    if data.startswith("special_tgl_acc:"):
        parts = data.split(":", 2)
        try: ch_id, name = int(parts[1]), parts[2]
        except (ValueError, IndexError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        
        ok, status = sp.toggle_special_account(ch_id, name)
        if ok:
            try: await save_backup()
            except Exception: pass
            await safe_answer(query, f"✅ {name}: {status.upper()}", show_alert=False)
        else: await safe_answer(query, "❌ Failed", show_alert=True)
        
        await safe_edit(query, f"👤  {bold('SELECT  ACCOUNTS')}\n{LINE}\n\n  ▸ Channel : #{get_channel_by_id(ch_id)['name']}\n\n  👇 Click to toggle accounts:", special_acc_list_kb(ch_id))
        return
    if data.startswith("special_toggle_mode:"):
        try: ch_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        ok, new_mode = sp.toggle_message_mode(ch_id)
        if ok:
            try: await save_backup()
            except Exception: pass
            if new_mode == "special": label = "Special Only"
            elif new_mode == "channel": label = "Channel Only"
            elif new_mode == "channel_general": label = "Channel + General"
            else: label = "Both (Ch + Sp)"
            await safe_answer(query, f"✅ Mode: {label}", show_alert=True)
        else: await safe_answer(query, "❌ Failed", show_alert=True)
        await safe_edit(query, render_special_channel_detail(ch_id), special_channel_detail_kb(ch_id))
        return
    if data.startswith("special_msgs:"):
        try: ch_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        await safe_answer(query)
        await safe_edit(query, f"💬  {bold('MANAGE  MESSAGES')}\n{LINE}\n\n  ▸ Total: {sp.count_special_messages(ch_id)}/{SPECIAL_MAX_MESSAGES}\n\n  👇 Add / remove messages:", special_msgs_kb(ch_id))
        return
    if data.startswith("special_add_msg:"):
        try: ch_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        if sp.count_special_messages(ch_id) >= SPECIAL_MAX_MESSAGES:
            await safe_answer(query, "❌ Pool full", show_alert=True)
            return
        await safe_answer(query)
        PENDING[user_id] = {"action": "special_add_msg", "data": {"chatroom_id": ch_id}, "at": time.time()}
        await safe_edit(query, f"➕  {bold('ADD  SPECIAL  MESSAGE')}\n{LINE}\n\n  👇 Message / emote type করো:", back_kb())
        return
    if data.startswith("special_del_msg:"):
        parts = data.split(":")
        try: ch_id, idx = int(parts[1]), int(parts[2])
        except (ValueError, IndexError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        ok, removed = sp.remove_special_message(ch_id, idx)
        if ok:
            try: await save_backup()
            except Exception: pass
            await safe_answer(query, f"🗑️ Removed", show_alert=True)
        else: await safe_answer(query, f"❌ {removed}", show_alert=True)
        await safe_edit(query, f"💬  {bold('MANAGE  MESSAGES')}\n{LINE}\n\n  ▸ Total: {sp.count_special_messages(ch_id)}/{SPECIAL_MAX_MESSAGES}", special_msgs_kb(ch_id))
        return
    if data.startswith("special_clear_confirm:"):
        try: ch_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError):
            await safe_answer(query, "❌ Invalid", show_alert=True)
            return
        await safe_answer(query)
        await safe_edit(query, f"⚠️  {bold('CONFIRM')}\n{LINE}\n\n  Clear all special messages for this channel?", confirm_kb("special_clear", str(ch_id)))
        return
        
    # ---- Special Pause/Resume & Master Toggle ----
    if data == "special_start_all":
        for c in sp.get_all_special_channels():
            if c.get("paused"):
                sp.set_special_paused(c["chatroom_id"], False)
        try: await save_backup()
        except Exception: pass
        await safe_answer(query, "▶️ All Specials Resumed", show_alert=True)
        await safe_edit(query, render_special_menu(), special_menu_kb())
        return
        
    if data == "special_stop_all":
        stop_special_loop()
        for c in sp.get_all_special_channels():
            ch_id = c.get("chatroom_id")
            if ch_id: AUTO_TASK["live_status"][ch_id] = None
        await safe_answer(query, "🛑 All Stopped", show_alert=True)
        await safe_edit(query, render_special_menu(), special_menu_kb())
        return

    if data.startswith("special_pause:"):
        try: ch_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError): return
        sp.set_special_paused(ch_id, True)
        if is_special_running(ch_id): stop_special_loop(ch_id)
        try: await save_backup()
        except Exception: pass
        await safe_answer(query, "⏸ Channel Paused", show_alert=True)
        await safe_edit(query, render_special_channel_detail(ch_id), special_channel_detail_kb(ch_id))
        return

    if data.startswith("special_resume:"):
        try: ch_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError): return
        sp.set_special_paused(ch_id, False)
        try: await save_backup()
        except Exception: pass
        await safe_answer(query, "▶️ Channel Resumed", show_alert=True)
        await safe_edit(query, render_special_channel_detail(ch_id), special_channel_detail_kb(ch_id))
        return
        
    if data.startswith("special_toggle_letter:"):
        try: ch_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError): return
        
        is_now_active, _ = sp.toggle_letter_channel(ch_id)
        
        if is_now_active:
            await safe_answer(query, "✅ Random Letter: ON (Only this channel)", show_alert=True)
        else:
            await safe_answer(query, "❌ Random Letter: OFF", show_alert=True)
            
        try: await save_backup()
        except Exception: pass
        
        await safe_edit(query, render_special_channel_detail(ch_id), special_channel_detail_kb(ch_id))
        return

    if data.startswith("special_set_endmsg:"):
        try: ch_id = int(data.split(":", 1)[1])
        except (ValueError, IndexError): return
        await safe_answer(query)
        PENDING[user_id] = {"action": "set_end_message", "data": {"chatroom_id": ch_id}, "at": time.time()}
        await safe_edit(query, f"🔚  {bold('SET END MESSAGE')}\n{LINE}\n\n  👇 Live end হলে যে মেসেজটি যাবে তা লিখুন (যেমন: gg):", back_kb())
        return

    # ==================== END SPECIAL ====================

    await safe_answer(query)


async def handle_confirm(query, action: str, extra: str):
    if action == "acc_clearall":
        stop_all_loops()
        remove_all_accounts()
        log_event("account_removed", "All accounts cleared")
        try: await save_backup()
        except Exception: pass
        await safe_edit(query, "🗑️ All accounts cleared", back_kb())
        return
    if action == "msg_reset":
        ch_name = extra if extra else None
        clear_messages(ch_name)
        try: await save_backup()
        except Exception: pass
        await safe_edit(query, "🔄 Messages reset", back_kb())
        return
    if action == "stat_reset":
        clear_stats()
        try: await save_backup()
        except Exception: pass
        await safe_edit(query, "🔄 Stats cleared", back_kb())
        return
    if action == "health_clear":
        clear_health()
        try: await save_backup()
        except Exception: pass
        await safe_edit(query, "🔄 Health cleared", back_kb())
        return
    if action == "custom_reset":
        clear_custom_commands()
        try: await save_backup()
        except Exception: pass
        await safe_edit(query, "🔄 Commands reset", back_kb())
        return
    if action == "events_clear":
        clear_events()
        try: await save_backup()
        except Exception: pass
        await safe_edit(query, "🔄 Events cleared", back_kb())
        return
    if action == "settings_reset":
        try:
            from settings import reset_settings
            reset_settings()
        except Exception: pass
        try: await save_backup()
        except Exception: pass
        await safe_edit(query, "🔄 Settings reset", back_kb())
        return
    if action == "special_clear":
        try: ch_id = int(extra)
        except (ValueError, TypeError):
            await safe_edit(query, "❌ Invalid ID", back_kb())
            return
        if not sp.get_special_channel(ch_id):
            await safe_edit(query, "❌ Channel not found", back_kb())
            return
        sp.clear_special_messages(ch_id)
        try: await save_backup()
        except Exception: pass
        await safe_edit(query, "🔄 Special messages cleared", special_msgs_kb(ch_id))
        return
    if action == "acc_remove":
        ok, msg = remove_account(extra)
        if ok:
            log_event("account_removed", f"Removed: {extra}")
            try: await save_backup()
            except Exception: pass
        await safe_edit(query, f"{'🗑️ Removed: ' + extra if ok else '❌ ' + msg}", back_kb())
        return
    if action == "chan_remove":
        try: ch_id = int(extra)
        except (ValueError, TypeError):
            await safe_edit(query, "❌ Invalid ID", back_kb())
            return
        if is_channel_running(ch_id): stop_channel_loop(ch_id)
        if sp.is_special_channel(ch_id):
            sp.remove_special_channel(ch_id)
            if is_special_running(ch_id): stop_special_loop(ch_id)
        AUTO_TASK["live_status"].pop(ch_id, None)
        AUTO_TASK["channel_state"].pop(ch_id, None)
        AUTO_TASK["shuffle_by_channel"].pop(ch_id, None)
        ok, msg = remove_channel_by_id(ch_id)
        if ok:
            log_event("channel_removed", f"Removed ID: {extra}")
            try: await save_backup()
            except Exception: pass
        await safe_edit(query, f"{'🗑️ Removed' if ok else '❌ ' + msg}", back_kb())
        return


# ==================== EXTRA KBs ====================

def back_kb():
    return InlineKeyboardMarkup([[InlineKeyboardButton("🔙 Back", callback_data="menu_back")]])

def confirm_kb(action: str, data: str = ""):
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("✅ Yes", callback_data=f"confirm:{action}:{data}")],
        [InlineKeyboardButton("❌ Cancel", callback_data="menu_back")],
    ])

def messages_kb(ch_name):
    msgs_data = load_messages()
    ch_msgs = msgs_data.get("global", []) if ch_name == "global" else msgs_data.get(ch_name.lower(), [])
    rows = []
    for idx, m in enumerate(ch_msgs[:10], 1):
        display = (m[:18] + "..") if len(m) > 20 else m
        display = display.replace("\n", " ")
        rows.append([InlineKeyboardButton(f"{idx}. {display}", callback_data="noop"), InlineKeyboardButton("🗑️", callback_data=f"msg_remove:{ch_name}:{idx}")])
    rows.append([InlineKeyboardButton("➕ Add Message", callback_data=f"msg_add:{ch_name}")])
    rows.append([InlineKeyboardButton("🔄 Reset Default", callback_data=f"msg_reset_confirm:{ch_name}")])
    rows.append([InlineKeyboardButton("🔙 Back to Channels", callback_data="menu_messages")])
    return InlineKeyboardMarkup(rows)

def channels_kb():
    chans = load_channels()
    rows = []
    for i, c in enumerate(chans, 1):
        ch_id = c["chatroom_id"]
        auto_live = c.get("auto_live", False)
        is_run = is_channel_running(ch_id)
        delay_marker = " ⏱" if has_custom_delay(ch_id) else ""
        is_spec = sp.is_special_channel(ch_id)
        if is_spec: marker = "⭐ "
        elif auto_live and is_run: marker = "▶️📡 "
        elif auto_live: marker = "📡 "
        else: marker = "▫️ "
        rows.append([InlineKeyboardButton(f"{marker}{i}. {c['name']}{delay_marker}", callback_data=f"chan_view:{ch_id}")])
    if len(chans) < MAX_CHANNELS:
        rows.append([InlineKeyboardButton("➕ Add Channel", callback_data="chan_add")])
    rows.append([InlineKeyboardButton("🔄 Sync to Cloudflare", callback_data="chan_sync")])
    rows.append([InlineKeyboardButton("🔙 Back", callback_data="menu_back")])
    return InlineKeyboardMarkup(rows)

def channel_detail_kb(chatroom_id: int):
    auto_live = is_auto_live_enabled(chatroom_id)
    has_custom = has_custom_delay(chatroom_id)
    delay_mode = get_delay_mode(chatroom_id)
    is_spec = sp.is_special_channel(chatroom_id)
    acc_mode = get_account_mode(chatroom_id)
    msg_mode = get_message_mode(chatroom_id)
    buttons = []
    if is_spec:
        buttons.append([InlineKeyboardButton("⭐ Special Mode (normal loop ignored)", callback_data="noop")])
    else:
        buttons.append([InlineKeyboardButton(
            f"📡 Auto Live: {'ON ✅' if auto_live else 'OFF ❌'}",
            callback_data=f"chan_toggle_live:{chatroom_id}",
        )])
        mode_label = "⏱ Delay Mode: CUSTOM" if delay_mode == "custom" else "🌐 Delay Mode: GENERAL"
        buttons.append([InlineKeyboardButton(f"🔄 {mode_label}", callback_data=f"chan_delay_toggle:{chatroom_id}")])
        buttons.append([InlineKeyboardButton("⏱ Set Custom Delay", callback_data=f"chan_delay_set:{chatroom_id}")])
        if has_custom:
            buttons.append([InlineKeyboardButton("🔄 Reset to Global", callback_data=f"chan_delay_clear:{chatroom_id}")])
        acc_label = "👤 Account Mode: SPECIFIC" if acc_mode == "specific" else "👤 Account Mode: ALL"
        buttons.append([InlineKeyboardButton(f"{acc_label} (Click to toggle)", callback_data=f"chan_acc_mode:{chatroom_id}")])
        if acc_mode == "specific":
            buttons.append([InlineKeyboardButton("⚙️ Select Accounts", callback_data=f"chan_sel_accs:{chatroom_id}")])
        msg_label = "💬 Message: CUSTOM ONLY" if msg_mode == "custom" else "💬 Message: CUSTOM + GENERAL"
        buttons.append([InlineKeyboardButton(f"{msg_label} (Click to toggle)", callback_data=f"chan_msg_mode:{chatroom_id}")])
    buttons.append([InlineKeyboardButton("🗑️ Remove", callback_data=f"chan_remove_confirm:{chatroom_id}")])
    buttons.append([InlineKeyboardButton("🔙 Back", callback_data="menu_channels")])
    return InlineKeyboardMarkup(buttons)

def channel_select_accounts_kb(chatroom_id: int):
    accs = load_accounts()
    selected = get_selected_accounts(chatroom_id)
    rows = []
    row = []
    for a in accs:
        name = a["name"]
        is_sel = name in selected
        marker = "✅ " if is_sel else "▫️ "
        disp = name if len(name) <= 12 else name[:10] + ".."
        row.append(InlineKeyboardButton(f"{marker}{disp}", callback_data=f"chan_tgl_acc:{chatroom_id}:{name}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row: rows.append(row)
    if not accs:
        rows.append([InlineKeyboardButton("❌ No accounts", callback_data="noop")])
    rows.append([InlineKeyboardButton("🔙 Done / Back", callback_data=f"chan_view:{chatroom_id}")])
    return InlineKeyboardMarkup(rows)

def stats_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📋 All Accounts", callback_data="stat_all")],
        [InlineKeyboardButton("🔄 Refresh", callback_data="menu_stats")],
        [InlineKeyboardButton("🗑️ Reset Stats", callback_data="stat_reset_confirm")],
        [InlineKeyboardButton("🔙 Back", callback_data="menu_back")],
    ])

def delay_kb():
    mode, _ = get_mode_info()
    rows = []
    for key, preset in DELAY_PRESETS.items():
        marker = "✅ " if mode == key else "▫️ "
        rows.append([InlineKeyboardButton(f"{marker}{preset['icon']} {preset['label']}", callback_data=f"delay_set:{key}")])
    rows.append([InlineKeyboardButton("🔙 Back", callback_data="menu_back")])
    return InlineKeyboardMarkup(rows)

def health_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔄 Check All Now", callback_data="health_check_all")],
        [InlineKeyboardButton("🗑️ Clear Results", callback_data="health_clear_confirm")],
        [InlineKeyboardButton("🔙 Back", callback_data="menu_back")],
    ])

def follow_kb():
    chans = load_channels()
    rows = []
    for i, c in enumerate(chans, 1):
        rows.append([InlineKeyboardButton(f"👥 {i}. {c['name']}", callback_data=f"follow_chan:{c['chatroom_id']}")])
    rows.append([InlineKeyboardButton("🔙 Back", callback_data="menu_back")])
    return InlineKeyboardMarkup(rows)

def ticket_menu_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("📢 All — Send ticket from all accounts", callback_data="ticket_all")],
        [InlineKeyboardButton("🎲 Custom Range — Send ticket from all accounts (random)", callback_data="ticket_custom_range")],
        [InlineKeyboardButton("🎲 Random Only — !ticket <rand>", callback_data="custom_ticket_rand_only")],
        [InlineKeyboardButton("🎯 Custom — Pick account + number", callback_data="ticket_custom")],
        [InlineKeyboardButton("⚙️ Pause/Resume Accounts", callback_data="ticket_acc_settings")],
        [InlineKeyboardButton("🔙 Back", callback_data="menu_custom")],
    ])

def ticket_accounts_kb():
    accs = get_ticket_accounts()
    rows, row = [], []
    for a in accs:
        stake = (a.get("stake_username") or "").strip()
        if not stake: continue
        display_name = a['name'] if len(a['name']) <= 10 else a['name'][:8] + ".."
        row.append(InlineKeyboardButton(f"💎 {display_name}", callback_data=f"ticket_acc:{a['name']}"))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row: rows.append(row)
    if not rows: rows.append([InlineKeyboardButton("❌ No stake usernames set", callback_data="noop")])
    rows.append([InlineKeyboardButton("🔙 Back", callback_data="ticket_menu")])
    return InlineKeyboardMarkup(rows)

def cmd_delay_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⚡ 1s", callback_data="cmd_delay_set:1")],
        [InlineKeyboardButton("⚡ 1-3s", callback_data="cmd_delay_set:1-3")],
        [InlineKeyboardButton("⏱ 30-60s", callback_data="cmd_delay_set:30-60")],
        [InlineKeyboardButton("⏱ 60-120s", callback_data="cmd_delay_set:60-120")],
        [InlineKeyboardButton("✏️ Custom", callback_data="cmd_delay_custom")],
        [InlineKeyboardButton("🔙 Back", callback_data="menu_custom")],
    ])

def trigger_channel_kb():
    chans = load_channels()
    status_icon = "🟢 ON" if TRIGGER_ENABLED else "🔴 OFF"
    rows = [
        [InlineKeyboardButton(f"⚙️ Auto Trigger: {status_icon}", callback_data="trigger_toggle")],
        [InlineKeyboardButton(f"⏱ Delay: {TRIGGER_DELAY['label']}", callback_data="trigger_delay_menu")]
    ]
    for c in chans:
        rows.append([InlineKeyboardButton(f"📢 {c['name']}", callback_data=f"trigger_view:{c['name']}")])
    rows.append([InlineKeyboardButton("🔙 Back", callback_data="menu_back")])
    return InlineKeyboardMarkup(rows)

def trigger_delay_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("⚡ 0.5s", callback_data="trigger_set_delay:0.5")],
        [InlineKeyboardButton("⚡ 1s", callback_data="trigger_set_delay:1.0")],
        [InlineKeyboardButton("✏️ Custom", callback_data="trigger_custom_delay")],
        [InlineKeyboardButton("🔙 Back", callback_data="menu_trigger")]
    ])

def trigger_detail_kb(ch_name):
    triggers = get_triggers(ch_name)
    rows = []
    for i, t in enumerate(triggers):
        name = t.get("name", "Unknown")
        status = "✅" if t.get("receive") and t.get("send") else "⚠️"
        rows.append([InlineKeyboardButton(f"{status} {name}", callback_data=f"trigger_edit:{ch_name}:{i}")])
    rows.append([InlineKeyboardButton("➕ Add Trigger", callback_data=f"trigger_add:{ch_name}")])
    rows.append([InlineKeyboardButton("🔙 Back", callback_data="menu_trigger")])
    return InlineKeyboardMarkup(rows)

def trigger_edit_kb(ch_name, idx):
    triggers = get_triggers(ch_name)
    if idx >= len(triggers): return None
    t = triggers[idx]
    receive = t.get("receive", "")
    send = t.get("send", "")
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(f"📥 Receive: {receive[:20] if receive else '(Not Set)'}", callback_data=f"trigger_set_receive:{ch_name}:{idx}")],
        [InlineKeyboardButton(f"📤 Send: {send[:20] if send else '(Not Set)'}", callback_data=f"trigger_set_send:{ch_name}:{idx}")],
        [InlineKeyboardButton("💎 Set Send to [STAKE] (Auto Usernames)", callback_data=f"trigger_set_stake:{ch_name}:{idx}")],
        [InlineKeyboardButton("💬 Set as Auto-Reply (Telegram)", callback_data=f"trigger_set_reply:{ch_name}:{idx}")],
        [InlineKeyboardButton("🗑 Remove Trigger", callback_data=f"trigger_remove:{ch_name}:{idx}")],
        [InlineKeyboardButton("🔙 Back", callback_data=f"trigger_view:{ch_name}")]
    ])

def custom_send_kb():
    cmds = load_custom_commands()
    rows = []
    for c in cmds:
        h = _cmd_hash(c)
        cb = f"custom_send:{h}"
        if len(cb) > CALLBACK_DATA_MAX: continue
        label = c if len(c) <= 40 else c[:37] + ".."
        rows.append([InlineKeyboardButton(f"🎯 {label}", callback_data=cb)])
    rows.append([InlineKeyboardButton("🎲 Random Emote", callback_data="custom_random_emote")])
    rows.append([
        InlineKeyboardButton("💎 Stake", callback_data="custom_stake"),
        InlineKeyboardButton("🔢 Number", callback_data="custom_number"),
        InlineKeyboardButton("🏷 Addy", callback_data="custom_addy"),
    ])
    target = load_target_channel()
    if target and (target.get("name") or "").lower() == "classybeef":
        rows.append([InlineKeyboardButton("🎫 Ticket", callback_data="ticket_menu")])
    rows.append([InlineKeyboardButton(f"⏱ Command Delay: {CMD_DELAY['label']}", callback_data="cmd_delay_menu")])
    rows.append([InlineKeyboardButton("📢 Change Target Channel", callback_data="custom_change_target")])
    rows.append([InlineKeyboardButton("⚙️ Manage Commands", callback_data="custom_manage")])
    rows.append([InlineKeyboardButton("🔙 Back", callback_data="menu_back")])
    return InlineKeyboardMarkup(rows)

def custom_target_kb():
    chans = load_channels()
    rows = []
    for i, c in enumerate(chans, 1):
        rows.append([InlineKeyboardButton(f"📢 {i}. {c['name']}", callback_data=f"custom_set_target:{c['chatroom_id']}")])
    rows.append([InlineKeyboardButton("🔙 Back", callback_data="menu_custom")])
    return InlineKeyboardMarkup(rows)

def events_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔄 Refresh", callback_data="events_refresh")],
        [InlineKeyboardButton("🗑️ Clear Events", callback_data="events_clear_confirm")],
        [InlineKeyboardButton("🔙 Back", callback_data="menu_back")],
    ])

def settings_kb():
    notif = get_notification_mode()
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(f"🔔 Notif: {notif.upper()}", callback_data="settings_notif_cycle")],
        [InlineKeyboardButton("📡 Anti-ban Toggle", callback_data="settings_antiban")],
        [InlineKeyboardButton("⏰ Schedule Toggle", callback_data="settings_schedule")],
        [InlineKeyboardButton("🌐 IP Status", callback_data="settings_ip")],
        [InlineKeyboardButton("🔄 Restart Bot", callback_data="bot_restart")], 
        [InlineKeyboardButton("🗑️ Reset Settings", callback_data="settings_reset_confirm")],
        [InlineKeyboardButton("🔙 Back", callback_data="menu_back")],
    ])

def bot_status_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔄 Refresh", callback_data="bot_status_refresh")],
        [InlineKeyboardButton("🔙 Back", callback_data="menu_back")],
    ])


# ==================== SPECIAL KBs (Multi-Channel) ====================

def special_menu_kb():
    chans = sp.get_all_special_channels()
    rows = []
    for c in chans:
        ch_id = c.get("chatroom_id")
        ch_name = c.get("channel_name", "?")
        
        is_paused = c.get("paused", False)
        icon = "⏸ " if is_paused else "⚙️ "
        rows.append([InlineKeyboardButton(f"{icon} #{ch_name}", callback_data=f"special_view_chan:{ch_id}")])
        
    rows.append([InlineKeyboardButton("➕ Add Special Channel", callback_data="special_add_chan")])
    
    if is_special_running():
        rows.append([InlineKeyboardButton("🛑 Stop All Special", callback_data="special_stop_all")])
    else:
        rows.append([InlineKeyboardButton("▶️ Start All Special", callback_data="special_start_all")])
        
    rows.append([InlineKeyboardButton("🔙 Back", callback_data="menu_back")])
    return InlineKeyboardMarkup(rows)

def special_channel_detail_kb(chatroom_id: int):
    ch = sp.get_special_channel(chatroom_id)
    if not ch: return None
    
    mode = ch.get("message_mode", "both")
    if mode == "special": mode_lbl = "Special Only"
    elif mode == "channel": mode_lbl = "Channel Only"
    elif mode == "channel_general": mode_lbl = "Channel + General"
    else: mode_lbl = "Both (Ch + Sp)"

    is_paused = ch.get("paused", False)
    
    is_letter = sp.get_letter_channel(chatroom_id)
    letter_lbl = "🔠 Random Letter: ✅ ON" if is_letter else "🔠 Random Letter: ❌ OFF"

    end_msg = ch.get("end_message", "")
    end_lbl = f"🔚 End Msg: {end_msg[:15]}.." if end_msg else "🔚 Set End Message"

    buttons = [
        [InlineKeyboardButton("👤 Select Accounts", callback_data=f"special_pick_acc:{chatroom_id}")],
        [InlineKeyboardButton(f"🔄 Mode: {mode_lbl}", callback_data=f"special_toggle_mode:{chatroom_id}")],
        [InlineKeyboardButton(letter_lbl, callback_data=f"special_toggle_letter:{chatroom_id}")],
        [InlineKeyboardButton("💬 Manage Messages", callback_data=f"special_msgs:{chatroom_id}")],
        [InlineKeyboardButton(end_lbl, callback_data=f"special_set_endmsg:{chatroom_id}")],
    ]
    
    if is_paused:
        buttons.append([InlineKeyboardButton("▶️ Resume Channel", callback_data=f"special_resume:{chatroom_id}")])
    else:
        buttons.append([InlineKeyboardButton("⏸ Pause Channel", callback_data=f"special_pause:{chatroom_id}")])
        
    buttons.append([InlineKeyboardButton("🗑 Remove Channel", callback_data=f"special_rm_chan:{chatroom_id}")])
    buttons.append([InlineKeyboardButton("🔙 Back", callback_data="menu_special")])
    
    return InlineKeyboardMarkup(buttons)

def special_acc_list_kb(chatroom_id: int):
    accs = load_accounts()
    selected = sp.get_special_accounts(chatroom_id)  # new multi-list
    rows, row = [], []
    for a in accs:
        name = a["name"]
        marker = "✅ " if name in selected else "▫️ "
        disp = name if len(name) <= 12 else name[:10] + ".."
        row.append(InlineKeyboardButton(f"{marker}{disp}", callback_data=f"special_tgl_acc:{chatroom_id}:{name}"))
        if len(row) == 2:
            rows.append(row); row = []
    if row: rows.append(row)
    if not accs: rows.append([InlineKeyboardButton("❌ No accounts", callback_data="noop")])
    rows.append([InlineKeyboardButton("🔙 Back", callback_data=f"special_view_chan:{chatroom_id}")])
    return InlineKeyboardMarkup(rows)

def special_msgs_kb(chatroom_id: int):
    msgs = sp.get_special_messages(chatroom_id)
    last_map = sp.get_last_sent_map(chatroom_id)
    rows = []
    now = time.time()
    for idx, m in enumerate(msgs[:20]):
        disp = m if len(m) <= 22 else m[:20] + ".."
        disp = disp.replace("\n", " ")
        cd = ""
        if m in last_map:
            left = int(SPECIAL_MESSAGE_COOLDOWN - (now - last_map[m]))
            if left > 0: cd = f" ⏳{left//60}m"
        rows.append([InlineKeyboardButton(f"{idx+1}. {disp}{cd}", callback_data="noop"), InlineKeyboardButton("🗑️", callback_data=f"special_del_msg:{chatroom_id}:{idx}")])
    rows.append([InlineKeyboardButton("➕ Add Message", callback_data=f"special_add_msg:{chatroom_id}")])
    if msgs:
        rows.append([InlineKeyboardButton("🔄 Clear All", callback_data=f"special_clear_confirm:{chatroom_id}")])
    rows.append([InlineKeyboardButton("🔙 Back", callback_data=f"special_view_chan:{chatroom_id}")])
    return InlineKeyboardMarkup(rows)


# ==================== WEB SERVER ====================

async def health_endpoint(request):
    return web.Response(text="Kick Bot v5.24 is alive")

async def start_web_server():
    web_app = web.Application()
    web_app.router.add_get("/", health_endpoint)
    web_app.router.add_get("/health", health_endpoint)
    web_app.router.add_post("/live-check", live_check_endpoint)
    runner = web.AppRunner(web_app)
    await runner.setup()
    port = int(os.getenv("PORT", 8080))
    site = web.TCPSite(runner, "0.0.0.0", port)
    await site.start()
    print(f"Web server running on port {port}")


# ==================== MAIN ====================

async def _pending_cleanup_loop():
    while True:
        try:
            await asyncio.sleep(60)
            now = time.time()
            for uid in list(PENDING.keys()):
                if now - PENDING[uid].get("at", 0) > PENDING_TTL:
                    PENDING.pop(uid, None)
            for key in list(TRIGGER_LOCK.keys()):
                if now - TRIGGER_LOCK[key] > 300:
                    TRIGGER_LOCK.pop(key, None)
        except asyncio.CancelledError:
            return
        except Exception as e:
            print(f"[CLEANUP] {e}")

async def run_all():
    global BOT_INSTANCE
    print("=" * 50)
    print("Kick Bot v5.24 starting...")
    print("=" * 50)
    try:
        restored = await restore_backup()
        if restored: print("✅ Restore successful")
        else: print("⚠️ No restore (fresh start)")
    except Exception as e:
        print(f"Restore error: {e}")

    AUTO_TASK["tasks"].clear()
    AUTO_TASK["channel_state"].clear()
    AUTO_TASK["live_status"].clear()
    AUTO_TASK["shuffle_by_channel"].clear()
    SPECIAL_TASK["tasks"].clear()
    SPECIAL_TASK["states"].clear()
    PENDING.clear()
    TRIGGER_LOCK.clear()
    try:
        for c in load_channels():
            AUTO_TASK["live_status"][c["chatroom_id"]] = None
    except Exception as e:
        print(f"[STARTUP] channel load error: {e}")
    print("✅ Startup state cleaned")

    await start_web_server()

    app = ApplicationBuilder().token(BOT_TOKEN).concurrent_updates(True).build()
    app.add_handler(CommandHandler("start", start_cmd))
    app.add_handler(CallbackQueryHandler(callback_handler))
    app.add_handler(MessageHandler(filters.TEXT | filters.CAPTION, text_handler))

    print("Kick Bot initializing...")
    await app.initialize()
    await app.start()
    print("✅ Bot started")

    BOT_INSTANCE = app.bot
    print("✅ BOT_INSTANCE set")

    asyncio.create_task(auto_backup_loop(10))
    print("✅ Auto-backup active (every 10 min)")

    asyncio.create_task(_pending_cleanup_loop())
    print("✅ PENDING cleanup active")

    retry = 10
    while True:
        try:
            print("🔄 Starting polling...")
            await app.updater.start_polling(drop_pending_updates=True)
            print("✅ Polling active")
            break
        except Exception as e:
            print(f"⚠️ Polling error: {e}")
            print(f"🔄 Retrying in {retry}s...")
            await asyncio.sleep(retry)
            retry = min(retry * 2, 300)

    print("🎉 All systems running!")
    while True:
        await asyncio.sleep(3600)


def main():
    asyncio.run(run_all())


if __name__ == "__main__":
    main()
