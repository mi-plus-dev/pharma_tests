"""Run against the locally served app using a fresh browser context."""
import argparse
from playwright.sync_api import expect, sync_playwright


def verify(browser, url):
    context = browser.new_context(service_workers="block", viewport={"width":360, "height":740})
    context.add_init_script("localStorage.setItem('pharma_tour_session_v1','1')")
    context.route("**/profile-config.js", lambda route: route.fulfill(content_type="text/javascript",
                  body="const profileServer={url:'',publishableKey:''};"))

    def launch():
        tab = context.new_page()
        tab.goto(url)
        return tab

    page = launch()
    expect(page.get_by_role("heading", name="Создать профиль")).to_be_visible()
    page.get_by_role("button", name="Продолжить без профиля").click()
    expect(page.get_by_role("dialog")).to_have_count(0)
    page.get_by_role("button", name="Тесты", exact=True).click()
    page.get_by_role("button", name="II семестр", exact=True).click()
    page.locator("[data-mode=semWrite]").click()
    page.locator("#f-latin").fill("Exempli")
    page.reload()
    expect(page.locator("#f-latin")).to_have_value("Exempli")
    expect(page.get_by_role("dialog")).to_have_count(0)
    run = page.evaluate("cur().runId")
    page.close()
    page = launch()
    modal = page.get_by_role("dialog")
    expect(modal).to_contain_text("II семестр · Впиши сам")
    expect(modal).to_contain_text("Вопрос 1 из")
    modal.get_by_role("button", name="Позже").click()
    expect(page.get_by_role("heading", name="Рецепты")).to_be_visible()
    page.get_by_role("button", name="Тесты", exact=True).click()
    page.locator("#backBtn").click()
    expect(modal).to_have_count(0)
    page.close()
    page = launch()
    page.get_by_role("button", name="Продолжить", exact=True).click()
    expect(page.locator("#f-latin")).to_have_value("Exempli")
    assert page.evaluate("[cur().runId,semIdx]") == [run,1]

    # Old sessions have no timestamp or run id. A reset in another tab must still win.
    page.evaluate("""() => {go('menu'); const all=semRead('semWrite');
      delete all[1].updatedAt; delete all[1].runId; store.set(KEYS.semWrite,all);}""")
    page.reload()
    expect(page.get_by_role("dialog")).to_contain_text("II семестр")
    page.evaluate("semDrop(1)")
    page.get_by_role("button", name="Продолжить", exact=True).click()
    expect(page.get_by_role("heading", name="Рецепты")).to_be_visible()
    page.reload()
    expect(page.get_by_role("dialog")).to_have_count(0)

    page.evaluate("""()=>{
      for(const m of ['write','quiz']){
        const s=newSession(m);s.pos=1;s.furthest=1;saveSession(s);
        const saved=store.get(KEYS[m]);saved.updatedAt=m==='quiz'?2:1;store.set(KEYS[m],saved);
      }
    }""")
    page.reload()
    expect(page.get_by_role("dialog")).to_contain_text("Экзамен · Тест")
    page.get_by_role("button", name="Продолжить", exact=True).click()
    assert page.evaluate("mode==='quiz' && cur().pos===1")
    page.evaluate("""()=>{const s=cur();s.pos=s.order.length;saveSession(s);go('menu');store.del(KEYS.write);}""")
    page.reload()
    expect(page.get_by_role("dialog")).to_have_count(0)

    page.get_by_role("button", name="Тесты", exact=True).click()
    page.get_by_role("button", name="II семестр", exact=True).click()
    page.locator("[data-mode=semWrite]").click()
    page.locator("#f-latin").fill("Exempli")
    page.close()
    page = launch()
    modal = page.get_by_role("dialog")
    expect(modal).to_contain_text("II семестр · Впиши сам")
    modal.get_by_role("button", name="Больше не спрашивать").click()
    expect(modal).to_have_count(0)
    page.reload()
    expect(page.get_by_role("heading", name="Рецепты")).to_be_visible()
    expect(modal).to_have_count(0)
    page.get_by_role("button", name="Тесты", exact=True).click()
    page.get_by_role("button", name="II семестр", exact=True).click()
    page.get_by_role("button", name="Впиши сам").click()
    expect(page.locator("#f-latin")).to_have_value("Exempli")
    page.close()
    page = launch()
    expect(page.get_by_role("heading", name="Рецепты")).to_be_visible()
    expect(page.get_by_role("dialog")).to_have_count(0)
    context.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--browser", choices=("chromium","webkit"), default="chromium")
    parser.add_argument("--executable")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = getattr(pw,args.browser).launch(executable_path=args.executable)
        verify(browser,args.url)
        print(f"PASS {args.browser}: resume, later, reload, legacy data, recent test, reset, completion and opt-out")
        browser.close()
