"""Browser regression checks for local recipe backups, progress, and offline sign-out."""
import argparse
import json
from playwright.sync_api import expect, sync_playwright


def open_app(browser, url):
    page = browser.new_page(service_workers="block", reduced_motion="reduce")
    page.errors = []
    page.on("pageerror", lambda error: page.errors.append(str(error)))
    page.route("**/profile-config.js", lambda route: route.fulfill(
        content_type="application/javascript",
        body="const profileServer={url:location.origin,publishableKey:'sb_publishable_test'};"
    ))
    page.add_init_script("localStorage.setItem('pharma_tour_session_v1','1');localStorage.setItem('pharma_tour_myrx_v1','1')")
    page.goto(url)
    page.get_by_role("button", name="Продолжить без профиля").click()
    return page


def import_file(page, text):
    page.get_by_role("button", name="Загрузить рецепты", exact=True).click()
    page.locator("#myrxFile").set_input_files({
        "name": "my-recipes.json", "mimeType": "application/json", "buffer": text.encode()
    })
    expect(page.get_by_text("Проверьте перед добавлением")).to_be_visible()


def backups(browser, url, count):
    page = open_app(browser, url)
    page.get_by_role("button", name="Мои рецепты", exact=True).click()
    text = page.evaluate("""n=>{
      store.set(MYGRP_KEY,[{id:'one',name:'Первая папка'}]);
      const rows=Array.from({length:n},(_,i)=>({...myrxBlankDraft(),id:'old'+i,drug:'Учебный '+i,
        latin:'Exempli',num:'2',dose:'1',abbr:i===n-1,signa:'я'.repeat(i===n-1 ? 600 : 300),group:'а'.repeat(240),route:'внутрь',
        tests:i===n-1 ? ['g_one'] : []}));
      myrxStore(rows);
      const backup=myrxBuildFor(myrxSendRecs(),true);
      store.del(MYRX_KEY); store.del(MYGRP_KEY);
      store.set(KEYS.mistakesQuiz,{order:[DB[0][0]], marker:123});
      return backup;
    }""", count)
    if count == 1000:
        assert len(text.encode()) > 1024**2
    import_file(page, text)
    expect(page.locator("[data-act=myrxImpGo]")).to_have_text(f"Добавить {count}")
    if count == 501:
        page.evaluate("store.set(MYGRP_KEY,[{id:'other',name:'Другая папка'}])")
        page.locator("[data-act=myrxImpGo]").click()
        expect(page.locator("#myrxImpErr")).to_contain_text("Библиотека изменилась")
        assert page.evaluate("myrxLoad().length") == 0
        # Simulate quota exhaustion on the second of the two writes and retry.
        page.evaluate("""() => {window.originalSet=store.set; store.set=function(k,v){
          return k===MYRX_KEY ? false : originalSet.call(this,k,v);
        }}""")
        page.locator("[data-act=myrxImpGo]").click()
        expect(page.locator("#myrxImpErr")).to_contain_text("Не удалось сохранить")
        assert page.evaluate("myrxLoad().length") == 0
        assert page.evaluate("myGrpLoad().map(g=>g.id)") == ["other"]
        page.evaluate("() => { store.set=originalSet; }")
    page.locator("[data-act=myrxImpGo]").click()
    expect(page.locator(".my-res")).to_contain_text(f"Добавлено: {count}")
    actual = page.evaluate("JSON.parse(myrxBuildFor(myrxSendRecs(),true))")
    expected = json.loads(text)
    assert actual["recipes"] == expected["recipes"] and actual["groups"] == expected["groups"]
    assert page.evaluate("store.get(KEYS.mistakesQuiz).marker") == 123
    import_file(page, text)
    expect(page.locator("[data-act=myrxImpGo]")).to_be_disabled()
    assert page.evaluate("myrxPlanCur.dup") == count
    page.evaluate("closeSheet()")
    row = page.locator("details.my-row").first
    row.locator("summary").click()
    expect(row.get_by_role("button", name="Изменить")).to_be_visible()
    if count == 501:
        # A detached recipe can appear in both favourites and a previous mistakes round.
        page.evaluate("""() => {
          store.set(KEYS.favWrite,{order:[myrxLoad()[0].drug]});
          store.set(KEYS.groupCards,{0:3});
        }""")
        row.get_by_role("button", name="Изменить").click()
        page.locator("#my-signa").fill("Изменённый пример")
        page.locator('[data-act="myrxSave"]').click()
        expect(page.get_by_role("heading", name="Мои рецепты")).to_be_visible()
        assert page.evaluate("myrxLoad()[0].signa") == "Изменённый пример"
        assert not page.evaluate("store.has(KEYS.favWrite)")
        assert page.evaluate("store.get(KEYS.mistakesQuiz).marker") == 123
        assert page.evaluate("store.get(KEYS.groupCards)[0]") == 3
    assert not page.errors, page.errors
    page.close()


