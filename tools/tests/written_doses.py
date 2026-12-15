"""Run against a local Pharma server with Playwright, e.g. python tools/tests/written_doses.py http://localhost:8000."""
import argparse
from playwright.sync_api import sync_playwright, expect


def verify(page, url):
    errors = []
    page.on("pageerror", lambda exc: errors.append(str(exc)))
    page.add_init_script("localStorage.setItem('pharma_tour_session_v1','1')")
    page.goto(url)
    page.get_by_role("button", name="Продолжить без профиля").click()

    # The reference length sets the limit, even with missing or extra letters.
    latin_cases = [
        ("", "Mesatoni", 0), ("Tab. Mesatoni", "Mesatoni", 1),
        ("Mesatani", "Mesatoni", 2), ("Masatani", "Mesatoni", 0),
        ("Mesatoniab", "Mesatoni", 0), ("Meastoni", "Mesatoni", 2),
        ("Labatalali", "Labetaloli", 2), ("Labatalala", "Labetaloli", 0),
        ("xxcdefghi", "abcdefghi", 2), ("xxxdefghi", "abcdefghi", 0),
        ("cdefghi", "abcdefghi", 2), ("defghi", "abcdefghi", 0),
        ("badcefghi", "abcdefghi", 2), ("abcedfgh", "abcdefghi", 2),
    ]
    for answer, key, expected in latin_cases:
        assert page.evaluate("([u,k]) => latinMatch(u,k)", [answer, key]) == expected, (answer, key)

    cases = [
        ("0,001", "0,001 таб.", True), ("0.001", "0,001 г", True),
        ("1", "1 мл", False), ("1", "1 г", True), ("1", "1 мг", False),
        ("1 мл", "1 мл", True), ("1 мг", "1 мг", True),
        ("5 10 мл", "5% 10 мл", False), ("5 10 мл", "5 г 10 мл", True),
        ("1 мг", "1 г", False), ("1%", "1 г", False), ("1 мл", "1 г", False),
        (" −1", "1 г", False), ("  - 1 г", "1 г", False), ("+1 г", "1 г", False),
        ("2 мл 5%", "2% 5 мл", False), ("2% -5 мл", "2% 5 мл", False),
        ("2%", "2% 5 мл", False), ("2 ЕД 5 мл", "2 ЕД/мл 5 мл", False),
        ("аэрозоль", "2 г/доза, аэрозоль 5 мл", False),
        ("2 мг", "2 таб.", False), ("2 мл", "2 мг/мл", False),
        ("5 10", "5% 10 мл", True), ("2, 5% — 5 ml", "2.5% 5 мл", True),
        ("1 гр.", "1,0 г (пор. д/р-ра)", True), ("0.5 г", "0,5; 0,25 таб.", True),
        ("1.500 IU", "1 500 МЕ", True), ("1.500 g", "1500 г", False),
        ("1 ED/ml 5 ml", "1 МЕ/мл 5 мл", True),
    ]
    for answer, key, expected in cases:
        assert page.evaluate("([u,k]) => isCloseMatch(u,k,true)", [answer, key]) == expected, (answer, key)
    failures = page.evaluate("""() => DB.slice(0, BASE_LEN).filter(d => {
      const shown = RX_DATA[d[0]]?.[0][0].match(/\\d.*$/)?.[0];
      return !shown || ![d[1], shown, ...rxSegments(d[1])].every(v => isCloseMatch(v, d[1], true));
    }).map(d => d[0])""")
    assert not failures, failures

    page.get_by_role("button", name="Тесты", exact=True).click()
    page.get_by_role("button", name="I семестр", exact=True).click()
    page.locator("[data-mode=semWrite]").click()
    expect(page.get_by_text("Масса в граммах, без «г»", exact=True)).to_be_visible()
    expect(page.locator(".wr-chip")).to_have_text(["%", "мл", "МЕ"])
    for valid in (False, True):
        name, dose, _, group, latin, *_ = page.evaluate("cur().order[cur().pos]")
        page.locator("#f-latin").fill(latin)
        page.locator("#f-dose").fill(dose if valid else "−" + dose)
        page.locator("#f-group").fill(group)
        page.locator("#primary").click()
        expect(page.locator(".wr-back .blank")).to_be_visible()
        comparison = page.locator(".wr-compare")
        expect(comparison.locator("thead th")).to_have_text(["Ваш ответ", "Правильно"])
        expect(comparison.locator("tbody th")).to_have_text(["Латынь", "Концентрация", "Группа"])
        expect(comparison.locator("td:nth-child(2)")).to_have_text(
            [latin, dose, page.evaluate("grpText(cur().order[cur().pos])")]
        )
        dose_row = comparison.locator("tbody").nth(1)
        expect(dose_row).to_have_class("wr-correct" if valid else "wr-incorrect")
        colors = dose_row.locator("td:not([colspan])").evaluate_all(
            "cells => cells.map(cell => getComputedStyle(cell).backgroundColor)"
        )
        assert colors[0] != colors[1] and colors[1] == "rgba(0, 0, 0, 0)", colors
        expect(dose_row.locator(".wr-given")).to_have_text(dose if valid else "−" + dose)
        expect(dose_row.locator(".wr-mark")).to_have_attribute("aria-label", "Верно" if valid else "Неверно")
        assert page.evaluate("cur().state[cur().pos].doseOk") == valid, name
        page.reload()
        expect(page.locator(".wr-back")).to_be_visible()
        assert page.evaluate("cur().state[cur().pos].correct") == valid, name
        if not valid:
            # Previously graded responses keep their original result after the app updates.
            page.evaluate("""() => {
              const s = cur(); Object.assign(s.state[s.pos], {v:4, doseOk:true, correct:true}); saveSession(s);
            }""")
            page.reload()
            expect(page.locator(".wr-back")).to_be_visible()
            assert page.evaluate("cur().state[cur().pos].correct")
            page.locator("#primary").click()

    for name in ("Баралгин", "Диазепам"):
        draft = page.evaluate("""name => {
          const r = myrxBlankDraft(); myrxFill(r, DB_BY_NAME.get(name)); return r;
        }""", name)
        assert draft["form"] == "amp" and draft["vol"] and draft["dose"].endswith("%"), name
        assert draft["signa"] and "внутрь" not in draft["route"], name
    assert not errors, errors


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    parser.add_argument("--executable")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = getattr(pw, args.browser).launch(executable_path=args.executable)
        page = browser.new_page(reduced_motion="reduce", **pw.devices["iPhone 13" if args.browser == "webkit" else "Pixel 7"])
        verify(page, args.url)
        print(f"PASS {args.browser}: grading, catalogue, saved results, recipe forms")
        browser.close()
