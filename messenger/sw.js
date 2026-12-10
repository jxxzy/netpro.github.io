'use strict';
self.addEventListener('install',()=>self.skipWaiting());
self.addEventListener('activate',e=>e.waitUntil(self.clients.claim()));
// No offline cache of private messages, credentials or media.
self.addEventListener('push',e=>{let d={};try{d=e.data.json()}catch{}const msg=d.type==='call'?'Panggilan masuk':d.type==='test'?'Pengujian notifikasi berhasil':'Ada pesan baru';e.waitUntil(self.registration.showNotification('NetPro Messenger',{body:msg,icon:'/icon.svg',tag:d.type==='call'?'netpro-call':'netpro-inbox',data:{url:'/'}}))});
self.addEventListener('notificationclick',e=>{e.notification.close();e.waitUntil((async()=>{const pages=await self.clients.matchAll({type:'window',includeUncontrolled:true});for(const p of pages){if(new URL(p.url).origin===self.location.origin){await p.focus();return}}await self.clients.openWindow('/')})())});
