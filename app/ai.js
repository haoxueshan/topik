'use strict';

function readingHint(form, changedOnly=false) {
  if(typeof koreanReading!=='function') return '';
  const sound=koreanReading(form);
  if(!sound || (changedOnly && sound===form.trim())) return '';
  const action=sound!==form.trim()?` data-sound="${esc(form)}" role="button" tabindex="0"`:'';
  return `<span class="reading" lang="ko" title="参考读音"${action}>[${esc(sound)}]</span>`;
}

function explainReading(e) {
  const hint=e.target.closest?.('[data-sound]');
  if(!hint || (e.type==='keydown' && !['Enter',' '].includes(e.key)))return;
  e.stopPropagation();e.preventDefault();
  const form=hint.dataset.sound;
  const {sound,steps,variants}=koreanReading.analyze(form);
  modal(`<h3>${esc(form)} → [${esc(sound)}]</h3>
    ${steps.map(s=>`<p><b>${esc(s.rule)}</b><br>${esc(s.before)} → ${esc(s.after)} ${esc(s.pair)}</p>`).join('')}
    ${variants.length?'<p>也可读作 '+variants.map(x=>'['+esc(x)+']').join('、')+'</p>':''}
    <small>本地规则推算，省略长音。复合词和跨词连读请结合原声。</small>
    <div class="acts"><button class="btn" data-v="ok">关闭</button></div>`);
}
document.addEventListener('click',explainReading,true);
document.addEventListener('keydown',explainReading,true);

function wordsHeading(title) {
  const hint=typeof koreanReading==='function'?'方括号内为参考读音，汉字以简体显示':'读音文件未加载，请刷新页面';
  return `<div class="line words-heading"><h3>${title}</h3><small>${hint}</small></div>`;
}

// Only headings, bold, paragraphs and tables. Model output is never inserted as raw HTML.
function formatNotes(text, study=false) {
  const inline = s => esc(s).replace(/\*\*(.+?)\*\*/g,'<strong>$1</strong>');
  const rows=text.trim().split(/\r?\n/);
  const cells=s=>s.trim().replace(/^\||\|$/g,'').split('|');
  let html='', vocabulary=false;
  for(let i=0;i<rows.length;i++) {
    const s=rows[i].trim();
    if (s.includes('|') && /^\|?\s*:?-{2,}/.test(rows[i+1]?.trim() || '')) {
      const headers=cells(s);
      const words=study && (vocabulary || /原文形式|韩语基本形/.test(headers[0]));
      const five=words && headers.length===5 && headers[1].includes('基本形');
      html+='<div class="scroll-table"><table'+(five?' class="words"':'')+'><thead><tr>'
        +headers.map(x=>'<th>'+inline(x)+'</th>').join('')+'</tr></thead><tbody>';
      i++;
      while(rows[i+1]?.includes('|')) {
        const row=cells(rows[++i]);
        html+='<tr>'+row.map((x,column)=>{
          const annotate=words && (column===0 || (five && column===1 && x.trim()!==row[0].trim()));
          const hint=annotate ? readingHint(x.replace(/\*\*/g,''),column===1) : '';
          return '<td>'+inline(x)+hint+'</td>';
        }).join('')+'</tr>';
      }
      html+='</tbody></table></div>';
    } else if (/^#+ /.test(s)) {
      vocabulary=study && s.includes('词汇');
      const title=inline(s.replace(/^#+ /,''));
      html+=vocabulary ? wordsHeading(title) : '<h3>'+title+'</h3>';
    } else if(s) html+='<p>'+inline(s.replace(/^[-*]\s+/,'• '))+'</p>';
  }
  return html;
}
class LessonError extends Error {}
class LessonInterrupted extends LessonError {}
function lessonMessage(e) {
  return e instanceof LessonError ? e.message : '解析暂时不可用，请稍后重试。';
}

async function askAI(url, request, signal) {
  let response, text;
  try {
    response=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(request),signal});
    text=await response.text();
  } catch {
    throw new LessonInterrupted('与解析服务的连接中断，请检查网络后重试。');
  }
  let data;
  try {data=JSON.parse(text);}
  catch {
    if([408,502,503,504].includes(response.status)) {
      throw new LessonInterrupted(`网关未返回有效数据（HTTP ${response.status}），请稍后重试。`);
    }
    throw new LessonError('解析服务没有返回有效数据，请稍后重试。');
  }
  if(!response.ok) {
    const message=typeof data?.detail==='string' && /[\u4e00-\u9fff]/.test(data.detail)
      ? data.detail : '解析请求失败，请检查服务配置后重试。';
    throw new LessonError(message);
  }
  if (!data || typeof data!=='object') throw new LessonError('解析内容为空，请重试。');
  return data;
}