def ownership(browser, url):
    page = open_app(browser, url)
    page.route("**/rest/v1/rpc/**", lambda route: route.fulfill(json=[]))
    page.evaluate("""() => {
      profileAuth.studyRpc=async()=>[];
      const session=newSession('quiz'); session.order=DB.slice(0,3); session.state=session.state.slice(0,3);
      window.sample=session;
      window.answer=i=>{session.pos=i;session.state[i].checked=true;recordStudyAnswer(session,false,true)};
      window.switchTo=id=>store.set(profileAuth.sessionKey,{user:{id}});
      answer(0);switchTo('first');answer(1);switchTo('second');answer(2);
    }""")
    for owner in ("", "first", "second"):
        assert page.evaluate("owner=>studyRecords(owner).length", owner) == 1
        assert page.evaluate("owner=>summarizeStudy(studyRecords(owner)).streak", owner) == 1
    page.evaluate("""() => {sample.runId=studyRunId();sample.state=sample.order.map(()=>KIND.choice.blank());
      answer(0);answer(1);answer(2);answer(2)}""")
    assert page.evaluate("summarizeStudy(studyRecords('second'))") == {
        "recipes": 0, "tests": 4, "mistakes": 0, "streak": 4, "attempts": 4
    }
    stats = page.evaluate("""() => {
      const row=(run_id,question,correct,answered_at_ms)=>({run_id,question,correct,answered_at_ms,written:true});
      const answers=[row('a',0,true,1),row('b',1,true,2),row('b',0,false,3),row('c',0,true,4)];
      return summarizeStudy(answers.reverse());
    }""")
    assert stats == {"recipes":3,"tests":0,"mistakes":1,"streak":2,"attempts":4}
    page.close()


def sync_backlog(browser, url):
    page = open_app(browser, url)
    result = page.evaluate("""async()=>{
      const owner='backlog', prefix=studyNamespace(owner)+'run/';
      store.set(profileAuth.sessionKey,{user:{id:owner}});
      for(let i=0;i<230;i++) store.set(prefix+i,['2026-12-01',3]);
      const batches=[];
      let retry=false;
      profileAuth.studyRpc=async(name,{answers})=>{
        if(name==='study_answer_streak_version') return 2;
        batches.push(answers.length);
        if(batches.length===1) store.set(prefix+230,['2026-12-01',3]);
        if(batches.length===2) throw Error('offline');
        return answers.length;
      };
      try{await syncStudy(owner)}catch{retry=true}
      const first=studyRecords(owner).filter(a=>a.sent).length;
      await syncStudy(owner);
      return [retry,first,batches,studyRecords(owner).filter(a=>a.sent).length];
    }""")
    assert result == [True,100,[100,100,100,31],231], result
    replay = page.evaluate("""async()=>{
      const owner='backlog', key=studyNamespace(owner)+'run/231';
      studyStreakCapability=null;
      store.set(key,['2026-12-01',3,100]);
      let version=null, requests=[];
      profileAuth.studyRpc=async(name,{answers})=>{
        if(name==='study_answer_streak_version') return version;
        requests.push(...answers.map(a=>a.answered_at_ms));
        return answers.length;
      };
      await syncStudy(owner);
      version=2;
      studyStreakCapability=null;
      await syncStudy(owner);
      await syncStudy(owner);
      return requests;
    }""")
    assert replay == [100, 100], replay

    page.close()


