const PROFILE_PARENT = {
  profile:'menu', profileRegister:'profile', profileEdit:'profile',
  profileWelcome:'menu', profileWelcomeLogin:'profileWelcome'
};
const LEGACY_PROFILE_ROUTES = new Set(['profileConfirm','profileForgot','profileCode','profilePassword']);

function resolveProfileRoute(route){
  if(LEGACY_PROFILE_ROUTES.has(route)) route = 'profile';
  if(!hasOwn(PROFILE_PARENT, route) || (profileAuth.remote && profileAuth.status!=='ready' && !profileAuth.current())) return route;
  const account=profileAuth.current();
  if(account) return route==='profileEdit' && (!profileAuth.remote || hasOwn(account,'nick')) ? route : 'profile';
  return route === 'profileEdit' ? 'profile' : route;
}

function profileNav(active){
  const tab = (route, label, path) => `<button type="button" data-act="go" data-mode="${route}"${active===route?' aria-current="page"':''}>${svgIcon(path)}<span>${label}</span></button>`;
  return `<nav class="profile-nav" aria-label="Основные разделы">${tab('menu','Главная','<path d="m3 10 9-7 9 7v10h-6v-7H9v7H3z"/>')}${tab('favorites','Избранное','<path d="m12 3 2.8 5.7 6.3.9-4.6 4.5 1.1 6.3-5.6-3-5.6 3 1.1-6.3L3 9.6l6.2-.9z"/>')}${tab('ranking','Рейтинг','<path d="M4 14h5v6H4zm5-5h6v11H9zm6 3h5v8h-5z"/><path d="m10 4 2-2 2 2"/>')}${tab('profile','Профиль','<circle cx="12" cy="7" r="4"/><path d="M4 21v-2a8 8 0 0 1 16 0v2"/>')}</nav>`;
}
function profileAvatar(account){
  const initials = account.name.trim().split(/\s+/).slice(0,2).map(word=>Array.from(word)[0]).join('').toUpperCase();
  return `<span class="profile-avatar" aria-hidden="true">${account.avatar ? `<img alt="" src="${esc(account.avatar)}">` : esc(initials)}</span>`;
}
function profileBio(bio){
  return bio ? `<section class="profile-bio"><h3>Обо мне</h3><p>${esc(bio)}</p></section>` : '';
}
const profileLink = (route, label) => `<button type="button" class="btn btn-secondary btn-block" data-act="go" data-mode="${route}">${label}</button>`;
function profileField(label, name, props, value=''){
  return `<label class="profile-field">${label}<input class="input" name="${name}" ${props} value="${esc(value)}"></label>`;
}
function profileThemePicker(){
  const option=(value,label,icon,checked)=>`<label><input type="radio" name="app-theme" value="${value}" ${checked?'checked':''}>
    <span>${svgIcon(icon)}${label}</span></label>`;
  return `<fieldset class="profile-theme"><legend>Тема приложения</legend><div class="theme-options">
    ${option('light','Светлая','<circle cx="12" cy="12" r="4"/><path d="M12 2v2m0 16v2M2 12h2m16 0h2M5 5l1.5 1.5m11 11L19 19M5 19l1.5-1.5m11-11L19 5"/>',!isDark())}
    ${option('dark','Тёмная','<path d="M20 14A8.5 8.5 0 0 1 10 4a8.5 8.5 0 1 0 10 10Z"/>',isDark())}
  </div></fieldset>`;
}
function profileTourAction(){
  return `<div class="profile-tour"><button type="button" data-act="tour">
    ${svgIcon('<path d="m2 9 10-5 10 5-10 5zM6 11v5c3 3 9 3 12 0v-5"/>')}
    Показать обучение
    ${ICON.reset}
  </button><p role="status"></p></div>`;
}
function viewProfile(){
  const remote=profileAuth.remote;
  const themePicker=mode==='profile' ? profileThemePicker() : '';
  const tourAction=mode==='profile' ? profileTourAction() : '';
  const welcome=mode==='profileWelcome' || mode==='profileWelcomeLogin';
  const route=mode==='profileWelcome' ? 'profileRegister' : mode==='profileWelcomeLogin' ? 'profile' : mode;
  const account = profileAuth.current();
  if(remote && profileAuth.status==='idle' && (!welcome || studyOwner())) profileAuth.load();
  if(remote && !account && profileAuth.status!=='ready' && (!welcome || studyOwner())){
    setTop({back:'Главная'});
    return `<header class="page-head"><h1>Профиль</h1></header>${themePicker}<section class="profile-panel">${profileAuth.status==='error'
      ? `<p role="alert">${esc(profileAuth.loadError)}</p><button type="button" class="btn btn-primary" data-profile-action="retry">Повторить</button>`
      : '<p role="status">Загружаем профиль…</p>'}</section>${profileAuth.status==='error' && mode==='profile' ? studyPanel() + (studyOwner() ? '<button class="profile-link" type="button" data-profile-action="logout">Выйти из профиля</button>' : '') : ''}${tourAction}`;
  }
  const form = (title, intro, fields, submit, extra='') => `<header class="page-head"><h1>${title}</h1>${intro ? `<p>${intro}</p>` : ''}</header>
    ${themePicker}<form class="profile-form" data-profile-form="${route}"${remote && route==='profileEdit' ? ` data-owner="${esc(account.id)}"` : ''} method="post">
      ${fields}<p role="alert" class="profile-error" hidden></p>
      <button class="btn btn-primary btn-block" type="submit">${submit}</button>${extra}</form>`;
  const email = profileField('Почта для входа','email','type="email" autocomplete="username" autocapitalize="none" maxlength="254" required');
  const password = (fresh) => profileField(fresh?'Пароль (от 8 символов)':'Пароль','password',
    `type="password" autocomplete="${fresh?'new-password':'current-password'}" maxlength="256" ${fresh?'minlength="8"':''} required`);
  const nick = (value='') => profileField('Ник (необязательно)','nick','autocomplete="nickname" maxlength="40"',value);
  const name = (value='') => profileField('Имя','name','autocomplete="name" maxlength="60" required',value);
  const bioField = () => remote && !hasOwn(account,'bio') ? '' :
    `<label class="profile-field">Обо мне <small>Текст виден в рейтинге · до 500 символов</small>
       <textarea class="input" name="bio" rows="4" maxlength="500">${esc(account.bio || '')}</textarea></label>`;
  const guest = '<button type="button" class="profile-link" data-act="go" data-mode="menu">Продолжить без профиля</button>';
  setTop(mode==='profile' || mode==='profileWelcome' ? {} : {back:'Назад'});
  switch(route){
    case 'profileRegister': return form('Создать профиль',
      'Почта видна только вам и служит логином. Имя, ник и аватар видны участникам и гостям в рейтинге. Сохраните пароль. Восстановление через почту недоступно.'+
      (remote?'':' Профиль хранится в этом браузере.'),name()+nick()+email+password(true),'Зарегистрироваться',
      welcome ? profileLink('profileWelcomeLogin','Войти') + guest : '');
    case 'profileEdit': return form('Редактировать профиль','В рейтинге видны имя, ник и аватар. Почта видна только вам.',
      `<div class="profile-photo">${profileAvatar(account)}<div class="profile-photo-picker">
        <label class="profile-field">Фото профиля<input type="file" name="photo" accept="image/jpeg,image/png,image/webp"></label>
        <small class="profile-photo-status" role="status"></small>
        <input type="hidden" name="removePhoto" value="">
        ${account.avatar ? '<button type="button" class="profile-link profile-photo-remove" data-profile-action="togglePhoto">Убрать фото</button>' : ''}
      </div></div>`+
      name(account.name)+nick(account.nick)+bioField(),'Сохранить');
  }
  if(welcome) return form('Вход в профиль','Войдите с почтой и паролем.',
    email+password(false),'Войти',profileLink('profileWelcome','Создать профиль') + guest);
  if(!account) return form('Профиль',remote?'Войдите с почтой и паролем. Учиться можно и без профиля.':'Вход по почте в этом браузере. Учиться можно и без профиля.',
    email+password(false),'Войти',profileLink('profileRegister','Создать профиль')) + studyPanel() + tourAction;
  return `<header class="page-head"><h1>Профиль</h1></header>
    ${remote && profileAuth.status==='loading' ? '<div class="refresh-toast" data-profile-refresh role="status">Проверяем обновления…</div>' : ''}
    ${remote && profileAuth.status==='error' ? '<p role="status" data-profile-refresh>Показан сохранённый профиль. <button class="profile-link" data-profile-action="retry">Повторить</button></p>' : ''}
    ${themePicker}<section class="profile-panel"><div class="profile-identity">${profileAvatar(account)}<div><h2>${esc(account.name)}</h2>
    ${account.nick?`<p>@${esc(account.nick)}</p>`:''}<p>${esc(account.email)}</p></div></div>
    ${profileBio(account.bio)}
    ${!remote || hasOwn(account,'nick') ? profileLink('profileEdit','Редактировать профиль') : ''}</section>
    ${studyPanel()}
    ${tourAction}
    <button class="profile-link" type="button" data-profile-action="logout">Выйти из профиля</button>`;
}
async function profilePhoto(file){
  if(!['image/png','image/jpeg','image/webp'].includes(file.type) || file.size>8*1024*1024)
    throw new Error('Выберите JPG, PNG или WebP размером до 8 МБ.');
  const url = URL.createObjectURL(file);
  try{
    const img = new Image(); img.src = url;
    try{ await img.decode(); }catch{ throw new Error('Не удалось прочитать изображение.'); }
    const canvas = document.createElement('canvas'); canvas.width = canvas.height = 192;
    const ctx = canvas.getContext('2d'), side = Math.min(img.naturalWidth,img.naturalHeight);
    ctx.fillStyle='#fff'; ctx.fillRect(0,0,192,192);
    ctx.drawImage(img,(img.naturalWidth-side)/2,(img.naturalHeight-side)/2,side,side,0,0,192,192);
    return canvas.toDataURL('image/jpeg',0.85);
  }finally{ URL.revokeObjectURL(url); }
}
const profilePhotoRequests = new WeakMap();
function prepareProfilePhoto(file){
  if(!profilePhotoRequests.has(file)) profilePhotoRequests.set(file,profilePhoto(file));
  return profilePhotoRequests.get(file);
}
document.addEventListener('change', async event=>{
  const field=event.target;
  if(field.matches('.profile-theme input')){
    setTheme(field.value==='dark');
    return;
  }
  const form=field.closest('[data-profile-form="profileEdit"]');
  if(!form || field.name!=='photo') return;
  const account=profileAuth.current();
  if(!account) return;
  const input=form.elements.photo, removal=form.elements.removePhoto;
  const file=input.files[0], status=form.querySelector('.profile-photo-status');
  if(file) removal.value='';
  const remove=removal.value==='1';
  const toggle=form.querySelector('[data-profile-action="togglePhoto"]');
  if(toggle) toggle.textContent=remove ? 'Вернуть фото' : 'Убрать фото';
  const show=avatar=>{ form.querySelector('.profile-photo .profile-avatar').outerHTML=profileAvatar({...account,avatar}); };
  show(remove ? '' : account.avatar);
  status.textContent=remove ? 'Фото будет убрано после сохранения.' : '';
  if(!file) return;

  status.textContent='Подготавливаем фото…';
  const current=()=>form.isConnected && input.files[0]===file;
  try{
    const avatar=await prepareProfilePhoto(file);
    if(!current()) return;
    show(avatar);
    status.textContent='Фото готово к сохранению.';
  }catch(error){
    if(current()) status.textContent=error.message;
  }
});
document.addEventListener('submit', async event => {
  const form = event.target;
  if(!form.matches('[data-profile-form]')) return;
  event.preventDefault();
  const button = form.querySelector('[type="submit"]'), error = form.querySelector('[role="alert"]');
  if(button.disabled) return;
  const data = new FormData(form);
  const value = key => String(data.get(key) || '').trim();
  const password = data.get('password');
  button.disabled = true; error.hidden = true;
  try{
    switch(form.dataset.profileForm){
      case 'profile': await profileAuth.login(value('email'),password); break;
      case 'profileRegister':
        if(!value('name')) throw new Error('Введите имя.');
        await profileAuth.register(value('name'),value('nick').replace(/^@+/,''),value('email'),password); break;
      case 'profileEdit': {
        const account = profileAuth.current();
        if(!account) throw new Error('Войдите в профиль ещё раз.');
        if(!value('name')) throw new Error('Введите имя.');
        const values = {name:value('name'),nick:value('nick').replace(/^@+/,'')};
        if(data.has('bio')) values.bio=value('bio');
        const file = form.elements.photo.files[0];
        if(value('removePhoto')==='1') values.avatar='';
        else if(file) values.avatar=await prepareProfilePhoto(file);
        await profileAuth.update(account,values); break;
      }
    }
    if(form.isConnected) go('profile');
  }catch(e){
    error.textContent=e.message; error.hidden=false;
  }finally{ button.disabled=false; }
});
document.addEventListener('click', async event=>{
  const button=event.target.closest('[data-profile-action]');
  if(!button || button.disabled) return;
  button.disabled=true;
  try{
    switch(button.dataset.profileAction){
      case 'togglePhoto': {
        const fields=button.form.elements;
        fields.removePhoto.value=fields.removePhoto.value==='1' ? '' : '1';
        fields.photo.value='';
        fields.photo.dispatchEvent(new Event('change',{bubbles:true}));
        break;
      }
      case 'retry': await profileAuth.load(); break;
      case 'logout': {
        const notice=await profileAuth.logout();
        if(mode!=='profile' || !view.querySelector('[data-profile-form="profile"]')) go('profile');
        if(notice){
          const message=document.createElement('p');
          message.setAttribute('role','status'); message.textContent=notice;
          view.querySelector('form')?.before(message);
        }
        break;
      }
    }
  }catch(error){
    const message=view.querySelector('[role="alert"]') || view.appendChild(document.createElement('p'));
    message.setAttribute('role','alert'); message.textContent=error.message; message.hidden=false;
  }finally{ button.disabled=false; }
});
addEventListener('profile-session-change', event=>{
  if(event.detail?.unchanged && mode==='profile' && view.querySelector('.profile-identity')){
    view.querySelector('[data-profile-refresh]')?.remove();
    return;
  }
  const editing=view.querySelector('[data-profile-form="profileEdit"]');
  if(editing && profileAuth.remote && editing.dataset.owner===studyOwner()) return;
  if(hasOwn(PROFILE_PARENT,mode)) render();
});
addEventListener('storage', event=>{
  if(profileAuth.remote){
    if(event.key && event.key!==profileAuth.sessionKey) return;
    try{
      if(event.key && JSON.parse(event.oldValue)?.user?.id===JSON.parse(event.newValue)?.user?.id) return;
    }catch{ /* Перечитаем сессию через SDK. */ }
    profileAuth.invalidate();
  }else if(event.key && event.key!==profileAuth.sessionKey && !event.key.startsWith(profileAuth.prefix)) return;
  if(hasOwn(PROFILE_PARENT,mode)) render();
});
