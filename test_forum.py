import os
from playwright.sync_api import sync_playwright

COOKIE = os.environ.get("FORUM_COOKIE", "").strip()
MARKS = ["решите короткую задачу", "automated protection", "проверяем ваш браузер"]

SECTIONS = {
    "1471": "Жалобы на админов",
    "1472": "Жалобы на гос.орг",
    "1473": "Жалобы на игроков",
    "1474": "Жалобы на бандитов",
    "1475": "Жалобы на мафию",
    "1476": "Жалобы на лидеров",
    "1477": "Нон-рп разводы",
    "1535": "Опры слётов",
    "1544": "Нарушение фам. варов",
    "1709": "Амнистии",
    "1976": "Опры Мираж",
}

with sync_playwright() as p:
    browser = p.chromium.launch(
        headless=False,
        args=["--disable-blink-features=AutomationControlled"],
    )
    context = browser.new_context(
        locale="ru-RU",
        viewport={"width": 1280, "height": 900},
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
        print("Cookie входа добавлен")
    else:
        print("Без cookie, читаю как гость")

    page = context.new_page()
    first = True

    for section_id, name in SECTIONS.items():
        url = "https://forum.arizona-rp.com/forums/" + section_id + "/"

        try:
            page.goto(url, wait_until="domcontentloaded", timeout=60000)
        except Exception as error:
            print(section_id, name, "ОШИБКА:", error)
            continue

        for _ in range(12 if first else 3):
            page.wait_for_timeout(4000)
            body = page.inner_text("body").lower()
            if not any(mark in body for mark in MARKS):
                break

        first = False

        links = page.locator('a[href*="/threads/"]')
        count = links.count()

        print("=" * 60)
        print(section_id, name, "THREADS:", count)

        for i in range(min(count, 5)):
            title = links.nth(i).inner_text().strip().replace("\n", " ")[:90]
            print("   ", title, "|", links.nth(i).get_attribute("href"))

        if count == 0:
            page.screenshot(path="fail_" + section_id + ".png", full_page=True)
            print("   ТЕКСТ:", page.inner_text("body")[:600].replace("\n", " "))

    browser.close()
