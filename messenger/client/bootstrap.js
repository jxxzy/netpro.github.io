'use strict';

const bootstrapEpoch=authEpoch;
const bootstrapTimer=setTimeout(()=>{if(!me)$('connection').textContent='Belum masuk'},5000);

api('me').then(async x=>{
  clearTimeout(bootstrapTimer);
  if(authEpoch!==bootstrapEpoch)return;
  showWorkspace(x.user);
  if(new URLSearchParams(location.search).get('turn-diagnostics')==='1'){
    try{
      const result=await runTurnDiagnostics();
      console.table(result.results);
      notice('TURN '+result.provider+': '+result.results.filter(r=>r.ok).length+'/'+result.results.length+' alokasi berhasil · '+result.results.filter(r=>r.transfer?.ok).length+' transfer relay berhasil'+(result.error?' · '+result.error:''));
    }catch(e){
      notice(friendlyError(e,'Diagnostik TURN gagal. Coba lagi.'));
    }
  }
}).catch(()=>{
  clearTimeout(bootstrapTimer);
  if(authEpoch===bootstrapEpoch)showAuth();
});
