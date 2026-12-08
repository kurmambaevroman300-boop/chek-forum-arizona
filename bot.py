import os
import re
import json
import time
import mimetypes
import urllib.request
import urllib.parse
from datetime import datetime, timedelta

from playwright.sync_api import sync_playwright


BASE = "https://forum.arizona-rp.com"
COOKIE = os.environ.get("FORUM_COOKIE", "").strip()
TG_TOKEN = os.environ.get("TG_TOKEN", "").strip()
TG_CHAT = os.environ.get("TG_CHAT", "").strip()
DS_HOOK = os.environ.get("DS_HOOK", "").strip()
WORKER_CONFIG_URL = os.environ.get("WORKER_CONFIG_URL", "").strip()
WORKER_CONFIG_KEY = os.environ.get("WORKER_CONFIG_KEY", "").strip()

MARKS = ["решите короткую задачу", "automated protection", "проверяем ваш браузер"]

DATE_RE = re.compile(
    r"(назад|сегодня в|вчера в|\d{1,2}\s+(янв|фев|мар|апр|мая|май|июн|июл|авг|сен|окт|ноя|дек)|\d{2}\.\d{2}\.\d{4})",
    re.I,
)

THREAD_ID_RE = re.compile(r"/threads/(\d+)")
POST_ID_RE = re.compile(r"post-(\d+)")


# ============================================================
# ФАЙЛЫ
# ============================================================

def load_json(path, default):
    try:
        with open(path, "r", encoding="utf-8") as file:
            return json.load(file)
    except Exception:
        return default


def save_json(path, data):
    with open(path, "w", encoding="utf-8") as file:
        json.dump(data, file, ensure_ascii=False, indent=2)
def load_remote_config():
    if not WORKER_CONFIG_URL or not WORKER_CONFIG_KEY:
        print("Worker config не настроен, использую config.json.")
        return None

    try:
        separator = "&" if "?" in WORKER_CONFIG_URL else "?"

        url = (
            WORKER_CONFIG_URL
            + separator
            + "key="
            + urllib.parse.quote(WORKER_CONFIG_KEY)
        )

        request = urllib.request.Request(
            url,
            headers={"User-Agent": "ArizonaForumWatch/1.0"},
        )

        with urllib.request.urlopen(request, timeout=30) as response:
            data = json.loads(response.read().decode("utf-8"))

        print(
            "Конфиг загружен из Worker: ников",
            len(data.get("nicks", [])),
        )

        return data

    except Exception as error:
        print("Не удалось загрузить конфиг из Worker:", error)
        return None


# ============================================================
# TELEGRAM
# ============================================================

def tg_call(method, fields=None, file_field=None, file_bytes=None, file_name=None):
    if not TG_TOKEN:
        return None

    url = "https://api.telegram.org/bot" + TG_TOKEN + "/" + method
    fields = fields or {}

    if file_bytes is None:
        data = urllib.parse.urlencode(fields).encode("utf-8")
        request = urllib.request.Request(url, data=data)
    else:
        boundary = "----taxbot" + str(int(time.time() * 1000))
        body = b""

        for key, value in fields.items():
            body += ("--" + boundary + "\r\n").encode()
            body += ('Content-Disposition: form-data; name="' + key + '"\r\n\r\n').encode()
            body += (str(value) + "\r\n").encode()

        mime = mimetypes.guess_type(file_name or "a.jpg")[0] or "image/jpeg"

        body += ("--" + boundary + "\r\n").encode()
        body += (
            'Content-Disposition: form-data; name="' + file_field + '"; filename="'
            + (file_name or "avatar.jpg") + '"\r\n'
        ).encode()
        body += ("Content-Type: " + mime + "\r\n\r\n").encode()
        body += file_bytes + b"\r\n"
        body += ("--" + boundary + "--\r\n").encode()

        request = urllib.request.Request(url, data=body)
        request.add_header("Content-Type", "multipart/form-data; boundary=" + boundary)

    try:
        with urllib.request.urlopen(request, timeout=40) as response:
            return json.loads(response.read().decode("utf-8"))
    except Exception as error:
        print("[TG] Ошибка", method, error)
        return None


