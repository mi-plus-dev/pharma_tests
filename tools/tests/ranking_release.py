"""Run with Playwright, passing the previous and current static release directories."""
import argparse
import time
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.sync_api import expect, sync_playwright


class ReleaseServer(SimpleHTTPRequestHandler):
    def __init__(self, *args, root, **kwargs):
        super().__init__(*args, directory=root[0], **kwargs)

    def end_headers(self):
        self.send_header("Cache-Control", "no-store")
        super().end_headers()

    def log_message(self, *args):
        pass


def check_member_stats(page, values):
    expect(page.locator(".rank-profile-body dt")).to_have_text([
        "Верно написано рецептов", "Лучшая серия без ошибок",
        "Верно решено тестов", "Ошибочные ответы",
    ])
    expect(page.locator(".rank-profile-body dd")).to_have_text(values)
    assert page.evaluate("document.documentElement.scrollWidth <= innerWidth")


def local_ranking(browser, url):
    page = browser.new_page(service_workers="block", viewport={"width": 320, "height": 700})
    page.route("**/profile-config.js", lambda route: route.fulfill(content_type="text/javascript",
               body="const profileServer={url:'',publishableKey:''};"))
    page.goto(url)
    page.get_by_role("button", name="Продолжить без профиля").click()
    page.evaluate("""() => {
      // Correct choice, correct written, incorrect choice, incorrect written.
      for(const [name,flags] of [['Аня',[2,3,2,0,1]],['Миша',[2,0]],['Ева',[3,1]]]){
        const email=name+'@example.test';
        store.set(profileAuth.prefix+email,{name,email});
        flags.forEach((value,i)=>store.set(studyNamespace(email)+'run/'+i,['2026-12-01',value,i]));
      }
    }""")
    page.get_by_role("button", name="Рейтинг", exact=True).click()
    page.locator('[data-rank-metric="tests"]').click()
    expect(page.locator(".rank-heading")).to_have_text("Рейтинг")
    expect(page.locator(".rank-heading + .rank-tabs")).to_be_visible()
    expect(page.locator(".rank-name")).to_have_text(["Аня", "Миша"])
    expect(page.locator(".rank-score")).to_have_text(["2 теста", "1 тест"])
    page.locator('[data-rank-metric="streak"]').click()
    expect(page.locator(".place-1 .rank-score")).to_have_text("3 ответа")
    for width, dark in [(320, True), (400, False)]:
        page.set_viewport_size({"width": width, "height": 720})
        page.evaluate("dark => setTheme(dark)", dark)
        expect(page.locator(".rank-step")).to_have_count(3)
        sheets = page.locator(".rank-step").evaluate_all("""nodes => nodes.map(node => {
            const box = node.getBoundingClientRect();
            const style = getComputedStyle(node);
            return {x: box.x, y: box.y, bottom: box.bottom, art: style.backgroundImage,
                    aligned: node.parentElement.querySelector('.rank-score').getBoundingClientRect().bottom <= box.top};
        })""")
        gold, silver, bronze = sheets
        assert silver["x"] < gold["x"] < bronze["x"]
        assert gold["y"] < silver["y"] < bronze["y"]
        assert all(abs(sheet["bottom"] - gold["bottom"]) <= 4 and sheet["aligned"] and
                   "icons/podium.svg" in sheet["art"] for sheet in sheets)
        assert page.evaluate("document.documentElement.scrollWidth === innerWidth")
    page.locator(".place-3 .rank-open").click()
    expect(page.get_by_role("dialog")).to_be_visible()
    page.keyboard.press("Escape")
    for metric in ("recipes", "streak", "tests"):
        page.locator(f'[data-rank-metric="{metric}"]').click()
        page.get_by_role("button", name="Открыть профиль: Аня", exact=False).click()
        check_member_stats(page, ["1", "3", "2", "2"])
        page.keyboard.press("Escape")
    page.locator('[data-rank-metric="recipes"]').click()
    page.get_by_role("button", name="Открыть профиль: Ева", exact=False).click()
    check_member_stats(page, ["1", "1", "0", "1"])
    page.close()


