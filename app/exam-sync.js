'use strict';
// Per-session journals survive a lost HTTP response. Never replay a whole records.json.
const uid = () => Array.from(crypto.getRandomValues(new Uint8Array(16)), b=>b.toString(16).padStart(2,'0')).join('');
let recordQueue=Promise.resolve(), activeQueue=Promise.resolve(), sessions=[], pending=null, sending=false;
const draftKey = s=>topikPlatform.scoped('topik.exam.')+s.sessionId;
let reliableBackend=true;
const pendingKey=s=>topikPlatform.scoped('topik.submit.')+s.sessionId;
function readPending(){
  try{
    const keys=Object.keys(localStorage).filter(k=>k.startsWith(topikPlatform.scoped('topik.submit.')));
    return keys.map(stored).find(x=>x?.attempt && x.attempt.id===x.sessionId) || null;
  }catch{return null;}
}
function persist(key,value) {
  try {
    const data=JSON.stringify(value);
    localStorage.setItem(key,data);
    return localStorage.getItem(key)===data;
  } catch { return false; }
}
function stored(key) { try {return JSON.parse(localStorage.getItem(key));} catch {return null;} }
function forget(key) { try {localStorage.removeItem(key);} catch {} }

async function mutation(path,body) {
  const ctrl=new AbortController();
  const timeout=setTimeout(()=>ctrl.abort(),12000);
  try {
    const payload=JSON.stringify(body);
    const res=await topikPlatform.request(path,{method:'POST',body:payload,signal:ctrl.signal,keepalive:new Blob([payload]).size<60000});
    const data=await res.json();
    if(!res.ok || !data.ok) throw Object.assign(new Error(data.detail || '保存失败'),{status:res.status});
    return data;
  } finally {clearTimeout(timeout);}
}
function saveRec(change) {
  if (!reliableBackend) {
    if(change.op==='delete')REC.attempts=REC.attempts.filter(a=>a.id!==change.attemptId);
    return api('/api/records', REC);
  }
  recordQueue=recordQueue.then(async()=>{
    const op=change.op ? change : {op:'prefs',patch:change};
    const result=await mutation('/api/records',op);
    if(op.op==='score'){
      const a=REC.attempts.find(x=>x.id===op.attemptId);
      if(a) a.revision=result.revision;
    }
    return true;
  }).catch(e=>{toast(e.status===409?e.message:'成绩修改未同步，请检查连接',5000);return false;});
  return recordQueue;
}

function metadata(S) {
  return {sessionId:S.sessionId,revision:S.revision,previousWrite:S.writeId};
}
function remember(S) {
  const saved=persist(draftKey(S),S);
  if(!saved) toast('本机草稿保存失败，请保持页面打开。',5000);
  return saved;
}
async function conflictDialog(S,message) {
  const keep=remember(S);
  const action=await modal(`<h3>进度冲突</h3><p>${esc(message)}</p>
    <p>${keep?'未同步答案保存在本机备份中。':'本机存储失败，请先复制答案。'}</p>
    <details><summary>查看本机答案</summary><pre style="white-space:pre-wrap">${esc(JSON.stringify(S.answers,null,2))}</pre></details>
    <div class="acts"><button class="btn" data-v="stay">保留当前页面</button>
    <button class="btn primary" data-v="server">载入服务器进度</button></div>`,{dismissible:false});
  if(action==='server'){
    if(!persist(topikPlatform.scoped('topik.backup.')+S.sessionId+'.'+Date.now(),pending||S)) {
      toast('无法备份，仍保留当前页面');return;
    }
    forget(draftKey(S));
    ACTIVE=null;location.reload();
  }
}
let actTimer=0;
function saveActive(now=false) {
  clearTimeout(actTimer);
  const S=ACTIVE;
  if(!reliableBackend) return api('/api/active',S||'null');
  if(!S || pending) return;
  remember(S);
  if(!now) {actTimer=setTimeout(()=>saveActive(true),500);return;}
  activeQueue=activeQueue.then(async()=>{
    if(pending?.sessionId===S.sessionId || S.conflicted) return;
    const state=JSON.parse(JSON.stringify(S)), writeId=uid();
    const body={op:'save',...metadata(S),state,writeId};
    S.writeId=writeId;
    remember(S);
    try{
      const r=await mutation('/api/active',body);
      S.revision=r.revision;
      if(!pending && ACTIVE===S) {
        if(JSON.stringify({...S,revision:state.revision,writeId:state.writeId})===JSON.stringify(state)) forget(draftKey(S));
        else remember(S);
      }
    }catch(e){
      if(e.status===409) {
        S.conflicted=true;
        if(!pending && ACTIVE===S) conflictDialog(S,e.message);
        else toast('另一场考试有进度冲突，本机草稿需核对',5000);
      }else toast('进度未同步，请检查连接',4000);
    }
  });
  return activeQueue;
}
function checkpoint() {
  if(!SV || SV.review || !ACTIVE || pending) return;
  syncAudioState();syncViewState();saveActive(true);
}
window.addEventListener('pagehide',checkpoint);
document.addEventListener('visibilitychange',()=>{if(document.hidden)checkpoint();});