def tg_send(text, avatar=None):
    if not TG_TOKEN or not TG_CHAT:
        return

    if avatar:
        result = tg_call(
            "sendPhoto",
            {"chat_id": TG_CHAT, "caption": text[:1000], "parse_mode": "HTML"},
            "photo",
            avatar,
            "avatar.jpg",
        )

        if result and result.get("ok"):
            if len(text) > 1000:
                tg_call("sendMessage", {"chat_id": TG_CHAT, "text": text[1000:4000], "parse_mode": "HTML"})
            return

    tg_call("sendMessage", {
        "chat_id": TG_CHAT,
        "text": text[:4000],
        "parse_mode": "HTML",
        "disable_web_page_preview": "true",
    })


def tg_reply(chat_id, text, reply_markup=None):
    fields = {
        "chat_id": chat_id,
        "text": text[:4000],
        "parse_mode": "HTML",
        "disable_web_page_preview": "true",
    }

    if reply_markup:
        fields["reply_markup"] = json.dumps(
            reply_markup,
            ensure_ascii=False,
        )

    return tg_call("sendMessage", fields)

def tg_main_menu(config):
    paused = not config.get("enabled", True)

    return {
        "inline_keyboard": [
            [
                {
                    "text": "👤 Ники",
                    "callback_data": "menu:nicks",
                },
                {
                    "text": "📂 Разделы",
                    "callback_data": "menu:sections",
                },
            ],
            [
                {
                    "text": "📊 Статус",
                    "callback_data": "menu:status",
                },
                {
                    "text": (
                        "▶️ Продолжить"
                        if paused
                        else "⏸ Пауза"
                    ),
                    "callback_data": "menu:toggle",
                },
            ],
            [
                {
                    "text": "ℹ️ Помощь",
                    "callback_data": "menu:help",
                },
            ],
        ]
    }


def tg_sections_menu(config):
    rows = []

    for section_id, data in config.get("sections", {}).items():
        mark = "✅" if data.get("on") else "⬜"

        rows.append([
            {
                "text": mark + " " + data.get("name", section_id),
                "callback_data": "section:" + section_id,
            }
        ])

    rows.append([
        {
            "text": "⬅️ Главное меню",
            "callback_data": "menu:main",
        }
    ])

    return {"inline_keyboard": rows}


def tg_nicks_text(config):
    nicks = config.get("nicks", [])

    if not nicks:
        return (
            "<b>Ники под наблюдением</b>\n\n"
            "Список пуст.\n\n"
            "Добавить:\n"
            "<code>/add Aria_Ackerman Payson</code>"
        )

    lines = []

    for item in nicks:
        nick = escape(item.get("nick", ""))
        server = escape(item.get("server") or "любой сервер")
        lines.append("• <b>" + nick + "</b> — " + server)

    return (
        "<b>Ники под наблюдением</b>\n\n"
        + "\n".join(lines)
        + "\n\nДобавить:\n"
        + "<code>/add Ник Сервер</code>\n\n"
        + "Удалить:\n"
        + "<code>/del Ник</code>"
    )


def tg_status_text(config, state):
    enabled_sections = sum(
        1
        for section in config.get("sections", {}).values()
        if section.get("on")
    )

    return (
        "<b>Статус монитора</b>\n\n"
        + "Проверки: "
        + ("✅ включены" if config.get("enabled", True) else "⏸ остановлены")
        + "\nНиков: "
        + str(len(config.get("nicks", [])))
        + "\nРазделов включено: "
        + str(enabled_sections)
        + "\nТем в памяти: "
        + str(len(state.get("seen_threads", {})))
        + "\nТем с отслеживанием ответов: "
        + str(len(state.get("watched", {})))
    )


def tg_setup_commands():
    commands = [
        {"command": "menu", "description": "Открыть меню"},
        {"command": "status", "description": "Статус монитора"},
        {"command": "sections", "description": "Выбрать разделы"},
        {"command": "list", "description": "Список ников"},
        {"command": "add", "description": "Добавить ник"},
        {"command": "del", "description": "Удалить ник"},
        {"command": "pause", "description": "Поставить на паузу"},
        {"command": "resume", "description": "Продолжить работу"},
        {"command": "help", "description": "Помощь"},
    ]

    tg_call(
        "setMyCommands",
        {
            "commands": json.dumps(
                commands,
                ensure_ascii=False,
            )
        },
    )


