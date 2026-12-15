import {GoTrueClient} from '../vendor/auth.js';
const $=id=>document.getElementById(id);
const {url,publishableKey}=profileServer;
const mainKey='pharma_cloud_v1:'+url;
const optOut='pharma-admin-manual:'+url;
const options={url:url+'/auth/v1',headers:{apikey:publishableKey},
  detectSessionInUrl:false,autoRefreshToken:true,persistSession:true};
const auth=new GoTrueClient({...options,storageKey:'pharma-admin-v1',storage:sessionStorage});
let shared=null, usingMain=false;
function mainOwner(){
  try{
    if(localStorage.getItem(optOut)) return null;
    return JSON.parse(localStorage.getItem(mainKey))?.user?.id || null;
  }catch{ return null; }
}
// Проверяем токен в Auth. Доступ к данным отдельно проверяет каждый RPC по auth.uid().
async function verifiedSession(){
  const client=usingMain ? shared : auth;
  const {data:{session}}=await client.getSession();
  if(!session) return null;
  const {data:{user},error}=await client.getUser(session.access_token);
  if(error || !user?.id || user.id!==session.user?.id || (client===shared && user.id!==mainOwner())) return null;
  return {user,access_token:session.access_token};
}
let rows=[], active='all', selected, generation=0, polling=false;
const labels={all:'Все',new:'Новые',read:'Прочитанные',archive:'Архив'};
const date=new Intl.DateTimeFormat('ru',{day:'numeric',month:'short',hour:'2-digit',minute:'2-digit'});
const esc=s=>String(s).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;');
const meta=r=>[r.section,r.version,r.browser].join(' · ');
async function rpc(name,args,session){
  if(!session){
    session=await verifiedSession();
    if(!session || draftPrefix!=='feedback-draft:'+session.user.id+':'){
      reset();
      throw Error('Войдите снова.');
    }
  }
  const res=await fetch(url+'/rest/v1/rpc/'+name,{method:'POST',cache:'no-store',
    headers:{apikey:publishableKey,Authorization:'Bearer '+session.access_token,'Content-Type':'application/json'},
    body:JSON.stringify(args)});
  if((res.status===404 || res.status===204) && name==='feedback_inbox') return null;
  if(!res.ok) throw Error('Не удалось выполнить запрос. Проверьте соединение и права доступа.');
  return res.json();
}
let draftPrefix='';
const draftKey=(id,field)=>draftPrefix+id+':'+field;
function clearDrafts(){
  if(draftPrefix){
    for(const key of Object.keys(sessionStorage)){
      if(key.startsWith(draftPrefix)) sessionStorage.removeItem(key);
    }
  }
  draftPrefix='';
}
function updateDraft(field){
  const key=draftKey(selected.id,field), value=$(field).value;
  const dirty=value!==selected[field];
  const status=$(field+'State');
  try{
    if(dirty) sessionStorage.setItem(key,value);
    else sessionStorage.removeItem(key);
    status.textContent=dirty ? 'Черновик сохранён в этой вкладке' :
      !value ? '' : field==='reply' ? 'Ответ уже отправлен' : 'Заметка сохранена';
  }catch{
    status.textContent='Не удалось сохранить черновик. Скопируйте текст перед обновлением.';
  }
  document.querySelector('[data-action="'+field+'"]').disabled=!dirty || (field==='reply' && !value.trim());
}
for(const field of ['note','reply']){
  $(field).oninput=()=>{
    $('result').textContent='';
    updateDraft(field);
  };
}
function reset(){
  clearDrafts();
  generation++; rows=[]; selected=null; active='all';
  $('detail').close();
  $('login').hidden=false;
  for(const id of ['inbox','setup','logout']) $(id).hidden=true;
  for(const id of ['note','reply','sql','search','password']) $(id).value='';
  for(const id of ['list','tabs','message','meta','author','account','notice']) $(id).textContent='';
  $('section').length=1;
  document.title='Обратная связь · Рецепты';
}
async function configure(user){
  $('inbox').hidden=true;
  $('detail').close();
  $('setup').hidden=false;
  $('account').textContent=user.email;
  $('copy').disabled=true;
  const res=await fetch('../supabase/migrations/20261217000100_feedback.sql',{cache:'no-store'});
  if(!res.ok || !/^[a-f0-9-]{36}$/i.test(user.id)) throw Error('Не удалось получить код настройки.');
  const sql=await res.text();
  if(!sql.startsWith('begin;')) throw Error('Файл настройки недоступен.');
  if($('setup').hidden) return;
  $('copy').disabled=false;
  $('sql').value=sql+"\ninsert into private.feedback_admins(account) values ('"+user.id+"') on conflict do nothing;";
}
async function refresh(){
  const stamp=++generation;
  $('notice').textContent='';
  try{
    const session=await verifiedSession();
    if(stamp!==generation) return;
    if(!session){ usingMain=false; reset(); return; }
    $('login').hidden=true;
    $('logout').hidden=false;
    const fresh=await rpc('feedback_inbox',{},session);
    if(stamp!==generation) return;
    if(usingMain && (!Array.isArray(fresh) || mainOwner()!==session.user.id)){
      usingMain=false;
      reset();
      $('notice').textContent='Для входа нужен профиль администратора.';
      return;
    }
    if(!fresh){ reset(); $('login').hidden=true; $('logout').hidden=false; await configure(session.user); return; }
    if(polling && fresh.some(m=>m.status==='new' && !rows.some(r=>r.id===m.id)) &&
       window.Notification?.permission==='granted'){
      try{new Notification('Рецепты',{body:'Новое обращение',tag:'pharma-feedback'});}catch{}
    }
    const prefix='feedback-draft:'+session.user.id+':';
    const firstLoad=prefix!==draftPrefix;
    if(firstLoad) clearDrafts();
    draftPrefix=prefix;
    rows=fresh; polling=true;
    $('setup').hidden=true;
    $('inbox').hidden=false;
    const section=$('section'), old=section.value;
    section.length=1;
    for(const text of [...new Set(rows.map(r=>r.section))].sort()) section.add(new Option(text,text));
    section.value=old;
    if(section.selectedIndex<0) section.selectedIndex=0;
    draw();
    const last=sessionStorage.getItem(draftPrefix+'open');
    if(firstLoad && last && !$('detail').open){
      const item=rows.find(r=>r.id===last);
      if(item) openTicket(item);
    }
  }catch(e){
    if(stamp!==generation) return;
    if(usingMain){usingMain=false; reset();}
    $('notice').textContent=e.message;
    if($('inbox').hidden && $('setup').hidden) $('login').hidden=false;
  }
}
function draw(){
  const q=$('search').value.toLowerCase().trim(), section=$('section').value;
  const matches=rows.filter(r=>(!section||r.section===section) &&
    [r.author,r.message,r.note,r.reply,meta(r)].some(v=>v.toLowerCase().includes(q)));
  const count=rows.filter(r=>r.status==='new').length;
  document.title=(count?'('+count+') ':'')+'Обратная связь · Рецепты';
  const by=k=>matches.filter(r=>k==='all'||k===r.status);
  $('tabs').innerHTML=Object.entries(labels).map(([k,label])=>
    `<button data-tab="${k}" aria-pressed="${k===active}">${label} · ${by(k).length}</button>`).join('');
  $('list').innerHTML=by(active).map(r=>`<button class="ticket ${r.status}" data-id="${r.id}">
    <span class="row"><b>${esc(r.author)}</b><time>${date.format(new Date(r.created_at))}</time></span>
    <p>${esc(r.message)}</p><small><em>${esc(r.section)}</em>${esc(r.version)} · ${esc(r.browser)}
    ${r.reply?' · Есть ответ':''}${r.status==='archive'?' · В архиве':''}</small></button>`).join('') ||
    '<p id="empty">'+(rows.length?'Нет подходящих обращений':'Здесь появятся обращения из тренажёра')+'</p>';
}
$('tabs').onclick=e=>{if(e.target.dataset.tab){active=e.target.dataset.tab;draw();}};
$('search').oninput=$('section').onchange=draw;
$('list').onclick=e=>{
  const item=rows.find(r=>r.id===e.target.closest('[data-id]')?.dataset.id);
  if(item) openTicket(item);
};
$('detail').onclose=()=>{
  if(draftPrefix) sessionStorage.removeItem(draftPrefix+'open');
};
function openTicket(item){
  selected=item;
  $('author').textContent=selected.author;
  $('message').textContent=selected.message;
  $('meta').textContent=date.format(new Date(selected.created_at))+' · '+meta(selected);

  $('answer').hidden=!selected.can_reply;
  for(const field of ['note','reply']){
    $(field).value=sessionStorage.getItem(draftKey(item.id,field)) ?? item[field];
    updateDraft(field);
  }
  try{ sessionStorage.setItem(draftPrefix+'open',item.id); }catch{}
  $('result').textContent='';
  actions();
  $('detail').showModal();
}
function actions(){
  $('actions').innerHTML=selected.status==='archive'?'<button data-action="read">Вернуть из архива</button>':
    (selected.status==='new'?'<button data-action="read">Прочитано</button>':'<button data-action="new">Не прочитано</button>')+
    '<button data-action="archive">В архив</button>';
}
$('detail').onclick=async e=>{
  const action=e.target.dataset.action, item=selected;
  if(!action||!item) return;
  if(action==='delete'&&!confirm('Удалить обращение вместе с заметкой и ответом?')) return;
  const content=['note','reply'].includes(action)?$(action).value.trim():'';
  if(action==='reply'&&!content){ $('result').textContent='Напишите ответ.';return; }
  const editing=['note','reply'].includes(action);
  if(editing) $(action).readOnly=true;
  e.target.disabled=true;
  try{
    if(!await rpc('manage_feedback',{ticket:item.id,action,content})) throw Error('Нет доступа или обращение удалено.');
    if(action==='delete' || editing){
      for(const field of action==='delete'?['note','reply']:[action]){
        sessionStorage.removeItem(draftKey(item.id,field));
      }
    }
    if(item!==selected){ await refresh(); return; }
    if(editing){
      item[action]=content;
      $(action).value=content;
      updateDraft(action);
      if(action==='reply'&&item.status==='new')item.status='read';
      $('result').textContent=action==='note'?'Заметка сохранена':'Ответ доступен в приложении отправителя';
      actions();
    }else $('detail').close();
    await refresh();
  }catch(err){ $('result').textContent=err.message; }
  finally{
    if(editing){
      $(action).readOnly=false;
      if(selected) updateDraft(action);
    }else e.target.disabled=false;
  }
};
$('close').onclick=()=>$('detail').close();
$('login').onsubmit=async e=>{
  e.preventDefault();
  const button=e.target.querySelector('button');
  button.disabled=true;
  try{
    usingMain=false;
    const email=$('email').value.trim(), password=$('password').value;
    const {error}=await auth.signInWithPassword({email,password});
    if(error) throw error;
    try{localStorage.removeItem(optOut);}catch{}
    void offerPasswordSave(email,password);
    $('password').value='';
    await refresh();
  }catch{ $('notice').textContent='Не удалось войти. Проверьте почту, пароль и соединение.'; }
  finally{button.disabled=false;}
};
$('logout').onclick=async()=>{
  // Явный выход выключает автоматический вход до следующего ручного входа.
  try{localStorage.setItem(optOut,'1');}catch{}
  reset();
  polling=false;
  usingMain=false;
  try{await auth.signOut({scope:'local'});}
  finally{sessionStorage.removeItem('pharma-admin-v1');location.reload();}
};
window.addEventListener('storage',e=>{
  if(!usingMain || (e.key && e.key!==mainKey && e.key!==optOut)) return;
  if(!mainOwner() || (draftPrefix && draftPrefix!=='feedback-draft:'+mainOwner()+':')){
    usingMain=false;
    reset();
  }
});
document.addEventListener('visibilitychange',()=>{
  if(usingMain && !document.hidden && !$('inbox').hidden) refresh();
});
window.addEventListener('pageshow',e=>{if(e.persisted) location.reload();});
$('retry').onclick=$('refresh').onclick=refresh;
$('copy').onclick=async()=>{
  try{await navigator.clipboard.writeText($('sql').value);$('copy').textContent='Скопировано';}
  catch{$('sql').select();$('copy').textContent='Скопируйте выделенный код';}
};
if(window.Notification && Notification.permission==='default'){
  const notify=document.createElement('button');
  notify.textContent='Уведомлять о новых обращениях, пока панель открыта';
  notify.onclick=async()=>{await Notification.requestPermission();notify.remove();};
  $('inbox').append(notify);
}
setInterval(()=>{if(!$('inbox').hidden && !$('detail').open) refresh();},60000);
async function start(){
  $('login').hidden=true;
  $('notice').textContent='Проверяем доступ…';
  try{
    const {data:{session}}=await auth.getSession();
    if(!session && mainOwner()){
      shared=new GoTrueClient({...options,storageKey:mainKey});
      usingMain=true;
    }
    await refresh();
  }catch{reset();}
}
start();