def ranking(browser, url, legacy):
    page = browser.new_page(service_workers="block", viewport={"width": 320, "height": 640}, has_touch=True)
    page.add_init_script("localStorage.setItem('pharma_tour_session_v1','1')")
    page.route("**/profile-config.js", lambda route: route.fulfill(content_type="text/javascript",
               body="const profileServer={url:location.origin,publishableKey:'sb_publishable_test'};"))
    calls = []
    member_requests = []
    size = 10
    unavailable = False
    phrases = {"recipes": "Каждый день понемногу", "tests": "Тесты", "streak": "Серия"}
    photo = "data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' width='8' height='8'%3E%3Crect width='8' height='8' fill='red'/%3E%3C/svg%3E"

    def rpc(route):
        name = route.request.url.rsplit("/", 1)[1]
        args = route.request.post_data_json
        calls.append(name)
        if name == "study_answer_streak_version":
            return route.fulfill(json=2)
        if name == "study_ranking_state":
            if legacy:
                return route.fulfill(status=404, json={"code": "PGRST202"})
            if unavailable:
                return route.fulfill(status=503, json={})
            return route.fulfill(json={"version": f"{args['metric']}-{size}", "phrase": phrases[args["metric"]]})
        if name == "study_ranking_version":
            if legacy:
                return route.fulfill(status=404, json={"code": "PGRST202"})
            if unavailable:
                return route.fulfill(status=503, json={})
            return route.fulfill(json=f"{args['metric']}-{size}")
        if name == "study_leaderboard_members":
            member_requests.append(args["metric"])
            if unavailable:
                return route.fulfill(status=503, json={})
            rows = [{"member_id": str(i), "display_name": f"Участник {i}", "score": 10-i} for i in range(size)]
        elif name == "study_member_avatars":
            if legacy:
                return route.fulfill(status=404, json={"code": "PGRST202"})
            rows = [{"member_id": i, "avatar": photo if i == "0" else ""} for i in args["members"]]
        elif name == "study_member_profile":
            rows = [{"name": "Участник", "recipes": 10, "streak": 2, "mistakes": 154, "avatar": photo if args["member"] == "0" else "", "bio": "Обо мне в тесте"}]
        else:
            raise AssertionError(name)
        route.fulfill(json=rows)

    page.route("**/rest/v1/rpc/*", rpc)
    page.goto(url)
    page.get_by_role("button", name="Продолжить без профиля").click()
    page.get_by_role("button", name="Рейтинг", exact=True).click()
    hint = page.locator("#rankingResults > h2 + p")
    expect(hint).to_have_text("Верные ответы в режиме «Впиши сам».")

    def wait_snapshot(metric, predicate):
        deadline = time.monotonic() + 8
        while not predicate(page.evaluate("metric=>rankSnapshot(metric)", metric)):
            assert time.monotonic() < deadline, calls
            page.wait_for_timeout(50)

    wait_snapshot("recipes", lambda snapshot: len(snapshot["places"]) == size)
    expect(page.locator(".place-1 img")).to_have_count(1)
    assert calls.count("study_member_avatars") == 1
    assert calls.count("study_member_profile") == (10 if legacy else 0), (legacy, calls)
    if not legacy:
        expect(page.locator(".victory")).to_contain_text("Каждый день понемногу")
        expect(page.locator(".victory button")).to_have_count(0)
    saved = page.evaluate("async()=> (await rankSnapshot('recipes')).places")
    for i, entry in enumerate(saved):
        expected = {"place": i+1, "avatar": photo if i == 0 else "", "display_name": f"Участник {i}"}
        if i < 3:
            expected.update(member_id=str(i), score=10-i)
        assert entry == expected
    before = len(calls)
    size = 2
    page.get_by_role("button", name="Серия", exact=True).click()
    expect(page.locator("[data-rank-metric]")).to_have_text(["Рецепты", "Серия", "Тесты"])
    expect(hint).to_have_count(0)
    expect(page.locator(".podium-member")).to_have_count(2)
    expect(page.locator(".place-1 img")).to_have_count(1)
    expected = ["study_leaderboard_members"] if legacy else [
        "study_ranking_state", "study_leaderboard_members", "study_member_avatars"]
    assert calls[before:] == ["study_answer_streak_version", *expected], calls[before:]
    size = 1
    page.locator('[data-rank-metric="tests"]').click()
    expect(page.locator(".rank-link")).to_be_visible()
    expect(page.locator(".rank-score")).to_have_text("10 тестов")
    expect(hint).to_have_text("Верные ответы в режиме «Тесты».")
    assert member_requests[-1] == "tests"
    for dark in (True, False):
        page.evaluate("v=>setTheme(v)", dark)
        assert page.evaluate("document.documentElement.scrollWidth===innerWidth")
        assert page.locator(".place-1").bounding_box()["width"] >= 265
    opener = page.get_by_role("button", name="Открыть профиль: Участник 0, место 1")
    opener.focus()
    opener.press("Enter")
    expect(page.get_by_role("dialog")).to_contain_text("Обо мне в тесте")
    check_member_stats(page, ["10", "2", "10", "154"])
    page.keyboard.press("Escape")
    expect(opener).to_be_focused()
    if not legacy:
        size = 10
        before = len(calls)
        page.get_by_role("button", name="Рецепты", exact=True).click()
        page.wait_for_function("!document.getElementById('rankingResults').rankPending")
        assert calls[before:] == ["study_ranking_state"], calls[before:]
        size = 2
        page.get_by_role("button", name="Серия", exact=True).click()
        page.wait_for_function("!document.getElementById('rankingResults').rankPending")
    # Same member, same four values from the other two tabs.
    for metric, count in (("recipes", 10), ("streak", 2 if not legacy else 1)):
        size = count
        page.locator(f'[data-rank-metric="{metric}"]').click()
        expect(page.locator(".rank-name")).to_have_count(count)
        page.wait_for_function("!document.getElementById('rankingResults').rankPending")
        opener.click()
        check_member_stats(page, ["10", "2", "10", "154"])
        page.keyboard.press("Escape")
    # A member outside the first page must not be mistaken for a zero score.
    offsets = page.evaluate("""async () => {
      const rpc=profileAuth.studyRpc, offsets=[], body=document.getElementById('rankingResults');
      delete body.testScores;
      profileAuth.studyRpc=async (name, {metric,start_at})=>{
        if(name!=='study_leaderboard_members' || metric!=='tests') throw Error(name);
        offsets.push(start_at);
        return Array.from({length:24},(_,i)=>({member_id:String(i),score:24-i})).slice(start_at,start_at+21);
      };
      try {
        const get=id=>rankTestCount({member_id:id},'streak',body);
        return [await get('23'),await get('42'),await get('1'),offsets];
      } finally { profileAuth.studyRpc=rpc; delete body.testScores; }
    }""")
    assert offsets == [1, 0, 23, [0, 20]]
    # Reconnect with unchanged results: the existing podium and focused member must survive.
    page.evaluate("""() => {
      window.firstPlace=document.querySelector('.place-1 .rank-open');
      firstPlace.focus();
      window.dispatchEvent(new Event('online'));
    }""")
    page.wait_for_function("!document.getElementById('rankingResults').rankPending")
    assert page.evaluate("firstPlace.isConnected && document.activeElement===firstPlace")
    expect(page.get_by_text("Обновляем рейтинг…")).to_have_count(0)
    unavailable = True
    page.get_by_role("button", name="Рецепты", exact=True).click()
    page.wait_for_function("!!document.getElementById('rankingResults').rankRetry")
    expect(page.locator(".rank-avatar")).to_have_count(10)
    expect(page.locator(".rank-name")).to_have_count(10)
    page.reload()
    expect(page.locator("[data-rank-status]")).to_have_text("Последние сохранённые места.")
    expect(page.locator(".rank-avatar")).to_have_count(10)
    expect(page.locator(".rank-podium .rank-name")).to_have_text(["Участник 0","Участник 1","Участник 2"])
    expect(page.locator(".rank-podium .rank-score")).to_have_text(["10 рецептов","9 рецептов","8 рецептов"])
    expect(page.locator(".place-1 img")).to_have_count(1)
    expect(page.locator(".place-2 .rank-avatar")).to_have_text("У1")
    expect(page.locator(".rank-list .rank-name")).to_have_text([f"Участник {i}" for i in range(3, 10)])
    expect(page.locator(".rank-list .rank-avatar").last).to_have_text("У9")
    expect(page.locator(".rank-list .rank-score")).to_have_count(0)
    if not legacy:
        expect(page.locator(".victory p")).to_have_text(phrases["recipes"])
        expect(page.locator(".victory button")).to_have_count(0)
        phrases["recipes"] = "Новая фраза"
        size = 10
        unavailable = False
        page.evaluate("""() => {
          window.savedLeader=document.querySelector('.place-1 .rank-open');
          savedLeader.focus();
          window.dispatchEvent(new Event('online'));
        }""")
        expect(page.locator(".rank-name")).to_have_count(10)
        expect(page.locator(".rank-list .rank-score")).to_have_count(7)
        assert page.evaluate("savedLeader===document.activeElement && savedLeader.isConnected")
        expect(page.locator(".victory p")).to_have_text(phrases["recipes"])
        # v218 saved names on the podium only. Backfill the other names without a ranking change.
        page.evaluate("""async() => {
          const snap=await rankSnapshot('recipes'), db=await openRankDatabase();
          for(const entry of snap.places.slice(3)) delete entry.display_name;
          const tx=db.transaction('snapshots','readwrite');
          tx.objectStore('snapshots').put(snap,rankCacheKey('recipes'));
          await new Promise(resolve=>tx.oncomplete=resolve);
        }""")
        page.reload()
        wait_snapshot("recipes", lambda snap: snap["places"][-1].get("display_name") == "Участник 9")
        # Migrate the photo-only snapshot even when the version on the server is identical.
        page.evaluate("""async() => {
          const snap=await rankSnapshot('recipes'), db=await openRankDatabase();
          const tx=db.transaction('snapshots','readwrite');
          tx.objectStore('snapshots').put({version:snap.version,places:snap.places.map(({place,avatar})=>({place,avatar}))},rankCacheKey('recipes'));
          await new Promise(resolve=>tx.oncomplete=resolve);
        }""")
        page.reload()
        wait_snapshot("recipes", lambda snap: snap.get("format") == 2 and snap["places"][0]["display_name"] == "Участник 0")
        # A complete cached podium should need only the version RPC on cold start.
        size = 3
        page.locator('[data-rank-metric="tests"]').click()
        wait_snapshot("tests", lambda snap: snap["version"] == "tests-3" and len(snap["places"]) == 3)
        before = member_requests.count("tests")
        page.reload()
        # The default metric after reload is recipes; restore the metric under test.
        page.locator('[data-rank-metric="tests"]').click()
        page.wait_for_function("document.querySelector('.place-3 .rank-name') && !document.getElementById('rankingResults').rankPending")
        expect(page.locator(".place-2 .rank-avatar")).to_have_text("У1")
        assert member_requests.count("tests") == before
    page.close()


