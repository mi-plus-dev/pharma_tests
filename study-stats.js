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
  if(!profileAuth.remote) return profileAuth.current()?.email || '';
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
// Для серии все встроенные вопросы этого круга должны принадлежать одному участнику.
function studyRunCoverage(session, owner){
  const prefix=studyNamespace(owner)+session.runId+'/';
  let questions=0, answered=0;
  session.order.forEach((drug, index)=>{
    if(MY_SET.has(drug)) return;
    questions++;
    if(store.has(prefix+index)) answered++;
  });
  return {questions,answered};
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
    const {questions,answered}=studyRunCoverage(session,owner);
    if(questions>1 && answered===questions && !store.set(prefix+'complete',[day,questions])){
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
      const pending=studyRecords(owner).filter(a=>!a.sent);
      if(pending.length){
        for(let i=0;i<pending.length;i+=100){
          if(owner!==studyOwner()) return;
          const batch=pending.slice(i,i+100);
          const answers=batch.map(({run_id,question,study_day,written,correct})=>({run_id,question,study_day,written,correct}));
          await profileAuth.studyRpc('submit_study_answers',{account:owner,answers},owner);
          for(const a of batch){
            if(!store.set(a.key,[a.study_day,4+Number(a.written)+2*Number(a.correct)])) throw new Error('Недостаточно памяти.');
          }
        }
        // За время отправки могли появиться новые ответы. Завершения отправляем после них.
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
  const cached=remote && store.get(cacheKey);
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
      if(panel.isConnected && owner===studyOwner()){
        panel.querySelector('small').textContent=cached ? 'Последние данные с сервера · нет связи' : 'На этом устройстве · нет связи с рейтингом';
      }
    }
  });
  return `<section class="profile-panel study-panel" id="studyPanel"><h2>Статистика обучения</h2>
    <p>Для серии пройдите целиком хотя бы один встроенный тест за день. Засчитываются оба режима. Любая ошибка во встроенных рецептах прерывает серию.</p>
    <dl class="profile-stats">${statsGrid(cached || local)}</dl>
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
const rankCacheName='pharma-ranking-v1';
const rankCacheLimit=10;
const rankCacheUpdates=new Map();
function rankCacheKey(metric){
  return new URL('./ranking-cache/'+encodeURIComponent(profileServer.url)+'/'+metric,location.href).href;
}
// IndexedDB сохраняет фотографии отдельно от localStorage с учебным прогрессом.
let rankDatabase;
function openRankDatabase(){
  if(!rankDatabase) rankDatabase=new Promise((resolve,reject)=>{
    const open=indexedDB.open('pharma-ranking',1);
    open.onupgradeneeded=()=>open.result.createObjectStore('snapshots');
    open.onsuccess=()=>resolve(open.result);
    open.onerror=()=>reject(open.error);
  }).catch(error=>{ rankDatabase=null; throw error; });
  return rankDatabase;
}
async function rankSnapshot(metric){
  try{
    const db=await openRankDatabase();
    const snapshot=await new Promise((resolve,reject)=>{
      const read=db.transaction('snapshots').objectStore('snapshots').get(rankCacheKey(metric));
      read.onsuccess=()=>resolve(read.result);
      read.onerror=()=>reject(read.error);
    });
    if(Array.isArray(snapshot?.places)) return snapshot;
  }catch{ /* На старых устройствах используем сохранённые места из Cache Storage. */ }
  try{
    const cache=await caches.open(rankCacheName);
    const snapshot=await (await cache.match(rankCacheKey(metric)))?.json();
    if(Array.isArray(snapshot)) return {places:snapshot};
    if(Array.isArray(snapshot?.places)) return snapshot;
  }catch{ /* Кэш может быть недоступен. */ }
  return {places:[]};
}
async function saveRankCache(metric,readers,version){
  const update=Symbol();
  rankCacheUpdates.set(metric,update);
  try{
    const places=[];
    // Запрашиваем фото для сохранённой десятки, даже если до неё ещё не прокрутили.
    for(let i=0;i<readers.length;i+=3){
      if(rankCacheUpdates.get(metric)!==update) return;
      const group=await Promise.all(readers.slice(i,i+3).map(read=>read()));
      group.forEach((avatar,j)=>places.push({place:i+j+1,avatar:avatar || ''}));
    }
    const snapshot={places,version};
    try{
      const db=await openRankDatabase();
      if(rankCacheUpdates.get(metric)!==update) return;
      const tx=db.transaction('snapshots','readwrite');
      tx.objectStore('snapshots').put(snapshot,rankCacheKey(metric));
      await new Promise((resolve,reject)=>{
        tx.oncomplete=resolve;
        tx.onabort=()=>reject(tx.error);
      });
    }catch{
      const cache=await caches.open(rankCacheName);
      if(rankCacheUpdates.get(metric)===update) await cache.put(rankCacheKey(metric),new Response(JSON.stringify(snapshot)));
    }
  }catch{ /* Последний сохранённый рейтинг доступен при сбое сети или хранилища. */ }
}
function rankIdentity(){
  const account=profileAuth.rankingIdentity?.();
  return account ? `${profileAvatar(account)}<span>Вы · ${esc(account.name)}</span>` : '';
}
function refreshRankIdentity(){
  const identity=document.querySelector('[data-rank-identity]');
  if(identity) identity.innerHTML=rankIdentity();
}
function rankRefresh(container,message,checking=false){
  const status=container.querySelector('[data-rank-refresh]');
  status.classList.toggle('refresh-toast',checking);
  status.hidden=!message;
  status.querySelector('span').textContent=message;
}
const rankAvatarLoads=new WeakMap();
const rankAvatarObserver=typeof IntersectionObserver==='function' ? new IntersectionObserver(entries=>{
  for(const {target,isIntersecting} of entries){
    if(!isIntersecting) continue;
    rankAvatarObserver.unobserve(target);
    rankAvatarLoads.get(target)?.();
  }
},{rootMargin:'100px'}) : null;
// Для переключения показателей держим только фото в памяти открытой страницы.
const rankPhotos=new Map();
const rankPhotoLifetime=60_000;
let supportsRankPhotos=true;
function cachedRankPhoto(id){
  const entry=rankPhotos.get(id);
  if(entry && entry.until>Date.now()) return entry.avatar;
  rankPhotos.delete(id);
}
function rememberRankPhoto(id,avatar){
  rankPhotos.delete(id);
  rankPhotos.set(id,{avatar,until:Date.now()+rankPhotoLifetime});
  if(rankPhotos.size>40) rankPhotos.delete(rankPhotos.keys().next().value);
  return avatar;
}
function loadRankPhotos(rows){
  const members=rows.map(row=>row.member_id).filter(id=>id && cachedRankPhoto(id)===undefined);
  if(!members.length || !supportsRankPhotos) return null;
  return profileAuth.studyRpc('study_member_avatars',{members}).then(photos=>{
    if(photos===null){ supportsRankPhotos=false; return null; }
    const result=new Map(photos.map(photo=>[photo.member_id,photo.avatar || '']));
    for(const id of members) rememberRankPhoto(id,result.get(id) || '');
    return result;
  });
}
async function showRankAvatar(target,readPhoto){
  try{
    const src=await readPhoto();
    if(!target.isConnected || !src) return;
    const photo=new Image();
    photo.alt='';
    photo.src=src;
    await photo.decode();
    if(target.isConnected) target.replaceChildren(photo);
  }catch{ /* Инициалы остаются, если фото не загрузилось. */ }
}
function bindRankMember(element,row,metric,batch){
  let profileRequest;
  const readProfile=()=>profileRequest ??= row.profile ? Promise.resolve(row.profile) :
    profileAuth.studyRpc('study_member_profile',{member:row.member_id}).then(rows=>rows[0]).catch(error=>{
      profileRequest=undefined;
      throw error;
    });
  const readPhoto=async()=>{
    if(row.profile) return row.profile.avatar;
    if(!row.member_id) return '';
    const cached=cachedRankPhoto(row.member_id);
    if(cached!==undefined) return cached;
    const photos=await batch;
    if(photos) return photos.get(row.member_id) || '';
    return rememberRankPhoto(row.member_id,(await readProfile())?.avatar || '');
  };
  element.querySelector('.rank-open').addEventListener('click',()=>openRankProfile(row,metric,readProfile));
  if(row.profile || row.member_id){
    const avatar=element.querySelector('.rank-avatar');
    if(rankAvatarObserver){
      rankAvatarLoads.set(avatar,()=>showRankAvatar(avatar,readPhoto));
      rankAvatarObserver.observe(avatar);
    }else showRankAvatar(avatar,readPhoto);
  }
  return readPhoto;
}
function rankMember(row,placement,metric){
  const podium=placement<=3;
  const className=podium?'podium-member place-'+placement:'rank-row';
  const cached=row.cached;
  const name=publicLabel(row.display_name) || 'Участник';
  const initials=name.split(/\s+/u).slice(0,2).map(s=>Array.from(s)[0]).join('').toUpperCase();
  const picture=cached
    ? (row.avatar ? `<img src="${esc(row.avatar)}" alt="">` : '')
    : esc(initials);
  const avatar=`<span class="rank-avatar" aria-hidden="true">${picture}</span>`;
  const identity=cached ? '' : `<span class="rank-name">${esc(name)}${row.mine?' <small>Вы</small>':''}</span>`;
  const unit=metric==='recipes' ? plural(row.score,'рецепт','рецепта','рецептов') :
    metric==='mistakes' ? plural(row.score,'ошибка','ошибки','ошибок') : '';
  const score=cached ? '' : `<b class="rank-score">${metricNumber(metric,row.score)}${podium && unit?' '+unit:''}</b>`;
  const action=row.profile || row.member_id ? 'Открыть профиль' : 'Посмотреть результат';
  const open=cached ? '' : `<button type="button" class="rank-open" aria-haspopup="dialog" aria-label="${action}: ${esc(name)}, место ${placement}"></button>`;
  return `<li class="${className}" value="${placement}">${open}${podium
    ? `${avatar}${identity}${score}${cached?'':`<span class="rank-link" aria-hidden="true">${action} ›</span>`}<span class="rank-step" aria-label="Место ${placement}">${placement}</span>`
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
function insertRankMember(container,row,place,metric,batch){
  const target=container.querySelector(place<=3 ? '.rank-podium' : '.rank-list');
  target.insertAdjacentHTML('beforeend',rankMember(row,place,metric));
  if(!row.cached) return bindRankMember(target.lastElementChild,row,metric,batch);
}
const rankPages=new Map();
let rankVersionAvailable=true;
async function startRanking(container,metric){
  rankAvatarObserver?.disconnect();
  if(profileAuth.remote){
    const snapshot=await rankSnapshot(metric);
    const {places}=snapshot;
    if(!container.isConnected) return;
    container.rankSnapshot=snapshot;
    const previous=rankPages.get(metric);
    if(previous && previous.owner===studyOwner() && navigator.onLine){
      const photos=new Map();
      if(previous.version===snapshot.version){
        places.forEach(({place,avatar})=>photos.set(previous.rows[place-1]?.member_id,avatar));
      }
      previous.rows.slice(0,20).forEach((row,i)=>insertRankMember(container,row,i+1,metric,photos));
    }else{
      for(const {place,avatar} of places) insertRankMember(container,{avatar,cached:true},place,metric);
    }
    container.dataset.rankCached=places.length ? 'true' : 'false';
    if(studyOwner() && !profileAuth.rankingIdentity() && profileAuth.status==='idle' && navigator.onLine){
      profileAuth.load();
    }
  }
  await loadRanking(container,metric);
}
async function loadRanking(container,metric,offset=0,retryDelay=5000){
  const status=container.querySelector('[data-rank-status]'), more=container.querySelector('[data-rank-more]');
  const remote=profileAuth.remote, initial=offset===0, cached=container.dataset.rankCached==='true';
  more.hidden=true;
  status.textContent=initial ? '' : 'Загружаем ещё…';
  if(initial && remote){
    if(!navigator.onLine){
      rankRefresh(container,cached ? 'Последние сохранённые места. Ждём подключения к интернету…' : 'Ждём подключения к интернету…');
      return;
    }
    rankRefresh(container,'Обновляем рейтинг…',true);
  }
  try{
    let rows,version=null;
    const owner=studyOwner();
    if(remote){
      await syncStudy(studyOwner()).catch(()=>{});
      if(initial && rankVersionAvailable){
        version=await profileAuth.studyRpc('study_ranking_version',{metric});
        if(version===null) rankVersionAvailable=false;
      }
      if(!container.isConnected || owner!==studyOwner()) return;
      const previous=rankPages.get(metric);
      if(version && previous?.version===version && previous.owner===owner){
        rows=previous.rows;
      }else{
        const args={metric,start_at:offset};
        rows=await profileAuth.studyRpc('study_leaderboard_members',args) ?? await profileAuth.studyRpc('study_leaderboard',args);
        if(!container.isConnected || owner!==studyOwner()) return;
        if(initial) rankPages.set(metric,{owner,rows,version});
      }
    }else rows=localLeaders(metric).slice(offset,offset+21);
    if(!container.isConnected) return;
    if(initial){
      container.querySelector('.rank-podium').replaceChildren();
      container.querySelector('.rank-list').replaceChildren();
      delete container.dataset.rankCached;
      rankRefresh(container,'');
    }
    const page=rows.slice(0,20);
    const snapshot=container.rankSnapshot;
    if(initial && version){
      for(const [i,row] of page.slice(0,rankCacheLimit).entries()){
        if(!row.member_id) continue;
        if(snapshot?.version===version && snapshot.places[i]) rememberRankPhoto(row.member_id,snapshot.places[i].avatar);
        else rankPhotos.delete(row.member_id);
      }
    }
    const batch=initial && remote ? loadRankPhotos(page.slice(0,rankCacheLimit)) : null;
    const readers=page.map((row,i)=>insertRankMember(container,row,offset+i+1,metric,i<rankCacheLimit ? batch : null));
    if(initial && remote && (!version || snapshot?.version!==version)) saveRankCache(metric,readers.slice(0,rankCacheLimit),version);
    status.textContent=rows.length || offset ? '' : 'Пока нет результатов по этому показателю.';
    more.hidden=rows.length<=20;
    more.dataset.offset=String(offset+20);
    more.textContent='Показать ещё';
  }catch{
    if(!container.isConnected) return;
    if(initial && remote){
      rankRefresh(container,cached ? 'Последние сохранённые места. Ждём ответа сервера…' : 'Ждём ответа сервера…');
      setTimeout(()=>{
        if(container.isConnected) loadRanking(container,metric,0,Math.min(retryDelay*2,60000));
      },retryDelay);
      return;
    }
    status.textContent='Не удалось загрузить рейтинг.';
    more.hidden=false; more.textContent='Повторить'; more.dataset.offset=String(offset);
  }
}
function viewRanking(){
  setTop({});
  const metric=rankingMetric;
  queueMicrotask(()=>{
    const container=document.getElementById('rankingResults');
    if(container && metric===rankingMetric) startRanking(container,metric);
  });
  return `<header class="page-head"><h1>Рейтинг</h1><p>${profileAuth.remote?'Участники тренажёра':'Участники на этом устройстве'}</p><div class="rank-identity" data-rank-identity>${rankIdentity()}</div></header>
    <div class="rank-tabs" role="group" aria-label="Показатель рейтинга">${Object.entries(STUDY_METRICS).map(([key,m])=>`<button type="button" data-rank-metric="${key}" aria-pressed="${key===metric}">${m.tab}</button>`).join('')}</div>
    <section class="ranking-results" id="rankingResults">
    <div class="rank-refresh refresh-toast" role="status" data-rank-refresh${profileAuth.remote?'':' hidden'}><span>${profileAuth.remote?'Обновляем рейтинг…':''}</span></div>
    <h2>${STUDY_METRICS[metric].label}</h2><p>${STUDY_METRICS[metric].hint}</p>
    <ol class="rank-podium" aria-label="Пьедестал"></ol><ol class="rank-list" start="4" aria-label="Остальные участники"></ol>
    <p role="status" data-rank-status></p><button type="button" class="btn btn-secondary" data-rank-more hidden>Показать ещё</button></section>`;
}
document.addEventListener('click',event=>{
  const metric=event.target.closest('[data-rank-metric]')?.dataset.rankMetric;
  if(metric && hasOwn(STUDY_METRICS,metric) && metric!==rankingMetric){ rankingMetric=metric; render(); }
  const more=event.target.closest('[data-rank-more]');
  if(more) loadRanking(more.parentElement,rankingMetric,Number(more.dataset.offset));
});
window.addEventListener('profile-session-change',refreshRankIdentity);
window.addEventListener('storage',event=>{
  if(profileAuth.remote && (!event.key || event.key.startsWith(profileAuth.sessionKey))) refreshRankIdentity();
});
window.addEventListener('offline',()=>{
  if(mode==='ranking' && profileAuth.remote){
    const container=document.getElementById('rankingResults');
    if(!container) return;
    const cached=container.dataset.rankCached==='true';
    if(!cached) render();
    else rankRefresh(container,'Последние сохранённые места. Ждём подключения к интернету…');
  }
});
window.addEventListener('online',()=>{
  if(mode==='profile' && profileAuth.remote) profileAuth.load();
  if(mode==='ranking' || mode==='profile') render();
  else if(profileAuth.remote) syncStudy(studyOwner()).catch(()=>{});
});
