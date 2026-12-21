let aiChatActive=false;
let aiHistory=[];
let aiRetryPrompt='';
let aiBusy=false;
function aiKey(){return me?.id?'netpro:ucok-chat:'+me.id:null}
function normalizeAiHistory(list){
 const result=[];let previousUser='';
 for(const item of Array.isArray(list)?list:[]){
  if(!item||!['user','assistant'].includes(item.role))continue;
  const text=String(item.text??'');if(!text)continue;
  if(item.role==='user'&&text===previousUser)continue;
  result.push({...item,text});previousUser=item.role==='user'?text:'';
 }
 return result.slice(-100);
}
function loadAiHistory(){
 try{
  const raw=aiKey()&&localStorage.getItem(aiKey());aiHistory=normalizeAiHistory(raw?JSON.parse(raw):[]);
  saveAiHistory();
 }catch{aiHistory=[]}
}
function saveAiHistory(){try{const key=aiKey();if(key)localStorage.setItem(key,JSON.stringify(aiHistory.slice(-100)))}catch{}}
function closeUcokChat(keepFocus=false){aiChatActive=false;const node=$('ai-conversation');if(node)node.hidden=true;if(!keepFocus&&typeof renderContacts==='function')renderContacts()}
function openUcokChat(topic=''){
 if(!me)return Promise.resolve();
 aiChatActive=true;
 if(typeof resetGroup==='function')resetGroup(false);
 peer=null;messages=[];signature='';dashboardEpoch++;
 $('workspace').classList.remove('dashboard-view');
 $('dashboard-panel').hidden=true;$('conversation').hidden=true;$('group-conversation').hidden=true;$('empty').hidden=true;$('ai-conversation').hidden=false;
 $('focus-chat').hidden=false;setFocus(true);setChatTab('private');
 loadAiHistory();renderUcokMessages();
 if(topic)$('ai-topic').value=topic;
 renderContacts();$('ai-text').focus();
 return Promise.resolve();
}
function appendAiInline(parent,text){
 const value=String(text??'');
 const token=/(`[^\`]*`|\*\*[^*]+\*\*|\*[^*]+\*)/g;
 let last=0,match;
 while((match=token.exec(value))){
  if(match.index>last)parent.append(document.createTextNode(value.slice(last,match.index)));
  const raw=match[0], node=raw.startsWith('`')?el('code',raw.slice(1,-1)):raw.startsWith('**')?el('strong',raw.slice(2,-2)):el('em',raw.slice(1,-1));
  parent.append(node);last=match.index+raw.length;
 }
 if(last<value.length)parent.append(document.createTextNode(value.slice(last)));
}
function renderUcokAnswer(input){
 const root=el('div',undefined,'ai-answer');
 const text=String(input??'').replace(/\\n/g,'\n').replace(/\r\n?/g,'\n');
 const lines=text.split('\n');let code=null,buffer=[],list=null,listType=null;
 const flushParagraph=()=>{
  if(!buffer.length)return;
  const p=el('p');
  buffer.forEach((line,index)=>{if(index)p.append(document.createElement('br'));appendAiInline(p,line)});
  root.append(p);buffer=[];
 };
 const flushList=()=>{list=null;listType=null};
 for(const line of lines){
  if(/^\s*```/.test(line)){
   flushParagraph();flushList();
   if(code===null)code=[];else{const pre=el('pre'),node=el('code',code.join('\n'));pre.append(node);root.append(pre);code=null}
   continue;
  }
  if(code!==null){code.push(line);continue}
  const heading=line.match(/^\s*#{1,3}\s+(.+)$/);
  if(heading){flushParagraph();flushList();const h=el('h3');appendAiInline(h,heading[1].trim());root.append(h);continue}
  const ordered=line.match(/^\s*\d+[.)]\s+(.+)$/);
  const bullet=line.match(/^\s*[-*•]\s+(.+)$/);
  if(ordered||bullet){
   flushParagraph();const kind=ordered?'ol':'ul';
   if(!list||listType!==kind){flushList();list=el(kind);listType=kind;root.append(list)}
   const li=el('li');appendAiInline(li,(ordered||bullet)[1].trim());list.append(li);continue;
  }
  if(!line.trim()){flushParagraph();flushList();continue}
  buffer.push(line);
 }
 if(code!==null){const pre=el('pre'),node=el('code',code.join('\n'));pre.append(node);root.append(pre)}
 flushParagraph();
 if(!root.children.length)root.append(el('p','Belum ada isi jawaban.'));
 return root;
}
function renderUcokMessages(){
 const dest=$('ai-messages');if(!dest)return;dest.replaceChildren();
 if(!aiHistory.length){const welcome=el('div',undefined,'ai-welcome');welcome.append(el('h3','Halo, aku Ucok'),el('p','Tanyakan materi Network Programming seperti kamu mengirim pesan ke teman. Aku bisa membantu menjelaskan konsep, latihan, dan materi LMS.'),el('small','Ucok adalah asisten belajar NetPro. Jangan kirim password, token, atau data rahasia.'));dest.append(welcome);return}
 for(const item of aiHistory){
  const own=item.role==='user',bubble=el('article',undefined,'bubble ai-bubble'+(own?' own':''));
  bubble.append(el('small',own?'Anda':'Ucok AI'),renderUcokAnswer(item.text||''));
  for(const source of item.sources||[]){
   const safePath=String(source).split('/').filter(Boolean).map(part=>encodeURIComponent(part)).join('/');
   const link=el('a','Materi: '+String(source));link.className='ai-source';link.href='/lms/'+safePath;bubble.append(link);
  }
  dest.append(bubble);
 }
 dest.scrollTop=dest.scrollHeight;
}
$('ai-options-toggle').onclick=()=>{const node=$('ai-options'),hidden=!node.hidden;node.hidden=hidden;$('ai-options-toggle').setAttribute('aria-expanded',String(!hidden))};
$('ai-new-chat').onclick=()=>{if(!aiHistory.length){renderUcokMessages();return}if(confirm('Mulai chat Ucok baru? Riwayat di perangkat ini akan dihapus.')){aiHistory=[];saveAiHistory();renderUcokMessages()}};
$('ai-help').onclick=()=>{$('ai-text').value='Jelaskan konsep subnetting dengan contoh sederhana';$('ai-text').focus()};
function clearAiRetry(){aiRetryPrompt='';$('ai-consent-note').textContent='';$('ai-retry')?.remove()}
function showAiRetry(message,prompt){
 const note=$('ai-consent-note');note.textContent=message;aiRetryPrompt=prompt;
 $('ai-retry')?.remove();
 const retry=btn('Coba lagi',()=>{$('ai-text').value=aiRetryPrompt;$('ai-text').focus();clearAiRetry()});
 retry.id='ai-retry';retry.className='ai-retry';retry.setAttribute('aria-label','Coba kirim ulang pesan ke Ucok AI');note.after(retry);
}
$('ai-send-form').onsubmit=async e=>{
 e.preventDefault();const text=$('ai-text').value.trim();if(!text||aiBusy)return;
 const last=aiHistory[aiHistory.length-1];
 if(last?.role==='user'&&last.text===text&&Date.now()-(last.created||0)<5000){notice('Pesan yang sama baru saja dikirim.');return}
 clearAiRetry();aiBusy=true;
 const topic=$('ai-topic').value;aiHistory.push({role:'user',text,created:Date.now()});saveAiHistory();$('ai-text').value='';renderUcokMessages();
 const send=$('ai-send');send.disabled=true;$('ai-status').textContent='Sedang mengetik…';
 try{const r=await post('ai/chat',{prompt:text,topic,model:'auto',consent:true});aiHistory.push({role:'assistant',text:r.answer,sources:r.sources||[],created:Date.now()});saveAiHistory();renderUcokMessages()}
 catch(e){showAiRetry(friendlyError(e,'Ucok sedang mengalami kendala. Coba lagi.'),text)}
 finally{aiBusy=false;send.disabled=false;$('ai-status').textContent='Online · siap membantu'}
};
