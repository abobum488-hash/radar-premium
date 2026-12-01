"""
Radar - поиск свободных юзернеймов Telegram.
Бот (bot token) принимает команды, проверку ников делают юзер-аккаунты.
Оплата премиума: Telegram Stars и USDT через CryptoBot.
"""
import asyncio
import hashlib
import hmac
import html
import inspect
import io
import itertools
import json
import logging
import urllib.parse
import urllib.request
import math
import os
import random
import re
import sys
import time
import traceback
from urllib.parse import quote

import aiohttp
from aiohttp import web
from pyrogram import Client, filters, idle
from pyrogram.errors import (
    FloodWait,
    MessageNotModified,
    RPCError,
    UsernameInvalid,
    UsernameNotOccupied,
    UsernameOccupied,
    UserNotParticipant,
)
from pyrogram.enums import ChatMemberStatus, ParseMode
from pyrogram.handlers import MessageHandler
from pyrogram.raw import functions
from pyrogram.types import (
    BotCommand,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    InputMediaPhoto,
    ReplyKeyboardMarkup,
    ReplyKeyboardRemove,
    LabeledPrice,
    WebAppInfo,
)
from PIL import Image, ImageDraw, ImageFont

# ===================== НАСТРОЙКИ =====================
# Лучше хранить в Environment variables на хосте, тогда при обновлении
# файла ничего не нужно вписывать заново. Если переменных нет, берётся
# значение из кавычек справа.
API_ID = int(os.environ.get("API_ID", "123456"))
API_HASH = os.environ.get("API_HASH", "ВАШ_API_HASH")
BOT_TOKEN = os.environ.get("BOT_TOKEN", "ВАШ_ТОКЕН_БОТА")

# Токен CryptoBot: @CryptoBot -> Crypto Pay -> Create App -> API Token
CRYPTO_TOKEN = os.environ.get("CRYPTO_TOKEN", "ТОКЕН_CRYPTOBOT")

# Сессии аккаунтов-проверяльщиков (SESSION_1, SESSION_2 в переменных)
# Можно добавлять сколько нужно: SESSION_1, SESSION_2, ... SESSION_10
SESSIONS = [os.environ.get(f"SESSION_{i}", "").strip() for i in range(1, 11)]
SESSIONS = [x for x in SESSIONS if x] or [
    "SESSION_STRING_АККАУНТА_1",
    "SESSION_STRING_АККАУНТА_2",
    "SESSION_STRING_АККАУНТА_3",
    "SESSION_STRING_АККАУНТА_4",
]

# Админы (вечный премиум + команда /give). Через запятую в переменной.
ADMIN_IDS = {int(x) for x in os.environ.get("ADMIN_IDS", "0").split(",")
             if x.strip().isdigit()}

# Тарифы: ключ -> (дней, звёзд, USDT)
TARIFFS = {
    "2": (2, 15, "0.2"),
    "7": (7, 40, "1"),
    "30": (30, 100, "2"),
    "90": (90, 250, "5"),
    "365": (365, 800, "16"),
}

# Токен второго бота (поддержка). Если не задан, поддержка встроена в основной бот.
SUPPORT_TOKEN = os.environ.get("SUPPORT_BOT_TOKEN", "")

# Бонусы для новичков и рефералка
FREE_TRIALS = 3          # бесплатных поисков на 5 букв новичку
REF_DAYS = 1              # дней премиума пригласившему за друга
REF_BONUS_FOR_NEW = 2     # доп. бесплатных поисков приглашённому
REF_MAX = 30              # максимум приглашений с бонусом на человека

FREE_DAILY = int(os.environ.get("FREE_DAILY", "5"))   # бесплатных поисков в день (у премиума без лимита)
MASS_DAILY = int(os.environ.get("MASS_DAILY", "3"))   # массовых поисков в день (у премиума без лимита)
MASS_COUNT = int(os.environ.get("MASS_COUNT", "3"))   # сколько ников находит один массовый поиск
RATE_DAILY = int(os.environ.get("RATE_DAILY", "3"))   # оценок ников в день (у премиума без лимита)
# ИИ Подбор: если задан ключ Anthropic, подбор делает настоящая нейросеть, иначе умный алгоритм
ANTHROPIC_API_KEY = os.environ.get("ANTHROPIC_API_KEY", "").strip()
AI_MODEL = os.environ.get("AI_MODEL", "claude-haiku-5-5")

RENEW_DISCOUNT = 0.2      # скидка на продление премиума
DISCOUNT_DAYS = 3         # за сколько дней до конца (и после) действует скидка
TRAP_EVERY = int(os.environ.get("TRAP_EVERY", "600"))   # как часто проверять ловушки, сек
TRAP_MAX = 5              # ников в ловушке на человека
TRAP_BATCH = 10           # сколько ников проверять за один проход
FAV_MAX = 20              # максимум ников в избранном

PAUSE = 2
# Быстрый предфильтр через t.me: отсеивает занятые ники без аккаунтов и без FloodWait.
# WEB_PREFILTER=0 выключает. WEB_BATCH - сколько ников генерировать за раунд,
# WEB_CONC - сколько страниц t.me грузить одновременно.
WEB_PREFILTER = os.environ.get("WEB_PREFILTER", "1") != "0"
WEB_BATCH = int(os.environ.get("WEB_BATCH", "30"))
WEB_CONC = int(os.environ.get("WEB_CONC", "25"))
# Пауза между поисками одного человека (секунды), считается от конца прошлого поиска.
# Защищает аккаунты и трафик от «спама» кнопкой «Искать ещё». Админов не касается.
SEARCH_GAP = int(os.environ.get("SEARCH_GAP", "10"))
SEARCH_GAP_PREMIUM = int(os.environ.get("SEARCH_GAP_PREMIUM", "3"))
MAX_TRIES = int(os.environ.get("MAX_TRIES", "500" if WEB_PREFILTER else "120"))   # сколько ников проверить за один запуск
MAX_FOUND = 1
# Пока аккаунты на паузе (FloodWait), бот ищет без них: только через t.me,
# и честно помечает такие ники «вероятно свободен». WEB_FALLBACK=0 выключает это.
WEB_FALLBACK = os.environ.get("WEB_FALLBACK", "1") != "0"
# DOUBLE_CHECK=0: проверять только account.CheckUsername, без второго запроса
# ResolveUsername (вдвое меньше нагрузки на аккаунт, чуть меньше точность).
DOUBLE_CHECK = os.environ.get("DOUBLE_CHECK", "0") != "0"   # по умолчанию выключено: лимит ResolveUsername строгий
WAIT_COOL_MAX = int(os.environ.get("WAIT_COOL_MAX", "600"))   # сколько секунд молча ждать аккаунт на паузе
MAX_PARALLEL = 8       # сколько проверок одновременно (не больше числа аккаунтов)
# =====================================================

bot = Client("radar_bot", api_id=API_ID, api_hash=API_HASH,
             bot_token=BOT_TOKEN, in_memory=True)

support = None
SUPPORT_USERNAME = ""
BOT_USERNAME = ""
if SUPPORT_TOKEN:
    support = Client("support_bot", api_id=API_ID, api_hash=API_HASH,
                     bot_token=SUPPORT_TOKEN, in_memory=True)

checkers = []
_cycle = None
taken_cache = set()
unverified = set()   # ники, найденные без подтверждения аккаунтом
waiting = {}
pending = {}      # экран, на котором ждём ввод пользователя
battle_pair = {}   # пара ников в битве для каждого пользователя
charged = {}      # чем оплачен текущий поиск: premium | daily | bonus
tasks = {}
last_search_end = {}   # человек -> когда закончился его последний поиск
last = {}
stats = {}

USERNAME_RE = re.compile(r"^[a-z][a-z0-9_]{3,30}[a-z0-9]$")
C = "bcdfghjklmnprstvwxz"
V = "aeiouy"

# ---------------------------- ДАННЫЕ (премиум) ----------------------------
DATA_FILE = "data.json"
data = {"premium": {}, "paid": [], "users": {}, "promo": {}, "traps": [],
        "favs": {}, "pool": [], "votes": {}, "notified": {}, "week": "", "showcase": {}, "hist": {}}
try:
    with open(DATA_FILE, "r", encoding="utf-8") as f:
        data.update(json.load(f))
except Exception:
    pass


def save_data():
    try:
        with open(DATA_FILE, "w", encoding="utf-8") as f:
            json.dump(data, f)
    except Exception as e:
        print("save error:", repr(e))


def premium_until(uid: int) -> float:
    return float(data["premium"].get(str(uid), 0))


def is_premium(uid: int) -> bool:
    return uid in ADMIN_IDS or premium_until(uid) > time.time()


def add_days(uid: int, days: int, src: str = "другое", note: str = ""):
    base = max(time.time(), premium_until(uid))
    data["premium"][str(uid)] = base + days * 86400
    # журнал: откуда взялся премиум (смотреть командой /who)
    log = data.setdefault("plog", [])
    log.append({"uid": uid, "ts": int(time.time()), "days": days, "src": src, "note": note})
    if len(log) > 3000:
        del log[:-3000]
    save_data()


def premium_text(uid: int) -> str:
    if uid in ADMIN_IDS:
        return "💎 Премиум (навсегда)"
    until = premium_until(uid)
    if until > time.time():
        return "💎 Премиум до " + time.strftime("%d.%m.%Y", time.localtime(until))
    return "🆓 Бесплатный"


def ensure_user(uid: int):
    rec = data["users"].get(str(uid))
    if rec is None:
        rec = {"bonus": FREE_TRIALS, "refs": 0, "ref_by": None,
               "joined": int(time.time())}
        data["users"][str(uid)] = rec
        save_data()
        return rec, True
    return rec, False


def touch(uid: int):
    """Запоминает, когда человек последний раз пользовался ботом (для /stats)."""
    rec = data["users"].get(str(uid))
    if rec is not None and time.time() - int(rec.get("last", 0)) > 60:
        rec["last"] = int(time.time())


def bonus_left(uid: int) -> int:
    rec, _ = ensure_user(uid)
    return int(rec.get("bonus", 0))


def try_use_5(uid: int) -> bool:
    """Можно ли искать 5 букв: премиум или есть бонус (списывает 1)."""
    if is_premium(uid):
        return True
    rec, _ = ensure_user(uid)
    if rec.get("bonus", 0) > 0:
        rec["bonus"] -= 1
        save_data()
        return True
    return False


def needs_5(key) -> bool:
    if key[0] == "len":
        return key[1] == 5
    if key[0] == "pat":
        return len(key[1]) == 5
    if key[0] == "rng":
        return key[1] == 5
    return False


def today_key() -> str:
    # дата по Москве (UTC+3): в полночь лимит обновляется
    return time.strftime("%Y-%m-%d", time.gmtime(time.time() + 3 * 3600))


def searches_left(uid: int) -> int:
    rec, _ = ensure_user(uid)
    if rec.get("day") != today_key():
        rec["day"] = today_key()
        rec["used"] = 0
        save_data()
    return max(0, FREE_DAILY - int(rec.get("used", 0)))


def use_search(uid: int):
    searches_left(uid)                       # сбросит счётчик, если новый день
    rec, _ = ensure_user(uid)
    rec["used"] = int(rec.get("used", 0)) + 1
    save_data()


def mass_left(uid: int) -> int:
    rec, _ = ensure_user(uid)
    if rec.get("mass_day") != today_key():
        rec["mass_day"] = today_key()
        rec["mass_used"] = 0
        save_data()
    return max(0, MASS_DAILY - int(rec.get("mass_used", 0)))


def use_mass(uid: int):
    mass_left(uid)
    rec, _ = ensure_user(uid)
    rec["mass_used"] = int(rec.get("mass_used", 0)) + 1
    save_data()


def rate_left(uid: int):
    """Сколько оценок осталось сегодня (None = без лимита у премиума)."""
    if is_premium(uid):
        return None
    rec, _ = ensure_user(uid)
    if rec.get("rate_day") != today_key():
        rec["rate_day"] = today_key()
        rec["rate_used"] = 0
        save_data()
    return max(0, RATE_DAILY - int(rec.get("rate_used", 0)))


def use_rate(uid: int):
    if is_premium(uid):
        return
    rate_left(uid)
    rec, _ = ensure_user(uid)
    rec["rate_used"] = int(rec.get("rate_used", 0)) + 1
    save_data()


def gate(uid: int, key) -> str:
    """Можно ли начать поиск. Возвращает: premium | daily | bonus | mass | lock5 | limit | masslimit."""
    if is_premium(uid):
        return "premium"
    if key[0] == "mass":
        if mass_left(uid) > 0:
            use_mass(uid)
            return "mass"
        return "masslimit"
    if needs_5(key):
        return "bonus" if try_use_5(uid) else "lock5"
    if searches_left(uid) > 0:
        use_search(uid)
        return "daily"
    return "limit"


def refund(uid: int, kind):
    """Вернуть попытку, если поиск ничего не нашёл."""
    rec, _ = ensure_user(uid)
    if kind == "daily":
        rec["used"] = max(0, int(rec.get("used", 0)) - 1)
        save_data()
    elif kind == "bonus":
        rec["bonus"] = int(rec.get("bonus", 0)) + 1
        save_data()
    elif kind == "mass":
        rec["mass_used"] = max(0, int(rec.get("mass_used", 0)) - 1)
        save_data()


# ---------------------------- CRYPTOBOT ----------------------------
CRYPTO_API = "https://pay.crypt.bot/api"


async def crypto_create(amount: str, desc: str, payload: str) -> dict:
    async with aiohttp.ClientSession() as s:
        async with s.post(
            f"{CRYPTO_API}/createInvoice",
            headers={"Crypto-Pay-API-Token": CRYPTO_TOKEN},
            json={"asset": "USDT", "amount": amount, "description": desc,
                  "payload": payload, "expires_in": 1800},
        ) as r:
            res = await r.json()
    if not res.get("ok"):
        raise RuntimeError(res)
    return res["result"]


async def crypto_get(invoice_id) -> dict | None:
    async with aiohttp.ClientSession() as s:
        async with s.get(
            f"{CRYPTO_API}/getInvoices",
            headers={"Crypto-Pay-API-Token": CRYPTO_TOKEN},
            params={"invoice_ids": str(invoice_id)},
        ) as r:
            res = await r.json()
    items = (res.get("result") or {}).get("items") or []
    return items[0] if items else None


def settle_invoice(item: dict):
    """Выдаёт премиум за оплаченный счёт один раз. Возвращает (uid, days) или None."""
    inv_id = str(item["invoice_id"])
    if inv_id in data["paid"]:
        return None
    try:
        uid_s, key = item.get("payload", "").split(":")
        days = TARIFFS[key][0]
        uid = int(uid_s)
    except Exception:
        return None
    data["paid"].append(inv_id)
    add_days(uid, days, "покупка USDT", f"счёт {inv_id}")
    return uid, days


async def watch_invoice(inv_id):
    for _ in range(190):          # ~30 минут
        await asyncio.sleep(10)
        try:
            item = await crypto_get(inv_id)
        except Exception as e:
            print("watch error:", repr(e))
            continue
        if not item:
            continue
        if item.get("status") == "paid":
            r = settle_invoice(item)
            if r:
                await bot.send_message(
                    r[0], f"✅ Оплата получена. Премиум активирован на {r[1]} дн.")
            return
        if item.get("status") == "expired":
            return


# ---------------------------- ПРОВЕРКА НИКОВ ----------------------------
cooldown = {}   # id клиента -> время, до которого аккаунт на паузе


def pick_checker():
    """Следующий аккаунт, который не на паузе (из-за FloodWait)."""
    now = time.time()
    for _ in range(len(checkers)):
        c = next(_cycle)
        if cooldown.get(id(c), 0) <= now:
            return c
    return None


def all_cooling() -> bool:
    now = time.time()
    return bool(checkers) and all(cooldown.get(id(c), 0) > now for c in checkers)


# Общий предохранитель: сколько обращений к аккаунтам в минуту допускается СУММАРНО
# (поиск пользователей, фон, ловушки, массовый поиск). После любого FloodWait
# на 30 минут лимит падает вдвое, чтобы Telegram не растягивал паузу.
# Лимит проверок считается ОТДЕЛЬНО для каждого аккаунта (FloodWait тоже выдаётся на аккаунт),
# поэтому чем больше аккаунтов, тем быстрее поиск. Старт: API_PER_ACC в минуту на аккаунт.
# Каждые 15 минут без ошибок лимит аккаунта растёт на 1 до API_ACC_MAX, после FloodWait
# лимит ЭТОГО аккаунта режется вдвое и 30 минут не растёт.
API_PER_ACC = int(os.environ.get("API_PER_ACC", "12"))
API_ACC_MAX = int(os.environ.get("API_ACC_MAX", "20"))
CD_PAD = int(os.environ.get("CD_PAD", "15"))          # запас после FloodWait, сек (раньше было 300)
SHORT_WAIT = int(os.environ.get("SHORT_WAIT", "30"))  # FloodWait короче этого просто пережидаем
_acc_last = {}      # id аккаунта -> время последнего обращения (равномерный темп)
API_WINDOW = 60
_acc_calls = {}     # id аккаунта -> времена его последних обращений
_acc_cur = {}       # id аккаунта -> текущий лимит в минуту
_acc_flood = {}     # id аккаунта -> время последнего FloodWait
_acc_raise = {}     # id аккаунта -> когда лимит поднимали в последний раз


def _acc_limit(app) -> int:
    k, now = id(app), time.time()
    cur = _acc_cur.get(k, float(API_PER_ACC))
    last = _acc_raise.setdefault(k, now)
    if now - last > 600 and now - _acc_flood.get(k, 0) > 1200 and cur < API_ACC_MAX:
        cur = min(float(API_ACC_MAX), cur + 1)
        _acc_raise[k] = now
    _acc_cur[k] = cur
    return max(1, int(cur))


def _acc_flood_hit(app):
    k = id(app)
    _acc_cur[k] = max(4.0, _acc_cur.get(k, float(API_PER_ACC)) * 0.6)
    _acc_flood[k] = time.time()


def acc_limit_text() -> str:
    return ", ".join(f"#{i} {_acc_limit(c)}/мин" for i, c in enumerate(checkers, 1)) or "нет аккаунтов"


async def acquire_checker():
    """Отдаёт аккаунт, у которого есть свободный слот. Запросы идут РАВНОМЕРНО
    (не пачкой), это главный способ не ловить FloodWait. None - если все аккаунты
    надолго на паузе."""
    if _cycle is None:
        return None
    while True:
        now = time.time()
        soonest_free = None
        for _ in range(len(checkers)):
            c = next(_cycle)
            k = id(c)
            if cooldown.get(k, 0) > now:
                continue
            lim = _acc_limit(c)
            calls = _acc_calls.setdefault(k, [])
            calls[:] = [t for t in calls if now - t < API_WINDOW]
            gap = (API_WINDOW / lim) * random.uniform(0.85, 1.1)
            ready_at = _acc_last.get(k, 0) + gap
            if len(calls) < lim and now >= ready_at:
                calls.append(now)
                _acc_last[k] = now
                return c
            soonest_free = ready_at if soonest_free is None else min(soonest_free, ready_at)
        if all_cooling():
            left = min(cooldown.get(id(c), 0) for c in checkers) - now
            if left > SHORT_WAIT:
                return None
            await asyncio.sleep(max(0.2, left + 0.2))
            continue
        wait = (soonest_free - now) if soonest_free else 0.3
        await asyncio.sleep(min(max(wait, 0.05), 1.0))


# Предпроверка через ResolveUsername: у Telegram этот запрос лимитируется заметно мягче, чем
# CheckUsername. Если ник кому-то принадлежит, Resolve это скажет, и дорогой CheckUsername
# на него вообще не тратится (по статистике «похоже свободных» по t.me многие на деле заняты).
# RESOLVE_FILTER=0 выключает; RES_PER_ACC - обращений Resolve в минуту на аккаунт.
RESOLVE_FILTER = os.environ.get("RESOLVE_FILTER", "1") != "0"
RES_PER_ACC = int(os.environ.get("RES_PER_ACC", "4"))
cooldown_res = {}     # id аккаунта -> до какого времени Resolve на паузе


def persist_cooldowns():
    """Паузы запоминаются на диск: после перезапуска бот не стучится в аккаунты, пока они на паузе."""
    try:
        now = time.time()
        chk, res = {}, {}
        for i, c in enumerate(checkers):
            if cooldown.get(id(c), 0) > now:
                chk[str(i)] = cooldown[id(c)]
            if cooldown_res.get(id(c), 0) > now:
                res[str(i)] = cooldown_res[id(c)]
        data["cooldowns"] = {"check": chk, "res": res}
        save_data()
    except Exception as e:
        print("persist_cooldowns error:", repr(e), flush=True)


