'use strict';

// Word-level Hangul respelling for the vocabulary table, not a dictionary.
// Keep boundaries: a following word may be read with or without a pause.
const koreanReading = (() => {
  const initials='ㄱㄲㄴㄷㄸㄹㅁㅂㅃㅅㅆㅇㅈㅉㅊㅋㅌㅍㅎ';
  const vowels='ㅏㅐㅑㅒㅓㅔㅕㅖㅗㅘㅙㅚㅛㅜㅝㅞㅟㅠㅡㅢㅣ';
  const finals=' ㄱㄲㄳㄴㄵㄶㄷㄹㄺㄻㄼㄽㄾㄿㅀㅁㅂㅄㅅㅆㅇㅈㅊㅋㅌㅍㅎ';
  const clusters={ㄳ:'ㄱㅆ',ㄵ:'ㄴㅈ',ㄶ:'ㄴㅎ',ㄺ:'ㄹㄱ',ㄻ:'ㄹㅁ',ㄼ:'ㄹㅂ',
                  ㄽ:'ㄹㅆ',ㄾ:'ㄹㅌ',ㄿ:'ㄹㅍ',ㅀ:'ㄹㅎ',ㅄ:'ㅂㅆ'};
  const coda={ㄲ:'ㄱ',ㄳ:'ㄱ',ㅋ:'ㄱ',ㄺ:'ㄱ',ㄵ:'ㄴ',ㄶ:'ㄴ',ㅅ:'ㄷ',ㅆ:'ㄷ',ㅈ:'ㄷ',ㅊ:'ㄷ',
              ㅌ:'ㄷ',ㅎ:'ㄷ',ㄼ:'ㄹ',ㄽ:'ㄹ',ㄾ:'ㄹ',ㅀ:'ㄹ',ㄻ:'ㅁ',ㄿ:'ㅂ',ㅄ:'ㅂ',ㅍ:'ㅂ'};
  const tense={ㄱ:'ㄲ',ㄷ:'ㄸ',ㅂ:'ㅃ',ㅅ:'ㅆ',ㅈ:'ㅉ'};
  const aspirate={ㄱ:'ㅋ',ㄷ:'ㅌ',ㅂ:'ㅍ',ㅈ:'ㅊ'};
  const nasal={ㄱ:'ㅇ',ㄷ:'ㄴ',ㅂ:'ㅁ'};

  // Lexical exceptions for ㄴ insertion, final neutralization and tensification.
  // Keep the final consonant available for liaison with attached particles.
  const compounds={꽃잎:'꽃닢',깻잎:'깻닢',나뭇잎:'나뭇닢',한여름:'한녀름',색연필:'색년필',
                   북극여우:'북극녀우',갈색:'갈쌕',
                   서울역:'서울녁',막일:'막닐',담요:'담뇨',겉옷:'걷옷',맛없:'맏없',멋없:'먿없'};
  const boundary=new RegExp(Object.keys(compounds).join('|'),'g');

  function split(char) {
    const n=char.charCodeAt(0)-0xAC00;
    return {on:initials[Math.floor(n/588)],v:vowels[Math.floor(n/28)%21],end:finals[n%28]};
  }
  function join({on,v,end}) {
    return String.fromCharCode(0xAC00+initials.indexOf(on)*588+vowels.indexOf(v)*28+finals.indexOf(end));
  }
  // 표준 발음법 §§9–30. Only apply compound-boundary rules to known forms.
  const variants={냇가:['낻까'],샛길:['샏낄'],빨랫돌:['빨랟똘'],맛있다:['마딛따']};
  function word(text,steps) {
    const prepared=text.replace(boundary,x=>compounds[x]);
    const syllables=Array.from(prepared,split);
    let last=text;
    function step(rule,pair=''){
      if(!steps)return;
      const after=syllables.map(join).join('');
      if(after!==last)steps.push({rule,before:last,after,pair});
      last=after;
    }
    if(prepared!==text)step(/잎|여우|연필|여름|역|막일|담요/.test(text)?'ㄴ 첨가（添加音）':'复合词词素边界');
    const between=text.match(/^(냇가|샛길|빨랫돌|콧날|아랫니|깻잎|나뭇잎)/);
    if(between){
      const i=between[0].length-2, next=syllables[i+1];
      if(tense[next.on]){
        syllables[i].end=' ';next.on=tense[next.on];
      }else syllables[i].end='ㄷ';
      step('사이시옷（复合词间音）');
    }
    syllables.forEach((s,i)=>{
      const next=syllables[i+1], tail=s.end, pair=clusters[tail];
      if(s.v==='ㅢ' && s.on!=='ㅇ') s.v='ㅣ';
      if(s.v==='ㅕ' && 'ㅈㅉㅊ'.includes(s.on)) s.v='ㅓ';
      step('元音音变');
      if(tail===' ') return;
      // Liaison precedes neutralization. ㅇ stays in the coda, ㅎ drops.
      if(next?.on==='ㅇ') {
        if(tail==='ㅇ') return;
        const sound=pair?.[1]==='ㅎ' ? pair[0] : pair?.[1] || tail;
        s.end=pair && pair[1]!=='ㅎ' ? pair[0] : ' ';
        if(sound!=='ㅎ') next.on=sound;
        step('ㅎㄶㅀ'.includes(tail)?'ㅎ 탈락（ㅎ 脱落）':'연음（连音）');
        if(next.v==='ㅣ' && sound==='ㄷ') next.on='ㅈ';
        if(next.v==='ㅣ' && sound==='ㅌ') next.on='ㅊ';
        step('구개음화（腭音化）');
        return;
      }
      s.end=coda[tail] || tail;
      if(text[i]==='밟') s.end='ㅂ';
      if(tail==='ㄺ' && next?.on==='ㄱ' && /[읽맑밝묽굵늙긁]$/.test(text.slice(0,i+1)))s.end='ㄹ';
      if(!next || (!'ㅎㄶㅀ'.includes(tail) && next.on!=='ㅎ'))step(pair?'겹받침（双收音简化）':'받침 대표음（收音代表音）');
      if(!next) return;
      if('ㅎㄶㅀ'.includes(tail)) {
        s.end=pair?.[0] || (next.on==='ㄴ'?'ㄴ':' ');
        if(next.on==='ㅅ') next.on='ㅆ';
        else if(aspirate[next.on]) next.on=aspirate[next.on];
      } else if(next.on==='ㅎ') {
        const sound=pair?.[1] || tail;
        const merged=aspirate[sound] || aspirate[coda[sound]];
        if(merged) {
          next.on=merged==='ㅌ' && next.v==='ㅣ'?'ㅊ':merged;
          s.end=pair?.[0] || ' ';
        }
      }
      if(next.v==='ㅣ' && next.on==='ㅊ' && tail==='ㄷ')step('격음화 · 구개음화（送气及腭音化）');
      else step(next.on==='ㅆ'?'경음화（紧音化）':next.on==='ㄴ'?'비음화（鼻音化）':'격음화（送气音化）');
      const before=s.end+' + '+next.on;
      if(next.on==='ㄹ' && 'ㄱㄷㅂㅁㅇ'.includes(s.end)) next.on='ㄴ';
      if((next.on==='ㄴ' || next.on==='ㅁ') && nasal[s.end]) s.end=nasal[s.end];
      step('비음화（鼻音化）',before+' → '+s.end+' + '+next.on);
      if((s.end==='ㄴ' && next.on==='ㄹ') || (s.end==='ㄹ' && next.on==='ㄴ')) {
        s.end=next.on='ㄹ';
      }
      step('유음화（流音化）');
      if(('ㄱㄷㅂ'.includes(s.end) || 'ㄵㄺㄻㄼㄾ'.includes(tail)) && tense[next.on]) {
        next.on=tense[next.on];
      }
      if(tail==='ㄹ' && /^게(요)?$/.test(text.slice(i+1))) next.on='ㄲ';
      step('경음화（紧音化）');
    });
    return syllables.map(join).join('');
  }
  function read(value,steps){
    if(typeof value!=='string' || value.length>100)return '';
    const text=value.trim().normalize('NFC');
    if(/^(신고|발전량|공권력|생산량)$/.test(text))return '';
    return /^[가-힣]+(?:[ ·-][가-힣]+)*$/.test(text)?text.replace(/[가-힣]+/g,x=>word(x,steps)):'';
  }
  const reading=value=>read(value);
  reading.analyze=value=>{
    const steps=[];
    return {sound:read(value,steps),steps,variants:variants[value]||[]};
  };
  return reading;
})();
