/* NetPro account-scoped LMS state; public Pages remains offline/local. */
(()=>{'use strict';
const cloud=location.pathname.startsWith('/lms/')&&location.host!=='jxxzy.github.io';
const keyOk=k=>/^(?:netpro\.(?:done|theme|editor|runs|bookmarks|files|flow|scores|notes|target|readingScale|journal\.(?:name|nim|class|module|goal|steps|code|result|analysis)|(?:step|essay)\.\d{1,2}\.\d{1,2}|(?:prep|introessay)\.[\w-]{1,40})|learning-academy\.workspace\.v2)$/.test(k);
const origin='https://netpro-messenger-1798436164.indonesiacentral.cloudapp.azure.com';
let account=null,items={},dirty=new Map(),running=null,problem='',timer=null,blocked=false;
async function api(path,body){const r=await fetch('/api/lms/'+path,{credentials:'same-origin',cache:'no-store',...(body?{method:'POST',headers:{'Content-Type':'application/json','X-NetPro':'1'},body:JSON.stringify(body)}:{})});const x=await r.json();if(!r.ok)throw Object.assign(Error(x.error||'HTTP '+r.status),{status:r.status});return x}
function status(){const n=document.getElementById('lms-sync-status');if(n)n.textContent=cloud?(problem||(!account?'Login diperlukan':dirty.size?'Menyimpan '+dirty.size+' bagian…':'Tersinkron · @'+account.username)):'Mode lokal · data di browser'}
function read(k,f){if(cloud)return items[k]?.value??f;try{return JSON.parse(localStorage.getItem(k))??f}catch{return f}}
function save(k,v){if(!keyOk(k))return false;if(!cloud){try{localStorage.setItem(k,JSON.stringify(v));return true}catch{return false}}if(!account)return false;const old=items[k];if(old&&JSON.stringify(old.value)===JSON.stringify(v))return true;const value=JSON.parse(JSON.stringify(v));items[k]={value,revision:old?.revision||0};dirty.set(k,value);clearTimeout(timer);if(!blocked)timer=setTimeout(()=>flush().catch(()=>{}),500);status();return true}
async function flush(){if(!cloud||!account)return;if(blocked)throw Error(problem||'Sinkronisasi diblokir; ekspor cadangan dan muat ulang');if(running)return running;clearTimeout(timer);running=(async()=>{while(dirty.size){const [key,value]=dirty.entries().next().value;const revision=items[key].revision;const r=await api('state',{uid:account.id,key,value,revision});items[key].revision=r.revision;if(dirty.get(key)===value)dirty.delete(key);problem='';status()}})();try{await running}catch(e){problem=e.message;if(e.status===401||e.status===409)blocked=true;status();throw e}finally{running=null}}
function exportData(){const data={};if(cloud){for(const [k,v]of Object.entries(items))data[k]=v.value}else{for(let i=0;i<localStorage.length;i++){const k=localStorage.key(i);if(keyOk(k))try{data[k]=JSON.parse(localStorage.getItem(k))}catch{}}}const url=URL.createObjectURL(new Blob([JSON.stringify({format:'netpro-lms-v1',data},null,2)],{type:'application/json'}));const a=document.createElement('a');a.href=url;a.download='NetPro-learning-backup.json';a.click();setTimeout(()=>URL.revokeObjectURL(url),1000)}
async function importData(file){if(!cloud||!account||!file||file.size>3*1024*1024)return;const obj=JSON.parse(await file.text());if(obj.format!=='netpro-lms-v1'||!obj.data||typeof obj.data!=='object')throw Error('Format cadangan tidak valid');if(!confirm('Impor hanya bagian yang belum tersedia pada akun ini? Data server yang sudah ada tidak ditimpa.'))return;for(const [k,v]of Object.entries(obj.data))if(keyOk(k)&&!Object.hasOwn(items,k))save(k,v);await flush();location.reload()}
const el=(tag,t)=>{const n=document.createElement(tag);if(t!==undefined)n.textContent=t;return n};
const button=(t,fn)=>{const n=el('button',t);n.type='button';n.className='button';n.onclick=fn;return n};
function mount(){const content=document.getElementById('content');if(!content||document.getElementById('lms-account-bar'))return;const bar=el('section');bar.id='lms-account-bar';bar.className='panel lms-account-bar';const info=el('p');info.id='lms-sync-status';bar.append(info);const link=el('a',cloud?'Messenger':'Masuk LMS terhubung');link.className='button button-primary';link.href=cloud?'/':origin+'/lms/';bar.append(link,button('Ekspor data belajar',exportData));if(cloud&&account){const f=el('input');f.type='file';f.accept='application/json,.json';f.hidden=true;f.onchange=()=>importData(f.files[0]).catch(e=>{problem=e.message;status()});bar.append(button('Impor data lama',()=>f.click()),f,button('Sinkronkan',()=>flush().catch(()=>{})),button('Bagikan materi',async()=>{try{await flush();location.href='/?share='+encodeURIComponent(location.pathname.replace(/^\/lms\//,''))}catch{}}),button('AI Tutor',async()=>{try{await flush();location.assign('/?ai=1&topic='+encodeURIComponent(location.pathname.split('/').filter(Boolean).at(-1)||''))}catch{}}));const announcements=el('a','Pengumuman & tugas');announcements.className='button';announcements.href='/?lms=1';bar.append(announcements)}content.prepend(bar);status();installTransfer(bar)}
const ready=(async()=>{if(cloud){try{const r=await api('state');account=r.user;items=r.items}catch(e){if(e.status===401){location.replace('/?next=lms&route='+encodeURIComponent(location.pathname.replace(/^\/lms\//,''))+( /^#sync=[0-9a-f-]{36}$/i.test(location.hash)?location.hash:''));return false}problem=e.message;blocked=true;const error=el('section');error.className='panel';error.append(el('h1','LMS tidak dapat terhubung'),el('p',problem),button('Coba lagi',()=>location.reload()));document.getElementById('content')?.append(error);return false}}return true})();

/* Transfer local learning state only after the learner starts and confirms the import. */
function installTransfer(bar){
 const publicOrigin='https://jxxzy.github.io';
 const validRoute=r=>/^(?:|pendahuluan\/|routing-statis\/|lab\/|studio\/|assessment\/|study\/|achievement\/|jurnal\/|ftp-chat\/|pertemuan-(?:0[1-9]|1[0-6])\/)$/.test(r);
 const message=(s)=>{const n=document.getElementById('lms-sync-status');if(n)n.textContent=s};
 if(!cloud){
  if(location.origin!==publicOrigin)return;
  const route=location.pathname.replace(/^\/netpro\.github\.io\/?/,'').replace(/^\//,'').replace(/index\.html$/,'');
  const target=validRoute(route)?route:'';
  const link=el('a','Buka halaman ini di LMS Azure');
  link.className='button';link.href=origin+'/lms/'+(['studio/','ftp-chat/'].includes(target)?'':target);bar.append(link);
  bar.append(button('Kirim progres lokal ke Azure',()=>{
   const data=Object.create(null);
   for(let i=0;i<localStorage.length;i++){const k=localStorage.key(i);if(keyOk(k))try{data[k]=JSON.parse(localStorage.getItem(k))}catch{}}
   if(!Object.keys(data).length){message('Belum ada progres lokal untuk dikirim.');return}
   if(new Blob([JSON.stringify(data)]).size>2*1024*1024){message('Data melebihi 2 MiB. Gunakan ekspor untuk menyimpan cadangan.');return}
   const nonce=crypto.randomUUID();
   let popup=null;
   const receive=e=>{
    if(e.origin!==origin||e.source!==popup||e.data?.nonce!==nonce)return;
    if(e.data.type==='netpro-lms-ready'){popup.postMessage({type:'netpro-lms-data',nonce,data},origin);message('Lanjutkan konfirmasi impor di jendela Azure.')}
    if(e.data.type==='netpro-lms-result'){message(e.data.ok?'Progres berhasil diimpor ke akun Azure.':'Impor belum selesai. Data lokal tetap tersimpan.');window.removeEventListener('message',receive);clearInterval(watch)}
   };
   window.addEventListener('message',receive);
   popup=window.open(origin+'/lms/#sync='+nonce,'_blank');
   if(!popup){window.removeEventListener('message',receive);message('Izinkan jendela baru untuk mengirim progres.');return}
   message('Menunggu login dan konfirmasi di Azure…');
   const watch=setInterval(()=>{if(popup.closed){clearInterval(watch);window.removeEventListener('message',receive);message('Jendela Azure ditutup. Periksa status impor di LMS Azure.')}},1000);
  }));
  return;
 }
 const nonce=new URLSearchParams(location.hash.slice(1)).get('sync');
 if(!account||!window.opener||!nonce||!/^[0-9a-f-]{36}$/i.test(nonce))return;
 const opener=window.opener;
 const send=(type,extra={})=>opener.postMessage({type,nonce,...extra},publicOrigin);
 const receive=e=>{
  if(e.origin!==publicOrigin||e.source!==opener||e.data?.nonce!==nonce||e.data.type!=='netpro-lms-data')return;
  const data=e.data.data;
  if(!data||typeof data!=='object'||Array.isArray(data)||new Blob([JSON.stringify(data)]).size>2*1024*1024)return;
  window.removeEventListener('message',receive);
  const entries=Object.entries(data).filter(([k])=>keyOk(k)&&!Object.hasOwn(items,k));
  const note=el('p','Impor '+entries.length+' bagian progres lokal ke akun @'+account.username+'? Bagian yang sudah ada di Azure dipertahankan.');
  const accept=button('Konfirmasi impor progres',async()=>{
   accept.disabled=true;
   try{
    for(const [k,v] of entries)save(k,v);
    await flush();send('netpro-lms-result',{ok:true});
    history.replaceState(null,'',location.pathname+location.search);
    note.textContent='Impor selesai. Muat ulang halaman untuk menampilkan progres terbaru.';
    accept.remove();cancel.remove();
   }catch(e){note.textContent='Impor belum selesai: '+e.message;send('netpro-lms-result',{ok:false});accept.disabled=false}
  });
  const cancel=button('Batal impor',()=>{send('netpro-lms-result',{ok:false});history.replaceState(null,'',location.pathname+location.search);note.remove();accept.remove();cancel.remove()});
  bar.append(note,accept,cancel);
 };
 window.addEventListener('message',receive);
 send('netpro-lms-ready');
}

window.NetProLMS={cloud,ready,read,save,flush,mount,account:()=>account,exportData};
if(cloud){window.addEventListener('beforeunload',e=>{if(dirty.size){e.preventDefault();e.returnValue=''}});document.addEventListener('click',e=>{const a=e.target.closest('a[href]');if(!a||e.defaultPrevented||e.ctrlKey||e.metaKey||e.shiftKey||a.target||a.download||!dirty.size)return;const url=new URL(a.href);if(url.href===location.href)return;e.preventDefault();e.stopImmediatePropagation();flush().then(()=>location.assign(url.href)).catch(()=>{})},true)}
})();
