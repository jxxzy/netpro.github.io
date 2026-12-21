// Authenticated, opt-in TURN allocation probe; no camera or microphone needed.
async function probeTurnAllocation(server,url){
 const active=new RTCPeerConnection({iceServers:[{...server,urls:[url]}],iceTransportPolicy:'relay'});
 let timer;
 try{
  const result=new Promise(resolve=>{
   let code=null;
   active.onicecandidateerror=e=>{code=e.errorCode};
   active.onicecandidate=e=>{if(e.candidate?.type==='relay')resolve({ok:true});else if(!e.candidate)resolve({ok:false,code})};
   timer=setTimeout(()=>resolve({ok:false,code,timeout:true}),12000);
  });
  active.createDataChannel('turn-probe');
  await active.setLocalDescription(await active.createOffer());
  return await result;
 }catch(e){return {ok:false,error:e.name}}
 finally{clearTimeout(timer);active.close()}
}
async function probeTurnTransfer(server,url){
 const config={iceServers:[{...server,urls:[url]}],iceTransportPolicy:'relay'};
 const a=new RTCPeerConnection(config),b=new RTCPeerConnection(config);
 let timer;
 const gather=async(peer)=>{
  if(peer.iceGatheringState==='complete')return;
  await new Promise(resolve=>{const done=()=>{if(peer.iceGatheringState==='complete'){peer.removeEventListener('icegatheringstatechange',done);resolve()}};peer.addEventListener('icegatheringstatechange',done);done()});
 };
 try{
  const work=async()=>{
   const channel=a.createDataChannel('relay-test'),nonce=String(Math.random());
   const echo=new Promise((resolve,reject)=>{
    b.ondatachannel=e=>{e.channel.onmessage=m=>e.channel.send(m.data)};
    channel.onopen=()=>channel.send(nonce);
    channel.onmessage=e=>resolve({ok:e.data===nonce});
    channel.onerror=()=>reject(Error('Data channel failed'));
   });
   echo.catch(()=>{});
   const pendingA=[],pendingB=[];
   a.onicecandidate=e=>{if(e.candidate){if(b.remoteDescription)b.addIceCandidate(e.candidate).catch(()=>{});else pendingA.push(e.candidate)}};
   b.onicecandidate=e=>{if(e.candidate){if(a.remoteDescription)a.addIceCandidate(e.candidate).catch(()=>{});else pendingB.push(e.candidate)}};
   await a.setLocalDescription(await a.createOffer());
   await b.setRemoteDescription(a.localDescription);
   for(const candidate of pendingA.splice(0))await b.addIceCandidate(candidate);
   await b.setLocalDescription(await b.createAnswer());
   await a.setRemoteDescription(b.localDescription);
   for(const candidate of pendingB.splice(0))await a.addIceCandidate(candidate);
   return await echo;
  };
  const result=await Promise.race([work(),new Promise(resolve=>{timer=setTimeout(()=>resolve({ok:false,timeout:true}),40000)})]);
  return {...result,iceA:a.iceConnectionState,iceB:b.iceConnectionState,connectionA:a.connectionState,connectionB:b.connectionState};
 }catch(e){return {ok:false,error:e.name}}
 finally{clearTimeout(timer);a.close();b.close()}
}
async function runTurnDiagnostics(progress=()=>{}){
 const cfg=await api('ice');
 if(!cfg.turn)return {provider:cfg.provider,error:[cfg.turn_error,cfg.turn_detail].filter(Boolean).join(' · '),results:[]};
 const targets=[];
 for(const server of cfg.iceServers){
  for(const url of (Array.isArray(server.urls)?server.urls:[server.urls])){
   if(/^turns?:/i.test(url))targets.push({server,url});
  }
 }
 const results=await Promise.all(targets.slice(0,12).map(async ({server,url})=>({protocol:url.startsWith('turns:')?'TLS':url.includes('transport=tcp')?'TCP':'UDP',endpoint:url,...await probeTurnAllocation(server,url)})));
 for(let i=0;i<results.length;i++){if(results[i].ok){results[i].transfer=await probeTurnTransfer(targets[i].server,targets[i].url);if(!results[i].transfer.ok&&results[i].protocol==='UDP'){results[i].transfer=await probeTurnTransfer(targets[i].server,targets[i].url);results[i].transfer.retried=true}}progress(i+1,results.length)}
 return {provider:cfg.provider,results};
}