async function discardActive() {
  const S=ACTIVE;
  clearTimeout(actTimer);
  await activeQueue;
  try {
    if(reliableBackend) await mutation('/api/active',{op:'discard',...metadata(S)});
    else await api('/api/active','null');
    forget(draftKey(S));
    sessions=sessions.filter(x=>x!==S);
    ACTIVE=sessions[0]||null;
    renderHome();
  }catch(e){toast(e.status===409?e.message:'放弃失败，进度未删除');}
}
function restoreExam() {
  pending=readPending();
  if(pending?.attempt){
    go('home');
    $('#app').inert=true;
    retryDialog(true);
    return true;
  }
  if(!reliableBackend) return false;
  for(let i=0;i<sessions.length;i++){
    const remote=sessions[i], local=stored(draftKey(remote));
    if(!local || local.sessionId!==remote.sessionId) continue;
    if(local.revision===remote.revision || (local.writeId && remote.writeId===local.writeId)){
      local.revision=remote.revision; sessions[i]=local;
      if(remote===ACTIVE) ACTIVE=local;
    }else{
      go('home');conflictDialog(local,'本机有未同步的答案，服务器版本已变化。');return true;
    }
  }
  return false;
}

async function retryDialog(saved,conflict='') {
  const message=conflict || (saved?'交卷失败，答题记录已保留，请重新提交。':'交卷失败，本机也无法保存。答案仍在当前页面，请不要关闭或刷新。');
  const retry=await modal(`<h3>待交卷</h3><p>${esc(message)}</p>
    <details><summary>查看待交答案</summary><pre style="white-space:pre-wrap">${esc(JSON.stringify(pending.attempt.answers,null,2))}</pre></details>
    <div class="acts">${conflict?'<button class="btn" data-v="server">载入服务器进度</button>':''}
    <button class="btn primary" data-v="retry">重新提交</button></div>`,{dismissible:false});
  if(retry==='server'){
    if(!persist(topikPlatform.scoped('topik.backup.')+pending.sessionId+'.'+Date.now(),pending)) return retryDialog(saved,'本机备份失败，请先复制答案。');
    forget(draftKey(pending));forget(pendingKey(pending));location.reload();return;
  }
  sendPending();
}
async function sendPending() {
  if(sending || !pending) return;
  sending=true;
  modal('<p role="status">正在交卷，请稍候…</p>',{dismissible:false});
  const saved=persist(pendingKey(pending),pending) || stored(pendingKey(pending))?.attempt?.id===pending.attempt.id;
  try {
    const r=await mutation('/api/records',pending);
    if(r.attempt?.id!==pending.sessionId) throw Error();
    REC.attempts=REC.attempts.filter(a=>a.id!==r.attempt.id).concat(r.attempt);
    sessions=sessions.filter(s=>s.sessionId!==pending.sessionId);
    ACTIVE=sessions[0]||null;
    forget(draftKey(pending));forget(pendingKey(pending));
    pending=null;modal.close();$('#app').inert=false;
    go('result',r.attempt);
    const other=readPending();
    if(other && other.sessionId!==r.attempt.id){
      pending=other;$('#app').inert=true;retryDialog(true);
    }
  }catch(e){
    modal.close();
    retryDialog(saved,e.status===409?e.message:'');
  }finally{sending=false;}
}