def restore_cooldowns():
    now = time.time()
    saved = data.get("cooldowns") or {}
    for kind, store in (("check", cooldown), ("res", cooldown_res)):
        for i, ts in (saved.get(kind) or {}).items():
            try:
                i, ts = int(i), float(ts)
            except (TypeError, ValueError):
                continue
            if i < len(checkers) and ts > now:
                store[id(checkers[i])] = ts
_res_calls = {}


async def acquire_resolver(wait: bool = True):
    if _cycle is None:
        return None
    while True:
        now = time.time()
        for _ in range(len(checkers)):
            c = next(_cycle)
            if cooldown_res.get(id(c), 0) > now:
                continue
            calls = _res_calls.setdefault(id(c), [])
            calls[:] = [t for t in calls if now - t < API_WINDOW]
            if len(calls) < RES_PER_ACC:
                calls.append(now)
                return c
        if not wait or all(cooldown_res.get(id(c), 0) > now for c in checkers):
            return None
        await asyncio.sleep(0.5)


async def resolve_status(name: str, wait: bool = True) -> str:
    """'taken' - ник кому-то принадлежит; 'free' - никому не назначен;
    'error' - не удалось выяснить (тогда решает обычная проверка)."""
    app = await acquire_resolver(wait)
    if app is None:
        return "error"
    try:
        await app.invoke(functions.contacts.ResolveUsername(username=name))
        web_stats["res_taken"] = web_stats.get("res_taken", 0) + 1
        return "taken"
    except UsernameNotOccupied:
        web_stats["res_free"] = web_stats.get("res_free", 0) + 1
        return "free"
    except FloodWait as e:
        cooldown_res[id(app)] = time.time() + e.value + CD_PAD
        persist_cooldowns()
        print(f"Resolve на паузе {e.value} сек у аккаунта", flush=True)
        return "error"
    except RPCError as e:
        if e.ID == "USERNAME_NOT_OCCUPIED":
            web_stats["res_free"] = web_stats.get("res_free", 0) + 1
            return "free"
        return "error"
    except Exception:
        return "error"


async def check_status(name: str) -> str:
    if RESOLVE_FILTER and await resolve_status(name, wait=False) == "taken":
        return "taken"
    for _ in range(4):
        app = await acquire_checker()
        if app is None:
            return "error"
        try:
            ok = await app.invoke(
                functions.account.CheckUsername(username=name))
            if not ok:
                return "taken"
            if not DOUBLE_CHECK:
                return "free"
            try:
                await app.invoke(
                    functions.contacts.ResolveUsername(username=name))
                return "taken"
            except UsernameNotOccupied:
                return "free"
            except FloodWait:
                raise
            except RPCError as e:
                return "free" if e.ID == "USERNAME_NOT_OCCUPIED" else "error"
        except UsernameInvalid:
            return "invalid"
        except UsernameOccupied:
            return "taken"
        except FloodWait as e:
            _acc_flood_hit(app)
            # аккаунт сразу уходит на паузу (чтобы параллельные проверки не добивали лимит),
            # а этот ник проверит другой аккаунт или тот же после паузы
            cooldown[id(app)] = time.time() + e.value + CD_PAD
            if e.value > 60:
                persist_cooldowns()
            print(f"Аккаунт на паузе {e.value} сек (FloodWait)", flush=True)
            continue
        except RPCError as e:
            if e.ID == "USERNAME_PURCHASE_AVAILABLE":
                return "fragment"
            print("check error:", name, e.ID)
            return "error"
        except Exception as e:
            print("check exception:", name, repr(e))
            return "error"
    return "error"


# ---------------------------- ГЕНЕРАЦИЯ ----------------------------
# Читаемые ники: только буквы, без цифр и подчёркиваний.
# READABLE_ONLY=0 в переменных окружения вернёт старый режим со случайными буквами.
READABLE_ONLY = os.environ.get("READABLE_ONLY", "1") != "0"
READ_MIN = int(os.environ.get("READ_MIN", "8"))      # минимальная читабельность (1-10)

NICE_C = "bdfgklmnprstvz"                            # красивые согласные (без q, x, w, y...)
NICE_V = "aeiou"
ONSETS = ["st", "tr", "br", "dr", "kr", "pr", "fl", "pl", "gr", "sl", "sk", "sp", "sh", "ch"]
CODAS = ["n", "r", "l", "s", "t", "m", "k", "nd", "nt", "rt", "st", "lt"]


def _has_junk(name: str) -> bool:
    """Цифры, подчёркивания и повтор одной буквы подряд (aa, ss)."""
    return (any(ch.isdigit() or ch == "_" for ch in name)
            or any(a == b for a, b in zip(name, name[1:])))


def _good_shape(name: str) -> bool:
    """Не больше двух согласных подряд, ник не заканчивается на скопление согласных."""
    isv = [ch in NICE_V for ch in name]
    if not isv[-1] and not isv[-2]:
        return False
    for i in range(len(name) - 2):
        if not (isv[i] or isv[i + 1] or isv[i + 2]):
            return False
    return True


LOOSE_CHANCE = float(os.environ.get("LOOSE_CHANCE", "0.3"))   # доля «широких» ников


def _gen_loose(n: int) -> str:
    """Широкий пул: строгое чередование согласная-гласная по всему алфавиту
    (включая c, h, j, w, x, y). Всё равно произносимо и без цифр."""
    for _ in range(20):
        start = random.choice([0, 1])
        s = "".join(random.choice(C if (i + start) % 2 == 0 else V)
                    for i in range(n))
        if not any(a == b for a, b in zip(s, s[1:])):
            return s
    return s


def gen_readable(n: int) -> str:
    """Произносимый ник из слогов, только буквы, нужной длины."""
    if random.random() < LOOSE_CHANCE:
        return _gen_loose(n)
    for _ in range(60):
        s = ""
        while len(s) < n:
            onset = random.choice(ONSETS) if random.random() < 0.2 else random.choice(NICE_C)
            syl = onset + random.choice(NICE_V)
            if random.random() < 0.35:
                syl += random.choice(CODAS)
            s += syl
        s = s[:n]
        if (len(s) == n and not _has_junk(s) and _good_shape(s)
                and readability(s) >= READ_MIN):
            return s
    # запасной вариант: строгое чередование согласная-гласная
    start = random.choice([0, 1])
    return "".join(random.choice(NICE_C if (i + start) % 2 == 0 else NICE_V)
                   for i in range(n))


def _gen_word_old(n: int) -> str:
    start = random.choice([0, 1])
    return "".join(random.choice(C if (i + start) % 2 == 0 else V)
                   for i in range(n))


def _gen_mixed_old(n: int) -> str:
    """Старый режим: половина слов, половина случайных букв (с цифрами)."""
    if random.random() < 0.5:
        return _gen_word_old(n)
    letters = "abcdefghijklmnopqrstuvwxyz"
    s = random.choice(letters)
    for _ in range(n - 1):
        s += random.choice(letters + "0123456789") if random.random() < 0.12 else random.choice(letters)
    return s


def gen_word(n: int) -> str:
    return gen_readable(n) if READABLE_ONLY else _gen_word_old(n)


def gen_mixed(n: int) -> str:
    return gen_readable(n) if READABLE_ONLY else _gen_mixed_old(n)


def gen_pattern(p: str) -> str:
    return "".join(random.choice(C + V) if ch == "?" else ch for ch in p)


def readability(name: str) -> int:
    score = 10
    for a, b in zip(name, name[1:]):
        if (a in V) == (b in V):
            score -= 1
    if any(ch.isdigit() or ch == "_" for ch in name):
        score -= 2
    return max(1, min(10, score))


