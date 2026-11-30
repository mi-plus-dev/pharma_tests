// Одна запись на проверенный вопрос. Повторная синхронизация сохраняет тот же ключ.
const STUDY_METRICS = {
  recipes:{label:'Верно написано рецептов',tab:'Рецепты',hint:'Полностью верные ответы в режиме «Впиши сам».'},
  streak:{label:'Лучшая серия без ошибок',tab:'Серия',hint:'Дни подряд, в каждый из которых полностью пройден встроенный тест и не было ошибок.'},
  mistakes:{label:'Ошибочные ответы',tab:'Ошибки',hint:'Выше участники с меньшим числом ошибок. При равенстве учитывается число проверенных ответов.'}
};
const studyPrefix='pharma_answers_v1:';
function studyRunId(){
  if(crypto.randomUUID) return crypto.randomUUID();
  const bytes=crypto.getRandomValues(new Uint8Array(16));
  bytes[6]=(bytes[6]&15)|64; bytes[8]=(bytes[8]&63)|128;
  const hex=Array.from(bytes,b=>b.toString(16).padStart(2,'0')).join('');
  return [hex.slice(0,8),hex.slice(8,12),hex.slice(12,16),hex.slice(16,20),hex.slice(20)].join('-');
}
function studyOwner(){
  const account=profileAuth.current();
  if(!profileAuth.remote) return account?.email || '';
  // В офлайне профиль мог ещё не загрузиться. Сервер повторно проверит владельца при отправке.
  return store.get(profileAuth.sessionKey)?.user?.id || '';
}
function studyNamespace(owner){
  return studyPrefix + (profileAuth.remote ? profileServer.url : 'local') + '/' + encodeURIComponent(owner) + '/';
}
function studyKeys(prefix){
  try{ return Object.keys(localStorage).filter(key=>key.startsWith(prefix)); }catch{ return []; }
}
function studyRecords(owner){
  const prefix=studyNamespace(owner);
  return studyKeys(prefix).map(key=>{
    const value=store.get(key);
    const [run_id,position]=key.slice(prefix.length).split('/');
    if(!Array.isArray(value) || position==='complete') return null;
    return {key,run_id,question:Number(position),study_day:value[0],written:!!(value[1]&1),correct:!!(value[1]&2),sent:!!(value[1]&4)};
  }).filter(Boolean);
}
function studyCompletions(owner){
  const prefix=studyNamespace(owner);
  return studyKeys(prefix).filter(key=>key.endsWith('/complete')).flatMap(key=>{
    const value=store.get(key);
    return Array.isArray(value) ? [{key,run_id:key.slice(prefix.length,-'/complete'.length),
      study_day:value[0],questions:value[1],sent:!!value[2]}] : [];
  });
}
function recordStudyAnswer(session,written,correct){
  const owner=studyOwner(), date=new Date();
  const day=[date.getFullYear(),String(date.getMonth()+1).padStart(2,'0'),String(date.getDate()).padStart(2,'0')].join('-');
  const prefix=studyNamespace(owner)+session.runId+'/';
  const key=prefix+session.pos;
  if(!MY_SET.has(session.order[session.pos]) && !store.has(key) &&
     !store.set(key,[day,Number(written)+2*Number(correct)])){
    announce('Не удалось сохранить статистику на устройстве.');
    return;
  }

  const config=SESSION[session.mode];
  if(!config.dynamic && session.state.every(answer=>answer.checked) && !store.has(prefix+'complete')){
    const questions=session.order.filter(drug=>!MY_SET.has(drug)).length;
    if(questions>1 && !store.set(prefix+'complete',[day,questions])){
      announce('Не удалось сохранить завершение теста на устройстве.');
    }
  }
  if(profileAuth.remote && owner) syncStudy(owner).catch(()=>{});
}
function summarizeStudy(records,completions){
  const wrongDays=new Set(), wrongRuns=new Set(), correctByRun=new Map();
  let recipes=0,mistakes=0,streak=0,consecutive=0,previous=null;
  for(const answer of records){
    if(answer.correct){
      if(answer.written) recipes++;
      correctByRun.set(answer.run_id,(correctByRun.get(answer.run_id) || 0)+1);
    }else{
      mistakes++;
      wrongDays.add(answer.study_day);
      wrongRuns.add(answer.run_id);
    }
  }
  const days=new Set(completions.filter(run=>!wrongDays.has(run.study_day) && !wrongRuns.has(run.run_id) && correctByRun.get(run.run_id)===run.questions)
    .map(run=>run.study_day));
  for(const day of [...days.keys()].sort()){
    const ordinal=Date.parse(day+'T00:00:00Z')/86400000;
    consecutive=ordinal===previous+1 ? consecutive+1 : 1;
    streak=Math.max(streak,consecutive); previous=ordinal;
  }
  return {recipes,mistakes,streak,attempts:records.length};
}
const studySyncs=new Map();
function syncStudy(owner){
  if(!owner || !profileAuth.remote) return Promise.resolve();
  if(studySyncs.has(owner)) return studySyncs.get(owner);
  const task=(async()=>{
    while(owner===studyOwner()){
      const batch=studyRecords(owner).filter(a=>!a.sent).slice(0,100);
      if(batch.length){
        const answers=batch.map(({run_id,question,study_day,written,correct})=>({run_id,question,study_day,written,correct}));
        await profileAuth.studyRpc('submit_study_answers',{account:owner,answers},owner);
        for(const a of batch){
          if(!store.set(a.key,[a.study_day,4+Number(a.written)+2*Number(a.correct)])) throw new Error('Недостаточно памяти.');
        }
        continue;
      }
      const completed=studyCompletions(owner).filter(run=>!run.sent).slice(0,100);
      if(!completed.length) break;
      const runs=completed.map(({run_id,study_day,questions})=>({run_id,study_day,questions}));
      const saved=await profileAuth.studyRpc('submit_study_completions',{account:owner,runs},owner);
      if(saved===null) break;
      for(const run of completed){
        if(!store.set(run.key,[run.study_day,run.questions,true])) throw new Error('Недостаточно памяти.');
      }
    }
  })().finally(()=>studySyncs.delete(owner));
  studySyncs.set(owner,task); return task;
}
function metricNumber(key,n){
  return Number(n).toLocaleString('ru-RU')+(key==='streak' ? ' '+plural(n,'день','дня','дней') : '');
}
function statsGrid(stats,keys=Object.keys(STUDY_METRICS)){
  return keys.map(key=>`<div><dt>${STUDY_METRICS[key].label}</dt><dd>${metricNumber(key,stats[key] || 0)}</dd></div>`).join('');
}
function studyPanel(){
  const owner=studyOwner(), remote=profileAuth.remote && owner;
  const cacheKey='pharma_totals_v2:'+studyNamespace(owner);
  const local=summarizeStudy(studyRecords(owner),studyCompletions(owner));
  if(remote) queueMicrotask(async()=>{
    const panel=document.getElementById('studyPanel');
    if(!panel) return;
    try{
      await syncStudy(owner);
      const [stats]=await profileAuth.studyRpc('my_study_stats',{},owner);
      const totals=stats || {recipes:0,streak:0,mistakes:0};
      store.set(cacheKey,totals);
      if(panel.isConnected && owner===studyOwner()){
        panel.querySelector('dl').innerHTML=statsGrid(totals);
        panel.querySelector('small').textContent='По всем устройствам';
      }
    }catch{
      if(panel.isConnected){
        panel.querySelector('dl').innerHTML=statsGrid(local);
        panel.querySelector('small').textContent='На этом устройстве · нет связи с рейтингом';
      }
    }
  });
  return `<section class="profile-panel study-panel" id="studyPanel"><h2>Статистика обучения</h2>
    <p>Для серии пройдите целиком хотя бы один встроенный тест за день. Засчитываются оба режима. Любая ошибка во встроенных рецептах прерывает серию.</p>
    <dl class="profile-stats">${statsGrid((remote && store.get(cacheKey)) || local)}</dl>
    <small>${remote?'Синхронизация…':owner?'На этом устройстве':'Гостевой прогресс на этом устройстве'}</small></section>`;
}
function publicLabel(value){
  return /[^\s@]+@[^\s@]+/.test(value || '') ? '' : String(value || '').trim();
}
function localLeaders(metric){
  const owner=studyOwner();
  return studyKeys(profileAuth.prefix).map(key=>store.get(key)).filter(a=>a?.email).map(a=>{
    const stats=summarizeStudy(studyRecords(a.email),studyCompletions(a.email));
    const name=publicLabel(a.name) || 'Участник', nick=publicLabel(a.nick);
    return {id:a.email,profile:{name,nick,avatar:a.avatar,bio:a.bio,...stats},display_name:nick || name,score:stats[metric],attempts:stats.attempts,mine:a.email===owner};
  }).filter(row=>row.attempts && (metric==='mistakes' || row.score>0))
    .sort((a,b)=>(metric==='mistakes'?a.score-b.score:b.score-a.score) || b.attempts-a.attempts || a.id.localeCompare(b.id));
}
let rankingMetric='recipes';
const rankAvatarLoads=new WeakMap();
const rankAvatarObserver=typeof IntersectionObserver==='function' ? new IntersectionObserver(entries=>{
  for(const {target,isIntersecting} of entries){
    if(!isIntersecting) continue;
    rankAvatarObserver.unobserve(target);
    rankAvatarLoads.get(target)?.();
  }
},{rootMargin:'100px'}) : null;
async function showRankAvatar(target,readProfile){
  try{
    const profile=await readProfile();
    if(!target.isConnected || !profile?.avatar) return;
    const photo=new Image();
    photo.alt='';
    photo.src=profile.avatar;
    await photo.decode();
    if(target.isConnected) target.replaceChildren(photo);
  }catch{ /* Инициалы остаются, если фото не загрузилось. */ }
}
function bindRankMember(element,row,metric){
  let profileRequest;
  const readProfile=()=>profileRequest ??= row.profile ? Promise.resolve(row.profile) :
    profileAuth.studyRpc('study_member_profile',{member:row.member_id}).then(rows=>rows[0]).catch(error=>{
      profileRequest=undefined;
      throw error;
    });
  element.querySelector('.rank-open').addEventListener('click',()=>openRankProfile(row,metric,readProfile));
  if(row.profile || row.member_id){
    const avatar=element.querySelector('.rank-avatar');
    if(rankAvatarObserver){
      rankAvatarLoads.set(avatar,()=>showRankAvatar(avatar,readProfile));
      rankAvatarObserver.observe(avatar);
    }else showRankAvatar(avatar,readProfile);
  }
}
function rankMember(row,index,metric){
  const placement=index+1, podium=placement<=3;
  const className=podium?'podium-member place-'+placement:'rank-row';
  const name=publicLabel(row.display_name) || 'Участник', initials=name.split(/\s+/u).slice(0,2).map(s=>Array.from(s)[0]).join('').toUpperCase();
  const avatar=`<span class="rank-avatar" aria-hidden="true">${esc(initials)}</span>`;
  const identity=`<span class="rank-name">${esc(name)}${row.mine?' <small>Вы</small>':''}</span>`;
  const score=`<b class="rank-score">${metricNumber(metric,row.score)}</b>`;
  const action=row.profile || row.member_id ? 'Открыть профиль' : 'Посмотреть результат';
  const open=`<button type="button" class="rank-open" aria-haspopup="dialog" aria-label="${action}: ${esc(name)}, место ${placement}"></button>`;
  return `<li class="${className}" value="${placement}">${open}${podium
    ? `${avatar}${identity}${score}<span class="rank-step" aria-label="Место ${placement}">${placement}</span>`
    : `<span class="rank-position">${placement}</span>${avatar}${identity}${score}`}</li>`;
}
async function openRankProfile(row,metric,readProfile){
  if(!row.profile && !row.member_id){
    const name=publicLabel(row.display_name) || 'Участник';
    openSheet(`<h2 class="sheet-title" id="sheetTitle">${esc(name)}</h2>
      <dl class="profile-stats">${statsGrid({[metric]:row.score},[metric])}</dl>${CLOSE_BTN}`);
    return;
  }
  openSheet(`<h2 class="sheet-title" id="sheetTitle">Профиль участника</h2>
    <section class="rank-profile-body" aria-live="polite">Загружаем профиль…</section>${CLOSE_BTN}`);
  const body=sheetRoot.querySelector('.rank-profile-body');
  try{
    const account=await readProfile();
    if(!body.isConnected) return;
    if(!account){ body.textContent='Профиль больше не доступен в рейтинге.'; return; }
    body.innerHTML=`<div class="profile-identity">${profileAvatar(account)}<div><h3>${esc(account.name)}</h3>
      ${account.nick ? `<p>@${esc(account.nick)}</p>` : ''}</div></div>${profileBio(account.bio)}<dl class="profile-stats">${statsGrid(account)}</dl>`;
  }catch{ if(body.isConnected) body.textContent='Не удалось загрузить профиль. Откройте его ещё раз.'; }
}
async function loadRanking(container,metric,offset=0){
  const status=container.querySelector('[role=status]'), more=container.querySelector('[data-rank-more]');
  more.hidden=true; status.textContent='Загружаем результаты…';
  try{
    let rows;
    if(profileAuth.remote){
      await syncStudy(studyOwner());
      const args={metric,start_at:offset};
      rows=await profileAuth.studyRpc('study_leaderboard_members',args) ?? await profileAuth.studyRpc('study_leaderboard',args);
    }else rows=localLeaders(metric).slice(offset,offset+21);
    if(!container.isConnected) return;
    const podium=container.querySelector('.rank-podium'), list=container.querySelector('.rank-list');
    rows.slice(0,20).forEach((row,i)=>{
      const index=offset+i;
      const target=index<3 ? podium : list;
      target.insertAdjacentHTML('beforeend',rankMember(row,index,metric));
      bindRankMember(target.lastElementChild,row,metric);
    });
    status.textContent=rows.length || offset ? '' : 'Пока нет результатов по этому показателю.';
    more.hidden=rows.length<=20;
    more.dataset.offset=String(offset+20);
  }catch{
    if(!container.isConnected) return;
    status.textContent='Не удалось загрузить рейтинг.';
    more.hidden=false; more.textContent='Повторить'; more.dataset.offset=String(offset);
    return;
  }
  more.textContent='Показать ещё';
}
function viewRanking(){
  setTop({});
  const metric=rankingMetric;
  queueMicrotask(()=>{
    const container=document.getElementById('rankingResults');
    if(container && metric===rankingMetric) loadRanking(container,metric);
  });
  return `<header class="page-head"><h1>Рейтинг</h1><p>${profileAuth.remote?'Участники тренажёра':'Участники на этом устройстве'}</p></header>
    <div class="rank-tabs" role="group" aria-label="Показатель рейтинга">${Object.entries(STUDY_METRICS).map(([key,m])=>`<button type="button" data-rank-metric="${key}" aria-pressed="${key===metric}">${m.tab}</button>`).join('')}</div>
    <section class="ranking-results" id="rankingResults"><h2>${STUDY_METRICS[metric].label}</h2><p>${STUDY_METRICS[metric].hint}</p>
    <ol class="rank-podium" aria-label="Пьедестал"></ol><ol class="rank-list" start="4" aria-label="Остальные участники"></ol>
    <p role="status"></p><button type="button" class="btn btn-secondary" data-rank-more hidden>Показать ещё</button></section>`;
}
document.addEventListener('click',event=>{
  const metric=event.target.closest('[data-rank-metric]')?.dataset.rankMetric;
  if(metric && Object.hasOwn(STUDY_METRICS,metric) && metric!==rankingMetric){ rankingMetric=metric; render(); }
  const more=event.target.closest('[data-rank-more]');
  if(more) loadRanking(more.parentElement,rankingMetric,Number(more.dataset.offset));
});
window.addEventListener('online',()=>{
  if(mode==='ranking' || mode==='profile') render();
  else if(profileAuth.remote) syncStudy(studyOwner()).catch(()=>{});
});
