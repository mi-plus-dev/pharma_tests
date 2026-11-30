"""End-to-end check against a loopback-only app and Supabase."""
import base64
import os
import secrets
from urllib.parse import urlsplit

from playwright.sync_api import expect, sync_playwright


def local_url(variable, default):
    value = os.getenv(variable, default).rstrip("/")
    if urlsplit(value).hostname not in {"127.0.0.1", "localhost", "::1"}:
        raise ValueError(f"{variable} must point to localhost")
    return value


app = local_url("PROFILE_TEST_APP", "http://127.0.0.1:3000")


def click(page, label):
    page.get_by_role("button", name=label, exact=True).click()


def fill(page, **fields):
    for name, value in fields.items():
        page.locator(f'[name="{name}"]').fill(value)


def submit(page):
    page.locator('[type="submit"]').click()


def register(page, email, password):
    page.goto(app)
    assert page.evaluate("profileAuth.remote === true")
    assert urlsplit(page.evaluate("profileServer.url")).hostname in {"127.0.0.1", "localhost", "::1"}
    expect(page.get_by_role("heading", name="Создать профиль")).to_be_visible()
    expect(page.get_by_role("button", name="Продолжить без профиля")).to_be_visible()
    fill(page, name="Участник", email=email, password=password)
    submit(page)
    expect(page.locator(".profile-identity")).to_contain_text(email)
    return page.evaluate("profileAuth.current().id")


def profile_request(page, method, user_id, authenticated=True):
    return page.evaluate("""async ([method,id,signed])=>{
      const headers={apikey:profileServer.publishableKey};
      if(signed) headers.Authorization='Bearer '+JSON.parse(localStorage[profileAuth.sessionKey]).access_token;
      const options={method,headers};
      if(method==='PATCH'){
        headers.Prefer='return=representation'; headers['Content-Type']='application/json';
        options.body=JSON.stringify({name:'Чужой профиль'});
      }
      const response=await fetch(profileServer.url+'/rest/v1/profiles?id=eq.'+id,options);
      return [response.status,await response.json()];
    }""", [method, user_id, authenticated])


def upload_avatar(page):
    png = base64.b64decode(
        "iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8"
        "/x8AAwMCAO+aB1sAAAAASUVORK5CYII="
    )
    page.locator('[name="photo"]').set_input_files(
        {"name": "avatar.png", "mimeType": "image/png", "buffer": png}
    )


def main():
    email = f"profile-{secrets.token_hex(8)}@example.test"
    second_email = f"profile-{secrets.token_hex(8)}@example.test"
    password = secrets.token_urlsafe(20)
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        first, second = browser.new_page(), browser.new_page()
        errors = []
        for page in (first, second):
            page.on("pageerror", lambda error: errors.append(str(error)))
        owner = register(first, email, password)
        click(first, "Редактировать профиль")
        expect(first.locator(".profile-photo .profile-avatar")).to_have_text("У")
        expect(first.get_by_role("button", name="Убрать фото")).to_have_count(0)
        expect(first.get_by_text("Использовать инициалы")).to_have_count(0)
        fill(first, name="Анна Петрова", nick="anna", bio="Изучаю фармакологию")
        first.locator('[name="photo"]').set_input_files(
            {"name": "invalid.png", "mimeType": "image/png", "buffer": b"invalid"}
        )
        expect(first.locator(".profile-photo-status")).to_have_text("Не удалось прочитать изображение.")
        upload_avatar(first)
        expect(first.locator(".profile-photo-status")).to_have_text("Фото готово к сохранению.")
        preview = first.locator(".profile-photo img").get_attribute("src")
        assert preview.startswith("data:image/jpeg;base64,")
        assert not first.evaluate("profileAuth.current().avatar")
        submit(first)
        expect(first.locator(".profile-identity")).to_contain_text("@anna")
        avatar = first.locator(".profile-avatar img").get_attribute("src")
        assert avatar == preview
        first.reload()
        click(first, "Профиль")
        expect(first.locator(".profile-identity")).to_contain_text("Анна Петрова")
        expect(first.locator(".profile-avatar img")).to_have_attribute("src", avatar)
        expect(first.locator(".profile-bio p")).to_have_text("Изучаю фармакологию")
        register(second, second_email, password)
        for method in ("GET", "PATCH"):
            assert profile_request(second, method, owner) == [200, []]
            assert profile_request(second, method, owner, False)[0] in (401, 403)
        click(second, "Выйти из профиля")
        fill(second, email=email, password=password)
        submit(second)
        expect(second.locator(".profile-identity")).to_contain_text("Анна Петрова")
        expect(second.locator(".profile-bio p")).to_have_text("Изучаю фармакологию")
        click(second, "Выйти из профиля")
        expect(second.get_by_role("button", name="Забыли пароль?")).to_have_count(0)
        click(second, "Создать профиль")
        fill(second, name="Дубликат", email=email, password=password)
        submit(second)
        expect(second.get_by_role("alert")).to_contain_text("уже есть")
        second.locator("#backBtn").click()
        fill(second, email=email, password="wrong-password")
        submit(second)
        expect(second.get_by_role("alert")).to_contain_text("Проверьте")
        fill(second, password=password)
        submit(second)
        expect(second.locator(".profile-avatar img")).to_have_attribute("src", avatar)
        expect(second.locator(".profile-identity")).to_contain_text("@anna")
        click(second, "Редактировать профиль")
        click(second, "Убрать фото")
        expect(second.locator(".profile-photo .profile-avatar")).to_have_text("АП")
        expect(second.locator(".profile-photo img")).to_have_count(0)
        click(second, "Вернуть фото")
        expect(second.locator(".profile-photo img")).to_have_attribute("src", avatar)
        click(second, "Убрать фото")
        submit(second)
        expect(second.locator(".profile-avatar")).to_have_text("АП")
        click(second, "Рейтинг")
        expect(second.locator(".rank-identity .profile-avatar")).to_have_text("АП")
        assert not errors, errors
        browser.close()
    print("PASS: immediate signup, profile edits, owner-only access, second browser, duplicate signup, invalid password")


if __name__ == "__main__":
    main()
