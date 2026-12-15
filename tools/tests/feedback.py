"""Check the shared feedback form without sending email or contacting FormSubmit."""
import argparse
import re
from urllib.parse import parse_qs, urljoin, urlsplit

from playwright.sync_api import expect, sync_playwright


def verify(browser, url):
    page = browser.new_page(viewport={"width": 320, "height": 720}, service_workers="block",
                            reduced_motion="reduce")
    page.route("**/profile-config.js", lambda route: route.fulfill(
        content_type="application/javascript", body="const profileServer={url:'',publishableKey:''};"
    ))
    posts = []

    def submit(route):
        posts.append(route.request.post_data_json)
        if len(posts) == 1:
            route.fulfill(json={"success": "true"}, headers={"Access-Control-Allow-Origin": "*"})
        else:
            route.abort()

    page.route("https://formsubmit.co/**", submit)
    page.add_init_script("""document.addEventListener('click', e => {
        if(e.target.closest('a[href^="mailto:"]')){
            e.preventDefault();
            window.mail = e.target.href;
        }
    }, true)""")
    page.goto(url)
    page.evaluate("document.fonts.ready")
    version = re.search(r"pharma-(v\d+)'", page.request.get(urljoin(url, "sw.js")).text())[1]
    button = page.get_by_role("button", name="Обратная связь", exact=True)
    field = page.locator("#fbText")
    send = page.locator('[data-act="feedbackSend"]')

    def check_form(section):
        expect(button).to_have_count(1)
        expect(button).to_have_css("background-color", "rgba(0, 0, 0, 0)")
        assert button.evaluate("""b => {
            const box = b.getBoundingClientRect();
            const top = document.querySelector('.topbar').getBoundingClientRect();
            return box.width >= 44 && box.height >= 44 && box.right <= top.right &&
                top.right - box.right <= 20 && [...document.querySelectorAll(
                    '#backBtn:not([hidden]), #topSub:not([hidden]), #view h1:not(.sr-only)'
                )].every(el => {
                    const r = el.getBoundingClientRect();
                    return r.bottom <= box.top || r.top >= box.bottom || r.right <= box.left ||
                        (el.matches('h1') && r.right - parseFloat(getComputedStyle(el).paddingRight) <= box.left);
                });
        }""")
        button.click()
        expect(field).to_be_visible()
        expect(page.locator("#fbContext")).to_contain_text(section)
        expect(page.locator("#fbContext")).to_contain_text(version)

    check_form("профиль")
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Продолжить без профиля").click()
    page.evaluate("Object.values(TOURS).forEach(t => store.set(t.key,true))")
    expect(page.locator("#feedbackBtn")).to_be_hidden()
    page.get_by_role("button", name="Предложения по улучшению").click()
    expect(page.locator("#fbContext")).to_contain_text("Главная")
    send.click()
    expect(page.locator("#fbMsg")).to_be_visible()
    assert not posts
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Рейтинг", exact=True).click()
    page.locator('[data-rank-metric="tests"]').click()
    check_form("Рейтинг — Тесты")
    message = "Ошибка в рейтинге #1 & 2"
    field.fill(message)
    send.click()
    expect(page.locator("#sheetTitle")).to_have_text("Спасибо!")
    assert posts[0]["message"] == message and posts[0]["Раздел"] == "Рейтинг — Тесты"
    assert posts[0]["Версия приложения"] == version
    assert re.search(r"(Chrome|Safari) [0-9]", posts[0]["Браузер"]), posts[0]
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Главная", exact=True).click()
    page.get_by_role("button", name="Тесты", exact=True).click()
    check_form("Тесты")
    page.keyboard.press("Escape")
    page.locator('[data-act="openSemTest"]').first.click()
    page.locator('[data-act="openSem"][data-mode="semWrite"]').click()
    check_form("I семестр: впиши сам")
    field.fill(message)
    send.click()
    page.wait_for_function("!!window.mail")
    body = parse_qs(urlsplit(page.evaluate("window.mail")).query)["body"][0]
    assert body.startswith(message + "\n\n")
    for key in ("Раздел", "Версия приложения", "Браузер"):
        assert f"{key}: {posts[1][key]}" in body
    expect(field).to_have_value(message)
    page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    parser.add_argument("--executable")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = getattr(pw, args.browser).launch(executable_path=args.executable)
        verify(browser, args.url)
        browser.close()
