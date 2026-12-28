function shortDate(ts){const d=new Date(ts*1000),n=new Date();return d.toDateString()===n.toDateString()?d.toLocaleTimeString('id-ID',{hour:'2-digit',minute:'2-digit'}):d.toLocaleDateString('id-ID',{day:'numeric',month:'short'})}
function updateInboxBadges(){const d=contacts.reduce((n,c)=>n+c.unread,0),g=groups.reduce((n,c)=>n+c.unread,0);$('private-tab').textContent='Chat pribadi'+(d?' ('+d+')':'');$('group-tab').textContent='Chat grup'+(g?' ('+g+')':'');$('nav-chats').textContent='Chat'+(d+g?' ('+(d+g)+')':'');document.title=(d+g?'('+(d+g)+') ':'')+'NetPro Messenger'}
function setAppNav(active){document.querySelectorAll('.app-nav button').forEach(node=>{const on=node.id===active;node.classList.toggle('active',on);node.setAttribute('aria-current',on?'page':'false')})}
function setInboxFilter(value){const allowed=['all','unread','private','group'];inboxFilter=allowed.includes(value)?value:'all';document.querySelectorAll('[data-inbox-filter]').forEach(node=>{const on=node.dataset.inboxFilter===inboxFilter;node.classList.toggle('active',on);node.setAttribute('aria-pressed',String(on))});if(inboxFilter==='private'||inboxFilter==='group'){setFocus(false);setChatTab(inboxFilter)}renderContacts();renderGroups()}
document.querySelectorAll('[data-inbox-filter]').forEach(node=>node.onclick=()=>setInboxFilter(node.dataset.inboxFilter));
function setFocus(v){$('workspace').classList.toggle('focus-chat',v);$('focus-chat').textContent=v?'← Kembali ke daftar':'Perbesar chat';if(!v&&!peer&&!group)$('focus-chat').hidden=true}
$('focus-chat').onclick=()=>setFocus(!$('workspace').classList.contains('focus-chat'));
$('inbox-filter').oninput=()=>{renderContacts();renderGroups()};setInboxFilter('all');
$('nav-chats').onclick=()=>{$('workspace').classList.remove('dashboard-view');if(typeof closeUcokChat==='function')closeUcokChat(false);setFocus(false);dashboardEpoch++;$('dashboard-panel').hidden=true;if(!peer&&!group)$('empty').hidden=false;$('inbox-filter').focus()};
$('nav-updates').onclick=()=>openStories().catch(report);
const APPEARANCE_KEY='netpro:appearance';
function readAppearance(){try{const x=JSON.parse(localStorage.getItem(APPEARANCE_KEY)||'{}');return {theme:['system','light','dark'].includes(x.theme)?x.theme:'system',textSize:x.textSize==='large'?'large':'normal',reduced:!!x.reduced}}catch{return {theme:'system',textSize:'normal',reduced:false}}}
function applyAppearance(){const p=readAppearance();document.documentElement.dataset.theme=p.theme;document.documentElement.dataset.textSize=p.textSize;document.documentElement.classList.toggle('reduce-motion',p.reduced)}
function selectSetting(label,options,value){const l=el('label',label),s=el('select');for(const [v,t] of options){const o=el('option',t);o.value=v;o.selected=v===value;s.append(o)}l.append(s);return [l,s]}
function openAppearanceSettings(){const p=readAppearance(),[theme,themeInput]=selectSetting('Tema',[['system','Sesuai perangkat'],['light','Terang'],['dark','Gelap']],p.theme),[size,sizeInput]=selectSetting('Ukuran teks',[['normal','Normal'],['large','Besar']],p.textSize),motion=el('label','Kurangi animasi'),motionInput=el('input');motionInput.type='checkbox';motionInput.checked=p.reduced;motion.prepend(motionInput);modal('Tampilan',el('p','Preferensi ini disimpan di perangkat ini dan tidak berisi data akun.'),theme,size,motion,btn('Simpan tampilan',()=>{try{localStorage.setItem(APPEARANCE_KEY,JSON.stringify({theme:themeInput.value,textSize:sizeInput.value,reduced:motionInput.checked}))}catch{}applyAppearance();closeModal();notice('Tampilan tersimpan')}))}
function openPrivacySettings(){modal('Privasi & perangkat',el('p','NetPro tidak menampilkan token, password, ICE credential, atau isi chat pribadi di dashboard operasional.'),el('p','Sesi perangkat lain dicabut otomatis setelah password diganti.'),btn('Kelola notifikasi',()=>{$('notify').click()}),btn('Ganti password & cabut sesi lain',()=>{$('change-password').click()}))}
function openHelp(){const link=el('a','Buka NetPro LMS');link.href='/lms/?from=messenger';modal('Bantuan NetPro',el('p','Gunakan Chat untuk percakapan, Updates untuk status 24 jam, Panggilan untuk riwayat, dan Role untuk dashboard sesuai akun.'),link,el('p','Jika koneksi terganggu, tekan Coba lagi pada header.'))}
applyAppearance();
function openSettingsPage(){
 if(!me)return;
 if(typeof closeUcokChat==='function')closeUcokChat(false);
 $('workspace').classList.add('dashboard-view');$('focus-chat').hidden=true;dashboardEpoch++;
 $('dashboard-panel').hidden=false;$('empty').hidden=true;$('conversation').hidden=true;$('group-conversation').hidden=true;setAppNav('nav-settings');
 const dest=$('dashboard-content');$('dashboard-refresh').onclick=()=>openSettingsPage();dest.replaceChildren();
 const shell=el('section',undefined,'settings-page'),head=el('div',undefined,'settings-hero'),heroCopy=el('div',undefined,'settings-hero-copy');
 heroCopy.append(el('p','NETPRO · PENGATURAN','eyebrow'),el('h2','Preferensi aplikasi'),el('p','Atur pengalaman Messenger Anda dengan aman dan nyaman.'));
 head.append(heroCopy);
 const back=btn('Kembali ke Messenger',()=>{if(typeof closeUcokChat==='function')closeUcokChat(false);$('nav-chats').click()});head.append(back);shell.append(head);
 const grid=el('div',undefined,'settings-grid');
 const account=block('Akun & profil','Informasi akun yang sedang aktif.');account.append(el('p',me.name+' · @'+me.username),el('span',ROLE_LABEL[me.role]||'User','role-pill'));const accountActions=el('div',undefined,'actions');accountActions.append(btn('Edit profil',()=>$('profile').click()),btn('Ganti password',()=>$('change-password').click()));account.append(accountActions);
 const appearance=block('Tampilan','Preferensi disimpan di perangkat ini, tanpa mengirim data pribadi.');const p=readAppearance(),[theme,themeInput]=selectSetting('Tema',[['system','Sesuai perangkat'],['light','Terang'],['dark','Gelap']],p.theme),[size,sizeInput]=selectSetting('Ukuran teks',[['normal','Normal'],['large','Besar']],p.textSize),motion=el('label','Kurangi animasi'),motionInput=el('input');motionInput.type='checkbox';motionInput.checked=p.reduced;motion.prepend(motionInput);appearance.append(theme,size,motion,btn('Simpan tampilan',()=>{try{localStorage.setItem(APPEARANCE_KEY,JSON.stringify({theme:themeInput.value,textSize:sizeInput.value,reduced:motionInput.checked}))}catch{}applyAppearance();notice('Tampilan tersimpan')}));
 const privacy=block('Privasi & keamanan','Kontrol penting untuk menjaga akun dan percakapan.');privacy.append(el('p','Password, token, credential TURN, dan isi chat pribadi tidak ditampilkan di dashboard biasa.'),el('p','Pesan pribadi menggunakan enkripsi perangkat bila kunci tersedia; investigasi superadmin bersifat read-only dan selalu dicatat.'));
 const privacyActions=el('div',undefined,'actions');privacyActions.append(btn('Kelola notifikasi',()=>$('notify').click()),btn('Ganti password',()=>$('change-password').click()));privacy.append(privacyActions);
 const help=block('Bantuan & navigasi','Butuh konteks penggunaan?');const link=el('a','Buka NetPro LMS');link.href='/lms/?from=messenger';help.append(el('p','Chat untuk percakapan, Updates untuk status 24 jam, Panggilan untuk riwayat, dan Role untuk dashboard.'),link,btn('Buka dashboard '+(ROLE_LABEL[me.role]||'User'),()=>openRoleDashboard()));
 grid.append(account,appearance,privacy,help);shell.append(grid);dest.append(shell);$('dashboard-title').textContent='Pengaturan';$('dashboard-description').textContent='Preferensi akun, tampilan, privasi, dan bantuan.';
}
function openMobileMoreMenu(){
 const action=(label,id)=>btn(label,()=>{closeModal();$(id)?.click()});
 modal('Menu lainnya',
   el('p','Akun, kontak, notifikasi, dan preferensi Messenger.'),
   action('Profil','profile'),
   action('Ubah password','change-password'),
   action('Status','status'),
   action('Buku kontak','book'),
   action('Notifikasi','notify'),
   action('Pengaturan','nav-settings'),
   action('Keluar','logout'));
}
$('nav-settings').onclick=()=>openSettingsPage();const mobileMore=$('mobile-more');if(mobileMore)mobileMore.onclick=()=>openMobileMoreMenu();
$('nav-calls').onclick=async()=>{try{const r=await api('dashboard');const history=el('div');for(const c of r.recent_calls){const row=el('div',undefined,'dash-row');row.append(el('b',c.name+' (@'+c.username+')'),el('small',(c.kind==='video'?'Video call':'Telepon')+' · '+(c.end_reason==='missed'?'Tidak terjawab':c.end_reason==='declined'?'Ditolak':c.state==='ended'?'Berakhir':c.state)+' · '+new Date(c.created*1000).toLocaleString('id-ID')));const contact=contacts.find(x=>x.username===c.username);if(contact)row.append(btn('Buka chat',()=>{closeModal();selectPeer(contact).catch(report)}));history.append(row)}if(!history.children.length)history.append(el('p','Belum ada panggilan. Mulai telepon atau video call dari chat pribadi.'));modal('Riwayat panggilan',history)}catch(e){report(e)}};