const originNames={native:'固有词',sino_korean:'汉字词',loanword:'外来词',hybrid:'混合词',unknown:'词源待确认',missing:'词源待补充'};
function originType(entry){
  return !entry?'missing':Object.prototype.hasOwnProperty.call(originNames,entry.type)?entry.type:'unknown';
}
// The old model sometimes returned a same-length but shifted origins array.
// Match both lemma and sense. Never rewrite the cached rows or verification status.
const originReadings = new Map([
  ['건성|敷衍、漫不经心', ['native',null]],
  ['강도|强度', ['sino_korean','強度']],
  ['산성|酸性', ['sino_korean','酸性']],
  ['치아|牙齿', ['sino_korean','齒牙']],
  ['보호막|保护膜', ['sino_korean','保護膜']],
  ['칫솔질|刷牙', ['hybrid','齒 + 솔 + 질']],
  ['자극하다|刺激', ['hybrid','刺戟 + 하다']],
  ['손상되다|受损', ['hybrid','損傷 + 되다']],
  ['최소|最少', ['sino_korean','最少']],
  ['대신|代替、反而', ['sino_korean','代身']],
  ['부여하다|授予、赋予', ['hybrid','附與 + 하다']],
  ['기술력|技术力', ['sino_korean','技術力']],
  ['취지|宗旨、意图', ['sino_korean','趣旨']],
  ['비일비재|层出不穷、屡见不鲜', ['sino_korean','非一非再']],
  ['역설하다|强调、力言', ['hybrid','力說 + 하다']],
  ['저해하다|妨碍、阻碍', ['hybrid','沮害 + 하다']]
]);
function displayOrigin(entry,lemma,meaning){
  if(!entry || entry.status==='dictionary_verified')return entry;
  const correction=originReadings.get(lemma+'|'+meaning);
  if(!correction || (entry.type===correction[0] && entry.original===correction[1]))return entry;
  return {type:correction[0],original:correction[1]};
}
function originBadge(entry){
  const type=originType(entry);
  const original=['native','missing','unknown'].includes(type)?'':[type==='loanword'?entry.original:simplifiedHanja(entry.original),entry.language].filter(x=>typeof x==='string').join(' · ');
  const status=entry?.status==='dictionary_verified'?'词典核实':entry?.status==='ai_inferred'?'AI 推断':'';
  return `<span class="origin origin-${type}" title="${status}">${originNames[type]}</span>${original?'<span class="etym">'+esc(original)+'</span>':''}`;
}
function pointExplanation(kind, data, entry) {
  const line=(title,value)=>value ? `<p><b>${title}</b>${esc(simplifiedHanja(value))}</p>` : '';
  function table(title,headers,rows) {
    if(!rows?.length) return '';
    return `<h4>${title}</h4><div class="scroll-table"><table><thead><tr>
      ${headers.map(x=>`<th>${x}</th>`).join('')}</tr></thead><tbody>
      ${rows.map(r=>'<tr>'+r.map(x=>`<td>${esc(simplifiedHanja(x))}</td>`).join('')+'</tr>').join('')}
      </tbody></table></div>`;
  }
  const grammar=kind==='grammar';
  if(!data?.examples?.length) throw new LessonError('详细讲解不完整，请重试。');
  const examples='<h4>例句</h4>'+data.examples.map(([ko,zh])=>
    `<p lang="ko">${esc(ko)}<span class="gloss" lang="zh-CN">${esc(simplifiedHanja(zh))}</span></p>`).join('');
  if(grammar)return table('接续规则',['接续类型','接续方式','示例'],data.rules)
    +line('变形过程',data.change)+line('结构拆解',data.parts)+line('使用场景及注意事项',data.usage)
    +examples+table('易混语法辨析',['语法','中文含义','使用区别'],data.compare)+line('TOPIK 常见考点',data.test);

  // A corrected origin must not be followed by the old, mismatched Hanja breakdown.
  const detail=data.originDetail;
  const o=entry && (detail?.type!==entry.type || detail?.original!==entry.original)?null:detail;
  const parts=(Array.isArray(o?.components)?o.components:[]).map(p=>[p.ko,[p.original,originNames[p.type]].filter(Boolean).join(' · '),[p.meaning,p.role].filter(Boolean).join(' · ')]);
  const extra=table('构词分析',['读音','原语','字义与作用'],parts)
    +line('原语含义',o?.originalMeaning)+line('用法',o?.usageNote)+line('常见简称',o?.abbreviation)
    +line('不规则变化',data.irregular)+table('常见搭配',['韩语搭配','中文含义'],data.pairs)
    +table('关联词',['韩语','原语','中文义'],(Array.isArray(o?.related)?o.related:[]).map(r=>r.map(x=>x||'—')))
    +table('近义词辨析',['词汇','中文含义','使用区别'],data.compare)
    +line('反义词',data.antonym)+line('自他动词',data.voice);
  const more=extra?`<details class="word-more"><summary>更多用法与拓展</summary>${extra}</details>`:'';
  return line('变形过程',data.change)+examples+more;
}

