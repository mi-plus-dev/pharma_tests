"""Exercise the feedback inbox without connecting to a real account."""
import argparse
import re
from urllib.parse import urljoin
from playwright.sync_api import expect, sync_playwright


def verify(browser, url):
    page=browser.new_page(viewport={"width":390,"height":820},service_workers="block")
    page.set_default_timeout(4500)
    uid="00000000-0000-4000-8000-000000000022"
    user={"id":uid,"email":"owner@example.test"}
    rows=[dict(id=str(n),status=status,created_at="2026-12-17T09:00:00Z",message=message,author=name,
               section=section,version="v230",browser="Chrome 135",note="",reply="",can_reply=n!=1)
          for n,(name,section,message,status) in enumerate([
              ("Алина","Справочник","Можно добавить поиск по формам выпуска?","new"),
              ("Аноним","Карточки","Спасибо за подсказки в карточках!","new"),
              ("Тимур","Рейтинг","Как считается серия правильных ответов?","read")])]
    enabled=False
    def handler(route):
        path=route.request.url.split('?')[0]
        if '/auth/v1/token' in path:
            return route.fulfill(json={"access_token":"fake","refresh_token":"test","expires_in":3600,"token_type":"bearer","user":user})
        if path.endswith("feedback_inbox"):
            return route.fulfill(json=rows) if enabled else route.fulfill(status=404,json={})
        if path.endswith('manage_feedback'):
            args=route.request.post_data_json
            item=next(r for r in rows if r['id']==args['ticket'])
            action=args['action']
            if action=='delete':rows.remove(item)
            elif action in ['note','reply']:item[action]=args['content']
            else:item['status']=action
            return route.fulfill(json=True)
        route.abort()
    page.route("**/profile-config.js",lambda r:r.fulfill(content_type="text/javascript",body="const profileServer={url:location.origin,publishableKey:'example'};"))
    page.route("**/auth/v1/**",handler)
    page.route("**/rest/v1/**",handler)
    # Simulate a password manager declining to save. Authentication must still work.
    page.add_init_script("""window.savedIds=[];
        Object.defineProperty(window,'PasswordCredential',{value:class {constructor({id}){this.id=id}}});
        Object.defineProperty(navigator,'credentials',{value:{store:async c=>{
            savedIds.push(c.id); throw new Error('Declined');
        }}});
    """)
    page.goto(urljoin(url,'admin/'))
    page.locator('#email').fill(user['email'])
    page.locator('#password').fill('mock')
    page.locator('#login button').click()
    expect(page.locator("#sql")).to_have_value(re.compile(uid))
    assert page.evaluate("savedIds")==[user["email"]]
    enabled=True
    page.locator('#retry').click()
    expect(page.locator('.ticket')).to_have_count(3)
    assert page.evaluate('document.documentElement.scrollWidth===innerWidth')
    page.locator('#search').fill('Алина')
    expect(page.locator('.ticket')).to_have_count(1)
    page.locator('.ticket').click()
    page.locator('#note').fill('Личный черновик')
    page.locator('#reply').fill('Не отправлено')
    page.reload()
    expect(page.locator('#detail')).to_be_visible()
    expect(page.locator('#note')).to_have_value('Личный черновик')
    expect(page.locator('#reply')).to_have_value('Не отправлено')
    assert not rows[0]['note'] and not rows[0]['reply']
    for field in ('note','reply'):
        page.locator('#'+field).fill('Проверено')
        page.locator('[data-action='+field+']').click()
        expect(page.locator('#'+field+'State')).to_contain_text('сохранена' if field=='note' else 'отправлен')
        page.reload()
        expect(page.locator('#'+field)).to_have_value('Проверено')
        if field=='note':
            expect(page.locator('#reply')).to_have_value('Не отправлено')
        assert rows[0][field]=='Проверено'
    page.locator('[data-action=archive]').click()
    page.locator('[data-tab=archive]').click()
    page.locator('.ticket').click()
    page.once('dialog',lambda dialog:dialog.accept())
    page.locator('[data-action=delete]').click()
    expect(page.locator('.ticket')).to_have_count(0)
    page.route("**/profile-config.js",lambda r:r.fulfill(content_type="text/javascript",body="const profileServer={url:'',publishableKey:''};"))
    page.goto(url)
    expect(page.locator("#profile-password")).to_have_attribute("autocomplete","new-password")
    page.locator('[name=name]').fill('Тест')
    page.locator('#profile-email').fill(user['email'])
    page.locator('#profile-password').fill('mock-pass')
    page.locator('.profile-form [type=submit]').click()
    expect(page.locator('[data-profile-action=logout]')).to_be_visible()
    assert page.evaluate("savedIds")==[user["email"]]
    page.evaluate("store.del(profileAuth.sessionKey);go('profile')")
    expect(page.locator("#profile-password")).to_have_attribute("autocomplete","current-password")
    page.locator('#profile-email').fill(user['email'])
    page.locator('#profile-password').fill('wrong-password')
    page.locator('.profile-form [type=submit]').click()
    expect(page.locator('.profile-error')).to_be_visible()
    assert page.evaluate("savedIds")==[user["email"]]
    page.locator('#profile-password').fill('mock-pass')
    page.locator('.profile-form [type=submit]').click()
    expect(page.locator('[data-profile-action=logout]')).to_be_visible()
    assert page.evaluate("savedIds")==[user["email"]]*2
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