def rating(name: str) -> int:
    base = {5: 7, 6: 5, 7: 4, 8: 3}.get(len(name), 2)
    return max(1, min(10, base + (readability(name) - 5) // 3))


def price(name: str) -> str:
    return {5: "95-140", 6: "25-60", 7: "8-20", 8: "3-8"}.get(
        len(name), "1-3") + " TON (примерно)"


# ---------------------------- ОФОРМЛЕНИЕ ----------------------------
HERE = os.path.dirname(os.path.abspath(__file__))
FONT_FILE = os.path.join(HERE, "font.otf")
banner_cache = {}          # имя баннера -> file_id в Telegram (чтобы не грузить заново)


# Новогоднее оформление. SEASON=auto - включается 1 декабря и выключается 15 января;
# SEASON=ny - включить принудительно (удобно проверить заранее); SEASON=off - выключить.
# Баннеры сезона лежат рядом с ботом под именами banner_ny_<имя>.png; если такого файла нет,
# берётся обычный banner_<имя>.png.
SEASON = os.environ.get("SEASON", "auto").strip().lower()


def ny_active() -> bool:
    if SEASON == "ny":
        return True
    if SEASON == "off":
        return False
    t = time.localtime()
    return t.tm_mon == 12 or (t.tm_mon == 1 and t.tm_mday <= 14)


def _bkey(name):
    return ("ny_" if ny_active() else "") + str(name)


def banner(name):
    ck = _bkey(name)
    if ck in banner_cache:
        return banner_cache[ck]
    if ny_active():
        p = os.path.join(HERE, f"banner_ny_{name}.png")
        if os.path.exists(p):
            return p
    p = os.path.join(HERE, f"banner_{name}.png")
    return p if os.path.exists(p) else None


def _remember(name, msg):
    try:
        if name and _bkey(name) not in banner_cache and msg is not None and msg.photo:
            banner_cache[_bkey(name)] = msg.photo.file_id
    except Exception:
        pass


def price_short(name: str) -> str:
    return price(name).replace(" (примерно)", "")


# ---------------------------- FRAGMENT (реальная цена) ----------------------------
FRAG_HEADERS = {
    "User-Agent": "Mozilla/5.0 (Linux; Android 13) AppleWebKit/537.36 "
                  "(KHTML, like Gecko) Chrome/120.0 Mobile Safari/537.36"
}
FRAG_STATUSES = [
    ("tm-status-avail", "доступен для покупки"),
    ("tm-status-auction", "на аукционе"),
    ("tm-status-sold", "продан"),
    ("tm-status-unavail", "недоступен"),
]
_frag_cache = {}          # ник -> (время, статус, цена в TON)
_ton_cache = [0.0, None]  # время, курс TON в USD


async def ton_usd():
    """Курс TON в долларах (кэш на 10 минут)."""
    now = time.time()
    if _ton_cache[1] and now - _ton_cache[0] < 600:
        return _ton_cache[1]
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(
                    "https://api.coingecko.com/api/v3/simple/price",
                    params={"ids": "the-open-network", "vs_currencies": "usd"},
                    timeout=aiohttp.ClientTimeout(total=10)) as r:
                j = await r.json()
        _ton_cache[0] = now
        _ton_cache[1] = float(j["the-open-network"]["usd"])
    except Exception as e:
        print("ton rate error:", repr(e), flush=True)
    return _ton_cache[1]


async def fragment_info(name: str):
    """(статус, цена в TON) с Fragment. (None, None), если не удалось загрузить."""
    now = time.time()
    cached = _frag_cache.get(name)
    if cached and now - cached[0] < 300:
        return cached[1], cached[2]
    try:
        async with aiohttp.ClientSession() as s:
            async with s.get(f"https://fragment.com/username/{name}",
                             headers=FRAG_HEADERS,
                             timeout=aiohttp.ClientTimeout(total=15)) as r:
                page = await r.text()
    except Exception as e:
        print("fragment error:", name, repr(e), flush=True)
        return None, None

    status = "не найден на Fragment"
    for key, label in FRAG_STATUSES:
        if key in page:
            status = label
            break

    price_ton = None
    m = re.search(r'icon-ton">\s*([\d,\.]+)', page)
    if m:
        try:
            price_ton = float(m.group(1).replace(",", ""))
        except ValueError:
            price_ton = None

    _frag_cache[name] = (now, status, price_ton)
    if len(_frag_cache) > 500:
        _frag_cache.pop(next(iter(_frag_cache)), None)
    return status, price_ton


async def fragment_line(name: str) -> str:
    """Готовая строка про Fragment: статус, реальная цена, ссылка."""
    status, price_ton = await fragment_info(name)
    if status is None:
        return f"🏷 Fragment: не удалось загрузить · {price_short(name)} (оценка)"
    line = f"🏷 Fragment: {status}"
    if price_ton is not None:
        rate = await ton_usd()
        line += f" · 💰 {price_ton:g} TON"
        if rate:
            line += f" (~${price_ton * rate:,.0f})"
    return line + f"\n   🔗 https://fragment.com/username/{name}"


# ---------------------------- БЫСТРЫЙ ПРЕДФИЛЬТР (t.me) ----------------------------
_web_off_until = 0.0
_web_429 = [5.0, 0.0]   # текущий бэкофф, время последнего 429
_web_sem = None
_web_session = None


# Бесплатный хостинг режет бота при 1 ГБ трафика в сутки (вход+выход), поэтому:
# читаем только начало страницы t.me и держим суточный бюджет на веб-проверки.
WEB_READ_BYTES = int(os.environ.get("WEB_READ_BYTES", "12288"))          # сколько байт страницы читаем
WEB_MB_PER_DAY = float(os.environ.get("WEB_MB_PER_DAY", "400"))          # всего на t.me в сутки (UTC), МБ
WEB_BG_MB_PER_DAY = float(os.environ.get("WEB_BG_MB_PER_DAY", "150"))    # из них на фоновый запас, МБ
_web_traffic = {"day": "", "all": 0, "bg": 0}


def _traffic_roll():
    d = time.strftime("%Y-%m-%d", time.gmtime())
    if _web_traffic["day"] != d:
        _web_traffic.update(day=d, all=0, bg=0)


def web_budget_ok(bg: bool = False) -> bool:
    _traffic_roll()
    if _web_traffic["all"] >= WEB_MB_PER_DAY * 1e6:
        return False
    if bg and _web_traffic["bg"] >= WEB_BG_MB_PER_DAY * 1e6:
        return False
    return True


def bg_paced_ok() -> bool:
    """Растягивает суточный бюджет фона на все сутки, а не сжигает его за первые минуты:
    к текущему моменту суток фону разрешена только соответствующая доля бюджета (+8 МБ на разгон)."""
    _traffic_roll()
    g = time.gmtime()
    secs = g.tm_hour * 3600 + g.tm_min * 60 + g.tm_sec
    allowed = WEB_BG_MB_PER_DAY * 1e6 * (secs / 86400) + 8e6
    return _web_traffic["bg"] <= allowed


def traffic_text() -> str:
    _traffic_roll()
    return (f"{_web_traffic['all'] / 1e6:.0f} МБ из {WEB_MB_PER_DAY:.0f} "
            f"(фон {_web_traffic['bg'] / 1e6:.0f} из {WEB_BG_MB_PER_DAY:.0f})")


# Самопроверка: если t.me отдаёт страницы, которые бот не понимает (формат изменился,
# защита от ботов), предфильтр автоматически отключается и поиск идёт через аккаунты.
# Раз в 10 минут бот на 20 секунд пробует снова.
_web_recent = []          # последние результаты разбора: распознана ли страница
_web_next_probe = 0.0
_web_probe_until = 0.0


def _web_note(ok: bool):
    _web_recent.append(ok)
    if len(_web_recent) > 200:
        del _web_recent[:100]


def web_healthy() -> bool:
    global _web_next_probe, _web_probe_until
    now = time.time()
    if now < _web_probe_until or len(_web_recent) < 40:
        return True
    if sum(_web_recent) / len(_web_recent) >= 0.5:
        return True
    if now >= _web_next_probe:
        _web_next_probe = now + 600
        _web_probe_until = now + 20
        _web_recent.clear()
        return True
    return False


def web_on() -> bool:
    return WEB_PREFILTER and web_healthy()


def web_health_text() -> str:
    if not _web_recent:
        return "пока нет данных"
    return (f"{100 * sum(_web_recent) // len(_web_recent)}% страниц распознано"
            + ("" if web_healthy() else " - предфильтр ВЫКЛЮЧЕН, ищем через аккаунты"))


def _meta_title(page: str):
    """Заголовок из og:title (любой порядок атрибутов) или None."""
    for pat in (r'<meta[^>]*property=["\']og:title["\'][^>]*content=["\']([^"\']*)["\']',
                r'<meta[^>]*content=["\']([^"\']*)["\'][^>]*property=["\']og:title["\']'):
        m = re.search(pat, page)
        if m:
            t = html.unescape(m.group(1)).strip()
            if t:
                return t
    return None


def parse_tme(page: str):
    """True - ник занят, False - похоже свободен, None - страница непонятна.
    «Занят» ставим только если видим настоящий профиль; страницы-заглушки
    (защита от ботов, ошибка) дают None, а не ложное «занят»."""
    t = _meta_title(page)
    if t:
        return not t.startswith("Telegram: Contact @")
    m = re.search(r'<title>([^<]*)</title>', page)
    if m and html.unescape(m.group(1)).strip().startswith("Telegram: Contact @"):
        return False
    if 'tgme_page_title' in page:      # блок с именем есть только у существующего профиля
        return True
    return None


async def web_taken(name: str, bg: bool = False):
    """True - ник точно занят (по странице t.me), False - похоже свободен,
    None - не удалось выяснить (тогда проверяет аккаунт)."""
    global _web_off_until, _web_sem, _web_session
    if time.time() < _web_off_until or not web_budget_ok(bg):
        return None
    try:
        if _web_sem is None:
            _web_sem = asyncio.Semaphore(WEB_CONC)
        if _web_session is None or _web_session.closed:
            _web_session = aiohttp.ClientSession(headers=FRAG_HEADERS)
        async with _web_sem:
            async with _web_session.get(
                    f"https://t.me/{name}",
                    timeout=aiohttp.ClientTimeout(total=10)) as r:
                if r.status == 429:
                    _web_429[0] = min(_web_429[0] * 2, 60) if time.time() - _web_429[1] < 120 else 5
                    _web_429[1] = time.time()
                    _web_off_until = time.time() + _web_429[0]   # бэкофф 5-10-20-40-60 сек
                    return None
                if r.status != 200:
                    return None
                try:
                    data = await r.content.readexactly(WEB_READ_BYTES)
                except asyncio.IncompleteReadError as e:
                    data = e.partial            # страница короче лимита - это нормально
                page = data.decode("utf-8", "ignore")
                used = len(data) + 700          # +заголовки (оценка, с запасом)
                _web_traffic["all"] += used
                if bg:
                    _web_traffic["bg"] += used
    except Exception:
        return None
    res = parse_tme(page)
    _web_note(res is not None)
    return res


web_stats = {"taken": 0, "free": 0, "unknown": 0,
             "api_free": 0, "api_taken": 0, "api_error": 0}


async def web_prefilter(names, bg: bool = False):
    """Отсеивает занятые через t.me.
    Возвращает (кандидаты для проверки аккаунтами, реально проверено сайтом,
    пропущено без проверки). «Похоже свободные» отправляются на проверку
    аккаунтом ВСЕ; «неизвестные» (ошибка/429) - только часть, чтобы не
    упереться в лимиты."""
    res = await asyncio.gather(*(web_taken(n, bg) for n in names))
    probably_free, unknown, taken_n = [], [], 0
    for n, t in zip(names, res):
        if t is True:
            taken_cache.add(n)
            taken_n += 1
        elif t is False:
            probably_free.append(n)
        else:
            unknown.append(n)
    web_stats["taken"] += taken_n
    web_stats["free"] += len(probably_free)
    web_stats["unknown"] += len(unknown)
    room = max(1, len(checkers))
    keep_unknown = unknown[:room]
    skipped = len(unknown) - len(keep_unknown)
    keep = probably_free + keep_unknown
    return keep, taken_n, skipped


def left_text(uid: int) -> str:
    if is_premium(uid):
        return "безлимит 💎"
    return f"{searches_left(uid)} из {FREE_DAILY}"


def _font(size: int):
    try:
        return ImageFont.truetype(FONT_FILE, size)
    except Exception:
        pass
    try:
        return ImageFont.load_default(size)
    except Exception:
        return ImageFont.load_default()


def make_card_image(nick: str, rank: int, price_txt: str, uname: str):
    """Картинка с найденным ником (только латиница и цифры, русские буквы не нужны)."""
    W_, H_ = 1280, 640
    img = Image.new("RGB", (W_, H_), (10, 24, 70))
    d = ImageDraw.Draw(img)
    for y in range(H_):
        k = y / H_
        d.line([(0, y), (W_, y)], fill=(int(10 + 12 * k), int(28 + 22 * k), int(84 + 34 * k)))
    d.rounded_rectangle((22, 22, W_ - 22, H_ - 22), 40, outline=(60, 130, 235), width=5)
    # значок лупы
    d.ellipse((72, 72, 124, 124), outline=(255, 255, 255), width=7)
    d.line((116, 116, 146, 146), fill=(255, 255, 255), width=8)
    # плашка ранга
    f1 = _font(34)
    tag = f"RANK {rank}/10"
    tw = d.textlength(tag, font=f1)
    x0, x1 = W_ - 80 - tw - 56, W_ - 70
    d.rounded_rectangle((x0, 66, x1, 132), 33,
                        fill=(14, 40, 112), outline=(255, 255, 255), width=3)
    d.text(((x0 + x1) / 2, 99), tag, font=f1, fill=(255, 255, 255), anchor="mm")
    # ник
    text_ = "@" + nick
    size = 170
    f2 = _font(size)
    while d.textlength(text_, font=f2) > W_ - 200 and size > 60:
        size -= 8
        f2 = _font(size)
    d.text((W_ // 2, 270), text_, font=f2, fill=(255, 255, 255), anchor="mm")
    uw = d.textlength(text_, font=f2)
    d.line((W_ // 2 - uw / 2, 270 + size // 2 + 14, W_ // 2 + uw / 2, 270 + size // 2 + 14),
           fill=(120, 170, 255), width=4)
    # цена
    f3 = _font(86)
    pw = d.textlength(price_txt, font=f3)
    d.rounded_rectangle((W_ // 2 - pw / 2 - 50, 390, W_ // 2 + pw / 2 + 50, 508), 52,
                        fill=(18, 70, 56), outline=(34, 224, 138), width=5)
    d.text((W_ // 2, 449), price_txt, font=f3, fill=(34, 224, 138), anchor="mm")
    # звёзды
    filled = max(0, min(5, rank // 2))
    for i in range(5):
        cx = W_ // 2 + (i - 2) * 64
        cy = 560
        pts = []
        for j in range(10):
            a = -math.pi / 2 + j * math.pi / 5
            rr = 26 if j % 2 == 0 else 12
            pts.append((cx + rr * math.cos(a), cy + rr * math.sin(a)))
        if i < filled:
            d.polygon(pts, fill=(255, 205, 45))
        else:
            d.polygon(pts, outline=(120, 140, 200), fill=(18, 36, 100))
    f4 = _font(30)
    d.text((W_ // 2, 612), "@" + uname, font=f4, fill=(160, 190, 255), anchor="mm")
    buf = io.BytesIO()
    img.save(buf, "JPEG", quality=86)
    buf.seek(0)
    buf.name = "card.jpg"
    return buf


async def send_screen(chat_id, caption, kb=None, name=None, photo=None):
    src = photo if photo is not None else (banner(name) if name else None)
    if src is not None:
        try:
            m = await bot.send_photo(chat_id, src, caption=caption,
                                     reply_markup=kb, parse_mode=ParseMode.HTML)
            _remember(name, m)
            return m
        except Exception as e:
            print("send_photo error:", repr(e), flush=True)
            if hasattr(src, "seek"):
                src.seek(0)
    return await bot.send_message(chat_id, caption, reply_markup=kb,
                                  parse_mode=ParseMode.HTML)


async def show(msg, caption, kb=None, name=None, photo=None):
    """Меняет сообщение-экран на месте (картинка + подпись + кнопки).
    Возвращает актуальное сообщение (оно может быть новым, если правка не вышла)."""
    src = photo if photo is not None else (banner(name) if name else None)
    try:
        if msg.photo:
            if src is not None:
                new = await msg.edit_media(
                    InputMediaPhoto(src, caption=caption, parse_mode=ParseMode.HTML),
                    reply_markup=kb)
                _remember(name, new)
                return new
            return await msg.edit_caption(caption, parse_mode=ParseMode.HTML,
                                          reply_markup=kb)
        if src is None:
            return await msg.edit_text(caption, parse_mode=ParseMode.HTML,
                                       reply_markup=kb)
    except MessageNotModified:
        return msg
    except Exception as e:
        print("show error:", repr(e), flush=True)
        if photo is not None and hasattr(photo, "seek"):
            photo.seek(0)
    new = await send_screen(msg.chat.id, caption, kb, name, photo)
    try:
        await msg.delete()
    except Exception:
        pass
    return new


async def set_caption(msg, text, kb=None):
    try:
        if msg.photo:
            await msg.edit_caption(text, parse_mode=ParseMode.HTML, reply_markup=kb)
        else:
            await msg.edit_text(text, parse_mode=ParseMode.HTML, reply_markup=kb)
    except FloodWait as e:
        await asyncio.sleep(min(e.value, 10))
    except Exception:
        pass


async def ack(q, text=None, alert=False):
    if q is None or getattr(q, "_acked", False):
        return
    q._acked = True
    try:
        await q.answer(text, show_alert=alert)
    except Exception:
        pass


async def delete_later(msg, sec):
    await asyncio.sleep(sec)
    try:
        await msg.delete()
    except Exception:
        pass


# ---------------------------- КНОПКИ И ТЕКСТЫ ----------------------------
# ---------------------------- СТИЛЬ: КНОПКИ И ЭКРАНЫ ----------------------------
try:
    _STYLE_OK = "style" in inspect.signature(InlineKeyboardButton.__init__).parameters
except Exception:
    _STYLE_OK = False
try:
    from pyrogram.enums import ButtonStyle as _ButtonStyle
except Exception:
    _ButtonStyle = None


def B(text, data=None, url=None, style=None):
    """Кнопка. style: primary (синяя), success (зелёная), danger (красная).
    Цвет работает, только если установленная библиотека его поддерживает."""
    kw = {"url": url} if url else {"callback_data": data}
    if style and _STYLE_OK:
        val = style
        if _ButtonStyle is not None:
            val = getattr(_ButtonStyle, style.upper(), style)
        kw["style"] = val
    return InlineKeyboardButton(text, **kw)


def ai_label() -> str:
    return "🚀 ИИ Подбор" if ANTHROPIC_API_KEY else "🧠 Умный подбор"


def mass_text(uid: int) -> str:
    return "безлимит 💎" if is_premium(uid) else f"{mass_left(uid)} из {MASS_DAILY}"


def liquidity(name: str) -> int:
    base = {5: 9, 6: 8, 7: 6, 8: 5}.get(len(name), 4)
    if readability(name) < 8:
        base -= 1
    return max(1, min(10, base))


def result_caption(nick: str, uid: int) -> str:
    uname = BOT_USERNAME or "bot"
    status = ("⚠️ Вероятно свободен (без проверки аккаунтом)"
              if nick in unverified else "✨ Свободен")
    return (
        "✅ <b>НИК НАЙДЕН!</b>\n\n"
        f"<code>@{nick}</code>\n\n"
        f"├ Читабельность - {readability(nick)}/10\n"
        f"├ Примерная цена - {price_short(nick)}\n"
        f"├ Ликвидность - {liquidity(nick)}/10\n"
        f"└ {status}\n\n"
        f"💎 @{uname} · попыток осталось: {left_text(uid)} · {len(nick)} букв"
    )


def menu_kb():
    return InlineKeyboardMarkup([
        [B("🔍 Поиск", "search", style="success"), B("💎 Премиум", "tar", style="primary")],
        [B("🛍 Витрина дня", "vitr", style="primary")],
        [B("👤 Профиль", "prof"), B("🤝 Рефералы", "bon")],
        [B("💸 Оценить", "rate"), support_button()],
        [B("✨ Ещё", "more")],
    ])


def more_kb():
    return InlineKeyboardMarkup([
        [B("🎁 Бонус дня", "daily"), B("🎟 Промокод", "promo")],
        [B("⭐ Избранное", "fav"), B("⚔️ Битва ников", "battle")],
        [B("🏆 Топ", "top")],
        [B("↩️ Назад", "menu")],
    ])


def search_kb(uid=None):
    prem = bool(uid) and is_premium(uid)
    return InlineKeyboardMarkup([
        [B("🔥 5 букв", "s5", style="danger"), B("🔍 6 букв", "s6", style="success")],
        [B("🎛 Фильтр" if prem else "🔒 Фильтр", "filter"), B("📦 Массовый поиск", "mass")],
        [B("↩️ Назад", "menu")],
    ])


def filter_kb(uid=None):
    """Фильтр: умный подбор, по теме и история доступны всем.
    Шаблон, диапазон и ловушка - только в премиуме."""
    rows = [
        [B(ai_label(), "ai", style="primary")],
        [B("🎨 По теме" + (" 🎄" if ny_active() else ""), "thm")],
        [B("📜 История", "hist")],
    ]
    if uid and is_premium(uid):
        rows.insert(0, [B("🔍 Шаблон", "pat"), B("⚙️ Диапазон", "rng")])
        rows.insert(1, [B("🪤 Ловушка", "trap")])
    rows.append([B("↩️ Назад", "search")])
    return InlineKeyboardMarkup(rows)


def rate_kb():
    return InlineKeyboardMarkup([
        [B("💸 Оценить юзернейм", "chk", style="success")],
        [B("↩️ Назад", "menu")],
    ])


def result_kb(nick):
    return InlineKeyboardMarkup([
        [B("🌍 Telegram", f"tgchk_{nick}", style="primary"),
         B("💎 Fragment", url=f"https://fragment.com/username/{nick}", style="primary")],
        [B("🔄 Ещё поиск", f"skip_{nick}", style="success")],
        [B("⭐ В избранное", f"fav_{nick}"), B("📋 Копировать", f"cp_{nick}")],
        [B("🏠 В меню", "menu")],
    ])


def menu_caption(extra: str = "") -> str:
    return (
        extra
        + ("🎄 <b>Radar</b> - главное меню\n\n" if ny_active() else "📡 <b>Radar</b> - главное меню\n\n")
        + "Выберите интересующий раздел"
    )


def search_caption(uid: int) -> str:
    return (
        "🔍 <b>ПОИСК ЮЗЕРНЕЙМА</b>\n"
        "──────────────────\n\n"
        "<blockquote>✅ Каждый найденный ник проходит двойную проверку:\n"
        "• Telegram - не занят профилем, каналом или ботом\n"
        "• Fragment - не выставлен на аукцион или продажу</blockquote>\n\n"
        f"🔗 Осталось попыток сегодня: <b>{left_text(uid)}</b>\n"
        f"📦 Массовых поисков: <b>{mass_text(uid)}</b>\n"
        f"🎁 Бонус-поисков на 5 букв: <b>{bonus_left(uid)}</b>\n\n"
        "Выберите раздел"
    )


def support_button():
    if SUPPORT_USERNAME:
        return InlineKeyboardButton(
            "🆘 Поддержка", url=f"https://t.me/{SUPPORT_USERNAME}")
    return InlineKeyboardButton("🆘 Поддержка", callback_data="sup")


def back_kb(to="menu"):
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("↩️ Назад", callback_data=to)]])


def stop_kb():
    return InlineKeyboardMarkup(
        [[InlineKeyboardButton("⏹ Остановить", callback_data="stop")]])


def again_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("🔄 Искать ещё", callback_data="again")],
        [InlineKeyboardButton("🔍 Поиск", callback_data="search"),
         InlineKeyboardButton("🏠 Меню", callback_data="menu")],
    ])


def tariff_kb(uid=None):
    rows = []
    for k in TARIFFS:
        d, s_, u, disc = price_for(uid, k) if uid else (*TARIFFS[k], 0.0)
        tag = f" (-{int(disc * 100)}%)" if disc else ""
        rows.append([InlineKeyboardButton(
            f"💎 {d} дн. — ⭐{s_} / {u} USDT{tag}", callback_data=f"t_{k}")])
    rows.append([InlineKeyboardButton("↩️ Назад", callback_data="menu")])
    return InlineKeyboardMarkup(rows)


def method_kb(key: str, uid=None):
    d, s_, u, disc = price_for(uid, key) if uid else (*TARIFFS[key], 0.0)
    return InlineKeyboardMarkup([
        [InlineKeyboardButton(f"⭐ Stars — {s_}", callback_data=f"ps_{key}")],
        [InlineKeyboardButton(f"💲 USDT — {u}", callback_data=f"pc_{key}")],
        [InlineKeyboardButton("↩️ Назад", callback_data="tar")],
    ])


def lock_kb():
    return InlineKeyboardMarkup([
        [InlineKeyboardButton("💎 Премиум", callback_data="tar")],
        [InlineKeyboardButton("↩️ Назад", callback_data="search")],
    ])


PREMIUM_LOCK_TEXT = (
    "🔒 <b>Поиск 5 букв</b> доступен в Премиуме.\n\n"
    "В бесплатном режиме поиск от 6 букв, а новичкам даём бонус-поиски "
    "на 5 букв (смотри раздел «Рефералы»)."
)
LIMIT_TEXT = (
    "⏳ <b>Лимит на сегодня исчерпан</b>\n"
    f"Бесплатно доступно {FREE_DAILY} поисков в день, они обновятся завтра.\n\n"
    "💎 В премиуме поиск без лимита и от 5 букв."
)
PROMPTS = {
    "pat": "🔍 <b>Поиск по шаблону</b>\nПришли шаблон, где <code>?</code> — любая буква.\n"
           "Пример: <code>a??b?</code> или <code>?ova?</code>",
    "rng": "⚙️ <b>Диапазон</b>\nПришли диапазон длины, например: <code>6-8</code>",
    "chk": "💸 <b>Оценка ника</b>\nПришли юзернейм, я проверю его и оценю.",
    "ai": "🚀 <b>Подбор по теме</b>\nНапиши слово, имя или тему (например: космос, лиса, кофе). "
          "Я придумаю варианты и найду свободные.",
    "promo": "🎟 <b>Промокод</b>\nПришли промокод, чтобы получить дни премиума.",
    "trap": "🪤 <b>Ловушка</b>\nПришли занятый ник, я напишу, когда он освободится.",
    "support": "🆘 <b>Поддержка</b>\nНапиши свой вопрос одним сообщением, "
               "я передам его администратору. Ответ придёт сюда.",
}
PROMPT_BACK = {"pat": "search", "rng": "search", "chk": "rate", "ai": "search", "support": "menu",
               "promo": "menu", "trap": "trap"}


# ---------------------------- ПОИСК ----------------------------
# ---------------------------- ФОНОВЫЙ ПОИСК ----------------------------
# Включается переменной BG_SEARCH=1. Бот сам копит свободные ники в запас,
# а по кнопке выдаёт сразу (перепроверив, что ник всё ещё свободен).
BG_ENABLED = os.environ.get("BG_SEARCH", "0") == "1"   # запас выключен по умолчанию
BG_LENGTHS = [int(x) for x in os.environ.get("BG_LENGTHS", "5").split(",")
              if x.strip().isdigit()]
BG_PAUSE = float(os.environ.get("BG_PAUSE", "3"))   # пауза между циклами фонового поиска, сек
BG_WORKERS = max(1, int(os.environ.get("BG_WORKERS", "1")))   # сколько фоновых поисковиков работает одновременно
STASH_MAX = int(os.environ.get("STASH_MAX", "30"))  # максимум ников в запасе на каждую длину
stash = {int(k): list(v) for k, v in data.get("stash", {}).items()}
if READABLE_ONLY:   # убираем из запаса старые ники с цифрами и нечитаемые
    stash = {k: [x for x in v if not _has_junk(x) and readability(x) >= READ_MIN]
             for k, v in stash.items()}


def stash_sync():
    data["stash"] = {str(k): v for k, v in stash.items()}
    save_data()


async def take_from_stash(n: int):
    lst = stash.get(n) or []
    if all_cooling():
        # Аккаунты на паузе: ник из запаса сверяем через t.me (и Resolve, если он жив) и честно
        # показываем как «вероятно свободен»: аккаунт проверил его раньше, но не сейчас.
        if not (WEB_PREFILTER and web_healthy()):
            return None
        tries = 0
        while lst and tries < 4:
            nm = lst[0]
            tries += 1
            t = await web_taken(nm)
            if t is None:
                return None            # t.me не ответил: запас не трогаем
            lst.pop(0)
            if t is True:
                taken_cache.add(nm)
                continue
            if RESOLVE_FILTER and await resolve_status(nm, wait=False) == "taken":
                taken_cache.add(nm)
                continue
            unverified.add(nm)
            stash_sync()
            return nm
        stash_sync()
        return None
    tries = 0
    while lst and tries < 4:
        nm = lst.pop(0)
        tries += 1
        stash_sync()
        res = await check_status(nm)
        if res == "free":
            return nm
        if res == "error":       # не смогли проверить (лимит): возвращаем ник в запас
            lst.insert(0, nm)
            stash_sync()
            return None
        taken_cache.add(nm)
    return None


_bg_calls = []   # время последних фоновых обращений к аккаунтам
BG_API_PER_MIN_ACC = int(os.environ.get("BG_API_PER_MIN_ACC", "8"))   # фоновых проверок в минуту на каждый аккаунт   # лимит ФОНОВЫХ проверок аккаунтами в минуту (на всех воркеров)


async def stash_worker():
    await asyncio.sleep(15 + random.random() * 5)
    print("Фоновый поиск включён, длины:", BG_LENGTHS, flush=True)
    while True:
        try:
            if tasks or not checkers or all_cooling():   # кто-то ищет или аккаунты на паузе
                await asyncio.sleep(max(BG_PAUSE, 5))
                continue
            if not web_budget_ok(bg=True) or not bg_paced_ok():   # бюджет трафика фона на этот час исчерпан
                await asyncio.sleep(120)
                continue
            for n in BG_LENGTHS:
                lst = stash.setdefault(n, [])
                if len(lst) >= STASH_MAX:
                    continue
                use_web = web_on()
                batch = WEB_BATCH if use_web else max(1, len(checkers))
                names = []
                for _i in range(batch):
                    for _t in range(8):
                        nm = gen_mixed(n)
                        if (USERNAME_RE.match(nm) and nm not in names
                                and nm not in taken_cache and nm not in lst):
                            names.append(nm)
                            break
                if not names:
                    continue
                if use_web:
                    names, _d, _s = await web_prefilter(names, bg=True)
                # не больше BG_API_PER_MIN проверок аккаунтами в минуту, чтобы не ловить FloodWait
                now_t = time.time()
                _bg_calls[:] = [t for t in _bg_calls if now_t - t < 60]
                room = BG_API_PER_MIN_ACC * max(1, len(checkers)) - len(_bg_calls)
                if room <= 0:
                    continue
                names = names[:room]
                _bg_calls.extend([now_t] * len(names))
                results = await asyncio.gather(*(check_status(x) for x in names))
                changed = False
                for nm, res in zip(names, results):
                    if res in ("taken", "fragment"):
                        taken_cache.add(nm)
                    elif res == "free" and nm not in lst:
                        lst.append(nm)
                        changed = True
                if changed:
                    stash_sync()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print("stash error:", repr(e), flush=True)
        await asyncio.sleep(BG_PAUSE)


# ---------------------------- ИИ ПОДБОР, МАССОВЫЙ ПОИСК ----------------------------
ai_cands = {}       # человек -> список придуманных вариантов ников
tg_last = {}        # человек -> когда нажимал кнопку «Telegram» (защита от спама)
MASS_LIMIT_TEXT = (
    "⏳ <b>Лимит массового поиска исчерпан</b>\n"
    f"Бесплатно доступно {MASS_DAILY} массовых поиска в день, они обновятся завтра.\n\n"
    "💎 В премиуме массовый поиск без лимита."
)
_TR = {"а": "a", "б": "b", "в": "v", "г": "g", "д": "d", "е": "e", "ё": "e", "ж": "zh",
       "з": "z", "и": "i", "й": "y", "к": "k", "л": "l", "м": "m", "н": "n", "о": "o",
       "п": "p", "р": "r", "с": "s", "т": "t", "у": "u", "ф": "f", "х": "h", "ц": "c",
       "ч": "ch", "ш": "sh", "щ": "sh", "ъ": "", "ы": "y", "ь": "", "э": "e", "ю": "yu",
       "я": "ya"}
_SUF = ["x", "o", "a", "ix", "ex", "on", "ar", "us", "en", "an", "ox", "ik", "ra", "la",
        "io", "ia", "ly", "fy", "lab", "hub", "pro", "run", "one"]
_PRE = ["x", "z", "k", "v", "go", "my", "neo", "pro", "hi", "re", "ur", "zen"]


def _translit(s: str) -> str:
    return "".join(_TR.get(ch, ch) for ch in s.lower())


def idea_variants(idea: str):
    """Варианты ников по слову или теме: основы, окончания, приставки, сокращения."""
    words = [w for w in re.findall(r"[a-z0-9]+", _translit(idea)) if len(w) >= 2][:4]
    out = set()
    for w in words:
        stems = {w, w[:4], w[:5], w[:6]}
        vowless = w[0] + re.sub(r"[aeiouy]", "", w[1:])
        if len(vowless) >= 3:
            stems.add(vowless)
        for st in stems:
            if len(st) < 2:
                continue
            out.add(st)
            out.add(st + st[-1])
            for suf in _SUF:
                out.add(st + suf)
            for pre in _PRE:
                out.add(pre + st)
        out.add(w.replace("c", "k"))
        out.add(w.replace("ph", "f"))
        out.add(w.replace("y", "i"))
    if len(words) >= 2:
        a, b2 = words[0], words[1]
        out.update({a + b2, a[:3] + b2[:3], a[:4] + b2[:2], a[:2] + b2[:4]})
    res = [x for x in out if USERNAME_RE.match(x) and 5 <= len(x) <= 9]
    random.shuffle(res)
    return res


async def ai_llm_ideas(idea: str):
    """Настоящий ИИ: просит модель придумать варианты (только если задан ANTHROPIC_API_KEY)."""
    if not ANTHROPIC_API_KEY:
        return []
    prompt = (f"Придумай 40 коротких вариантов Telegram-юзернейма (5-8 символов, только латинские "
              f"буквы a-z и цифры, без подчёркивания, красиво читаются) по теме или слову: {idea}. "
              f"Верни только JSON-массив строк, без пояснений.")
    try:
        async with aiohttp.ClientSession() as s:
            async with s.post(
                "https://api.anthropic.com/v1/messages",
                headers={"x-api-key": ANTHROPIC_API_KEY, "anthropic-version": "2023-06-01",
                         "content-type": "application/json"},
                json={"model": AI_MODEL, "max_tokens": 700,
                      "messages": [{"role": "user", "content": prompt}]},
                timeout=aiohttp.ClientTimeout(total=25),
            ) as r:
                res = await r.json()
        text = "".join(b.get("text", "") for b in res.get("content", []))
        m = re.search(r"\[.*\]", text, re.S)
        arr = json.loads(m.group(0)) if m else []
        return [x.lower() for x in arr if isinstance(x, str) and USERNAME_RE.match(x.lower())]
    except Exception as e:
        print("ai error:", repr(e), flush=True)
        return []


async def ai_build_candidates(idea: str):
    ideas = await ai_llm_ideas(idea)
    rest = [x for x in idea_variants(idea) if x not in ideas]
    # pop() берёт с конца, поэтому идеи модели кладём в конец, чтобы проверялись первыми
    return rest + ideas[::-1]


def ai_next(uid, idea: str) -> str:
    lst = ai_cands.get(uid)
    if not lst:
        lst = idea_variants(idea) or [gen_readable(6)]
        ai_cands[uid] = lst
    return lst.pop() if lst else gen_readable(6)


async def emit_hit(msg, nick, uid, hits, want):
    """Найден свободный ник: одиночный поиск показывает его сразу, массовый копит."""
    if want == 1:
        await show_result(msg, nick, uid)
    else:
        await set_caption(
            msg, f"🔎 <b>Массовый поиск</b>\nНайдено: {len(hits)}/{want}", stop_kb())


async def show_mass(msg, hits, uid):
    lines = "\n".join(
        f"{i}. <code>@{n}</code> - ⭐ {rating(n)}/10 · 💰 {price_short(n)}"
        for i, n in enumerate(hits, 1))
    cap = (f"📦 <b>МАССОВЫЙ ПОИСК</b>\n──────────────────\n"
           f"Найдено свободных: <b>{len(hits)}</b>\n\n{lines}\n\n"
           f"💎 @{BOT_USERNAME or 'bot'} · массовых поисков сегодня: {mass_text(uid)}")
    kb = InlineKeyboardMarkup([
        [B("⭐ Все в избранное", "favall_" + "_".join(hits)),
         B("🔄 Ещё", "again", style="success")],
        [B("🏠 В меню", "menu")],
    ])
    return await show(msg, cap, kb, "mass")


async def show_result(msg, nick, uid):
    """Показывает найденный ник на месте текущего сообщения."""
    cap = result_caption(nick, uid)
    if banner("found"):
        return await show(msg, cap, result_kb(nick), "found")
    try:
        img = make_card_image(nick, rating(nick), price_short(nick), BOT_USERNAME or "bot")
        return await show(msg, cap, result_kb(nick), photo=img)
    except Exception as e:
        print("card error:", repr(e), flush=True)
        return await show(msg, cap, result_kb(nick), "search")


async def run_search(uid: int, gen, key, msg):
    kind = charged.get(uid)
    _last_edit = [0.0]   # правка сообщения не чаще раза в 4 сек: у бота свой лимит на edit
    found = 0
    cancelled = False
    checked = 0
    note = ""
    hits = []
    want = MASS_COUNT if key and key[0] == "mass" else 1
    try:
        if not checkers:
            await show(msg, "⚠️ Проверяющий аккаунт не подключён. "
                            "Проверь SESSION_1 в настройках хоста.",
                       back_kb("search"), "search")
            return
        st = stats.setdefault(uid, {"checked": 0, "found": 0})
        msg = await show(msg, "🔎 <b>Ищу свободные ники...</b>", stop_kb(), "search")

        # сначала пробуем запас фонового поиска
        if key and key[0] == "len" and BG_ENABLED and key[1] in BG_LENGTHS:
            nm = await take_from_stash(key[1])
            if nm:
                st["checked"] += 1
                st["found"] += 1
                found = 1
                await show_result(msg, nm, uid)
                return

        batch = WEB_BATCH if WEB_PREFILTER else max(1, min(len(checkers), MAX_PARALLEL))
        tried = 0
        rounds = 0
        waited = 0.0
        while tried < MAX_TRIES and len(hits) < want:
            use_web = web_on()
            batch = WEB_BATCH if use_web else max(1, min(len(checkers), MAX_PARALLEL))
            if all_cooling() and use_web and WEB_FALLBACK:
                # аккаунты на паузе: ищем только через t.me (ник помечается как
                # «вероятно свободен»), чтобы бот не простаивал часами
                cand = []
                for _i in range(batch):
                    for _t in range(8):
                        nm = gen()
                        if (USERNAME_RE.match(nm) and nm not in cand
                                and nm not in taken_cache):
                            cand.append(nm)
                            break
                res_w = await asyncio.gather(*(web_taken(n) for n in cand))
                for nm, t in zip(cand, res_w):
                    tried += 1
                    checked += 1
                    st["checked"] += 1
                    if t is True:
                        taken_cache.add(nm)
                    elif t is False and len(hits) < want:
                        if RESOLVE_FILTER:       # подтверждаем «похоже свободен» через Resolve, если он доступен
                            rs = await resolve_status(nm, wait=False)
                            if rs == "taken":
                                taken_cache.add(nm)
                                continue
                            # free или error: показываем; ник помечен «вероятно свободен»
                        found = 1
                        hits.append(nm)
                        st["found"] += 1
                        if len(unverified) > 500:
                            unverified.clear()
                        unverified.add(nm)
                        await emit_hit(msg, nm, uid, hits, want)
                if len(hits) < want:
                    rounds += 1
                    if time.time() - _last_edit[0] > 4:
                        _last_edit[0] = time.time()
                        await set_caption(
                            msg, f"🔎 <b>Ищу свободные ники...</b>\nПроверено: {checked}",
                            stop_kb())
                    await asyncio.sleep(0.15)
                continue
            if all_cooling():
                # аккаунты на паузе, запасной поиск выключен: молча ждём
                now_t = time.time()
                left = min(cooldown.get(id(c), 0) for c in checkers) - now_t
                step = max(1.0, min(left, 5.0))
                waited += step
                if waited > WAIT_COOL_MAX:
                    break
                await asyncio.sleep(step)
                continue
            names = []
            for _i in range(batch):
                for _t in range(8):
                    nm = gen()
                    if (USERNAME_RE.match(nm) and nm not in names
                            and nm not in taken_cache):
                        names.append(nm)
                        break
            if not names:
                tried += batch
                continue
            if use_web:
                names, dropped, skipped = await web_prefilter(names)
                tried += dropped + skipped
                checked += dropped
                st["checked"] += dropped
            results = await asyncio.gather(*(check_status(n) for n in names))
            for nm, res in zip(names, results):
                tried += 1
                checked += 1
                st["checked"] += 1
                if res in ("taken", "fragment"):
                    taken_cache.add(nm)
                    web_stats["api_taken"] += 1
                elif res == "free":
                    web_stats["api_free"] += 1
                else:
                    web_stats["api_error"] += 1
                if res == "free" and len(hits) < want:
                    found = 1
                    hits.append(nm)
                    st["found"] += 1
                    await emit_hit(msg, nm, uid, hits, want)
            if len(taken_cache) > 60000:
                taken_cache.clear()
            if len(hits) < want:
                rounds += 1
                if time.time() - _last_edit[0] > 4:
                    _last_edit[0] = time.time()
                    await set_caption(
                        msg, f"🔎 <b>Ищу свободные ники...</b>\nПроверено: {checked}",
                        stop_kb())
                await asyncio.sleep(0.05 if names else 0.2)
    except asyncio.CancelledError:
        cancelled = True
    except Exception as e:
        print("search error:", repr(e), flush=True)
    finally:
        tasks.pop(uid, None)
        last_search_end[uid] = time.time()
        if not found and not cancelled:
            refund(uid, kind)
    if want > 1 and hits:
        await show_mass(msg, hits, uid)
    elif not found:
        if cancelled:
            txt = f"⏹ <b>Остановлено.</b>\nПроверено: {checked}"
        else:
            txt = note or (f"😕 <b>Свободных ников не нашлось</b> за этот запуск "
                           f"(проверено {checked}). Попытка вернулась, попробуй ещё раз.")
        await show(msg, txt, again_kb(), "search")


def start_search(uid: int, gen, key, msg, kind):
    last[uid] = key
    charged[uid] = kind
    tasks[uid] = asyncio.create_task(run_search(uid, gen, key, msg))


async def launch(q, msg, uid: int, key):
    """Проверяет лимиты и запускает поиск на сообщении-экране msg."""
    if uid in tasks:
        await ack(q, "⏳ Поиск уже идёт", True)
        if q is None:
            await show(msg, "⏳ Поиск уже идёт. Дождись результата.", back_kb("search"), "search")
        return
    if uid not in ADMIN_IDS:
        gap = SEARCH_GAP_PREMIUM if is_premium(uid) else SEARCH_GAP
        left = gap - (time.time() - last_search_end.get(uid, 0))
        if left > 0:
            wait_txt = f"⏰ Следующий поиск через {int(left) + 1} сек"
            await ack(q, wait_txt, True)
            if q is None:
                await show(msg, wait_txt, back_kb("search"), "search")
            return
    kind = gate(uid, key)
    if kind == "lock5":
        await show(msg, PREMIUM_LOCK_TEXT, lock_kb(), "premium")
        return
    if kind == "limit":
        await show(msg, LIMIT_TEXT, lock_kb(), "premium")
        return
    if kind == "masslimit":
        await show(msg, MASS_LIMIT_TEXT, lock_kb(), "premium")
        return
    if key[0] in ("len", "pat", "rng"):
        hist_add(uid, key)
    start_search(uid, make_gen(key, uid), key, msg, kind)


# ---------------------------- ПОИСК ПО ТЕМЕ ----------------------------
# Человек выбирает тему, бот собирает ники из слов темы: слово + окончание, приставка + слово,
# смесь двух слов, укороченное слово. Настоящие слова почти всегда заняты, поэтому берутся
# «производные» варианты, а свободные находятся обычной проверкой.
THEMES = {
    "ny": ("🎄 Новый год", ["snow", "frost", "santa", "noel", "yule", "jolly", "merry", "carol", "holly",
                          "sleigh", "cocoa", "candy", "winter", "tinsel", "mitten", "flake", "deer",
                          "polar", "cozy", "spark", "wish", "pine", "glow", "bells", "icy", "elf", "star"]),
    "space": ("🚀 Космос", ["nova", "orbit", "comet", "lunar", "solar", "astro", "cosmo", "galaxy", "quasar",
                           "pulsar", "nebula", "rocket", "meteor", "void", "zenith", "apollo", "vega", "orion",
                           "titan", "luna", "atlas", "photon", "stellar"]),
    "game": ("🎮 Игры", ["pixel", "quest", "loot", "boss", "noob", "level", "arcade", "joker", "rogue", "mage",
                        "ninja", "glitch", "combo", "turbo", "nitro", "blitz", "clutch", "frag", "drift", "skill"]),
    "wild": ("🐺 Звери", ["wolf", "fox", "bear", "hawk", "lynx", "raven", "tiger", "viper", "cobra", "falcon",
                         "panther", "orca", "bison", "otter", "panda", "eagle", "shark", "lion", "rhino"]),
    "cash": ("💰 Деньги", ["coin", "cash", "gold", "rich", "bank", "trade", "token", "vault", "profit", "yield",
                          "mint", "bull", "alpha", "hodl", "chart", "stake", "boost"]),
    "magic": ("✨ Магия", ["magic", "spell", "mystic", "rune", "fairy", "witch", "wizard", "charm", "myth", "aura",
                          "lumen", "arcane", "ember", "shade", "omen", "dream", "astral"]),
}


def gen_theme(tid: str) -> str:
    stems = THEMES.get(tid, THEMES["ny"])[1]
    for _ in range(40):
        base = random.choice(stems)
        r = random.random()
        if r < 0.32:
            nm = base + random.choice(_SUF)
        elif r < 0.50:
            nm = random.choice(_PRE) + base
        elif r < 0.72:                       # начало одного слова + конец другого
            b2 = random.choice(stems)
            nm = base[:random.randint(2, min(4, len(base)))] + b2[-random.randint(2, min(4, len(b2))):]
        elif r < 0.88:                       # укороченное слово + окончание
            nm = base[:max(3, len(base) - random.randint(0, 2))] + random.choice(["ia", "ex", "ox", "ar", "yn", "on", "el", "ir"])
        else:                                # замена одной гласной
            i = random.choice([k for k, ch in enumerate(base) if ch in "aeiou"] or [0])
            nm = base[:i] + random.choice("aeiou") + base[i + 1:] + random.choice(["x", "o", "a", "s"])
        nm = nm.lower()
        if (5 <= len(nm) <= 8 and USERNAME_RE.match(nm) and not _has_junk(nm)
                and readability(nm) >= 6 and nm != base):
            return nm
    return gen_mixed(6)


def themes_kb():
    rows, row = [], []
    for tid, (title, _) in THEMES.items():
        row.append(B(title + (" · сезон" if tid == "ny" and ny_active() else ""), f"thm_{tid}",
                     style="success" if tid == "ny" else None))
        if len(row) == 2:
            rows.append(row)
            row = []
    if row:
        rows.append(row)
    rows.append([B("↩️ Назад", "search")])
    return InlineKeyboardMarkup(rows)


THEMES_TEXT = ("🎨 <b>Поиск по теме</b>\n\n"
               "Выбери тему, и бот подберёт свободные ники из слов этой темы, "
               "например <code>snowix</code> или <code>nova•</code>.\n\n"
               "Совпадения с обычными словами почти всегда заняты, поэтому бот смешивает слова, "
               "меняет окончания и сразу проверяет, свободен ли ник.")


def make_gen(key, uid=None):
    kind = key[0]
    if kind == "len":
        if key[1] <= 6:
            return lambda: gen_mixed(key[1])
        return lambda: gen_word(key[1])
    if kind == "pat":
        return lambda: gen_pattern(key[1])
    if kind == "rng":
        return lambda: gen_word(random.randint(key[1], key[2]))
    if kind == "mass":
        if uid and is_premium(uid):
            return lambda: gen_mixed(random.choice([5, 6]))
        return lambda: gen_mixed(6)
    if kind == "theme":
        tid = key[1]
        return lambda: gen_theme(tid)
    if kind == "ai":
        idea = key[1]
        return lambda: ai_next(uid, idea)


# ---------------------------- ХЕНДЛЕРЫ ----------------------------
# ---------------------------- ОБЯЗАТЕЛЬНАЯ ПОДПИСКА ----------------------------
# SUB_CHANNEL: @юзернейм канала или его числовой ID (-100...). Пусто = подписка не нужна.
# SUB_URL: ссылка для кнопки «Подписаться» (нужна для приватного канала).
# Бот должен быть АДМИНИСТРАТОРОМ этого канала, иначе он не сможет проверять подписку.
SUB_CHANNEL = os.environ.get("SUB_CHANNEL", "@Radar_tgk").strip()
SUB_URL = os.environ.get("SUB_URL", "").strip()
# чистим невидимые символы и пробелы, добавляем @ если забыли
SUB_CHANNEL = "".join(ch for ch in SUB_CHANNEL if ch.isprintable() and not ch.isspace())
if SUB_CHANNEL and not SUB_CHANNEL.lstrip("-").isdigit() and not SUB_CHANNEL.startswith("@"):
    SUB_CHANNEL = "@" + SUB_CHANNEL
_sub_ok = {}     # uid -> время последней успешной проверки

SUB_TEXT = ("📢 <b>Чтобы пользоваться ботом, подпишись на наш канал.</b>\n\n"
            "Подпишись и нажми «✅ Я подписался».")


def sub_link() -> str:
    if SUB_URL:
        return SUB_URL
    if SUB_CHANNEL.startswith("@"):
        return f"https://t.me/{SUB_CHANNEL[1:]}"
    return ""


def sub_kb():
    url = sub_link()
    rows = []
    if url:
        rows.append([InlineKeyboardButton("📢 Подписаться", url=url)])
    rows.append([InlineKeyboardButton("✅ Я подписался", callback_data="sub_check")])
    return InlineKeyboardMarkup(rows)


async def is_subscribed(uid: int, force: bool = False) -> bool:
    if not SUB_CHANNEL or uid in ADMIN_IDS:
        return True
    now = time.time()
    if not force and now - _sub_ok.get(uid, 0) < 120:
        return True
    chat = int(SUB_CHANNEL) if SUB_CHANNEL.lstrip("-").isdigit() else SUB_CHANNEL
    try:
        mem = await bot.get_chat_member(chat, uid)
        ok = mem.status not in (ChatMemberStatus.LEFT, ChatMemberStatus.BANNED)
    except UserNotParticipant:
        ok = False
    except Exception as e:
        # бот не админ канала / неверный канал: не блокируем людей, пишем в лог
        print("sub check error:", repr(e), flush=True)
        return True
    if ok:
        _sub_ok[uid] = now
    else:
        _sub_ok.pop(uid, None)
    return ok


async def send_sub_prompt(chat_id, extra=""):
    try:
        await bot.send_message(chat_id, extra + SUB_TEXT, reply_markup=sub_kb(),
                               parse_mode=ParseMode.HTML)
    except Exception as e:
        print("sub prompt error:", repr(e), flush=True)


@bot.on_message(filters.command("subtest") & filters.private)
async def cmd_subtest(_, m):
    """Админ: диагностика обязательной подписки."""
    if m.from_user.id not in ADMIN_IDS:
        return
    out = [f"SUB_CHANNEL = {SUB_CHANNEL or '(пусто)'}",
           f"SUB_URL = {SUB_URL or '(пусто)'}"]
    if SUB_CHANNEL:
        out.append(f"Ссылка кнопки: {sub_link() or '(нет, нужен SUB_URL)'}")
        bad = [f"{ch} (U+{ord(ch):04X})" for ch in SUB_CHANNEL if ord(ch) > 127]
        if bad:
            out.append("⚠️ В названии канала есть НЕ латинские символы: " + ", ".join(bad)
                       + ". Похожие русские буквы (а, е, о, р, с) ломают ссылку - "
                         "перепечатай название на английской раскладке.")
    if not SUB_CHANNEL:
        out.append("Подписка ВЫКЛЮЧЕНА: SUB_CHANNEL пустой. Впиши канал и перезапусти.")
    else:
        chat = int(SUB_CHANNEL) if SUB_CHANNEL.lstrip("-").isdigit() else SUB_CHANNEL
        try:
            c = await bot.get_chat(chat)
            out.append(f"Канал найден: {c.title}")
        except Exception as e:
            out.append(f"Канал не найден или бот не видит его: {e!r}")
        try:
            mem = await bot.get_chat_member(chat, m.from_user.id)
            out.append(f"Твой статус в канале: {mem.status}")
        except Exception as e:
            out.append(f"Проверка подписчика не работает: {e!r}")
            out.append("Скорее всего бот НЕ администратор канала.")
        out.append("Ты админ бота, поэтому тебя подписка не касается. "
                   "Проверяй с другого аккаунта.")
    await m.reply("\n".join(out))


@bot.on_message(filters.command("acc") & filters.private)
async def cmd_acc(_, m):
    """Админ: живая проверка аккаунтов - отдельно CheckUsername и ResolveUsername."""
    if m.from_user.id not in ADMIN_IDS:
        return
    if not checkers:
        await m.reply("Аккаунты-проверяльщики не подключены.")
        return

    async def probe(c, label, make, known_until=0.0):
        t0 = time.time()
        if known_until > t0:           # пауза уже известна: лишний запрос не отправляем
            left = int(known_until - t0)
            when = time.strftime("%H:%M", time.localtime(known_until))
            return (f"{label}: ⏳ пауза {left // 3600} ч {(left % 3600) // 60} мин "
                    f"(до ~{when} по времени сервера, по записи)"), left
        try:
            await c.invoke(make())
            return f"{label}: ✅ ок ({time.time() - t0:.1f} с)", 0
        except FloodWait as e:
            when = time.strftime("%H:%M", time.localtime(time.time() + e.value))
            return (f"{label}: ⏳ пауза {e.value // 3600} ч {(e.value % 3600) // 60} мин "
                    f"(до ~{when} по времени сервера)"), e.value
        except (UsernameInvalid, UsernameNotOccupied):
            return f"{label}: ✅ ок ({time.time() - t0:.1f} с)", 0
        except RPCError as e:
            if e.ID == "USERNAME_NOT_OCCUPIED":
                return f"{label}: ✅ ок ({time.time() - t0:.1f} с)", 0
            return f"{label}: ⚠️ {e.ID}", 0
        except Exception as e:
            return f"{label}: ⚠️ {e!r}", 0

    out = []
    for i, c in enumerate(checkers, 1):
        r1, f1 = await probe(c, "CheckUsername", lambda: functions.account.CheckUsername(
            username="radar_probe_zq"), cooldown.get(id(c), 0))
        r2, f2 = await probe(c, "ResolveUsername", lambda: functions.contacts.ResolveUsername(
            username="radar_probe_zq"), cooldown_res.get(id(c), 0))
        if f1 > 20:
            cooldown[id(c)] = time.time() + f1
        elif f1 == 0:
            cooldown.pop(id(c), None)
        if f2 > 20:
            cooldown_res[id(c)] = time.time() + f2
        elif f2 == 0:
            cooldown_res.pop(id(c), None)
        out.append(f"Аккаунт #{i}\n• {r1}\n• {r2}")
    persist_cooldowns()
    out.append("Паузы Check и Resolve запоминаются, и бот не стучится в аккаунты, пока они на паузе. "
               "Resolve-фильтр выключается переменной RESOLVE_FILTER=0.")
    await m.reply("\n\n".join(out))


ADS_TOKEN = os.environ.get("ADS_TOKEN", "")
# --- Monetag (реклама через Mini App) ---
MONETAG_ZONE_ID = os.environ.get("MONETAG_ZONE_ID", "").strip()          # номер зоны из кабинета Monetag
MONETAG_SDK_URL = os.environ.get("MONETAG_SDK_URL", "//libtl.com/sdk.js").strip()  # src из кода зоны
WEBAPP_URL = os.environ.get("WEBAPP_URL", "").strip()                    # публичный https-адрес бота, напр. https://bot.up.railway.app
WEB_PORT = int(os.environ.get("PORT", "8080"))
ADS_BLOCK_ID = os.environ.get("ADS_BLOCK_ID", "62544")   # числовая часть bot-62544
AD_COOLDOWN = {}
AD_PENDING = {}         # uid -> время, когда показали рекламу
AD_CLAIM_AT = {}        # uid -> время последней награды
AD_REWARD_BONUS = 3     # поисков на 5 букв за просмотр
AD_CLAIM_COOLDOWN = 6 * 3600


def fetch_ad(uid: int) -> dict:
    qs = urllib.parse.urlencode({"tgid": uid, "blockid": ADS_BLOCK_ID, "language": "ru", "token": ADS_TOKEN})
    with urllib.request.urlopen("https://api.adsgram.ai/advbot?" + qs, timeout=10) as r:
        return json.loads(r.read().decode("utf-8"))


async def send_ad(chat_id: int, uid: int):
    if MONETAG_ZONE_ID and WEBAPP_URL:
        if time.time() - AD_CLAIM_AT.get(uid, 0) < AD_CLAIM_COOLDOWN:
            await bot.send_message(chat_id, "Награда за рекламу уже получена, попробуй позже.")
            return
        kb = InlineKeyboardMarkup([[InlineKeyboardButton(
            "📢 Смотреть рекламу", web_app=WebAppInfo(url=WEBAPP_URL))]])
        await bot.send_message(
            chat_id,
            f"📢 Посмотри короткую рекламу и получи <b>{AD_REWARD_BONUS} поиска на 5 букв</b> (раз в 6 часов).",
            parse_mode=ParseMode.HTML, reply_markup=kb)
        return
    if not ADS_TOKEN:
        await bot.send_message(chat_id, "Реклама временно недоступна.")
        return
    now = time.time()
    if now - AD_COOLDOWN.get(uid, 0) < 60:
        await bot.send_message(chat_id, "Реклама уже показана, попробуй через минуту.")
        return
    AD_COOLDOWN[uid] = now
    try:
        ad = await asyncio.to_thread(fetch_ad, uid)
    except Exception as e:
        logging.getLogger("radar").warning("adsgram request failed: %r", e)
        await bot.send_message(chat_id, "Сейчас рекламы нет, попробуй позже.")
        return
    text = ad.get("text_html")
    if not text:
        await bot.send_message(chat_id, "Сейчас рекламы нет, попробуй позже.")
        return
    rows = []
    if ad.get("click_url"):
        rows.append([InlineKeyboardButton(ad.get("button_name") or "Открыть", url=ad["click_url"])])
    if ad.get("reward_url"):
        rows.append([InlineKeyboardButton(ad.get("button_reward_name") or "Получить награду", url=ad["reward_url"])])
    rows.append([B(f"🎁 Получить {AD_REWARD_BONUS} поиска 5 букв", "adreward", style="primary")])
    AD_PENDING[uid] = time.time()
    kb = InlineKeyboardMarkup(rows)
    if ad.get("image_url"):
        await bot.send_photo(chat_id, ad["image_url"], caption=text, parse_mode=ParseMode.HTML,
                             reply_markup=kb, protect_content=True)
    else:
        await bot.send_message(chat_id, text, parse_mode=ParseMode.HTML,
                               reply_markup=kb, protect_content=True)


@bot.on_message(filters.command("ad") & filters.private)
async def cmd_ad(_, m):
    await send_ad(m.chat.id, m.from_user.id)


QUICK_KB = ReplyKeyboardMarkup([["🚀 Старт", "❓ Помощь"]], resize_keyboard=True, is_persistent=True)


HELP_TEXT = (
    "📖 <b>Как пользоваться Radar</b>\n\n"
    "🔍 <b>Поиск</b> — бот перебирает ники и показывает свободные.\n"
    "🔥 <b>5 и 6 букв</b> — короткие ники, они самые редкие.\n"
    "📜 <b>История</b> — прошлые поиски, нажми, чтобы повторить.\n"
    "🪤 <b>Ловушка</b> (премиум) — занятый ник, бот напишет, когда он освободится.\n"
    "🤝 <b>Рефералы</b> — приглашай друзей и получай поиски.\n"
    "💎 <b>Премиум</b> — поиск без лимита, 5 букв, ловушки.\n\n"
    "Команды: /menu — главное меню, /help — эта справка."
)


@bot.on_message(filters.command("help") & filters.private)
async def cmd_help(_, m):
    await send_screen(m.chat.id, HELP_TEXT, menu_kb(), "menu")


@bot.on_message(filters.command(["start", "menu"]) & filters.private)
async def cmd_start(_, m):
    uid = m.from_user.id
    waiting.pop(uid, None)
    # убираем старую нижнюю панель «Старт / Помощь», если она осталась в чате
    try:
        tmp = await m.reply("…", reply_markup=ReplyKeyboardRemove())
        await tmp.delete()
    except Exception:
        pass
    rec, is_new = ensure_user(uid)
    touch(uid)
    rec["name"] = (m.from_user.first_name or "")[:30]
    rec["username"] = m.from_user.username or ""
    # переход из Mini App: /start buy_ДНИ сразу открывает выбор способа оплаты
    deep = m.command[1] if len(m.command) > 1 else ""
    if deep.startswith("buy_") and deep[4:] in TARIFFS:
        key = deep[4:]
        await send_screen(m.chat.id,
                          f"💎 <b>Премиум на {TARIFFS[key][0]} дн.</b>\nВыберите способ оплаты:",
                          method_kb(key, uid), "premium")
        return
    extra = ""
    if is_new:
        extra = f"🎁 Тебе подарок: {FREE_TRIALS} бесплатных поиска на 5 букв!\n\n"
        payload = m.command[1] if len(m.command) > 1 else ""
        if payload.startswith("ref_") and payload[4:].isdigit():
            rid = int(payload[4:])
            ref = data["users"].get(str(rid))
            if ref is not None and rid != uid and ref.get("refs", 0) < REF_MAX:
                rec["ref_by"] = rid
                rec["bonus"] += REF_BONUS_FOR_NEW
                ref["refs"] = ref.get("refs", 0) + 1
                add_days(rid, REF_DAYS, "друг по ссылке", f"пришёл {uid}")
                save_data()
                extra = (f"🎁 Ты пришёл по приглашению: "
                         f"{FREE_TRIALS + REF_BONUS_FOR_NEW} бесплатных поисков на 5 букв!\n\n")
                try:
                    await bot.send_message(
                        rid, f"🎉 По твоей ссылке зашёл новый пользователь. "
                             f"Тебе +{REF_DAYS} дн. премиума!")
                except Exception:
                    pass
    pending.pop(uid, None)
    if not await is_subscribed(uid):
        await send_sub_prompt(m.chat.id, extra)
        return
    await send_screen(m.chat.id, menu_caption(extra), menu_kb(), "menu")


def acc_status() -> str:
    """Работает ли каждый аккаунт-проверяльщик или на паузе (и сколько ещё)."""
    now_s = time.time()
    parts = []
    for i, c in enumerate(checkers, 1):
        left = int(cooldown.get(id(c), 0) - now_s)
        if left <= 0:
            parts.append(f"#{i} работает")
        elif left >= 3600:
            parts.append(f"#{i} пауза ещё {left // 3600} ч {(left % 3600) // 60} мин")
        else:
            parts.append(f"#{i} пауза ещё {max(1, left // 60)} мин")
    return ", ".join(parts) or "нет аккаунтов"


@bot.on_message(filters.command("stats") & filters.private)
async def cmd_stats(_, m):
    if m.from_user.id not in ADMIN_IDS:
        return
    try:
        page = max(1, int(m.command[1])) if len(m.command) > 1 else 1
    except ValueError:
        page = 1
    now = time.time()
    prem = sum(1 for t in data["premium"].values() if t > now)
    refs = sum(u.get("refs", 0) for u in data["users"].values())
    def _active(days):
        return sum(1 for r in data["users"].values() if now - int(r.get("last", 0)) <= days * 86400)
    blocked_n = sum(1 for r in data["users"].values() if r.get("blocked"))
    head = (f"📊 Пользователей: {len(data['users'])}\n"
            f"🟢 Активных за 24 ч: {_active(1)}, за 7 дней: {_active(7)} (считается с момента обновления)\n"
            f"🚫 Заблокировали бота: {blocked_n}\n"
            f"💎 С активным премиумом: {prem}\n"
            f"🤝 Приглашений: {refs}\n"
            f"🌐 t.me: занято {web_stats['taken']}, похоже свободно {web_stats['free']}, "
            f"неизвестно {web_stats['unknown']}\n"
            f"🔑 Аккаунты: свободно {web_stats['api_free']}, занято {web_stats['api_taken']}, "
            f"ошибок {web_stats['api_error']}\n"
            f"📶 Трафик t.me сегодня: {traffic_text()}\n"
            f"🔍 Разбор страниц t.me: {web_health_text()}\n"
            f"🧪 Resolve-фильтр: отсеял занятых {web_stats.get('res_taken', 0)}, "
            f"не назначены {web_stats.get('res_free', 0)}\n"
            f"⚙️ Лимит проверок: {acc_limit_text()} (потолок {API_ACC_MAX} на аккаунт)\n"
            f"⏱ Статус аккаунтов: {acc_status()}\n"
            f"📦 Запас: " + (", ".join(f"{k} букв - {len(v)}" for k, v in stash.items()) or "пусто"))

    # список пользователей: ID, имя, 💎 у тех, у кого премиум
    per = 40
    items = sorted(data["users"].items(),
                   key=lambda kv: kv[1].get("joined", 0), reverse=True)
    chunk = items[(page - 1) * per: page * per]
    lines = []
    for i, (uid_s, r) in enumerate(chunk, (page - 1) * per + 1):
        name = html.escape(r.get("name") or "без имени")
        un = f" @{html.escape(r['username'])}" if r.get("username") else ""
        mark = " 💎" if is_premium(int(uid_s)) else ""
        lines.append(f"{i}. <code>{uid_s}</code> — {name}{un}{mark}")
    if lines:
        more = f"\n\nДальше: /stats {page + 1}" if page * per < len(items) else ""
        text = (head + f"\n\n👥 Пользователи (стр. {page}):\n"
                + "\n".join(lines) + more)
    else:
        text = head + "\n\nНа этой странице пользователей нет."
    await m.reply(text, parse_mode=ParseMode.HTML)


@bot.on_message(filters.command("webtest") & filters.private)
async def cmd_webtest(_, m):
    """Админ: показывает, что реально отвечает t.me с твоего хоста."""
    if m.from_user.id not in ADMIN_IDS:
        return
    global _web_session
    out = [f"Аккаунтов-проверяльщиков: {len(checkers)}"]
    if _web_session is None or _web_session.closed:
        _web_session = aiohttp.ClientSession(headers=FRAG_HEADERS)
    for nm in ("durov", "telegram", "zqxjkvwpzqx"):
        try:
            async with _web_session.get(f"https://t.me/{nm}",
                                        timeout=aiohttp.ClientTimeout(total=10)) as r:
                raw = await r.read()
                page = raw.decode("utf-8", "ignore")
                verdict = {True: "ЗАНЯТ", False: "похоже СВОБОДЕН", None: "НЕ ПОНЯТНО"}[parse_tme(page)]
                tt = _meta_title(page)
                mt = re.search(r"<title>([^<]*)</title>", page)
                out.append(f"{nm}: HTTP {r.status}, {len(raw)} байт → {verdict}\n"
                           f"  og:title: {html.escape(tt) if tt else 'нет'}\n"
                           f"  <title>: {html.escape(html.unescape(mt.group(1)).strip()[:50]) if mt else 'нет'}\n"
                           f"  tgme_page_title: {'есть' if 'tgme_page_title' in page else 'нет'}")
                if parse_tme(page) is None:
                    out.append("  начало страницы: " + html.escape(page[:260].replace("\n", " ")))
        except Exception as e:
            out.append(f"{nm}: ошибка {e!r}")
    out.append("Ожидаемо: durov и telegram - с именами, "
               "zqxjkvwpzqx - 'Telegram: Contact @...'")
    out.append(f"Сейчас бот читает первые {WEB_READ_BYTES} байт страницы (WEB_READ_BYTES). "
               "Если og:title заканчивается, например, на 1500, поставь 4096: "
               "трафика станет втрое меньше.")
    await m.reply("\n".join(out))


BACKUP_EVERY = int(os.environ.get("BACKUP_EVERY", "86400"))   # авто-бэкап, сек (0 = выключен)


async def send_backup(chat_id) -> int:
    """Отправляет data.json и support_map.json в чат. Возвращает число файлов."""
    stamp = time.strftime("%Y-%m-%d_%H-%M", time.gmtime())
    sent = 0
    for path in (DATA_FILE, SUP_MAP_FILE):
        if not os.path.exists(path):
            continue
        try:
            with open(path, "rb") as f:
                raw = f.read()
            buf = io.BytesIO(raw)
            buf.name = f"{os.path.splitext(os.path.basename(path))[0]}_{stamp}.json"
            await bot.send_document(chat_id, buf,
                                    caption=f"💾 Бэкап {stamp} UTC")
            sent += 1
        except Exception as e:
            print("backup error:", path, repr(e), flush=True)
    return sent


@bot.on_message(filters.command("backup") & filters.private)
async def cmd_backup(_, m):
    if m.from_user.id not in ADMIN_IDS:
        return
    n = await send_backup(m.chat.id)
    if not n:
        await m.reply("Файлов для бэкапа пока нет.")


async def backup_worker():
    """Раз в BACKUP_EVERY секунд шлёт бэкап всем админам."""
    if BACKUP_EVERY <= 0:
        return
    await asyncio.sleep(300)
    while True:
        for aid in ADMIN_IDS:
            if aid:
                try:
                    await send_backup(aid)
                except Exception as e:
                    print("backup worker error:", repr(e), flush=True)
        await asyncio.sleep(BACKUP_EVERY)


@bot.on_message(filters.command("give") & filters.private)
async def cmd_give(_, m):
    if m.from_user.id not in ADMIN_IDS:
        return
    try:
        _, u, d = m.text.split()
        add_days(int(u), int(d), "выдал админ", f"/give от {m.from_user.id}")
        await m.reply(f"✅ Премиум выдан: {u} на {d} дн.")
    except Exception:
        await m.reply("Формат: /give ID дни")


@bot.on_pre_checkout_query()
async def on_pre_checkout(_, q):
    # подтверждаем оплату; разные версии pyrogram принимают разные аргументы answer()
    attempts = (
        lambda: q.answer(True),
        lambda: q.answer(),
        lambda: q.answer(success=True),
    )
    for attempt in attempts:
        try:
            await attempt()
            return
        except TypeError:
            continue
    logging.getLogger("radar").error("pre_checkout: не удалось подтвердить оплату, проверь версию pyrogram")


@bot.on_message(filters.successful_payment)
async def on_stars_paid(_, m):
    sp = m.successful_payment
    payload = getattr(sp, "invoice_payload", "") or ""
    if payload.startswith("prem:"):
        key = payload.split(":")[1]
        if key in TARIFFS:
            days = TARIFFS[key][0]
            add_days(m.from_user.id, days, "покупка Stars",
                     f"{getattr(sp, 'total_amount', '')} {getattr(sp, 'currency', '')}".strip())
            await m.reply(f"✅ Оплата получена. Премиум активирован на {days} дн.")


# ---------------------------- ДОПОЛНИТЕЛЬНЫЕ ФУНКЦИИ ----------------------------
def week_key() -> str:
    return time.strftime("%G-%V", time.gmtime(time.time() + 3 * 3600))


def discount_for(uid) -> float:
    """Скидка на продление: за 3 дня до конца премиума и 3 дня после."""
    if not uid:
        return 0.0
    until = premium_until(uid)
    if not until:
        return 0.0
    now = time.time()
    if until - DISCOUNT_DAYS * 86400 <= now <= until + DISCOUNT_DAYS * 86400:
        return RENEW_DISCOUNT
    return 0.0


def price_for(uid, key: str):
    """(дней, звёзд, USDT-строка, скидка) с учётом скидки на продление."""
    days, stars, usdt = TARIFFS[key]
    disc = discount_for(uid)
    if disc:
        stars = max(1, int(stars * (1 - disc)))
        usdt = f"{float(usdt) * (1 - disc):.2f}".rstrip("0").rstrip(".")
    return days, stars, usdt, disc


def claim_daily(uid: int):
    rec, _ = ensure_user(uid)
    if rec.get("daily") == today_key():
        return None
    rec["daily"] = today_key()
    r = random.random()
    if r < 0.05:
        add_days(uid, 1, "бонус дня")
        reward = "🎉 +1 день премиума!"
    elif r < 0.30:
        rec["bonus"] = int(rec.get("bonus", 0)) + 3
        reward = "+3 бонус-поиска на 5 букв"
    else:
        rec["bonus"] = int(rec.get("bonus", 0)) + 1
        reward = "+1 бонус-поиск на 5 букв"
    save_data()
    return reward


def period_refs(rec) -> int:
    return int(rec.get("refs", 0)) - int(rec.get("refs_base", 0))


def top_list(n=10):
    items = [(period_refs(r), uid_s, r) for uid_s, r in data["users"].items()
             if period_refs(r) > 0]
    items.sort(key=lambda x: -x[0])
    return items[:n]


async def do_award():
    prizes = [7, 3, 1]
    winners = []
    for (cnt, uid_s, rec), days in zip(top_list(3), prizes):
        add_days(int(uid_s), days, "топ приглашающих")
        winners.append((uid_s, cnt, days))
        try:
            await bot.send_message(
                int(uid_s), f"🏆 Ты в топе приглашающих недели! Тебе +{days} дн. премиума.")
        except Exception:
            pass
    for rec in data["users"].values():
        rec["refs_base"] = int(rec.get("refs", 0))
    save_data()
    return winners


def fav_of(uid: int) -> list:
    return data["favs"].setdefault(str(uid), [])


def hist_items(uid) -> list:
    return data.get("hist", {}).get(str(uid), [])


def hist_add(uid, key):
    h = data.setdefault("hist", {}).setdefault(str(uid), [])
    item = list(key)
    if h and h[0].get("k") == item:
        return
    h.insert(0, {"k": item, "ts": int(time.time())})
    del h[10:]
    save_data()


def hist_label(k) -> str:
    t = k[0]
    if t == "len":
        return f"{k[1]} букв"
    if t == "pat":
        return f"шаблон {k[1]}"
    if t == "rng":
        return f"диапазон {k[1]}-{k[2]}"
    return str(t)


async def show_hist(msg, uid: int):
    h = hist_items(uid)
    if not h:
        await show(msg, "📜 <b>История пуста</b>\nЗдесь появятся поиски, которые ты запускал.",
                   back_kb("search"), "search")
        return
    lines = [f"{i + 1}. {html.escape(hist_label(x['k']))} · "
             f"{time.strftime('%d.%m %H:%M', time.localtime(x['ts']))}" for i, x in enumerate(h)]
    text = "📜 <b>История поисков</b>\nНажми, чтобы запустить снова:\n\n" + "\n".join(lines)
    rows = [[B(f"🔍 {i + 1}. {hist_label(x['k'])}", f"rep_{i}")] for i, x in enumerate(h[:8])]
    rows.append([B("🗑 Очистить", "histclr"), B("↩️ Назад", "search")])
    await show(msg, text, InlineKeyboardMarkup(rows), "search")


def my_traps(uid: int) -> list:
    return [t for t in data["traps"] if t["uid"] == uid]


async def show_traps(msg, uid: int):
    mine = my_traps(uid)
    lines = "\n".join(f"• <code>@{t['nick']}</code>" for t in mine) or "Пока пусто."
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("➕ Добавить ник", callback_data="trapadd")],
        [InlineKeyboardButton("🗑 Очистить все", callback_data="trapclr")],
        [InlineKeyboardButton("↩️ Назад", callback_data="search")]])
    return await show(
        msg,
        "🪤 <b>ЛОВУШКА</b>\n──────────────────\n"
        f"Бот проверяет занятые ники примерно раз в {max(1, TRAP_EVERY // 60)} мин "
        f"и пишет, когда ник освободится (до {TRAP_MAX} ников, 30 дней).\n\n"
        f"Твои ловушки:\n{lines}", kb, "search")


async def show_favs(msg, uid: int, statuses=None):
    favs = fav_of(uid)
    if not favs:
        lines = "Пока пусто. Нажми «⭐ В избранное» под найденным ником."
    else:
        icons = {"free": "✅", "taken": "❌", "fragment": "🏷", "invalid": "⚠️", "error": "❓"}
        lines = "\n".join(
            f"{(icons.get(statuses.get(n), '') + ' ') if statuses else '• '}<code>@{n}</code>"
            for n in favs)
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton("🔄 Проверить статусы", callback_data="favk")],
        [InlineKeyboardButton("🗑 Очистить", callback_data="favc")],
        [InlineKeyboardButton("↩️ Назад", callback_data="menu")]])
    return await show(msg, "⭐ <b>ИЗБРАННОЕ</b>\n──────────────────\n" + lines, kb, "search")