def tg_edit_message(chat_id, message_id, text, reply_markup=None):
    fields = {
        "chat_id": chat_id,
        "message_id": message_id,
        "text": text[:4000],
        "parse_mode": "HTML",
        "disable_web_page_preview": "true",
    }

    if reply_markup:
        fields["reply_markup"] = json.dumps(
            reply_markup,
            ensure_ascii=False,
        )

    return tg_call("editMessageText", fields)


# ============================================================
# DISCORD
# ============================================================

def ds_send(title, text, url, avatar_url=None, color=0xE74C3C):
    if not DS_HOOK:
        return

    embed = {
        "title": title[:250],
        "description": text[:3800],
        "url": url,
        "color": color,
        "timestamp": datetime.utcnow().isoformat(),
    }

    if avatar_url:
        embed["thumbnail"] = {"url": avatar_url}

    payload = json.dumps({
        "embeds": [embed],
        "components": [
            {
                "type": 1,
                "components": [
                    {
                        "type": 2,
                        "style": 5,
                        "label": "Открыть на форуме",
                        "url": url,
                    }
                ],
            }
        ],
    }).encode("utf-8")

    request = urllib.request.Request(
        DS_HOOK,
        data=payload,
        headers={"Content-Type": "application/json", "User-Agent": "ArizonaWatch/1.0"},
    )

    try:
        urllib.request.urlopen(request, timeout=30)
    except Exception as error:
        print("[DS] Ошибка:", error)


# ============================================================
# ФОРУМ
# ============================================================

def new_browser(playwright):
    browser = playwright.chromium.launch(
        headless=False,
        args=["--disable-blink-features=AutomationControlled"],
    )

    context = browser.new_context(
        locale="ru-RU",
        viewport={"width": 1280, "height": 1400},
        user_agent=(
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 "
            "(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36"
        ),
    )

    if COOKIE:
        context.add_cookies([{
            "name": "xf_user",
            "value": COOKIE,
            "domain": "forum.arizona-rp.com",
            "path": "/",
        }])

    return browser, context


def open_page(page, url, first=False):
    try:
        page.goto(url, wait_until="domcontentloaded", timeout=60000)
    except Exception as error:
        print("Не открылось:", url, error)
        return False

    for _ in range(12 if first else 4):
        page.wait_for_timeout(3500)

        try:
            body = page.inner_text("body").lower()
        except Exception:
            continue

        if not any(mark in body for mark in MARKS):
            return True

    print("Антибот-проверка не прошла:", url)
    return False


def absolute(href):
    if not href:
        return ""

    if href.startswith("http"):
        return href

    return BASE + href


def list_threads(page):
    """Возвращает {id: {'title':..., 'url':...}}"""
    result = {}

    links = page.locator('a[href*="/threads/"]')

    try:
        count = links.count()
    except Exception:
        return result

    for i in range(count):
        link = links.nth(i)

        try:
            href = link.get_attribute("href") or ""
            text = re.sub(r"\s+", " ", link.inner_text(timeout=1500)).strip()
        except Exception:
            continue

        match = THREAD_ID_RE.search(href)

        if not match or len(text) < 4:
            continue

        if DATE_RE.search(text):
            continue

        tid = match.group(1)
        url = BASE + "/threads/" + tid + "/"

        if tid not in result or len(text) > len(result[tid]["title"]):
            result[tid] = {"title": text, "url": url}

    return result