def offline_logout(browser, url):
    page = open_app(browser, url)
    profile = {"id":"demo","name":"Учебный профиль","nick":"demo","avatar":"","bio":"","profile_version":"1"}
    requests = []

    def serve_profile(route):
        check = "select=profile_version:xmin" in route.request.url
        requests.append("version" if check else "full")
        route.fulfill(json=[{"profile_version":profile["profile_version"]} if check else profile])

    page.route("**/rest/v1/profiles?*", serve_profile)
    page.route("**/rest/v1/rpc/**", lambda route: route.abort())
    page.route("**/auth/v1/logout*", lambda route: route.abort())
    page.evaluate("""() => {
      store.set(profileAuth.sessionKey,{user:{id:'demo',email:'demo@example.test'},access_token:'test',
        token_type:'bearer',refresh_token:'test',expires_at:Math.floor(Date.now()/1000)+3600});
      store.set('pharma_totals_v2:'+studyNamespace('demo'),{recipes:13,streak:3,mistakes:1});
      go('profile');
    }""")
    expect(page.get_by_role("heading", name="Учебный профиль")).to_be_visible()
    expect(page.get_by_text("Синхронизация…")).to_have_count(0)
    expect(page.locator("#studyPanel dd").first).to_have_text("13")
    requests.clear()
    page.reload()
    expect(page.get_by_role("heading", name="Учебный профиль")).to_be_visible()
    page.wait_for_function("profileAuth.status === 'ready'")
    assert requests == ["version"], requests
    page.evaluate("""() => {
      window.profileIdentity=view.querySelector('.profile-identity');
      window.statsValues=[...view.querySelectorAll('#studyPanel dd')];
    }""")
    page.route("**/rest/v1/rpc/my_study_stats", lambda route: route.fulfill(json=[{"recipes":13,"mistakes":1}]))
    page.evaluate("window.dispatchEvent(new Event('online'))")
    page.wait_for_function("profileAuth.status==='ready' && !document.getElementById('studyPanel').refreshing")
    assert page.evaluate("profileIdentity.isConnected && statsValues.every(value=>value.isConnected)")
    expect(page.get_by_text("Проверяем обновления…")).to_have_count(0)
    profile.update(name="Новое имя",profile_version="2")
    requests.clear()
    page.reload()
    expect(page.get_by_role("heading", name="Новое имя")).to_be_visible()
    assert requests == ["version","full"], requests
    page.route("**/rest/v1/profiles?*", lambda route: route.abort())
    page.reload()
    expect(page.get_by_role("heading", name="Новое имя")).to_be_visible()
    page.wait_for_function("profileAuth.status==='error'")
    expect(page.get_by_role("heading", name="Новое имя")).to_be_visible()
    page.get_by_role("button", name="Выйти из профиля").click()
    expect(page.get_by_role("button", name="Войти",exact=True)).to_be_visible()
    expect(page.get_by_text("Вы вышли на этом устройстве.",exact=False)).to_be_visible()
    assert page.evaluate("!studyOwner() && profileAuth.current()===null && !profileAuth.rankingIdentity()")
    page.reload()
    expect(page.get_by_role("button", name="Войти",exact=True)).to_be_visible()
    assert not page.errors, page.errors
    page.close()


