import { readdir, readFile, writeFile, mkdir, copyFile } from 'node:fs/promises';
import path from 'node:path';
const root=path.resolve('dist');
const pkg=JSON.parse(await readFile('package.json','utf8'));
const course=({'belajar-algoritma':'algorithm','belajar-pbo2':'pbo','network-academy':'netpro'})[pkg.name];
if(!course)throw new Error('Unknown Academy course: '+pkg.name);
await mkdir(path.join(root,'academy-core'),{recursive:true});
for(const f of ['theme.css','core.js'])await copyFile(path.join('src','academy-core',f),path.join(root,'academy-core',f));
async function walk(dir){for(const item of await readdir(dir,{withFileTypes:true})){const p=path.join(dir,item.name);if(item.isDirectory()){if(!['practicals','praktikum','assets','vendor','modul-07'].includes(item.name))await walk(p);continue}if(!item.name.endsWith('.html'))continue;let html=await readFile(p,'utf8');if(!/<\/head>/i.test(html)||!/<\/body>/i.test(html)||html.includes('data-academy-core'))continue;const rel=path.relative(path.dirname(p),root).split(path.sep).join('/')||'.';const prefix=/<base\s+[^>]*href=["']([^"']+)["']/i.exec(html);const base=prefix?prefix[1]:rel+'/';const link=prefix?'academy-core/':base+'academy-core/';html=html.replace(/<html(?=\s|>)/i,'<html data-academy-course="'+course+'"').replace(/<\/head>/i,'<link data-academy-core rel="stylesheet" href="'+link+'theme.css"></head>').replace(/<\/body>/i,'<script defer src="'+link+'core.js"></script></body>');await writeFile(p,html)}}
await walk(root);

/* Keep shared assets in the existing offline cache when a course has a SW. */
const shared=['academy-core/theme.css','academy-core/core.js'];
const {createHash}=await import('node:crypto');
const swPath=path.join(root,'sw.js');
let sw;
try{sw=await readFile(swPath,'utf8')}catch(error){if(error.code!=='ENOENT')throw error}
if(sw!==undefined){
  const hash=createHash('sha256');
  for(const file of shared)hash.update(await readFile(path.join(root,file)));
  // Include every precached NetPro source file, not just the shared workspace.
  if(sw.includes('const FILES=')){
    const match=/const FILES=(\[[^\n]*?\]);/.exec(sw);
    if(!match)throw new Error('Unable to read NetPro cache manifest');
    for(const entry of [...new Set(JSON.parse(match[1]))].sort()){
      const file=entry.endsWith('/')?entry+'index.html':entry;
      hash.update(entry);hash.update(await readFile(path.join(root,file)));
    }
  }
  hash.update(sw);
  const version=hash.digest('hex').slice(0,12);
  if(sw.includes("const CORE = ")){
    sw=sw.replace(/const CORE = (\[[^\n]*?\])\.map/,(_,list)=>'const CORE = '+JSON.stringify([...new Set([...JSON.parse(list),...shared])])+'.map');
    sw=sw.replace(/const CACHE_NAME = '([^']+)'/,(_,key)=>"const CACHE_NAME = '"+key+"-unified-"+version+"'");
    sw=sw.replace("url.pathname.includes('/assets/')","(url.pathname.includes('/assets/') || url.pathname.includes('/academy-core/'))");
  }else if(sw.includes('const FILES=')){
    sw=sw.replace(/const FILES=(\[[^\n]*?\]);/,(_,list)=>'const FILES='+JSON.stringify([...new Set([...JSON.parse(list),...shared.map(f=>'./'+f)])])+';');
    sw=sw.replace(/const CACHE='([^']+)'/,(_,key)=>"const CACHE='"+key+"-unified-"+version+"'");
  }else throw new Error('Unsupported service worker; explicitly integrate shared core caching');
  if(!shared.every(f=>sw.includes(f)))throw new Error('Shared assets missing from offline precache');
  await writeFile(swPath,sw);
}
