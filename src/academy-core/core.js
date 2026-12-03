/* Academy shared core v1: cross-course navigation; no storage or runtime changes. */
(()=>{'use strict';
if(document.querySelector('.academy-unified-tools'))return;
const courses=[['Algorithm Academy','https://jxxzy.github.io/algoritima1.github.io/'],['PBO II Learning Studio','https://jxxzy.github.io/pbo-ll.github.io/'],['Network Academy','https://jxxzy.github.io/netpro.github.io/']];
const root=document.createElement('div');root.className='academy-unified-tools';
const button=document.createElement('button');button.type='button';button.textContent='Academy';button.setAttribute('aria-haspopup','dialog');
const dialog=document.createElement('dialog');dialog.setAttribute('aria-label','Pilih mata kuliah');
const title=document.createElement('h2');title.textContent='Learning Academy';
const nav=document.createElement('nav');nav.setAttribute('aria-label','Mata kuliah');
for(const [name,url] of courses){const a=document.createElement('a');a.textContent=name;a.href=url;nav.append(a)}
const close=document.createElement('button');close.type='button';close.textContent='Tutup';
dialog.append(title,nav,close);root.append(button,dialog);document.body.append(root);
button.addEventListener('click',()=>dialog.showModal());close.addEventListener('click',()=>dialog.close());dialog.addEventListener('close',()=>button.focus());
})();