async def show_battle(msg, uid: int):
    pool = data["pool"]
    if len(pool) < 2:
        return await show(
            msg, "⚔️ <b>БИТВА ЮЗЕРНЕЙМОВ</b>\n\nПока мало ников для битвы. "
                 "Пользуйся поиском и нажимай «Пропустить», такие ники попадают сюда.",
            back_kb("menu"), "search")
    a, b = random.sample(pool, 2)
    battle_pair[uid] = (a, b)
    kb = InlineKeyboardMarkup([
        [InlineKeyboardButton(f"@{a}", callback_data="bv0"),
         InlineKeyboardButton(f"@{b}", callback_data="bv1")],
        [InlineKeyboardButton("↩️ Назад", callback_data="menu")]])
    return await show(
        msg, "⚔️ <b>БИТВА ЮЗЕРНЕЙМОВ</b>\n──────────────────\n"
             "Какой ник лучше?\n\n"
             f"1️⃣ <code>@{a}</code>\n2️⃣ <code>@{b}</code>\n\n"
             "<i>Это ники, которые другие пропустили, возможно, их уже заняли.</i>",
        kb, "search")


async def _handle_extra(q, msg, chat_id, uid, d) -> bool:
    global bc_task
    if d in ("bc_yes", "bc_no", "bc_stop"):
        if uid not in ADMIN_IDS:
            return True
        if d == "bc_no":
            bc_pending.pop(uid, None)
            await msg.edit_text("Рассылка отменена.")
        elif d == "bc_stop":
            if bc_task is not None and not bc_task.done():
                bc_task.cancel()
        else:
            job = bc_pending.pop(uid, None)
            if not job:
                await msg.edit_text("Нечего отправлять, начните заново командой /send.")
            elif bc_task is not None and not bc_task.done():
                await msg.edit_text("Рассылка уже идёт.")
            else:
                targets = bc_audience(job["aud"])
                await msg.edit_text(f"📤 Отправка началась: {len(targets)} чел....")
                bc_task = asyncio.create_task(bc_run(msg, job["spec"], targets))
        return True
    if d == "more":
        await show(msg, "✨ <b>ДОПОЛНИТЕЛЬНО</b>\n──────────────────\n\n"
                        "Бонусы, промокоды, избранное и игры.", more_kb(), "menu")
        return True

    if d == "rate":
        left = rate_left(uid)
        txt = "безлимит 💎" if left is None else f"{left} из {RATE_DAILY}"
        await show(msg, "💸 <b>ОЦЕНКА</b>\n\nЧто оцениваем?\n\n"
                        f"🔍 Осталось оценок: <b>{txt}</b>", rate_kb(), "rate")
        return True

    if d == "filter":
        if not is_premium(uid):
            await show(msg, "🎛 <b>ФИЛЬТР</b>\n──────────────────\n\n"
                            "Умный подбор, по теме и история доступны всем.\n"
                            "🔒 Шаблон, диапазон и ловушка - в Премиуме.",
                       filter_kb(uid), "search")
        else:
            await show(msg, "🎛 <b>ФИЛЬТР</b>\n──────────────────\n\nВыберите режим:",
                       filter_kb(uid), "search")
        return True

    if d == "mass":
        await launch(q, msg, uid, ("mass",))
        return True

    if d == "ai":
        waiting[uid] = "ai"
        pending[uid] = await show(msg, PROMPTS["ai"], back_kb("search"), "ai")
        return True

    if d.startswith("tgchk_"):
        nick = d[6:]
        if time.time() - tg_last.get(uid, 0) < 4:
            await ack(q, "Подожди пару секунд")
            return True
        tg_last[uid] = time.time()
        res = await check_status(nick)
        txt = {"free": f"✅ @{nick} свободен",
               "taken": f"❌ @{nick} уже занят",
               "fragment": f"🏷 @{nick} выставлен на Fragment",
               "invalid": "⚠️ Неверный ник"}.get(res, "❓ Не удалось проверить, попробуй позже")
        if res == "taken":
            await send_screen(chat_id, f"❌ <b>@{nick}</b> занят.\nНапомнить, когда освободится?",
                              InlineKeyboardMarkup([[B("🔔 Напомнить", f"trapq_{nick}", style="primary")],
                                                    [B("↩️ Назад", "search")]]), "search")
        else:
            await ack(q, txt, True)
        return True

    if d == "ad":
        await send_ad(chat_id, uid)
        return True

    if d == "adreward":
        now = time.time()
        shown = AD_PENDING.get(uid, 0)
        if now - shown > 900:
            await ack(q, "Сначала посмотри рекламу: нажми «📢 Реклама».", True)
        elif now - AD_CLAIM_AT.get(uid, 0) < AD_CLAIM_COOLDOWN:
            await ack(q, "Награда за рекламу уже получена, попробуй позже.", True)
        else:
            rec, _ = ensure_user(uid)
            rec["bonus"] = rec.get("bonus", 0) + AD_REWARD_BONUS
            save_data()
            AD_PENDING.pop(uid, None)
            AD_CLAIM_AT[uid] = now
            await ack(q, f"🎁 +{AD_REWARD_BONUS} поиска 5 букв начислено!", True)
        return True

    if d.startswith("trapq_"):
        nick = d[6:]
        if not is_premium(uid):
            await show(msg, "🔒 <b>Ловушка</b> доступна в Премиуме.", lock_kb(), "premium")
            return True
        if any(t["uid"] == uid and t["nick"] == nick for t in data["traps"]):
            await ack(q, "Этот ник уже в ловушке", True)
        elif len(my_traps(uid)) >= TRAP_MAX:
            await ack(q, f"В ловушке максимум {TRAP_MAX} ников", True)
        else:
            data["traps"].append({"uid": uid, "nick": nick, "ts": int(time.time())})
            save_data()
            await ack(q, "🔔 Напомню, когда ник освободится", True)
        return True

    if d.startswith("favall_"):
        favs = fav_of(uid)
        added = 0
        for n in [x for x in d[7:].split("_") if x]:
            if n not in favs and len(favs) < FAV_MAX:
                favs.append(n)
                added += 1
        if added:
            save_data()
        await ack(q, f"⭐ Добавлено в избранное: {added}")
        return True

    if d == "daily":
        res = claim_daily(uid)
        if res is None:
            cap = "🎁 <b>БОНУС ДНЯ</b>\n\nСегодня бонус уже забран. Приходи завтра!"
        else:
            cap = (f"🎁 <b>БОНУС ДНЯ</b>\n\nТебе выпало: <b>{res}</b>\n\n"
                   "Приходи завтра за новым.")
        cap += ("\n\n📢 <b>Посмотри рекламу</b> и получи ещё "
                f"{AD_REWARD_BONUS} поиска на 5 букв (раз в 6 часов).")
        ad_kb = InlineKeyboardMarkup([
            [B("📢 Посмотреть рекламу", "ad", style="primary")],
            [B("↩️ Назад", "menu")],
        ])
        await show(msg, cap, ad_kb, "profile")
        return True

    if d == "trap":
        if not is_premium(uid):
            await show(msg, "🔒 <b>Ловушка</b> доступна в Премиуме.\n\n"
                            "Бот следит за занятым ником и пишет, когда он освободится.",
                       lock_kb(), "premium")
        else:
            await show_traps(msg, uid)
        return True

    if d == "trapadd":
        if not is_premium(uid):
            await show(msg, "🔒 <b>Ловушка</b> доступна в Премиуме.", lock_kb(), "premium")
            return True
        waiting[uid] = "trap"
        pending[uid] = await show(msg, PROMPTS["trap"], back_kb("trap"), "search")
        return True

    if d == "trapclr":
        data["traps"] = [t for t in data["traps"] if t["uid"] != uid]
        save_data()
        await show_traps(msg, uid)
        return True

    if d == "promo":
        waiting[uid] = "promo"
        pending[uid] = await show(msg, PROMPTS["promo"], back_kb("menu"), "profile")
        return True

    if d == "fav":
        await show_favs(msg, uid)
        return True

    if d.startswith("fav_"):
        nick = d[4:]
        favs = fav_of(uid)
        if nick in favs:
            await ack(q, "Уже в избранном")
        elif len(favs) >= FAV_MAX:
            await ack(q, f"В избранном максимум {FAV_MAX} ников", True)
        else:
            favs.append(nick)
            save_data()
            await ack(q, "⭐ Добавлено в избранное")
        return True

    if d == "favc":
        data["favs"][str(uid)] = []
        save_data()
        await show_favs(msg, uid)
        return True

    if d == "favk":
        favs = fav_of(uid)[:10]
        statuses = {}
        msg = await show(msg, "🔎 <b>Проверяю избранное...</b>", None, "search")
        for n in favs:
            statuses[n] = await check_status(n)
            await asyncio.sleep(PAUSE)
        await show_favs(msg, uid, statuses)
        return True

    if d.startswith("skip_"):
        nick = d[5:]
        pool = data["pool"]
        if nick not in pool:
            pool.append(nick)
            del pool[:-100]
            save_data()
        await launch(q, msg, uid, last.get(uid, ("len", 6)))
        return True

    if d == "battle":
        await show_battle(msg, uid)
        return True

    if d in ("bv0", "bv1"):
        pair = battle_pair.get(uid)
        if not pair:
            await show_battle(msg, uid)
            return True
        i = int(d[2])
        a, b = pair
        votes = data["votes"]
        votes[pair[i]] = votes.get(pair[i], 0) + 1
        save_data()
        va, vb = votes.get(a, 0), votes.get(b, 0)
        total = max(1, va + vb)
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("⚔️ Следующая битва", callback_data="battle")],
            [InlineKeyboardButton("↩️ Назад", callback_data="menu")]])
        await show(
            msg, "⚔️ <b>РЕЗУЛЬТАТ</b>\n──────────────────\n"
                 f"Ты выбрал <code>@{pair[i]}</code>\n\n"
                 f"<code>@{a}</code> — {round(100 * va / total)}%\n"
                 f"<code>@{b}</code> — {round(100 * vb / total)}%", kb, "search")
        return True

    if d == "top":
        top = top_list(10)
        lines = []
        for i, (cnt, uid_s, rec) in enumerate(top, 1):
            name = html.escape(rec.get("name") or "Без имени")
            lines.append(f"{i}. {name} — {cnt}")
        mine = period_refs(ensure_user(uid)[0])
        cap = ("🏆 <b>ТОП ПРИГЛАШАЮЩИХ</b> (неделя)\n──────────────────\n"
               + ("\n".join(lines) or "Пока никого. Стань первым!")
               + f"\n\nТвои приглашения за неделю: <b>{mine}</b>\n"
                 "Призы по итогам недели: 1 место +7 дн., 2 место +3 дн., "
                 "3 место +1 дн. премиума.")
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("🤝 Моя ссылка", callback_data="bon")],
            [InlineKeyboardButton("↩️ Назад", callback_data="menu")]])
        await show(msg, cap, kb, "refs")
        return True

    return False


