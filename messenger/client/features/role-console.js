const ROLE_CAPABILITY_LABELS={
  dashboard_personal:'Dashboard pribadi',register_login_logout:'Register · login · logout',private_chat:'Chat pribadi',
  group_chat:'Chat grup',text_messages:'Pesan teks',message_search_pagination:'Cari pesan · pagination',
  reply_reaction_emoji:'Reply · reaction · emoji',delete_own_messages:'Hapus pesan untuk saya',
  delete_everyone_own_messages:'Hapus pesan sendiri untuk semua',view_once:'Pesan sekali lihat',
  delivered_read_receipts:'Status terkirim · dibaca',typing_indicator:'Indikator mengetik',
  photo_audio_video_documents:'Foto · audio · video · dokumen',browser_recording:'Rekam audio/video',
  contacts:'Kontak',share_contact:'Bagikan kontak',profile:'Profil',profile_photo:'Foto profil',
  status_updates:'Status / Updates',status_viewers:'Daftar penonton status',location_share:'Bagikan lokasi',
  live_location:'Lokasi live',voice_call:'Voice call',video_call:'Video call',group_calls:'Panggilan grup',
  call_history:'Riwayat panggilan',push_notifications:'Notifikasi push',lms_read_progress:'LMS · progres belajar',
  ucok_ai_text_image_audio_video:'Ucok AI teks · foto · audio · video',google_drive_storage:'Google Drive storage',
  private_text_e2ee:'E2EE teks chat pribadi',settings:'Pengaturan',password_change:'Ganti password',
  lms_publish:'Publikasi LMS',user_directory:'Direktori akun',user_suspend_activate:'Suspend / aktifkan User',
  own_audit:'Audit tindakan sendiri',global_audit:'Audit global',audit_export:'Ekspor audit CSV',
  create_user:'Buat akun User',change_roles:'Ubah role Admin/User',reset_password:'Reset password akun',
  revoke_sessions:'Cabut semua sesi akun',edit_accounts:'Edit nama dan username akun',
  system_configuration:'Konfigurasi runtime',storage_control:'Kontrol Google Drive / storage',
  encrypted_backup:'Backup terenkripsi',call_monitoring:'Monitoring panggilan',group_management:'Kelola grup',
  conversation_investigation:'Investigasi read-only',session_monitoring:'Monitoring sesi aktif'
};

