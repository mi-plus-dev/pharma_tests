"""Check the shared feedback form with mocked database requests."""
import argparse
import re
from urllib.parse import urljoin

from playwright.sync_api import expect, sync_playwright


def verify(browser, url):
    page = browser.new_page(viewport={"width": 320, "height": 720}, service_workers="block",
                            reduced_motion="reduce")
    page.route("**/profile-config.js", lambda route: route.fulfill(
        content_type="application/javascript", body="const profileServer={url:'',publishableKey:''};"
    ))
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
        expect(page.locator("#fbContext")).not_to_contain_text(section)
        expect(page.locator("#fbContext")).not_to_contain_text(version)
        expect(page.locator("#fbContext")).not_to_contain_text(page.evaluate("FEEDBACK_BROWSER"))

    assert page.evaluate("feedbackBrowser('Mozilla/5.0 (Linux; Android 10; K) Chrome/158.0.0.0 Mobile')") == "Chrome 158.0.0.0 · Android"
    check_form("профиль")
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Продолжить без профиля").click()
    page.evaluate("Object.values(TOURS).forEach(t => store.set(t.key,true))")
    expect(page.locator("#feedbackBtn")).to_be_hidden()
    page.get_by_role("button", name="Предложения по улучшению").click()
    expect(page.locator("#fbContext")).not_to_contain_text("Главная")
    page.evaluate("""() => {
        window.posts=[];
        profileAuth.studyRpc=async (method,data)=>{
          if(method!=='send_feedback') throw Error();
          posts.push(data);
          if(posts.length===2) throw Error();
          return true;
        };
    }""")
    send.click()
    expect(page.locator("#fbMsg")).to_be_visible()
    assert not page.evaluate("posts")
    page.keyboard.press("Escape")
    page.get_by_role("button", name="Рейтинг", exact=True).click()
    page.locator('[data-rank-metric="tests"]').click()
    check_form("Рейтинг — Тесты")
    message = "Ошибка в рейтинге #1 & 2"
    field.fill(message)
    send.click()
    expect(page.locator("#sheetTitle")).to_have_text("Спасибо!")
    posts=page.evaluate("posts")
    assert posts[0]["message"] == message and posts[0]["section"] == "Рейтинг — Тесты"
    assert posts[0]["version"] == version
    assert re.search(r"(Chrome|Safari) [0-9]", posts[0]["browser"]), posts[0]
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
    expect(page.locator("#fbMsg")).to_be_visible()
    expect(field).to_have_value(message)
    send.click()
    expect(page.locator("#sheetTitle")).to_have_text("Спасибо!")
    posts=page.evaluate("posts")
    assert posts[1]==posts[2] and posts[1]["section"]=="I семестр: впиши сам"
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
