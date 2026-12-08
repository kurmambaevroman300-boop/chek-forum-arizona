import os
import json
import urllib.parse
import urllib.request

from playwright.sync_api import sync_playwright

WORKER_BASE = os.environ.get("WORKER_BASE", "").rstrip("/")
CONFIG_KEY = os.environ.get("CONFIG_KEY", "").strip()
CODE = os.environ.get("LOGIN_CODE", "").strip()

LOGIN_URL = "https://forum.arizona-rp.com/login/"
COOKIE_NAME = "xf_user"
MARKS = [
    "решите короткую задачу",
    "automated protection",
    "проверяем ваш браузер",
]


def job_url():
    return (
        WORKER_BASE
        + "/login-job?code="
        + urllib.parse.quote(CODE)
        + "&key="
        + urllib.parse.quote(CONFIG_KEY)
    )


def get_job():
    request = urllib.request.Request(
        job_url(),
        headers={"User-Agent": "ArizonaLogin/1.0"},
    )

    with urllib.request.urlopen(request, timeout=30) as response:
        return json.loads(response.read().decode("utf-8"))


def send_result(payload):
    data = json.dumps(payload).encode("utf-8")

    request = urllib.request.Request(
        job_url(),
        data=data,
        headers={
            "Content-Type": "application/json",
            "User-Agent": "ArizonaLogin/1.0",
        },
    )

    try:
        with urllib.request.urlopen(request, timeout=30) as response:
            return response.read().decode("utf-8")
    except Exception as error:
        print("Не удалось отправить результат:", error)
        return ""


def pass_antibot(page):
    for _ in range(12):
        page.wait_for_timeout(3500)

        try:
            body = page.inner_text("body").lower()
        except Exception:
            continue

        if not any(mark in body for mark in MARKS):
            return True

    return False


def main():
    if not WORKER_BASE or not CONFIG_KEY or not CODE:
        print("Нет WORKER_BASE, CONFIG_KEY или LOGIN_CODE.")
        return

    job = get_job()

    login = str(job.get("login", "")).strip()
    password = str(job.get("password", ""))

    if not login or not password:
        send_result({"ok": False, "error": "no creds"})
        print("В задаче нет логина или пароля.")
        return

    print("Вхожу на форум под:", login)

    xf_user = ""
    error_text = ""

    with sync_playwright() as playwright:
        browser = playwright.chromium.launch(
            headless=False,
            args=["--disable-blink-features=AutomationControlled"],
        )

        context = browser.new_context(
            locale="ru-RU",
            viewport={"width": 1280, "height": 900},
            user_agent=(
                "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
                "AppleWebKit/537.36 (KHTML, like Gecko) "
                "Chrome/131.0.0.0 Safari/537.36"
            ),
        )

        page = context.new_page()

        try:
            page.goto(
                LOGIN_URL,
                wait_until="domcontentloaded",
                timeout=60000,
            )

            pass_antibot(page)

            page.fill('input[name="login"]', login)
            page.fill('input[name="password"]', password)

            remember = page.locator('input[name="remember"]')

            if remember.count() > 0:
                try:
                    remember.first.check()
                except Exception:
                    pass

            submit = page.locator(
                'form button[type="submit"], '
                'button.button--icon--login, '
                'input[type="submit"]'
            )

            if submit.count() > 0:
                submit.first.click(timeout=10000)
            else:
                page.press('input[name="password"]', "Enter")

            page.wait_for_timeout(7000)
            pass_antibot(page)

            body = ""

            try:
                body = page.inner_text("body").lower()
            except Exception:
                pass

            if "неверный пароль" in body or "incorrect password" in body:
                error_text = "Неверный логин или пароль."

        except Exception as exception:
            error_text = "form: " + str(exception)

        try:
            for cookie in context.cookies():
                if cookie.get("name") == COOKIE_NAME:
                    xf_user = cookie.get("value", "")
                    break
        except Exception as exception:
            error_text = error_text or str(exception)

        browser.close()

    if xf_user:
        print("Вход выполнен, cookie получен.")

        send_result({
            "ok": True,
            "cookie": xf_user,
            "cookie_name": COOKIE_NAME,
            "login": login,
        })
        return

    print("Вход не выполнен:", error_text or "cookie не найден")

    send_result({
        "ok": False,
        "error": error_text or "cookie не найден",
    })


if __name__ == "__main__":
    main()