@bot.on_message(filters.command("promo") & filters.private)
async def cmd_promo(_, m):
    if m.from_user.id not in ADMIN_IDS:
        return
    args = m.command[1:]
    if len(args) == 3 and args[1].isdigit() and args[2].isdigit():
        code = args[0].upper()
        data["promo"][code] = {"days": int(args[1]), "max": int(args[2]),
                               "used": 0, "users": []}
        save_data()
        await m.reply(f"✅ Промокод {code}: +{args[1]} дн., максимум {args[2]} активаций")
    else:
        lines = "\n".join(f"{c}: +{p['days']} дн., {p['used']}/{p['max']}"
                          for c, p in data["promo"].items())
        await m.reply("Создать: /promo КОД ДНИ МАКС\nНапример: /promo TIKTOK7 7 100\n\n"
                      + (lines or "Кодов пока нет."))


@bot.on_message(filters.command("users") & filters.private)
async def cmd_users(_, m):
    if m.from_user.id not in ADMIN_IDS:
        return
    try:
        page = max(1, int(m.command[1])) if len(m.command) > 1 else 1
    except ValueError:
        page = 1
    per = 30
    items = sorted(data["users"].items(),
                   key=lambda kv: kv[1].get("joined", 0), reverse=True)
    chunk = items[(page - 1) * per: page * per]
    if not chunk:
        await m.reply("На этой странице пользователей нет.")
        return
    now = time.time()
    buyers = {e["uid"] for e in data.get("plog", [])
              if str(e.get("src", "")).startswith("покупка")}
    lines = []
    for i, (uid_s, r) in enumerate(chunk, (page - 1) * per + 1):
        name = html.escape(r.get("name") or "без имени")
        un = f" @{html.escape(r['username'])}" if r.get("username") else ""
        prem = (" 💎" if premium_until(int(uid_s)) > now else "") + \
               (" 💰" if int(uid_s) in buyers else "")
        lines.append(f"{i}. {name}{un} — <code>{uid_s}</code>{prem}")
    more = f"\n\nДальше: /users {page + 1}" if page * per < len(items) else ""
    await m.reply(f"👥 Пользователей: {len(items)} (стр. {page}), покупали: {len(buyers)}\n"
                  "💎 премиум сейчас · 💰 покупал (по журналу)\n\n"
                  + "\n".join(lines) + more, parse_mode=ParseMode.HTML)


