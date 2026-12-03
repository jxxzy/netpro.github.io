import { readdir, readFile, writeFile, mkdir, copyFile } from 'node:fs/promises';
import path from 'node:path';
const root=path.resolve('dist');
await mkdir(path.join(root,'academy-core'),{recursive:true});
for(const f of ['theme.css','core.js'])await copyFile(path.join('src','academy-core',f),path.join(root,'academy-core',f));
async function walk(dir){for(const item of await readdir(dir,{withFileTypes:true})){const p=path.join(dir,item.name);if(item.isDirectory()){if(!['practicals','praktikum','assets','vendor','modul-07'].includes(item.name))await walk(p);continue}if(!item.name.endsWith('.html'))continue;let html=await readFile(p,'utf8');if(!/<\/head>/i.test(html)||!/<\/body>/i.test(html)||html.includes('data-academy-core'))continue;const rel=path.relative(path.dirname(p),root).split(path.sep).join('/')||'.';const prefix=/<base\s+[^>]*href=["']([^"']+)["']/i.exec(html);const base=prefix?prefix[1]:rel+'/';const link=prefix?'academy-core/':base+'academy-core/';html=html.replace(/<\/head>/i,'<link data-academy-core rel="stylesheet" href="'+link+'theme.css"></head>').replace(/<\/body>/i,'<script defer src="'+link+'core.js"></script></body>');await writeFile(p,html)}}
await walk(root);
