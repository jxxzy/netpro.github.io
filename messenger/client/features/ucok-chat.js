let aiChatActive=false;
let aiHistory=[];
function aiKey(){return me?.id?'netpro:ucok-chat:'+me.id:null}
function loadAiHistory(){try{const raw=aiKey()&&localStorage.getItem(aiKey());aiHistory=raw?JSON.parse(raw):[];if(!Array.isArray(aiHistory))aiHistory=[]}catch{aiHistory=[]}}
function saveAiHistory(){try{const key=aiKey();if(key)localStorage.setItem(key,JSON.stringify(aiHistory.slice(-100)))}catch{}}
function closeUcokChat(keepFocus=false){aiChatActive=false;const node=$('ai-conversation');if(node)node.hidden=true;if(!keepFocus&&typeof renderContacts==='function')renderContacts()}
function openUcokChat(topic=''){
 if(!me)return;
 aiChatActive=true;
 if(typeof resetGroup==='function')resetGroup(false);
 peer=null;messages=[];signature='';dashboardEpoch++;
 $('workspace').classList.remove('dashboard-view');
 $('dashboard-panel').hidden=true;$('conversation').hidden=true;$('group-conversation').hidden=true;$('empty').hidden=true;$('ai-conversation').hidden=false;
 $('focus-chat').hidden=false;setFocus(true);setChatTab('private');
 loadAiHistory();renderUcokMessages();
 if(topic)$('ai-topic').value=topic;
 renderContacts();$('ai-text').focus();
}
function renderUcokMessages(){
 const dest=$('ai-messages');if(!dest)return;dest.replaceChildren();
 if(!aiHistory.length){const welcome=el('div',undefined,'ai-welcome');welcome.append(el('h3','Halo, aku Ucok'),el('p','Tanyakan materi Network Programming seperti kamu mengirim pesan ke teman. Aku bisa membantu menjelaskan konsep, latihan, dan materi LMS.'),el('small','Ucok memakai provider NVIDIA. Jangan kirim password, token, atau data rahasia.'));dest.append(welcome);return}
 for(const item of aiHistory){const own=item.role==='user',bubble=el('article',undefined,'bubble ai-bubble'+(own?' own':''));bubble.append(el('small',own?'Anda':'Ucok AI'));const body=el('pre',item.text||'');bubble.append(body);if(item.model&&!own)bubble.append(el('small','Model AI: '+item.model));for(const source of item.sources||[]){const link=el('a','Materi: '+source);link.className='ai-source';link.href='/lms/'+source;bubble.append(link)}dest.append(bubble)}
 dest.scrollTop=dest.scrollHeight;
}
$('ai-options-toggle').onclick=()=>{const node=$('ai-options'),hidden=!node.hidden;node.hidden=hidden;$('ai-options-toggle').setAttribute('aria-expanded',String(!hidden))};
$('ai-new-chat').onclick=()=>{if(!aiHistory.length){renderUcokMessages();return}if(confirm('Mulai chat Ucok baru? Riwayat di perangkat ini akan dihapus.')){aiHistory=[];saveAiHistory();renderUcokMessages()}};
$('ai-help').onclick=()=>{$('ai-text').value='Jelaskan konsep subnetting dengan contoh sederhana';$('ai-text').focus()};
$('ai-send-form').onsubmit=async e=>{
 e.preventDefault();const text=$('ai-text').value.trim();if(!text)return;
 if(!$('ai-consent').checked){$('ai-consent-note').textContent='Centang izin pemrosesan sebelum mengirim.';return}
 const topic=$('ai-topic').value;aiHistory.push({role:'user',text,created:Date.now()});saveAiHistory();$('ai-text').value='';renderUcokMessages();
 const send=$('ai-send');send.disabled=true;$('ai-status').textContent='Sedang mengetik…';$('ai-consent-note').textContent='';
 try{const r=await post('ai/chat',{prompt:text,topic,model:'auto',consent:true});aiHistory.push({role:'assistant',text:r.answer,model:r.model,sources:r.sources||[],created:Date.now()});saveAiHistory();renderUcokMessages()}
 catch(e){$('ai-consent-note').textContent=friendlyError(e,'Ucok sedang mengalami kendala. Coba lagi.')}
 finally{send.disabled=false;$('ai-status').textContent='Online · siap membantu'}
};