const lmsRoute=/^(?:|pendahuluan\/|routing-statis\/|lab\/|studio\/|assessment\/|study\/|achievement\/|jurnal\/|ftp-chat\/|pertemuan-(?:0[1-9]|1[0-6])\/)$/;
async function shareLesson(route){if(!lmsRoute.test(route))return notice('Materi tidak valid');await Promise.all([loadContacts(),loadGroups()]);const link=location.origin+'/lms/'+route;const text='Materi NetPro: '+link;const list=el('div');for(const c of contacts)list.append(btn('Pribadi · '+c.name,async()=>{try{await post('messages',{peer:c.id,text});closeModal();await selectPeer(c)}catch(e){report(e)}}));for(const g of groups)list.append(btn('Grup · '+g.name,async()=>{try{await post('groups/'+g.id+'/messages',{text});closeModal();await selectGroup(g)}catch(e){report(e)}}));modal('Bagikan materi LMS',el('p',link),list)}
async function openLms(){const [r,summary]=await Promise.all([api('lms/announcements'),api('lms/summary')]);const list=el('div');const link=el('a','Buka LMS terhubung');link.href='/lms/?from=messenger';list.append(link,el('p','Progres '+summary.done+'/'+summary.total+' · '+summary.unread+' belum dibaca'));for(const item of r.items){const row=el('div',undefined,'dash-row');row.append(el('b',(item.kind==='assignment'?'Tugas · ':'Pengumuman · ')+item.title),el('p',item.content),el('small',item.author+' · '+new Date(item.created*1000).toLocaleString('id-ID')));const a=el('a','Buka materi');a.href='/lms/'+item.route;row.append(a);if(!item.seen)row.append(btn('Tandai dibaca',async()=>{await post('lms/announcements/'+item.id+'/read',{});await openLms()}));if(item.can_delete)row.append(btn('Hapus pengumuman',async()=>{if(confirm('Hapus pengumuman?')){await post('lms/announcements/'+item.id+'/delete',{});await openLms()}}));list.append(row)}if(me.role!=='user'){const [a,t]=field('Judul','',120),[b,c]=field('Isi','',4000),[d,route]=field('Route materi (contoh pertemuan-01/)','',50),kind=el('select');for(const [v,label] of [['announcement','Pengumuman'],['assignment','Tugas']]){const opt=el('option',label);opt.value=v;kind.append(opt)}list.append(el('h3','Publikasikan'),a,b,d,kind,btn('Publikasikan',async()=>{try{await post('lms/announcements',{title:t.value,content:c.value,route:route.value,kind:kind.value});await openLms()}catch(e){report(e)}}))}modal('NetPro LMS',list)}
$('nav-lms').onclick=()=>openLms().catch(report);
function messageText(target,value){if(typeof value==='string'&&value.startsWith('Materi NetPro: ')){const url=value.slice(14);try{const u=new URL(url);if(u.origin===location.origin&&u.pathname.startsWith('/lms/')&&lmsRoute.test(u.pathname.slice(5))&&!u.search&&!u.hash){const a=el('a','Buka materi LMS · '+u.pathname.slice(5));a.href=u.href;target.append(a);return}}catch{}}target.append(el('p',value))}

