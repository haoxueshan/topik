// Run the same layout functions as the learning page; no production writes.
const fs=require('node:fs'),path=require('node:path'),vm=require('node:vm'),os=require('node:os');

const root=path.resolve(__dirname,'..'), stage=process.argv[2];
const out=fs.mkdtempSync(path.join(os.tmpdir(),'topik-preview-'));
const tests=[];
const ctx=vm.createContext({EXAM:{},addTest:t=>tests.push(t),pad2:n=>String(n).padStart(2,'0')});
ctx.window=ctx;
for(const f of ['data/levels.js','data/keys.js','data/tests.js','data/trans.js','exam.js','regions.js']){
 const src=stage && f==='data/tests.js'?path.join(stage,'tests.js'):path.join(root,'app',f);
 vm.runInContext(fs.readFileSync(src,'utf8'),ctx);
}
ctx.EXAM.load();
let count=0,parts=0,issues=0;
let html='<!doctype html><meta charset="utf-8"><title>TOPIK 裁图预览</title><style>body{max-width:820px;margin:auto;background:#eef2f6}details{padding:10px;border-bottom:1px solid #ccc}summary{cursor:pointer}div{overflow:hidden;position:relative;margin:6px 0}img{position:absolute;width:100%}img{display:block;top:0;left:0}summary{cursor:pointer}details[data-warn=true] summary{color:#b63304}body.only details[data-warn=false]{display:none}</style><h1>TOPIK 题图检查</h1><label><input type="checkbox" onchange="document.body.classList.toggle(&quot;only&quot;,this.checked)">只看需复核题目</label>';
for(const t of tests)for(const it of t.items){
 const key=t.id+'-'+it.part+'-'+it.label;
 const paper=ctx.regions({t,it}),script=it.part==='L'?ctx.regions({t,it},true):[];
 if(t.level==='I' && it.part==='R' && [83,91,96,102].includes(t.n)){
   const group=ctx.TOPIK_TESTS[t.id].groups.R.find(g=>g[0]===40);
   const main=paper.find(a=>!a.instruction);
   if(group && +it.label===39 && main.page===group[2] && main.bottom>group[3])throw Error(key+' contains question 40');
   if(group && +it.label===40 && (main.page!==group[2] || main.bottom-main.top<t.docs[main.doc].h/3))
     throw Error(key+' missing image or choices');
 }
 const areas=paper.concat(script);
 let warn=!paper.length || (it.part==='L'&&!script.length) || areas.length>8 || !!it.tip;
 let imgs='';
 for(const a of areas){
   const info=t.docs[a.doc],size=info.pageSizes?.[a.page]||[info.w,info.h];
   const rel=path.join('papers',String(t.n),t.level,'img',a.doc+'-'+String(a.page+1).padStart(2,'0')+'.jpg');
   const src=stage&&fs.existsSync(path.join(stage,rel))?path.join(stage,rel):path.join(root,rel);
   if(!fs.existsSync(src)||!(a.top>=0&&a.top<a.bottom&&a.bottom<=info.h&&a.page>=0&&a.page<info.pages))throw Error(key);
   if(!a.instruction && a.bottom-a.top<100)warn=true;
   parts++;
   // Keep the preview usable when the project and the temporary folder are on different drives.
   const dest=path.join(out,rel);
   if(!fs.existsSync(dest)){
     fs.mkdirSync(path.dirname(dest),{recursive:true});
     fs.copyFileSync(src,dest);
   }
   imgs+='<div style="padding-bottom:'+((a.bottom-a.top)*size[1]/info.h/size[0]*100)+'%"><img data-src="'+rel.split(path.sep).join('/')+'" style="transform:translateY(-'+a.top/info.h*100+'%)"></div>';
 }
 if(warn)issues++;
 count++;
 html+='<details data-warn="'+warn+'" id="'+key+'"><summary>'+key+(warn?' · 需复核':'')+'</summary>'+imgs+'</details>';
}
html+='<script>for(const d of document.querySelectorAll("details"))d.ontoggle=()=>{if(d.open)for(const i of d.querySelectorAll("img"))if(!i.src)i.src=i.dataset.src}</script>';
fs.writeFileSync(path.join(out,'preview.html'),html);
console.log({count,parts,issues,out});
