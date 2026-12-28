let awaitingSecondFactor=false;
function setSecondFactor(active){
 awaitingSecondFactor=active;
 $('username').closest('label').hidden=active;
 $('password').closest('label').hidden=active;
 $('name-label').hidden=active||!register;
 $('auth-2fa-label').hidden=!active;$('auth-2fa-code').required=active;
 $('auth-2fa-code').value='';$('password').value='';
 $('switch').hidden=active;$('auth-2fa-cancel').hidden=!active;
 $('auth-submit').textContent=active?'Verifikasi':register?'Daftar':'Masuk';
 if(active)$('auth-2fa-code').focus();
}
$('auth-2fa-cancel').onclick=()=>{setSecondFactor(false);$('auth-error').textContent='Masuk kembali untuk meminta kode baru.'};
function setAuthenticatedLayout(active){document.documentElement.classList.toggle('netpro-authenticated',active);document.body.classList.toggle('netpro-authenticated',active);if(active)window.scrollTo(0,0)}
function showAuth(){setSecondFactor(false);setAuthenticatedLayout(false);authEpoch++;if(typeof closeUcokChat==='function')closeUcokChat(false);if(typeof clearAiMedia==='function')clearAiMedia();clearInterval(callTimer);callTimer=null;resetGroupCall();resetGroup(true);stopRecord();stopRing();dashboardEpoch++;$('dashboard-panel').hidden=true;$('dashboard-content').replaceChildren();clearInterval(timer);timer=null;me=null;peer=null;contacts=[];messages=[];signature='';initialContacts=false;notifySeen.clear();contactSignature='';draftKey='';draftId='';$('contacts').replaceChildren();resetCall();closeModal();$('workspace').hidden=true;$('mobile-nav').hidden=true;$('auth').hidden=false;$('conversation').hidden=true;$('empty').hidden=false;setConnectionState(true,'Belum masuk')}
function showWorkspace(u){setAuthenticatedLayout(true);const initial=!me;me=u;roleBadge();if(typeof e2eeWarmup==='function')e2eeWarmup();$('auth').hidden=true;$('workspace').hidden=false;$('mobile-nav').hidden=false;$('myname').textContent=u.name;$('myusername').textContent='@'+u.username;paintAvatar($('avatar'),u);setConnectionState(true,'Terhubung');$('password').value='';if(!timer)timer=setInterval(tick,1500);if(!callTimer)callTimer=setInterval(pollCallTransport,1000);if(initial){const query=new URLSearchParams(location.search);if(query.get('next')==='lms'){const route=query.get('route')||'';location.replace('/lms/'+(lmsRoute.test(route)?route:'')+(/^#sync=[0-9a-f-]{36}$/i.test(location.hash)?location.hash:''));return}openMessengerView().then(()=>{if(query.has('share'))shareLesson(query.get('share')).catch(report);else if(query.has('lms'))openLms().catch(report);else if(query.has('ai'))openNvidiaAI(query.get('topic')||'').catch(report)}).catch(report)}tick()}
$('switch').onclick=()=>{register=!register;$('name-label').hidden=!register;$('name').required=register;$('password').autocomplete=register?'new-password':'current-password';$('auth-submit').textContent=register?'Daftar':'Masuk';$('switch').textContent=register?'Sudah punya akun':'Buat akun baru';$('auth-error').textContent=''};
$('auth-form').onsubmit=async e=>{
 e.preventDefault();const attempt=++authEpoch;const second=awaitingSecondFactor;
 const fallback=second?'Kode autentikator tidak valid atau sesi verifikasi berakhir.':'Login gagal. Periksa username dan password.';
 $('auth-error').textContent='';$('auth-submit').disabled=true;$('auth-submit').textContent=second?'Memverifikasi…':register?'Mendaftar…':'Memeriksa…';
 try{
  const x=second?await post('login/2fa',{code:$('auth-2fa-code').value.trim()}):await post(register?'register':'login',{username:$('username').value.trim().toLowerCase(),name:$('name').value,password:$('password').value});
  if(attempt!==authEpoch)return;
  if(x.two_factor_required){setSecondFactor(true);return}
  if(!x.user)throw Error('Respons login tidak lengkap. Coba lagi.');
  setSecondFactor(false);showWorkspace(x.user);
 }catch(e){if(attempt===authEpoch){$('auth-error').textContent=e?.status===401?fallback:friendlyError(e,fallback);$('auth-error').focus?.()}}
 finally{$('auth-submit').disabled=false;$('auth-submit').textContent=awaitingSecondFactor?'Verifikasi':register?'Daftar':'Masuk'}
};
$('logout').onclick=async()=>{try{if(meshCall)await leaveGroupCall();if(call)await endCall();await post('logout',{});showAuth()}catch(e){report(e)}};
$('profile').onclick=()=>{const [a,name]=field('Nama',me.name,60),[b,bio]=field('Bio',me.bio,200);modal('Profil @'+me.username,a,b,btn('Simpan profil',async()=>{try{const r=await post('profile',{name:name.value,bio:bio.value});showWorkspace(r.user);closeModal();notice('Profil tersimpan')}catch(e){report(e)}}))};
$('change-password').onclick=()=>{const [a,old]=field('Password lama','',128),[b,next]=field('Password baru (minimal 12 karakter)','',128);old.type='password';next.type='password';old.autocomplete='current-password';next.autocomplete='new-password';modal('Ubah password',a,b,btn('Simpan password',async()=>{try{await post('password',{current:old.value,password:next.value});old.value='';next.value='';closeModal();notice('Password diperbarui. Sesi perangkat lain dicabut.')}catch(e){report(e)}}))};
$('status').onclick=()=>{const [a,input]=field('Status teks · berlaku 24 jam',me.status,500);modal('Status saya',a,btn('Publikasikan',async()=>{try{await post('status',{status:input.value});me.status=input.value;closeModal();notice('Status diperbarui')}catch(e){report(e)}}),btn('Hapus status',async()=>{try{await post('status',{status:''});me.status='';closeModal()}catch(e){report(e)}}))};
function pushKeyBytes(value){
  const raw=atob(String(value||'').replace(/-/g,'+').replace(/_/g,'/'));
  const padded=raw+'='.repeat((4-raw.length%4)%4);
  return Uint8Array.from(atob(padded),c=>c.charCodeAt(0));
}
async function enablePushNotifications(sendTest=false){
  if(!('Notification'in window)||!('serviceWorker'in navigator)||!('PushManager'in window)){
    notice('Push tidak didukung browser ini; indikator unread tetap tersedia');
    return false;
  }
  const permission=Notification.permission==='granted'?'granted':await Notification.requestPermission();
  if(permission!=='granted'){notice('Izin notifikasi tidak diberikan');return false}
  const registration=await navigator.serviceWorker.register('/sw.js',{scope:'/'});
  const key=await api('push/key');
  let subscription=await registration.pushManager.getSubscription();
  if(!subscription)subscription=await registration.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:pushKeyBytes(key.key)});
  await post('push/subscribe',subscription.toJSON());
  if(sendTest){
    await post('push/test',{});
    notice('Notifikasi push aktif; uji notifikasi sudah dikirim');
  }else notice('Notifikasi push aktif');
  return true;
}
$('notify').onclick=async()=>{try{await enablePushNotifications(true)}catch(e){report(e)}};
function notify(title,body){if(document.hidden&&'Notification'in window&&Notification.permission==='granted'){try{new Notification(title,{body,tag:'netpro-message'})}catch{}}}