async function openNvidiaAI(topic=''){return openUcokChat(topic)}
$('nav-ai').onclick=()=>openUcokChat().catch(report);
function setMobileNav(active){document.querySelectorAll('#mobile-nav button').forEach(x=>x.classList.toggle('active',x.id===active))}
const mobileNavMap={mobileChat:'nav-chats',mobileUpdates:'nav-updates',mobileCalls:'nav-calls',mobileLms:'nav-lms',mobileAi:'nav-ai',mobileDashboard:'dashboard'};for(const [mobile,target] of Object.entries(mobileNavMap)){const node=$(mobile);if(node)node.onclick=()=>{setMobileNav(mobile);$(target)?.click()}}setMobileNav('mobile-chat');
$('ucok-fab').onclick=()=>openUcokChat().catch(report);

function openBackup(){const [a,password]=field('Password akun Superadmin','',128),[b,phrase]=field('Passphrase backup unik (min. 16 karakter)','',256),[c,repeat]=field('Ulangi passphrase backup','',256);for(const input of [password,phrase,repeat]){input.type='password';input.autocomplete='off'}const submit=btn('Unduh backup terenkripsi',async()=>{if(phrase.value.length<16||phrase.value!==repeat.value||phrase.value===password.value)return notice('Passphrase harus unik, cocok dan minimal 16 karakter');submit.disabled=true;try{const res=await fetch('/api/admin/backup/export',{method:'POST',credentials:'same-origin',headers:{'X-NetPro':'1','Content-Type':'application/json'},body:JSON.stringify({password:password.value,passphrase:phrase.value}),cache:'no-store',signal:AbortSignal.timeout(180000)});if(!res.ok){const x=await res.json();throw Error(x.error||'Ekspor gagal')}const blob=await res.blob();const url=URL.createObjectURL(blob),link=el('a');link.href=url;link.download='netpro-'+new Date().toISOString().slice(0,10)+'.npb';link.click();setTimeout(()=>URL.revokeObjectURL(url),30000);closeModal();notice('Cadangan terenkripsi siap disimpan secara terpisah')}catch(e){report(e)}finally{password.value=phrase.value=repeat.value='';submit.disabled=false}});
  const selfTestStatus=el('p','Belum dijalankan.','backup-self-test-status');
  selfTestStatus.setAttribute('role','status');
  selfTestStatus.setAttribute('aria-live','polite');
  const selfTest=btn('Uji backup + restore aman',async()=>{
    if(phrase.value.length<16||phrase.value!==repeat.value||phrase.value===password.value)return notice('Isi password dan passphrase unik terlebih dahulu');
    selfTest.disabled=true;
    selfTestStatus.textContent='Menjalankan uji backup dan restore terisolasi…';
    try{
      const res=await fetch('/api/admin/backup/self-test',{method:'POST',credentials:'same-origin',headers:{'X-NetPro':'1','Content-Type':'application/json'},body:JSON.stringify({password:password.value,passphrase:phrase.value}),cache:'no-store',signal:AbortSignal.timeout(180000)});
      const x=await res.json();if(!res.ok)throw Error(x.error||'Uji backup gagal');
      const summary='Backup '+x.export+' · restore '+x.restore+' · integritas '+x.integrity;
      selfTestStatus.textContent=summary;
      closeModal();
      try{if(typeof openRoleDashboard==='function')await openRoleDashboard()}catch{}
      notice(summary);
    }catch(e){
      const message=friendlyError(e,'Uji backup/restore gagal. Database asli tidak diubah.');
      selfTestStatus.textContent=message;
      closeModal();
      notice(message);
    }finally{selfTest.disabled=false}
  });
  modal('Backup database',el('p','Cadangan mencakup akun, pesan, LMS, dan referensi lampiran Drive. File eksternal Drive tidak disalin. Simpan file dan passphrase secara terpisah. Sesi login lama dinonaktifkan pada hasil restore.'),a,b,c,selfTestStatus,submit,selfTest)}