function roleConsoleBlock(title,description){const node=el('section',undefined,'dash-block role-console-block');node.append(el('h2',title));if(description)node.append(el('p',description,'dash-muted'));return node}
function roleConsoleButton(label,fn){const node=btn(label,fn);node.classList.add('role-console-action');return node}
async function mountRoleConsole(){
  const dest=$('dashboard-content');
  if(!dest||!dest.dataset.role||!me)return;
  dest.querySelectorAll('.role-console-block').forEach(node=>node.remove());
  try{
    const caps=await api('role-capabilities');
    const access=roleConsoleBlock('Hak akses role','Daftar ini dibaca dari server dan mengikuti role sesi aktif.');
    const list=el('div',undefined,'role-capability-list');
    for(const capability of caps.capabilities||[]){const item=el('span',ROLE_CAPABILITY_LABELS[capability]||capability,'role-capability');item.title=capability;list.append(item)}
    access.append(list);
    const history=dest.querySelector('h2')?.parentElement;
    if(history)dest.insertBefore(access,history);else dest.append(access);
  }catch(error){report(error);return}

  if(me.role!=='superadmin')return;
  const config=roleConsoleBlock('Konfigurasi sistem','Nilai sensitif tidak pernah dikirim. Perubahan deployment seperti credential tetap dikelola melalui Railway.');
  const configOutput=el('pre','Memuat konfigurasi…','network-details');
  const renderConfig=async()=>{try{const x=await api('admin/config');configOutput.textContent=[
    'Release: '+x.release,
    'Cookie secure: '+(x.runtime.cookie_secure?'aktif':'nonaktif'),
    'Sesi: '+x.runtime.session_days+' hari',
    'Registrasi publik: '+(x.settings.registration_enabled?'terbuka':'ditutup'),
    'Upload maksimum: '+fmtBytes(x.runtime.max_upload_bytes),
    'Kuota storage: '+fmtBytes(x.runtime.storage_quota_bytes),
    'Grup maksimum: '+x.runtime.max_group_members+' anggota',
    'TCP: '+(x.services.tcp?'ONLINE':'OFFLINE')+' · FTP: '+(x.services.ftp?'ONLINE':'OFFLINE'),
    'Drive: '+x.services.drive_mode+' · probe '+x.services.drive_probe,
    'TURN: '+(x.services.turn?'dikonfigurasi':'belum dikonfigurasi'),
    'Ucok AI: '+(x.services.ai_ready?'siap':x.services.ai_configured?'terkonfigurasi, probe belum lulus':'belum dikonfigurasi'),
    'Privasi Admin: tidak dapat membaca isi DM/file',
    'Investigasi Superadmin: read-only'
  ].join('\n')}catch(error){configOutput.textContent=friendlyError(error);report(error)}};
  const runtimeControls=el('div',undefined,'actions');
  const toggleRegistration=async()=>{try{const current=await api('admin/config');await post('admin/config',{registration_enabled:!current.settings.registration_enabled});await renderConfig();notice(current.settings.registration_enabled?'Registrasi publik ditutup':'Registrasi publik dibuka')}catch(error){report(error)}};
  const changeSessionDays=async()=>{const value=prompt('Durasi sesi login (1–30 hari)','7');if(value===null)return;try{const days=Number(value);if(!Number.isInteger(days)||days<1||days>30)return notice('Durasi sesi harus 1–30 hari');await post('admin/config',{session_days:days});await renderConfig();notice('Durasi sesi diperbarui')}catch(error){report(error)}};
  runtimeControls.append(roleConsoleButton('Buka/tutup registrasi',toggleRegistration),roleConsoleButton('Ubah durasi sesi',changeSessionDays));
  const controls=el('div',undefined,'actions');controls.append(roleConsoleButton('Refresh konfigurasi',()=>renderConfig()),roleConsoleButton('Unduh audit CSV',async()=>{try{const response=await fetch('/api/admin/audit/export',{credentials:'same-origin',headers:{'X-NetPro':'1'},cache:'no-store'});if(!response.ok)throw Error('Ekspor audit gagal');const blob=await response.blob(),url=URL.createObjectURL(blob),link=el('a');link.href=url;link.download='netpro-audit.csv';link.click();setTimeout(()=>URL.revokeObjectURL(url),30000);notice('Audit CSV siap diunduh')}catch(error){report(error)}}));config.append(controls,configOutput);dest.append(config);await renderConfig();

  config.append(runtimeControls);
  const sessions=roleConsoleBlock('Monitoring sesi aktif','Jumlah sesi aktif per akun. Token sesi tidak pernah ditampilkan.');
  const sessionList=el('div',undefined,'role-session-list');const refreshSessions=async()=>{try{const x=await api('admin/sessions');sessionList.replaceChildren();for(const item of x.sessions){const row=el('div',undefined,'dash-row');row.append(el('b',item.name+' (@'+item.username+')'),el('small',(ROLE_LABEL[item.role]||item.role)+' · '+item.sessions+' sesi aktif'+(item.suspended?' · nonaktif':'')));if(item.id!==me.id&&item.sessions)row.append(roleConsoleButton('Cabut sesi',async()=>{if(!confirm('Cabut semua sesi @'+item.username+'?'))return;try{await post('admin/users/'+item.id,{action:'revoke_sessions'});await refreshSessions();notice('Sesi akun dicabut')}catch(error){report(error)}}));sessionList.append(row)}if(!sessionList.children.length)sessionList.append(el('p','Tidak ada sesi aktif.','dash-muted'))}catch(error){sessionList.replaceChildren(el('p',friendlyError(error),'dash-muted'));report(error)}};
  sessions.append(roleConsoleButton('Refresh sesi',refreshSessions),sessionList);dest.append(sessions);await refreshSessions();

  const audit=Array.from(dest.querySelectorAll('.dash-block')).find(node=>node.querySelector('h2')?.textContent==='Audit moderasi');
  if(audit&&!audit.querySelector('.role-audit-export')){const exportButton=roleConsoleButton('Unduh audit CSV',async()=>{try{const response=await fetch('/api/admin/audit/export',{credentials:'same-origin',headers:{'X-NetPro':'1'},cache:'no-store'});if(!response.ok)throw Error('Ekspor audit gagal');const blob=await response.blob(),url=URL.createObjectURL(blob),link=el('a');link.href=url;link.download='netpro-audit.csv';link.click();setTimeout(()=>URL.revokeObjectURL(url),30000)}catch(error){report(error)}});exportButton.classList.add('role-audit-export');audit.append(exportButton)}
  const userList=$('admin-user-list');if(userList&&!userList.dataset.roleConsoleBound){userList.dataset.roleConsoleBound='1';const addUsernameControls=async()=>{for(const row of userList.querySelectorAll('.dash-user')){if(row.querySelector('.edit-username-action'))continue;const match=row.textContent.match(/@([a-z0-9_]{3,24})/);if(!match)continue;try{const result=await api('admin/users?q='+encodeURIComponent(match[1]));const target=result.users.find(item=>item.username===match[1]);if(!target)continue;const action=roleConsoleButton('Edit username',async()=>{const username=prompt('Username baru',target.username);if(!username||username===target.username)return;try{await post('admin/users/'+target.id,{action:'edit_username',username});notice('Username diperbarui');await openDashboard()}catch(error){report(error)}});action.classList.add('edit-username-action');row.querySelector('.actions')?.append(action)}catch{}}
    };await addUsernameControls()}
  const nav=dest.querySelector('.dash-nav');
  if(nav)for(const section of dest.querySelectorAll('.role-console-block')){
    const heading=section.querySelector('h2'),label=heading?.textContent;
    if(!heading||!label||Array.from(nav.querySelectorAll('button')).some(x=>x.textContent===label))continue;
    const link=btn(label,()=>section.scrollIntoView({block:'start'}));link.dataset.roleConsoleNav=label;nav.append(link);
  }
}

if(typeof window.openDashboard==='function'&&!window.__netproRoleConsole){
  const baseOpenDashboard=window.openDashboard;
  window.openDashboard=async function(...args){const result=await baseOpenDashboard.apply(this,args);await mountRoleConsole();return result};
  window.__netproRoleConsole=true;
}
