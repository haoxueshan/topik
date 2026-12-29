const assert=require('node:assert/strict');
const k=require('node:vm').runInNewContext(require('node:fs').readFileSync(__dirname+'/../app/pronunciation.js','utf8')+';koreanReading');
const cases={학교:'학꾜',학생:'학쌩',국어:'구거',한국어:'한구거',국물:'궁물',먹는:'멍는',앞문:'암문',
신라:'실라',설날:'설랄',같이:'가치',굳이:'구지',좋다:'조타',놓고:'노코',좋아요:'조아요',많아요:'마나요',
읽다:'익따',읽고:'일꼬',읽는:'잉는',읽어요:'일거요',없다:'업따',없어요:'업써요',꽃이:'꼬치',꽃을:'꼬츨',옷이:'오시',옷을:'오슬',
꽃잎:'꼰닙',냇가:'내까',콧날:'콘날',아랫니:'아랜니',깻잎:'깬닙',닭고기:'닥꼬기',닫히다:'다치다',읽히다:'일키다',옷:'옫',학교에서:'학꾜에서'};
for(const [w,val] of Object.entries(cases)){
 assert.equal(k(w),val,w);
 assert.equal(k.analyze(w).steps.at(-1).after,val,w);
}
assert.equal(k.analyze('읽는').steps.map(s=>s.after).join(','),'익는,잉는');
assert.equal(k.analyze('국물').steps[0].pair,'ㄱ + ㅁ → ㅇ + ㅁ');
assert.equal(k.analyze('냇가').variants[0],'낻까');
assert.equal(k('abc'),'');
console.log('pronunciation passed',Object.keys(cases).length);
