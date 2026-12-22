let aiChatActive=false;
let aiHistory=[];
let aiRetryPrompt='',aiRetryBypass=false,aiRetryTimer=null,aiRetryUntil=0;
let aiBusy=false;
let aiMediaFile=null,aiMediaUrl='',aiRecorder=null,aiRecordStream=null,aiRecordParts=[];
let aiRecordToken=0,aiConfigured=true;
const AI_MEDIA_MAX_BYTES=8*1024*1024;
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
function setAiControls(){
 const blocked=!aiConfigured||aiBusy;
 const send=$('ai-send'),media=$('ai-media'),record=$('ai-record-audio');
 if(send)send.disabled=blocked;
 if(media)media.disabled=!aiConfigured||aiBusy;
 if(record)record.disabled=!aiConfigured||aiBusy;
}
async function refreshAiStatus(){
 const node=$('ai-status');if(!node||!me)return;
 node.textContent='Memeriksa koneksi AI…';
 try{
  const result=await api('ai/status');
  aiConfigured=!!result.configured;
  if(!aiConfigured)node.textContent='Belum dikonfigurasi';
  else if(result.probe?.state==='failed')node.textContent='Gangguan koneksi · coba lagi';
  else if(result.probe?.state!=='pass')node.textContent='Menyiapkan koneksi…';
  else node.textContent='Online · siap membantu';
 }catch{node.textContent='Status AI tidak tersedia';}
 setAiControls();
}
function closeUcokChat(keepFocus=false){aiChatActive=false;clearAiRetry();clearAiMedia();const node=$('ai-conversation');if(node)node.hidden=true;if(!keepFocus&&typeof renderContacts==='function')renderContacts()}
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
 renderContacts();$('ai-text').focus();refreshAiStatus().catch(()=>{});
 return Promise.resolve();
}
function aiMediaKind(file){
 const type=String(file?.type||'').toLowerCase(),name=String(file?.name||'').toLowerCase();
 if(type.startsWith('image/')||/\.(avif|bmp|gif|heic|jpeg|jpg|png|webp)$/.test(name))return 'image';
 if(type.startsWith('video/')||/\.(avi|m4v|mkv|mov|mp4|mpeg|webm)$/.test(name))return 'video';
 if(type.startsWith('audio/')||/\.(aac|flac|m4a|mp3|ogg|wav|webm)$/.test(name))return 'audio';
 return null;
}
function clearAiMedia(){
 if(aiMediaUrl){URL.revokeObjectURL(aiMediaUrl);aiMediaUrl=''}
 const recorder=aiRecorder;aiRecorder=null;aiRecordToken++;
 if(recorder&&recorder.state!=='inactive'){recorder.onstop=null;recorder.stop()}
 const stream=aiRecordStream;aiRecordStream=null;
 stream?.getTracks().forEach(track=>track.stop());aiRecordParts=[];
 aiMediaFile=null;
 const input=$('ai-media');if(input)input.value='';
 const preview=$('ai-media-preview');if(preview){preview.replaceChildren();preview.hidden=true}
 const name=$('ai-media-name');if(name)name.textContent='';
 const clear=$('ai-clear-media');if(clear)clear.hidden=true;
 const record=$('ai-record-audio');if(record)record.textContent='Rekam suara';
}
function setAiMedia(file){
 if(!file)return;
 const kind=aiMediaKind(file);
 if(!kind)return notice('Ucok hanya menerima foto, video, atau suara.');
 if(file.size>AI_MEDIA_MAX_BYTES)return notice('Media Ucok maksimal 8 MiB.');
 clearAiMedia();aiMediaFile=file;aiMediaUrl=URL.createObjectURL(file);
 const preview=$('ai-media-preview'),name=$('ai-media-name'),clear=$('ai-clear-media');
 if(name)name.textContent=(kind==='image'?'Foto: ':kind==='video'?'Video: ':'Suara: ')+file.name+' · '+fmtBytes(file.size);
 if(preview){
  const tag=kind==='image'?'img':kind==='video'?'video':'audio',node=el(tag);node.src=aiMediaUrl;
  if(tag==='img')node.alt='Pratinjau media untuk Ucok';else{node.controls=true;node.preload='metadata';node.playsInline=true}
  preview.append(node);preview.hidden=false;
 }
 if(clear)clear.hidden=false;
}
function fileDataUrl(file,mime=file.type||'application/octet-stream'){return new Promise((resolve,reject)=>{const reader=new FileReader();reader.onload=()=>resolve(String(reader.result).replace(/^data:[^;]+;/,'data:'+mime+';'));reader.onerror=()=>reject(Error('Media tidak dapat dibaca'));reader.readAsDataURL(file)})}
async function recordAiVoice(){
 if(aiRecorder){aiRecorder.stop();return}
 if(!navigator.mediaDevices?.getUserMedia||!window.MediaRecorder)return notice('Browser tidak mendukung rekam suara.');
 try{
  const token=++aiRecordToken,recordStream=await navigator.mediaDevices.getUserMedia({audio:true});
  aiRecordStream=recordStream;aiRecordParts=[];
  aiRecorder=new MediaRecorder(recordStream);const active=aiRecorder;
  active.ondataavailable=e=>{if(e.data.size)aiRecordParts.push(e.data)};
  active.onstop=()=>{const mime=active.mimeType?.split(';')[0]||'audio/webm';const file=new File(aiRecordParts,'ucok-voice-'+Date.now()+'.webm',{type:mime});recordStream.getTracks().forEach(track=>track.stop());if(aiRecorder===active)aiRecorder=null;if(aiRecordStream===recordStream)aiRecordStream=null;if(aiRecordToken===token)setAiMedia(file);$('ai-record-audio').textContent='Rekam suara'};
  active.start(250);$('ai-record-audio').textContent='Stop rekam';notice('Sedang merekam suara. Maksimal 60 detik.');
  setTimeout(()=>{if(aiRecorder===active&&active.state==='recording')active.stop()},60000);
 }catch(e){clearAiMedia();report(e)}
}
function normalizeAiMath(value){
 const subscript={0:'₀',1:'₁',2:'₂',3:'₃',4:'₄',5:'₅',6:'₆',7:'₇',8:'₈',9:'₉'};
 const toSubscript=text=>String(text).replace(/[0-9]/g,d=>subscript[d]||d);
 return String(value??'')
  .replace(/\\text\{([^{}]*)\}/g,'$1')
  .replace(/\\left|\\right/g,'')
  .replace(/\\(?:longrightarrow|rightarrow|to)/g,'→')
  .replace(/\\(?:cdot|times)/g,'·')
  .replace(/\\(?:,|;|!)/g,' ')
  .replace(/\\\\/g,' ')
  .replace(/_\{?([0-9]+)\}?/g,(_,sub)=>toSubscript(sub))
  .replace(/\\[a-zA-Z]+/g,'')
  .replace(/[{}]/g,'')
  .replace(/\s+/g,' ')
  .trim();
}
function normalizeAiInline(value){
 const source=String(value??'');let result='';
 for(let i=0;i<source.length;){
  const formatting=source.startsWith('\\left',i)||source.startsWith('\\right',i);
  if(formatting&&!/[A-Za-z]/.test(source[i+(source.startsWith('\\left',i)?5:6)]||'')){
   i+=source.startsWith('\\left',i)?5:6;continue;
  }
  if(source.startsWith('\\text{',i)){
   const start=i+6;let depth=1,j=start;
   for(;j<source.length&&depth;j++){
    if(source[j]==='\\'){j++;continue}
    if(source[j]==='{')depth++;else if(source[j]==='}')depth--;
   }
   if(depth===0){result+=source.slice(start,j-1);i=j;continue}
  }
  result+=source[i++];
 }
 return result;
}
function appendAiMath(parent,value){const box=el('div',undefined,'ai-math');appendAiInline(box,normalizeAiMath(value));parent.append(box)}
function appendAiInline(parent,text){
 const value=String(text??'');
 const token=/(\x60[^\x60]*\x60|\*\*[^*]+\*\*|\*[^*]+\*)/g;
 let last=0,match;
 while((match=token.exec(value))){
  if(match.index>last)parent.append(document.createTextNode(normalizeAiInline(value.slice(last,match.index))));
  const raw=match[0], node=raw.startsWith('`')?el('code',raw.slice(1,-1)):raw.startsWith('**')?el('strong',normalizeAiInline(raw.slice(2,-2))):el('em',normalizeAiInline(raw.slice(1,-1)));
  parent.append(node);last=match.index+raw.length;
 }
 if(last<value.length)parent.append(document.createTextNode(normalizeAiInline(value.slice(last))));
}
function renderUcokAnswer(input){
 const root=el('div',undefined,'ai-answer');
 const text=String(input??'').replace(/\\n/g,'\n').replace(/\r\n?/g,'\n');
 const lines=text.split('\n');let code=null,math=null,buffer=[],list=null,listType=null;
 const flushParagraph=()=>{
  if(!buffer.length)return;
  const p=el('p');
  buffer.forEach((line,index)=>{if(index)p.append(document.createElement('br'));appendAiInline(p,line)});
  root.append(p);buffer=[];
 };
 const flushList=()=>{list=null;listType=null};
 for(const line of lines){
  const oneLineMath=line.match(/^\s*\\\[(.*?)\\\]\s*$/)||line.match(/^\s*\$\$(.*?)\$\$\s*$/);
  if(oneLineMath){flushParagraph();flushList();appendAiMath(root,oneLineMath[1]);continue}
  if(math!==null){
   if(/^\s*\\\]\s*$/.test(line)||/^\s*\$\$\s*$/.test(line)){appendAiMath(root,math.join(' '));math=null}
   else math.push(line);
   continue;
  }
  if(/^\s*\\\[\s*$/.test(line)||/^\s*\$\$\s*$/.test(line)){flushParagraph();flushList();math=[];continue}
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
 if(math!==null)appendAiMath(root,math.join(' '));
 flushParagraph();
 if(!root.children.length)root.append(el('p','Belum ada isi jawaban.'));
 return root;
}
function renderUcokMessages(){
 const dest=$('ai-messages');if(!dest)return;dest.replaceChildren();
 if(!aiHistory.length){const welcome=el('div',undefined,'ai-welcome');welcome.append(el('h3','Halo, aku Ucok'),el('p','Tanyakan materi Network Programming seperti kamu mengirim pesan ke teman. Aku bisa membantu menjelaskan konsep, latihan, dan materi LMS.'),el('small','Ucok adalah asisten AI umum untuk semua role dan topik. Materi NetPro hanya fokus opsional. Jangan kirim password, token, atau data rahasia.'));dest.append(welcome);return}
 for(const item of aiHistory){
  const own=item.role==='user',bubble=el('article',undefined,'bubble ai-bubble'+(own?' own':''));
  bubble.append(el('small',own?'Anda':'Ucok AI'));
  if(item.media){const kind=item.media.kind==='image'?'Foto':item.media.kind==='video'?'Video':'Suara';bubble.append(el('div',kind+' terlampir'+(item.media.name?' · '+item.media.name:' '),'ai-media-chip'))}
  bubble.append(renderUcokAnswer(item.text||''));
  if(item.failed)bubble.append(el('small','Belum terkirim · tekan Coba lagi untuk mengulang','ai-failed'));
  for(const source of item.sources||[]){
   const safePath=String(source).split('/').filter(Boolean).map(part=>encodeURIComponent(part)).join('/');
   const link=el('a','Materi: '+String(source));link.className='ai-source';link.href='/lms/'+safePath;bubble.append(link);
  }
  dest.append(bubble);
 }
 dest.scrollTop=dest.scrollHeight;
}
function ensureAiControls(){
 const topic=$('ai-topic');
 if(topic){
  const options=[['','Semua materi'],['routing-statis','Routing statis'],['pertemuan-01','Pertemuan 01 · Pendahuluan'],...Array.from({length:15},(_,i)=>{
   const n=String(i+2).padStart(2,'0');return ['pertemuan-'+n,'Pertemuan '+n+(n==='07'?' · FTP Chat':'')];
  })];
  const current=topic.value;topic.replaceChildren(...options.map(([value,label])=>{const option=el('option',label);option.value=value;return option}));topic.value=options.some(([value])=>value===current)?current:'';
 }
}
ensureAiControls();
$('ai-options-toggle').onclick=()=>{const node=$('ai-options'),hidden=!node.hidden;node.hidden=hidden;$('ai-options-toggle').setAttribute('aria-expanded',String(!hidden))};
$('ai-new-chat').onclick=()=>{if(!aiHistory.length){renderUcokMessages();return}if(confirm('Mulai chat Ucok baru? Riwayat di perangkat ini akan dihapus.')){aiHistory=[];saveAiHistory();renderUcokMessages()}};
$('ai-help').onclick=()=>{$('ai-text').value='Jelaskan konsep subnetting dengan contoh sederhana';$('ai-text').focus()};
function clearAiRetry(){aiRetryPrompt='';aiRetryBypass=false;aiRetryUntil=0;if(aiRetryTimer){clearInterval(aiRetryTimer);aiRetryTimer=null}const note=$('ai-consent-note');if(note)note.textContent='';$('ai-retry')?.remove()}
function showAiRetry(message,prompt,cooldown=0){
 const note=$('ai-consent-note');if(!note)return;
 aiRetryPrompt=prompt;aiRetryUntil=Date.now()+cooldown*1000;note.textContent=message;
 $('ai-retry')?.remove();
 const retry=btn('Coba lagi',()=>{
  if(Date.now()<aiRetryUntil){notice('Tunggu sebentar sebelum mencoba lagi.');return}
  aiRetryBypass=true;$('ai-text').value=aiRetryPrompt;$('ai-text').focus();clearAiRetry();aiRetryBypass=true;
 });
 retry.id='ai-retry';retry.className='ai-retry';retry.setAttribute('aria-label','Coba kirim ulang pesan ke Ucok AI');note.after(retry);
 if(cooldown>0){
  retry.disabled=true;let remaining=cooldown;
  retry.textContent='Coba lagi ('+remaining+' dtk)';
  aiRetryTimer=setInterval(()=>{remaining=Math.max(0,Math.ceil((aiRetryUntil-Date.now())/1000));retry.textContent=remaining?'Coba lagi ('+remaining+' dtk)':'Coba lagi';if(!remaining){retry.disabled=false;clearInterval(aiRetryTimer);aiRetryTimer=null}},250);
 }
}
$('ai-send-form').onsubmit=async e=>{
 e.preventDefault();const text=$('ai-text').value.trim();if((!text&&!aiMediaFile)||aiBusy)return;
 const last=aiHistory[aiHistory.length-1],retrying=aiRetryBypass;aiRetryBypass=false;
 if(last?.role==='user'&&last.text===text&&!last.failed&&!aiMediaFile&&!retrying&&Date.now()-(last.created||0)<5000){notice('Pesan yang sama baru saja dikirim.');return}
 if(retrying&&last?.role==='user'&&last.failed)aiHistory.pop();
 clearAiRetry();aiBusy=true;
 const topic=$('ai-topic').value,mediaFile=aiMediaFile;let mediaPayload=null;
 setAiControls();$('ai-status').textContent=mediaFile?'Menyiapkan media…':'Sedang mengetik…';
 try{
  if(mediaFile){const kind=aiMediaKind(mediaFile),mime=mediaFile.type||({image:'image/jpeg',audio:'audio/mpeg',video:'video/mp4'}[kind]||'application/octet-stream');mediaPayload={kind,mime,data:await fileDataUrl(mediaFile,mime)}}
  aiHistory.push({role:'user',text:text||'Jelaskan media ini.',media:mediaPayload?{kind:mediaPayload.kind,name:mediaFile.name,mime:mediaFile.type}:undefined,created:Date.now(),failed:false});
  saveAiHistory();$('ai-text').value='';renderUcokMessages();$('ai-status').textContent='Sedang mengetik…';
  const r=await post('ai/chat',{prompt:text,topic,model:'auto',consent:true,media:mediaPayload});
  aiHistory.push({role:'assistant',text:r.answer,sources:r.sources||[],created:Date.now()});saveAiHistory();renderUcokMessages();clearAiMedia();if($('ai-consent'))$('ai-consent').checked=false;
 }catch(e){const failed=aiHistory.at(-1);if(failed?.role==='user')failed.failed=true;saveAiHistory();renderUcokMessages();const cooldown=e?.status===429?Math.max(5,Math.min(Number(e.retryAfter)||8,60)):0;const message=e?.status===429?(e.message||'Terlalu banyak permintaan. Tunggu sebentar lalu coba lagi.'):friendlyError(e,'Ucok sedang mengalami kendala. Coba lagi.');showAiRetry(cooldown?message:message,text||'Jelaskan media ini.',cooldown)}
 finally{aiBusy=false;setAiControls();refreshAiStatus().catch(()=>{})}
};
$('ai-media').onchange=e=>{const file=e.target.files?.[0];if(file)setAiMedia(file)};
$('ai-record-audio').onclick=()=>recordAiVoice();
$('ai-clear-media').onclick=()=>clearAiMedia();
