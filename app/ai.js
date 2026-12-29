'use strict';

function readingHint(form, changedOnly=false) {
  if(typeof koreanReading!=='function') return '';
  const sound=koreanReading(form);
  if(!sound || (changedOnly && sound===form.trim())) return '';
  return `<span class="reading" lang="ko" title="参考读音">[${esc(sound)}]</span>`;
}

function wordsHeading(title) {
  const hint=typeof koreanReading==='function'?'方括号内为参考读音':'读音文件未加载，请刷新页面';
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

function pointExplanation(kind, data) {
  const line=(title,value)=>value ? `<p><b>${title}</b>${esc(value)}</p>` : '';
  function table(title,headers,rows) {
    if(!rows?.length) return '';
    return `<h4>${title}</h4><div class="scroll-table"><table><thead><tr>
      ${headers.map(x=>`<th>${x}</th>`).join('')}</tr></thead><tbody>
      ${rows.map(r=>'<tr>'+r.map(x=>`<td>${esc(x)}</td>`).join('')+'</tr>').join('')}
      </tbody></table></div>`;
  }
  const grammar=kind==='grammar';
  if(!data?.examples?.length) throw new LessonError('详细讲解不完整，请重试。');
  return (grammar ? table('接续规则',['接续类型','接续方式','示例'],data.rules) : '')
    + line('变形过程',data.change)
    + (grammar ? line('结构拆解',data.parts)+line('使用场景及注意事项',data.usage)
       : line('不规则变化',data.irregular)+table('常见搭配',['韩语搭配','中文含义'],data.pairs))
    + '<h4>拓展例句</h4>'+data.examples.map(([ko,zh])=>
        `<p lang="ko">${esc(ko)}<span class="gloss" lang="zh-CN">${esc(zh)}</span></p>`).join('')
    + table(grammar?'易混语法辨析':'近义词辨析',[grammar?'语法':'词汇','中文含义','使用区别'],data.compare)
    + (grammar ? line('TOPIK 常见考点',data.test) : line('反义词',data.antonym)+line('自他动词',data.voice));
}

function lessonView({notes,details={}}, request) {
  const section=document.createElement('section');
  section.innerHTML=`<div class="lesson-actions"><button>全部展开</button><button>全部收起</button></div>
    ${wordsHeading('重点词汇')}
    <div class="scroll-table"><table class="words"><thead><tr>
    <th>原文形式</th><th>基本形</th><th>词性</th><th>本题含义</th><th>常见搭配</th>
    </tr></thead><tbody></tbody></table></div><h3>核心语法</h3>`;
  const toggles=[];
  // Expand-all queues one request at a time. Skip closed rows and abandoned questions.
  let queue=Promise.resolve();
  function onOpen(kind,row,index,body,isOpen) {
    let pending=false, ready=false;
    function load() {
      if(pending || ready || !isOpen()) return;
      const saved=details[kind+':'+index];
      if(saved) {
        body.innerHTML=pointExplanation(kind,saved);
        ready=true;
        return;
      }
      pending=true;
      body.textContent='等待生成…';
      queue=queue.then(async()=>{
        try {
          if(!body.isConnected || !isOpen()) return;
          body.textContent='正在生成详细讲解…';
          const result=await askAI('/api/explain',{...request,detail:{kind,row}});
          if(!body.isConnected) return;
          body.innerHTML=pointExplanation(kind,result.detail);
          ready=true;
        } catch(e) {
          body.innerHTML=`<span class="wrong">${esc(lessonMessage(e))}</span><button>重试</button>`;
          $('button',body).onclick=load;
        } finally {pending=false;}
      });
    }
    return load;
  }

  const tbody=$('tbody',section);
  notes.words.forEach((row,i)=>{
    const tr=tbody.insertRow(), more=tbody.insertRow(), cell=more.insertCell();
    tr.className='word-row';
    tr.innerHTML=`<td><button aria-expanded="false" lang="ko"><span>${esc(row[0])}${readingHint(row[0])}</span></button></td>`
      +`<td lang="ko">${esc(row[1])}${row[1]===row[0]?'':readingHint(row[1],true)}</td>`
      +row.slice(2).map(x=>`<td>${esc(x)}</td>`).join('');
    more.hidden=true;
    cell.colSpan=5;
    cell.className='point-detail';
    const button=$('button',tr);
    const load=onOpen('word',row,i,cell,()=>!more.hidden);
    function toggle(open) {
      more.hidden=!open;
      button.setAttribute('aria-expanded',String(open));
      if(open) load();
    }
    tr.onclick=()=>toggle(more.hidden);
    toggles.push(toggle);
  });
  notes.grammar.forEach((row,i)=>{
    const [name,meaning,source,quote,target,translation]=row;
    const item=document.createElement('details');
    item.className='grammar';
    const highlighted=quote.split(target).map(esc).join(`<mark>${esc(target)}</mark>`);
    item.innerHTML=`<summary><strong>${esc(name)}</strong> ${esc(meaning)}
      <span class="quotation"><small>${esc(source)}</small> <span lang="ko">${highlighted}</span></span>
      <span class="gloss">${esc(translation)}</span></summary><div class="point-detail"></div>`;
    section.append(item);
    item.ontoggle=onOpen('grammar',row,i,$('.point-detail',item),()=>item.open);
    toggles.push(open=>{item.open=open;});
  });
  const [expand,collapse]=section.querySelectorAll('.lesson-actions button');
  expand.onclick=()=>toggles.forEach(toggle=>toggle(true));
  collapse.onclick=()=>toggles.forEach(toggle=>toggle(false));
  return section;
}

function explanation(notes, request, health, summary) {
  const panel=document.createElement('article');
  notes.append(panel);
  panel.innerHTML=`<div class="line"><h3>知识点解析</h3><button>生成解析</button></div>
    <div class="content"><div role="status"></div><div class="lesson-body"></div></div>`;
  const button=$('button',panel), content=$('.content',panel);
  const body=$('.lesson-body',panel), status=$('[role=status]',panel);
  let started=false, lastLesson=null, failed=false;
  const action=()=>lastLesson?'重新生成解析':failed?'重试加载':'生成解析';
  function show(visible, manual=false) {
    content.hidden=!visible;
    button.textContent=visible ? action() : '查看重点总结';
    if(!visible) $('.lesson-actions button:last-child',body)?.click();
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
    const cacheOnly=!refresh && (!health.ai || (!health.auto && !manual));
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
        if(offline) body.innerHTML=formatNotes(offline,true);
        else body.textContent=health.ai?'自动解析已关闭。':'暂无缓存。配置 AI 后可生成重点词汇与核心语法。';
      } else throw new LessonError('解析内容为空，请重试。');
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
  button.onclick=()=>content.hidden ? show(true,true) : load(!!lastLesson || !failed,true);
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
