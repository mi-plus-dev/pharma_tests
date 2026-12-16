// Одна запись на проверенный вопрос. Повторная синхронизация сохраняет тот же ключ.
const STUDY_METRICS = {
  recipes:{label:'Верно написано рецептов',tab:'Рецепты',hint:'Полностью верные ответы в режиме «Впиши сам».'},
  streak:{label:'Лучшая серия без ошибок',tab:'Серия',hint:'Верные ответы подряд в тестах и в режиме «Впиши сам».'},
  tests:{label:'Верно решено тестов',tab:'Тесты',hint:'Засчитываются вопросы, в которых верно выбраны все три ответа.'},
  mistakes:{label:'Ошибочные ответы'}
};
const PROFILE_METRICS=['recipes','streak','mistakes'];
const RANK_METRICS=['recipes','streak','tests'];
const MEMBER_METRICS=[...RANK_METRICS,'mistakes'];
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
    return {key,run_id,question:Number(position),study_day:value[0],written:!!(value[1]&1),correct:!!(value[1]&2),sent:!!(value[1]&4),timeSent:!!(value[1]&8),answered_at_ms:value[2] ?? null};
  }).filter(Boolean);
}
function recordStudyAnswer(session,written,correct){
  const owner=studyOwner(), date=new Date();
  const day=[date.getFullYear(),String(date.getMonth()+1).padStart(2,'0'),String(date.getDate()).padStart(2,'0')].join('-');
  const prefix=studyNamespace(owner)+session.runId+'/';
  const key=prefix+session.pos;
  if(!MY_SET.has(session.order[session.pos]) && !store.has(key) &&
     !store.set(key,[day,Number(written)+2*Number(correct),date.getTime()])){
    announce('Не удалось сохранить статистику на устройстве.');
    return;
  }

  if(profileAuth.remote && owner) syncStudy(owner).catch(()=>{});
}
function summarizeStudy(records){
  const legacy=records.filter(answer=>answer.answered_at_ms==null);
  const recent=records.filter(answer=>answer.answered_at_ms!=null);
  legacy.sort((a,b)=>a.run_id.localeCompare(b.run_id) || a.question-b.question);
  recent.sort((a,b)=>a.answered_at_ms-b.answered_at_ms || a.run_id.localeCompare(b.run_id) || a.question-b.question);
  let recipes=0,tests=0,mistakes=0,streak=0;
  for(const [answers,historical] of [[legacy,true],[recent,false]]){
    let consecutive=0,previous;
    for(const answer of answers){
      if(historical && (answer.run_id!==previous?.run_id || answer.question!==previous.question+1)) consecutive=0;
      if(answer.correct){
        if(answer.written) recipes++; else tests++;
        streak=Math.max(streak,++consecutive);
      }else{
        mistakes++;
        consecutive=0;
      }
      previous=answer;
    }
  }
  return {recipes,tests,mistakes,streak,attempts:records.length};
}
const studySyncs=new Map();
function syncStudy(owner){
  if(!owner || !profileAuth.remote) return Promise.resolve();
  if(studySyncs.has(owner)) return studySyncs.get(owner);
  const task=(async()=>{
    const versioned=await hasRemoteAnswerStreak();
    while(owner===studyOwner()){
      const pending=studyRecords(owner).filter(a=>!a.sent || (versioned && a.answered_at_ms!=null && !a.timeSent));
      if(!pending.length) break;
      for(let i=0;i<pending.length;i+=100){
        if(owner!==studyOwner()) return;
        const batch=pending.slice(i,i+100);
        const answers=batch.map(({run_id,question,study_day,written,correct,answered_at_ms})=>({run_id,question,study_day,written,correct,answered_at_ms}));
        await profileAuth.studyRpc('submit_study_answers',{account:owner,answers},owner);
        for(const a of batch){
          const flags=Number(a.written)+2*Number(a.correct)+4+(versioned ? 8 : 0);
          if(!store.set(a.key,[a.study_day,flags,a.answered_at_ms])) throw new Error('Недостаточно памяти.');
        }
      }
    }
  })().finally(()=>studySyncs.delete(owner));
  studySyncs.set(owner,task); return task;
}
function metricNumber(n){
  return Number(n).toLocaleString('ru-RU');
}
let studyStreakCapability;
function hasRemoteAnswerStreak(){
  if(!studyStreakCapability){
    studyStreakCapability=profileAuth.studyRpc('study_answer_streak_version',{}).then(version=>version===2).catch(()=>{
      studyStreakCapability=null;
      return false;
    });
  }
  return studyStreakCapability;
}
function statsGrid(stats,keys=PROFILE_METRICS){
  return keys.map(key=>`<div><dt>${STUDY_METRICS[key].label}</dt><dd>${stats[key]===null ? '—' : metricNumber(stats[key] || 0)}</dd></div>`).join('');
}
function studyPanel(){
  const owner=studyOwner(), remote=profileAuth.remote && owner;
  const namespace=studyNamespace(owner);
  const cacheKey='pharma_totals_v3:'+namespace;
  const local=summarizeStudy(studyRecords(owner));
  const cached=remote && store.get(cacheKey);
  const legacy=remote && store.get('pharma_totals_v2:'+namespace);
  const displayed={...(cached || legacy || local),streak:Math.max(cached?.streak || 0,local.streak)};
  if(remote) queueMicrotask(refreshStudyPanel);
  return `<section class="profile-panel study-panel" id="studyPanel"><h2>Статистика обучения</h2>
    <dl class="profile-stats">${statsGrid(displayed)}</dl></section>`;
}
async function refreshStudyPanel(){
  const panel=document.getElementById('studyPanel'), owner=studyOwner();
  if(!panel || !owner || !profileAuth.remote || panel.refreshing || !navigator.onLine) return;
  panel.refreshing=true;
  try{
    await syncStudy(owner);
    const [[stats],versioned]=await Promise.all([
      profileAuth.studyRpc('my_study_stats',{},owner),hasRemoteAnswerStreak()
    ]);
    if(!panel.isConnected || owner!==studyOwner()) return;
    const totals={recipes:stats?.recipes || 0,mistakes:stats?.mistakes || 0,
      streak:versioned ? (Number(stats?.streak) || 0) : summarizeStudy(studyRecords(owner)).streak};
    const key='pharma_totals_v3:'+studyNamespace(owner), cached=store.get(key);
    const metrics=PROFILE_METRICS;
    if(metrics.some(metric=>cached?.[metric]!==totals[metric])) store.set(key,totals);
    panel.querySelectorAll('dd').forEach((value,i)=>{
      const text=metricNumber(totals[metrics[i]]);
      if(value.textContent!==text) value.textContent=text;
    });
  }catch{ /* Сохранённая статистика остаётся на экране до следующей синхронизации. */ }
  finally{ panel.refreshing=false; }
}
function publicLabel(value){
  return /[^\s@]+@[^\s@]+/.test(value || '') ? '' : String(value || '').trim();
}
function localLeaders(metric){
  const owner=studyOwner();
  return studyKeys(profileAuth.prefix).map(key=>store.get(key)).filter(a=>a?.email).map(a=>{
    const stats=summarizeStudy(studyRecords(a.email));
    const name=publicLabel(a.name) || 'Участник', nick=publicLabel(a.nick);
    return {id:a.email,profile:{name,nick,avatar:a.avatar,bio:a.bio,...stats},display_name:nick || name,score:stats[metric],attempts:stats.attempts,mine:a.email===owner};
  }).filter(row=>row.score>0)
    .sort((a,b)=>b.score-a.score || b.attempts-a.attempts || a.id.localeCompare(b.id));
}
let rankingMetric='recipes';
const rankCacheName='pharma-ranking-v1';
const rankCacheLimit=10;
const rankPageSize=20;
const rankCacheUpdates=new Map();
function rankCacheKey(metric){
  return new URL('./ranking-cache/'+encodeURIComponent(profileServer.url)+'/'+(metric==='streak'?'answer-streak':metric),location.href).href;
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
async function saveRankCache(metric,readers,page){
  const update=Symbol();
  rankCacheUpdates.set(metric,update);
  try{
    const places=[];
    let photosComplete=true;
    // Запрашиваем фото для сохранённой десятки, даже если до неё ещё не прокрутили.
    for(let i=0;i<readers.length;i+=3){
      if(rankCacheUpdates.get(metric)!==update) return;
      const group=await Promise.all(readers.slice(i,i+3).map(async read=>{
        try{ return await read(); }catch{ photosComplete=false; return ''; }
      }));
      group.forEach((avatar,j)=>{
        const index=i+j, row=page.rows[index];
        const entry={place:index+1,avatar:avatar || '',display_name:publicLabel(row.display_name) || 'Участник'};
        if(index<3){
          entry.score=row.score;
          if(row.member_id) entry.member_id=row.member_id;
          else if(row.mine) entry.mineFor=page.owner;
        }
        places.push(entry);
      });
    }
    const snapshot={places,version:photosComplete ? page.version : null,format:2};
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
function refreshRankingOwner(){
  const container=document.getElementById('rankingResults');
  if(container && container.rankOwner!==studyOwner()) render();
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
    if(!target.isConnected || !src || target.firstElementChild?.getAttribute('src')===src) return;
    const photo=new Image();
    photo.alt='';
    photo.src=src;
    await photo.decode();
    if(target.isConnected) target.replaceChildren(photo);
  }catch{ /* Инициалы остаются, если фото не загрузилось. */ }
}
function bindRankMember(element,row,metric,batch,photosById){
  let profileRequest;
  const readProfile=()=>profileRequest ??= row.profile ? Promise.resolve(row.profile) :
    profileAuth.studyRpc('study_member_profile',{member:row.member_id}).then(rows=>rows[0]).catch(error=>{
      profileRequest=undefined;
      throw error;
    });
  const readPhoto=async()=>{
    if(row.profile) return row.profile.avatar;
    if(!row.member_id) return '';
    if(photosById?.has(row.member_id)) return photosById.get(row.member_id);
    const cached=cachedRankPhoto(row.member_id);
    if(cached!==undefined) return cached;
    const photos=await batch;
    if(photos) return photos.get(row.member_id) || '';
    return rememberRankPhoto(row.member_id,(await readProfile())?.avatar || '');
  };
  const photo=async()=>{
    const src=await readPhoto();
    if(row.member_id) photosById?.set(row.member_id,src);
    return src;
  };
  element.querySelector('.rank-open').addEventListener('click',()=>openRankProfile(row,metric,readProfile));
  if(row.profile || row.member_id){
    const avatar=element.querySelector('.rank-avatar');
    if(rankAvatarObserver){
      rankAvatarLoads.set(avatar,()=>showRankAvatar(avatar,photo));
      rankAvatarObserver.observe(avatar);
    }else showRankAvatar(avatar,photo);
  }
  return photo;
}
function rankInitials(row){
  return (publicLabel(row.display_name) || 'Участник').split(/\s+/u).slice(0,2).map(s=>Array.from(s)[0]).join('').toUpperCase();
}
function rankMember(row,placement,metric,photosById){
  const podium=placement<=3;
  const className=podium?'podium-member place-'+placement:'rank-row';
  const cached=row.cached;
  const name=publicLabel(row.display_name) || 'Участник';
  const photo=cached ? row.avatar : row.profile?.avatar ?? photosById?.get(row.member_id) ?? cachedRankPhoto(row.member_id);
  const missingName=cached && !row.display_name; // Старый кэш мог содержать только фото.
  const picture=photo ? `<img src="${esc(photo)}" alt="">` : missingName ? '' : esc(rankInitials(row));
  const avatar=`<span class="rank-avatar" aria-hidden="true">${picture}</span>`;
  const identity=missingName ? '' : `<span class="rank-name">${esc(name)}${row.mine?' <small>Вы</small>':''}</span>`;
  const unit=metric==='streak' ? plural(row.score,'ответ','ответа','ответов') :
    metric==='recipes' ? plural(row.score,'рецепт','рецепта','рецептов') :
    plural(row.score,'тест','теста','тестов');
  const score=cached ? '' : `<b class="rank-score">${metricNumber(row.score)}${podium && unit?' '+unit:''}</b>`;
  const action=row.profile || row.member_id ? 'Открыть профиль' : 'Посмотреть результат';
  const open=cached ? '' : `<button type="button" class="rank-open" aria-haspopup="dialog" aria-label="${action}: ${esc(name)}, место ${placement}"></button>`;
  return `<li class="${className}" value="${placement}">${open}${podium
    ? `${avatar}${identity}${score}${cached?'':`<span class="rank-link" aria-hidden="true">${action} ›</span>`}<span class="rank-step"><span class="sr-only">Место ${placement}</span></span>`
    : `<span class="rank-position">${placement}</span>${avatar}${identity}${score}`}</li>`;
}
// Публичный профиль отдаёт три показателя. Число тестов берём из рейтинга
// по ID участника. Страницы используем повторно в пределах открытой вкладки.
async function rankTestCount(row,metric,body){
  if(row.profile) return row.profile.tests;
  if(metric==='tests') return row.score;
  const container=document.getElementById('rankingResults');
  if(!container.testScores || container.testScores.until<=Date.now()){
    container.testScores={scores:new Map(),offset:0,until:Date.now()+60_000};
  }
  const lookup=container.testScores;
  while(body.isConnected && !lookup.scores.has(row.member_id) && lookup.offset!==null){
    const offset=lookup.offset;
    const rows=await profileAuth.studyRpc('study_leaderboard_members',{metric:'tests',start_at:offset});
    if(!rows) return null;
    if(!body.isConnected) return;
    for(const entry of rows) lookup.scores.set(entry.member_id,entry.score);
    lookup.offset=rows.length>rankPageSize ? offset+rankPageSize : null;
  }
  return lookup.scores.get(row.member_id) ?? 0;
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
    const [account,versioned,tests]=await Promise.all([
      readProfile(),row.profile ? true : hasRemoteAnswerStreak(),
      rankTestCount(row,metric,body).catch(()=>null)
    ]);
    if(!body.isConnected) return;
    if(!account){ body.textContent='Профиль больше не доступен в рейтинге.'; return; }
    const stats={...account,tests:account.tests ?? tests,streak:versioned ? account.streak : null};
    body.innerHTML=`<div class="profile-identity">${profileAvatar(account)}<div><h3>${esc(account.name)}</h3>
      ${account.nick ? `<p>@${esc(account.nick)}</p>` : ''}</div></div>${profileBio(account.bio)}<dl class="profile-stats">${statsGrid(stats,MEMBER_METRICS)}</dl>`;
  }catch{ if(body.isConnected) body.textContent='Не удалось загрузить профиль. Откройте его ещё раз.'; }
}
function insertRankMember(container,row,place,metric,batch,photosById){
  const target=container.querySelector(place<=3 ? '.rank-podium' : '.rank-list');
  target.insertAdjacentHTML('beforeend',rankMember(row,place,metric,photosById));
  if(!row.cached) return bindRankMember(target.lastElementChild,row,metric,batch,photosById);
}
const victoryLimit=80;
const victoryKey=metric=>'pharma-victory-'+metric;
// Фраза меняется независимо от версии таблицы мест.
const victoryCacheKey=metric=>'pharma-victory-cache:'+profileServer.url+':'+metric;
function showVictory(container,metric,phrase,leader){
  const bubble=container.querySelector('.victory');
  bubble.hidden=!phrase && !leader;
  bubble.innerHTML=`<strong>Рецепт победы</strong>
    ${phrase ? '<p>'+esc(phrase)+'</p>' : ''}
    ${leader ? `<button type="button" aria-haspopup="dialog" aria-label="${phrase?'Изменить':'Написать'} рецепт победы">
      <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">
        <path d="M4 16 16.5 3.5a2.83 2.83 0 0 1 4 4L8 20l-5 1zM14 6l4 4"/>
      </svg></button>` : ''}`;
  if(leader) bubble.querySelector('button').onclick=()=>editVictory(container,metric,phrase);
}
function editVictory(container,metric,phrase){
  const owner=container.rankOwner;
  openSheet(`<h2 class="sheet-title" id="sheetTitle">Рецепт победы</h2>
    <p class="sheet-text">Фраза видна всем в рейтинге «${STUDY_METRICS[metric].tab}». Она останется здесь, пока лидер её не изменит.</p>
    <textarea class="input victory-input" rows="3" aria-label="Рецепт победы" placeholder="Напишите свою фразу"></textarea>
    <div class="victory-count"></div><p role="alert" class="my-meta is-bad"></p>
    <div class="actions actions-even">
      <button type="button" class="btn btn-secondary" data-act="close">Отмена</button>
      <button type="button" class="btn btn-primary" id="saveVictory">Сохранить</button>
    </div>`);
  const input=sheetRoot.querySelector('textarea'), save=$id('saveVictory');
  const error=sheetRoot.querySelector('[role=alert]'), count=sheetRoot.querySelector('.victory-count');
  input.value=phrase;
  function update(){
    const chars=Array.from(input.value.replace(/\s+/gu,' ')).slice(0,victoryLimit);
    const value=chars.join('');
    if(input.value!==value) input.value=value;
    count.textContent=chars.length+' / '+victoryLimit;
    save.disabled=!value.trim() || value.trim()===phrase;
  }
  input.oninput=e=>{ if(!e.isComposing) update(); };
  input.oncompositionend=update;
  update();
  input.focus({preventScroll:true});
  save.onclick=async()=>{
    const value=input.value.trim();
    save.disabled=input.disabled=true;
    error.textContent='';
    try{
      const allowed=profileAuth.remote
        ? await profileAuth.studyRpc('save_victory_recipe',{metric,phrase:value},owner)
        : owner && localLeaders(metric)[0]?.id===owner;
      if(!allowed){
        if(save.isConnected) error.textContent='Изменить фразу может только действующий лидер. Откройте рейтинг заново.';
        if(container.isConnected) loadRanking(container,metric);
        return;
      }
      if(profileAuth.remote) store.set(victoryCacheKey(metric),value);
      else if(!store.set(victoryKey(metric),value)) throw new Error();
      if(save.isConnected) closeSheet();
      if(container.isConnected && studyOwner()===owner){
        showVictory(container,metric,value,true);
        container.querySelector('.victory button').focus({preventScroll:true});
      }
    }catch{
      error.textContent='Не удалось сохранить фразу. Попробуйте ещё раз.';
      save.disabled=input.disabled=false;
    }
  };
}
const rankPages=new Map();
let rankStateAvailable=true;
let rankVersionAvailable=true;
async function startRanking(container,metric){
  rankAvatarObserver?.disconnect();
  container.rankOwner=studyOwner();
  if(profileAuth.remote){
    const cachedPhrase=store.get(victoryCacheKey(metric));
    if(typeof cachedPhrase==='string' && cachedPhrase) showVictory(container,metric,cachedPhrase,false);
    const previous=rankPages.get(metric);
    if(previous && previous.owner===studyOwner()){
      paintRankPage(container,metric,previous,0);
    }else{
      const snapshot=await rankSnapshot(metric);
      if(!container.isConnected) return;
      container.rankSnapshot=snapshot;
      const photos=new Map(), podium=[];
      for(const entry of snapshot.places){
        if(entry.place<=3 && entry.display_name && entry.score!=null){
          const {display_name,score,member_id}=entry;
          const row={display_name,score,member_id,mine:!!container.rankOwner && (member_id || entry.mineFor)===container.rankOwner};
          photos.set(member_id,entry.avatar);
          podium.push(row);
          insertRankMember(container,row,entry.place,metric,null,photos);
        }else insertRankMember(container,{avatar:entry.avatar,display_name:entry.display_name,cached:true},entry.place,metric);
      }
      if(snapshot.format===2 && podium.length===snapshot.places.length){
        // Весь рейтинг поместился на пьедестале. Для проверки достаточно версии.
        const page={owner:container.rankOwner,rows:podium,version:snapshot.version,photos};
        container.rankPage=page;
        rankPages.set(metric,page);
        if(!podium.length) container.querySelector('[data-rank-status]').textContent='Пока нет результатов по этому показателю.';
      }else if(snapshot.places.length) container.dataset.rankCached='true';
    }
  }
  await loadRanking(container,metric);
}
async function loadRanking(container,metric,offset=0,retryDelay=5000){
  if(container.rankPending){
    if(offset) container.rankNext=offset;
    return;
  }
  const status=container.querySelector('[data-rank-status]'), more=container.querySelector('[data-rank-more]');
  const remote=profileAuth.remote, initial=offset===0;
  if(initial && remote && !navigator.onLine){
    showUnavailableRanking(container);
    return;
  }
  clearTimeout(container.rankRetry);
  container.rankPending=true;
  if(!initial){ more.disabled=true; status.textContent='Загружаем ещё…'; }
  try{
    let rows,version=null,phrase=null;
    const owner=studyOwner();
    if(remote){
      if(metric==='streak' && !await hasRemoteAnswerStreak()){
        if(container.rankPage || container.dataset.rankCached) return;
        status.textContent='Рейтинг серий появится после обновления сервера.';
        return;
      }
      await syncStudy(owner).catch(()=>{});
      if(initial && rankVersionAvailable){
        const state=rankStateAvailable ? await profileAuth.studyRpc('study_ranking_state',{metric}) : null;
        if(!state) rankStateAvailable=false;
        version=state?.version ?? await profileAuth.studyRpc('study_ranking_version',{metric});
        phrase=state?.phrase ?? null;
        if(version===null) rankVersionAvailable=false;
      }
      if(!container.isConnected || owner!==studyOwner()) return;
      if(typeof phrase==='string'){
        const key=victoryCacheKey(metric);
        if(store.get(key)!==phrase) store.set(key,phrase);
        // Права редактирования появятся только после проверки текущего лидера.
        showVictory(container,metric,phrase,false);
      }
      const previous=container.rankPage;
      if(initial && version && previous?.version===version && previous.owner===owner){
        if(phrase!==null) showVictory(container,metric,phrase,previous.rows[0]?.mine && !!owner);
        return;
      }
      const args={metric,start_at:offset};
      rows=await profileAuth.studyRpc('study_leaderboard_members',args) ?? await profileAuth.studyRpc('study_leaderboard',args);
      if(!container.isConnected || owner!==studyOwner()) return;
      if(initial && !version && previous?.owner===owner && rows.length===previous.rows.length &&
          rows.every((row,i)=>{
            const old=previous.rows[i];
            return row.member_id===old.member_id && publicLabel(row.display_name)===publicLabel(old.display_name) &&
              row.score===old.score && !!row.mine===!!old.mine;
          })){
        await refreshLegacyRankPhotos(container,metric,previous);
        return;
      }
    }else rows=localLeaders(metric).slice(offset,offset+rankPageSize+1);
    if(!container.isConnected) return;
    if(initial){
      if(!remote) phrase=store.get(victoryKey(metric)) || '';
      if(phrase!==null) showVictory(container,metric,phrase,rows[0]?.mine && !!owner);
    }
    const page={owner,rows,version,photos:new Map()};
    if(initial && remote) rankPages.set(metric,page);
    const readers=paintRankPage(container,metric,page,offset,true);
    if(initial && remote){
      const snapshot=container.rankSnapshot;
      // Дополняем старые места 4–10 именами, даже если версия рейтинга не изменилась.
      if(snapshot?.format!==2 || !version || snapshot.version!==version || snapshot.places.some(entry=>!entry.display_name))
        saveRankCache(metric,readers.slice(0,rankCacheLimit),page);
    }
  }catch{
    if(!container.isConnected || container.rankOwner!==studyOwner()) return;
    if(initial && remote){
      showUnavailableRanking(container);
      container.rankRetry=setTimeout(()=>{
        if(container.isConnected) loadRanking(container,metric,0,Math.min(retryDelay*2,60000));
      },retryDelay);
      return;
    }
    status.textContent='Не удалось загрузить рейтинг.';
    more.hidden=false; more.textContent='Повторить'; more.dataset.offset=String(offset);
  }finally{
    container.rankPending=false; more.disabled=false;
    const next=container.rankNext;
    delete container.rankNext;
    if(next && container.isConnected && !more.hidden && Number(more.dataset.offset)===next) loadRanking(container,metric,next);
  }
}
async function refreshLegacyRankPhotos(container,metric,page){
  const first=page.rows.slice(0,rankCacheLimit);
  const stale=first.filter(row=>row.member_id && cachedRankPhoto(row.member_id)===undefined);
  if(!stale.length) return;
  const batch=await loadRankPhotos(stale);
  let changed=false;
  for(const row of stale){
    if(!container.isConnected || page.owner!==studyOwner()) return;
    const src=batch ? batch.get(row.member_id) || '' : rememberRankPhoto(row.member_id,
      (await profileAuth.studyRpc('study_member_profile',{member:row.member_id}))[0]?.avatar || '');
    if(!container.isConnected || page.owner!==studyOwner()) return;
    if(src===page.photos.get(row.member_id)) continue;
    page.photos.set(row.member_id,src);
    const avatar=container.querySelectorAll('.rank-avatar')[first.indexOf(row)];
    if(src) await showRankAvatar(avatar,()=>src);
    else avatar.textContent=rankInitials(row);
    changed=true;
  }
  if(changed) saveRankCache(metric,first.map(row=>()=>page.photos.get(row.member_id)),page);
}
function showUnavailableRanking(container){
  if(container.rankPage) return;
  container.querySelector('[data-rank-status]').textContent=container.dataset.rankCached
    ? 'Последние сохранённые места.' : 'Рейтинг пока недоступен.';
}
function paintRankPage(container,metric,result,offset,fromServer=false){
  const {rows,version}=result, page=rows.slice(0,rankPageSize);
  const initial=offset===0, snapshot=container.rankSnapshot;
  const keepPodium=initial && container.dataset.rankCached && snapshot?.format===2 && version && snapshot.version===version;
  if(initial){
    container.rankPage=result;
    if(!keepPodium) container.querySelector('.rank-podium').replaceChildren();
    container.querySelector('.rank-list').replaceChildren();
    delete container.dataset.rankCached;
  }
  if(initial && fromServer && version){
    for(const [i,row] of page.slice(0,rankCacheLimit).entries()){
      if(!row.member_id) continue;
      if(snapshot?.version===version && snapshot.places[i]) rememberRankPhoto(row.member_id,snapshot.places[i].avatar);
      else rankPhotos.delete(row.member_id);
    }
  }
  const batch=initial && fromServer && profileAuth.remote ? loadRankPhotos(page.slice(0,rankCacheLimit)) : null;
  const readers=page.map((row,i)=>{
    if(keepPodium && i<3){
      const avatar=snapshot.places[i].avatar;
      result.photos.set(row.member_id,avatar);
      return ()=>avatar;
    }
    return insertRankMember(container,row,offset+i+1,metric,i<rankCacheLimit ? batch : null,result.photos);
  });
  container.querySelector('[data-rank-status]').textContent=rows.length || offset ? '' : 'Пока нет результатов по этому показателю.';
  const more=container.querySelector('[data-rank-more]');
  more.hidden=rows.length<=rankPageSize;
  more.dataset.offset=String(offset+rankPageSize);
  more.textContent='Показать ещё';
  return readers;
}
function viewRanking(){
  setTop({});
  const metric=rankingMetric;
  queueMicrotask(()=>{
    const container=document.getElementById('rankingResults');
    if(container && metric===rankingMetric) startRanking(container,metric);
  });
  return `<header class="page-head rank-heading"><h1>Рейтинг</h1></header>
    <div class="rank-tabs" role="group" aria-label="Показатель рейтинга">${RANK_METRICS.map(key=>`<button type="button" data-rank-metric="${key}" aria-pressed="${key===metric}">${STUDY_METRICS[key].tab}</button>`).join('')}</div>
    <section class="ranking-results" id="rankingResults">
    <h2>${STUDY_METRICS[metric].label}</h2><p>${STUDY_METRICS[metric].hint}</p>
    <div class="victory" hidden></div>
    <ol class="rank-podium" aria-label="Пьедестал"></ol><ol class="rank-list" start="4" aria-label="Остальные участники"></ol>
    <p role="status" data-rank-status></p><button type="button" class="btn btn-secondary" data-rank-more hidden>Показать ещё</button></section>`;
}
document.addEventListener('click',event=>{
  const metric=event.target.closest('[data-rank-metric]')?.dataset.rankMetric;
  if(metric && RANK_METRICS.includes(metric) && metric!==rankingMetric){ rankingMetric=metric; render(); }
  const more=event.target.closest('[data-rank-more]');
  if(more) loadRanking(more.parentElement,rankingMetric,Number(more.dataset.offset));
});
window.addEventListener('profile-session-change',refreshRankingOwner);
window.addEventListener('storage',event=>{
  if(profileAuth.remote && (!event.key || event.key.startsWith(profileAuth.sessionKey))) refreshRankingOwner();
});
window.addEventListener('offline',()=>{
  const container=document.getElementById('rankingResults');
  if(container && profileAuth.remote) showUnavailableRanking(container);
});
window.addEventListener('online',()=>{
  if(!profileAuth.remote) return;
  if(mode==='profile' && studyOwner()){
    profileAuth.load();
    refreshStudyPanel();
  }else if(mode==='ranking'){
    const container=document.getElementById('rankingResults');
    if(container) loadRanking(container,rankingMetric);
  }else syncStudy(studyOwner()).catch(()=>{});
});
