'use strict';

const E2EE_PREFIX='NP-E2EE1:';
const E2EE_STORAGE='netpro:e2ee:p256:v1';
let e2eeIdentityPromise=null;
const e2eeSharedKeys=new Map();
const e2eePlaintext=new Map();

function e2eeB64(bytes){let s='';for(const b of bytes)s+=String.fromCharCode(b);return btoa(s).replace(/\+/g,'-').replace(/\//g,'_').replace(/=+$/,'')}
function e2eeBytes(value){const raw=String(value).replace(/-/g,'+').replace(/_/g,'/');const padded=raw+'='.repeat((4-raw.length%4)%4);const s=atob(padded);return Uint8Array.from(s,c=>c.charCodeAt(0))}
function e2eePublicShape(key){return key&&key.kty==='EC'&&key.crv==='P-256'&&typeof key.x==='string'&&typeof key.y==='string'}
async function e2eeEnsureIdentity(){
 if(!window.crypto?.subtle)throw Error('Browser tidak mendukung enkripsi E2EE');
 if(e2eeIdentityPromise)return e2eeIdentityPromise;
 e2eeIdentityPromise=(async()=>{
  let saved=null;try{saved=JSON.parse(localStorage.getItem(E2EE_STORAGE)||'null')}catch{}
  let pair;
  if(saved?.privateKey&&e2eePublicShape(saved.publicKey)){
   try{
    pair={privateKey:await crypto.subtle.importKey('jwk',saved.privateKey,{name:'ECDH',namedCurve:'P-256'},false,['deriveKey']),publicKey:saved.publicKey};
   }catch{pair=null}
  }
  if(!pair){
   const generated=await crypto.subtle.generateKey({name:'ECDH',namedCurve:'P-256'},true,['deriveKey']);
   const privateKey=await crypto.subtle.exportKey('jwk',generated.privateKey);
   const publicKey=await crypto.subtle.exportKey('jwk',generated.publicKey);
   pair={privateKey:generated.privateKey,publicKey};
   try{localStorage.setItem(E2EE_STORAGE,JSON.stringify({privateKey,publicKey,created:Date.now()}))}catch{}
  }
  await post('e2ee/identity',{public_key:pair.publicKey});
  return pair;
 })().catch(error=>{e2eeIdentityPromise=null;throw error});
 return e2eeIdentityPromise;
}
async function e2eeShared(peerId){
 const id=String(peerId);
 if(e2eeSharedKeys.has(id))return e2eeSharedKeys.get(id);
 const pair=await e2eeEnsureIdentity();
 const remote=await api('e2ee/key/'+encodeURIComponent(id));
 if(!e2eePublicShape(remote.public_key))throw Error('Kunci E2EE kontak tidak valid');
 const publicKey=await crypto.subtle.importKey('jwk',remote.public_key,{name:'ECDH',namedCurve:'P-256'},false,[]);
 const key=await crypto.subtle.deriveKey({name:'ECDH',public:publicKey},pair.privateKey,{name:'AES-GCM',length:256},false,['encrypt','decrypt']);
 e2eeSharedKeys.set(id,key);return key;
}
async function e2eeEncryptText(peerId,text){
 const key=await e2eeShared(peerId),iv=crypto.getRandomValues(new Uint8Array(12));
 const ciphertext=new Uint8Array(await crypto.subtle.encrypt({name:'AES-GCM',iv},key,new TextEncoder().encode(text)));
 const packed=new Uint8Array(iv.length+ciphertext.length);packed.set(iv);packed.set(ciphertext,iv.length);
 return E2EE_PREFIX+e2eeB64(packed);
}
function e2eeIsEncrypted(value){return typeof value==='string'&&value.startsWith(E2EE_PREFIX)}
async function e2eeDecryptText(peerId,value){
 const cacheKey=String(peerId)+'|'+value;
 if(e2eePlaintext.has(cacheKey))return e2eePlaintext.get(cacheKey);
 if(!e2eeIsEncrypted(value))return value;
 const packed=e2eeBytes(value.slice(E2EE_PREFIX.length));if(packed.length<29)throw Error('Pesan terenkripsi tidak valid');
 const key=await e2eeShared(peerId),plain=await crypto.subtle.decrypt({name:'AES-GCM',iv:packed.slice(0,12)},key,packed.slice(12));
 const text=new TextDecoder().decode(plain);e2eePlaintext.set(cacheKey,text);return text;
}
function e2eeMessageLabel(value){return e2eeIsEncrypted(value)?'Pesan terenkripsi':value}
async function e2eeWarmup(){if(me)try{await e2eeEnsureIdentity()}catch{}}
const GROUP_E2EE_PREFIX='NP-GE2EE1:';
const groupE2eeKeys=new Map();
function e2eeGroupStorage(gid){return 'netpro:e2ee:group:'+gid+':v1'}
async function e2eeGroupWrapKey(gid,recipient,raw){
 const shared=await e2eeShared(recipient),iv=crypto.getRandomValues(new Uint8Array(12));
 const encrypted=new Uint8Array(await crypto.subtle.encrypt({name:'AES-GCM',iv},shared,raw));
 const packed=new Uint8Array(iv.length+encrypted.length);packed.set(iv);packed.set(encrypted,iv.length);
 return e2eeB64(packed)
}
async function e2eeGroupUnwrapKey(sender,packed){
 const shared=await e2eeShared(sender),bytes=e2eeBytes(packed);if(bytes.length<29)throw Error('Envelope kunci grup tidak valid');
 return new Uint8Array(await crypto.subtle.decrypt({name:'AES-GCM',iv:bytes.slice(0,12)},shared,bytes.slice(12)))
}
async function e2eeGroupEnsure(gid){
 const id=String(gid);let saved=null;try{saved=e2eeBytes(localStorage.getItem(e2eeGroupStorage(id))||'')}catch{}
 if(saved?.length===32)groupE2eeKeys.set(id,saved);
 const info=await api('groups/'+encodeURIComponent(id));
 if(info.role!=='owner'){
  try{const envelope=await api('groups/'+id+'/e2ee/key');const raw=await e2eeGroupUnwrapKey(envelope.sender,envelope.package);if(raw.length!==32)throw Error('Kunci grup tidak valid');try{localStorage.setItem(e2eeGroupStorage(id),e2eeB64(raw))}catch{};groupE2eeKeys.set(id,raw);return raw}catch(error){if(groupE2eeKeys.has(id))return groupE2eeKeys.get(id);throw error}
 }
 const memberDigest=e2eeB64(new TextEncoder().encode((info.members||[]).map(x=>x.id).sort((a,b)=>a-b).join(',')));
 const oldDigest=localStorage.getItem(e2eeGroupStorage(id)+':members');
 if(groupE2eeKeys.has(id)&&oldDigest===memberDigest){
  const raw=groupE2eeKeys.get(id);
  for(const member of (info.members||[]))if(member.id!==me.id){try{await post('groups/'+id+'/e2ee/key',{recipient:member.id,package:await e2eeGroupWrapKey(id,member.id,raw)})}catch(error){console.warn('NetPro group key delivery failed',member.id,error)}}
  return raw;
 }
 if(info.role==='owner'){
  const raw=crypto.getRandomValues(new Uint8Array(32));
  try{localStorage.setItem(e2eeGroupStorage(id),e2eeB64(raw))}catch{}
  try{localStorage.setItem(e2eeGroupStorage(id)+':members',memberDigest)}catch{}
  for(const member of (info.members||[]))if(member.id!==me.id){
   try{await post('groups/'+id+'/e2ee/key',{recipient:member.id,package:await e2eeGroupWrapKey(id,member.id,raw)})}catch(error){console.warn('NetPro group key delivery failed',member.id,error)}
  }
  groupE2eeKeys.set(id,raw);return raw
 }
 const envelope=await api('groups/'+id+'/e2ee/key');const raw=await e2eeGroupUnwrapKey(envelope.sender,envelope.package);
 if(raw.length!==32)throw Error('Kunci grup tidak valid');try{localStorage.setItem(e2eeGroupStorage(id),e2eeB64(raw))}catch{};groupE2eeKeys.set(id,raw);return raw
}
async function e2eeEncryptGroup(gid,text){const key=await e2eeGroupEnsure(gid),cryptoKey=await crypto.subtle.importKey('raw',key,{name:'AES-GCM'},false,['encrypt','decrypt']),iv=crypto.getRandomValues(new Uint8Array(12));const cipher=new Uint8Array(await crypto.subtle.encrypt({name:'AES-GCM',iv},cryptoKey,new TextEncoder().encode(text)));const packed=new Uint8Array(iv.length+cipher.length);packed.set(iv);packed.set(cipher,iv.length);return GROUP_E2EE_PREFIX+e2eeB64(packed)}
async function e2eeDecryptGroup(gid,value){if(typeof value!=='string'||!value.startsWith(GROUP_E2EE_PREFIX))return value;const key=await e2eeGroupEnsure(gid),cryptoKey=await crypto.subtle.importKey('raw',key,{name:'AES-GCM'},false,['encrypt','decrypt']),packed=e2eeBytes(value.slice(GROUP_E2EE_PREFIX.length));if(packed.length<29)throw Error('Pesan grup terenkripsi tidak valid');return new TextDecoder().decode(await crypto.subtle.decrypt({name:'AES-GCM',iv:packed.slice(0,12)},cryptoKey,packed.slice(12)))}
function e2eeIsGroupEncrypted(value){return typeof value==='string'&&value.startsWith(GROUP_E2EE_PREFIX)}
