// Auth выдаёт и обновляет сессии. PostgREST применяет политики profiles к каждому запросу.
function createCloudProfileAuth(config){
  const url = config.url.replace(/\/$/, '');
  const sessionKey = 'pharma_cloud_v1:' + url;
  const identityKey = sessionKey + ':ranking-identity';
  function cacheIdentity(profile){
    if(profile){
      const {id,name,nick,avatar,bio,profile_version}=profile;
      if(!store.set(identityKey,{id,name,nick,avatar,bio,profile_version})) store.del(identityKey);
    }
    else store.del(identityKey);
  }
  try{ sessionStorage.removeItem(sessionKey + ':challenge'); }catch{}
  let account = null, clientPromise = null, status = 'idle', loadError = '', generation = 0;
  let supportsProfileVersion=true, signingOut=false;
  function fail(error){
    const messages = {
      invalid_credentials:'Проверьте почту и пароль.',
      user_already_exists:'Профиль с этой почтой уже есть. Войдите с паролем.',
      email_exists:'Профиль с этой почтой уже есть. Войдите с паролем.',
      email_not_confirmed:'Подтверждение почты включено на сервере. Обратитесь к администратору.',
      weak_password:'Выберите более надёжный пароль.',
      over_request_rate_limit:'Слишком много запросов. Попробуйте позже.'
    };
    throw new Error(messages[error.code || error.error_code] ||
      (error.status===429 ? 'Подождите минуту перед повторной отправкой.' : 'Не удалось выполнить запрос. Проверьте соединение и попробуйте ещё раз.'));
  }
  function data(result){ if(result.error) fail(result.error); return result.data; }
  async function client(){
    if(!clientPromise) clientPromise = (async()=>{
      const endpoint = new URL(url);
      let publicKey = /^sb_publishable_[A-Za-z0-9_-]+$/.test(config.publishableKey);
      if(!publicKey){
        try{ publicKey = JSON.parse(atob(config.publishableKey.split('.')[1].replace(/-/g,'+').replace(/_/g,'/'))).role==='anon'; }catch{}
      }
      const loopback = ['localhost','127.0.0.1'].includes(endpoint.hostname);
      if(endpoint.origin!==url || !(endpoint.protocol==='https:' || (loopback && endpoint.protocol==='http:')) || !publicKey)
        throw new Error('Проверьте адрес проекта и публичный ключ в настройках сервера.');
      const {GoTrueClient} = await import('./vendor/auth.js');
      const auth = new GoTrueClient({
        url:url+'/auth/v1', headers:{apikey:config.publishableKey}, storageKey:sessionKey,
        persistSession:true, autoRefreshToken:true, detectSessionInUrl:false, flowType:'implicit'
      });
      auth.onAuthStateChange(event=>{
        if(event==='SIGNED_OUT' && !store.has(sessionKey)){
          generation++; account=null; status='ready'; loadError='';
          cacheIdentity(null);
          if(!signingOut) queueMicrotask(()=>window.dispatchEvent(new Event('profile-session-change')));
        }
      });
      return auth;
    })().catch(error=>{clientPromise=null; throw error;});
    return clientPromise;
  }
  async function request(path, method, token, body){
    const headers = {apikey:config.publishableKey,'Content-Type':'application/json'};
    if(token) headers.Authorization='Bearer '+token;
    if(method==='PATCH') headers.Prefer='return=representation';
    let response;
    try{
      response = await fetch(url+path,{method, headers, body:JSON.stringify(body),cache:'no-store',referrerPolicy:'no-referrer'});
    }catch{ throw new Error('Нет связи с сервером. Проверьте интернет и повторите попытку.'); }
    if(!response.ok){
      const details=await response.json().catch(()=>({}));
      if(method==='GET' && path.includes('profile_version:xmin') && ['42703','PGRST204','42501'].includes(details.code)){
        supportsProfileVersion=false;
        return request(path.split('&select=')[0],method,token);
      }
      if(details.code==='PGRST202' && ['/rest/v1/rpc/study_ranking_state','/rest/v1/rpc/study_ranking_version','/rest/v1/rpc/study_leaderboard_members','/rest/v1/rpc/study_member_avatars','/rest/v1/rpc/study_answer_streak_version'].includes(path)) return null;
      fail({...details,status:response.status});
    }
    return response.status===204 ? null : response.json();
  }
  function currentAccount(){
    const user=store.get(sessionKey)?.user;
    if(!user?.id) return null;
    if(account?.id!==user.id){
      const cached=store.get(identityKey);
      account=cached?.id===user.id && typeof cached.name==='string' ? cached : null;
    }
    return account ? {...account,email:user.email} : null;
  }
  async function readProfile(session, values, cached){
    const path='/rest/v1/profiles?id=eq.'+encodeURIComponent(session.user.id);
    // xmin меняется при обновлении строки, в том числе из другой вкладки или Studio.
    if(supportsProfileVersion && cached?.profile_version){
      const versions=await request(path+'&select=profile_version:xmin','GET',session.access_token);
      if(!versions.length) return null;
      if(!supportsProfileVersion) return {...versions[0],email:session.user.email};
      if(versions[0].profile_version===cached.profile_version) return cached;
    }
    const rows=await request(values || !supportsProfileVersion ? path : path+'&select=*,profile_version:xmin',
      values ? 'PATCH':'GET',session.access_token,values);
    if(rows.length!==1) return null;
    return {...rows[0],email:session.user.email};
  }
  async function setAccount(session, current=++generation){
    const cached=currentAccount();
    const next=session ? await readProfile(session,undefined,cached?.id===session.user.id ? cached : null) : null;
    if(current!==generation) return;
    if(session && store.get(sessionKey)?.user?.id!==session.user.id) return;
    account=next; status='ready'; loadError='';
    const unchanged=!!cached && !!next && ['id','name','nick','avatar','bio','email'].every(key=>cached[key]===next[key]);
    if(!unchanged || cached.profile_version!==next.profile_version) cacheIdentity(next);
    if(session && !next) throw new Error('Профиль не найден. Проверьте настройку базы данных.');
    return unchanged;
  }
  async function load(){
    if(status==='loading') return;
    const current=++generation;
    let unchanged=false;
    status='loading'; loadError='';
    try{
      if(!navigator.onLine && currentAccount()) throw new Error('Нет связи с сервером.');
      const auth=await client();
      unchanged=await setAccount(data(await auth.getSession()).session,current);
    }catch(error){
      if(current===generation){ status='error'; loadError=error.message; unchanged=!!currentAccount(); }
    }
    if(current===generation) window.dispatchEvent(new CustomEvent('profile-session-change',{detail:{unchanged}}));
  }
  return {
    remote:true, sessionKey, load,
    rankingIdentity(){
      const owner=store.get(sessionKey)?.user?.id;
      const identity=store.get(identityKey);
      return owner && identity?.id===owner ? identity : null;
    },
    async studyRpc(name, args, owner){
      const auth=await client();
      const session=data(await auth.getSession()).session;
      if(owner && session?.user.id!==owner) throw new Error('Войдите в профиль ещё раз.');
      return request('/rest/v1/rpc/'+name,'POST',session?.access_token,args);
    },
    get status(){ return status; }, get loadError(){ return loadError; },
    current:currentAccount,
    invalidate(){ generation++; account=null; status='idle'; },
    async login(email,password){
      const auth=await client();
      await setAccount(data(await auth.signInWithPassword({email,password})).session);
    },
    async register(name,nick,email,password){
      const auth=await client();
      const result=data(await auth.signUp({email,password,options:{data:{name,nick}}}));
      if(!result.session) throw new Error('Сервер не выдал сессию. Администратору нужно отключить подтверждение почты.');
      await setAccount(result.session);
    },
    async update(owner,values){
      const auth=await client(), session=data(await auth.getSession()).session;
      if(!session || session.user.id!==owner.id) throw new Error('Войдите в профиль ещё раз.');
      const next=await readProfile(session,values);
      if(!next) throw new Error('Не удалось сохранить профиль.');
      if(store.get(sessionKey)?.user?.id===owner.id){
        generation++;
        account=next; status='ready'; loadError=''; cacheIdentity(next);
      }
    },
    async logout(){
      const auth=await client();
      signingOut=true;
      try{
        const {error}=await auth.signOut({scope:'local'});
        if(error){
          if(store.has(sessionKey)) fail(error);
          return 'Вы вышли на этом устройстве. Сервер не подтвердил завершение сессии.';
        }
      }finally{ signingOut=false; }
    }
  };
}