def _fmt_ts(ts: float) -> str:
    return time.strftime("%d.%m %H:%M", time.gmtime(ts + 3 * 3600))   # по Москве


def _who_name(uid: int) -> str:
    r = data["users"].get(str(uid), {})
    name = html.escape(r.get("name") or "без имени")
    un = f" @{html.escape(r['username'])}" if r.get("username") else ""
    return f"{name}{un}"


@bot.on_message(filters.command("who") & filters.private)
async def cmd_who(_, m):
    """/who ID — откуда у человека премиум; /who без ID — последние выдачи."""
    if m.from_user.id not in ADMIN_IDS:
        return
    log = data.get("plog", [])
    args = m.command[1:]
    if not args:
        recent = log[-15:][::-1]
        if not recent:
            await m.reply("Журнал пока пуст. Записи появятся при новых выдачах премиума.")
            return
        lines = [f"{_fmt_ts(e['ts'])} — <code>{e['uid']}</code> {_who_name(e['uid'])}: "
                 f"+{e['days']} дн. — {html.escape(e['src'])}"
                 + (f" ({html.escape(str(e['note']))})" if e.get("note") else "")
                 for e in recent]
        await m.reply("🧾 <b>Последние выдачи премиума</b>\n\n" + "\n".join(lines),
                      parse_mode=ParseMode.HTML)
        return
    if not args[0].lstrip("-").isdigit():
        await m.reply("Формат: /who ID  (например /who 8412730946)")
        return
    uid = int(args[0])
    until = premium_until(uid)
    now = time.time()
    if uid in ADMIN_IDS:
        status = "админ, премиум навсегда"
    elif until > now:
        status = f"до {_fmt_ts(until)} (осталось {(until - now) / 86400:.1f} дн.)"
    else:
        status = "сейчас нет"
    mine = [e for e in log if e["uid"] == uid]
    bought = sum(e["days"] for e in mine if e["src"].startswith("покупка"))
    free = sum(e["days"] for e in mine if not e["src"].startswith("покупка"))
    lines = [f"{_fmt_ts(e['ts'])} — +{e['days']} дн. — {html.escape(e['src'])}"
             + (f" ({html.escape(str(e['note']))})" if e.get("note") else "")
             for e in mine[-15:][::-1]]
    text = (f"👤 <code>{uid}</code> {_who_name(uid)}\n💎 Премиум: {status}\n"
            f"Куплено дней: <b>{bought}</b>, получено бесплатно: <b>{free}</b>\n\n")
    text += ("<b>История выдачи:</b>\n" + "\n".join(lines)) if lines else (
        "Записей нет: премиум мог быть выдан до того, как появился журнал.")
    await m.reply(text, parse_mode=ParseMode.HTML)


