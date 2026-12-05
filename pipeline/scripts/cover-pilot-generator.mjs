import fs from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';
import crypto from 'node:crypto';

const ROOT = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '../..');
const OUT = path.join(ROOT, 'data/reader/covers/generated-pilot');
const INPUT = path.join(OUT, 'catalog-snapshot-input.jsonl');
const STYLES = [
  { key:'vintage', name:'Vintage literature', match:/van_hoc|tieu_thuyet|tho|truyen/, bg:'#efe3c8', ink:'#28251d', accent:'#a24732', art:'vintage' },
  { key:'ornamental', name:'Classical ornamental', match:/lich_su|co_dien|tri_hoc|tu_tuong/, bg:'#18243b', ink:'#f4e7bd', accent:'#d4ad5d', art:'ornamental' },
  { key:'minimal', name:'Minimal typography', match:/tam_ly|ky_nang|phat_trien|giao_duc/, bg:'#f3eee6', ink:'#172c38', accent:'#e05d43', art:'minimal' },
  { key:'botanical', name:'Botanical illustration', match:/thien_nhien|sinh_hoc|nong_nghiep|cay/, bg:'#e5ead8', ink:'#233e32', accent:'#819765', art:'botanical' },
  { key:'abstract', name:'Abstract literary', match:/van_hoc|tinh_cam|gia_dinh|xa_hoi/, bg:'#eadbea', ink:'#34203f', accent:'#be6b89', art:'abstract' },
  { key:'science', name:'Science and technology', match:/khoa_hoc|cong_nghe|toan|vat_ly|hoa_hoc|tin_hoc/, bg:'#101d31', ink:'#ebf4ff', accent:'#42c2cc', art:'science' },
  { key:'historical', name:'Historical', match:/lich_su|van_hoa|viet_nam|dia_ly/, bg:'#ddcbb1', ink:'#392d24', accent:'#854f38', art:'historical' },
  { key:'editorial', name:'Modern editorial', match:/.*/, bg:'#f4f0e8', ink:'#202526', accent:'#ce5945', art:'editorial' },
  { key:'celestial', name:'Celestial atlas', match:/vu_tru|thien_van|vat_ly|dia_chat/, bg:'#17233c', ink:'#f4eedf', accent:'#dfb96b', art:'celestial' },
  { key:'geometric', name:'Geometric constructivist', match:/toan|hinh_hoc|kien_truc|thiet_ke/, bg:'#f4e8d4', ink:'#202a35', accent:'#c94c37', art:'geometric' },
  { key:'folklore', name:'Folklore and heritage', match:/dan_gian|phong_tuc|truyen_thong|ton_giao/, bg:'#efe2cc', ink:'#372b24', accent:'#40776b', art:'folklore' },
  { key:'marine', name:'Marine currents', match:/bien|song|nuoc|hai_duong/, bg:'#dce9e7', ink:'#183b4a', accent:'#298b91', art:'marine' },
  { key:'portrait', name:'Portrait study', match:/tieu_su|chan_dung|hoi_ky|nhan_vat/, bg:'#eadfd5', ink:'#342a28', accent:'#9d6552', art:'portrait' },
  { key:'typographic', name:'Typographic manifesto', match:/.*/, bg:'#f5f1e8', ink:'#202528', accent:'#415d71', art:'typographic' },
];
const esc = s => String(s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&apos;'}[c]));
function hash(s){ return crypto.createHash('sha256').update(s).digest().readUInt32BE(0); }
function wrap(text,max=19,limit=5){
  const words=String(text||'').split(/\s+/u); const lines=[]; let line='';
  for(const word of words){
    const next=line?`${line} ${word}`:word;
    if(next.length>max&&line){lines.push(line);line=word;}else line=next;
  }
  if(line)lines.push(line);
  if(lines.length>limit){lines.length=limit;let last=lines[limit-1];while(last.length>max-1)last=last.slice(0,-1);lines[limit-1]=last.trimEnd()+'…';}
  return lines;
}
function chooseStyle(book,seed){
  const genres=[...(book.genres||[]),...(book.topics||[])].join(' ').toLowerCase();
  const base=STYLES.findIndex(s=>s.key!=='typographic'&&s.match.test(genres));
  const anchor=base<0?STYLES.length-1:base;
  return STYLES[(anchor+(seed>>>5)%STYLES.length)%STYLES.length];
}
function art(s,seed){
  const n=seed%5; const A=s.accent;
  if(s.art==='vintage')return `<rect x="24" y="25" width="352" height="550" fill="none" stroke="${A}" stroke-width="2"/><path d="M42 44h55M303 44h55M42 556h55M303 556h55" stroke="${A}" stroke-width="4"/><circle cx="200" cy="290" r="82" fill="none" stroke="${A}" stroke-width="2"/><path d="M118 290h164M200 208v164" stroke="${A}" opacity=".6"/>`;
  if(s.art==='ornamental')return `<rect x="23" y="24" width="354" height="552" rx="5" fill="none" stroke="${A}" stroke-width="3"/><rect x="36" y="37" width="328" height="526" rx="4" fill="none" stroke="${A}" stroke-width="1"/><path d="M42 91Q42 42 91 42M358 91Q358 42 309 42M42 509Q42 558 91 558M358 509Q358 558 309 558" fill="none" stroke="${A}" stroke-width="4"/><path d="M200 235l20 42 46 7-33 32 8 46-41-22-41 22 8-46-33-32 46-7z" fill="${A}" opacity=".75"/>`;
  if(s.art==='minimal')return `<rect x="0" y="0" width="400" height="14" fill="${A}"/><circle cx="${300+n*9}" cy="140" r="${48+n*6}" fill="${A}" opacity=".18"/><path d="M38 452h${140+n*15}" stroke="${A}" stroke-width="6"/><path d="M38 466h88" stroke="${s.ink}" stroke-opacity=".35" stroke-width="2"/>`;
  if(s.art==='botanical')return `<path d="M200 440C200 350 185 245 111 158M200 364c8-83 57-146 112-186M190 320c-42-47-77-52-108-44 22 44 53 64 108 56M208 288c28-54 63-78 107-78-12 45-45 77-107 90M200 414c-38-31-70-35-103-24 22 38 58 54 103 40M205 386c28-33 59-43 93-39-13 34-45 52-93 55" fill="none" stroke="${A}" stroke-width="5" stroke-linecap="round"/><circle cx="200" cy="170" r="5" fill="${A}"/>`;
  if(s.art==='abstract')return `<path d="M-20 ${190+n*9}C80 70 156 318 250 164s145-71 190-18v250C300 330 246 465 157 370S35 450-20 420z" fill="${A}" opacity=".65"/><circle cx="${90+n*10}" cy="${230+n*10}" r="58" fill="none" stroke="${s.ink}" stroke-width="2"/>`;
  if(s.art==='science')return `<g fill="none" stroke="${A}" stroke-width="2"><circle cx="200" cy="280" r="46"/><ellipse cx="200" cy="280" rx="105" ry="42" transform="rotate(30 200 280)"/><ellipse cx="200" cy="280" rx="105" ry="42" transform="rotate(-30 200 280)"/><path d="M55 390h290M76 410h248M98 430h204" opacity=".6"/></g><circle cx="200" cy="280" r="8" fill="${A}"/>`;
  if(s.art==='historical')return `<path d="M70 390h260M90 390V240l110-70 110 70v150M110 250h180M115 390V270h44v120M180 390V270h40v120M241 390V270h44v120" fill="none" stroke="${A}" stroke-width="7"/><path d="M55 405h290" stroke="${s.ink}" stroke-width="3"/>`;
  if(s.art==='celestial')return `<g fill="none" stroke="${A}" stroke-width="2"><circle cx="200" cy="285" r="112"/><ellipse cx="200" cy="285" rx="150" ry="48" transform="rotate(-28 200 285)"/><path d="M60 430h280M88 450h224"/></g><circle cx="200" cy="285" r="8" fill="${A}"/>`;
  if(s.art==='geometric')return `<path d="M45 185h120v120H45zM235 185h120v120H235zM140 350h120v120H140z" fill="${A}" opacity=".8"/><path d="M45 185l190 165M355 185L165 350" stroke="${s.ink}" stroke-width="4"/>`;
  if(s.art==='folklore')return `<g fill="none" stroke="${A}" stroke-width="3"><path d="M70 370Q200 240 330 370Q200 500 70 370zM90 370q110-210 220 0Q200 580 90 370z"/><path d="M200 245v250M78 370h244"/></g><circle cx="200" cy="370" r="16" fill="${A}"/>`;
  if(s.art==='marine')return `<g fill="none" stroke="${A}" stroke-width="5"><path d="M20 260q45-45 90 0t90 0 90 0 90 0M20 310q45-45 90 0t90 0 90 0 90 0M20 360q45-45 90 0t90 0 90 0 90 0M20 410q45-45 90 0t90 0 90 0 90 0"/></g><circle cx="285" cy="180" r="36" fill="${A}" opacity=".55"/>`;
  if(s.art==='portrait')return `<ellipse cx="200" cy="292" rx="94" ry="126" fill="none" stroke="${A}" stroke-width="5"/><path d="M120 455q80-86 160 0M160 278h8M232 278h8M177 338q23 16 46 0" fill="none" stroke="${s.ink}" stroke-width="5" stroke-linecap="round"/>`;
  if(s.art==='typographic')return `<path d="M38 155h324M38 164h190M38 430h324" stroke="${A}" stroke-width="4"/><circle cx="330" cy="112" r="18" fill="${A}"/><path d="M40 445l90-22" stroke="${s.ink}" stroke-width="2"/>`;
  return `<path d="M40 150h320v280H40z" fill="none" stroke="${A}" stroke-width="2"/><path d="M40 150l320 280M360 150L40 430" stroke="${A}" stroke-width="1" opacity=".65"/><circle cx="200" cy="290" r="78" fill="${A}" opacity=".22"/>`;
}
function svg(book,style=chooseStyle(book,hash(book.book_id))){
  const seed=hash(book.book_id); const title=wrap(book.title,19,5); const author=wrap((book.authors||['Khuyết danh']).join(' · '),25,2);
  const font="'Noto Sans', 'DejaVu Sans', sans-serif"; const start=title.length>3?250:280; const step=title.length>3?36:45; const titleSize=title.length>4?25:title.length>2?29:35;
  const titleSvg=title.map((line,i)=>`<text x="200" y="${start+i*step}" text-anchor="middle" font-family="${font}" font-size="${titleSize}" font-weight="700" letter-spacing=".4" fill="${style.ink}">${esc(line)}</text>`).join('');
  const authorSvg=author.map((line,i)=>`<text x="200" y="${488+i*19}" text-anchor="middle" font-family="${font}" font-size="14" font-weight="500" fill="${style.ink}">${esc(line)}</text>`).join('');
  const label=style.name.toUpperCase();
  return `<?xml version="1.0" encoding="UTF-8"?><svg xmlns="http://www.w3.org/2000/svg" width="400" height="600" viewBox="0 0 400 600"><defs><linearGradient id="g" x2="0.8" y2="1"><stop stop-color="${style.bg}"/><stop offset="1" stop-color="${style.bg}" stop-opacity=".86"/></linearGradient><pattern id="p" width="18" height="18" patternUnits="userSpaceOnUse"><circle cx="2" cy="2" r=".8" fill="${style.ink}" opacity=".1"/></pattern></defs><rect width="400" height="600" fill="url(#g)"/><rect width="400" height="600" fill="url(#p)"/>${art(style,seed)}<text x="200" y="104" text-anchor="middle" font-family="${font}" font-size="11" letter-spacing="3" fill="${style.accent}">${esc(label)}</text>${titleSvg}${authorSvg}<text x="200" y="548" text-anchor="middle" font-family="${font}" font-size="10" letter-spacing="2" fill="${style.accent}">SMARTLIBAI · ${seed.toString(16).toUpperCase()}</text></svg>`;
}
function selectBooks(rows){
  const selected=[]; const used=new Set();
  for(const style of STYLES){const book=rows.find(b=>!used.has(b.book_id)&&style.match.test((b.genres||[]).join(' ')));if(book){selected.push(book);used.add(book.book_id);}}
  for(let i=0;selected.length<20&&i<rows.length;i++){const book=rows[(i*13+7)%rows.length];if(!used.has(book.book_id)){selected.push(book);used.add(book.book_id);}}
  return selected;
}
async function main(){
  fs.mkdirSync(OUT,{recursive:true}); const rows=fs.readFileSync(INPUT,'utf8').trim().split(/\r?\n/).map(JSON.parse);
  if(rows.length!==306||new Set(rows.map(b=>b.book_id)).size!==306)throw new Error(`Expected 306 unique snapshot books, got ${rows.length}`);
  const generatedFile=path.join(ROOT,'web/src/data/coverOverrides.generated.ts');
  // The portable catalog uses one generated design for every book, including
  // books that previously had real or user-supplied covers.
  const books=rows;
  if(books.length!==306)throw new Error(`Expected 306 generated covers, got ${books.length}`);
  const records=[];
  const publicDir=path.join(ROOT,'web/public/covers'); fs.mkdirSync(publicDir,{recursive:true});
  let previousStyleKey=null;
  for(const book of books){
    const seed=hash(book.book_id); let style=chooseStyle(book,seed);
    if(style.key===previousStyleKey){const index=STYLES.indexOf(style);style=STYLES[(index+1+(seed%(STYLES.length-1)))%STYLES.length];}
    previousStyleKey=style.key;
    const content=svg(book,style);const file=`${book.book_id}.svg`;fs.writeFileSync(path.join(OUT,file),content,'utf8');fs.writeFileSync(path.join(publicDir,file),content,'utf8');records.push({book_id:book.book_id,title:book.title,authors:book.authors,genres:book.genres,topics:book.topics||[],template:style.key,template_name:style.name,seed,svg:file});
  }
  const entries=records.map(r=>`  ${JSON.stringify(r.book_id)}: { url: ${JSON.stringify(`/covers/${r.svg}`)}, sourceLabel: ${JSON.stringify(`Generated cover · ${r.template_name}`)} },`).join('\n');
  const block=`import type { CoverOverride } from './coverOverrides';\n\nexport const GENERATED_CATALOG_COVERS: Record<string, CoverOverride> = {\n${entries}\n};\n`;
  fs.writeFileSync(generatedFile,block,'utf8');
  const cards=records.map(r=>`<article><img src="${r.svg}" alt="${esc(r.title)} — ${esc(r.authors.join(', '))}"><h2>${esc(r.title)}</h2><p>${esc(r.authors.join(', '))}</p><small>${esc(r.template_name)} · ${esc(r.book_id)}</small></article>`).join('\n');
  const html=`<!doctype html><html lang="vi"><meta charset="utf-8"><meta name="viewport" content="width=device-width"><title>SmartLibAI — generated covers</title><style>*{box-sizing:border-box}body{margin:0;background:#e9e5dd;color:#242522;font:15px system-ui,sans-serif;padding:28px}.grid{display:grid;grid-template-columns:repeat(6,minmax(130px,1fr));gap:16px}article{background:#fff;padding:8px;border-radius:8px;min-width:0}img{display:block;width:100%;aspect-ratio:2/3;object-fit:cover}h2{font-size:13px}small{color:#666}</style><body><h1>SmartLibAI · Covers</h1><main class="grid">${cards}</main></body></html>`;
  fs.writeFileSync(path.join(OUT,'index.html'),html,'utf8');fs.writeFileSync(path.join(OUT,'pilot.json'),JSON.stringify({count:records.length,records},null,2),'utf8');console.log(JSON.stringify({generated_covers:records.length,real_covers_used:0,templates:[...new Set(records.map(r=>r.template))]}));
}
main();
