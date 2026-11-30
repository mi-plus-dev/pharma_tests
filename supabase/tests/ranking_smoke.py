"""Run against the same local Supabase setup as profile_smoke.py."""
import os
import secrets
from playwright.sync_api import expect, sync_playwright
from profile_smoke import app, click, fill, register, submit, upload_avatar


def main():
    with sync_playwright() as pw:
        browser = pw.chromium.launch(executable_path=os.getenv("CHROMIUM_PATH"))
        owner_page = browser.new_page()
        email = f"rank-{secrets.token_hex(8)}@example.test"
        nick = "rank-" + secrets.token_hex(4)
        owner = register(owner_page, email, secrets.token_urlsafe(18))
        click(owner_page, "Редактировать профиль")
        bio = "Учу латынь 🌿\nЛюблю <книги> и музыку"
        fill(owner_page, name="Участник", nick=nick, bio=bio)
        upload_avatar(owner_page)
        submit(owner_page)
        avatar = owner_page.locator(".profile-identity img").get_attribute("src")
        # Use the normal answer handler, including its double-submit protection.
        owner_page.evaluate("""()=>{
          go('write');
          const s=cur(), d=s.order[0];
          s.state[0].typed={latin:d[4].split(' (')[0],dose:d[1],group:d[3]};
          check();check();
        }""")
        owner_page.evaluate("""async()=>{await syncStudy(studyOwner());go('profile')}""")
        expect(owner_page.locator("#studyPanel small")).to_have_text("По всем устройствам")
        expect(owner_page.locator("#studyPanel dd")).to_have_text(["1", "0 дней", "0"])
        summary = owner_page.evaluate("""async()=>{
          const owner=studyOwner();
          const runs=['2024-04-01','2024-04-02','2024-04-03'].map(study_day=>({run_id:studyRunId(),study_day,questions:2}));
          const answers=runs.flatMap(({run_id,study_day},i)=>[0,1].map(question=>({
            run_id,study_day,question,correct:i!==2 || question===0,written:false
          })));
          const args={account:owner,answers};
          const first=await profileAuth.studyRpc('submit_study_answers',args,owner);
          const repeat=await profileAuth.studyRpc('submit_study_answers',args,owner);
          await profileAuth.studyRpc('submit_study_completions',{account:owner,runs},owner);
          const [totals]=await profileAuth.studyRpc('my_study_stats',{},owner);
          return {first,repeat,totals};
        }""")
        assert summary == {"first": 6, "repeat": 0, "totals": {"recipes": 1, "streak": 2, "mistakes": 1}}
        public = browser.new_page()
        public.goto(app)
        click(public, "Продолжить без профиля")
        public.get_by_role("button", name="Рейтинг", exact=True).click()
        entry = public.locator(".podium-member").filter(has_text=nick)
        expect(entry.locator(".rank-avatar img")).to_have_attribute("src", avatar)
        public.get_by_role("button", name="Открыть профиль: " + nick, exact=False).click()
        dialog = public.get_by_role("dialog")
        expect(dialog).to_contain_text("Участник")
        expect(dialog).to_contain_text("@" + nick)
        assert dialog.locator(".profile-bio p").text_content() == bio
        expect(dialog).not_to_contain_text(email)
        expect(dialog.locator(".profile-avatar img")).to_have_attribute("src", avatar)
        expect(dialog.locator("dd")).to_have_text(["1", "2 дня", "1"])
        fields = public.evaluate("async id => Object.keys((await profileAuth.studyRpc('study_member_profile',{member:id}))[0])", owner)
        assert set(fields) == {"name", "nick", "avatar", "bio", "recipes", "streak", "mistakes"}
        click(public, "Закрыть")
        public.get_by_role("button", name="Серия", exact=True).click()
        expect(public.locator(".rank-podium")).to_contain_text("2 дня")
        # During a staged rollout the old ranking can still show the selected result.
        public.route("**/rpc/study_leaderboard_members", lambda route: route.fulfill(
            status=404, content_type="application/json", body='{"code":"PGRST202"}'
        ))
        click(public, "Рецепты")
        public.get_by_role("button", name="Посмотреть результат: " + nick).click()
        expect(public.get_by_role("dialog").locator("dd")).to_have_text(["1"])
        click(public, "Закрыть")
        second = browser.new_page()
        register(second, f"rank-{secrets.token_hex(8)}@example.test", secrets.token_urlsafe(18))
        allowed = second.evaluate("""async owner=>{
          try{await profileAuth.studyRpc('submit_study_answers',{account:owner,answers:[]});return true}
          catch{return false}
        }""", owner)
        assert not allowed
        click(owner_page, "Редактировать профиль")
        fill(owner_page, name=email, nick=email, bio="")
        submit(owner_page)
        expect(owner_page.locator(".profile-identity")).to_contain_text("@" + email)
        masked = second.evaluate("id=>profileAuth.studyRpc('study_member_profile',{member:id})", owner)
        assert masked[0]["name"] == "Участник" and not masked[0]["nick"]
        assert masked[0]["bio"] == ""
        expect(owner_page.locator(".profile-bio")).to_have_count(0)
        own_public = second.evaluate("id=>profileAuth.studyRpc('study_member_profile',{member:id})", second.evaluate("studyOwner()"))
        assert own_public == []
        assert second.evaluate("profileAuth.studyRpc('my_study_stats',{})") == []
        completed = second.evaluate("""async()=>{
          const owner=studyOwner(), results=[];
          for(const [block,mode] of ['study','writeBlock'].entries()){
            openBlock(mode,block);
            const run=cur();
            const answer=pos=>{
              run.pos=pos;
              const d=run.order[pos], st=run.state[pos];
              if(mode==='study') st.sel=rightOf(d);
              else st.typed={latin:d[4].split(' (')[0],dose:d[1],group:d[3]};
              check();
            };
            // Reaching the end with a skipped question cannot complete the test.
            for(let pos=1;pos<run.order.length;pos++) answer(pos);
            const before=studyCompletions(owner).length;
            answer(0);
            await syncStudy(owner);
            const local=summarizeStudy(studyRecords(owner),studyCompletions(owner));
            const [remote]=await profileAuth.studyRpc('my_study_stats',{},owner);
            results.push([before,studyCompletions(owner).length,local.streak,remote.streak]);
          }
          return results;
        }""")
        assert completed == [[0, 1, 1, 1], [1, 2, 1, 1]]
        browser.close()
    print("PASS: built-in answer, idempotency, streaks, public ranking and ownership")


if __name__ == "__main__":
    main()