# ---------------------------- РАССЫЛКА ----------------------------
# /send текст            , отправить всем
# /send premium текст    , только с активным премиумом (free , только без премиума)
# /send  (ответом на любое сообщение: фото, видео, текст с форматированием)
BC_AUD = {"all": "всем", "premium": "только с премиумом", "free": "только без премиума"}
BC_BLOCKED_IDS = {"USER_IS_BLOCKED", "INPUT_USER_DEACTIVATED", "USER_DEACTIVATED",
                  "PEER_ID_INVALID", "CHAT_WRITE_FORBIDDEN"}
bc_pending = {}      # админ -> что собираемся отправить
bc_task = None       # текущая рассылка


def bc_audience(aud: str):
    now = time.time()
    out = []
    for uid_s, r in data["users"].items():
        if r.get("blocked"):
            continue
        uid = int(uid_s)
        prem = premium_until(uid) > now
        if aud == "premium" and not prem:
            continue
        if aud == "free" and prem:
            continue
        out.append(uid)
    return out


async def _bc_send_one(uid: int, spec: dict):
    for _try in range(3):
        try:
            if spec["kind"] == "copy":
                await bot.copy_message(uid, spec["chat_id"], spec["msg_id"])
            else:
                await bot.send_message(uid, spec["text"], parse_mode=ParseMode.DISABLED)
            return "ok"
        except FloodWait as e:
            await asyncio.sleep(e.value + 1)
        except RPCError as e:
            if e.ID in BC_BLOCKED_IDS:
                return "blocked"
            print("broadcast error:", uid, e.ID, flush=True)
            return "fail"
        except Exception as e:
            print("broadcast error:", uid, repr(e), flush=True)
            return "fail"
    return "fail"


async def bc_run(status, spec: dict, targets: list):
    sent = failed = blocked = 0
    total = len(targets)
    stop_kb = InlineKeyboardMarkup(
        [[InlineKeyboardButton("⏹ Остановить", callback_data="bc_stop")]])
    cancelled = False
    try:
        for i, uid in enumerate(targets, 1):
            res = await _bc_send_one(uid, spec)
            if res == "ok":
                sent += 1
            elif res == "blocked":
                blocked += 1
                if str(uid) in data["users"]:
                    data["users"][str(uid)]["blocked"] = True
            else:
                failed += 1
            await asyncio.sleep(0.07)          # около 14 сообщений в секунду, с запасом по лимитам
            if i % 25 == 0:
                try:
                    await status.edit_text(f"📤 Отправлено {i}/{total}...", reply_markup=stop_kb)
                except Exception:
                    pass
    except asyncio.CancelledError:
        cancelled = True
    save_data()
    head = "⏹ Рассылка остановлена" if cancelled else "✅ Рассылка завершена"
    try:
        await status.edit_text(
            f"{head}\n\nДоставлено: {sent}\nБот заблокирован или аккаунт удалён: {blocked}\n"
            f"Не удалось: {failed}")
    except Exception:
        pass


@bot.on_message(filters.command(["send", "broadcast"]) & filters.private)
async def cmd_send(_, m):
    if m.from_user.id not in ADMIN_IDS:
        return
    if bc_task is not None and not bc_task.done():
        await m.reply("Рассылка уже идёт. Дождитесь конца или нажмите «Остановить».")
        return
    rest = m.text.partition(" ")[2].strip()
    aud = "all"
    first, _sep, tail = rest.partition(" ")
    if first.lower() in BC_AUD:
        aud = first.lower()
        rest = tail.strip()
    if m.reply_to_message:
        spec = {"kind": "copy", "chat_id": m.chat.id, "msg_id": m.reply_to_message.id}
    elif rest:
        spec = {"kind": "text", "text": rest}
        await m.reply("Предпросмотр:\n\n" + rest, parse_mode=ParseMode.DISABLED)
    else:
        await m.reply(
            "📤 <b>Рассылка</b>\n\n"
            "• <code>/send текст</code> — всем\n"
            "• <code>/send premium текст</code> — только с премиумом\n"
            "• <code>/send free текст</code> — только без премиума\n"
            "• Или ответьте командой <code>/send</code> на любое сообщение (фото, видео, "
            "текст с форматированием), и оно уйдёт как есть.\n\n"
            "Перед отправкой бот спросит подтверждение.", parse_mode=ParseMode.HTML)
        return
    n = len(bc_audience(aud))
    bc_pending[m.from_user.id] = {"spec": spec, "aud": aud}
    kb = InlineKeyboardMarkup([[
        InlineKeyboardButton(f"✅ Отправить ({n})", callback_data="bc_yes"),
        InlineKeyboardButton("❌ Отмена", callback_data="bc_no")]])
    await m.reply(f"📤 Отправить это сообщение: {BC_AUD[aud]}, {n} чел.?", reply_markup=kb)


@bot.on_message(filters.command("award") & filters.private)
async def cmd_award(_, m):
    if m.from_user.id not in ADMIN_IDS:
        return
    winners = await do_award()
    await m.reply("🏆 Призы выданы: " + (", ".join(
        f"{w[0]} (+{w[2]} дн.)" for w in winners) or "в топе никого нет"))


async def trap_worker():
    await asyncio.sleep(40)
    print("Ловушка включена", flush=True)
    while True:
        try:
            now = time.time()
            data["traps"] = [t for t in data["traps"] if now - t.get("ts", now) < 30 * 86400]
            uniq = list(dict.fromkeys(t["nick"] for t in data["traps"]))
            if uniq and checkers and not tasks and not all_cooling():
                start = int(data.get("trap_ptr", 0)) % len(uniq)
                batch = (uniq[start:] + uniq[:start])[:TRAP_BATCH]
                data["trap_ptr"] = start + len(batch)
                for nick in batch:
                    res = await check_status(nick)
                    await asyncio.sleep(0.5)
                    if res != "free":
                        continue
                    hit = [t for t in data["traps"] if t["nick"] == nick]
                    data["traps"] = [t for t in data["traps"] if t["nick"] != nick]
                    save_data()
                    for t in hit:
                        if not is_premium(t["uid"]):
                            continue
                        try:
                            await bot.send_message(
                                t["uid"],
                                f"🔔 <b>Ловушка сработала!</b>\nНик <code>@{nick}</code> освободился. "
                                "Успей занять: Настройки → Имя пользователя.",
                                parse_mode=ParseMode.HTML)
                        except Exception:
                            pass
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print("trap error:", repr(e), flush=True)
        await asyncio.sleep(TRAP_EVERY)


async def expiry_worker():
    await asyncio.sleep(60)
    while True:
        try:
            now = time.time()
            notified = data.setdefault("notified", {})
            for uid_s, until in list(data["premium"].items()):
                if now < until <= now + 86400 and notified.get(uid_s) != until:
                    notified[uid_s] = until
                    save_data()
                    try:
                        await bot.send_message(
                            int(uid_s),
                            "⏳ <b>Твой премиум заканчивается меньше чем через сутки.</b>\n"
                            f"Продли со скидкой {int(RENEW_DISCOUNT * 100)}%: "
                            "она действует 3 дня до конца и 3 дня после.",
                            parse_mode=ParseMode.HTML,
                            reply_markup=InlineKeyboardMarkup([[
                                InlineKeyboardButton("💎 Продлить со скидкой", callback_data="tar")]]))
                    except Exception:
                        pass
            wk = week_key()
            if data.get("week") != wk:
                if data.get("week"):
                    await do_award()
                data["week"] = wk
                save_data()
        except asyncio.CancelledError:
            raise
        except Exception as e:
            print("expiry error:", repr(e), flush=True)
        await asyncio.sleep(3600)


@bot.on_callback_query()
async def on_cb(_, q):
    uid = q.from_user.id
    msg = q.message
    chat_id = msg.chat.id
    d = q.data
    ensure_user(uid)
    touch(uid)
    try:
        await _handle_cb(q, msg, chat_id, uid, d)
    except Exception as e:
        logging.getLogger("radar").error("callback error %s: %r", d, e)
    finally:
        await ack(q)


async def _handle_cb(q, msg, chat_id, uid, d):
    if d == "sub_check":
        if await is_subscribed(uid, force=True):
            try:
                await msg.delete()
            except Exception:
                pass
            await send_screen(chat_id, menu_caption(), menu_kb(), "menu")
        else:
            await ack(q, "Ты ещё не подписан на канал", True)
        return
    if not await is_subscribed(uid):
        await ack(q, "Сначала подпишись на канал", True)
        await send_sub_prompt(chat_id)
        return
    if d == "vitr" or d.startswith("vitr_c:"):
        await handle_vitr(q, msg, chat_id, uid, d)
        return
    if d == "thm":
        await show(msg, THEMES_TEXT, themes_kb(), "theme")
        return
    if d.startswith("thm_") and d[4:] in THEMES:
        await launch(q, msg, uid, ("theme", d[4:]))
        return
    if await _handle_extra(q, msg, chat_id, uid, d):
        return
    if d == "menu":
        waiting.pop(uid, None)
        pending.pop(uid, None)
        await show(msg, menu_caption(), menu_kb(), "menu")

    if d == "help":
        await show(msg, HELP_TEXT, InlineKeyboardMarkup([[B("↩️ Назад", "menu")]]), "menu")

    elif d == "search":
        waiting.pop(uid, None)
        pending.pop(uid, None)
        await show(msg, search_caption(uid), search_kb(), "search")

    elif d in ("s5", "s6"):
        await launch(q, msg, uid, ("len", 5 if d == "s5" else 6))

    elif d == "hist":
        await show_hist(msg, uid)

    elif d == "histclr":
        data.setdefault("hist", {})[str(uid)] = []
        save_data()
        await show_hist(msg, uid)

    elif d.startswith("rep_") and d[4:].isdigit():
        h = hist_items(uid)
        n = int(d[4:])
        if n < len(h):
            await launch(q, msg, uid, tuple(h[n]["k"]))

    elif d == "again":
        await launch(q, msg, uid, last.get(uid, ("len", 6)))

    elif d == "stop":
        t = tasks.get(uid)
        if t:
            t.cancel()

    elif d in ("pat", "rng", "chk", "sup"):
        if d in ("pat", "rng") and not is_premium(uid):
            await show(msg, "🔒 <b>Фильтр</b> доступен в Премиуме.", lock_kb(), "premium")
            return
        mode = "support" if d == "sup" else d
        waiting[uid] = mode
        new = await show(msg, PROMPTS[mode], back_kb(PROMPT_BACK[mode]), "search")
        pending[uid] = new

    elif d.startswith("cp_"):
        nick = d[3:]
        tmp = await bot.send_message(
            chat_id, f"Нажми на ник, чтобы скопировать: <code>@{nick}</code>",
            parse_mode=ParseMode.HTML)
        asyncio.create_task(delete_later(tmp, 30))

    elif d == "bon":
        rec, _ = ensure_user(uid)
        link = f"https://t.me/{BOT_USERNAME}?start=ref_{uid}" if BOT_USERNAME else ""
        cap = ("🤝 <b>РЕФЕРАЛЫ И БОНУСЫ</b>\n──────────────────\n"
               f"Бонус-поисков на 5 букв: <b>{int(rec.get('bonus', 0))}</b>\n"
               f"Приглашено друзей: <b>{int(rec.get('refs', 0))}</b>\n\n"
               f"За каждого друга: тебе +{REF_DAYS} дн. премиума, "
               f"другу +{REF_BONUS_FOR_NEW} бонус-поиска на 5 букв.\n")
        rows = []
        if link:
            cap += f"\nТвоя ссылка:\n<code>{link}</code>"
            share = ("https://t.me/share/url?url=" + quote(link) + "&text="
                     + quote("Бот ищет свободные юзернеймы Telegram, попробуй"))
            rows.append([InlineKeyboardButton("📤 Поделиться ссылкой", url=share)])
        rows.append([InlineKeyboardButton("↩️ Назад", callback_data="menu")])
        await show(msg, cap, InlineKeyboardMarkup(rows), "refs")

    elif d == "prof":
        s = stats.get(uid, {"checked": 0, "found": 0})
        cap = ("👤 <b>ПРОФИЛЬ</b>\n──────────────────\n"
               f"ID: <code>{uid}</code>\nТариф: {premium_text(uid)}\n"
               f"Попыток сегодня: {left_text(uid)}\n"
               f"Бонус-поисков (5 букв): {bonus_left(uid)}\n"
               f"Проверено: {s['checked']}\nНайдено: {s['found']}")
        await show(msg, cap, back_kb("menu"), "profile")

    elif d == "tar":
        cap = ("💎 <b>ПРЕМИУМ</b>\n──────────────────\n"
               "• Поиск от 5 букв\n"
               f"• Поиски без лимита (бесплатно — {FREE_DAILY} в день)\n"
               "• Шаблон и диапазон от 5 букв\n"
               "• 🪤 Ловушка: бот сообщит, когда ник освободится\n"
               + (f"\n🔥 <b>Скидка на продление {int(discount_for(uid) * 100)}%</b>\n"
                  if discount_for(uid) else "")
               + "\nВыберите срок:")
        await show(msg, cap, tariff_kb(uid), "premium")

    elif d.startswith("t_"):
        key = d[2:]
        if key in TARIFFS:
            days = TARIFFS[key][0]
            await show(msg, f"💎 <b>Премиум на {days} дн.</b>\nВыберите способ оплаты:",
                       method_kb(key, uid), "premium")

    elif d.startswith("ps_"):          # оплата Stars
        key = d[3:]
        if key not in TARIFFS:
            return
        days, stars, _u, _disc = price_for(uid, key)
        try:
            await bot.send_invoice(
                chat_id=chat_id,
                title=f"Премиум {days} дн.",
                description="Поиск ников от 5 букв без лимита",
                payload=f"prem:{key}",
                currency="XTR",
                prices=[LabeledPrice(label=f"{days} дней", amount=stars)],
            )
        except Exception as e:
            print("invoice error:", repr(e))
            await bot.send_message(
                chat_id, "Не удалось создать счёт в Stars. Попробуй USDT.")

    elif d.startswith("pc_"):          # оплата USDT через CryptoBot
        key = d[3:]
        if key not in TARIFFS:
            return
        days, _s, usdt, _disc = price_for(uid, key)
        try:
            inv = await crypto_create(usdt, f"Премиум {days} дн.", f"{uid}:{key}")
        except Exception as e:
            print("crypto error:", repr(e))
            await bot.send_message(
                chat_id, "Не удалось создать счёт в USDT. Попробуй позже.")
            return
        inv_id = inv["invoice_id"]
        url = inv.get("bot_invoice_url") or inv.get("pay_url")
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("💲 Оплатить", url=url)],
            [InlineKeyboardButton("🔄 Проверить оплату",
                                  callback_data=f"ck_{inv_id}")],
        ])
        await bot.send_message(
            chat_id,
            f"Счёт на {usdt} USDT (Премиум {days} дн.).\n"
            "Оплати по кнопке, премиум включится сам. Счёт действует 30 минут.",
            reply_markup=kb)
        asyncio.create_task(watch_invoice(inv_id))

    elif d.startswith("ck_"):          # ручная проверка оплаты
        try:
            item = await crypto_get(d[3:])
        except Exception as e:
            print("check invoice error:", repr(e))
            await bot.send_message(chat_id, "Не удалось проверить оплату.")
            return
        if item and item.get("status") == "paid":
            r = settle_invoice(item)
            if r:
                await bot.send_message(
                    chat_id, f"✅ Оплата получена. Премиум активирован на {r[1]} дн.")
            else:
                await bot.send_message(chat_id, "✅ Этот счёт уже активирован.")
        elif item and item.get("status") == "expired":
            await bot.send_message(chat_id, "⌛ Счёт истёк. Создай новый.")
        else:
            await bot.send_message(chat_id, "Оплата пока не найдена.")


SUPPORT_MARK = "📩 Сообщение в поддержку"


def _is_support_reply(_, __, m):
    rt = m.reply_to_message
    return bool(
        m.from_user and m.from_user.id in ADMIN_IDS
        and rt and rt.text and SUPPORT_MARK in rt.text
        and re.search(r"\nID: (\d+)", rt.text)
    )


support_reply = filters.create(_is_support_reply)


@bot.on_message(filters.private & filters.text & support_reply
                & ~filters.command(["start", "menu", "give"]))
async def on_admin_reply(_, m):
    target = int(re.search(r"\nID: (\d+)", m.reply_to_message.text).group(1))
    try:
        await bot.send_message(target, f"💬 Ответ поддержки:\n\n{m.text}")
        await m.reply("✅ Ответ отправлен")
    except Exception as e:
        await m.reply(f"Не удалось отправить: {e}")


@bot.on_message(filters.private & filters.text & filters.regex(r"^(🚀 Старт|❓ Помощь)$"))
async def on_quick(c, m):
    if m.text == "🚀 Старт":
        await cmd_start(c, m)
    else:
        await cmd_help(c, m)


@bot.on_message(filters.text & filters.private
                & ~filters.command(["start", "menu", "give", "stats", "promo", "award", "users", "backup", "webtest", "subtest", "acc", "who", "send", "broadcast", "showcase", "help", "ad"]))
async def on_text(_, m):
    uid = m.from_user.id
    chat_id = m.chat.id
    mode = waiting.pop(uid, None)
    pm = pending.pop(uid, None)
    raw = m.text.strip()
    text = raw.lower().lstrip("@")
    ensure_user(uid)
    touch(uid)

    if not await is_subscribed(uid):
        await send_sub_prompt(chat_id)
        return

    if mode is None:
        await send_screen(chat_id, menu_caption(), menu_kb(), "menu")
        return

    try:
        await m.delete()          # убираем сообщение пользователя, чтобы чат был чистым
    except Exception:
        pass
    scr = pm or await send_screen(chat_id, "⏳", None, "search")

    async def reprompt(err):
        waiting[uid] = mode
        pending[uid] = await show(
            scr, f"⚠️ {err}\n\n{PROMPTS[mode]}", back_kb(PROMPT_BACK[mode]), "search")

    if mode == "support":
        user = m.from_user
        uname = f"@{user.username}" if user.username else "нет username"
        out = (f"{SUPPORT_MARK}\nОт: {user.first_name or ''} ({uname})\n"
               f"ID: {uid}\n\n{raw}")
        sent = 0
        for aid in ADMIN_IDS:
            if not aid:
                continue
            try:
                await bot.send_message(aid, out)
                sent += 1
            except Exception as e:
                print("support send error:", aid, repr(e), flush=True)
        if sent:
            kb = InlineKeyboardMarkup([[
                InlineKeyboardButton("✉️ Написать ещё", callback_data="sup"),
                InlineKeyboardButton("🏠 Меню", callback_data="menu")]])
            await show(scr, "✅ <b>Сообщение отправлено.</b>\nОтвет придёт сюда.", kb, "menu")
        else:
            await show(scr, "Поддержка сейчас недоступна, попробуй позже.",
                       back_kb("menu"), "menu")

    elif mode == "chk":
        names = [n.lstrip("@") for n in raw.lower().split()][:10]
        if not names:
            await reprompt("Не вижу юзернейм.")
            return
        left = rate_left(uid)
        if left is not None:
            if left <= 0:
                await show(scr, "⏳ <b>Лимит оценок на сегодня исчерпан</b>\n\n"
                                f"Бесплатно доступно {RATE_DAILY} оценки в день.\n"
                                "💎 В премиуме оценки без лимита.", lock_kb(), "rate")
                return
            names = names[:left]
            for _n in names:
                use_rate(uid)
        icons = {"free": "✅ свободен", "taken": "❌ занят",
                 "fragment": "🏷 на Fragment", "invalid": "⚠️ неверный",
                 "error": "❓ ошибка проверки"}
        scr = await show(scr, "🔎 <b>Проверяю...</b>", None, "search")
        lines = []
        for n in names:
            res = await check_status(n)
            line = f"<code>@{html.escape(n)}</code> — {icons.get(res, res)}"
            if res == "fragment" and USERNAME_RE.match(n):
                line += (f"\n   ⭐ {rating(n)}/10 · 📖 {readability(n)}/10"
                         f"\n   {await fragment_line(n)}")
            elif res in ("free", "taken") and USERNAME_RE.match(n):
                line += (f"\n   ⭐ {rating(n)}/10 · 📖 {readability(n)}/10 · "
                         f"💰 {price_short(n)}")
            lines.append(line)
            await asyncio.sleep(PAUSE)
        kb = InlineKeyboardMarkup([
            [InlineKeyboardButton("💸 Оценить ещё", callback_data="chk")],
            [InlineKeyboardButton("↩️ Назад", callback_data="rate")]])
        await show(scr, "💸 <b>Результат оценки</b>\n\n" + "\n".join(lines), kb, "search")

    elif mode == "ai":
        idea = raw.strip()[:60]
        if not re.search(r"[A-Za-zА-Яа-яЁё0-9]{2,}", idea):
            await reprompt("Напиши слово или тему.")
            return
        scr = await show(scr, "🧠 <b>Подбираю варианты...</b>", None, "ai")
        ai_cands[uid] = await ai_build_candidates(idea)
        await launch(None, scr, uid, ("ai", idea))

    elif mode == "promo":
        code = raw.strip().upper()
        p = data["promo"].get(code)
        if not p:
            await reprompt("Такого промокода нет.")
            return
        if uid in p["users"]:
            await reprompt("Ты уже использовал этот промокод.")
            return
        if p["used"] >= p["max"]:
            await reprompt("Промокод закончился.")
            return
        p["used"] += 1
        p["users"].append(uid)
        add_days(uid, p["days"], "промокод", code)
        save_data()
        await show(scr, f"🎉 <b>Промокод принят!</b>\nПремиум +{p['days']} дн.",
                   back_kb("menu"), "profile")

    elif mode == "trap":
        if not is_premium(uid):
            await show(scr, "🔒 <b>Ловушка</b> доступна в Премиуме.", lock_kb(), "premium")
            return
        nick = text
        if not USERNAME_RE.match(nick):
            await reprompt("Неверный ник.")
            return
        if len(my_traps(uid)) >= TRAP_MAX:
            await show(scr, f"В ловушке максимум {TRAP_MAX} ников. Удали старые.",
                       back_kb("trap"), "search")
            return
        if any(t["uid"] == uid and t["nick"] == nick for t in data["traps"]):
            await show(scr, "Этот ник уже в твоей ловушке.", back_kb("trap"), "search")
            return
        res = await check_status(nick)
        if res == "free":
            await show(scr, f"✅ Ник <code>@{nick}</code> уже свободен, занимай сейчас!",
                       back_kb("trap"), "search")
        elif res in ("taken", "fragment"):
            data["traps"].append({"uid": uid, "nick": nick, "ts": int(time.time())})
            save_data()
            await show_traps(scr, uid)
        else:
            await reprompt("Не удалось проверить ник, попробуй позже.")

    elif mode == "pat":
        if not re.match(r"^[a-z0-9_?]{5,32}$", text) or "?" not in text:
            await reprompt("Неверный шаблон.")
            return
        await launch(None, scr, uid, ("pat", text))

    elif mode == "rng":
        mt = re.match(r"^(\d+)\s*-\s*(\d+)$", text)
        if not mt:
            await reprompt("Неверный формат.")
            return
        lo, hi = sorted((int(mt.group(1)), int(mt.group(2))))
        lo, hi = max(lo, 5), min(hi, 12)
        if lo == 5 and not is_premium(uid) and bonus_left(uid) == 0:
            lo = 6
        if lo > hi:
            await reprompt("Диапазон недоступен на вашем тарифе.")
            return
        await launch(None, scr, uid, ("rng", lo, hi))