def parse_posts(page, limit=40):
    """Разбирает сообщения темы: автор, аватарка, дата, текст."""
    posts = []

    articles = page.locator("article.message")

    try:
        count = articles.count()
    except Exception:
        count = 0

    if count == 0:
        articles = page.locator('[data-content^="post-"]')

        try:
            count = articles.count()
        except Exception:
            return posts

    for i in range(min(count, limit)):
        item = articles.nth(i)

        post_id = ""

        for attribute in ("data-content", "id"):
            try:
                value = item.get_attribute(attribute) or ""
            except Exception:
                value = ""

            found = POST_ID_RE.search(value)

            if found:
                post_id = found.group(1)
                break

        author = ""

        for selector in [".message-name", ".message-userDetails .username", "h4 .username"]:
            try:
                node = item.locator(selector).first

                if node.count() > 0:
                    author = re.sub(r"\s+", " ", node.inner_text(timeout=1500)).strip()
                    break
            except Exception:
                continue

        title_line = ""

        for selector in [".message-userTitle", ".userTitle"]:
            try:
                node = item.locator(selector).first

                if node.count() > 0:
                    title_line = re.sub(r"\s+", " ", node.inner_text(timeout=1200)).strip()
                    break
            except Exception:
                continue

        avatar = ""

        try:
            node = item.locator(".message-avatar img, .avatar img, img.avatar").first

            if node.count() > 0:
                avatar = absolute(node.get_attribute("src"))
        except Exception:
            pass

        when = ""

        try:
            node = item.locator("time").first

            if node.count() > 0:
                when = (node.get_attribute("title") or node.inner_text(timeout=1200) or "").strip()
        except Exception:
            pass

        body = ""

        for selector in [".message-userContent", ".bbWrapper", ".message-body"]:
            try:
                node = item.locator(selector).first

                if node.count() > 0:
                    body = node.inner_text(timeout=2500).strip()
                    break
            except Exception:
                continue

        body = re.sub(r"\n{3,}", "\n\n", body)

        if not post_id:
            post_id = "idx" + str(i)

        posts.append({
            "id": post_id,
            "author": author or "неизвестно",
            "title_line": title_line,
            "avatar": avatar,
            "when": when,
            "body": body,
        })

    return posts


def fetch_bytes(context, url):
    if not url:
        return None

    try:
        response = context.request.get(url, timeout=20000)

        if response.ok:
            return response.body()
    except Exception:
        pass

    return None


# ============================================================
# ПОИСК НИКОВ
# ============================================================

def flat(text):
    return re.sub(r"[\s_\-\.\[\]\(\)]", "", str(text or "")).lower()


def find_nicks(text, nicks):
    flat_text = flat(text)
    low_text = str(text or "").lower()
    found = []

    for item in nicks:
        nick = str(item.get("nick", "")).strip()

        if not nick:
            continue

        if flat(nick) in flat_text:
            server = str(item.get("server", "")).strip()

            if server and server.lower().split("(")[0].strip() not in low_text:
                server_note = server + " (в теме не указан)"
            else:
                server_note = server or "сервер не указан"

            found.append({"nick": nick, "server": server_note})

    return found


def escape(text):
    return (
        str(text or "")
        .replace("&", "&amp;")
        .replace("<", "&lt;")
        .replace(">", "&gt;")
    )


# ============================================================
# КОМАНДЫ TELEGRAM
# ============================================================