// Keep navigation controls reliable after modular scripts or cached markup change.
document.querySelectorAll('.app-nav button').forEach(node=>node.addEventListener('click',()=>setAppNav(node.id)));
function hardenNavigation(){
  const ids=['connection-retry','focus-chat','nav-chats','nav-updates','nav-calls','nav-contacts','nav-role','nav-settings','nav-lms','nav-ai','mobile-chat','mobile-updates','mobile-calls','mobile-lms','mobile-ai','mobile-dashboard','mobile-more','ucok-fab'];
  for(const id of ids){
    const node=$(id);
    if(!node)continue;
    node.type='button';
    const action=node.onclick;
    if(typeof action!=='function')continue;
    node.onclick=event=>{
      event?.preventDefault();
      try{const result=action.call(node,event);if(result&&typeof result.catch==='function')result.catch(report)}
      catch(error){report(error)}
    };
  }
}
hardenNavigation();


// Mobile Dashboard must invoke the role dashboard directly; the desktop button is hidden on small screens.
function openRoleDashboard(){
  if(typeof openDashboard!=='function'){
    notice('Dashboard belum siap. Muat ulang aplikasi lalu coba lagi.');
    return;
  }
  if(typeof closeUcokChat==='function')closeUcokChat(false);
  $('group-conversation').hidden=true;
  accountCursor=0;
  return openDashboard();
}
const navContacts=$('nav-contacts');
if(navContacts)navContacts.onclick=()=>{setAppNav('nav-contacts');if(typeof closeUcokChat==='function')closeUcokChat(false);$('workspace').classList.remove('dashboard-view');$('dashboard-panel').hidden=true;$('empty').hidden=false;setFocus(false);setChatTab('private');renderContacts();$('inbox-filter').focus()};
const navRole=$('nav-role');
if(navRole)navRole.onclick=()=>{setAppNav('nav-role');return openRoleDashboard()};
const roleDashboard=$('dashboard');
if(roleDashboard)roleDashboard.onclick=()=>Promise.resolve(openRoleDashboard()).catch(report);
const mobileRoleDashboard=$('mobile-dashboard');
if(mobileRoleDashboard)mobileRoleDashboard.onclick=event=>{
  event?.preventDefault();
  setMobileNav('mobileDashboard');
  Promise.resolve(openRoleDashboard()).catch(report);
};