# ---------------------------- БОТ ПОДДЕРЖКИ ----------------------------
SUP_HEADER = "📩 Новое сообщение"
SUP_MAP_FILE = "support_map.json"
sup_links = {}
try:
    with open(SUP_MAP_FILE, "r", encoding="utf-8") as f:
        sup_links = json.load(f)
except Exception:
    sup_links = {}


def sup_save():
    if len(sup_links) > 3000:
        for k in list(sup_links)[:len(sup_links) - 3000]:
            sup_links.pop(k, None)
    try:
        with open(SUP_MAP_FILE, "w", encoding="utf-8") as f:
            json.dump(sup_links, f)
    except Exception as e:
        print("support save error:", repr(e), flush=True)


sup_admin = filters.create(
    lambda _, __, m: bool(m.from_user and m.from_user.id in ADMIN_IDS))


async def sup_start(client, m):
    if m.from_user.id in ADMIN_IDS:
        await m.reply(
            "Режим админа.\nСообщения пользователей приходят сюда. "
            "Чтобы ответить, нажми Reply на сообщение пользователя.")
    else:
        await m.reply("👋 Это поддержка Radar.\nНапиши свой вопрос, "
                      "и мы ответим прямо здесь.")


async def sup_admin_message(client, m):
    target = None
    rt = m.reply_to_message
    if rt:
        target = sup_links.get(f"{m.chat.id}:{rt.id}")
        if not target:
            txt = rt.text or rt.caption or ""
            found = re.search(r"ID: (\d+)", txt)
            if SUP_HEADER in txt and found:
                target = int(found.group(1))
    if not target:
        await m.reply("Чтобы ответить, нажми Reply на сообщение пользователя.")
        return
    try:
        await m.copy(int(target))
        await m.reply("✅ Отправлено")
    except Exception as e:
        await m.reply(f"Не удалось отправить: {e}")


async def sup_user_message(client, m):
    u = m.from_user
    uname = f"@{u.username}" if u.username else "нет username"
    header = f"{SUP_HEADER}\nОт: {u.first_name or ''} ({uname})\nID: {u.id}"
    ok = 0
    for aid in ADMIN_IDS:
        if not aid:
            continue
        try:
            h = await client.send_message(aid, header)
            c = await m.copy(aid)
            sup_links[f"{aid}:{h.id}"] = u.id
            sup_links[f"{aid}:{c.id}"] = u.id
            ok += 1
        except Exception as e:
            print("support send error:", aid, repr(e), flush=True)
    sup_save()
    await m.reply("✅ Сообщение получено. Ответим в этом чате." if ok
                  else "Поддержка сейчас недоступна, попробуй позже.")


def setup_support():
    support.add_handler(MessageHandler(
        sup_start, filters.command("start") & filters.private))
    support.add_handler(MessageHandler(
        sup_admin_message,
        filters.private & sup_admin & ~filters.command("start")))
    support.add_handler(MessageHandler(
        sup_user_message,
        filters.private & ~sup_admin & ~filters.command("start")))


# ---------------------------- ВИТРИНА ДНЯ ----------------------------
# Раз в сутки бот выбирает лучшие свободные ники из запаса, проверяет их и
# выкладывает витрину: премиум видит ники целиком, бесплатные - без последней
# буквы. Витрина дублируется постом в канал SUB_CHANNEL (с замаскированными никами).
SHOWCASE_SIZE = int(os.environ.get("SHOWCASE_SIZE", "5"))       # сколько ников в витрине
SHOWCASE_HOUR = int(os.environ.get("SHOWCASE_HOUR", "18"))      # час обновления (время сервера)
SHOWCASE_POST = os.environ.get("SHOWCASE_POST", "1") != "0"     # постить витрину в канал
_vitr_res = {}    # ник -> (время, результат последней проверки), чтобы не нагружать аккаунты


def _today() -> str:
    return time.strftime("%Y-%m-%d")


def vitr_mask(nick: str) -> str:
    return nick[:-1] + "•"


RARE_LETTERS = "yxjwq"     # редкие буквы: ники с ними выглядят хуже


def vitr_rare(nick: str) -> int:
    return sum(ch in RARE_LETTERS for ch in nick)


def vitr_score(nick: str) -> int:
    return (rating(nick) * 10 + readability(nick) + (15 if len(nick) == 5 else 0)
            - 25 * vitr_rare(nick))


async def build_showcase() -> bool:
    """Выбирает лучшие ники из запаса, каждый проверяет аккаунтом. True, если витрина собрана."""
    if all_cooling():
        return False
    cands = sorted(((vitr_score(nm), nm) for lst in stash.values() for nm in lst), reverse=True)
    good = [c for c in cands if vitr_rare(c[1]) <= 1]       # красивые идут первыми
    ugly = [c for c in cands if vitr_rare(c[1]) > 1]        # с 2+ редкими буквами - только если иначе пусто
    picked = []
    for _, nm in (good + ugly)[:SHOWCASE_SIZE * 3]:
        if len(picked) >= SHOWCASE_SIZE:
            break
        if vitr_rare(nm) > 1 and len(picked) >= 3:
            continue                                         # хватает красивых, неказистые не берём
        res = await check_status(nm)
        if res == "error":                 # не смогли проверить: ник оставляем в запасе
            break
        for lst in stash.values():         # проверенный ник убираем из запаса
            if nm in lst:
                lst.remove(nm)
        if res == "free":
            picked.append(nm)
        else:
            taken_cache.add(nm)
    stash_sync()
    if not picked:
        return False
    data["showcase"] = {"date": _today(), "nicks": picked, "posted": False, "post_tries": 0}
    save_data()
    return True


def vitr_screen(uid: int):
    sc = data.get("showcase") or {}
    nicks = list(sc.get("nicks") or [])
    back = [B("↩️ Назад", "menu")]
    if not nicks:
        return ("🛍 <b>ВИТРИНА ДНЯ</b>\n\nСегодняшняя витрина ещё собирается. "
                "Загляни чуть позже.", InlineKeyboardMarkup([back]))
    prem = is_premium(uid)
    lines = []
    for i, nm in enumerate(nicks, 1):
        shown = nm if prem else vitr_mask(nm)
        lines.append(f"{i}. <code>@{shown}</code> · ⭐ {rating(nm)}/10 · 💰 {price_short(nm)} (оценка)")
    text = "🛍 <b>ВИТРИНА ДНЯ</b>\nЛучшие свободные ники из найденных за день.\n\n"
    if sc.get("date") != _today():
        text += "<i>Это вчерашняя витрина, новая скоро появится.</i>\n\n"
    text += "\n".join(lines)
    rows = []
    if prem:
        text += "\n\n✅ Нажми на кнопку ника, чтобы проверить, что он ещё свободен."
        for i, nm in enumerate(nicks):
            rows.append([B(f"✅ Проверить @{nm}", f"vitr_c:{i}")])
    else:
        text += "\n\n🔒 Полные ники видны в Премиуме."
        rows.append([B("💎 Открыть полностью", "tar", style="primary")])
    rows.append(back)
    return text, InlineKeyboardMarkup(rows)


async def handle_vitr(q, msg, chat_id, uid, d):
    if d == "vitr":
        cap, kb = vitr_screen(uid)
        await show(msg, cap, kb, "vitr")
        return
    if not is_premium(uid):
        await ack(q, "Проверка ников доступна в Премиуме", True)
        return
    sc = data.get("showcase") or {}
    nicks = list(sc.get("nicks") or [])
    try:
        nm = nicks[int(d.split(":", 1)[1])]
    except Exception:
        await ack(q, "Витрина обновилась, открой её заново", True)
        return
    now = time.time()
    cached = _vitr_res.get(nm)
    if cached and now - cached[0] < 180:
        res = cached[1]
    else:
        res = await check_status(nm)
        if res in ("free", "taken", "fragment"):
            _vitr_res[nm] = (now, res)
    if res == "free":
        await ack(q, f"✅ @{nm} свободен. Занимай прямо сейчас!", True)
    elif res in ("taken", "fragment"):
        taken_cache.add(nm)
        sc["nicks"] = [x for x in nicks if x != nm]
        save_data()
        await ack(q, f"❌ @{nm} уже недоступен.", True)
        cap, kb = vitr_screen(uid)
        await show(msg, cap, kb, "vitr")
    else:
        await ack(q, "Не удалось проверить, попробуй чуть позже.", True)


async def post_showcase() -> bool:
    """Публикует витрину в канал (ники замаскированы). Бот должен быть админом канала."""
    sc = data.get("showcase") or {}
    nicks = sc.get("nicks") or []
    if not nicks or not SUB_CHANNEL:
        return False
    chat = int(SUB_CHANNEL) if SUB_CHANNEL.lstrip("-").isdigit() else SUB_CHANNEL
    lines = [f"{i}. <code>@{vitr_mask(nm)}</code> · ⭐ {rating(nm)}/10 · 💰 {price_short(nm)} (оценка)"
             for i, nm in enumerate(nicks, 1)]
    text = ("🛍 <b>ВИТРИНА ДНЯ</b>\n\nСвободные ники, которые бот нашёл за сегодня:\n\n"
            + "\n".join(lines)
            + "\n\n🔓 Полные ники и проверка в боте (Премиум).")
    kb = (InlineKeyboardMarkup([[B("🛍 Открыть витрину", url=f"https://t.me/{BOT_USERNAME}")]])
          if BOT_USERNAME else None)
    try:
        await send_screen(chat, text, kb, "vitr")
        sc["posted"] = True
        save_data()
        return True
    except Exception as e:
        sc["post_tries"] = sc.get("post_tries", 0) + 1
        save_data()
        print("showcase post error:", repr(e), flush=True)
        return False


async def showcase_worker():
    await asyncio.sleep(90)
    while True:
        try:
            sc = data.get("showcase") or {}
            hour = int(time.strftime("%H"))
            need = sc.get("date") != _today() and (hour >= SHOWCASE_HOUR or not sc.get("nicks"))
            if need and await build_showcase():
                sc = data.get("showcase") or {}
            if (SHOWCASE_POST and SUB_CHANNEL and sc.get("date") == _today()
                    and sc.get("nicks") and not sc.get("posted")
                    and sc.get("post_tries", 0) < 3):
                await post_showcase()
        except Exception as e:
            print("showcase worker error:", repr(e), flush=True)
        await asyncio.sleep(300)


@bot.on_message(filters.command("showcase") & filters.private)
async def cmd_showcase(_, m):
    """Админ: собрать витрину прямо сейчас и выложить в канал."""
    if m.from_user.id not in ADMIN_IDS:
        return
    await m.reply("Собираю витрину...")
    if not await build_showcase():
        await m.reply("Не вышло: запас пуст или аккаунты на паузе.")
        return
    nicks = data["showcase"]["nicks"]
    await m.reply("Готово: " + ", ".join("@" + n for n in nicks))
    if SHOWCASE_POST and SUB_CHANNEL:
        ok = await post_showcase()
        await m.reply("Пост в канал: " + ("отправлен ✅" if ok
                                          else "не удалось (бот админ канала с правом публикации?)"))



# ---------------------------- MONETAG: веб-сервер для Mini App ----------------------------
def verify_init_data(init_data: str):
    """Проверяет подпись Telegram и возвращает id пользователя (или None)."""
    try:
        parsed = dict(urllib.parse.parse_qsl(init_data, keep_blank_values=True))
        got = parsed.pop("hash", None)
        if not got:
            return None
        check = "\n".join(f"{k}={v}" for k, v in sorted(parsed.items()))
        secret = hmac.new(b"WebAppData", BOT_TOKEN.encode(), hashlib.sha256).digest()
        calc = hmac.new(secret, check.encode(), hashlib.sha256).hexdigest()
        if not hmac.compare_digest(calc, got):
            return None
        if time.time() - int(parsed.get("auth_date", "0")) > 86400:
            return None
        return int(json.loads(parsed["user"])["id"])
    except Exception:
        return None


async def web_index(request):
    path = os.path.join(os.path.dirname(os.path.abspath(__file__)), "index.html")
    with open(path, encoding="utf-8") as f:
        page = f.read()
    page = (page.replace("__MONETAG_ZONE_ID__", MONETAG_ZONE_ID)
                .replace("__MONETAG_SDK_URL__", MONETAG_SDK_URL))
    return web.Response(text=page, content_type="text/html",
                        headers={"Cache-Control": "no-store"})


async def web_reward(request):
    try:
        body = await request.json()
    except Exception:
        return web.json_response({"ok": False, "message": "Некорректный запрос."}, status=400)
    uid = verify_init_data(str(body.get("initData", "")))
    if not uid:
        return web.json_response({"ok": False, "message": "Открой страницу кнопкой из бота."}, status=403)
    now = time.time()
    if now - AD_CLAIM_AT.get(uid, 0) < AD_CLAIM_COOLDOWN:
        return web.json_response({"ok": False, "message": "Награда уже получена, попробуй позже."})
    rec, _ = ensure_user(uid)
    rec["bonus"] = rec.get("bonus", 0) + AD_REWARD_BONUS
    save_data()
    AD_CLAIM_AT[uid] = now
    try:
        await bot.send_message(uid, f"🎁 +{AD_REWARD_BONUS} поиска 5 букв начислено!")
    except Exception:
        pass
    return web.json_response({"ok": True, "message": f"🎁 +{AD_REWARD_BONUS} поиска начислено!"})


async def start_web():
    app = web.Application()
    app.router.add_get("/", web_index)
    app.router.add_get("/index.html", web_index)
    app.router.add_post("/monetag/reward", web_reward)
    app.router.add_get("/healthz", lambda r: web.Response(text="ok"))
    runner = web.AppRunner(app)
    await runner.setup()
    await web.TCPSite(runner, "0.0.0.0", WEB_PORT).start()
    print(f"Web сервер (Monetag) на порту {WEB_PORT}", flush=True)


# ---------------------------- ЗАПУСК ----------------------------
MAIN_LOOP = None


class AdminErrorHandler(logging.Handler):
    """Шлёт ошибки админам в личку (одна и та же ошибка не чаще раза в 5 минут)."""

    def __init__(self):
        super().__init__(logging.ERROR)
        self.last = {}

    def emit(self, record):
        try:
            key = f"{record.name}:{record.getMessage()[:120]}"
            now = time.time()
            if MAIN_LOOP is None or now - self.last.get(key, 0) < 300:
                return
            self.last[key] = now
            text = f"{record.name}: {record.getMessage()}"
            if record.exc_info:
                text += "\n" + "".join(traceback.format_exception(*record.exc_info))[-1500:]
            body = ("⚠️ Ошибка в боте\n" + text)[:3900]
            for aid in ADMIN_IDS:
                if aid:
                    asyncio.run_coroutine_threadsafe(
                        bot.send_message(aid, body, parse_mode=ParseMode.DISABLED), MAIN_LOOP)
        except Exception:
            pass


async def main():
    global _cycle, SUPPORT_USERNAME, BOT_USERNAME, MAIN_LOOP
    MAIN_LOOP = asyncio.get_running_loop()
    logging.getLogger().addHandler(AdminErrorHandler())
    await bot.start()
    try:
        await bot.set_bot_commands([BotCommand("start", "Запуск и меню"), BotCommand("help", "Как пользоваться")])
    except Exception as e:
        logging.getLogger("radar").warning("set_bot_commands: %r", e)
    me = await bot.get_me()
    BOT_USERNAME = me.username or ""
    print(f"Бот запущен: @{me.username}", flush=True)
    if MONETAG_ZONE_ID and WEBAPP_URL:
        await start_web()
    asyncio.create_task(expiry_worker())
    asyncio.create_task(backup_worker())

    if support is not None:
        try:
            setup_support()
            await support.start()
            sme = await support.get_me()
            SUPPORT_USERNAME = sme.username or ""
            print(f"Бот поддержки запущен: @{sme.username}", flush=True)
        except Exception as e:
            print("Не удалось запустить бота поддержки:", repr(e), flush=True)

    for i, sess in enumerate(SESSIONS):
        try:
            try:      # no_updates: аккаунту не нужны входящие сообщения, экономим трафик
                c = Client(f"checker{i}", api_id=API_ID, api_hash=API_HASH,
                           session_string=sess, in_memory=True, no_updates=True)
            except TypeError:        # старая версия pyrogram без этого параметра
                c = Client(f"checker{i}", api_id=API_ID, api_hash=API_HASH,
                           session_string=sess, in_memory=True)
            await c.start()
            checkers.append(c)
            await asyncio.sleep(1.5)   # не логинимся всеми аккаунтами одновременно
        except Exception as e:
            print("Не удалось подключить проверяющий аккаунт", i,
                  repr(e), flush=True)

    if checkers:
        _cycle = itertools.cycle(checkers)
        restore_cooldowns()
        # разносим первые запросы аккаунтов по времени, чтобы 4 аккаунта не били в одну секунду
        _t0 = time.time()
        for _i, _c in enumerate(checkers):
            _acc_last[id(_c)] = _t0 - 60 / max(1, API_PER_ACC) * (1 - _i / len(checkers))
        print("Radar запущен. Проверяющих аккаунтов:", len(checkers),
              flush=True)
        asyncio.create_task(trap_worker())
        asyncio.create_task(showcase_worker())
        if BG_ENABLED:
            for _w in range(BG_WORKERS):
                asyncio.create_task(stash_worker())
    else:
        print("ВНИМАНИЕ: нет рабочих проверяющих аккаунтов. "
              "Проверь SESSION_1.", flush=True)

    await asyncio.Event().wait()   # держим процесс живым


if __name__ == "__main__":
    try:
        asyncio.get_event_loop().run_until_complete(main())
    except BaseException:
        traceback.print_exc()
        sys.stdout.flush()
        raise
