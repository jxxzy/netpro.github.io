// Authenticated, opt-in TURN allocation probe; no camera or microphone needed.
function safeTurnEndpoint(value){
  try{
    const u=new URL(value);
    return u.protocol+"//"+u.hostname+(u.port?":"+u.port:"");
  }catch{return String(value||"").split("?")[0]}
}
async function probeTurnAllocation(server,url){
 let active,timer,code=null,settled=false,candidateErrors=[];
 try{
  active=new RTCPeerConnection({iceServers:[{...server,urls:[url]}],iceTransportPolicy:"relay"});
  const result=new Promise(resolve=>{
   const finish=value=>{if(settled)return;settled=true;resolve(value)};
   active.onicecandidateerror=e=>{
    code=e.errorCode??code;
    candidateErrors.push({code:e.errorCode??null,endpoint:safeTurnEndpoint(e.url||url)});
   };
   active.onicecandidate=e=>{
    if(e.candidate?.type==="relay")finish({ok:true,errorCode:code,candidateErrors});
   };
   active.addEventListener("icegatheringstatechange",()=>{
    if(active.iceGatheringState==="complete")finish({ok:false,errorCode:code,candidateErrors});
   });
   timer=setTimeout(()=>finish({ok:false,errorCode:code,candidateErrors,timeout:true}),15000);
  });
  active.createDataChannel("turn-probe");
  await active.setLocalDescription(await active.createOffer());
  return await result;
 }catch(e){
  return {ok:false,errorCode:code,candidateErrors,error:e.name,message:e.message};
 }finally{
  clearTimeout(timer);
  active?.close();
 }
}
async function waitGather(peer,timeoutMs=10000){
 if(peer.iceGatheringState==="complete")return true;
 return await Promise.race([
  new Promise(resolve=>{
   const done=()=>{
    if(peer.iceGatheringState==="complete"){
     peer.removeEventListener("icegatheringstatechange",done);
     resolve(true);
    }
   };
   peer.addEventListener("icegatheringstatechange",done);
   done();
  }),
  new Promise(resolve=>setTimeout(()=>resolve(false),timeoutMs))
 ]);
}
async function probeTurnTransfer(server,url){
 const config={iceServers:[{...server,urls:[url]}],iceTransportPolicy:"relay"};
 let a,b,timer;
 try{
  a=new RTCPeerConnection(config);
  b=new RTCPeerConnection(config);
  const channel=a.createDataChannel("relay-test"),nonce=crypto.randomUUID();
  const echo=new Promise((resolve,reject)=>{
   b.ondatachannel=e=>{e.channel.onmessage=m=>e.channel.send(m.data)};
   channel.onopen=()=>channel.send(nonce);
   channel.onmessage=e=>resolve({ok:e.data===nonce});
   channel.onerror=()=>reject(Error("Data channel failed"));
  });
  await a.setLocalDescription(await a.createOffer());
  if(!await waitGather(a))return {ok:false,timeout:true,stage:"gather-a"};
  await b.setRemoteDescription(a.localDescription);
  await b.setLocalDescription(await b.createAnswer());
  if(!await waitGather(b))return {ok:false,timeout:true,stage:"gather-b"};
  await a.setRemoteDescription(b.localDescription);
  const result=await Promise.race([
   echo,
   new Promise(resolve=>{timer=setTimeout(()=>resolve({ok:false,timeout:true,stage:"data-channel"}),20000)})
  ]);
  return {...result,iceA:a.iceConnectionState,iceB:b.iceConnectionState,connectionA:a.connectionState,connectionB:b.connectionState};
 }catch(e){
  return {ok:false,error:e.name,message:e.message};
 }finally{
  clearTimeout(timer);
  a?.close();
  b?.close();
 }
}
async function runTurnDiagnostics(progress=()=>{}){
 const cfg=await api("ice");
 if(!cfg.turn)return {provider:cfg.provider,error:[cfg.turn_error,cfg.turn_detail].filter(Boolean).join(" · "),results:[]};
 const targets=[];
 for(const server of cfg.iceServers){
  for(const url of (Array.isArray(server.urls)?server.urls:[server.urls])){
   if(/^turns?:/i.test(url))targets.push({server,url});
  }
 }
 const results=await Promise.all(targets.slice(0,12).map(async({server,url})=>{
  const allocation=await probeTurnAllocation(server,url);
  return {
   protocol:url.startsWith("turns:")?"TLS":url.includes("transport=tcp")?"TCP":"UDP",
   endpoint:safeTurnEndpoint(url),
   ...allocation
  };
 }));
 for(let i=0;i<results.length;i++){
  const target=targets[i];
  if(results[i].ok){
   results[i].transfer=await probeTurnTransfer(target.server,target.url);
   if(!results[i].transfer.ok&&results[i].protocol==="UDP"){
    results[i].transfer=await probeTurnTransfer(target.server,target.url);
    results[i].transfer.retried=true;
   }
  }else results[i].transfer={ok:false,skipped:true,reason:"allocation_failed"};
  progress(i+1,results.length);
 }
 return {provider:cfg.provider,results};
}