// Mobile bottom navigation uses direct handler invocation so it remains functional when
// desktop navigation controls are hidden by responsive CSS. This avoids relying on a
// synthetic click against a display:none target on mobile browsers.
function invokeNavigationHandler(targetId){
  const target=$(targetId);
  if(!target||typeof target.onclick!=='function')return;
  try{
    const result=target.onclick.call(target);
    if(result&&typeof result.catch==='function')result.catch(report);
  }catch(error){report(error)}
}
function bindMobileBottomNavigation(){
  const actions={
    'mobile-chat':()=>invokeNavigationHandler('nav-chats'),
    'mobile-updates':()=>invokeNavigationHandler('nav-updates'),
    'mobile-calls':()=>invokeNavigationHandler('nav-calls'),
    'mobile-lms':()=>invokeNavigationHandler('nav-lms'),
    'mobile-ai':()=>invokeNavigationHandler('nav-ai'),
    'mobile-dashboard':()=>openRoleDashboard()
  };
  for(const [id,action] of Object.entries(actions)){
    const node=$(id);
    if(!node)continue;
    node.type='button';
    node.onclick=event=>{
      event?.preventDefault();
      setMobileNav(id);
      try{
        const result=action();
        if(result&&typeof result.catch==='function')result.catch(report);
      }catch(error){report(error)}
    };
  }
}
bindMobileBottomNavigation();
