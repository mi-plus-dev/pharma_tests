"""Check theme switching on the home screen and nested prescription examples."""
import argparse

from playwright.sync_api import expect, sync_playwright


def verify(browser, url):
    page = browser.new_page(viewport={"width": 390, "height": 820}, service_workers="block")
    page.goto(url)
    page.get_by_role("button", name="Продолжить без профиля").click()
    page.get_by_role("button", name="Тёмная тема").click()
    guide = page.get_by_role("button", name="Как писать рецепты")
    guide.hover()
    expect(guide).to_have_css("box-shadow", "none")
    guide.click()
    first_step = page.locator(".ht-step").first
    example = first_step.locator(".blank")
    expect(first_step).to_be_visible()
    expect(example).to_be_visible()
    shadowed = page.locator("body *").evaluate_all("""elements => elements
        .filter(el => [null, '::before', '::after'].some(pseudo =>
            getComputedStyle(el, pseudo).boxShadow !== 'none'))
        .map(el => el.tagName + '.' + el.className)""")
    assert not shadowed, shadowed
    page.get_by_role("button", name="Меню", exact=True).click()
    page.get_by_role("button", name="Светлая тема").click()
    guide.click()
    expect(first_step).not_to_have_css("box-shadow", "none")
    expect(example).not_to_have_css("box-shadow", "none")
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
