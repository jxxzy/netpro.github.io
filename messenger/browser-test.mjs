import {chromium} from 'playwright';
import {spawn} from 'node:child_process';
import assert from 'node:assert/strict';
import {mkdtemp,rm,readFile} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import path from 'node:path';
const storage=await mkdtemp(path.join(tmpdir(),'netpro-messenger-'));
const base='http://127.0.0.1:8768/';
const server=spawn('python',['-m','messenger.server'],{env:{...process.env,DATA_DIR:storage,COOKIE_SECURE:'0',PORT:'8768'},stdio:'inherit'});
let browser;
try{
 let ready=false;for(let i=0;i<60;i++){try{if((await fetch(base+'health')).ok){ready=true;break}}catch{}await new Promise(r=>setTimeout(r,250))}assert.ok(ready);
 browser=await chromium.launch({headless:true,args:['--use-fake-device-for-media-stream','--use-fake-ui-for-media-stream','--autoplay-policy=no-user-gesture-required']});
 const ca=await browser.newContext({permissions:['camera','microphone'],viewport:{width:390,height:844}}),cb=await browser.newContext({permissions:['camera','microphone']});
 const a=await ca.newPage(),b=await cb.newPage(),errors=[];for(const page of [a,b])page.on('pageerror',e=>errors.push(e.message));
 async function register(page,u){await page.goto(base);await page.click('#switch');await page.fill('#username',u);await page.fill('#name',u.toUpperCase());await page.fill('#password','test-password-123');await page.click('#auth-submit');await page.locator('#workspace').waitFor()}
 await register(a,'alyatest');await register(b,'bimatest');
 await a.fill('#search','bimatest');await a.click('#search-form button');await a.locator('#results button').first().click();await a.click('#save-contact');
 await a.fill('#text','Halo Bima 😀');await a.click('#send');
 await b.locator('#contacts button').first().click();await b.locator('#messages').getByText('Halo Bima 😀',{exact:true}).waitFor();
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
 assert.ok(await a.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),'Mobile overflow');
 assert.deepEqual(errors,[]);
 console.log('PASS two independent browser accounts, DM, reply, reaction, FTP file bytes, one-view, real WebRTC audio/video tracks using virtual devices');
}finally{await browser?.close();if(server.exitCode===null){const ended=new Promise(r=>server.once('exit',r));server.kill();await ended}await rm(storage,{recursive:true,force:true})}
