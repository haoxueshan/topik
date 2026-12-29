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
  function word(text) {
    const syllables=Array.from(text.replace(boundary,x=>compounds[x]),split);
    syllables.forEach((s,i)=>{
      const next=syllables[i+1], tail=s.end, pair=clusters[tail];
      if(s.v==='ㅢ' && s.on!=='ㅇ') s.v='ㅣ';
      if(s.v==='ㅕ' && 'ㅈㅉㅊ'.includes(s.on)) s.v='ㅓ';
      if(tail===' ') return;
      // Liaison precedes neutralization. ㅇ stays in the coda, ㅎ drops.
      if(next?.on==='ㅇ') {
        if(tail==='ㅇ') return;
        const sound=pair?.[1]==='ㅎ' ? pair[0] : pair?.[1] || tail;
        s.end=pair && pair[1]!=='ㅎ' ? pair[0] : ' ';
        if(sound!=='ㅎ') next.on=sound;
        if(next.v==='ㅣ' && sound==='ㄷ') next.on='ㅈ';
        if(next.v==='ㅣ' && sound==='ㅌ') next.on='ㅊ';
        return;
      }
      s.end=coda[tail] || tail;
      if(text[i]==='밟') s.end='ㅂ';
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
      if(tail==='ㄺ' && next.on==='ㄱ') s.end='ㄹ';
      if(next.on==='ㄹ' && 'ㄱㄷㅂㅁㅇ'.includes(s.end)) next.on='ㄴ';
      if((next.on==='ㄴ' || next.on==='ㅁ') && nasal[s.end]) s.end=nasal[s.end];
      if((s.end==='ㄴ' && next.on==='ㄹ') || (s.end==='ㄹ' && next.on==='ㄴ')) {
        s.end=next.on='ㄹ';
      }
      if(('ㄱㄷㅂ'.includes(s.end) || 'ㄵㄺㄻㄼㄾ'.includes(tail)) && tense[next.on]) {
        next.on=tense[next.on];
      }
      if(tail==='ㄹ' && /^게(요)?$/.test(text.slice(i+1))) next.on='ㄲ';
    });
    return syllables.map(join).join('');
  }
  return value=>{
    const text=value.trim().normalize('NFC');
    return /^[가-힣]+(?:[ ·-][가-힣]+)*$/.test(text) ? text.replace(/[가-힣]+/g,word) : '';
  };
})();
