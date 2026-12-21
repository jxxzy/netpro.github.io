let liveLocation=null;
function locationRequestId(){return Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('')}
function locationContext(){
  if(peer?.id)return {kind:'private',peer:Number(peer.id),label:peer.name||peer.username||'kontak'};
  if(group?.id)return {kind:'group',gid:Number(group.id),label:group.name||'grup'};
  return null;
}
function locationPosition(){
  return new Promise((resolve,reject)=>{
    if(!navigator.geolocation)return reject(Error('Perangkat atau browser tidak mendukung lokasi'));
    navigator.geolocation.getCurrentPosition(resolve,reject,{enableHighAccuracy:true,timeout:15000,maximumAge:10000});
  });
}
function locationPayload(position,type='point',extra={}){
  return {type,lat:Number(position.coords.latitude.toFixed(7)),lon:Number(position.coords.longitude.toFixed(7)),accuracy:Number((position.coords.accuracy||0).toFixed(1)),...extra};
}
async function sendLocationPayload(payload,target,quiet=false){
  if(!target)throw Error('Buka chat pribadi atau grup terlebih dahulu');
  const request_id=locationRequestId();
  if(target.kind==='private'){await post('messages',{peer:target.peer,location:payload,request_id});if(peer?.id===target.peer)await loadMessages()}
  else {await post('groups/'+target.gid+'/messages',{location:payload,request_id});if(group?.id===target.gid){groupSig='';await loadGroupMessages()}}
  if(!quiet)notice(payload.type==='point'?'Lokasi berhasil dibagikan':'Lokasi live diperbarui');
}
async function shareCurrentLocation(){
  const target=locationContext();if(!target)return notice('Pilih chat pribadi atau grup terlebih dahulu');
  try{const p=await locationPosition();await sendLocationPayload(locationPayload(p,'point'),target);notice('Lokasi saat ini berhasil dibagikan')}catch(e){report(e)}
}
function syncLocationControls(){
  const active=!!liveLocation;
  for(const id of ['stop-live-location','group-stop-live-location'])if($(id))$(id).hidden=!active;
  for(const id of ['start-live-location','group-start-live-location'])if($(id))$(id).disabled=active;
}
async function beginLiveLocation(target,minutes){
  if(liveLocation)return notice('Lokasi live masih aktif');
  try{
    const p=await locationPosition(),started=Math.floor(Date.now()/1000),expires=started+minutes*60;
    const live_id=locationRequestId();
    const first=locationPayload(p,'live',{live_id,started_at:started,expires_at:expires});
    await sendLocationPayload(first,target,true);
    const watchId=navigator.geolocation.watchPosition(async next=>{
      if(!liveLocation||Date.now()/1000>=liveLocation.expires){stopLiveLocation(true);return}
      if(liveLocation.sending)return;
      liveLocation.sending=true;
      try{await sendLocationPayload(locationPayload(next,'live_update',{live_id,started_at:started,expires_at:expires}),target,true)}catch(e){notice('Pembaruan lokasi live gagal. Coba lagi saat jaringan stabil')}finally{if(liveLocation)liveLocation.sending=false}
    },()=>notice('Pembaruan lokasi live terhenti karena izin atau sinyal lokasi'),{enableHighAccuracy:true,timeout:20000,maximumAge:5000});
    liveLocation={target,live_id,watchId,expires,sending:false};
    syncLocationControls();notice('Lokasi live aktif selama '+minutes+' menit');
    setTimeout(()=>{if(liveLocation?.live_id===live_id)stopLiveLocation(true)},minutes*60*1000+1000);
  }catch(e){report(e)}
}
function openLiveLocationChooser(){
  const target=locationContext();if(!target)return notice('Pilih chat pribadi atau grup terlebih dahulu');
  modal('Bagikan lokasi live',el('p','Lokasi hanya dibagikan setelah Anda memilih durasi. Browser akan meminta izin lokasi dan pembaruan berhenti saat durasi habis atau Anda menekan Hentikan live.'),...([15,30,60].map(minutes=>btn(minutes+' menit',()=>{closeModal();beginLiveLocation(target,minutes)}))));
}
async function stopLiveLocation(silent=false){
  if(!liveLocation)return;
  const current=liveLocation;liveLocation=null;
  try{if(navigator.geolocation&&current.watchId!=null)navigator.geolocation.clearWatch(current.watchId);await sendLocationPayload({type:'live_stop',live_id:current.live_id},current.target,true)}catch(e){if(!silent)report(e)}
  syncLocationControls();if(!silent)notice('Lokasi live dihentikan');
}
function renderLocationMessage(target,message){
  const loc=message.location;
  if(!loc)return target.append(el('p','Lokasi dibagikan, tetapi detailnya tidak tersedia'));
  const title=loc.type==='point'?'Lokasi saat ini':loc.type==='live_stop'?'Lokasi live dihentikan':'Lokasi live';
  target.append(el('p',title));
  if(loc.type!=='live_stop'){
    const accuracy=loc.accuracy!=null?' · akurasi ±'+Math.round(loc.accuracy)+' m':'';
    target.append(el('small',Number(loc.lat).toFixed(5)+', '+Number(loc.lon).toFixed(5)+accuracy));
    const link=el('a','Buka peta');link.href='https://www.openstreetmap.org/?mlat='+encodeURIComponent(loc.lat)+'&mlon='+encodeURIComponent(loc.lon)+'#map=16/'+encodeURIComponent(loc.lat)+'/'+encodeURIComponent(loc.lon);link.target='_blank';link.rel='noopener noreferrer';target.append(link);
  }
  if(loc.expires_at)target.append(el('small','Berlaku sampai '+new Date(loc.expires_at*1000).toLocaleTimeString('id-ID',{hour:'2-digit',minute:'2-digit'})));
}
$('share-location').onclick=shareCurrentLocation;
$('start-live-location').onclick=openLiveLocationChooser;
$('stop-live-location').onclick=()=>stopLiveLocation(false);
$('group-share-location').onclick=shareCurrentLocation;
$('group-start-live-location').onclick=openLiveLocationChooser;
$('group-stop-live-location').onclick=()=>stopLiveLocation(false);
syncLocationControls();
