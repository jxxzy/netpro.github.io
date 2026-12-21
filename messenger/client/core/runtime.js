'use strict';
const $=id=>document.getElementById(id);
const el=(tag,text,cls)=>{const x=document.createElement(tag);if(text!==undefined)x.textContent=text;if(cls)x.className=cls;return x};
const btn=(t,fn)=>{const b=el('button',t);b.type='button';b.onclick=fn;return b};
const emoji=['👍','❤️','😂','😮','😢','🙏','🔥','🎉','😀','😊','😍','😎','🤔','👋','✅','💯','🤣','😅','😁','😭','😤','😴','🥳','🤩','🫡','🤝','👀','💪','🙌','👏','✌️','🤞','👑','💙','💚','💜','🖤','✨','⭐','⚡','💥','🎵','🎧','🎮','💻','📱','📷','📞','🎬','📁','📌','📚','🌍','🌈','☀️','🌙','☕','🍔','🍕','🚀','🏍️','🚗','⚽','🏆'];
let dashboardEpoch=0,accountCursor=0,accountQuery='';
let contactSignature='',draftKey='',draftId='',olderCursor=null,olderMessages=[],selecting=false,selected=new Set(),lastTyping=0,recordedFile=null,recorder=null,recordStream=null,recordParts=[],ringTimer=null,ringContext=null,frontCamera=true;
let me=null,peer=null,contacts=[],messages=[],reply=null,register=false,polling=false,timer=null,signature='',notifySeen=new Map(),initialContacts=false,modalURL=null,call=null,pc=null,stream=null,signalCursor=0,pendingICE=[],callBusy=false,offered=false,callPoll=false,callEpoch=0;
let inboxFilter='all';
let authEpoch=0;
let noticeTimer=null;const notice=t=>{clearTimeout(noticeTimer);$('notice').textContent=t||'';if(t)noticeTimer=setTimeout(()=>{$('notice').textContent=''},7000)};
async function api(path,opts={}){
 const headers=new Headers(opts.headers||{});headers.set('X-NetPro','1');
 if(opts.body&&!(opts.body instanceof FormData))headers.set('Content-Type','application/json');
 const controller=new AbortController(),timeout=window.setTimeout(()=>controller.abort(),path==='ai/chat'?50000:30000);
 try{
  const r=await fetch('/api/'+path,{...opts,headers,credentials:'same-origin',cache:'no-store',signal:opts.signal||controller.signal});
  if(!r.ok){
   let payload=null,s='HTTP '+r.status;
   try{payload=await r.json();s=payload?.error||s}catch{}
   const e=Error(s);e.status=r.status;
   const retry=Number(payload?.retry_after||r.headers.get('Retry-After'));
   if(Number.isFinite(retry)&&retry>0)e.retryAfter=Math.min(retry,86400);
   throw e;
  }
  return r.json();
 }finally{window.clearTimeout(timeout)}
}
const post=(p,b)=>api(p,{method:'POST',body:JSON.stringify(b)});
function friendlyError(e,fallback='Terjadi kendala. Silakan coba lagi.'){const status=e?.status;if(status===401)return 'Sesi berakhir. Silakan masuk kembali.';if(status===403)return 'Aksi ini tidak diizinkan untuk role Anda.';if(status===404)return 'Data tidak ditemukan atau sudah dipindahkan.';if(status===409)return 'Permintaan bertabrakan. Muat ulang lalu coba lagi.';if(status===413)return 'File terlalu besar untuk dikirim.';if(status===429)return e?.message||'Terlalu banyak permintaan. Tunggu sebentar lalu coba lagi.';if(status>=500)return 'Server NetPro sedang sibuk. Coba lagi sebentar.';const raw=e?.name==='AbortError'||e?.message==='AbortError'?'AbortError':e?.message||'';if(raw==='Failed to fetch'||raw==='Load failed')return 'Koneksi NetPro terputus. Coba lagi setelah jaringan stabil.';if(raw==='AbortError'||raw==='TimeoutError')return 'Permintaan terlalu lama. Silakan coba lagi.';return fallback}
function report(e){notice(friendlyError(e))}
function setConnectionState(online,label){const node=$('connection'),retry=$('connection-retry');if(node){node.textContent=label;node.classList.toggle('offline',!online)}if(retry)retry.hidden=online||!me}
window.addEventListener('offline',()=>setConnectionState(false,'Offline · mencoba lagi otomatis'));
window.addEventListener('online',()=>{setConnectionState(true,me?'Terhubung':'Belum masuk');if(me&&typeof tick==='function')tick().catch(report)});
$('connection-retry').onclick=()=>{if(typeof tick==='function')tick().catch(report)}
function closeModal(){const node=$('modal');if(node?.open)node.close();if(modalURL){URL.revokeObjectURL(modalURL);modalURL=null}}
$('modal-close').onclick=closeModal;$('modal').addEventListener('close',()=>{if($('modal').open)return;if(modalURL){URL.revokeObjectURL(modalURL);modalURL=null}$('modal-body').replaceChildren()});
function modal(title,...children){closeModal();const node=$('modal');if(!node)return;$('modal-title').textContent=title;$('modal-body').replaceChildren(...children);node.setAttribute('aria-labelledby','modal-title');node.setAttribute('aria-describedby','modal-body');node.showModal()}
function field(label,value,max){const l=el('label',label),i=el('input');i.value=value||'';i.maxLength=max;l.append(i);return [l,i]}
let callTimer=null,groupPollBusy=false;
