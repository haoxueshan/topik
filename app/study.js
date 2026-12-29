'use strict';
// The original PowerShell service has no /health. Leave its home page and exam workflow intact.
EXAM.initStudy = async function () {
  let health;
  try { health = await api('/api/health'); } catch { return; }
  const [state, favorites] = await Promise.all([api('/api/study'), api('/api/favorites')]).catch(()=>[]);
  if (!state || !favorites) { toast('请先运行 install.bat 初始化学习记录'); return; }
  EXAM.study = createStudy(state, favorites, health);
  REC.prefs.level = localStorage.getItem('topik.level') || 'II';
  document.title = 'TOPIK 自习室';
};

function createStudy(state, favorites, health) {
  const icons = {
    L: '<path d="M3 16v-5a9 9 0 0 1 18 0v5M3 13h4v8H5a2 2 0 0 1-2-2zM21 13h-4v8h2a2 2 0 0 0 2-2z"/>',
    R: '<path d="M12 6Q7 3 2 5v15q5-2 10 1 5-3 10-1V5q-5-2-10 1v15"/>',
    W: '<path d="m4 15-1 6 6-1L21 8q1-2-1-4t-4-1zM14 5l5 5M13 21h8"/>',
    star: '<path d="m12 2 3.1 6.5 7 .9-5.1 5 1.2 7L12 18l-6.2 3.4 1.2-7-5.1-5 7-.9z"/>',
    book: '<rect x="5" y="3" width="15" height="18" rx="2"/><path d="M3 7h4m-4 5h4m-4 5h4M11 8h5m-5 4h3"/>',
    clock: '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    next: '<path d="M4 12h16m-6-6 6 6-6 6"/>',
    prev: '<path d="M20 12H4m6-6-6 6 6 6"/>',
    grid: '<path d="M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z"/>',
    play: '<path fill="currentColor" d="M7 4v16l13-8z"/>',
    pause: '<path stroke-width="4" d="M8 5v14m8-14v14"/>',
    repeat: '<path d="m14 2 4 4-4 4m4-4H7q-4 0-4 5m7 11-4-4 4-4m-4 4h11q4 0 4-5"/>',
  };
  const icon = name => `<svg width="21" height="21" viewBox="0 0 24 24" aria-hidden="true" stroke-width="1.8" stroke="currentColor" stroke-linecap="round" stroke-linejoin="round" fill="none">${icons[name]}</svg>`;
  const keyOf = (t, it) => `${t.id}-${it.part}-${it.label}`;
  const subject = (t, it) => LV[t.level].parts[it.part].zh;
  let items = state.items;
  const choices = '①②③④';
  let current, draftTimer, player, queue = Promise.resolve();

  function lookup(key) {
    const [n,l,p,num] = (key || '').split('-');
    const t = TESTS[n+'-'+l], it = t?.byKey[p+':'+num];
    return it && health.papers.includes(t.id) ? {t,it,key} : null;
  }
  function label({t,it}) {
    return `第 ${t.n} 回 TOPIK ${t.level} · ${subject(t,it)} 第 ${it.label} 题`;
  }
  function save(key, change = {}) {
    state.last = key;
    const body = JSON.stringify({key, ...change});
    queue = queue.then(async () => {
      const r = await fetch('/api/study', {method:'POST', body, keepalive:true});
      if (!r.ok) throw Error();
      const saved = await r.json();
      if (change.answer && items[key]?.answer === change.answer) Object.assign(items[key], saved);
      if (change.draft !== undefined && current?.key === key && items[key].draft === change.draft && $('#saved'))
        $('#saved').textContent = '草稿已保存';
    }).catch(() => {
      if ($('#saved')) $('#saved').textContent = '保存失败';
      toast('学习记录保存失败，请检查本地服务');
    });
  }
  function mergeMistakes(res, level) {
    for (const [key, item] of Object.entries(items)) {
      const q = lookup(key);
      if (!q || !item.answer || (level && q.t.level !== level)) continue;
      const {t,it} = q;
      const m = res[t.id] ||= {};
      const entry = m[it.key] ||= {wrong:0};
      entry.wrong += item.wrong || 0;
      if (!entry.ts || item.ts >= entry.ts)
        Object.assign(entry, {ok:item.answer === it.ans, lastAns:item.answer, ts:item.ts});
    }
  }
  function home(tests, resume, mistakes, recent) {
    const level = REC.prefs.level;
    localStorage.setItem('topik.level', level);
    tests = tests.filter(t => health.papers.includes(t.id));
    const last = lookup(state.last);
    const t = selectedPaper(tests);
    $('#app').innerHTML = `<header class="site"><div class="wrap line">
      <div class="wordmark"><b lang="ko">한</b> TOPIK <span>自习室</span></div>
      <nav class="line">
        <button data-act="mistakes">${icon('book')}错题本${mistakes ? `<em>${mistakes}</em>` : ''}</button>
        <button id="stars">${icon('star')}我的收藏</button>
        <button data-act="history">${icon('clock')}做题记录</button>
      </nav></div></header>
      <main class="wrap dashboard">${resume}
      <div class="line heading"><h1>历届真题</h1>
      <div class="levels">${['I','II'].map(l=>`<button data-act="level" data-l="${l}" class="${l===level?'on':''}">TOPIK ${l}</button>`).join('')}</div></div>
      <div class="rounds">${tests.map(x=>`<button data-round="${x.id}" aria-pressed="${x===t}"><b>第 ${x.n} 回</b><small>${x.year}</small></button>`).join('')}</div>
      ${t ? paperPanel(t) : '未找到完整试卷，请运行 install.bat 检查资源。'}
      ${last ? `<div class="line continue"><span>${icon('clock')}${label(last)}</span><button class="btn" data-question="${last.key}">继续上次练习 ${icon('next')}</button></div>` : ''}
      ${recent.length ? `<section class="recent"><h3>最近记录</h3><ul class="hist">${recent.slice(0,3).map(histRow).join('')}</ul></section>` : ''}
      <footer>真题与录音来自 국립국제교육원 TOPIK 公开资料，仅供个人学习。译文和 AI 解析仅供参考。</footer></main>`;
    $('#stars').onclick = showFavorites;
    $$('[data-round]').forEach(el => el.onclick = () => {
      localStorage.setItem('topik.paper.'+level, el.dataset.round);
      renderHome();
    });
  }
  function selectedPaper(tests) {
    const selected=localStorage.getItem('topik.paper.'+REC.prefs.level);
    return tests.find(x=>x.id===selected) || tests[0];
  }

  async function clearPractice() {
    const paper=selectedPaper(testsOf(REC.prefs.level).filter(t=>health.papers.includes(t.id)));
    const name=paper && `第 ${paper.n} 回 TOPIK ${paper.level}`;
    const scopes=paper ? [
      [paper.id, name+' · 全科'],
      ...paper.parts.map(p=>[paper.id+'-'+p, name+' · '+LV[paper.level].parts[p].zh])
    ] : [];
    scopes.push(['all','全部回次（TOPIK I 和 II）']);
    const choice=modal(`<h3>清除练习记录</h3>
      <label for="clear-scope">清除范围</label>
      <select id="clear-scope">${scopes.map(([id,title])=>`<option value="${id}">${title}</option>`).join('')}</select>
      <p>将清除所选范围内的单题作答、错题统计、写作草稿和续练进度。</p>
      <label class="clear-extra"><input type="checkbox" id="clear-attempts">同时清除已交卷的整科练习和错题重做</label>
      <p>保留模考成绩、未交卷进度、收藏和 AI 解析缓存。保留的记录仍会计入错题本。</p>
      <div class="acts"><button class="btn" data-v="">取消</button><button class="btn primary" data-v="next">下一步</button></div>`);
    const select=$('#clear-scope'), extra=$('#clear-attempts');
    select.onchange=()=>{
      extra.checked=false;
      extra.parentElement.hidden=select.value!=='all' && select.value!==paper?.id;
    };
    if (await choice!=='next') return;
    const scope=select.value, includeAttempts=extra.checked;
    const target=select.selectedOptions[0].textContent;
    const what='单题记录'+(scope.endsWith('-L') || scope.endsWith('-R')?'':'（含写作草稿）')+
      (includeAttempts?'、已交卷的整科练习和错题重做':'');
    const confirmed=await modal(`<h3>确认清除练习记录？</h3><p><b>${esc(target)}</b></p>
      <p>即将删除${what}。所有设备共享这份记录，清除后无法撤销。</p>
      <div class="acts"><button class="btn" data-v="">取消</button>
      <button class="btn clear-confirm" data-v="clear">确认清除</button></div>`);
    if (confirmed!=='clear') return;
    modal('<p role="status">正在清除练习记录…</p>',{dismissible:false});
    try {
      await queue;
      if (includeAttempts && recTimer) {
        clearTimeout(recTimer);
        recTimer=0;
        await api('/api/records',REC);
      }
      const response=await fetch('/api/study/clear',{
        method:'POST',headers:{'Content-Type':'application/json'},
        body:JSON.stringify({scope,includeAttempts})
      });
      if (!response.ok) throw Error();
      const result=await response.json();
      state=result.study;
      items=state.items;
      const deleted=new Set(result.deleted);
      REC.attempts=REC.attempts.filter(a=>!deleted.has(a.id));
      if (view==='history') renderHistory();
      if (view==='home') renderHome();
      toast(result.count || deleted.size ? '已清除所选练习记录' : '所选范围内没有练习记录');
    } catch {
      toast('清除未完成，请刷新页面检查记录',4500);
    } finally {
      modal.close();
    }
  }

  function paperPanel(t) {
    const lv = LV[t.level];
    const parts = ['L','R','W'].filter(p => t.parts.includes(p));
    return `<div class="line section-name"><h2>第 ${t.n} 回 <span>·</span> TOPIK ${t.level}</h2><button class="btn ghost clear-practice" data-clear>清除练习记录</button></div>
      <div class="practice-grid">
      <section class="subjects">${parts.map(p=>{
        const list = t.items.filter(i=>i.part===p);
        const done = i => {const a=items[keyOf(t,i)]; return a?.answer || a?.draft?.trim();};
        const n = list.filter(done).length;
        const it = list.find(i=>!done(i)) || list[0];
        return `<div class="subject ${p}"><button data-question="${keyOf(t,it)}">
          <span class="symbol">${icon(p)}</span><span class="grow"><strong>${lv.parts[p].zh}练习 <small lang="ko">${t.partName[p]}</small></strong>
          <span class="meter"><i style="width:${pct(n,list.length)}%"></i></span></span>
          <span class="count">${n} / ${list.length} 题</span>${icon('next')}</button>
          <button class="sheet-mode" data-act="practice" data-t="${t.id}" data-p="${p}">整科练习</button></div>`;
      }).join('')}</section>
      <section class="mock"><div class="illustration" aria-hidden="true"><i>한</i><i>글</i>
      <svg viewBox="0 0 180 156" fill="none">
      <g transform="rotate(13 95 75)"><rect x="49" y="20" width="94" height="123" rx="10" fill="#174797" opacity=".35"/>
      <rect x="42" y="13" width="94" height="123" rx="9" fill="#bbd9ff"/><rect x="48" y="18" width="81" height="111" rx="5" fill="#fff"/>
      <rect x="72" y="8" width="35" height="15" rx="5" fill="#8fbafa"/>
      <path d="M63 39h47M63 46h30M80 64h33M80 84h33M80 104h21" stroke="#a0bef1" stroke-width="5" stroke-linecap="round"/>
      <path d="m61 62 4 4 8-9m-12 25 4 4 8-9m-12 25 4 4 8-9" stroke="#346bca" stroke-width="3"/>
      </g><g transform="rotate(34 133 94)"><rect x="125" y="40" width="15" height="84" rx="4" fill="#ffc24a"/>
      <path d="M125 120h15l-8 18z" fill="#ffdeaa"/><path d="M129 131h6l-3 7z" fill="#21447e"/><path d="M125 53h15" stroke="#fff" stroke-width="5"/></g></svg></div>
      <h2>整套模拟考试</h2><p>${lv.order.map(p=>lv.parts[p].zh).join(' · ')}</p>
      <div class="mock-info"><b>${t.items.length}</b> 题　<b>${lv.max}</b> 分</div>
      <div>${lv.booklets.map((b,i)=>lv.parts[b.parts[0]].zh+' '+b.min+' 分钟').join('　')}</div>
      <button data-act="exam" data-t="${t.id}">开始模考 ${icon('next')}</button></section></div>
      <div class="grades"><b>等级分数线</b>${[...lv.grades].reverse().map(([v,g])=>`<span>${g} <b>≥ ${v}</b></span>`).join('')}</div>`;
  }

  async function showFavorites() {
    const list = favorites.map(lookup).filter(Boolean);
    const value = await modal(`<h3>我的收藏 · ${list.length}</h3>${list.map(q=>`<div class="line star-row"><button data-v="${q.key}">${esc(label(q))}</button><button data-v="remove:${q.key}">取消收藏</button></div>`).join('') || '<p>练习时点底部的星标，即可在这里继续学习。</p>'}<div class="acts"><button class="btn" data-v="">关闭</button></div>`, {wide:true});
    if (value?.startsWith('remove:')) {
      await favorite(value.slice(7),false);
      showFavorites();
    } else if (value) open(value);
  }
  async function favorite(key, on) {
    try { favorites = await api('/api/favorites',{key,on}); }
    catch { toast('收藏保存失败'); }
    if (current?.key === key) $('#favorite').setAttribute('aria-pressed', favorites.includes(key));
  }

  // Positions use zero-based page numbers and the original image pixel coordinates.
  function regions({t,it}, script = false) {
    const raw = TOPIK_TESTS[t.id];
    const p = script ? 'S' : it.part;
    const first = script ? 1 : LV[t.level].parts[p].from;
    const pos = raw.q[p].slice();
    const doc = pos[0][0], {h,pages} = t.docs[doc];
    const fix = (no,page,y) => pos[no-first] = [doc,page,y,1];
    // Several image-only questions confuse the upstream OCR. Use the printed layout.
    if (t.level === 'II') {
      const page = t.n <= 41 ? 2 : 4;
      if (p === 'L') {
        fix(1,page,260); fix(2,page,920); fix(3,page+1,160);
      }
      if (p === 'R') {
        if (t.n >= 83) {
          fix(8,5,1235); fix(9,6,165); fix(10,6,880);
          fix(11,7,160);
        }
        if (t.n===64) {fix(1,4,280); fix(2,4,545);}
      }
      if (p === 'W' && [37,41,47].includes(t.n)) {
        fix(51,pages-2,275); fix(52,pages-2,t.n===47?970:910);
        fix(53,pages-1,155); fix(54,pages-1,t.n===41?725:775);
      }
    }
    const seg = script && segment(t,it);
    const shared = it.grp.name === '长文' || it.grp.name === '听后回答';
    const [from,to] = seg ? seg.q : shared ? [it.grp.a,it.grp.b] : [+it.label,+it.label];
    const start = pos[from-first], next = pos[to-first+1];
    let page = start[1], top = Math.max(0,start[2]-42);
    const end = pos[to-first];
    let last = end[1], bottom = h;
    const group = raw.groups[p]?.find(g=>g[0]===from);
    if (group && group[2]===page) top = Math.min(top,Math.max(0,group[3]-28));
    if (shared || script && from!==to) top = group?.[2]===page ? Math.max(0,group[3]-24) : 0;
    if (next && next[1]===last) {
      bottom = next[2]-18;
      const heading = raw.groups[p]?.find(g=>g[0]===to+1 && g[2]===last);
      if (heading && heading[3]>end[2]+90) bottom = Math.min(bottom,heading[3]-12);
    }
    if (seg) {
      const [pg,y] = seg.at;
      if (pg>=page && pg<pages) { last=pg; bottom=Math.min(h,y+6); }
    }
    if (p==='L' && t.level==='II' && to===1) bottom=910;
    if (!start[3] || next && !next[3] || last===page && bottom-top<120) {
      top=0; bottom=h;
      if (!start[3]) {page=Math.max(0,page-1); last=Math.min(pages-1,last+1);}
    }
    const result=[];
    // Repeat the printed group instruction when the question starts below it.
    if (!script && !shared && from!==it.grp.a && it.grp.pos && top>0 && !(p==='L' && t.level==='II' && from===3)) {
      const [,pg,y]=it.grp.pos;
      const head=raw.q[p][it.grp.a-first];
      if (head[1]===pg && head[2]-y>=48 && head[2]-y<=170)
        result.push({doc,page:pg,top:Math.max(0,y-18),bottom:head[2]-14,instruction:true});
    }
    for (let i=page;i<=last;i++)
      result.push({doc,page:i,top:i===page?top:0,bottom:i===last?bottom:h});
    return result;
  }
  const segment = (t,it) => TOPIK_TRANS[t.id]?.segs.find(s=>s.q[0]<=+it.label && s.q[1]>=+it.label);
  const imageURL = (t,doc,page) => t.img+doc+'-'+pad2(page+1)+'.jpg';
  function draw(box,t,areas) {
    for (const {doc,page,top,bottom} of areas) {
      const canvas = document.createElement('canvas'), img = new Image();
      const zoom = document.createElement('button');
      zoom.className='crop';
      zoom.title='点击放大';
      zoom.textContent='正在读取原卷…';
      box.append(zoom);
      img.onload=()=>{
        const margin=Math.round(img.width*.087);
        canvas.width=img.width-2*margin;
        canvas.height=bottom-top;
        try {
          canvas.getContext('2d').drawImage(img,-margin,-top);
          zoom.replaceChildren(canvas);
        } catch { zoom.replaceChildren(img); }
        zoom.onclick=()=>enlarge(canvas, img);
      };
      img.onerror=()=>{zoom.textContent='图片读取失败，点此查看原卷'; zoom.onclick=()=>original(t,doc,page);};
      img.src=imageURL(t,doc,page);
    }
  }
  function enlarge(canvas,img) {
    modal('<button class="btn" data-v="">关闭放大</button><div class="magnify"></div>',{wide:true});
    $('.magnify').append(Object.assign(new Image(),{src:canvas.width ? canvas.toDataURL() : img.src}));
  }
  async function original(t,doc,page) {
    while (true) {
      const count=t.docs[doc].pages;
      const action = await modal(`<div class="line orig"><button class="btn" data-v="-1" ${page?'':'disabled'}>上一页</button>
        ${EXAM.docNames[doc]} ${page+1}/${count}<button class="btn" data-v="1" ${page+1<count?'':'disabled'}>下一页</button>
        <button class="btn primary" data-v="">关闭</button></div>
        <div class="original"><img alt="原卷第 ${page+1} 页" src="${imageURL(t,doc,page)}"></div>`,{wide:true});
      if (!action) return;
      page+=+action;
    }
  }

  function listen({t,it}) {
    const audio = player = new Audio();
    const seg = segment(t,it);
    const full = TOPIK_TESTS[t.id].audio==='full';
    const first = seg?.q[0] || +it.label;
    const pair = first !== +it.label;
    const start = full ? it.cue || 0 : 0;
    const stop = full ? t.byKey['L:'+(+it.label+1)]?.cue : null;
    $('#player').innerHTML=`<div class="line audio-main">
      <button class="play" aria-label="播放">${icon('play')}</button>
      <span id="elapsed">0:00</span><input type="range" aria-label="播放进度" step=".1" min="0" value="0"><span id="duration">–:––</span></div>
      <div class="line audio-tools"><button id="back5">−5 秒</button><button id="skip5">+5 秒</button>
      <button id="loop" aria-pressed="false">${icon('repeat')}单题循环</button>
      <select aria-label="播放速度">${[.75,1,1.25,1.5,2].map(n=>`<option value="${n}">${n}×</option>`).join('')}</select></div>
      ${pair?`<button id="pair">播放共用对话（${first}–${it.label} 题）</button>`:''}<small id="audio-error"></small>`;
    const play=$('.play'), seek=$('#player input'), rate=$('#player select');
    let looping=false, shared=false, track=+it.label;
    const begin=()=>full && shared ? t.byKey['L:'+first].cue : start;
    const end=()=>stop || audio.duration || 0;
    const jump=time=>audio.currentTime=Math.max(begin(),Math.min(time,end()));
    const clock=sec=>fmtTime(Math.floor(sec));
    function update() {
      seek.max=Math.max(0,end()-begin());
      seek.value=Math.max(0,audio.currentTime-begin());
      $('#elapsed').textContent=clock(+seek.value);
      $('#duration').textContent=clock(+seek.max);
    }
    function run() {
      audio.play().catch(e=>{if (e.name!=='AbortError') toast('无法播放，请检查音频后重试');});
    }
    function loadTrack(n) {
      track=n;
      audio.src=t.audio[full?0:n].url;
      audio.defaultPlaybackRate=audio.playbackRate=+rate.value;
    }
    rate.value=localStorage.getItem('topik.rate') || '1';
    rate.onchange=()=>{audio.playbackRate=+rate.value;localStorage.setItem('topik.rate',rate.value);};
    audio.preload='metadata';
    audio.onloadedmetadata=()=>{ if (player===audio) { jump(begin());update(); } };
    audio.onerror=()=>{if(player===audio) $('#audio-error').textContent='无法载入原版录音';};
    audio.onplay=()=>{play.innerHTML=icon('pause'); play.ariaLabel='暂停';};
    audio.onpause=()=>{play.innerHTML=icon('play'); play.ariaLabel='播放';};
    audio.ontimeupdate=()=>{
      if(player!==audio) return;
      if(stop && audio.currentTime>=stop) {audio.pause();jump(begin());if(looping) run();}
      update();
    };
    audio.onended=()=>{
      if(player!==audio) return;
      if(!full && shared && track<+it.label) {loadTrack(track+1);run();}
      else if(looping) {if(!full && shared) loadTrack(first); else jump(begin()); run();}
      else if(full) jump(begin());
    };
    play.onclick=()=>audio.paused?run():audio.pause();
    seek.oninput=()=>jump(begin()+Number(seek.value));
    $('#back5').onclick=()=>jump(audio.currentTime-5);
    $('#skip5').onclick=()=>jump(audio.currentTime+5);
    $('#loop').onclick=e=>e.currentTarget.setAttribute('aria-pressed',looping=!looping);
    if(pair) $('#pair').onclick=()=>{
      shared=true;
      if(full) jump(begin()); else loadTrack(first);
      run();
    };
    loadTrack(track);
  }

  function flushDraft() {
    if (!draftTimer) return;
    clearTimeout(draftTimer);
    draftTimer=null;
    save(current.key,{draft:items[current.key].draft});
  }
  function leave() {
    flushDraft();
    if (player) { player.pause(); player.removeAttribute('src'); player.load(); player=null; }
    current=null;
    history.replaceState(null,'',location.pathname);
  }
  function restore() {
    const key=location.hash.slice(1);
    if (!lookup(key)) return false;
    open(key);
    return true;
  }
  function open(key, review=null, retry=false) {
    const q=lookup(key);
    if (!q) return toast('该套试卷资源不完整');
    if (current) leave();
    const {t,it}=q;
    const list=review?.attempt ? review.attempt.keys.map(k=>t.byKey[k]) : t.items.filter(i=>i.part===it.part);
    const i=list.indexOf(it);
    view='study';
    current={...q,review,list};
    const areas=regions(q);
    current.areas=areas;
    if (!review) {
      history.replaceState(null,'','#'+key);
      save(key);
    }
    const back=()=>review?.attempt?go('result',review.attempt):go(review?.mistake?'mistakes':'home');
    const move=n=>open(keyOf(t,list[n]),review?.attempt?review:null);
    const title=label(q);
    $('#app').innerHTML=`<div class="lesson"><header><div class="wrap line">
      <button id="back" aria-label="返回">${icon('prev')}</button>
      <strong>${title}</strong><span class="num">${i+1}/${list.length}</span>
      <button class="btn primary" id="finish">完成</button></div>
      <div class="meter"><i style="width:${100*(i+1)/list.length}%"></i></div></header>
      <main><section class="exercise">
        <div class="line caption"><b>${icon(it.part)}${tl(t.partName[it.part])} · ${esc(it.grp.name)}</b>
          ${it.open ? '' : `<label class="summary-setting">每题自动总结
            <input type="checkbox" role="switch" id="auto-summary"></label>`}
          <button id="original">查看原卷</button></div>
        <div id="player"></div><div id="paper-art"></div>
        <div id="response"></div>
      </section><section id="notes"></section></main>
      <footer><div class="wrap line">
        <button id="favorite" aria-pressed="${favorites.includes(key)}">${icon('star')}收藏</button>
        <button class="btn" id="prev" ${i?'':'disabled'}>上一题</button>
        <button class="btn primary" id="next" ${i+1===list.length?'disabled':''}>下一题</button>
        <button id="card">${icon('grid')}答题卡</button>
      </div></footer></div>`;
    window.scrollTo(0,0);
    $('#back').onclick=back;
    $('#finish').onclick=()=>{if(!review) toast('练习进度已保留');back();};
    const source=areas.find(a=>!a.instruction);
    $('#original').onclick=()=>original(t,source.doc,source.page);
    $('#favorite').onclick=()=>favorite(key,!favorites.includes(key));
    $('#prev').onclick=()=>move(i-1);
    $('#next').onclick=()=>move(i+1);
    $('#card').onclick=async()=>{
      const value=await modal(`<h3>答题卡</h3><div class="answer-grid">${list.map((a,j)=>{
        const record=items[keyOf(t,a)];
        const answer=review?.attempt ? review.attempt.answers[a.key] : record?.answer || record?.draft;
        return `<button class="${i===j?'here':''} ${answer ? a.open || answer===a.ans?'yes':'no' : ''}" data-v="${j}">${review?.attempt?a.part:''}${a.label}</button>`;
      }).join('')}</div><div class="acts"><button class="btn" data-v="">关闭</button></div>`);
      if(value) move(+value);
    };
    draw($('#paper-art'),t,areas);
    if(it.part==='L') listen(q);
    if(it.open) writing(current);
    else {
      const summary=$('#auto-summary');
      summary.checked=localStorage.getItem('topik.autoSummary')!=='off';
      summary.addEventListener('change',()=>{
        localStorage.setItem('topik.autoSummary',summary.checked?'on':'off');
      });
      answerBox(current, retry ? undefined : review ? review.attempt?.answers[it.key] || review.choice || 0 : items[key]?.answer);
    }
  }

  function answerBox(q, pick) {
    const {t,it,key,review,areas}=q;
    const done=pick!=null;
    const ok=pick===it.ans;
    const stats=review?.attempt ? grade(t,review.attempt.keys,review.attempt.answers) : (() => {
      const answered=q.list.filter(a=>items[keyOf(t,a)]?.answer);
      return {ok:answered.filter(a=>items[keyOf(t,a)].answer===a.ans).length,n:answered.length};
    })();
    $('#response').innerHTML=`<div class="options">${[1,2,3,4].map(n=>`<button data-pick="${n}" class="${!done?'':n===it.ans?'yes':n===pick?'no':''}" ${done?'disabled':''}>${choices[n-1]}</button>`).join('')}</div>
      ${done?`<div class="line verdict" role="status">
        <strong class="${ok?'right':'wrong'}">${ok?'回答正确':pick?'回答错误':'未作答'}</strong>
        <span>正确答案 <b class="right">${choices[it.ans-1]}</b></span>
        <span>得分 ${ok?it.pts:0}/${it.pts}</span>
        <span>正确率 ${pct(stats.ok,stats.n)}%（${stats.ok}/${stats.n}）</span>
        <button id="retry">重新练习</button></div>`:''}`;
    const notes=$('#notes');
    notes.replaceChildren();
    const summary=$('#auto-summary');
    summary.onchange=null;
    if (!done) {
      $$('[data-pick]').forEach(b=>b.onclick=()=>{
        const answer=+b.dataset.pick;
        const item=items[key] ||= {};
        item.answer=answer;
        item.ts=Date.now();
        if (answer!==it.ans) item.wrong=(item.wrong||0)+1;
        save(key,{answer});
        answerBox(q,answer);
        $('.verdict').scrollIntoView({block:'nearest'});
      });
      return;
    }
    $('#retry').onclick=()=>review?open(key,null,true):answerBox(q);
    let script=[];
    if (it.part==='L') {
      const tr=segment(t,it);
      script=regions(q,true);
      const translations=tr?.qs[it.label] || [];
      notes.innerHTML=`<details open><summary>听力原文与译文</summary>
        <div id="script-art"></div><button id="script-page">查看完整原文</button>
        <div class="translation">${(tr?.lines || []).map(x=>`<p>${esc(x)}</p>`).join('')}
        ${translations.map((x,n)=>x?`<p>${n?choices[n-1]:''} ${esc(x)}</p>`:'').join('')}</div></details>`;
      draw($('#script-art'),t,script);
      $('#script-page').onclick=()=>original(t,'script',script[0].page);
    }
    explanation(notes,{key,areas:[...areas,...script]},health,summary);
  }

  function writing({key,t,it,areas,review}) {
    const record=items[key] ||= {};
    const answer=review?.attempt?.answers[it.key];
    const draft=review ? (it.open.blanks ? [answer?.a,answer?.b].join('\n') : answer||'') : record.draft||'';
    const {len,blanks}=it.open;
    $('#response').innerHTML=`<div class="writing">${Array.from({length:blanks||1},(_,n)=>
      `<textarea lang="ko" maxlength="${blanks?500:5000}" rows="${blanks?2:10}" placeholder="${blanks?['㉠','㉡'][n]:'在此输入韩语作文'}" ${review?'readonly':''}>${esc(blanks?draft.split('\n')[n]||'':draft)}</textarea>`).join('')}
      <div class="line"><span id="words"></span><span id="saved">${review?'模考作答':draft?'草稿已保存':'自动保存草稿'}</span></div>
      <div class="line"><button class="btn" id="reference">查看参考答案</button>
      <button class="btn primary" id="review">AI 批改</button></div><p>AI 评分仅供参考</p></div>`;
    const inputs=$$('.writing textarea');
    const text=()=>inputs.map(x=>x.value).join('\n');
    function count() {
      const n=charLen(text());
      $('#words').textContent=`${n} 字${len?' / 要求 '+len.join('–')+' 字':''}`;
      $('#words').className=len && (n<len[0] || n>len[1])?'wrong':'';
    }
    count();
    inputs.forEach(input=>input.oninput=()=>{
      if (blanks) input.value=input.value.replace(/[\r\n]/g,'');
      count();
      record.draft=text();
      $('#saved').textContent='保存中…';
      $('#notes').replaceChildren();
      clearTimeout(draftTimer);
      draftTimer=setTimeout(flushDraft,300);
    });
    $('#reference').onclick=()=>original(t,'answer',t.answerPos.W[1]);
    $('#review').onclick=()=>{
      if (!text().trim()) return toast('请先填写答案');
      flushDraft();
      reviewWriting($('#notes'),{key,areas,draft:text()},$('#review'));
    };
  }
  document.addEventListener('click',e=>{
    const d=e.target.closest('button')?.dataset;
    if(d?.clear!==undefined) clearPractice();
    if(d?.question) open(d.question,null,view==='mistakes');
    if(d?.analysis) open(d.analysis,{mistake:true,choice:+d.choice});
    if(d?.result) {
      const attempt=REC.attempts.find(a=>a.id===d.result);
      const t=TESTS[attempt.testId];
      open(keyOf(t,t.byKey[attempt.keys[0]]),{attempt});
    }
    if(e.target.closest('.original img')) e.target.classList.toggle('large');
  });
  document.addEventListener('visibilitychange',()=>{if(document.hidden) flushDraft();});
  window.addEventListener('pagehide',flushDraft);
  return {home,leave,restore,mergeMistakes};
}
