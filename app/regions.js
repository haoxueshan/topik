'use strict';
// Positions use zero-based page numbers and the original image pixel coordinates.
function regions({t,it}, script = false) {
  const raw = TOPIK_TESTS[t.id];
  const p = script ? 'S' : it.part;
  const first = script ? 1 : LV[t.level].parts[p].from;
  const pos = raw.q[p].slice();
  const doc = pos[0][0], {h,pages} = t.docs[doc];
  const px=y=>Math.round(y*h/1754);
  const fix = (no,page,y) => pos[no-first] = [doc,page,px(y),1];
  let repeatedHeading;
  // The repeated [40–42] heading on the next page was read as question 40.
  // Anchor it at the first printed heading, also fixing the lower edge of 39.
  if(t.level==='I' && p==='R' && [83,91,96,102].includes(t.n)){
    const group=raw.groups.R.find(g=>g[0]===40);
    const q=pos[40-first], following=pos[41-first];
    if(group && group[2]+1===q[1] && q[1]===following[1] && following[2]-q[2]<px(100)){
      repeatedHeading=q[2];
      pos[40-first]=[doc,group[2],group[3]+px(60),1];
    }
  }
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
  const prev=pos[from-first-1];
  let page = start[1], top = Math.max(0,start[2]-px(42));
  if(repeatedHeading && from===41) top=Math.max(0,repeatedHeading-px(20));
  const end = pos[to-first];
  let last = end[1], bottom = h;
  const group = raw.groups[p]?.find(g=>g[0]===from);
  if (group && group[2]===page) top = Math.min(top,Math.max(0,group[3]-px(28)));
  if (shared || script && from!==to) {
    if(group && group[2]<=page && group[2]>=page-1 && (!prev || group[2]>prev[1] || group[2]===prev[1] && group[3]>prev[2])) {
      page=group[2];top=Math.max(0,group[3]-px(24));
    }else if(!prev || prev[1]<page)top=0;
    else top=Math.max(0,Math.floor((prev[2]+start[2])/2)-px(35));
  }
  if (next && next[1]===last) {
    bottom = next[2]-px(15);
    const heading = raw.groups[p]?.find(g=>g[0]===to+1 && g[2]===last);
    if (heading && heading[3]>end[2]+px(90)) bottom = Math.min(bottom,heading[3]-px(12));
  }
  if (seg) {
    const [pg,y] = seg.at;
    if (pg>=page && pg<pages) { last=pg; bottom=Math.min(h,y+px(6)); }
  }
  if (p==='L' && t.level==='II' && to===1) bottom=px(910);
  // Estimated OCR anchors stay between adjacent question numbers.
  if (!start[3]) top=Math.max(prev?.[1]===page ? prev[2]+px(55) : 0,top-px(75));
  if(next && !next[3] && next[1]===last && !seg) bottom=Math.min(h,bottom+px(12));
  if(last<page)last=page;
  if(last===page && bottom<=top){
    top=Math.max(0,start[2]-px(48));bottom=Math.min(h,Math.max(top+px(160),end[2]+px(250)));
  }
  const result=[];
  // Repeat the printed group instruction when the question starts below it.
  if (!(repeatedHeading && from===41) && !script && !shared && from!==it.grp.a && it.grp.pos && top>0 && !(p==='L' && t.level==='II' && from===3)) {
    const [,pg,y]=it.grp.pos;
    const head=pos[it.grp.a-first];
    if (head[1]===pg && head[2]-y>=px(48) && head[2]-y<=px(170))
      result.push({doc,page:pg,top:Math.max(0,y-px(18)),bottom:head[2]-px(14),instruction:true});
  }
  for (let i=page;i<=last;i++)
    result.push({doc,page:i,top:i===page?top:0,bottom:i===last?bottom:h});
  return result.map(r=>({...r,top:Math.max(0,Math.min(h-1,r.top)),bottom:Math.min(h,r.bottom)}))
    .filter(r=>r.bottom>r.top && r.page>=0 && r.page<pages);
}
const segment = (t,it) => TOPIK_TRANS[t.id]?.segs.find(s=>s.q[0]<=+it.label && s.q[1]>=+it.label);
