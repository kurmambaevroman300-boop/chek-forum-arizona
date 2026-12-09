import os
import re
import json
import urllib.parse
import urllib.request

from playwright.sync_api import sync_playwright

BASE = "https://forum.arizona-rp.com"
WORKER_BASE = os.environ.get("WORKER_BASE", "").rstrip("/")
CONFIG_KEY = os.environ.get("CONFIG_KEY", "").strip()
JOB_ID = os.environ.get("PUBLISH_JOB_ID", "").strip()

MARKS = [
    "решите короткую задачу",
    "automated protection",
    "проверяем ваш браузер",
]


def job_url():
    return (
        WORKER_BASE
        + "/publish-job?id="
        + urllib.parse.quote(JOB_ID)
        + "&key="
        + urllib.parse.quote(CONFIG_KEY)
    )


def get_job():
    request = urllib.request.Request(
        job_url(),
        headers={"User-Agent": "ArizonaPublish/1.0"},
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        print("Worker вернул ошибку", error.code, "по адресу:", job_url())

        if error.code == 404:
            print("Проверь WORKER_BASE в GitHub Secrets: он должен указывать на Worker бота.")
            print("Либо задача устарела: публикацию нужно запускать сразу после нажатия кнопки.")

        return None
    except Exception as error:
        print("Не удалось получить задачу:", error)
        return None


def send_result(payload):
    data = json.dumps(payload).encode("utf-8")

    request = urllib.request.Request(
        job_url(),
        data=data,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "ArizonaPublish/1.0",
        },
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read().decode("utf-8")
    except Exception as error:
        print("Не удалось отправить результат:", error)
        return ""


def pass_antibot(page, rounds=12):
    for _ in range(rounds):
        page.wait_for_timeout(2500)

        try:
            body = page.inner_text("body").lower()
        except Exception:
            continue

        if not any(mark in body for mark in MARKS):
            return True

    return False


def absolute(url):
    if not url:
        return ""
    if url.startswith("http"):
        return url
    return BASE + url


def open_create_thread(page, section_id):
    forum_url = BASE + "/forums/" + str(section_id) + "/"
    direct_url = BASE + "/forums/" + str(section_id) + "/post-thread"

    print("Открываю раздел:", forum_url)

    page.goto(forum_url, wait_until="domcontentloaded", timeout=60000)
    pass_antibot(page)

    selectors = [
        'a[href*="/post-thread"]',
        'a:has-text("Создать тему")',
        'button:has-text("Создать тему")',
        'a:has-text("Написать тему")',
    ]

    for selector in selectors:
        try:
            locator = page.locator(selector)

            if locator.count() > 0 and locator.first.is_visible():
                locator.first.click(timeout=10000)
                page.wait_for_load_state("domcontentloaded", timeout=30000)
                page.wait_for_timeout(2000)
                return True
        except Exception:
            pass

    print("Кнопка не найдена, пробую прямой URL:", direct_url)

    try:
        page.goto(direct_url, wait_until="domcontentloaded", timeout=60000)
        pass_antibot(page)
        return True
    except Exception as error:
        print("Не удалось открыть форму создания темы:", error)
        return False


def fill_title(page, title):
    selectors = [
        'input[name="title"]',
        'input[placeholder*="Заголовок"]',
        'input[aria-label*="Заголовок"]',
        '.js-titleInput',
    ]

    for selector in selectors:
        try:
            locator = page.locator(selector)

            if locator.count() > 0 and locator.first.is_visible():
                locator.first.fill(title, timeout=10000)
                print("Заголовок заполнен через:", selector)
                return True
        except Exception:
            pass

    return False


def fill_editor(page, text):
    selectors = [
        'div.fr-element[contenteditable="true"]',
        '[contenteditable="true"]',
        'textarea[name="message"]',
        '.fr-element',
    ]

    for selector in selectors:
        try:
            locator = page.locator(selector)

            if locator.count() == 0:
                continue

            element = locator.first

            if not element.is_visible():
                continue

            try:
                element.click(timeout=8000)
                element.fill(text, timeout=10000)
            except Exception:
                element.click(timeout=8000)
                page.keyboard.press("Control+A")
                page.keyboard.type(text, delay=1)

            print("Текст заполнен через:", selector)
            return True
        except Exception:
            pass

    try:
        page.evaluate(
            """
            (text) => {
              const el =
                document.querySelector('div.fr-element[contenteditable="true"]') ||
                document.querySelector('[contenteditable="true"]') ||
                document.querySelector('textarea[name="message"]');

              if (!el) return false;

              if (el.tagName.toLowerCase() === 'textarea') {
                el.value = text;
              } else {
                el.innerText = text;
              }

              el.dispatchEvent(new Event('input', { bubbles: true }));
              el.dispatchEvent(new Event('change', { bubbles: true }));
              return true;
            }
            """,
            text,
        )

        print("Текст заполнен через JS")
        return True
    except Exception:
        return False


def submit_thread(page):
    candidates = [
        page.get_by_role("button", name=re.compile("Создать тему", re.I)),
        page.get_by_role("button", name=re.compile("Отправить", re.I)),
        page.locator('button[type="submit"]'),
        page.locator('input[type="submit"]'),
    ]

    for locator in candidates:
        try:
            if locator.count() > 0 and locator.first.is_visible():
                before = page.url
                locator.first.click(timeout=15000)
                page.wait_for_timeout(6000)

                try:
                    page.wait_for_load_state("domcontentloaded", timeout=15000)
                except Exception:
                    pass

                return True
        except Exception as error:
            print("Кнопка отправки не подошла:", error)

    return False


def detect_thread_url(page):
    current = page.url

    if "/threads/" in current:
        return current.split("?")[0]

    try:
        links = page.locator('a[href*="/threads/"]')

        for i in range(min(links.count(), 20)):
            href = links.nth(i).get_attribute("href") or ""

            if "/threads/" in href:
                return absolute(href).split("?")[0]
    except Exception:
        pass

    return current


def check_logged_in(page):
    try:
        body = page.inner_text("body").lower()
    except Exception:
        return True

    if "войти" in body and "пароль" in body and "регистрация" in body:
        return False

    return True


def main():
    if not WORKER_BASE or not CONFIG_KEY or not JOB_ID:
        print("Нет WORKER_BASE, CONFIG_KEY или PUBLISH_JOB_ID.")
        return

    job = get_job()

    if not job:
        print("Задача не получена. Публикация отменена.")
        return

    if job.get("error"):
        send_result({"ok": False, "error": job.get("error")})
        return

    section_id = str(job.get("section_id", "")).strip()
    title = str(job.get("title", "")).strip()
    body = str(job.get("body", "")).strip()
    cookie = str(job.get("forum_cookie", "")).strip()
    cookie_name = str(job.get("forum_cookie_name") or "xf_user").strip()

    if not section_id or not title or not body:
        send_result({"ok": False, "error": "Нет section_id, title или body"})
        return

    if not cookie:
        send_result({"ok": False, "error": "Нет forum_cookie. Войди в форум заново."})
        return

    print("Публикую:", title, "| раздел:", section_id)

    error = ""
    result_url = ""

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=False,
            args=["--disable-blink-features=AutomationControlled"],
        )

        context = browser.new_context(
            locale="ru-RU",
            viewport={"width": 1280, "height": 1000},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
        )

        context.add_cookies([
            {
                "name": cookie_name,
                "value": cookie,
                "domain": "forum.arizona-rp.com",
                "path": "/",
                "httpOnly": True,
                "secure": True,
                "sameSite": "Lax",
            }
        ])

        page = context.new_page()

        try:
            if not open_create_thread(page, section_id):
                raise RuntimeError("Не удалось открыть форму создания темы")

            if not check_logged_in(page):
                raise RuntimeError("Сессия форума недействительна, войди заново")

            if not fill_title(page, title):
                raise RuntimeError("Не найдено поле заголовка")

            if not fill_editor(page, body):
                raise RuntimeError("Не найден редактор текста")

            if not submit_thread(page):
                raise RuntimeError("Не удалось нажать кнопку создания темы")

            page.wait_for_timeout(3000)
            result_url = detect_thread_url(page)

            if not result_url or "/threads/" not in result_url:
                raise RuntimeError("Тема, возможно, не создана: ссылка не найдена")

        except Exception as exception:
            error = str(exception)

        browser.close()

    if error:
        print("Ошибка:", error)
        send_result({"ok": False, "error": error})
        return

    print("Опубликовано:", result_url)
    send_result({"ok": True, "url": result_url})


if __name__ == "__main__":
    main()
