const localProfileAuth = (() => {
  const prefix = 'pharma_profile_account_v1:';
  const sessionKey = 'pharma_profile_login_v1';
  const iterations = 600000;
  try{ sessionStorage.removeItem('pharma_profile_challenge_v1'); }catch{}

  const normalize = email => email.trim().toLowerCase();
  const find = email => store.get(prefix + email);
  function save(key, value){
    if(!store.set(key, value)) throw new Error('Не удалось сохранить данные. Проверьте доступ к памяти устройства.');
  }
  const hex = bytes => Array.from(bytes, b => b.toString(16).padStart(2, '0')).join('');
  async function passwordKey(password, salt){
    const key = await crypto.subtle.importKey('raw', new TextEncoder().encode(password), 'PBKDF2', false, ['deriveBits']);
    const bytes = Uint8Array.from(salt.match(/../g), s => parseInt(s, 16));
    return hex(new Uint8Array(await crypto.subtle.deriveBits({name:'PBKDF2', hash:'SHA-256', salt:bytes, iterations}, key, 256)));
  }
  async function credentials(password){
    const salt = hex(crypto.getRandomValues(new Uint8Array(16)));
    return {salt, hash:await passwordKey(password, salt)};
  }
  function current(){
    const session = store.get(sessionKey);
    const account = session && find(session.email);
    return account && account.salt === session.version ? account : null;
  }
  function signIn(account){ save(sessionKey, {email:account.email, version:account.salt}); }
  function lock(email, fn){
    return navigator.locks ? navigator.locks.request(prefix + email, fn) : fn();
  }
  return {
    current, sessionKey, prefix,
    async register(name, nick, email, password){
      email = normalize(email);
      const duplicate = 'Профиль с этой почтой уже есть на устройстве. Войдите с паролем.';
      if(find(email)) throw new Error(duplicate);
      const account = {name, email, nick, avatar:'', bio:'', ...await credentials(password)};
      await lock(email, () => {
        if(find(email)) throw new Error(duplicate);
        save(prefix + email, account);
        signIn(account);
      });
    },
    async login(email, password){
      email = normalize(email);
      const account = find(email);
      if(!account || await passwordKey(password, account.salt) !== account.hash || find(email)?.hash !== account.hash)
        throw new Error('Проверьте почту и пароль локального профиля.');
      signIn(account);
    },
    async update(owner, values){
      await lock(owner.email, () => {
        const account = current();
        if(account?.email !== owner.email || account.salt !== owner.salt) throw new Error('Войдите в профиль ещё раз.');
        save(prefix + account.email, {...account,...values});
      });
    },
    logout(){ save(sessionKey, null); }
  };
})();

const profileAuth = profileServer.url || profileServer.publishableKey ? createCloudProfileAuth(profileServer) : localProfileAuth;
