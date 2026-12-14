"""Check single-answer options against the catalogue and saved quiz state."""
import argparse
from playwright.sync_api import expect, sync_playwright


def verify(page, url):
    page.add_init_script("localStorage.setItem('pharma_tour_session_v1','1')")
    page.route("**/profile-config.js", lambda route: route.fulfill(
        content_type="text/javascript", body="const profileServer={url:'',publishableKey:''};"))
    page.goto(url)
    page.get_by_role("button", name="Продолжить без профиля").click()

    count = page.evaluate(r"""()=>{
      function assert(ok, ...args){ if(!ok) throw Error(JSON.stringify(args)); }
      for(const d of DB.slice(0, BASE_LEN)){
        const [name,dose,route,group] = d, right = rightOf(d);
        const rules = choiceRules(d);
        const extra = REFERENCE_DETAILS[name]?.additionalForms || [];
        const groups = [group,...grpExtra(d)];
        const forms = [dose,...extra.map(x=>x[0])];
        const routes = [route,...extra.map(x=>x[1])].flatMap(routeParts);
        const mentioned = [INFO[name].k,...routes].join(' ').toLowerCase();
        const matches = {
          dose: x=>forms.some(form=>doseMatches(x,form)),
          route: x=>routes.includes(x) || mentioned.includes(x),
          group: x=>groups.some(g=>isCloseMatch(x,g,false))
        };
        assert(rxSegments(dose).includes(right.dose),name,right.dose);
        assert(routeParts(route).includes(right.route),name,right.route);
        assert(matches.group(right.group),name,right.group);
        for(const [key,val] of Object.entries(QUIZ_EXAMPLE.get(name)||{})){
          assert(right[key]===val,name,key,val);
        }
        // Check the whole pool, not only distractors drawn on one run.
        for(const [cat,pool] of Object.entries({route:routePool,dose:[...doseKeys.keys()],group:groupPool})){
          for(const x of pool){
            if(allowedWrong(cat,x,rules)) assert(!matches[cat](x),name,cat,x);
          }
        }
        for(let i=0;i<4;i++){
          const st = KIND.choice.blank();
          st.opts = Object.fromEntries(CATS.map(cat=>[cat,optsFor(cat,d)]));
          for(const cat of CATS){
            const o = st.opts[cat];
            assert(o.length===3 && new Set(o).size===3 && o.includes(right[cat]),name,cat,o);
            assert(o.filter(matches[cat]).length===1,name,cat,o);
            assert(!o.some(x=>cat==='dose'?x.includes(';'):/[,;]/.test(x)),name,cat,o);
          }
          st.sel = {...right};
          const copy = KIND.choice.restore(st,d);
          assert(JSON.stringify(copy)===JSON.stringify(st),name,st,copy);
        }
      }
      const diazepam = DB_BY_NAME.get('Диазепам');
      const old = {sel:{dose:diazepam[1],route:'внутрь, в/в',group:diazepam[3]},opts:{
        dose:[diazepam[1],'0,5 таб.','1% 1 мл'],
        route:['внутрь, в/в','внутрь, в/м','п/к'],
        group:[diazepam[3],'Снотворные','Противоэпилептические']
      }};
      const fixed = KIND.choice.restore(old,diazepam);
      assert(fixed.sel.route===null && fixed.sel.dose===rightOf(diazepam).dose, fixed);
      assert(fixed.opts.route.every(x=>!x.includes(',') && x!=='внутрь' && x!=='в/в'),fixed);
      assert(fixed.opts.group.every(x=>!grpExtra(diazepam).includes(x)),fixed);
      old.checked = old.correct = true;
      old.sel.route = diazepam[2];
      const graded = KIND.choice.restore(old,diazepam);
      assert(graded.checked && graded.correct && CATS.every(c=>graded.sel[c]===rightOf(diazepam)[c]),graded);
      const custom = ['Свой препарат','1 таб.','внутрь; внутримышечно или в/в','Тест','Test'];
      assert(optsFor('route',custom).every(x=>!['в/м','в/в'].includes(x)),custom);
      return BASE_LEN;
    }""")
    # Exercise selection, grading, highlighting and persistence through the real controls.
    page.evaluate("""()=>{
      go('quiz');
      const s=cur(), i=s.order.indexOf(DB_BY_NAME.get('Диазепам'));
      [s.order[0],s.order[i]]=[s.order[i],s.order[0]];
      s.state[0]=KIND.choice.blank();
      render();
    }""")
    for cat, answer in [('route', 'в/м'), ('dose', '0,5% 2 мл'), ('group', 'Анксиолитики')]:
        page.locator(f'.opt[data-cat="{cat}"]').get_by_text(answer, exact=True).click()
    page.locator('#primary').click()
    expect(page.locator('.opt.was-sel.is-correct')).to_have_count(3)
    options = page.locator('.opt').all_text_contents()
    page.reload()
    expect(page.locator('.opt.was-sel.is-correct')).to_have_count(3)
    expect(page.locator('.opt')).to_have_text(options)
    assert page.evaluate('cur().state[0].correct')
    return count


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('url')
    parser.add_argument('--browser', choices=('chromium', 'webkit'), default='chromium')
    parser.add_argument('--executable')
    args = parser.parse_args()
    with sync_playwright() as pw:
        browser = getattr(pw, args.browser).launch(executable_path=args.executable)
        page = browser.new_page(viewport={"width": 390, "height": 820}, reduced_motion='reduce', service_workers='block')
        count = verify(page, args.url)
        print(f'PASS {args.browser}: {count} catalogue entries, saved choices and grading')
        browser.close()
