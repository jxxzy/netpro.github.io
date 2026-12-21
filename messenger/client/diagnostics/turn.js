// Authenticated, opt-in TURN allocation probe; no camera or microphone needed.
async function probeTurnAllocation(server,url){
 const active=new RTCPeerConnection({iceServers:[{...server,urls:[url]}],iceTransportPolicy:'relay'});
 let timer,code=null,settled=false;
 try{
  const result=new Promise(resolve=>{
   const finish=value=>{if(settled)return;settled=true;resolve(value)};
   active.onicecandidateerror=e=>{code=e.errorCode};
   active.onicecandidate=e=>{if(e.candidate?.type==='relay')finish({ok:true});};
   active.addEventListener('icegatheringstatechange',()=>{if(active.iceGatheringState==='complete')finish({ok:false,code})});
   timer=setTimeout(()=>finish({ok:false,code,timeout:true}),15000);
  });
  active.createDataChannel('turn-probe');
  await active.setLocalDescription(await active.createOffer());
  return await result;
 }catch(e){return {ok:false,error:e.name,message:e.message}}
 finally{clearTimeout(timer);active.close()}
}
async function probeTurnTransfer(server,url){
 const config={iceServers:[{...server,urls:[url]}],iceTransportPolicy:'relay'};
 const a=new RTCPeerConnection(config),b=new RTCPeerConnection(config);
 let timer;
 const waitGather=peer=>peer.iceGatheringState==='complete'?Promise.resolve():new Promise(resolve=>{
  const done=()=>{if(peer.iceGatheringState==='complete'){peer.removeEventListener('icegatheringstatechange',done);resolve()}};
  peer.addEventListener('icegatheringstatechange',done);done();
 });
 try{
  const channel=a.createDataChannel('relay-test'),nonce=crypto.randomUUID();
  const echo=new Promise((resolve,reject)=>{
   b.ondatachannel=e=>{e.channel.onmessage=m=>e.channel.send(m.data)};
   channel.onopen=()=>channel.send(nonce);
   channel.onmessage=e=>resolve({ok:e.data===nonce});
   channel.onerror=()=>reject(Error('Data channel failed'));
  });
  await a.setLocalDescription(await a.createOffer());
  await waitGather(a);
  await b.setRemoteDescription(a.localDescription);
  await b.setLocalDescription(await b.createAnswer());
  await waitGather(b);
  await a.setRemoteDescription(b.localDescription);
  const result=await Promise.race([echo,new Promise(resolve=>{timer=setTimeout(()=>resolve({ok:false,timeout:true}),20000)})]);
  return {...result,iceA:a.iceConnectionState,iceB:b.iceConnectionState,connectionA:a.connectionState,connectionB:b.connectionState};
 }catch(e){return {ok:false,error:e.name,message:e.message}}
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