function analysisMode(health={}) {
  return localStorage.getItem('topik.analysisMode') ||
    (localStorage.getItem('topik.autoSummary')==='off'||health.auto===false && health.ai?'manual':'auto');
}
function lessonView({notes,details={},source='',legacyTable=false}, request) {
  const section=document.createElement('section');
  section.innerHTML=`<div class="line words-heading word-bar">
    <h3>${notes.words.length?'重点词汇':'核心语法'}</h3>
    ${notes.words.length?'<button class="word-help" aria-label="读音和词源说明"><span>i</span></button>':''}
    <div class="lesson-actions"><button>全部展开</button><button hidden>全部收起</button></div></div>
    <div class="origin-filter" role="group" aria-label="按词源筛选"></div>
    <div class="scroll-table"><table class="words vocab"><thead><tr>
    <th>原文形式</th><th>基本形</th><th>词性</th><th>来源及原语</th><th>本题含义</th><th>常见搭配</th>
    </tr></thead><tbody></tbody></table></div>
    ${notes.words.length && notes.grammar.length?'<h3>核心语法</h3>':''}`;
  const help=$('.word-help',section);
  if(help)help.onclick=()=>modal(`<h3>读音和词源</h3>
    <p>方括号内是参考读音。点带下划线的读音可查看音变。</p>
    <p>词源标签旁的汉字按简体显示，表示原语。本题释义按语境给出。</p>
    <p>点词条可查看搭配或加入生词本。${legacyTable?'此词表保留原有讲解。':'已有详解直接显示，手动生成详解会调用 AI。'}</p>
    <div class="acts"><button class="btn" data-v="ok">知道了</button></div>`);
  const toggles=[];
  const [expand,collapse]=section.querySelectorAll('.lesson-actions button');
  function syncActions(){
    const anyClosed=$('.word-row:not([hidden]) button[aria-expanded=false],.grammar:not([open])',section);
    expand.hidden=!anyClosed;
    collapse.hidden=!!anyClosed;
  }
  // Opening rows and expanding the table never spends tokens.
  let queue=Promise.resolve();
  function onOpen(kind,row,index,body,isOpen) {
    let pending=false, ready=false;
    function present(data){
      body.innerHTML=pointExplanation(kind,data,kind==='word'?entries[index]:null);
      body.classList.add('has-detail');
      ready=true;
    }
    function load(manual=false) {
      if(pending || ready || !isOpen()) return;
      const saved=details[kind+':'+index];
      if(saved) return present(saved);
      if(!manual || analysisMode()==='cache'){
        if(analysisMode()==='cache')body.textContent='未缓存详解';
        else {
          body.innerHTML='<button class="generate-detail">生成 AI 详解</button>';
          $('button',body).onclick=()=>load(true);
        }
        return;
      }
      pending=true;
      body.textContent='等待生成…';
      queue=queue.then(async()=>{
        try {
          if(!body.isConnected || !isOpen()) return;
          body.textContent='正在生成详细讲解…';
          const result=await askAI('/api/explain',{...request,detail:{kind,row,origin:kind==='word'?notes.wordOrigins?.[index]:undefined}});
          if(!body.isConnected) return;
          present(result.detail);
          details[kind+':'+index]=result.detail;
        } catch(e) {
          if(!body.isConnected)return;
          const reason=lessonMessage(e);
          if(kind==='grammar'){
            body.innerHTML=`<span class="wrong">${esc(reason)}</span><button>重试</button>`;
            $('button',body).onclick=()=>load(true);
            return;
          }
          body.innerHTML=`<button class="wrong detail-error" aria-label="详解未生成，查看原因">详解未生成</button>
            <button class="detail-retry">重试</button>`;
          $('.detail-error',body).onclick=()=>modal(`<h3>详解未生成</h3><p>${esc(reason)}</p>
            <div class="acts"><button class="btn" data-v="ok">关闭</button></div>`);
          $('.detail-retry',body).onclick=()=>load(true);
        } finally {pending=false;}
      });
    }
    return load;
  }

  const tbody=$('tbody',section);
  const entries=[];
  const rows=[];
  notes.words.forEach((row,i)=>{
    const tr=tbody.insertRow(), more=tbody.insertRow(), cell=more.insertCell();
    const [form,lemma,pos,meaning,pair]=row;
    tr.className='word-row';
    tr.innerHTML=`<td class="word-form"><button aria-expanded="false" lang="ko"><span>${esc(form)}</span></button>${readingHint(form)}</td>
      <td class="word-base"><span class="lemma${lemma===form?' same':''}" lang="ko">${esc(lemma)}${lemma===form?'':readingHint(lemma,true)}</span><span class="mobile-pos">${esc(pos)}</span></td>
      <td class="word-pos">${esc(pos)}</td><td class="word-origin"></td>
      <td class="word-meaning">${esc(meaning)}</td><td class="word-pair" lang="ko">${esc(pair)}</td>`;
    rows.push({tr,more});
    more.hidden=true;
    cell.colSpan=$('thead tr',section).cells.length;
    cell.className='point-detail';
    const button=$('button',tr);
    cell.innerHTML='<div class="word-extra"><div class="detail-body" aria-live="polite"></div></div>';
    const load=legacyTable?null:onOpen('word',row,i,$('.detail-body',cell),()=>!more.hidden && !tr.hidden);
    $('.word-extra',cell).append(studyBook.button('word',row,request.key,()=>entries[i],source));
    function toggle(open) {
      if(tr.hidden && open)return;
      more.hidden=!open;
      tr.classList.toggle('is-open',open);
      button.setAttribute('aria-expanded',String(open));
      if(open && load) load();
    }
    tr.onclick=()=>{
      toggle(more.hidden);
      syncActions();
      if(more.hidden)return;
      // Keep the opened actions above the fixed navigation without losing the word.
      const top=$('.lesson header')?.getBoundingClientRect().bottom||0;
      const bottom=$('.lesson footer')?.getBoundingClientRect().top||innerHeight;
      const shift=Math.min(tr.getBoundingClientRect().top-top-8,more.getBoundingClientRect().bottom-bottom+8);
      if(shift>0)window.scrollBy(0,shift);
    };
    toggles.push(toggle);
  });
  const filter=$('.origin-filter',section);
  if(!rows.length){
    filter.hidden=true;
    $('.scroll-table',section).hidden=true;
  }
  section.updateOrigins=items=>{
    notes.wordOrigins=items;
    rows.forEach((r,i)=>{
      const row=notes.words[i], entry=displayOrigin(items?.[i],row[1],row[3]);
      entries[i]=entry;
      r.type=originType(entry);
      const note=entry?.status==='ai_inferred'?'AI 推断':entry?.status==='dictionary_verified'?'词典核实':'';
      $('.word-origin',r.tr).innerHTML=originBadge(entry)+(note?'<small>'+note+'</small>':'');
      const original=$('.etym',r.tr);
      if(original?.textContent===row[3])original.classList.add('same');
    });
    const selected=$('[aria-pressed=true]',filter)?.dataset.origin;
    filter.replaceChildren();
    $('.word-count',section)?.remove();
    filter.hidden=!rows.length;
    for(const [type,label] of Object.entries({all:'全部',...originNames,unknown:'待确认',missing:'待补充'})){
      const count=rows.filter(r=>type==='all'||r.type===type).length;
      if(!count)continue;
      const btn=document.createElement('button');
      btn.innerHTML=label+' <span>'+count+'</span>';
      btn.dataset.origin=type;
      btn.setAttribute('aria-pressed',String(type==='all'));
      btn.onclick=()=>{
        for(const el of filter.children)el.setAttribute('aria-pressed',String(el===btn));
        for(const r of rows){
          r.tr.hidden=type!=='all' && r.type!==type;
          r.more.hidden=r.tr.hidden || $('button',r.tr).getAttribute('aria-expanded')!=='true';
        }
        syncActions();
      };
      filter.append(btn);
    }
    if(rows.length && filter.childElementCount===2){
      filter.hidden=true;
      const total=document.createElement('span');
      total.className='word-count';
      total.textContent=rows.length;
      $('.word-bar h3',section).after(total);
    }
    const current=Array.from(filter.children).find(btn=>btn.dataset.origin===selected);
    if(selected)(current || filter.firstElementChild)?.click();
  };
  section.updateOrigins(notes.wordOrigins);
  notes.grammar.forEach((row,i)=>{
    const [name,meaning,source,quote,target,translation]=row;
    const item=document.createElement('details');
    item.className='grammar';
    const highlighted=quote.split(target).map(esc).join(`<mark>${esc(target)}</mark>`);
    item.innerHTML=`<summary><strong>${esc(name)}</strong> ${esc(meaning)}
      <span class="quotation"><small>${esc(source)}</small> <span lang="ko">${highlighted}</span></span>
      <span class="gloss">${esc(translation)}</span></summary><div class="point-detail"></div>`;
    section.append(item);
    item.append(studyBook.button('grammar',row,request.key,null,source,()=>details['grammar:'+i]));
    const load=onOpen('grammar',row,i,$('.point-detail',item),()=>item.open);
    item.ontoggle=()=>{load();syncActions();};
    toggles.push(open=>{item.open=open;});
  });
  for(const control of [expand,collapse])control.onclick=()=>{
    toggles.forEach(toggle=>toggle(control===expand));
    syncActions();
  };
  return section;
}