def handle_commands(config, state):
    if not TG_TOKEN:
        return config, state

    tg_setup_commands()

    result = tg_call(
        "getUpdates",
        {
            "offset": int(state.get("tg_offset", 0)),
            "timeout": 0,
            "allowed_updates": json.dumps(
                ["message", "callback_query"]
            ),
        },
    )

    if not result or not result.get("ok"):
        return config, state

    changed = False

    for update in result.get("result", []):
        state["tg_offset"] = update["update_id"] + 1

        callback = update.get("callback_query")

        if callback:
            callback_id = callback.get("id", "")
            callback_data = callback.get("data", "")
            message = callback.get("message") or {}
            chat_id = str(
                (message.get("chat") or {}).get("id", "")
            )
            message_id = message.get("message_id")

            tg_call(
                "answerCallbackQuery",
                {"callback_query_id": callback_id},
            )

            if TG_CHAT and chat_id != str(TG_CHAT):
                continue

            if callback_data == "menu:main":
                tg_edit_message(
                    chat_id,
                    message_id,
                    "<b>Монитор жалоб Arizona RP</b>\n\n"
                    "Выбери действие:",
                    tg_main_menu(config),
                )

            elif callback_data == "menu:nicks":
                tg_edit_message(
                    chat_id,
                    message_id,
                    tg_nicks_text(config),
                    {
                        "inline_keyboard": [[
                            {
                                "text": "⬅️ Главное меню",
                                "callback_data": "menu:main",
                            }
                        ]]
                    },
                )

            elif callback_data == "menu:sections":
                tg_edit_message(
                    chat_id,
                    message_id,
                    "<b>Выбери разделы</b>\n\n"
                    "Нажми на раздел, чтобы включить или выключить его.",
                    tg_sections_menu(config),
                )

            elif callback_data == "menu:status":
                tg_edit_message(
                    chat_id,
                    message_id,
                    tg_status_text(config, state),
                    {
                        "inline_keyboard": [[
                            {
                                "text": "🔄 Обновить",
                                "callback_data": "menu:status",
                            },
                            {
                                "text": "⬅️ Назад",
                                "callback_data": "menu:main",
                            },
                        ]]
                    },
                )

            elif callback_data == "menu:toggle":
                config["enabled"] = not config.get(
                    "enabled",
                    True,
                )
                changed = True

                tg_edit_message(
                    chat_id,
                    message_id,
                    (
                        "✅ Проверки продолжены."
                        if config["enabled"]
                        else "⏸ Проверки поставлены на паузу."
                    ),
                    tg_main_menu(config),
                )

            elif callback_data == "menu:help":
                tg_edit_message(
                    chat_id,
                    message_id,
                    "<b>Команды</b>\n\n"
                    "<code>/add Ник Сервер</code> — добавить ник\n"
                    "<code>/del Ник</code> — удалить ник\n"
                    "<code>/list</code> — показать ники\n"
                    "<code>/sections</code> — выбрать разделы\n"
                    "<code>/status</code> — состояние\n"
                    "<code>/pause</code> — пауза\n"
                    "<code>/resume</code> — продолжить\n\n"
                    "Пример:\n"
                    "<code>/add Aria_Ackerman Payson</code>",
                    {
                        "inline_keyboard": [[
                            {
                                "text": "⬅️ Главное меню",
                                "callback_data": "menu:main",
                            }
                        ]]
                    },
                )

            elif callback_data.startswith("section:"):
                section_id = callback_data.split(":", 1)[1]

                if section_id in config.get("sections", {}):
                    current = config["sections"][section_id].get(
                        "on",
                        False,
                    )
                    config["sections"][section_id]["on"] = not current
                    changed = True

                tg_edit_message(
                    chat_id,
                    message_id,
                    "<b>Выбери разделы</b>\n\n"
                    "✅ раздел включён, ⬜ раздел выключен.",
                    tg_sections_menu(config),
                )

            continue

        message = update.get("message") or {}
        chat_id = str(
            (message.get("chat") or {}).get("id", "")
        )
        text = (message.get("text") or "").strip()

        if not text or not chat_id:
            continue

        if TG_CHAT and chat_id != str(TG_CHAT):
            continue

        parts = text.split()
        command = parts[0].lower().split("@")[0]

        if command in ("/start", "/menu"):
            tg_reply(
                chat_id,
                "<b>Монитор жалоб Arizona RP</b>\n\n"
                "Я отслеживаю новые жалобы и ответы "
                "по указанным никам.\n\n"
                "Выбери действие:",
                tg_main_menu(config),
            )

        elif command == "/help":
            tg_reply(
                chat_id,
                "<b>Команды</b>\n\n"
                "<code>/add Ник Сервер</code> — добавить ник\n"
                "<code>/del Ник</code> — удалить ник\n"
                "<code>/list</code> — показать ники\n"
                "<code>/sections</code> — разделы\n"
                "<code>/status</code> — статус\n"
                "<code>/pause</code> — пауза\n"
                "<code>/resume</code> — продолжить",
                tg_main_menu(config),
            )

        elif command == "/add" and len(parts) >= 2:
            nick = parts[1]
            server = " ".join(parts[2:]) if len(parts) > 2 else ""

            exists = any(
                item.get("nick", "").lower() == nick.lower()
                for item in config.get("nicks", [])
            )

            if exists:
                tg_reply(
                    chat_id,
                    "Этот ник уже есть: <b>"
                    + escape(nick)
                    + "</b>",
                    tg_main_menu(config),
                )
            else:
                config.setdefault("nicks", []).append(
                    {
                        "nick": nick,
                        "server": server,
                    }
                )
                changed = True

                tg_reply(
                    chat_id,
                    "✅ Добавлен: <b>"
                    + escape(nick)
                    + "</b>"
                    + (
                        " — " + escape(server)
                        if server
                        else ""
                    ),
                    tg_main_menu(config),
                )

        elif command == "/del" and len(parts) >= 2:
            nick = parts[1]
            before = len(config.get("nicks", []))

            config["nicks"] = [
                item
                for item in config.get("nicks", [])
                if item.get("nick", "").lower()
                != nick.lower()
            ]

            if len(config["nicks"]) < before:
                changed = True
                result_text = "✅ Удалён: " + escape(nick)
            else:
                result_text = "Такого ника нет."

            tg_reply(
                chat_id,
                result_text,
                tg_main_menu(config),
            )

        elif command == "/list":
            tg_reply(
                chat_id,
                tg_nicks_text(config),
                tg_main_menu(config),
            )

        elif command == "/sections":
            tg_reply(
                chat_id,
                "<b>Выбери разделы</b>\n\n"
                "Нажми на раздел, чтобы изменить его состояние.",
                tg_sections_menu(config),
            )

        elif command == "/status":
            tg_reply(
                chat_id,
                tg_status_text(config, state),
                tg_main_menu(config),
            )

        elif command == "/pause":
            config["enabled"] = False
            changed = True

            tg_reply(
                chat_id,
                "⏸ Проверки остановлены.",
                tg_main_menu(config),
            )

        elif command == "/resume":
            config["enabled"] = True
            changed = True

            tg_reply(
                chat_id,
                "▶️ Проверки продолжены.",
                tg_main_menu(config),
            )

        else:
            tg_reply(
                chat_id,
                "Команда не распознана. Открой меню:",
                tg_main_menu(config),
            )

    if changed:
        save_json("config.json", config)

    save_json("state.json", state)
    return config, state


