'use strict';
const studyBook=(()=>{
  let cards=[],categories=[],navigate,epoch=0;
  const due=(c,now=Date.now())=>!c.mastered && c.nextReviewAt<=now;
  function today(ts,now=new Date()){
    return !!ts && new Date(ts).toDateString()===now.toDateString();
  }
  const classify=name=>[
    [/다고|라고|냐고|자고|달라고/,'间接引用'],[/바람에|때문|니까|느라|길래|아서|어서/,'原因与结果'],
    [/지만|는데|더라도|반면/,'转折与对比'],[/면|거든/,'条件与假设'],[/려고|위해|도록/,'目的与意图'],
    [/때|다가|ㄴ 지|기 전|다음/,'时间与顺序'],[/것 같|모양|나 보다|듯/,'推测与判断'],[/시|드리|께/,'敬语']
  ].find(([re])=>re.test(name))?.[1]||'其他';
  function sync(data){
    cards=data.cards;categories=data.categories;
    for(const c of cards)if(c.kind==='word')c.displayOrigin=displayOrigin(c.origin,c.lemma,c.meaning);
    renderCounts();
  }
  async function refresh(){
    const id=++epoch;
    try{const data=await api('/api/notebook');if(id===epoch)sync(data);}
    catch{toast('复习数据未同步，请检查连接');}
  }
  let changes=Promise.resolve();
  function edit(op,c,extra={}){
    const request=changes.then(()=>send(op,c,extra));
    changes=request.catch(()=>{});
    return request;
  }
  async function send(op,c,extra){
    const body={op,opId:uid(),id:c?.id,revision:c?.revision,...extra};
    const res=await fetch('/api/notebook',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});
    if(!res.ok){
      await refresh();
      throw Error(res.status===409?'其他设备已修改，已重新读取':'保存失败，请刷新核对');
    }
    const result=await res.json();
    ++epoch;sync(result);
  }
  function button(kind,row,key,origin,source,detail){
    const word=kind==='word', el=document.createElement('button');
    el.className='book-add';
    const find=()=>cards.find(c=>c.kind===kind && c.sources.some(s=>s.key===key && JSON.stringify(s.row)===JSON.stringify(row)));
    const paint=()=>{
      el.textContent=find()?'已收藏 · 取消':word?'加入生词本':'收藏语法';
      el.setAttribute('aria-pressed',String(!!find()));
    };
    paint();
    el.onclick=async e=>{
      e.stopPropagation();e.preventDefault();if(el.disabled)return;
      const saved=find();
      if(saved && !await confirmBox('取消收藏？','该义项的所有来源和复习进度将一并移除。','取消收藏','保留'))return;
      el.disabled=true;
      try{
        const quote=word?(source||'').split(/[.!?。\n]/).find(x=>x.includes(row[0]))?.trim():row[3];
        if(saved)await edit('remove',saved);
        else await edit('add',null,{kind,row,key,quote,origin:typeof origin==='function'?origin():origin,pronunciation:word?koreanReading(row[0]):'',
          category:word?undefined:classify(row[0]),detail:word?undefined:detail?.()});
        toast(saved?'已取消收藏':'已加入复习');
      }catch(err){toast(err.message);}
      finally{paint();el.disabled=false;}
    };
    return el;
  }
  function renderCounts(){
    const box=$('#book-stats');
    if(!box)return;
    const now=Date.now(),date=new Date(now);
    const metrics=[
      ['今日待复习单词',cards.filter(c=>c.kind==='word'&&due(c,now)).length],
      ['今日待复习语法',cards.filter(c=>c.kind==='grammar'&&due(c,now)).length],
      ['已掌握词汇',cards.filter(c=>c.kind==='word'&&c.mastered).length],
      ['今日已完成',cards.filter(c=>today(c.lastReviewedAt,date)).length]];
    box.innerHTML=metrics.map(([name,n])=>`<div><b>${n}</b>${name}</div>`).join('');
  }
  function mount(open){
    navigate=open;
    const box=document.createElement('section');
    box.className='book-bar';
    box.innerHTML='<div id="book-stats"></div><div class="book-actions"><button class="btn" id="vocab-book">生词本</button><button class="btn" id="grammar-book">语法收藏</button><button class="btn primary" id="review-now">开始复习</button></div>';
    $('.dashboard').insertBefore(box,$('.dashboard .ai-policy'));
    $('#vocab-book').onclick=()=>list('word');
    $('#grammar-book').onclick=()=>list('grammar');
    $('#review-now').onclick=()=>review(cards.some(c=>c.kind==='grammar'&&due(c)) && !cards.some(c=>c.kind==='word'&&due(c))?'grammar':'ko');
    renderCounts();refresh();
  }
  function page(title){
    view='book';
    window.scrollTo(0,0);
    $('#app').innerHTML=`<main class="wrap notebook"><div class="line"><button class="btn" data-act="home">‹ 首页</button><h2>${title}</h2></div><section id="book-body"></section></main>`;
    return $('#book-body');
  }
  const options=values=>values.map(v=>`<option value="${esc(v)}">${esc(v)}</option>`).join('');
  function facts(c){
    return `<h3 lang="ko">${esc(c.lemma)}</h3><p>${esc(c.meaning)}</p>`+(c.kind==='word'?
      `<p>${esc(c.form)} ${c.pronunciation?'['+esc(c.pronunciation)+']':''} · ${esc(c.pos)} · ${esc(c.pair)}</p>${originBadge(c.displayOrigin)}`:
      `<p lang="ko">${esc(c.quote)}</p><p>${esc(c.translation)}</p>`+
        ['rules','examples','compare'].flatMap(k=>(c[k]||[]).map(r=>`<p>${r.map(esc).join(' · ')}</p>`)).join(''));
  }
  async function list(kind){
    const word=kind==='word';
    const box=page(word?'生词本':'语法收藏');
    await refresh();if(!box.isConnected)return;
    const groups=word?Object.values(originNames).filter(v=>v!=='词源待补充'):categories;
    const papers=[...new Set(cards.filter(c=>c.kind===kind).flatMap(c=>c.sources.map(s=>s.testId)))];
    box.innerHTML=`<div class="book-actions"><input type="search" aria-label="搜索" placeholder="韩语、中文或原语">
      <select aria-label="分类"><option value="">全部分类</option>${options(groups)}</select>
      <select aria-label="试卷"><option value="">全部试卷</option>${options(papers)}</select>
      <button class="btn">刷新</button></div><div class="book-list"></div>`;
    const [input,group,paper]=$$('input,select',box);
    const result=$('.book-list',box);
    const show=()=>{
      const query=simplifiedHanja(input.value.trim()).toLowerCase();
      result.replaceChildren();
      for(const c of cards.slice().reverse()){
        if(c.kind!==kind || (group.value && group.value!==(word?originNames[c.displayOrigin.type]:c.category)) ||
           (paper.value&&!c.sources.some(s=>s.testId===paper.value)) ||
           !simplifiedHanja([c.lemma,c.form,c.meaning,c.displayOrigin?.original,c.quote,c.pair].join(' ')).toLowerCase().includes(query))continue;
        const article=document.createElement('article');
        result.append(article);
        const source=word?c.sources.find(s=>s.quote):null;
        article.innerHTML=facts(c)+(source?`<p lang="ko">${esc(source.quote)}</p>`:'')+`<small>${c.mastered?'已掌握':'下次 '+new Date(c.nextReviewAt).toLocaleString()} · 复习 ${c.reviewCount} 次</small>
          <div class="book-actions">${word?'':'<select aria-label="语法类别">'+options(categories)+'</select>'}
          <button class="btn" data-detail>已有详解</button>
          <button class="btn" data-master>${c.mastered?'恢复复习':'标记已掌握'}</button>
          <button class="btn" data-remove>取消收藏</button></div><div class="book-details"></div>`;
        const change=async(op,extra)=>{
          try{await edit(op,c,extra);}catch(e){toast(e.message);}show();
        };
        if(!word){
          const cat=$('select',article);cat.value=c.category;
          cat.onchange=()=>change('category',{category:cat.value});
        }
        for(const s of c.sources){
          const btn=document.createElement('button');btn.className='btn';
          btn.textContent='原题 '+s.key;btn.onclick=()=>navigate(s.key);
          $('.book-actions',article).append(btn);
        }
        $('[data-remove]',article).onclick=async()=>{
          if(await confirmBox('取消收藏？','该义项的复习进度将一并移除。','移除','保留'))change('remove');
        };
        $('[data-master]',article).onclick=()=>change('master');
        $('[data-detail]',article).onclick=async()=>{
          const area=$('.book-details',article);
          if(area.childNodes.length){area.hidden=!area.hidden;return;}
          try{
            const {detail}=await api('/api/notebook/'+c.id);
            area.innerHTML=detail?pointExplanation(kind,detail,c.displayOrigin):'尚无缓存详解，可返回原题手动生成。';
          }catch{toast('读取已有详解失败');}
        };
      }
      if(!result.children.length)result.textContent='暂无匹配的收藏';
    };
    input.oninput=group.onchange=paper.onchange=show;
    $('button',box).onclick=async()=>{await refresh();show();};
    show();
  }
  async function review(mode){
    const box=page('今日复习');
    await refresh();if(!box.isConnected)return;
    box.innerHTML='<select aria-label="复习方向"><option value="ko">韩语 → 中文</option><option value="zh">中文 → 韩语</option><option value="han">汉字 → 韩语</option><option value="sentence">原句 → 词义</option><option value="grammar">语法 → 接续与用法</option></select><article></article>';
    const sel=$('select',box),area=$('article',box);
    sel.value=mode;
    sel.onchange=()=>review(sel.value);
    const next=()=>{
      const candidate=cards.filter(c=>due(c) && c.kind===(mode==='grammar'?'grammar':'word')
        && (mode!=='han'||c.displayOrigin.type==='sino_korean') && (mode!=='sentence'||c.sources.some(s=>s.quote)))
        .sort((a,b)=>a.nextReviewAt-b.nextReviewAt);
      const c=candidate[0];
      if(!c){area.innerHTML='<h3>该模式暂无到期内容</h3><button class="btn" data-act="home">返回首页</button>';return;}
      const prompt={ko:c.lemma,zh:c.meaning,han:simplifiedHanja(c.displayOrigin?.original),sentence:c.sources.find(s=>s.quote)?.quote,grammar:c.lemma}[mode];
      area.innerHTML=`<small>剩余 ${candidate.length} 项</small><h2>${esc(prompt)}</h2><button class="btn primary" data-show>显示答案</button>`;
      $('[data-show]',area).onclick=async e=>{
        e.target.disabled=true;
        if(mode==='grammar'&&!c.rules?.length){
          try{
            const {detail}=await api('/api/notebook/'+c.id);
            if(detail)Object.assign(c,{rules:detail.rules,examples:detail.examples});
          }catch{}
        }
        area.innerHTML=facts(c)+'<div class="book-actions"></div>';
        for(const [rating,label] of Object.entries({forgot:'忘记',hard:'困难',good:'记得',easy:'熟练'})){
          const btn=document.createElement('button');btn.dataset.rate=rating;btn.className='btn';btn.textContent=label;
          btn.onclick=async()=>{
            $$('button',area).forEach(b=>b.disabled=true);
            try{await edit('review',c,{rating});}catch(err){toast(err.message);}
            next();
          };
          $('.book-actions',area).append(btn);
        }
      };
    };
    next();
  }
  setInterval(renderCounts,60000);
  document.addEventListener('visibilitychange',()=>{if(!document.hidden && $('#book-stats'))refresh();});
  return {button,mount,today,refresh};
})();
