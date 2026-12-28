import fs from 'node:fs/promises';
import path from 'node:path';
import vm from 'node:vm';
const ctx=vm.createContext({});
vm.runInContext(await fs.readFile('curriculum.js','utf8')+'\n'+await fs.readFile('content/learning-data.js','utf8')+'\nthis.data={modules,order,ROUTES,BANK,REVIEWS}',ctx);
const {modules,order,ROUTES,BANK,REVIEWS}=ctx.data;
for(const [i,route] of Object.entries(ROUTES)){if(!/^\d+$/.test(i))continue;const m=JSON.parse(await fs.readFile('content/lessons/'+route.replace(/\/$/,'')+'.json','utf8'));if(JSON.stringify(modules[Number(i)])!==JSON.stringify(Object.fromEntries(Object.keys(modules[Number(i)]).map(k=>[k,m[k]]))))throw Error('Lesson drift: '+i);if(JSON.stringify(m.review)!==JSON.stringify(REVIEWS[Number(i)]))throw Error('Review drift '+i)}
if(JSON.stringify(JSON.parse(await fs.readFile('content/assessment/bank.json','utf8')))!==JSON.stringify(BANK))throw Error('Bank drift');
await fs.rm('dist',{recursive:true,force:true});await fs.mkdir('dist/content',{recursive:true});
for(const file of ['index.html','privacy.html','terms.html','app.js','lms-sync.js','curriculum.js','styles.css','academy-reference.css','academy-workspace.css','academy-adapter.css','python-worker.js','sw.js','manifest.webmanifest','icon.svg','.nojekyll','content/learning-data.js'])await fs.copyFile(file,path.join('dist',file));
for(const route of Object.values(ROUTES).filter(Boolean)){await fs.mkdir(path.join('dist',route),{recursive:true});await fs.writeFile(path.join('dist',route,'index.html'),(await fs.readFile(route+'index.html','utf8')).replaceAll('https://github.com/jxxzy/netpro-2026','https://github.com/jxxzy/netpro.github.io'))}
for(const route of Object.values(ROUTES).filter(r=>r!=='ftp-chat/')){const dest=path.join('dist',route,'index.html');const html=await fs.readFile(dest,'utf8');await fs.writeFile(dest,html.replace('<script src="app.js"></script>',`<script src="lms-sync.js?v=${process.env.GITHUB_SHA||'local'}"></script><script src="app.js?v=${process.env.GITHUB_SHA||'local'}"></script>`))}
await fs.cp('ftp-chat','dist/ftp-chat',{recursive:true,filter:src=>!/(?:__pycache__|\.pyc$)/.test(src)});
await fs.cp('practicals','dist/practicals',{recursive:true});await fs.cp('modul-07','dist/modul-07',{recursive:true,filter:src=>!/(?:__pycache__|bukti|log_chat\.txt|\.pyc$)/.test(src)});
console.log('Built '+Object.keys(ROUTES).length+' routes, '+modules.length+' lessons, '+BANK.length+' questions.');
// Stamp the exact release so live verification cannot pass against a stale deployment.
await fs.writeFile('dist/release.json',JSON.stringify({commit:process.env.GITHUB_SHA||'local',routes:Object.keys(ROUTES).length})+'\n');