# ============================================================
# ОСНОВНОЙ ПРОХОД
# ============================================================

def main():
    config = load_remote_config() or load_json("config.json", {})

    state = load_json(
        "state.json",
        {
            "seen_threads": {},
            "watched": {},
            "tg_offset": 0,
        },
    )

    if not config.get("enabled", True):
        print("Проверки выключены командой /pause.")
        return

    nicks = config.get("nicks", [])

    if not nicks:
        print("Список ников пуст.")
        return

    seen = state.setdefault("seen_threads", {})
    watched = state.setdefault("watched", {})

    first_run = len(seen) == 0
    now = datetime.utcnow()

    with sync_playwright() as playwright:
        browser, context = new_browser(playwright)
        page = context.new_page()

        opened_first = True
        new_threads = {}

        for sid, data in config.get("sections", {}).items():
            if not data.get("on"):
                continue

            url = BASE + "/forums/" + sid + "/"

            if not open_page(page, url, opened_first):
                continue

            opened_first = False

            threads = list_threads(page)
            fresh = 0

            for tid, info in threads.items():
                if tid in seen:
                    continue

                seen[tid] = now.strftime("%Y-%m-%d %H:%M")
                fresh += 1

                if not first_run:
                    info["section"] = data["name"]
                    new_threads[tid] = info

            print(sid, data["name"], "всего:", len(threads), "новых:", fresh)

        if first_run:
            print(
                "Первый проход: запомнил",
                len(seen),
                "тем, уведомления не слал.",
            )

            tg_send(
                "✅ <b>Монитор жалоб настроен</b>\n\n"
                "Существующие темы запомнены: "
                + str(len(seen))
                + "\n\nСтарые жалобы отправлены не будут. "
                "При появлении новой подходящей жалобы "
                "я пришлю уведомление.\n\n"
                "Открыть управление: /menu"
            )

        limit = int(config.get("max_new_threads", 25))

        for tid, info in list(new_threads.items())[:limit]:
            if not open_page(page, info["url"]):
                continue

            posts = parse_posts(page, limit=5)

            if not posts:
                continue

            first_post = posts[0]
            haystack = info["title"] + "\n" + first_post["body"]

            matched = find_nicks(haystack, nicks)

            if not matched:
                continue

            nick_list = ", ".join(m["nick"] + " (" + m["server"] + ")" for m in matched)

            text = (
                "🔴 <b>НОВАЯ ЖАЛОБА</b> | " + escape(info.get("section", "")) + "\n"
                + "Совпадение: <b>" + escape(nick_list) + "</b>\n\n"
                + "<b>" + escape(info["title"]) + "</b>\n"
                + "Автор: <b>" + escape(first_post["author"]) + "</b>"
                + (" | " + escape(first_post["title_line"]) if first_post["title_line"] else "")
                + "\n" + escape(first_post["when"]) + "\n\n"
                + escape(first_post["body"][:2500]) + "\n\n"
                + info["url"]
            )

            avatar = None

            if config.get("send_avatars", True):
                avatar = fetch_bytes(context, first_post["avatar"])

            tg_send(text, avatar)

            ds_send(
                "🔴 " + info["title"],
                "**Раздел:** " + info.get("section", "") + "\n"
                + "**Совпадение:** " + nick_list + "\n"
                + "**Автор:** " + first_post["author"] + "\n"
                + "**Когда:** " + first_post["when"] + "\n\n"
                + first_post["body"][:3000],
                info["url"],
                first_post["avatar"],
            )

            if config.get("watch_replies", True):
                watched[tid] = {
                    "title": info["title"],
                    "url": info["url"],
                    "section": info.get("section", ""),
                    "posts": [p["id"] for p in parse_posts(page, limit=40)],
                    "added": now.strftime("%Y-%m-%d"),
                }

            print("Уведомление:", info["title"])

        # Новые ответы в отслеживаемых темах
        if config.get("watch_replies", True):
            for tid, data in list(watched.items()):
                try:
                    added = datetime.strptime(data.get("added", "2000-01-01"), "%Y-%m-%d")

                    if now - added > timedelta(days=14):
                        del watched[tid]
                        continue
                except Exception:
                    pass

                if not open_page(page, data["url"] + "page-999"):
                    continue

                posts = parse_posts(page, limit=40)
                known = set(data.get("posts", []))
                fresh_posts = [p for p in posts if p["id"] not in known]

                if not fresh_posts:
                    continue

                data["posts"] = list(known | {p["id"] for p in posts})[-300:]

                for post in fresh_posts[-5:]:
                    text = (
                        "💬 <b>НОВЫЙ ОТВЕТ</b> | " + escape(data.get("section", "")) + "\n"
                        + "<b>" + escape(data["title"]) + "</b>\n\n"
                        + "Автор: <b>" + escape(post["author"]) + "</b>"
                        + (" | " + escape(post["title_line"]) if post["title_line"] else "")
                        + "\n" + escape(post["when"]) + "\n\n"
                        + escape(post["body"][:2000]) + "\n\n"
                        + data["url"]
                    )

                    avatar = None

                    if config.get("send_avatars", True):
                        avatar = fetch_bytes(context, post["avatar"])

                    tg_send(text, avatar)

                    ds_send(
                        "💬 Ответ: " + data["title"],
                        "**Автор:** " + post["author"] + "\n"
                        + "**Когда:** " + post["when"] + "\n\n"
                        + post["body"][:3000],
                        data["url"],
                        post["avatar"],
                        0x3498DB,
                    )

                    print("Ответ:", data["title"], post["author"])

        browser.close()

    # Чистим память
    if len(seen) > 4000:
        items = sorted(seen.items(), key=lambda pair: pair[1])
        state["seen_threads"] = dict(items[-4000:])

    save_json("state.json", state)
    print("Готово.")


if __name__ == "__main__":
    main()