def update(browser, url, root, current):
    page = browser.new_page()
    page.add_init_script("localStorage.setItem('pharma_tour_session_v1','1')")
    page.goto(url)
    page.wait_for_function("!!navigator.serviceWorker.controller")
    page.get_by_role("button", name="Продолжить без профиля").click()
    page.get_by_role("button", name="Тесты", exact=True).click()
    page.get_by_role("button", name="I семестр", exact=True).click()
    page.locator("[data-mode=semWrite]").click()
    page.locator("#f-latin").fill("Первый ответ")
    page.locator("#f-dose").fill("0,1")
    page.locator("#f-group").fill("Группа")
    page.get_by_role("button", name="Проверить", exact=True).click()
    next_question = page.get_by_role("button", name="Далее", exact=True)
    expect(next_question).to_be_visible()
    page.wait_for_function("Date.now()-checkedAt>=200")
    next_question.click()
    field = page.locator("#f-latin")
    field.fill("Exempli")
    state = "()=>[cur().runId,cur().pos,cur().order[cur().pos][0],cur().state[0].correct]"
    before = page.evaluate(state)
    assert before[1] == 1 and before[3] is False
    root[0] = current
    page.evaluate("navigator.serviceWorker.ready.then(r=>r.update()).then(()=>true)")
    page.wait_for_function("updateReady")
    expect(field).to_be_focused()
    expect(field).to_have_value("Exempli")
    field.fill("Exempli secundi")
    page.reload()
    expect(field).to_have_value("Exempli secundi")
    assert page.evaluate("caches.match('./icons/podium.svg').then(response => !!response?.ok)")
    assert page.evaluate(state) == before
    page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("previous", type=Path)
    parser.add_argument("current", type=Path)
    parser.add_argument("--browser", choices=("chromium", "webkit"), default="chromium")
    parser.add_argument("--executable")
    args = parser.parse_args()
    root = [args.previous.resolve()]
    current = args.current.resolve()
    with ThreadingHTTPServer(("127.0.0.1", 0), partial(ReleaseServer, root=root)) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        url = f"http://127.0.0.1:{server.server_port}/"
        with sync_playwright() as pw:
            browser = getattr(pw, args.browser).launch(executable_path=args.executable)
            update(browser, url, root, current)
            local_ranking(browser, url)
            for legacy in (False, True):
                ranking(browser, url, legacy)
            browser.close()
        server.shutdown()
    print(f"PASS {args.browser}: live PWA update, photo requests, legacy API, offline places, profile and focus")
