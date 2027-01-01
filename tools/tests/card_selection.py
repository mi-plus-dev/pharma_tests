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


def native_touch(page, target, distance, *, hold=False, dy=0):
    box = target.bounding_box()
    x, y = box["x"] + box["width"] / 2, box["y"] + box["height"] / 2
    session = page.context.new_cdp_session(page)
    try:
        session.send("Input.dispatchTouchEvent", {"type":"touchStart", "touchPoints":[{"x":x, "y":y}]})
        if hold:
            page.wait_for_timeout(650)
        for step in range(1,7):
            session.send("Input.dispatchTouchEvent", {"type":"touchMove", "touchPoints":[{"x":x+distance*step/6, "y":y+dy*step/6}]})
        if dy:
            page.wait_for_timeout(120)  # Stop before release so momentum doesn't affect the next gesture.
        session.send("Input.dispatchTouchEvent", {"type":"touchEnd", "touchPoints":[]})
        page.wait_for_timeout(225)
    finally:
        session.detach()


def verify_study_swipes(page, chromium):
    page.set_viewport_size({"width": 360, "height": 660})
    pos = page.evaluate("""() => {
        cards.pos = DB.findIndex(d => d[0] === 'Сальбутамол');
        render();
        return cards.pos;
    }""")
    assert pos > 0
    card = page.locator(".card-study")
    recipe = card.locator(".rxd .v").first
    swipe = native_touch if chromium else drag
    # Native scrolling in either nested prescription container used to cancel the swipe.
    swipe(page, recipe, -100)
    assert page.evaluate("cards.pos") == pos + 1
    swipe(page, card.locator(".blank"), 100)
    assert page.evaluate("cards.pos") == pos
    if chromium:
        native_touch(page, recipe, 10, dy=-105)
        assert page.evaluate("[scrollY > 0, cards.pos]") == [True, pos]
    page.evaluate("scrollTo({top:document.body.scrollHeight,behavior:'instant'})")
    assert page.evaluate("scrollY") > 0
    swipe(page, card.locator(".fact").last, -100)
    assert page.evaluate("[cards.pos, scrollY]") == [pos + 1, 0]
    # Even during the entry animation the next short flick must reach the new card.
    positions = page.evaluate("""() => [-36, -36, 36].map(dx => {
        const card = document.querySelector('.card-study');
        const send = (type, x) => card.dispatchEvent(new PointerEvent(type, {
            bubbles:true, pointerId:33, pointerType:'touch', isPrimary:true, clientX:x, clientY:220
        }));
        send('pointerdown', 165);
        send('pointerup', 165 + dx);
        return cards.pos;
    })""")
    assert positions == [pos + 2, pos + 3, pos + 2], positions
    page.set_viewport_size({"width": 390, "height": 820})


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
    # Start another swipe while the new question is still sliding into view.
    offsets = quiz.evaluate("""async first => {
      const frame = () => new Promise(requestAnimationFrame);
      function send(card, type, x) {
        card.dispatchEvent(new PointerEvent(type, {bubbles:true, pointerId:31,
          pointerType:'touch', isPrimary:true, clientX:x, clientY:160}));
      }
      send(first,'pointerdown',240);
      send(first,'pointermove',140);
      send(first,'pointerup',140);
      for(let i=0; first.isConnected && i<90; i++) await frame();
      const card = document.querySelector('.card-choice');
      send(card,'pointerdown',240);
      const offsets = [];
      for(const x of [210,180,140]){
        send(card,'pointermove',x);
        await frame();
        offsets.push(new DOMMatrix(getComputedStyle(card).transform).m41);
      }
      send(card,'pointerup',140);
      return offsets;
    }""")
    assert offsets == [-30, -60, -100], offsets
    page.wait_for_function("cur().pos === 2", timeout=2000)
    swipe = native_touch if chromium else drag
    swipe(page, quiz.locator(".drug-name"), 100)
    assert page.evaluate("cur().pos") == 1
    page.wait_for_timeout(250)
    # Both ends of the card follow the finger, including after a pause on an option.
    option = quiz.locator(".opt").first
    pointer = dict(pointerType="touch", isPrimary=True, pointerId=32, clientX=230, clientY=180)
    option.dispatch_event("pointerdown", pointer)
    page.wait_for_timeout(420)
    option.dispatch_event("pointermove", {**pointer, "clientX":110})
    shifts = quiz.evaluate("""card => {
      const matrix = new DOMMatrix(getComputedStyle(card).transform);
      return [-300,300].map(y => matrix.transformPoint({x:0,y}).x);
    }""")
    assert shifts == [-120, -120], shifts
    option.dispatch_event("pointercancel", pointer)
    page.wait_for_timeout(250)
    assert page.evaluate("cur().pos") == 1
    assert quiz.evaluate("card => getComputedStyle(card).transform") == "none"
    swipe(page, option, -90, hold=True)
    assert page.evaluate("cur().pos") == 2
    expect(quiz.locator(".is-selected")).to_have_count(0)
    # A short flick may arrive without an intermediate pointermove.
    option.dispatch_event("pointerdown", pointer)
    option.dispatch_event("pointerup", {**pointer, "clientX":310})
    page.wait_for_function("cur().pos === 1", timeout=2000)
    expect(quiz.locator(".is-selected")).to_have_count(0)
    option.click()
    expect(quiz.locator(".is-selected")).to_have_count(1)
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
    verify_study_swipes(page, chromium)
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
        shifts = target.evaluate("""(node, path) => {
          const start = path[0] > 0 ? 110 : 270;
          const send = (type, x) => node.dispatchEvent(new PointerEvent(type, {
            bubbles:true, pointerId:41, pointerType:'touch', isPrimary:true,
            clientX:start+x, clientY:350
          }));
          send('pointerdown', 0);
          const origin = node.getBoundingClientRect().x;
          const shifts = path.map(x => {
            send('pointermove', x);
            return Math.round(node.getBoundingClientRect().x - origin);
          });
          send('pointerup', path[path.length-1]);
          return shifts;
        }""", path)
        assert shifts == path, shifts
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
