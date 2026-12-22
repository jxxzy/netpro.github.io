/* Advanced Messenger controls.  Kept in one small layer so the existing chat
   screens remain usable while new security/collaboration controls are added. */
'use strict';

const advButton=(label,handler,id)=>{const b=btn(label,handler);if(id)b.id=id;return b};
const advValue=(label,value,options)=>{const wrap=el('label',label),select=el('select');select.dataset.advField=label;for(const [key,text] of options){const option=el('option',text);option.value=key;option.selected=key===value;select.append(option)}wrap.append(select);return [wrap,select]};
function advCard(title,description){const section=el('section',undefined,'advanced-card');section.append(el('h3',title),el('p',description||''));return section}
async function advJson(path,options){return api(path,options)}
function advError(error){report(error);return null}

async function refreshDevices(container){
 try{const r=await advJson('devices');const list=el('div','', 'advanced-list');for(const device of r.devices){const row=el('div',undefined,'dash-row');const label=(device.device_name||'Perangkat')+(device.current?' · Perangkat ini':'');row.append(el('b',label),el('small',(device.last_seen?new Date(device.last_seen*1000).toLocaleString('id-ID'):'Belum aktif')));if(!device.current)row.append(advButton('Cabut akses',async()=>{try{await post('devices/'+encodeURIComponent(device.device_id)+'/revoke',{});await refreshDevices(container);notice('Akses perangkat dicabut')}catch(e){advError(e)}}));list.append(row)}container.replaceChildren(list,advButton('Cabut semua perangkat lain',async()=>{try{await post('devices/revoke-all',{});await refreshDevices(container);notice('Semua perangkat lain sudah dikeluarkan')}catch(e){advError(e)}}))}catch(e){advError(e)}
}
async function mountAdvancedSettings(){
 const dest=$('dashboard-content');if(!dest||dest.querySelector('.advanced-security-block'))return;
 const block=el('div',undefined,'advanced-security-block');
 const devices=advCard('Perangkat tertaut','Kelola sesi browser/HP yang sedang masuk. Cabut akses jika perangkat hilang.');const deviceList=el('div');devices.append(deviceList);block.append(devices);refreshDevices(deviceList);
 const security=advCard('Keamanan akun','Aktifkan autentikator TOTP. Secret hanya ditampilkan saat setup dan tidak disimpan di browser.');const securityStatus=el('p','Memuat status 2FA…');const securityActions=el('div',undefined,'actions');const setup=advButton('Siapkan 2FA',async()=>{try{const r=await post('security/2fa/setup',{});prompt('Simpan secret ini di aplikasi Authenticator:\n'+r.secret+'\n\nURI otpauth:',r.otpauth);const code=prompt('Masukkan kode 6 digit untuk mengaktifkan 2FA');if(code){await post('security/2fa/enable',{code});notice('2FA aktif');mountAdvancedSettings()}}catch(e){advError(e)}});const disable=advButton('Matikan 2FA',async()=>{const code=prompt('Masukkan kode 2FA saat ini');if(!code)return;try{await post('security/2fa/disable',{code});notice('2FA dimatikan');mountAdvancedSettings()}catch(e){advError(e)}});securityActions.append(setup,disable);security.append(securityStatus,securityActions);block.append(security);
 try{const two=await advJson('security/2fa/status');securityStatus.textContent=two.enabled?'2FA aktif pada akun ini.':'2FA belum aktif.';setup.hidden=two.enabled;disable.hidden=!two.enabled}catch(e){securityStatus.textContent='Status 2FA tidak dapat dimuat';advError(e)}
 const privacy=advCard('Privasi dan interaksi','Atur siapa yang dapat menemukan akun, melihat waktu terakhir, menambahkan Anda ke grup, dan menelepon.');let p;try{p=(await advJson('privacy')).settings}catch(e){advError(e);p={discoverable:1,read_receipts:1,last_seen_visibility:'contacts',group_add_policy:'contacts',call_policy:'contacts'}}
 const discover=el('label','Akun dapat ditemukan');const dcheck=el('input');dcheck.type='checkbox';dcheck.checked=!!p.discoverable;discover.prepend(dcheck);const receipts=el('label','Kirim tanda dibaca');const rcheck=el('input');rcheck.type='checkbox';rcheck.checked=!!p.read_receipts;receipts.prepend(rcheck);const [seen,seenSelect]=advValue('Waktu terakhir',p.last_seen_visibility,[['public','Semua orang'],['contacts','Kontak'],['nobody','Tidak ada']]);const [add,addSelect]=advValue('Tambahkan ke grup',p.group_add_policy,[['anyone','Semua orang'],['contacts','Kontak']]);const [calls,callsSelect]=advValue('Panggilan',p.call_policy,[['anyone','Semua orang'],['contacts','Kontak'],['blocked','Kontak diblokir']]);privacy.append(discover,receipts,seen,add,calls,advButton('Simpan privasi',async()=>{try{await post('privacy',{discoverable:dcheck.checked,read_receipts:rcheck.checked,last_seen_visibility:seenSelect.value,group_add_policy:addSelect.value,call_policy:callsSelect.value});notice('Privasi disimpan')}catch(e){advError(e)}}));block.append(privacy);
 const channels=advCard('Channel dan bot','Channel dipakai sebagai broadcast satu-ke-banyak. Ucok AI tetap tersedia sebagai bot resmi NetPro.');const channelList=el('div','Memuat channel…');channels.append(channelList,advButton('Refresh channel',()=>loadAdvancedChannels(channelList)),advButton('Broadcast chat',()=>{const selected=new Set(),list=el('div');for(const c of contacts.filter(x=>x.saved)){const label=el('label',c.name+' (@'+c.username+')'),check=el('input');check.type='checkbox';check.onchange=()=>check.checked?selected.add(c.id):selected.delete(c.id);label.prepend(check);list.append(label)}const message=field('Pesan broadcast','',8000);modal('Broadcast chat',list,message[0],advButton('Kirim',async()=>{try{await post('broadcast',{targets:[...selected],text:message[1].value});closeModal();notice('Broadcast dikirim')}catch(e){advError(e)}}))}));if(['admin','superadmin'].includes(me?.role))channels.append(advButton('Buat channel',()=>{const name=field('Nama channel','',80),description=field('Deskripsi','',500);modal('Buat channel',name[0],description[0],advButton('Buat',async()=>{try{await post('channels',{name:name[1].value,description:description[1].value});closeModal();await loadAdvancedChannels(channelList);notice('Channel dibuat')}catch(e){advError(e)}}))}));block.append(channels);await loadAdvancedChannels(channelList);
 dest.append(block);
}
async function loadAdvancedChannels(dest){
 try{
  const r=await advJson('channels');
  if(!r.channels.length){dest.replaceChildren(el('p','Belum ada channel.'));return}
  dest.replaceChildren(...r.channels.map(c=>{
   const row=el('div',undefined,'dash-row');
   row.append(el('b',c.name),el('small',(c.description||'')+' · '+c.subscribers+' subscriber'));
   const open=async()=>{
    try{
     if(!c.role)await post('channels/'+c.id+'/subscribe',{subscribe:true});
     const m=await advJson('channels/'+c.id+'/messages');const body=el('div');
     body.append(el('p',c.description||'Channel'));
     body.append(...m.messages.map(x=>el('p',new Date(x.created*1000).toLocaleTimeString('id-ID')+' · '+x.name+': '+x.text)));
     if(['admin','superadmin'].includes(me.role)||c.role==='owner'){
      const input=field('Broadcast channel','',4000);
      body.append(input[0],advButton('Kirim broadcast',async()=>{try{await post('channels/'+c.id+'/messages',{text:input[1].value});closeModal();notice('Broadcast terkirim')}catch(e){advError(e)}}));
     }
     modal('Channel · '+c.name,body);
    }catch(e){advError(e)}
   };
   row.append(advButton(c.role?'Buka channel':'Ikuti',open));return row;
  }));
 }catch(e){dest.replaceChildren(el('p','Channel belum tersedia'));advError(e)}
}

