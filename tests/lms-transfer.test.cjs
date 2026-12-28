const test=require('node:test');
const assert=require('node:assert/strict');
const vm=require('node:vm');
const fs=require('node:fs');
const path=require('node:path');
const source=fs.readFileSync(path.join(__dirname,'../lms-sync.js'),'utf8');
const azure='https://netpro-messenger-1798436164.indonesiacentral.cloudapp.azure.com';
const publicOrigin='https://jxxzy.github.io';
function setup(cloud,initial={},unauthorized=false){
 const elements=new Map(),events=new Map(),posts=[],writes=[],redirects=[];
 class Element{
  constructor(tag){this.tag=tag;this.children=[]}
  set id(v){this._id=v;elements.set(v,this)} get id(){return this._id}
  append(...nodes){this.children.push(...nodes)} prepend(...nodes){this.children.unshift(...nodes)}
  remove(){this.removed=true}
 }
 const content=new Element('main');elements.set('content',content);
 const document={createElement:t=>new Element(t),getElementById:id=>elements.get(id),addEventListener(){}};
 const popup={closed:false,postMessage:(data,origin)=>posts.push({data,origin})};
 const location={origin:cloud?azure:publicOrigin,host:cloud?new URL(azure).host:'jxxzy.github.io',pathname:cloud?'/lms/pertemuan-01/':'/netpro.github.io/pertemuan-01/',hash:cloud?'#sync=12345678-1234-1234-1234-123456789012':'',search:'',replace:u=>redirects.push(u)};
 const entries=Object.entries({'netpro.done':[1],'netpro.theme':'dark'});
 const localStorage={length:entries.length,key:i=>entries[i][0],getItem:k=>JSON.stringify(entries.find(e=>e[0]===k)?.[1]),setItem(){}};
 const window={opener:cloud?popup:null,open:()=>popup,addEventListener:(t,fn)=>events.set(t,fn),removeEventListener:(t,fn)=>{if(events.get(t)===fn)events.delete(t)}};
 const fetch=async(url,opts={})=>{
  if(unauthorized)return {ok:false,status:401,json:async()=>({error:'Login diperlukan'})};
  if(opts.method==='POST'){const body=JSON.parse(opts.body);writes.push(body);return {ok:true,json:async()=>({revision:1})}}
  return {ok:true,json:async()=>({user:{id:7,username:'student'},items:initial})};
 };
 const context={window,document,location,localStorage,fetch,URL,URLSearchParams,Blob,crypto:{randomUUID:()=> '12345678-1234-1234-1234-123456789012'},history:{replaceState(){}},setTimeout:()=>1,clearTimeout(){},setInterval:()=>2,clearInterval(){},confirm:()=>true};
 vm.runInNewContext(source,context);
 const find=(node,t)=>node.textContent===t?node:node.children?.map(n=>find(n,t)).find(Boolean);
 return {window,content,posts,writes,redirects,popup,events,find,dispatch:e=>events.get('message')?.(e)};
}
test('public transfer checks origin and popup source',async()=>{
 const p=setup(false);await p.window.NetProLMS.ready;p.window.NetProLMS.mount();
 p.find(p.content,'Kirim progres lokal ke Azure').onclick();
 const data={type:'netpro-lms-ready',nonce:'12345678-1234-1234-1234-123456789012'};
 p.dispatch({origin:'https://evil.example',source:p.popup,data});assert.equal(p.posts.length,0);
 p.dispatch({origin:azure,source:{},data});assert.equal(p.posts.length,0);
 p.dispatch({origin:azure,source:p.popup,data});assert.equal(p.posts.length,1);assert.equal(p.posts[0].origin,azure);
});
test('cloud waits for confirmation and preserves existing keys',async()=>{
 const p=setup(true,{'netpro.theme':{value:'light',revision:2}});await p.window.NetProLMS.ready;p.window.NetProLMS.mount();
 const data={type:'netpro-lms-data',nonce:'12345678-1234-1234-1234-123456789012',data:{'netpro.done':[1],'netpro.theme':'dark'}};
 p.dispatch({origin:publicOrigin,source:p.popup,data});assert.equal(p.writes.length,0);
 await p.find(p.content,'Konfirmasi impor progres').onclick();
 assert.equal(p.writes.length,1);assert.equal(p.writes[0].key,'netpro.done');assert.equal(p.writes[0].uid,7);
});
test('expired session keeps the transfer fragment and lesson route',async()=>{
 const p=setup(true,{},true);assert.equal(await p.window.NetProLMS.ready,false);
 assert.equal(p.redirects[0],'/?next=lms&route=pertemuan-01%2F#sync=12345678-1234-1234-1234-123456789012');
});
