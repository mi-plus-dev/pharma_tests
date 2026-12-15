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


def mouse_drag(page, target, distance):
    box = target.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    page.mouse.move(x, y)
    page.mouse.down()
    page.mouse.move(x + distance, y, steps=5)
    page.mouse.up()
    page.wait_for_timeout(240)


def verify_desktop(page):
    page.set_viewport_size({"width": 1280, "height": 800})
    name = page.locator("#f-latin")
    name.click()
    page.keyboard.press("End")
    page.keyboard.press("ArrowLeft")
    assert name.evaluate("e=>e.selectionStart") == len("Labetaloli") - 1
    page.keyboard.press("Escape")
    page.keyboard.press("ArrowRight")
    assert page.evaluate("cur().pos") == 1
    page.locator("#f-dose").click()
    page.keyboard.press("ArrowLeft")
    expect(name).to_have_value("Labetaloli")
    expect(page.locator("#f-dose")).not_to_be_focused()

    mouse_drag(page, page.locator(".drug-name"), -52)
    assert page.evaluate("cur().pos") == 1
    assert not page.evaluate("String(getSelection())")
    mouse_drag(page, page.locator(".wr-lab").last, 52)
    assert page.evaluate("cur().pos") == 0
    mouse_drag(page, page.locator("#primary"), -52)
    assert page.evaluate("cur().pos") == 1
    mouse_drag(page, page.locator('[data-act="prev"]'), -52)
    assert page.evaluate("cur().pos") == 2
    mouse_drag(page, page.locator(".drug-name"), 30)
    assert page.evaluate("cur().pos") == 2
    page.locator('[data-act="prev"]').click()
    assert page.evaluate("cur().pos") == 1


def verify(page, url, chromium):
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.add_init_script("delete Object.hasOwn;localStorage.setItem('pharma_tour_session_v1','1')")
    page.route("**/profile-config.js", lambda route: route.fulfill(content_type="text/javascript",
               body="const profileServer={url:'',publishableKey:''};"))
    page.goto(url)
    page.get_by_role("button", name="Продолжить без профиля").click()
    page.get_by_role("button", name="Тесты", exact=True).click()
    page.get_by_role("button", name="I семестр", exact=True).click()
    page.locator("[data-mode=semQuiz]").click()
    quiz = page.locator(".card-choice")
    swipe = native_touch if chromium else drag
    swipe(page, quiz.locator(".opt").first, -100)
    assert page.evaluate("cur().pos") == 1
    page.wait_for_timeout(250)
    swipe(page, quiz.locator(".drug-name"), 100)
    assert page.evaluate("cur().pos") == 0
    expect(quiz.locator(".is-selected")).to_have_count(0)
    page.evaluate("go('menu')")
    page.get_by_role("button", name="Карточки", exact=True).click()
    page.get_by_role("button", name="Все карточки").click()
    card = page.locator("article[data-swipe]")
    title = card.locator(".drug-name")
    assert title.evaluate("e=>getComputedStyle(e).userSelect!=='none'")
    drag(page, title, -30)
    assert page.evaluate("cards.pos") == 0
    drag(page, title, -52)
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
    verify_desktop(page)
    # Reproduce a long drag and reversal on the checked answer, starting at “Проверка”.
    page.evaluate("""() => {
      jumpTo(1);
      Object.assign(cur().state[1].typed, {latin:'Test',group:'test',dose:'1'});
      check();
    }""")
    caption = page.locator(".wr-compare caption")
    caption.wait_for()
    page.wait_for_timeout(550)
    for path, expected in [([110,240,170,74], 1), ([-100,-230,-70], 1),
                           ([210,80,-60], 2), ([120,105], 1)]:
        target = caption if page.evaluate("cur().pos") == 1 else card
        frames = target.evaluate("""async (node, path) => {
          const start = path[0] > 0 ? 110 : 270;
          const send = (type, x) => node.dispatchEvent(new PointerEvent(type, {
            bubbles:true, pointerId:41, pointerType:'touch', isPrimary:true,
            clientX:start+x, clientY:350
          }));
          send('pointerdown', 0);
          const card = node.closest('[data-swipe]');
          const frames = [];
          for(const x of path){
            send('pointermove', x);
            await new Promise(requestAnimationFrame);
            const style = getComputedStyle(card);
            const m = new DOMMatrix(style.transform);
            frames.push([m.m41, Math.atan2(m.b,m.a)*180/Math.PI, Number(style.opacity)]);
          }
          send('pointerup', path[path.length-1]);
          return frames;
        }""", path)
        for x, (shift, tilt, opacity) in zip(path, frames, strict=True):
            assert shift == x and abs(tilt - x/28) < 0.01, frames
            assert abs(opacity - max(0.4, 1 - abs(x)/320)) < 0.001, frames
        page.wait_for_timeout(450)
        assert page.evaluate("cur().pos") == expected, path
    expect(caption).to_be_visible()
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