function addChatControls(){
 if($('conversation')&&!$('archive-chat')){const host=$('conversation').querySelector('.chat-toolbar');if(host){const archive=advButton('Arsipkan',()=>setChatPreference('private','archived'));archive.id='archive-chat';host.append(archive,advButton('Mute',()=>setChatPreference('private','muted')),advButton('Blokir',()=>blockCurrentPeer()),advButton('Laporkan',()=>reportCurrentPeer()))}}
 if($('group-conversation')&&!$('archive-group-chat')){const host=$('group-conversation').querySelector('.chat-toolbar');if(host){const a=advButton('Arsipkan',()=>setChatPreference('group','archived'));a.id='archive-group-chat';host.append(a,advButton('Mute',()=>setChatPreference('group','muted')))}}
 if($('call-dialog')&&!$('screen-share')){const host=$('call-dialog').querySelector('.actions');host?.append(advButton('Bagikan layar',()=>togglePrivateScreen(),'screen-share'))}
 if($('group-call-dialog')&&!$('group-call-share')){const host=$('group-call-dialog').querySelector('.actions');host?.append(advButton('Bagikan layar',()=>toggleGroupScreen(),'group-call-share'))}
 if($('send-form')&&!$('sticker-button')){const host=$('send-form').querySelector('.compose-tools');if(host){const sticker=advButton('Sticker',()=>openStickerPicker(false),'sticker-button');const gif=advButton('GIF',()=>openStickerPicker(true),'gif-button');host.append(sticker,gif)}}
 if($('group-send-form')&&!$('group-sticker-button')){const host=$('group-send-form').querySelector('.compose-tools');if(host){host.append(advButton('Sticker',()=>openStickerPicker(false,true),'group-sticker-button'),advButton('GIF',()=>openStickerPicker(true,true),'group-gif-button'))}}
}
async function setChatPreference(kind,fieldName,force){const target=kind==='group'?group?.id:peer?.id;if(!target)return notice('Pilih chat terlebih dahulu');const value=force===undefined?!((window._advPrefs||{})[kind+target]?.[fieldName]):force;try{await post('chat/preferences',{kind,target,[fieldName]:value});window._advPrefs=window._advPrefs||{};window._advPrefs[kind+target]=Object.assign({},window._advPrefs[kind+target],{[fieldName]:value});notice(value?(fieldName==='muted'?'Chat dibisukan':'Chat diarsipkan'):(fieldName==='muted'?'Chat tidak dibisukan':'Chat dikeluarkan dari arsip'))}catch(e){advError(e)}}
function blockCurrentPeer(){if(!peer)return;const p=peer; if(confirm('Blokir @'+p.username+'?'))post('block',{user_id:p.id,blocked:true}).then(()=>notice('Kontak diblokir')).catch(advError)}
function reportCurrentPeer(){if(!peer)return;const reason=prompt('Alasan laporan','spam');if(reason)post('report',{user_id:peer.id,reason,detail:''}).then(()=>notice('Laporan diterima')).catch(advError)}
async function forwardFromMessage(m,isGroup=false){
 const text=(!isGroup&&e2eeIsEncrypted(m.text))?await e2eeDecryptText(m.sender===me.id?m.recipient:m.sender,m.text):(isGroup&&e2eeIsGroupEncrypted(m.text)?await e2eeDecryptGroup(group.id,m.text):m.text);
 const targets=contacts.filter(c=>c.saved&&c.id!==me.id);if(!targets.length)return notice('Simpan kontak tujuan terlebih dahulu');
 modal('Teruskan pesan',...targets.map(c=>btn(c.name+' (@'+c.username+')',async()=>{try{await post('messages/'+m.id+'/forward',{peer:c.id,text:text?await e2eeEncryptText(c.id,text):''});closeModal();notice('Pesan diteruskan')}catch(e){advError(e)}})));
}
async function editFromMessage(m,isGroup=false){
 const old=(!isGroup&&e2eeIsEncrypted(m.text))?await e2eeDecryptText(m.sender===me.id?m.recipient:m.sender,m.text):(isGroup&&e2eeIsGroupEncrypted(m.text)?await e2eeDecryptGroup(group.id,m.text):m.text);const next=prompt('Edit pesan',old);if(next===null||!next.trim())return;
 try{const value=isGroup?await e2eeEncryptGroup(group.id,next.trim()):await e2eeEncryptText(m.recipient===me.id?m.sender:m.recipient,next.trim());await post((isGroup?'groups/messages/':'messages/')+m.id+'/edit',{text:value});if(isGroup){groupSig='';await loadGroupMessages()}else await loadMessages();notice('Pesan diedit')}catch(e){advError(e)}
}
function enhancePrivateActions(){for(const m of (window.netproPrivateMessages?.()||[])){const node=$('message-'+m.id),actions=node?.querySelector('.message-actions');if(!actions||actions.dataset.advanced)return;actions.dataset.advanced='1';if(!m.deleted&&!m.once){if(m.sender===me.id&&m.kind==='text')actions.append(advButton('Edit',()=>editFromMessage(m)),advButton('Teruskan',()=>forwardFromMessage(m)));else actions.append(advButton('Teruskan',()=>forwardFromMessage(m)));actions.append(advButton('Sematkan',async()=>{try{await post('messages/'+m.id+'/pin',{pinned:true});notice('Pesan disematkan')}catch(e){advError(e)}}))}}}
function enhanceGroupActions(items){for(const m of items){const node=$('group-message-'+m.id),actions=node?.querySelector('.message-actions');if(!actions||actions.dataset.advanced)return;actions.dataset.advanced='1';if(!m.deleted){if(m.sender===me.id&&m.kind==='text')actions.append(advButton('Edit',()=>editFromMessage(m,true)),advButton('Teruskan',()=>forwardFromMessage(m,true)));else actions.append(advButton('Teruskan',()=>forwardFromMessage(m,true)));actions.append(advButton('Sematkan',async()=>{try{await post('groups/'+group.id+'/messages/'+m.id+'/pin',{pinned:true});notice('Pesan grup disematkan')}catch(e){advError(e)}}))}}}
async function openStickerPicker(isGif,isGroup){const values=isGif?['https://media.giphy.com/media/3o7aD2saalBwwftBIY/giphy.gif','https://media.giphy.com/media/l0MYt5jPR6QX5pnqM/giphy.gif']:['👍','❤️','😂','🔥','🎉','🙏','😎','🚀'];modal(isGif?'Pilih GIF':'Pilih sticker',...values.map(value=>btn(isGif?'GIF':value,async()=>{try{if(isGroup){if(!group)return;await post('groups/'+group.id+'/messages',isGif?{gif:value}:{sticker:value,request_id:Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('')});groupSig='';await loadGroupMessages()}else{if(!peer)return;await post('messages',isGif?{peer:peer.id,gif:value}:{peer:peer.id,sticker:value,request_id:Array.from(crypto.getRandomValues(new Uint8Array(16)),x=>x.toString(16).padStart(2,'0')).join('')});await loadMessages()}closeModal();notice((isGif?'GIF':'Sticker')+' terkirim')}catch(e){advError(e)}})))}

