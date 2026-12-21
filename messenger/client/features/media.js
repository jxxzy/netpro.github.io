function validateClientMedia(file,kind='media'){if(!file)return false;const max=10*1024*1024;if(file.size>max){notice(kind+' maksimal 10 MiB');return false}return true}
function paintAvatar(node,u){const initials=u.name.slice(0,2).toUpperCase();if(node.dataset.version===String(u.avatar_version||'')&&(node.textContent===initials||node.querySelector('img')))return;node.dataset.version=String(u.avatar_version||'');node.replaceChildren(el('span',initials));if(u.avatar_version){const image=el('img');image.alt='';image.src='/api/avatar/'+u.id+'?v='+u.avatar_version;image.onload=()=>{if(node.dataset.version===String(u.avatar_version))node.replaceChildren(image)}}}
const editProfile=$('profile').onclick;
$('profile').onclick=()=>{editProfile();const file=el('input');file.type='file';file.accept='image/png,image/jpeg,image/webp,image/gif';file.setAttribute('aria-label','Foto profil');file.onchange=()=>{if(file.files[0]&&!validateClientMedia(file.files[0],'Foto profil'))file.value=''};$('modal-body').append(el('h3','Foto profil'),file,btn('Unggah foto',async()=>{if(!file.files[0])return notice('Pilih foto');try{const form=new FormData();form.set('file',file.files[0]);await api('avatar',{method:'POST',body:form});showWorkspace((await api('me')).user);closeModal();notice('Foto profil tersimpan')}catch(e){report(e)}}),btn('Hapus foto',async()=>{try{await post('avatar',{remove:true});showWorkspace((await api('me')).user);closeModal()}catch(e){report(e)}}))};
async function openStories(){
 const r=await api('stories');
 const [captionInput,caption]=field('Tulis status','',500);
 const file=el('input');file.type='file';file.accept='image/*,video/*';file.setAttribute('aria-label','Media status');
 const publish=btn('Publikasikan status',async()=>{
  try{
   if(file.files[0]){
    if(!validateClientMedia(file.files[0],'Media status'))return;
    const form=new FormData();form.set('caption',caption.value);form.set('file',file.files[0]);
    await api('stories',{method:'POST',body:form});
   }else await post('stories',{caption:caption.value});
   await openStories();notice('Status diterbitkan');
  }catch(e){report(e)}
 });
 file.onchange=()=>{if(file.files[0]&&!validateClientMedia(file.files[0],'Media status'))file.value=''};const addStatus=btn('＋ Tambah status',()=>modal('Buat status',captionInput,file,publish));
 addStatus.className='story-add';
 const center=el('div',undefined,'story-center');
 const intro=el('p','Status menghilang otomatis setelah 24 jam. Hanya kontak yang saling menyimpan yang dapat melihatnya.','story-intro');
 const own=r.stories.filter(x=>x.owner===me.id);
 const recent=r.stories.filter(x=>x.owner!==me.id);
 const ownRow=el('div',undefined,'story-own');
 const ownAvatar=el('span',undefined,'story-avatar');paintAvatar(ownAvatar,me);
 const ownInfo=el('div');ownInfo.append(el('b','Status saya'),el('small',own.length?(own.length+' status aktif'):'Belum ada status'));
 ownRow.append(ownAvatar,ownInfo,addStatus);
 if(own.length)ownRow.append(btn('Lihat status',()=>openStoryViewer(own[0])));
 center.append(el('h3','Status saya'),ownRow);
 center.append(el('h3','Update terbaru'));
 if(!recent.length)center.append(el('p','Belum ada update dari kontak.','story-empty'));
 for(const item of recent)center.append(storyRow(item));
 if(own.length){
  center.append(el('h3','Status saya yang aktif'));
  for(const item of own)center.append(storyRow(item));
 }
 modal('Updates · 24 jam',intro,center);
}
function storyRow(item){
 const row=el('article',undefined,'story-row');
 const avatar=el('span',undefined,'story-avatar'+(item.viewed?' viewed':'unviewed'));paintAvatar(avatar,item);
 const info=el('div');info.append(el('b',item.name),el('small','@'+item.username+' · '+(item.viewed?'Sudah dilihat':'Belum dilihat')+' · '+new Date(item.created*1000).toLocaleTimeString('id-ID',{hour:'2-digit',minute:'2-digit'})));
 if(item.caption)info.append(el('small',item.caption,'story-caption'));
 const open=btn(item.mime?'Lihat status':'Buka status teks',()=>openStoryViewer(item));open.className='story-open';
 row.append(avatar,info,open);
 if(item.owner===me.id){
  row.append(btn('Penonton ('+(item.views||0)+')',async()=>{try{const x=await api('stories/'+item.id+'/viewers');modal('Penonton status',...(x.viewers.length?x.viewers.map(v=>el('p',v.name+' (@'+v.username+')')):[el('p','Belum ada yang melihat status ini.')]),btn('Kembali',()=>openStories().catch(report)))}catch(e){report(e)}}));
  row.append(btn('Hapus',async()=>{if(!confirm('Hapus status ini?'))return;try{await post('stories/'+item.id+'/delete',{});await openStories();notice('Status dihapus')}catch(e){report(e)}}));
 }
 return row;
}
async function openStoryViewer(item){
 try{
  await post('stories/'+item.id+'/view',{});
  const content=el('div',undefined,'story-viewer');
  if(item.caption)content.append(el('p',item.caption,'story-viewer-caption'));
  if(item.mime)media(content,{mime:item.mime,filename:'Status'},'/api/stories/'+item.id+'/media');
  if(!item.caption&&!item.mime)content.append(el('p','Status kosong','story-empty'));
  content.append(el('small',item.name+' · @'+item.username+' · '+new Date(item.created*1000).toLocaleString('id-ID')));
  modal('Status · '+item.name,content,btn('Kembali ke Updates',()=>openStories().catch(report)));
 }catch(e){report(e)}
}
$('stories').onclick=()=>openStories().catch(report);
$('book').onclick=async()=>{try{await loadContacts();const list=el('div');const [label,filter]=field('Cari kontak tersimpan','',60);const render=()=>{list.replaceChildren();for(const c of contacts.filter(c=>c.saved&&(c.name+' '+c.username).toLowerCase().includes(filter.value.toLowerCase()))){const row=el('div',undefined,'dash-row');row.append(contactButton(c),btn('Hapus dari buku kontak',async()=>{try{await post('contact',{peer:c.id,remove:true});await loadContacts();render()}catch(e){report(e)}}));row.firstChild.onclick=()=>{closeModal();selectPeer(c).catch(report)};list.append(row)}if(!list.children.length)list.append(el('p','Tidak ada kontak tersimpan'))};filter.oninput=render;render();modal('Buku kontak',label,list)}catch(e){report(e)}};
$('older').onclick=async()=>{if(!peer||!olderCursor)return;const id=peer.id;try{const r=await api('messages?peer='+id+'&before='+olderCursor);if(peer?.id!==id)return;olderMessages=[...r.messages,...olderMessages];messages=[...r.messages,...messages];olderCursor=r.before;$('older').hidden=olderCursor===null;renderMessages()}catch(e){report(e)}};
$('chat-search').onclick=()=>{if(!peer)return;const id=peer.id,[label,input]=field('Cari kata atau nama file','',120),result=el('div');modal('Cari pesan',label,btn('Cari',async()=>{try{const r=await api('messages?peer='+id+'&q='+encodeURIComponent(input.value));result.replaceChildren(...r.messages.map(m=>btn(m.text||m.filename||'Pesan',()=>{closeModal();const x=$('message-'+m.id);if(x)x.scrollIntoView({block:'center'});else{messages=[m,...messages.filter(x=>x.id!==m.id)].sort((a,b)=>a.id-b.id);renderMessages();$('message-'+m.id)?.scrollIntoView({block:'center'})}})));if(!r.messages.length)result.append(el('p','Tidak ada hasil'))}catch(e){report(e)}}),result)};
$('bulk').onclick=()=>{selecting=true;selected.clear();$('bulk-tools').hidden=false;renderMessages()};
$('bulk-cancel').onclick=()=>{selecting=false;selected.clear();$('bulk-tools').hidden=true;renderMessages()};
async function bulkDelete(everyone,clear=false){if(!peer||(!clear&&!selected.size))return;if(!confirm(clear?'Bersihkan riwayat untuk akun Anda?':'Hapus pesan yang dipilih?'))return;try{await post('messages/bulk-delete',{peer:peer.id,ids:[...selected],everyone,clear});selecting=false;selected.clear();olderMessages=[];olderCursor=null;signature='';$('bulk-tools').hidden=true;await loadMessages()}catch(e){report(e)}}
$('bulk-self').onclick=()=>bulkDelete(false);$('bulk-all').onclick=()=>bulkDelete(true);$('clear-chat').onclick=()=>bulkDelete(false,true);
$('text').addEventListener('input',()=>{if(peer&&Date.now()-lastTyping>3000){lastTyping=Date.now();post('typing',{peer:peer.id}).catch(()=>{})}});
function uploadProgress(path,form){return new Promise((resolve,reject)=>{const x=new XMLHttpRequest();x.open('POST','/api/'+path);x.setRequestHeader('X-NetPro','1');x.timeout=120000;const progress=$('upload-progress');progress.hidden=false;progress.value=0;x.upload.onprogress=e=>{if(e.lengthComputable)progress.value=e.loaded/e.total*100};const finish=()=>{progress.hidden=true};x.onload=()=>{finish();if(x.status>=200&&x.status<300){resolve();return}let msg='HTTP '+x.status;try{msg=JSON.parse(x.responseText).error||msg}catch{}reject(Object.assign(Error(msg),{status:x.status}))};x.onerror=x.ontimeout=()=>{finish();reject(Error('Transfer terputus, periksa jaringan'))};x.send(form)})}
function stopRecord(){if(recorder&&recorder.state!=='inactive'){recorder.onstop=null;recorder.stop()}if(recordStream)recordStream.getTracks().forEach(t=>t.stop());recorder=null;recordStream=null;recordParts=[];if($('record-audio'))$('record-audio').textContent='Rekam audio';if($('record-video'))$('record-video').textContent='Rekam video'}
async function record(kind){if(recorder){recorder.stop();return}if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder)return notice('Browser tidak mendukung perekaman');const target=peer?.id;try{recordStream=await navigator.mediaDevices.getUserMedia({audio:true,video:kind==='video'});if(peer?.id!==target){stopRecord();return}recorder=new MediaRecorder(recordStream);const active=recorder;recordParts=[];active.ondataavailable=e=>{if(e.data.size)recordParts.push(e.data)};active.onstop=()=>{const mime=active.mimeType.split(';')[0]|| (kind==='video'?'video/webm':'audio/webm');const ext=mime.endsWith('mp4')?'mp4':mime.endsWith('ogg')?'ogg':'webm';const file=new File(recordParts,'rekaman-'+Date.now()+'.'+ext,{type:mime});stopRecord();if(peer?.id!==target)return;if(file.size>10*1024*1024)return notice('Rekaman melebihi 10 MiB');recordedFile=file;$('file').value='';$('file-name').textContent=file.name+' · '+fmtBytes(file.size);notice('Rekaman siap dikirim')};active.start(1000);$('record-'+kind).textContent='Stop rekam';notice('Sedang merekam, maksimal 60 detik');setTimeout(()=>{if(recorder===active&&active.state==='recording')active.stop()},60000)}catch(e){stopRecord();report(e)}}
$('record-audio').onclick=()=>record('audio');$('record-video').onclick=()=>record('video');
function stopRing(){clearInterval(ringTimer);ringTimer=null;if(ringContext){ringContext.close().catch(()=>{});ringContext=null}}
function startRing(){stopRing();try{const C=window.AudioContext||window.webkitAudioContext;if(!C)return;ringContext=new C();const beep=()=>{if(!ringContext||ringContext.state!=='running')return;const osc=ringContext.createOscillator(),gain=ringContext.createGain();osc.frequency.value=520;gain.gain.value=.07;osc.connect(gain);gain.connect(ringContext.destination);osc.start();osc.stop(ringContext.currentTime+.22)};ringContext.resume().then(beep).catch(()=>{});ringTimer=setInterval(beep,1600)}catch{}}
$('fullscreen').onclick=()=>{$('remote-video').requestFullscreen?.().catch(report)};
$('switch-camera').onclick=async()=>{if(!pc||!stream)return;const active=pc;try{const next=await navigator.mediaDevices.getUserMedia({video:{facingMode:frontCamera?'environment':'user'},audio:false});const track=next.getVideoTracks()[0];if(pc!==active){track.stop();return}const sender=pc.getSenders().find(s=>s.track?.kind==='video');if(!sender){track.stop();return}await sender.replaceTrack(track);for(const old of stream.getVideoTracks()){stream.removeTrack(old);old.stop()}stream.addTrack(track);$('local-video').srcObject=stream;frontCamera=!frontCamera}catch(e){report(e)}};
let pushEnabled=false;
function decodeKey(key){const raw=atob(key.replace(/-/g,'+').replace(/_/g,'/')+'='.repeat((4-key.length%4)%4));return Uint8Array.from(raw,x=>x.charCodeAt(0))}
$('notify').onclick=async()=>{try{if(!('Notification'in window)||!navigator.serviceWorker||!window.PushManager)return notice('Push tidak didukung browser ini');if(await Notification.requestPermission()!=='granted')return notice('Izin notifikasi ditolak');const registration=await navigator.serviceWorker.register('/sw.js');await navigator.serviceWorker.ready;let sub=await registration.pushManager.getSubscription();if(!sub){const r=await api('push/key');sub=await registration.pushManager.subscribe({userVisibleOnly:true,applicationServerKey:decodeKey(r.key)})}await post('push/subscribe',sub.toJSON());pushEnabled=true;modal('Notifikasi aktif',el('p','Push dapat berjalan ketika halaman ditutup pada perangkat yang mendukung.'),btn('Tes notifikasi',async()=>{try{await post('push/test',{});notice('Tes masuk antrean')}catch(e){report(e)}}),btn('Nonaktifkan push',async()=>{try{await post('push/unsubscribe',{endpoint:sub.endpoint});await sub.unsubscribe();pushEnabled=false;closeModal();notice('Push dinonaktifkan')}catch(e){report(e)}}))}catch(e){report(e)}};
if(navigator.serviceWorker)navigator.serviceWorker.register('/sw.js').catch(()=>{});