def favorites_navigation(browser, url):
    page = open_app(browser, url)
    page.set_viewport_size({"width": 320, "height": 640})
    tab = page.get_by_role("navigation").get_by_role("button", name="Избранное", exact=True)
    tab.click()
    expect(tab).to_have_attribute("aria-current", "page")
    expect(page.get_by_text("Нажмите звёздочку", exact=False)).to_be_visible()
    assert page.locator(".profile-nav button").evaluate_all("""buttons => buttons.every(b => {
      const label = b.querySelector('span').getBoundingClientRect();
      const bounds = b.getBoundingClientRect();
      return label.left >= bounds.left && label.right <= bounds.right && bounds.right <= innerWidth;
    })""")
    page.get_by_role("button", name="Главная", exact=True).click()
    page.get_by_role("button", name="Карточки", exact=True).click()
    expect(page.locator('[data-key="fav"]')).to_have_count(0)
    page.get_by_role("button", name="Все карточки", exact=True).click()
    page.get_by_role("button", name="Добавить в избранное").click()
    page.locator("#backBtn").click()
    page.locator("#backBtn").click()
    tab.click()
    expect(page.get_by_text("1 препарат", exact=True)).to_be_visible()
    page.get_by_role("button", name="Избранные тесты", exact=True).click()
    for mode in ("favQuiz", "favWrite"):
        page.locator(f'[data-act=openCollection][data-mode={mode}]').click()
        expect(page.get_by_role("button", name="Убрать из избранного")).to_be_visible()
        page.locator("#backBtn").click()
    page.locator("#backBtn").click()
    expect(tab).to_have_attribute("aria-current", "page")
    page.get_by_role("button", name="Избранные карточки", exact=True).click()
    page.reload()
    page.get_by_role("button", name="Убрать из избранного").click()
    page.get_by_role("button", name="Избранное", exact=True).click()
    expect(page.get_by_text("Нажмите звёздочку", exact=False)).to_be_visible()
    assert not page.errors, page.errors
    page.close()


def reference_navigation(browser, url):
    page = open_app(browser, url)
    page.get_by_role("button", name="Справочник", exact=True).click()
    jump = page.get_by_role("combobox", name="Перейти к букве")
    jump.select_option(label="М")
    letter = page.get_by_role("heading", name="М", exact=True)
    expect(letter).to_be_focused()
    expect(letter).to_be_in_viewport(ratio=1)
    search = page.get_by_role("searchbox")
    search.fill("Metoprololi")
    expect(jump).to_be_hidden()
    row = page.locator("#refList button").first
    expect(row).to_contain_text("Метопролол")
    row.click()
    detail = page.get_by_role("heading", name="Метопролол", exact=True)
    expect(detail).to_be_visible()
    expect(page.locator(".ref-drug-group")).to_be_visible()
    expect(page.locator(".ref-forms tbody tr")).to_have_count(1)
    expect(page.get_by_role("dialog")).to_have_count(0)
    page.reload()
    expect(detail).to_be_visible()
    page.go_back()
    expect(search).to_have_value("Metoprololi")
    expect(row).to_be_focused()
    page.go_forward()
    expect(detail).to_be_visible()
    page.get_by_role("button", name="Справочник", exact=True).click()
    page.get_by_role("button", name="Очистить поиск").click()
    expect(jump).to_be_visible()
    row = page.locator("#refList button").nth(40)
    row.scroll_into_view_if_needed()
    row.click()
    previous_scroll = page.evaluate("referenceScroll")
    assert previous_scroll > 0
    page.get_by_role("button", name="Справочник", exact=True).click()
    expect(row).to_be_focused()
    page.wait_for_function("previous => Math.abs(scrollY - previous) < 30", arg=previous_scroll)
    search.fill("Сальбутамол")
    page.locator("#refList button").first.click()
    expect(page.locator(".ref-drug-group")).to_have_count(0)
    expect(page.locator(".ref-drug")).not_to_contain_text("О препарате")
    expect(page.locator(".ref-description dt").first).to_have_text("Классификация")
    expect(page.locator(".ref-description dd .class-link")).to_have_text("(см. фото)")
    page.locator(".ref-description dt").first.click()
    expect(page.locator(".class-tree")).to_have_count(0)
    page.locator(".class-link").click()
    expect(page.locator(".class-tree .selected text")).to_have_text(["Адреномиметики", "β-адреномиметики", "β₂", "Короткого действия"])
    expect(page.locator(".class-tree .leaf text")).to_have_text("Сальбутамол")
    expect(page.locator(".class-tree .leaf rect")).to_have_count(0)
    expect(page.locator(".class-tree .leaf path")).to_be_visible()
    page.locator(".tree-zoom").click()
    expect(page.locator(".tree-zoom")).to_have_attribute("aria-pressed", "true")
    page.keyboard.press("Escape")
    expect(page.locator(".ref-forms tbody tr")).to_have_count(2)
    expect(page.locator(".ref-forms tbody tr").last.locator("td")).to_have_text(["Аэрозоль", "ингаляционно"])
    expect(page.locator(".ref-forms td").first).to_have_css("border-top-width", "1px")
    page.evaluate("document.fonts.ready")
    for width in (320, 360, 390):
        page.set_viewport_size({"width": width, "height": 780})
        for dark in (True, False):
            page.evaluate("dark => setTheme(dark)", dark)
            assert page.locator(".ref-forms th").evaluate_all("""headers => headers.every(th => {
                const range = document.createRange();
                range.selectNodeContents(th);
                const text = range.getBoundingClientRect();
                const cell = th.getBoundingClientRect();
                return text.height < 24 && text.left >= cell.left && text.right <= cell.right;
            })"""), (width, dark)
    assert not page.errors, page.errors
    page.close()


