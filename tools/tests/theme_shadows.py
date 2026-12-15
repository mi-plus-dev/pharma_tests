"""Check theme switching in the profile and nested prescription examples."""
import argparse

from playwright.sync_api import expect, sync_playwright


def verify(browser, url):
    page = browser.new_page(viewport={"width": 390, "height": 820}, service_workers="block")
    page.route("**/profile-config.js", lambda route: route.fulfill(
        content_type="application/javascript", body="const profileServer={url:'',publishableKey:''};"
    ))
    page.goto(url)
    page.get_by_role("button", name="Продолжить без профиля").click()

    def check_menu_icon(theme):
        button = page.get_by_role("button", name="Тесты", exact=True)
        icon = button.locator(".menu-icon")
        arrow = button.locator(".menu-arrow")
        expect(icon.locator(".menu-ring-light, .menu-ring-dark")).to_have_count(0)
        expect(arrow.locator("path")).to_be_visible()
        expect(icon.locator(".menu-glyph")).to_have_attribute("href", "icons/navigation.svg#home-tests")
        expect(arrow.locator(".menu-ring-" + theme)).to_be_visible()
        other = "light" if theme == "dark" else "dark"
        expect(arrow.locator(".menu-ring-" + other)).to_be_hidden()

    feedback = page.get_by_role("button", name="Предложения по улучшению")
    expect(feedback).to_have_css("text-decoration-line", "underline")
    feedback.click()
    expect(page.get_by_role("dialog")).to_contain_text("Предложения по улучшению")
    page.keyboard.press("Escape")
    tour = page.get_by_role("button", name="Показать обучение")
    expect(tour).to_have_count(0)
    page.get_by_role("button", name="Профиль", exact=True).click()
    page.get_by_role("radio", name="Тёмная").check()
    page.reload()
    expect(page.get_by_role("radio", name="Тёмная")).to_be_checked()
    page.evaluate("store.set(TOURS.myrx.key,true);store.set(TOURS.session.key,true)")
    tour.click()
    expect(page.locator(".profile-tour [role=status]")).to_contain_text("Подсказки появятся")
    assert page.evaluate("!store.has(TOURS.myrx.key) && !store.has(TOURS.session.key)")
    page.get_by_role("button", name="Главная", exact=True).click()
    check_menu_icon("dark")
    guide = page.get_by_role("button", name="Как писать рецепты")
    guide.hover()
    expect(guide).to_have_css("box-shadow", "none")
    guide.click()
    first_step = page.locator(".ht-step").first
    example = first_step.locator(".blank")
    expect(first_step).to_be_visible()
    expect(example).to_be_visible()
    expect(example).to_have_css("border-top-width", "0px")
    shadowed = page.locator("body *").evaluate_all("""elements => elements
        .filter(el => [null, '::before', '::after'].some(pseudo =>
            getComputedStyle(el, pseudo).boxShadow !== 'none'))
        .map(el => el.tagName + '.' + el.className)""")
    assert not shadowed, shadowed
    page.get_by_role("button", name="Меню", exact=True).click()
    page.get_by_role("button", name="Профиль", exact=True).click()
    page.get_by_role("radio", name="Светлая").check()
    page.get_by_role("button", name="Главная", exact=True).click()
    check_menu_icon("light")
    guide.click()
    expect(first_step).not_to_have_css("box-shadow", "none")
    expect(example).to_have_css("box-shadow", "none")
    expect(example).to_have_css("border-top-width", "2px")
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
