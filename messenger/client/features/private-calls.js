let lastHeartbeat=0;
let iceRecoveryAttempts=0,iceRecoveryAt=0,iceDisconnectedAt=0,iceConnectAt=0,iceProvider='stun';
function resetCall(){iceConnectAt=0;iceProvider='stun';iceRecoveryAttempts=0;iceRecoveryAt=0;iceDisconnectedAt=0;lastHeartbeat=0;stopRing();callEpoch++;if(pc){pc.onicecandidateerror=null;pc.onicecandidate=null;pc.ontrack=null;pc.onconnectionstatechange=null;pc.close();pc=null}if(typeof privateScreenStream!=='undefined'&&privateScreenStream){privateScreenStream.getTracks().forEach(t=>t.stop());privateScreenStream=null}if(stream){stream.getTracks().forEach(t=>t.stop());stream=null}if(typeof privateCameraTrack!=='undefined')privateCameraTrack=null;$('local-video').srcObject=null;$('remote-video').srcObject=null;if($('call-dialog').open)$('call-dialog').close();call=null;signalCursor=0;pendingICE=[];offered=false;callBusy=false}
function showCall(c,incoming){call=c;$('call-title').textContent=c.kind==='video'?'Video call':'Telepon';$('call-state').textContent=incoming?'Panggilan masuk dari '+(contacts.find(x=>x.id===c.caller)?.name||'pengguna '+c.caller):'Memanggil…';$('accept').hidden=!incoming;$('mute').hidden=true;$('camera').hidden=true;$('fullscreen').hidden=true;$('switch-camera').hidden=true;if(incoming)startRing();for(const v of [$('local-video'),$('remote-video')])v.classList.toggle('audio',c.kind==='audio');if(!$('call-dialog').open)$('call-dialog').showModal()}
async function getMedia(kind){if(!navigator.mediaDevices?.getUserMedia||!window.RTCPeerConnection)throw Error('Panggilan memerlukan browser HTTPS dengan kamera/mikrofon');return navigator.mediaDevices.getUserMedia({audio:true,video:kind==='video'})}
async function sendCallSignal(active,cid,type,payload){
 for(let attempt=0;attempt<3;attempt++){
  if(pc!==active||call?.id!==cid)return;
  try{return await post('signals/'+cid,{type,payload})}
  catch(e){if(attempt===2)throw e;await new Promise(resolve=>setTimeout(resolve,350*(attempt+1)))}
 }
}
async function setupPC(){if(pc)return;const generation=callEpoch,cid=call.id;const cfg=await api('ice');if(generation!==callEpoch||call?.id!==cid)throw Error('Panggilan berakhir');iceProvider=cfg.provider||'stun';pc=new RTCPeerConnection({iceServers:cfg.iceServers});const active=pc;stream.getTracks().forEach(t=>active.addTrack(t,stream));$('local-video').srcObject=stream;active.ontrack=e=>{if(active!==pc)return;$('remote-video').srcObject=e.streams[0]||new MediaStream([e.track]);$('remote-video').play().catch(()=>{})};active.onicecandidate=e=>{if(e.candidate&&call?.id===cid)sendCallSignal(active,cid,'candidate',e.candidate.toJSON()).catch(report)};active.onicecandidateerror=e=>{if(active===pc)console.warn('NetPro ICE gathering error',e.errorCode,e.errorText)};active.onconnectionstatechange=()=>{if(active!==pc)return;const state=active.connectionState;if(state==='connected'){iceRecoveryAttempts=0;iceDisconnectedAt=0;iceConnectAt=0;inspectCallTransport(active)}else if(state==='disconnected'||state==='failed'){iceDisconnectedAt=iceDisconnectedAt||Date.now()}$('call-state').textContent=state==='connected'?'Panggilan terhubung':state==='failed'?'Koneksi gagal; jaringan mungkin memerlukan TURN':'Koneksi: '+state};$('mute').hidden=false;$('camera').hidden=call.kind!=='video';$('fullscreen').hidden=call.kind!=='video';$('switch-camera').hidden=call.kind!=='video';stopRing();$('mute').textContent='Mute';$('camera').textContent='Matikan kamera';if(!cfg.turn)notice('TURN tidak tersedia: '+(cfg.turn_error||'STUN fallback')+'. Jaringan berbeda mungkin gagal terhubung.')}
async function startCall(kind){if(!peer||call||callBusy||meshCall||meshBusy)return;callBusy=true;const target=peer.id,generation=callEpoch;try{const media=await getMedia(kind);if(!me||generation!==callEpoch){media.getTracks().forEach(t=>t.stop());return}stream=media;const r=await post('calls',{peer:target,kind});showCall(r.call,false);await setupPC();const offer=await pc.createOffer();await pc.setLocalDescription(offer);await post('signals/'+call.id,{type:'offer',payload:pc.localDescription.toJSON()});offered=true}catch(e){report(e);if(call)await endCall();else resetCall()}finally{callBusy=false}}
$('audio-call').onclick=()=>startCall('audio');$('video-call').onclick=()=>startCall('video');
$('accept').onclick=async()=>{if(!call||callBusy)return;callBusy=true;const cid=call.id,generation=callEpoch;try{const media=await getMedia(call.kind);if(generation!==callEpoch||call?.id!==cid){media.getTracks().forEach(t=>t.stop());return}stream=media;await post('calls/'+cid,{action:'accept'});await setupPC();$('accept').hidden=true;$('call-state').textContent='Menyambungkan…'}catch(e){report(e);await endCall()}finally{callBusy=false}};
async function endCall(){const cid=call?.id;resetCall();if(cid)try{await post('calls/'+cid,{action:'end'})}catch(e){if(e.status!==409)report(e)}}
$('hangup').onclick=endCall;$('call-dialog').addEventListener('cancel',e=>{e.preventDefault();endCall()});
$('mute').onclick=()=>{const t=stream?.getAudioTracks()[0];if(t){t.enabled=!t.enabled;$('mute').textContent=t.enabled?'Mute':'Unmute'}};
$('camera').onclick=()=>{const t=stream?.getVideoTracks()[0];if(t){t.enabled=!t.enabled;$('camera').textContent=t.enabled?'Matikan kamera':'Aktifkan kamera'}};
let privateScreenStream=null,privateCameraTrack=null;
async function togglePrivateScreen(){
 if(!pc||call?.kind!=='video')return notice('Bagikan layar tersedia setelah video call terhubung');
 const sender=pc.getSenders().find(x=>x.track?.kind==='video');if(!sender)return;
 if(privateScreenStream){privateScreenStream.getTracks().forEach(t=>t.stop());privateScreenStream=null;if(privateCameraTrack){await sender.replaceTrack(privateCameraTrack);$('local-video').srcObject=stream;$('screen-share').textContent='Bagikan layar'}return}
 try{privateCameraTrack=stream?.getVideoTracks()[0]||null;privateScreenStream=await navigator.mediaDevices.getDisplayMedia({video:{cursor:'motion'},audio:false});const track=privateScreenStream.getVideoTracks()[0];await sender.replaceTrack(track);$('local-video').srcObject=new MediaStream([track]);$('screen-share').textContent='Hentikan berbagi layar';track.onended=()=>togglePrivateScreen().catch(report)}catch(error){privateScreenStream=null;if(error?.name!=='NotAllowedError')report(error)}
}
const callAnswerCache=new WeakMap();
function remoteIceMatches(active,candidate){
 const ufrag=candidate.usernameFragment;
 if(!active.remoteDescription)return false;
 if(!ufrag)return true;
 return active.remoteDescription.sdp.split(/\r?\n/).some(line=>line==='a=ice-ufrag:'+ufrag);
}
async function flushCallICE(active){
 const queued=pendingICE;pendingICE=[];
 for(const ice of queued){
  if(active!==pc)return;
  if(!remoteIceMatches(active,ice)){if(pendingICE.length<256)pendingICE.push(ice);continue}
  try{await active.addIceCandidate(ice)}catch(e){console.warn('NetPro ICE candidate rejected',e.name)}
 }
}
async function handleSignals(){
 if(!call||!pc)return;
 const cid=call.id,active=pc,r=await api('signals/'+cid+'?after='+signalCursor);
 for(const signal of r.signals){
  if(pc!==active||call?.id!==cid)return;
  if(signal.type==='candidate'){
   if(remoteIceMatches(active,signal.payload)){try{await active.addIceCandidate(signal.payload)}catch(e){console.warn('NetPro ICE candidate rejected',e.name)}}
   else if(pendingICE.length<256)pendingICE.push(signal.payload);
  }else if(signal.type==='offer'){
   let cached=callAnswerCache.get(active);
   if(!cached||cached.offer!==signal.payload.sdp){
    await active.setRemoteDescription(signal.payload);
    await flushCallICE(active);
    const answer=await active.createAnswer();await active.setLocalDescription(answer);
    cached={offer:signal.payload.sdp,answer:active.localDescription.toJSON()};callAnswerCache.set(active,cached);
   }
   await sendCallSignal(active,cid,'answer',cached.answer);
  }else if(signal.type==='answer'&&active.signalingState==='have-local-offer'){
   await active.setRemoteDescription(signal.payload);await flushCallICE(active);
  }
  if(pc!==active||call?.id!==cid)return;
  signalCursor=signal.id;
 }
}
// Report transport metadata only; never log IP addresses or credentials.
async function inspectCallTransport(active){
 try{const stats=await active.getStats();let pair;
 stats.forEach(x=>{if(x.type==='transport'&&x.selectedCandidatePairId)pair=stats.get(x.selectedCandidatePairId)});
 if(!pair)stats.forEach(x=>{if(x.type==='candidate-pair'&&x.nominated&&x.state==='succeeded')pair=x});
 if(pair&&active===pc){const local=stats.get(pair.localCandidateId),remote=stats.get(pair.remoteCandidateId);console.info('NetPro selected transport',{local:local?.candidateType,remote:remote?.candidateType,protocol:local?.protocol,relayProtocol:local?.relayProtocol});}
 }catch{}
}
const videoQualityState=new WeakMap();
async function adaptVideoQuality(active,loss,rtt){
 const state=videoQualityState.get(active)||{level:1,good:0,bad:0};
 const poor=loss>=5||(rtt!==null&&rtt>=450),good=loss<2&&rtt!==null&&rtt<200;
 state.bad=poor?state.bad+1:0;state.good=good?state.good+1:0;
 const next=state.bad>=2?Math.max(0,state.level-1):state.good>=3?Math.min(2,state.level+1):state.level;
 videoQualityState.set(active,state);
 if(next===state.level&&state.applied)return;
 const profiles=[{maxBitrate:250000,maxFramerate:15,scaleResolutionDownBy:2},{maxBitrate:700000,maxFramerate:24,scaleResolutionDownBy:1.5},{maxBitrate:1500000,maxFramerate:30,scaleResolutionDownBy:1}];
 let applied=false;
 for(const sender of active.getSenders()){
  if(sender.track?.kind!=='video')continue;
  try{const params=sender.getParameters();if(!params.encodings?.length)continue;
   Object.assign(params.encodings[0],profiles[next]);await sender.setParameters(params);applied=true;
  }catch(err){console.warn('NetPro adaptive video unsupported',err.name)}
 }
 if(applied){state.level=next;state.applied=true;state.good=0;state.bad=0}
}
const mediaSamples=new WeakMap();
async function sampleCallMedia(active,groupEntry=null){
 const valid=()=>groupEntry?[...meshPeers.values()].includes(groupEntry)&&groupEntry.pc===active:active===pc;
 try{
  const t=Date.now(),previous=mediaSamples.get(active);
  if(previous&&t-previous.at<10000)return;
  const stats=await active.getStats();if(!valid())return;
  let sent=0,received=0,lost=0,packets=0,rtt=null;
  stats.forEach(x=>{
   if(x.type==='outbound-rtp'&&!x.isRemote)sent+=x.bytesSent||0;
   if(x.type==='inbound-rtp'&&!x.isRemote){received+=x.bytesReceived||0;lost+=Math.max(0,x.packetsLost||0);packets+=x.packetsReceived||0}
   if(x.type==='candidate-pair'&&x.nominated&&x.state==='succeeded'&&Number.isFinite(x.currentRoundTripTime))rtt=Math.round(x.currentRoundTripTime*1000);
  });
  mediaSamples.set(active,{at:t,sent,received,lost,packets});
  if(previous&&active.connectionState==='connected'){
   const seconds=(t-previous.at)/1000,rx=Math.max(0,received-previous.received),tx=Math.max(0,sent-previous.sent),drop=Math.max(0,lost-previous.lost),ok=Math.max(0,packets-previous.packets);
   const loss=drop+ok?Math.round(1000*drop/(drop+ok))/10:0;
   await adaptVideoQuality(active,loss,rtt);
   if(!valid())return;
   console.info('NetPro media quality',{rxKbps:Math.round(rx*8/seconds/1000),txKbps:Math.round(tx*8/seconds/1000),lossPercent:loss,rttMs:rtt});
   if(groupEntry){groupEntry.quality={loss,rtt,rx};return;}
   $('call-state').textContent=rx===0?'Terhubung · belum menerima media': 'Panggilan terhubung'+(rtt===null?'':' · '+rtt+' ms')+(loss>=5?' · jaringan tidak stabil':'');
  }
 }catch{}
}
function recoveryIceServers(servers,attempt){
 if(attempt<1)return servers;
 // After several relay-only attempts, return the complete ICE set so a
 // restrictive or temporarily unavailable TURN path cannot strand the call.
 if(attempt>=4)return servers;
 if(attempt>=3){const tls=servers.map(s=>({...s,urls:(Array.isArray(s.urls)?s.urls:[s.urls]).filter(u=>typeof u==='string'&&/^turns:.*:443(?:\\?|$)/i.test(u))})).filter(s=>s.urls.length);if(tls.length&&attempt%2===1)return tls;}
 const reliable=servers.map(s=>({...s,urls:(Array.isArray(s.urls)?s.urls:[s.urls]).filter(u=>typeof u==='string'&&(u.startsWith('turns:')||(/^turn:/.test(u)&&/transport=tcp/i.test(u))))})).filter(s=>s.urls.length);
 return reliable.length?reliable:servers;
}
window.addEventListener('online',()=>{if(pc&&call){iceDisconnectedAt=Date.now()-5000;iceConnectAt=Date.now()-18000;recoverPrivateICE().catch(report)}if(meshCall){for(const e of meshPeers.values())if(e.pc.connectionState!=='connected')e.started=Date.now()-20000;recoverMesh().catch(report)}});
async function recoverPrivateICE(){
 if(!pc||!call||call.state!=='accepted'||call.caller!==me?.id)return;
 const active=pc,cid=call.id,t=Date.now();
 if(!['failed','disconnected','connecting','new'].includes(active.connectionState))return;
 if(['connecting','new'].includes(active.connectionState)&&(!iceConnectAt||t-iceConnectAt<10000))return;
 if(active.connectionState==='disconnected'&&t-iceDisconnectedAt<5000)return;
 if(active.signalingState!=='stable'||iceRecoveryAttempts>=5||t-iceRecoveryAt<12000)return;
 iceRecoveryAt=t;iceRecoveryAttempts++;
 try{
  const cfg=await api('ice');
  if(pc!==active||call?.id!==cid||active.signalingState!=='stable')return;
  iceProvider=cfg.provider||'stun';
  const policy=cfg.turn&&iceRecoveryAttempts<2?'relay':'all';
  const recoveryServers=policy==='relay'?recoveryIceServers(cfg.iceServers,iceRecoveryAttempts):cfg.iceServers;
  active.setConfiguration({...active.getConfiguration(),iceServers:recoveryServers,iceTransportPolicy:policy});
  const offer=await active.createOffer({iceRestart:true});
  if(pc!==active||call?.id!==cid)return;
  await active.setLocalDescription(offer);
  await post('signals/'+cid,{type:'offer',payload:active.localDescription.toJSON()});
  $('call-state').textContent=policy==='relay'?'Memulihkan koneksi relay…':'TURN tidak merespons; mencoba koneksi langsung/STUN…';
 }catch(e){if(pc===active&&active.signalingState==='have-local-offer')try{await active.setLocalDescription({type:'rollback'})}catch{};report(e)}
}
async function tickCalls(){if(callPoll||callBusy||!me||meshCall||meshBusy)return;callPoll=true;try{const r=await api('calls');if(!me)return;if(!call){const c=r.calls.find(c=>c.state==='ringing'&&c.callee===me.id);if(c){showCall(c,true);notify('Panggilan masuk',c.kind==='video'?'Video call':'Telepon')}}else{const c=r.calls.find(x=>x.id===call.id);if(!c||c.state==='ended'){resetCall();notice('Panggilan berakhir')}else{call=c;if(c.state==='accepted'&&pc&&Date.now()-lastHeartbeat>15000){await post('calls/'+c.id+'/heartbeat',{});lastHeartbeat=Date.now()}if(pc){await handleSignals();if(c.state==='accepted'&&pc?.connectionState==='connected')await sampleCallMedia(pc);if(c.state==='accepted'&&pc&&pc.connectionState!=='connected'){iceConnectAt=iceConnectAt||Date.now();await recoverPrivateICE();if(Date.now()-iceConnectAt>60000)$('call-state').textContent='Koneksi belum berhasil ('+iceProvider+'). Akhiri panggilan dan coba lagi.'}}}}}catch(e){report(e)}finally{callPoll=false}}
async function pollCallTransport(){if(!me)return;await tickCalls();if(!groupPollBusy){groupPollBusy=true;tickGroupCalls().catch(report).finally(()=>{groupPollBusy=false})}}
async function tick(){if(polling||!me)return;polling=true;try{await loadContacts();await loadMessages();await loadGroups();await loadGroupMessages();setConnectionState(true,'Terhubung')}catch(e){if(e?.status===401){showAuth();return}setConnectionState(false,'Koneksi terganggu');report(e)}finally{polling=false}}
document.addEventListener('visibilitychange',()=>{if(!document.hidden)tick()});