def salbutamol_training(browser, url):
    page = open_app(browser, url)
    page.set_viewport_size({"width": 360, "height": 780})
    page.set_default_timeout(4000)
    sheet = page.locator("#sheetRoot .sheet")
    info = page.locator(".btn-info")
    mechanism = "В терапевтических дозах сальбутамол преимущественно стимулирует β2-адренорецепторы гладкой мускулатуры бронхов, сопряженные с Gs-белком.\n\nСтимуляция рецептора запускает каскад реакций → активация аденилатциклазы → ↑ концентрации цАМФ → активация протеинкиназы А → снижение фосфорилирования лёгких цепей миозина → ослабление взаимодействия миозина с актином → расслабление ГМК бронхов. В результате оказывается непродолжительное (4-6 ч) бронхорасширяющее действие с быстрым наступлением эффекта (5 мин). Предупреждает и купирует бронхоспазм."
    def full(article):
        expect(article.locator(".ref-forms td")).to_have_text(["0,002 таб.", "внутрь", "Аэрозоль", "ингаляционно"])
        expect(article).to_contain_text("Селективный β₂-адреномиметик короткого действия")
        assert article.locator(".fact").filter(has_text="Механизм действия").locator("dd").text_content() == mechanism
        expect(article.locator("ul:not(.ref-terms) li")).to_have_text(["Гипокалиемия", "Тремор", "Тахикардия", "Снижение диастолического давления"])
        expect(article).not_to_contain_text("Фармакокинетика")
        assert article.evaluate("e=>e.scrollWidth<=e.clientWidth+1")
    for mode in ("semQuiz", "semWrite"):
        page.evaluate("""m=>{
          startSemTest(0,m);
          jumpTo(cur().order.findIndex(d=>d[0]==='Сальбутамол'));
        }""", mode)
        expect(page.locator(".drug-name")).to_have_text("Сальбутамол")
        info.click()
        expect(sheet.locator("dt")).to_have_text(["Механизм действия", "Показания к применению",
                                                "Побочные эффекты", "Противопоказания"])
        assert sheet.locator(".fact").filter(has_text="Механизм действия").locator("dd").text_content() == mechanism
        if mode == "semWrite":
            expect(sheet).not_to_contain_text("Salbutamoli")
            expect(sheet).not_to_contain_text("Вентолин")
        else:
            sheet.locator(".ref-alias-more").click()
            expect(sheet.locator("#refAliases")).to_be_visible()
        def hidden_answers():
            text = sheet.inner_text().lower()
            for word in ("классификация", "адреномиметик", "концентрация", "внутрь", "ингаляц", "ингаляционно", "0,002", "способ введения"):
                assert word not in text, text
        hidden_answers()
        expect(sheet.locator(".class-link")).to_have_count(0)
        expect(sheet.locator(".ref-term")).to_have_count(8)
        for i in range(8):
            term = sheet.locator(".ref-term").nth(i)
            expect(term).to_have_text("(подробнее)")
            term.click()
            expect(sheet.locator(".ref-reason")).to_be_visible()
            hidden_answers()
            sheet.locator('[data-act="close"]').click()
            expect(term).to_be_focused()
        page.keyboard.press("Escape")
        page.evaluate("""()=>{
          const s=cur(), st=s.state[s.pos], d=s.order[s.pos];
          if(st.typed) Object.assign(st.typed,{latin:d[4],dose:d[1],group:d[3]});
          else Object.assign(st.sel, choiceRules(d).right);
          check();
        }""")
        info.click()
        full(sheet)
        page.keyboard.press("Escape")
    page.evaluate("""()=>{
      openBlock('groupCards','all');
      cards.pos=DB.findIndex(d=>d[0]==='Сальбутамол');
      render();
    }""")
    card = page.locator(".card-study")
    expect(card.locator(".card-tag .chip")).to_have_text("Бета-адреномиметики")
    expect(card.locator(".drug-latin")).to_have_text("Salbutamoli")
    expect(card.locator(".card-alias")).to_have_text("Вентолин, Саламол, Сальтос, Сальгим")
    expect(card.locator(".ref-forms")).to_have_count(0)
    expect(card.locator(".card-alias + .blank + .facts")).to_have_count(1)
    expect(card.locator("dt")).to_have_text(["Классификация", "Механизм действия", "Показания к применению"])
    indications = card.locator("dd ol > li")
    expect(indications).to_have_text(["Бронхиальная астма", "ХОБЛ", "Хронический бронхит", "Эмфизема лёгких"])
    expect(indications.first).to_have_css("list-style-type", "decimal")
    expect(card.locator("dd:not(:has(ol))")).to_have_text(["Селективный β₂-адреномиметик короткого действия (см. фото)",
        "Стимулирует β₂-адренорецепторы и повышает уровень цАМФ в гладких мышцах бронхов. Мышцы расслабляются, и просвет бронхов расширяется."])
    expect(card.locator(".ref-terms")).to_have_count(0)
    expect(card).not_to_contain_text("Аэрозоль")
    expect(card.locator(".card-alias + .blank")).to_contain_text("Salbutamoli 0,002")
    expect(card.locator(".blank")).to_contain_text("Da tales doses numero 30")
    expect(card.locator(".blank .gap")).to_have_count(0)
    info.click()
    full(sheet)
    sheet.locator(".ref-alias-more").click()
    expect(sheet.locator("#refAliases")).to_be_visible()
    sheet.get_by_text("Тиреотоксикоз", exact=True).click()
    expect(sheet.locator(".ref-reason")).to_have_count(0)
    sheet.get_by_role("button", name="Подробнее — Тиреотоксикоз", exact=True).click()
    expect(sheet).to_contain_text("Гормоны щитовидной железы")
    page.keyboard.press("Escape")
    full(sheet)
    page.keyboard.press("Escape")
    page.evaluate("() => {cards.pos=DB.findIndex(d=>d[0]==='Добутамин');render()}")
    expect(card.locator(".blank")).to_contain_text("Dobutamini 0,25")
    expect(card.locator(".blank")).to_contain_text("D. t. d. N. 5")
    expect(card.locator(".blank")).to_contain_text("Вводить внутривенно капельно.")
    expect(card.locator(".ref-terms")).to_have_count(0)
    expect(card.locator("ol li")).to_have_text(["Кардиогенный шок", "Сердечная недостаточность при инфаркте миокарда", "Острая декомпенсация хронической сердечной недостаточности"])
    info.click()
    expect(sheet.locator(".ref-forms td")).to_have_text(["Порошок 0,25 г во флаконах № 5", "внутривенно капельно"])
    sheet.locator(".class-link").click()
    expect(sheet.locator(".class-tree .selected text").last).to_have_text("β₁")
    expect(sheet.locator(".class-tree .leaf text")).to_have_text("Добутамин")
    expect(page.locator(".class-tree .leaf rect")).to_have_count(0)
    expect(page.locator(".class-tree .leaf path")).to_be_visible()
    page.keyboard.press("Escape")
    expect(sheet.locator(".class-link")).to_be_focused()
    expect(sheet).to_contain_text("Стимуляция рецептора запускает каскад реакций → активация аденилатциклазы")
    expect(sheet.locator(".ref-term")).to_have_count(14)
    expect(sheet.locator("ol li").nth(1)).to_have_text("Сердечная недостаточность при инфаркте миокарда")
    expect(sheet.get_by_text("Недавний инфаркт миокарда", exact=True)).to_have_count(0)
    sheet.get_by_text("Одновременное применение ингибиторов моноаминоксидазы (МАО)", exact=True).click()
    expect(sheet.locator(".ref-reason")).to_have_count(0)
    sheet.get_by_role("button", name="Подробнее — Одновременное применение ингибиторов моноаминоксидазы (МАО)", exact=True).click()
    expect(sheet.locator(".ref-reason")).to_contain_text("гипертонического криза и тяжёлых аритмий.")
    page.keyboard.press("Escape")
    sheet.get_by_text("Гиперкапния", exact=True).click()
    expect(sheet.locator(".ref-reason")).to_have_count(0)
    sheet.get_by_role("button", name="Подробнее — Гиперкапния", exact=True).click()
    expect(sheet.locator(".ref-reason")).to_contain_text("развитию респираторного ацидоза")
    page.keyboard.press("Escape")
    page.keyboard.press("Escape")
    page.evaluate("""() => {
      cards.pos=DB.findIndex(d=>d[0]==='Метопролол');
      render();
    }""")
    expect(card.locator(".blank")).to_have_count(1)
    expect(card.locator(".blank")).to_contain_text("Metoprololi 0,1")
    page.locator(".card-spoiler-setting").click()
    expect(card.locator(".blank")).to_be_hidden()
    card.locator("summary").click()
    expect(card.locator(".blank")).to_be_visible()
    expect(card.locator(".blank")).to_contain_text("Metoprololi 0,1")
    assert page.evaluate("""() => DB.slice(0,BASE_LEN).every((d,i)=>{
      cards.pos=i;
      const template=document.createElement('template');
      template.innerHTML=viewCards();
      const blanks=template.content.querySelectorAll('.card-study .blank');
      const expected=document.createElement('template');
      expected.innerHTML=recipeBlank(RX_DATA[d[0]],{abbreviate:true});
      const labels = [...template.content.querySelectorAll('dt')].map(el=>el.textContent);
      const aliases = INFO[d[0]]?.s;
      const names = template.content.querySelectorAll('.card-alias');
      const positioned = aliases ? names.length===1 && names[0].textContent===aliases &&
        names[0].previousElementSibling?.matches('.drug-latin') && names[0].nextElementSibling===blanks[0]
        : names.length===0;
      return positioned && !labels.includes('Другие названия') && !labels.includes(FIELDS.dose) && !labels.includes(FIELDS.route) &&
        !template.content.querySelector('.ref-forms') && blanks.length===1 &&
        blanks[0].nextElementSibling?.matches('.facts') &&
        blanks[0].isEqualNode(expected.content.firstElementChild);
    })""")
    page.evaluate("openDrug(DB_BY_NAME.get('Лабеталол'))")
    expect(sheet).to_contain_text("Фармакокинетика")
    assert not page.errors, page.errors
    page.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("url")
    parser.add_argument("--browser", choices=("chromium","webkit"), default="chromium")
    parser.add_argument("--executable")
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = getattr(pw,args.browser).launch(executable_path=args.executable)
        salbutamol_training(browser,args.url)
        for count in (501,1000):
            backups(browser,args.url,count)
            print("PASS backup and repeated import",count,flush=True)
        sync_backlog(browser,args.url)
        ownership(browser,args.url)
        offline_logout(browser,args.url)
        print("PASS account switch and offline logout",flush=True)
        favorites_navigation(browser,args.url)
        reference_navigation(browser,args.url)
        print("PASS reference search, details, browser history and scroll restoration",flush=True)
        browser.close()
