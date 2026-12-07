from playwright.sync_api import sync_playwright

URL = "https://forum.arizona-rp.com/categories/3794/"
MARKS = ["решите короткую задачу", "automated protection", "проверяем ваш браузер"]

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
    page = context.new_page()
    page.goto(URL, wait_until="domcontentloaded", timeout=60000)

    for i in range(12):
        page.wait_for_timeout(5000)
        text = page.inner_text("body").lower()
        blocked = any(mark in text for mark in MARKS)
        print("Проверка", i + 1, "блок:", blocked)
        if not blocked:
            break

    page.screenshot(path="forum.png", full_page=True)

    links = page.locator('a[href*="/threads/"]')
    count = links.count()
    print("THREADS:", count)

    for i in range(min(count, 10)):
        print(links.nth(i).inner_text().strip()[:100], "|", links.nth(i).get_attribute("href"))

    print("----- ТЕКСТ СТРАНИЦЫ -----")
    print(page.inner_text("body")[:1500])

    browser.close()
