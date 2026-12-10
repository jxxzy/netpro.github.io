import {chromium} from 'playwright';import assert from 'node:assert/strict';import {spawn} from 'node:child_process';import fs from 'node:fs/promises';import vm from 'node:vm';
const baseURL=new URL(process.env.TEST_URL||'http://127.0.0.1:8765/');baseURL.pathname=baseURL.pathname.replace(/\/*$/,'/');baseURL.search='';baseURL.hash='';const base=baseURL.href;const local=!process.env.TEST_URL;const server=local?spawn('python',['-m','http.server','8765','--bind','127.0.0.1','--directory','dist'],{stdio:'ignore'}):null;
let browser;
try{browser=await chromium.launch({headless:true});const ctx=await browser.newContext();const page=await ctx.newPage();const errors=[];page.on('pageerror',e=>errors.push(e.message));
let ready=false,lastFailure='not reachable';
for(let i=0;i<(local?40:60);i++){
  try{const res=await fetch(new URL('release.json?check='+Date.now(),base),{cache:'no-store',signal:AbortSignal.timeout(5000)});if(res.ok){const release=await res.json();if(!process.env.EXPECTED_RELEASE||release.commit===process.env.EXPECTED_RELEASE){ready=true;break}lastFailure='served commit '+release.commit+'; expected '+process.env.EXPECTED_RELEASE}else lastFailure='HTTP '+res.status}catch(e){lastFailure=e.message}
  await new Promise(r=>setTimeout(r,local?250:2000));
}
assert.ok(ready,'Release not ready at '+base+': '+lastFailure);
const routes=vm.runInNewContext(await fs.readFile('content/learning-data.js','utf8')+'\n;ROUTES');for(const route of Object.values(routes)){const target=new URL(route||'./',base);const response=await page.goto(target.href);assert.ok(response?.ok(),'HTTP failure '+target.href+' '+response?.status());assert.equal(new URL(page.url()).pathname,target.pathname,'Unexpected route redirect');await page.locator('main h1').first().waitFor();assert.ok(await page.locator('main h1').first().textContent())}
await page.goto(base);await page.locator('#start').click();await page.waitForURL('**/pertemuan-01/');await page.locator('#complete').click();await page.reload();assert.match(await page.locator('#complete').textContent(),/Selesai/);await page.locator('#bookmark').click();
await page.goto(new URL('lab/',base).href);await page.locator('#cidr').fill('192.168.1.67/26');await page.locator('#cidrform button').click();assert.match(await page.locator('#cidrout').textContent(),/192.168.1.64/);
await page.goto(new URL('assessment/',base).href);await page.selectOption('#exam-mode','random');await page.click('#exam-start');for(const q of await page.locator('#quiz fieldset').all())await q.locator('input').first().check();await page.locator('#quiz button[type=submit]').click();assert.match(await page.locator('#score').textContent(),/25/);assert.ok(await page.locator('#history-body tbody tr').count());
await page.goto(new URL('studio/',base).href);await page.fill('#file-name','utils.py');await page.fill('#file-code','def answer():\n    return 42');await page.click('#file-save');await page.fill('#editor','import utils\nprint(utils.answer())');await page.click('#runpy');await page.waitForFunction(()=>document.querySelector('#pystatus').textContent==='Selesai',null,{timeout:120000});assert.match(await page.locator('#pyout').textContent(),/42/);await page.click('#flow-example');assert.equal(await page.locator('.flow-node').count(),4);
await page.goto(new URL('jurnal/',base).href);await page.fill('#j-name','Mahasiswa Uji');await page.click('#j-fill');await page.click('#j-preview');assert.match(await page.locator('#journal-paper').textContent(),/Mahasiswa Uji/);
await page.goto(new URL('achievement/',base).href);assert.match(await page.locator('main').textContent(),/Python coder/);
await page.goto(base);await page.evaluate(()=>navigator.serviceWorker.ready.then(()=>true));await page.waitForFunction(()=>!!navigator.serviceWorker.controller);await ctx.setOffline(true);await page.goto(new URL('pertemuan-02/',base).href);await page.locator('main h1').first().waitFor();await page.locator('.academy-unified-tools > button').click();await page.locator('.academy-unified-tools dialog').getByLabel('Catatan',{exact:true}).waitFor();await page.keyboard.press('Escape');await ctx.setOffline(false);
for(const width of [320,375,768,1024,1440]){await page.setViewportSize({width,height:850});for(const route of ['','pertemuan-02/','studio/','assessment/']){await page.goto(new URL(route||'./',base).href);await page.locator('main h1').first().waitFor();assert.ok(await page.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),'Overflow '+width+' '+route)}}

 // Shared Academy workspace: actual user interactions, persistence and mobile layout.
 {
 const shared=await browser.newPage({viewport:{width:390,height:844}});
 await shared.goto(base);const launcher=shared.locator('.academy-unified-tools > button');
 await launcher.click();const dialog=shared.locator('.academy-unified-tools dialog');
 await dialog.getByLabel('Catatan',{exact:true}).fill('Catatan CI Academy');
 await shared.reload();await launcher.click();
 assert.equal(await dialog.getByLabel('Catatan',{exact:true}).inputValue(),'Catatan CI Academy');
 await dialog.getByRole('button',{name:'Checklist',exact:true}).click();
 await dialog.getByLabel('Target',{exact:true}).fill('Latihan CI');
 await dialog.getByRole('button',{name:'Tambah target',exact:true}).click();
 await dialog.getByLabel('Latihan CI',{exact:true}).check();
 assert.match(await dialog.textContent(),/1 \/ 1 selesai/);
 await dialog.getByRole('button',{name:'Flashcard',exact:true}).click();
 await dialog.getByLabel('Pertanyaan',{exact:true}).fill('2+2?');
 await dialog.getByLabel('Jawaban',{exact:true}).fill('4');
 await dialog.getByRole('button',{name:'Tambah kartu',exact:true}).click();
 await dialog.getByRole('button',{name:'Lihat jawaban',exact:true}).click();
 assert.equal(await dialog.locator('.academy-flashcard').textContent(),'4');
 await dialog.getByRole('button',{name:'Fokus',exact:true}).click();
 await dialog.getByLabel('Menit (1–120)',{exact:true}).fill('1');
 await dialog.getByRole('button',{name:'Mulai fokus',exact:true}).click();
 await dialog.getByRole('button',{name:'Jeda',exact:true}).click();
 await dialog.getByRole('button',{name:'Lanjutkan',exact:true}).click();
 await dialog.getByRole('button',{name:'Reset timer',exact:true}).click();
 await dialog.getByRole('button',{name:'Backup',exact:true}).click();
 const download=shared.waitForEvent('download');await dialog.getByRole('button',{name:'Ekspor JSON',exact:true}).click();
 assert.equal((await download).suggestedFilename(),'academy-workspace.json');
 await dialog.getByLabel('Impor backup JSON',{exact:true}).setInputFiles({name:'bad.json',mimeType:'application/json',buffer:Buffer.from('{}')});
 await dialog.getByRole('status').getByText('Backup tidak valid; data lama tidak berubah').waitFor();
 assert.equal(await shared.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),true);
 await shared.keyboard.press('Escape');assert.equal(await dialog.isVisible(),false);
 await shared.close();console.log('PASS shared Academy workspace interactions and persistence');
 }

 // FTP app: real browser bytes, two clients, duplicate names, empty file, blocked passive data, restart, and mobile.
 {
  const ftp=await ctx.newPage({viewport:{width:375,height:800}});
  ftp.on('pageerror',e=>errors.push(e.message));
  await ftp.goto(new URL('ftp-chat/',base).href);
  await ftp.click('#start');await ftp.locator('#server-status').getByText('ONLINE',{exact:true}).waitFor();
  await ftp.click('#A-connect');await ftp.click('#B-connect');
  await ftp.fill('#A-message','FTP hello');await ftp.click('#A-send');
  await ftp.locator('#B-log').getByText('FTP hello',{exact:false}).waitFor();
  const payload=Buffer.from('actual FTP lab bytes');
  await ftp.locator('#A-file').setInputFiles({name:'materi.txt',mimeType:'text/plain',buffer:payload});
  await ftp.click('#A-upload');await ftp.locator('#A-status').getByText('Unggahan selesai',{exact:false}).waitFor();
  const dl=ftp.waitForEvent('download');await ftp.locator('#B-files button').first().click();
  const saved=await dl;assert.equal(saved.suggestedFilename(),'materi.txt');assert.deepEqual(await fs.readFile(await saved.path()),payload);
  await ftp.locator('#A-file').setInputFiles({name:'materi.txt',mimeType:'text/plain',buffer:Buffer.alloc(0)});
  await ftp.click('#A-upload');await ftp.locator('#A-status').getByText('Unggahan selesai',{exact:false}).waitFor();
  assert.equal(await ftp.locator('#B-files button').count(),2);
  await ftp.check('#block-data');await ftp.locator('#A-file').setInputFiles({name:'blocked.txt',mimeType:'text/plain',buffer:payload});await ftp.click('#A-upload');
  await ftp.locator('#A-status').getByText('425:',{exact:false}).waitFor();assert.equal(await ftp.locator('#B-files button').count(),2);
  await ftp.uncheck('#block-data');await ftp.click('#stop');await ftp.click('#start');await ftp.locator('#file-count').getByText('2',{exact:true}).waitFor();
  await ftp.reload();await ftp.click('#start');await ftp.locator('#file-count').getByText('2',{exact:true}).waitFor();
  assert.ok(await ftp.evaluate(()=>document.documentElement.scrollWidth<=innerWidth+2),'FTP mobile overflow');
  await ftp.click('#stop');await ftp.close();console.log('PASS FTP browser chat, actual file bytes, duplicates, empty file, passive failure and persistence');
 }

assert.deepEqual(errors,[]);console.log('Browser UAT: routes, progress, bookmark, calculator, assessment, Python runtime, multi-file, flowchart, journal, achievement, offline and responsive passed');
}finally{await browser?.close();server?.kill()}