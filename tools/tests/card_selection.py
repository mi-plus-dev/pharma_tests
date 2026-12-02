"""Check text selection and swipe navigation in a locally served Pharma release."""
import argparse
from playwright.sync_api import expect, sync_playwright


def drag(page, target, distance, *, hold=False):
    # WebKit's Playwright driver lacks touch-move injection. Exercise its pointer handlers.
    box = target.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    pointer = dict(pointerType="touch", isPrimary=True, pointerId=31, clientX=x, clientY=y)
    target.dispatch_event("pointerdown", pointer)
    if hold:
        page.wait_for_timeout(500)
    target.dispatch_event("pointermove", {**pointer, "clientX": x + distance})
    target.dispatch_event("pointerup", {**pointer, "clientX": x + distance})
    page.wait_for_timeout(225)


def native_touch(page, target, distance, *, hold=False):
    box = target.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    session = page.context.new_cdp_session(page)
    try:
        session.send("Input.dispatchTouchEvent", {"type":"touchStart", "touchPoints":[{"x":x, "y":y}]})
        if hold:
            page.wait_for_timeout(650)
        for step in range(1,7):
            session.send("Input.dispatchTouchEvent", {"type":"touchMove", "touchPoints":[{"x":x+distance*step/6, "y":y}]})
        session.send("Input.dispatchTouchEvent", {"type":"touchEnd", "touchPoints":[]})
        page.wait_for_timeout(225)
    finally:
        session.detach()


def verify(page, url, chromium):
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.add_init_script("delete Object.hasOwn;localStorage.setItem('pharma_tour_session_v1','1')")
    page.route("**/profile-config.js", lambda route: route.fulfill(content_type="text/javascript",
               body="const profileServer={url:'',publishableKey:''};"))
    page.goto(url)
    page.get_by_role("button", name="Продолжить без профиля").click()
    page.get_by_role("button", name="Карточки", exact=True).click()
    page.get_by_role("button", name="Все карточки").click()
    card = page.locator("article[data-swipe]")
    title = card.locator(".drug-name")
    assert title.evaluate("e=>getComputedStyle(e).userSelect!=='none'")
    drag(page, title, -100)
    assert page.evaluate("cards.pos") == 1
    drag(page, title, 100, hold=True)
    assert page.evaluate("cards.pos") == 1
    title.dblclick()
    selected = page.evaluate("String(getSelection())")
    assert selected.strip()
    drag(page, title, 100)
    assert page.evaluate("cards.pos") == 1
    assert page.evaluate("String(getSelection())") == selected
    page.evaluate("getSelection().removeAllRanges()")
    drag(page, title, 100)
    assert page.evaluate("cards.pos") == 0
    if chromium:
        native_touch(page, title, -105)
        assert page.evaluate("cards.pos") == 1
        native_touch(page, title, 105, hold=True)
        assert page.evaluate("cards.pos") == 1
        page.evaluate("getSelection().removeAllRanges()")
    page.evaluate("go('write')")
    name = page.locator("#f-latin")
    name.fill("Labetaloli")
    name.evaluate("e=>e.setSelectionRange(1,5)")
    drag(page, name, -100)
    assert page.evaluate("cur().pos") == 0
    assert name.evaluate("e=>e.value.slice(e.selectionStart,e.selectionEnd)") == "abet"
    drag(page, card, -100)
    assert page.evaluate("cur().pos") == 0
    name.evaluate("e=>e.setSelectionRange(e.value.length,e.value.length)")
    drag(page, name, -100, hold=True)
    assert page.evaluate("cur().pos") == 0
    expect(name).to_be_focused()

    swipe = native_touch if chromium else drag
    swipe(page, name, -100)
    assert page.evaluate("cur().pos") == 1
    expect(name).not_to_be_focused()
    expect(name).to_have_value("")

    # A browser can keep the input focused when its keyboard is dismissed.
    name.fill("Secundi")
    swipe(page, card.locator(".drug-name"), 100)
    assert page.evaluate("cur().pos") == 0
    expect(name).not_to_be_focused()
    expect(name).to_have_value("Labetaloli")
    page.reload()
    expect(name).to_have_value("Labetaloli")
    assert not errors, errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    parser.add_argument("--executable")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = getattr(pw,args.browser).launch(executable_path=args.executable)
        page = browser.new_page(service_workers="block", viewport={"width":390,"height":820},has_touch=True)
        verify(page,args.url,args.browser=="chromium")
        print(f"PASS {args.browser}: selection, hold, input swipes, focus, forward/back navigation and older startup API")
        browser.close()
