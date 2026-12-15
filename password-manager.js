// Только после успешной авторизации. Решение о сохранении принимает браузер.
async function offerPasswordSave(email, password){
  if(!window.isSecureContext || !window.PasswordCredential || !navigator.credentials?.store) return;
  try{
    await navigator.credentials.store(new PasswordCredential({id:email,password}));
  }catch{
    // Отказ менеджера паролей не должен прерывать вход.
  }
}