function patchAdvancedRenderers(){
 const baseGroup=window.renderGroupMessages;if(baseGroup&&!baseGroup._advanced){const wrapped=async items=>{const copy=await Promise.all(items.map(async m=>{if(e2eeIsGroupEncrypted(m.text)){try{return {...m,text:await e2eeDecryptGroup(group.id,m.text)}}catch{return {...m,text:'Pesan grup terenkripsi — kunci tidak tersedia di perangkat ini'}}}return m}));baseGroup(copy);enhanceGroupActions(copy)};wrapped._advanced=true;window.renderGroupMessages=wrapped}
 const basePrivate=window.renderMessages;if(basePrivate&&!basePrivate._advanced){const wrapped=()=>{basePrivate();for(const m of (window.netproPrivateMessages?.()||[])){const node=$('message-'+m.id);if(!node||m.deleted)continue;if(m.kind==='sticker'||m.kind==='gif'){const p=node.querySelector('p');if(p)p.remove();if(m.kind==='sticker')node.prepend(el('div',m.text,'np-sticker'));else{const image=el('img');image.src=m.text;image.alt='GIF';image.loading='lazy';node.prepend(image)}}}enhancePrivateActions()};wrapped._advanced=true;window.renderMessages=wrapped}
}
function patchGroupSubmit(){const form=$('group-send-form');if(!form||form._advanced)return;const base=form.onsubmit;if(typeof base!=='function')return;form._advanced=true;form.onsubmit=async event=>{const raw=$('group-text').value;if(!raw.trim()||!group){return base(event)};try{$('group-text').value=await e2eeEncryptGroup(group.id,raw.trim());await base(event)}catch(e){advError(e)}finally{if($('group-text').value.startsWith(GROUP_E2EE_PREFIX))$('group-text').value=raw}}}

const originalSettings=window.openSettingsPage;if(typeof originalSettings==='function'&&!originalSettings._advanced){const wrappedSettings=async(...args)=>{const result=await originalSettings(...args);await mountAdvancedSettings();return result};wrappedSettings._advanced=true;window.openSettingsPage=wrappedSettings}
setInterval(()=>{if(me){addChatControls();patchAdvancedRenderers();patchGroupSubmit()}},500);
