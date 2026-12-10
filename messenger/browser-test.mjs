import {chromium} from 'playwright';
import {spawn} from 'node:child_process';
import assert from 'node:assert/strict';
import {mkdtemp,rm,readFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
const storage=await mkdtemp(path.join(tmpdir(),'netpro-messenger-'));
const base='http://127.0.0.1:8768/';
const server=spawn('python',['-m','messenger.server'],{env:{...process.env,DATA_DIR:storage,COOKIE_SECURE:'0',NETPRO_SETUP_TOKEN:'browser-test-only-owner-token-123456789',PORT:'8768'},stdio:'inherit'});
let browser;
try{
 let ready=false;for(let i=0;i<60;i++){try{if((await fetch(base+'health')).ok){ready=true;break}}catch{}await new Promise(r=>setTimeout(r,250))}assert.ok(ready);
 browser=await chromium.launch({headless:true,args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--autoplay-policy=no-user-gesture-required']});
 const ca=await browser.newContext({permissions:['camera','microphone'],viewport:{width:390,height:844}}),cb=await browser.newContext({permissions:['camera','microphone']});
 const a=await ca.newPage(),b=await cb.newPage(),errors=[];for(const page of [a,b])page.on('pageerror',e=>errors.push(e.message));
 async function register(page,u){await page.goto(base);await page.click('#switch');await page.fill('#username',u);await page.fill('#name',u.toUpperCase());await page.fill('#password','test-password-123');await page.click('#auth-submit');await page.locator('#workspace').waitFor()}
 await register(a,'alyatest');await register(b,'bimatest');
 await a.locator('#dashboard-title').getByText('Dashboard User',{exact:true}).waitFor();
 await a.locator('#dashboard-content').getByText('Aktivitas saya',{exact:true}).waitFor();
 await a.fill('#search','bimatest');await a.click('#search-form button');await a.locator('#results button').first().click();await a.click('#save-contact');
 await a.click('#profile');await a.getByLabel('Foto profil').setInputFiles({name:'avatar.png',mimeType:'image/png',buffer:Buffer.from('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jgZsAAAAASUVORK5CYII=','base64')});await a.getByRole('button',{name:'Unggah foto'}).click();await a.locator('#modal').waitFor({state:'hidden'});
 await a.fill('#text','Halo Bima 😀');await a.click('#send');
 await b.locator('#contacts button').first().click();await b.locator('#messages').getByText('Halo Bima 😀',{exact:true}).waitFor();
 await b.click('#save-contact');await a.click('#stories');await a.getByLabel('Tulis status').fill('Update browser nyata');await a.getByRole('button',{name:'Publikasikan update'}).click();await a.locator('#modal-body').getByRole('button',{name:'Update browser nyata'}).waitFor();await a.click('#modal-close');await b.click('#stories');await b.getByRole('button',{name:'Update browser nyata'}).click();await b.locator('#modal-body').getByText('Update browser nyata',{exact:true}).waitFor();await b.click('#modal-close');
 await b.locator('.bubble').first().getByRole('button',{name:'Reply',exact:true}).click();await b.fill('#text','Balasan nyata');await b.click('#send');await a.locator('#messages').getByText('Balasan nyata',{exact:true}).waitFor();
 await b.locator('.bubble').first().getByRole('button',{name:'Reaction',exact:true}).click();await b.locator('#modal').getByRole('button',{name:'👍',exact:true}).click();await a.locator('#messages').getByText('👍',{exact:true}).waitFor();
 const raw=Buffer.from('real file via FTP');
 await a.locator('#file').setInputFiles({name:'materi.txt',mimeType:'text/plain',buffer:raw});await a.click('#send');
 const fileBubble=b.locator('.bubble').filter({hasText:'materi.txt'});await fileBubble.getByText('materi.txt',{exact:true}).waitFor();const dl=b.waitForEvent('download');await fileBubble.getByRole('link',{name:'Unduh file'}).click();const saved=await dl;assert.deepEqual(await readFile(await saved.path()),raw);
 await a.fill('#text','sekali lihat');await a.check('#once');await a.click('#send');const once=b.locator('.bubble').filter({hasText:'Pesan sekali lihat'});await once.getByRole('button',{name:'Buka sekali'}).waitFor();b.once('dialog',d=>d.accept());await once.getByRole('button',{name:'Buka sekali'}).click();await b.locator('#modal').getByText('sekali lihat',{exact:true}).waitFor();await b.click('#modal-close');await once.getByText('Pesan sekali lihat telah dibuka',{exact:true}).waitFor();
 for(const kind of ['audio','video']){
   await a.click('#'+kind+'-call');await b.locator('#accept').waitFor({timeout:30000});await b.click('#accept');
   for(const p of [a,b])await p.locator('#call-state').getByText('Panggilan terhubung',{exact:true}).waitFor({timeout:60000});
   for(const p of [a,b])await p.waitForFunction(()=>document.querySelector('#remote-video').srcObject?.getAudioTracks().length>0);
   if(kind==='video')for(const p of [a,b])await p.waitForFunction(()=>document.querySelector('#remote-video').srcObject?.getVideoTracks().length>0);
   await a.click('#hangup');await b.locator('#call-dialog').waitFor({state:'hidden',timeout:20000});
 }
 await a.click('#dashboard');await a.locator('#dashboard-content').getByRole('button',{name:'Aktivasi Superadmin'}).click();
 await a.getByLabel('Kode setup Superadmin').fill('browser-test-only-owner-token-123456789');
 await a.locator('#modal').getByRole('button',{name:'Aktifkan Superadmin'}).click();
 await a.locator('#dashboard-title').getByText('Dashboard Superadmin',{exact:true}).waitFor();
 await a.locator('#dashboard-content').getByText('Kesehatan sistem',{exact:true}).waitFor();
 const userRow=a.locator('.dash-user').filter({hasText:'@bimatest'});
 await userRow.getByRole('button',{name:'Jadikan Admin'}).waitFor();
 a.once('dialog',d=>d.accept());await userRow.getByRole('button',{name:'Jadikan Admin'}).click();
 await userRow.getByRole('button',{name:'Cabut Admin'}).waitFor();
 await b.click('#dashboard');await b.locator('#dashboard-title').getByText('Dashboard Admin',{exact:true}).waitFor();
 await b.locator('#dashboard-content').getByText('Pengelolaan akun',{exact:true}).waitFor();
 assert.equal(await b.locator('#dashboard-content').getByText('Kesehatan sistem',{exact:true}).count(),0);
 assert.equal(await b.locator('#dashboard-content').getByRole('button',{name:'Jadikan Admin'}).count(),0);
 a.once('dialog',d=>d.accept());await userRow.getByRole('button',{name:'Cabut Admin'}).click();
 await userRow.getByRole('button',{name:'Jadikan Admin'}).waitFor();
 await b.click('#dashboard');await b.locator('#dashboard-title').getByText('Dashboard User',{exact:true}).waitFor();
 console.log('PASS three role dashboards, owner bootstrap, promotion, revocation, privilege visibility');
 assert.ok(await a.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),'Mobile overflow');
 assert.deepEqual(errors,[]);
 console.log('PASS two independent browser accounts, DM, reply, reaction, FTP file bytes, one-view, real WebRTC audio/video tracks using virtual devices');
}finally{await browser?.close();if(server.exitCode===null){const ended=new Promise(r=>server.once('exit',r));server.kill();await ended}await rm(storage,{recursive:true,force:true})}