function addOriginsControl(body,result,request){
  const rows=result.notes?.words;
  const entries=result.notes?.wordOrigins || result.wordOrigins;
  const legacy=rows?[]:$$('table',body).filter(t=>/原文形式|韩语基本形/.test(t.rows[0]?.textContent));
  if(!rows?.length && !legacy.length)return;
  let offset=0;
  for(const table of legacy){
    const count=table.rows[0].cells.length;
    if(![3,5].includes(count))continue;
    const words=[];
    for(const row of table.tBodies[0].rows){
      const cells=Array.from(row.cells,cell=>cell.textContent.replace(/\[[가-힣 ·-]+\]/g,'').trim());
      if(cells.length!==count || !cells.every(Boolean))break;
      words.push(count===3?[cells[0],cells[0],'未标注',cells[1],cells[2]]:cells);
    }
    // Keep unrecognized Markdown untouched. A legacy lesson has no detail slots.
    if(!words.length || words.length!==table.tBodies[0].rows.length)continue;
    const wordOrigins=entries?.slice(offset,offset+words.length);
    offset+=words.length;
    const frame=table.parentElement, heading=frame.previousElementSibling;
    if(heading?.classList.contains('words-heading'))heading.remove();
    frame.replaceWith(lessonView({legacyTable:true,source:result.source,
      notes:{words,wordOrigins,grammar:[]}},request));
  }
  const tables=$$('section',body).filter(section=>section.updateOrigins);
  if(!tables.length || !(result.cached || result.canSupplement) || analysisMode()==='cache')return;
  const total=rows?.length || offset;
  const button=document.createElement('button');
  button.className='supplement';
  function label(items){
    const count=total-(items||[]).filter(e=>e && originType(e)!=='unknown').length;
    if(count<1){button.remove();return;}
    button.textContent='AI 补查 '+count+' 词';
    button.title='只查询未确认的词源，调用一次 AI';
    $('.lesson-actions',tables[0]).before(button);
  }
  label(entries);
  button.onclick=async()=>{
    if(button.disabled || analysisMode()==='cache')return;
    button.disabled=true;
    button.textContent='查询中…';
    try{
      const update=await askAI('/api/explain',{key:request.key,supplement:true});
      if(!button.isConnected)return;
      const items=update.wordOrigins;
      if(!Array.isArray(items) || items.length!==total)throw new LessonError('词表已变化，请刷新本题');
      let start=0;
      for(const section of tables){
        const end=start+$$('.word-row',section).length;
        section.updateOrigins(items.slice(start,end));
        start=end;
      }
      result.wordOrigins=items;
      label(items);
      toast(update.cached?'已读取缓存词源':'AI 已补充 '+update.added+' 个词源');
    }catch(e){
      label(result.notes?.wordOrigins || result.wordOrigins);
      toast(lessonMessage(e));
    }finally{button.disabled=false;}
  };
}
function explanation(notes, request, health, summary, fresh=true) {
  const panel=document.createElement('article');
  notes.append(panel);
  panel.innerHTML=`<div class="line"><h3>知识点解析</h3><button>生成解析</button></div>
    <div class="content"><div role="status"></div><div class="lesson-body"></div></div>`;
  const button=$('button',panel), content=$('.content',panel);
  const body=$('.lesson-body',panel), status=$('[role=status]',panel);
  let started=false, lastLesson=null, failed=false;
  const action=()=>analysisMode()==='cache'?'重新读取缓存':lastLesson?'重新生成解析':failed?'重试加载':'生成解析';
  function show(visible, manual=false) {
    content.hidden=!visible;
    button.textContent=visible ? action() : '查看重点总结';
    if(!visible)$$('.lesson-actions button:last-child',body).forEach(control=>control.click());
    if(visible && !started) load(false,manual);
  }
  // A disconnected POST can still finish on the server. Only check its cache,
  // never repeat a potentially billable generation in the background.
  async function recover(error) {
    status.textContent='连接中断，正在检查本题缓存…';
    const controller=new AbortController();
    const timer=setTimeout(()=>controller.abort(),12000);
    try {
      const saved=await askAI('/api/explain',{key:request.key,cacheOnly:true},controller.signal);
      if(saved.cached && (saved.notes || saved.text)) return saved;
    } catch {
      // Report the original failure if the cache cannot be reached either.
    } finally {clearTimeout(timer);}
    throw error;
  }
  async function load(refresh,manual) {
    started=true;
    button.disabled=true;
    const cacheOnly=analysisMode()==='cache'||(!refresh && !manual && (!health.ai || !health.auto || !fresh));
    if(cacheOnly)refresh=false;
    status.className='';
    status.textContent=cacheOnly?'读取缓存…':'正在生成解析，可继续做题…';
    try {
      let result, recovered=false;
      try {
        result=await askAI('/api/explain',{...request,refresh,cacheOnly});
      } catch(e) {
        if(cacheOnly || !(e instanceof LessonInterrupted) || !panel.isConnected || content.hidden) throw e;
        result=await recover(e);
        recovered=true;
      }
      if(!panel.isConnected) return;
      const lesson=result.notes || result.text;
      if(recovered && lastLesson && JSON.stringify(lesson)===JSON.stringify(lastLesson)) {
        status.textContent='连接中断，已保留上次解析，未读取到新结果。';
        return;
      }
      if(result.notes) {
        body.replaceChildren(lessonView(result,request));
      } else if(typeof result.text==='string' && result.text.trim()) {
        body.innerHTML=formatNotes(result.text,true);
      } else if(cacheOnly && result.text===null) {
        let offline='';
        if(request.key==='102-II-L-1') {
          const note=await fetch('data/102-II-L-1.md?v=20261228-3');
          if(note.ok) offline=await note.text();
        }
        if(!panel.isConnected) return;
        if(offline){body.innerHTML=formatNotes(offline,true);addOriginsControl(body,{text:offline},request);}
        else body.textContent=health.ai?'暂未缓存，可手动生成。':'暂无缓存。配置 AI 后可生成重点词汇与核心语法。';
      } else throw new LessonError('解析内容为空，请重试。');
      if(lesson)addOriginsControl(body,result,request);
      status.textContent=recovered?'连接中断，已从服务器缓存恢复本题解析。':'';
      failed=false;
      if(lesson) lastLesson=lesson;
    } catch(e) {
      status.className='wrong';
      status.textContent=lessonMessage(e);
      failed=true;
    } finally {
      button.disabled=false;
      if(!content.hidden) button.textContent=action();
    }
  }
  button.onclick=()=>content.hidden ? show(true,true) : load(!!lastLesson || (!failed && !health.ai && fresh),true);
  if(summary) summary.onchange=()=>show(summary.checked);
  show(summary ? summary.checked : localStorage.getItem('topik.autoSummary')!=='off');
}
async function reviewWriting(notes,request,button) {
  const panel=document.createElement('article');
  notes.replaceChildren(panel);
  button.disabled=true;
  panel.textContent='正在批改…';
  try {
    const result=await askAI('/api/writing/review',request);
    panel.innerHTML='<h3>AI 批改 · 评分仅供参考</h3>'+formatNotes(result.text);
  } catch(e) {panel.textContent=lessonMessage(e);}
  finally {button.disabled=false;}
}
