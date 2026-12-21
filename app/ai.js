'use strict';
// Only headings, bold, paragraphs and tables. Model output is never inserted as raw HTML.
function formatNotes(text) {
  const inline = s => esc(s).replace(/\*\*(.+?)\*\*/g,'<strong>$1</strong>');
  const rows=text.trim().split(/\r?\n/);
  const cells=s=>s.trim().replace(/^\||\|$/g,'').split('|');
  let html='';
  for(let i=0;i<rows.length;i++) {
    const s=rows[i].trim();
    if (s.includes('|') && /^\|?\s*:?-{2,}/.test(rows[i+1]?.trim() || '')) {
      html+='<div class="scroll-table"><table><thead><tr>'+cells(s).map(x=>'<th>'+inline(x)+'</th>').join('')+'</tr></thead><tbody>';
      i++;
      while(rows[i+1]?.includes('|'))
        html+='<tr>'+cells(rows[++i]).map(x=>'<td>'+inline(x)+'</td>').join('')+'</tr>';
      html+='</tbody></table></div>';
    } else if (/^#+ /.test(s)) html+='<h3>'+inline(s.replace(/^#+ /,''))+'</h3>';
    else if(s) html+='<p>'+inline(s.replace(/^[-*]\s+/,'• '))+'</p>';
  }
  return html;
}
async function askAI(url, request) {
  const r=await fetch(url,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(request)});
  const data=await r.json();
  if (!r.ok) throw Error(typeof data.detail==='string'?data.detail:'AI 请求失败，请稍后重试');
  return data;
}
function explanation(notes, request, health) {
  const panel=document.createElement('article');
  notes.append(panel);
  panel.innerHTML='<div class="line"><h3>知识点解析</h3><button>生成解析</button></div><div class="content" aria-live="polite"></div>';
  const button=$('button',panel), content=$('.content',panel);
  async function load(refresh=false) {
    button.disabled=true;
    const cacheOnly=!refresh && (!health.auto || !health.ai);
    const previous=content.innerHTML;
    content.textContent=cacheOnly?'读取缓存…':'正在生成解析，可继续做题…';
    try {
      const result=await askAI('/api/explain',{...request,refresh,cacheOnly});
      content.innerHTML=result.text ? formatNotes(result.text) : health.ai?'自动解析已关闭。':'暂无缓存。配置 AI 后可生成重点词汇与核心语法。';
      if (!result.text && request.key==='102-II-L-1') {
        const note=await fetch('data/102-II-L-1.md');
        if (note.ok) content.innerHTML=formatNotes(await note.text());
      }
      if (result.text) button.textContent='重新生成解析';
    } catch(e) {
      content.innerHTML='<p class="wrong">'+esc(e.message)+'</p>'+previous.replace(/^<p class="wrong">.*?<\/p>/,'');
      button.textContent='重新生成解析';
    } finally {button.disabled=false;}
  }
  button.onclick=()=>load(true);
  load();
}
async function reviewWriting(notes,request,button) {
  const panel=document.createElement('article');
  notes.replaceChildren(panel);
  button.disabled=true;
  panel.textContent='正在批改…';
  try {
    const result=await askAI('/api/writing/review',request);
    panel.innerHTML='<h3>AI 批改 · 评分仅供参考</h3>'+formatNotes(result.text);
  } catch(e) {panel.textContent=e.message;}
  finally {button.disabled=false;}
}
