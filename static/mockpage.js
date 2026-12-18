/* Mock page renderer shared by /planner and the admin lead viewer. Needs a global esc(). */
/* ---------- real-layout mock page (uses the template's geometry + generated copy + palette) ---------- */
function hx(h) { h = h.replace('#', ''); if (h.length === 3) h = h.split('').map(c => c + c).join(''); return [0, 2, 4].map(i => parseInt(h.substr(i, 2), 16)); }
function mix(a, b, t) { const A = hx(a), B = hx(b); return '#' + A.map((v, i) => Math.round(v * (1 - t) + B[i] * t).toString(16).padStart(2, '0')).join(''); }
function lineCount(t, w, fs) { let lines = 1, cur = 0; for (const ch of t) { if (ch === '\n') { lines++; cur = 0; continue; } const cw = (ch.charCodeAt(0) > 255 ? 1 : 0.58) * fs; if (cur + cw > w) { lines++; cur = cw; } else cur += cw; } return lines; }
function fitFs(t, w, h, max, min, lh) { for (let fs = max; fs >= min; fs--) if (lineCount(t, w, fs) * fs * lh <= h + 2) return fs; return min; }
const NAV = ['首頁', '服務項目', '關於我們'];
function mockPage(L, texts, cols, company) {
  const [c1, c2, c3, c4, c5] = cols.map(c => c.hex);
  const fillOf = {white: '#ffffff', light: c5, mid: mix(c2, '#ffffff', 0.72), dark: c4};
  let out = '', li = 0, hero = true;
  const hdr = L.elements.filter(e => e.k === 'link' && e.r[1] < 140), hskip = Math.max(0, hdr.length - NAV.length);
  const css = o => Object.entries(o).map(([k, v]) => k + ':' + v).join(';');
  L.elements.forEach(e => {
    const [x, y, w, h] = e.r, dark = e.on === 'dark';
    const pos = {left: x + 'px', top: y + 'px', width: w + 'px', height: h + 'px'};
    const t = e.f ? (texts[e.f] || '') : '';
    let st = Object.assign({}, pos), inner = '';
    if (e.k === 'panel') { st.background = fillOf[e.fill] || '#fff'; if (e.line) st.border = '1px solid ' + mix(c2, '#ffffff', 0.7); st['border-radius'] = (w < 1200 && h < 800 ? 14 : 0) + 'px'; }
    else if (e.k === 'img') {
      if (e.name === 'logo' || (y < 140 && h < 90 && w > 120 && w < 400)) { const fs = fitFs(company, w * 3, h, 26, 14, 1.2); st.display = 'flex'; st['align-items'] = 'center'; st.width = Math.max(w, 260) + 'px'; st.overflow = 'visible'; inner = `<span style="font-weight:800;font-size:${fs}px;color:${c1};white-space:nowrap">${esc(company)}</span>`; }
      else if (e.name === 'avatar') { st['border-radius'] = '50%'; st.background = `linear-gradient(135deg,${mix(c2, '#fff', .2)},${mix(c3, '#fff', .35)})`; }
      else if (hero && w > 500 && h > 500) { hero = false; st.background = `linear-gradient(135deg,${c1},${c4})`; inner = `<div style="position:absolute;right:-8%;top:-10%;width:60%;height:60%;border-radius:50%;background:${mix(c3, '#fff', .1)};opacity:.35"></div><div style="position:absolute;left:12%;bottom:-18%;width:70%;height:55%;border-radius:50%;background:${c2};opacity:.35"></div>`; }
      else { st.background = `linear-gradient(135deg,${mix(c2, '#fff', .55)},${mix(c3, '#fff', .6)})`; st['border-radius'] = '10px'; const s = Math.min(w, h, 360) * .3; inner = w > L.width * 0.8 ? '' : `<svg viewBox="0 0 48 48" style="position:absolute;left:50%;top:50%;width:${s}px;height:${s}px;transform:translate(-50%,-50%)" fill="none" stroke="${mix(c1, '#fff', .35)}" stroke-width="2.5"><path d="M6 36l12-14 8 9 6-7 10 12z"/><circle cx="17" cy="14" r="4"/></svg>`; }
    } else if (e.k === 'icon') { const sz = Math.min(w, h, 56) * 0.9; st.width = sz + 'px'; st.height = sz + 'px'; st['border-radius'] = '50%'; st.background = dark ? 'rgba(255,255,255,.22)' : mix(c1, '#ffffff', 0.82); inner = `<div style="position:absolute;left:30%;top:30%;width:40%;height:40%;border-radius:30%;background:${dark ? '#fff' : c1}"></div>`; }
    else if (e.k === 'link') { st.overflow = 'visible'; const hi = hdr.indexOf(e); let lab = ''; if (hi >= 0) lab = hi >= hskip ? NAV[hi - hskip] : ''; else lab = NAV[li++ % NAV.length]; inner = lab ? `<span style="font-size:15px;color:${c4};white-space:nowrap;line-height:${h}px">${lab}</span>` : ''; st.height = h + 'px'; }
    else if (e.k === 'btn') {
      const fs = fitFs(t, w * 0.86, h, Math.min(20, h * 0.4), 11, 1.2);
      st.background = c1; st['border-radius'] = Math.min(h / 2, 32) + 'px'; st.display = 'flex'; st['align-items'] = 'center'; st['justify-content'] = 'center'; st.color = '#fff'; st['font-weight'] = '700'; st['font-size'] = fs + 'px'; st['box-shadow'] = '0 4px 12px ' + mix(c1, '#000000', .0) + '40'; inner = esc(t);
    } else if (e.k === 'input') {
      st.background = '#fff'; st.border = '1px solid ' + mix(c2, '#ffffff', 0.55); st['border-radius'] = '8px'; st.display = 'flex'; st['align-items'] = 'center'; st['padding-left'] = '14px'; st.color = '#9aa3b2'; st['font-size'] = Math.min(15, h * 0.3) + 'px'; inner = esc(t);
    } else if (e.k === 'count') { st.height = Math.min(h, 14) + 'px'; st.top = (y + h / 2 - 7) + 'px'; st.width = Math.min(w, 120) + 'px'; st['border-radius'] = '7px'; st.background = dark ? 'rgba(255,255,255,.7)' : mix(c3, '#ffffff', .35); }
    else if (e.k === 'h' || e.k === 'p') {
      if (!t) { // unlinked text (footer etc.): soft bars
        const n = Math.max(1, Math.round(h / 26)); inner = ''; for (let i = 0; i < n; i++) inner += `<div style="position:absolute;left:0;top:${i * (h / n) + (h / n) * 0.3}px;width:${i === n - 1 && n > 1 ? 60 : 100}%;height:${(h / n) * 0.34}px;border-radius:6px;background:${dark ? 'rgba(255,255,255,.45)' : mix(c2, '#ffffff', .6)}"></div>`;
      } else {
        const isH = e.k === 'h', lh = isH ? 1.28 : 1.6;
        const fs = fitFs(t, w, h, isH ? Math.min(58, h) : 22, isH ? 16 : 12, lh);
        const center = Math.abs(x + w / 2 - L.width / 2) < 24 && w > 300;
        Object.assign(st, {color: dark ? '#fff' : (isH ? c4 : mix(c4, '#ffffff', .25)), 'font-size': fs + 'px', 'line-height': lh, 'font-weight': isH ? '800' : '400', 'text-align': center ? 'center' : 'left', overflow: 'visible', 'word-break': 'break-all', 'white-space': 'pre-wrap'});
        inner = esc(t);
      }
    }
    out += `<div style="${css(st)}">${inner}</div>`;
  });
  return out;
}
function mountMock(box, pg, cols, company) {
  const L = pg.layout, W = box.clientWidth || 600, k = W / L.width;
  box.style.height = Math.round(L.height * k) + 'px'; box.style.position = 'relative';
  box.innerHTML = `<div class="mk" style="width:${L.width}px;height:${L.height}px;transform:scale(${k})">${mockPage(L, pg.texts, cols, company)}</div>`;
}


(function () {
  if (document.getElementById('mk-style')) return;
  const st = document.createElement('style'); st.id = 'mk-style';
  st.textContent = '.mk{position:absolute;left:0;top:0;transform-origin:0 0;font-family:"Noto Sans TC","Microsoft JhengHei",system-ui,sans-serif}.mk>div{position:absolute;box-sizing:border-box;overflow:hidden}';
  document.head.appendChild(st);
})();

/* ---------- downloadable blueprint (standalone HTML, watermarked) ---------- */
const BP_BRAND = '對蹠點科技文化';
function bpWatermarkURL(text, color) {
  const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="440" height="260"><text x="220" y="130" text-anchor="middle" dominant-baseline="middle" transform="rotate(-24 220 130)" font-family="Noto Sans TC, Microsoft JhengHei, PingFang TC, sans-serif" font-size="28" font-weight="700" fill="${color}" fill-opacity="0.16">${text}</text><text x="220" y="168" text-anchor="middle" transform="rotate(-24 220 130)" font-family="Arial, sans-serif" font-size="13" letter-spacing="3" fill="${color}" fill-opacity="0.16">Antipode TechMaker</text></svg>`;
  return 'url("data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg) + '")';
}
// o = {company, industry, colors:[{hex,name,role}], colorReason, pages:[{name, layout?, texts, sections?}]}
function blueprintHTML(o) {
  const cols = o.colors || [], dark = (cols[3] || {}).hex || '#333333';
  const wm = bpWatermarkURL(BP_BRAND, dark);
  const today = new Date().toISOString().slice(0, 10);
  const pal = cols.map(c => `<div class="sw"><b style="background:${esc(c.hex)}"></b><span><strong>${esc(c.hex)}</strong><br>${esc(c.name || '')}${c.role ? '・' + esc(c.role) : ''}</span></div>`).join('');
  const pages = (o.pages || []).map((p, i) => {
    let inner;
    if (p.layout) {
      inner = `<div class="pg" data-w="${p.layout.width}" data-h="${p.layout.height}" style="width:${p.layout.width}px;height:${p.layout.height}px"><div class="mk" style="width:${p.layout.width}px;height:${p.layout.height}px">${mockPage(p.layout, p.texts || {}, cols, o.company || '')}</div></div>`;
    } else {
      const secs = (p.sections || []).map(sc => `<h3>${esc(sc.name)}</h3>` + sc.items.map(it => `<p>${esc(it.text)}</p>`).join('')).join('');
      inner = `<div class="pg plain">${secs || '<p>（此頁沒有版型示意資料）</p>'}</div>`;
    }
    return `<section class="page" id="p${i}"><h2>${esc(p.name)}</h2><div class="frame">${inner}<div class="wm"></div></div></section>`;
  }).join('');
  const nav = (o.pages || []).map((p, i) => `<a href="#p${i}">${esc(p.name)}</a>`).join('');
  return `<!doctype html>
<html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1">
<title>${esc(o.company || '')} 網站藍圖｜${BP_BRAND}</title>
<style>
*{box-sizing:border-box}body{margin:0;background:#eef1f6;color:#1d2433;font-family:"Noto Sans TC","Microsoft JhengHei","PingFang TC",system-ui,sans-serif;-webkit-print-color-adjust:exact;print-color-adjust:exact}
header{background:#fff;padding:22px 20px 14px;border-bottom:1px solid #e3e7ef}header h1{margin:0 0 4px;font-size:22px}header .meta{color:#6b7385;font-size:13px}
.pal{display:flex;flex-wrap:wrap;gap:8px;margin:12px 0 6px}.sw{flex:1 1 110px;min-width:100px;border:1px solid #e3e7ef;border-radius:10px;overflow:hidden;font-size:12px;background:#fff}.sw b{display:block;height:40px}.sw span{display:block;padding:5px 8px;color:#6b7385}
nav{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}nav a{font-size:14px;padding:6px 14px;border-radius:999px;border:1px solid #e3e7ef;color:#1d2433;text-decoration:none;background:#fff}
main{padding:16px 12px 70px;max-width:1300px;margin:0 auto}.page{margin:0 0 30px}.page h2{font-size:17px;margin:10px 4px}
.frame{position:relative;background:#fff;border:1px solid #e3e7ef;border-radius:12px;overflow:auto;box-shadow:0 6px 24px rgba(20,33,61,.10)}
.pg{position:relative;transform-origin:0 0}.pg.plain{padding:20px;width:auto!important;height:auto!important}
.mk{position:absolute;left:0;top:0;font-family:"Noto Sans TC","Microsoft JhengHei","PingFang TC",system-ui,sans-serif}.mk>div{position:absolute;box-sizing:border-box;overflow:hidden}
.wm{position:absolute;inset:0;z-index:99;pointer-events:none;background-image:${wm};background-repeat:repeat}
footer{position:fixed;left:0;right:0;bottom:0;z-index:100;background:${esc(dark)};color:#fff;font-size:12px;text-align:center;padding:8px 10px;opacity:.94}
@media print{footer{position:static}.frame{box-shadow:none}.page{break-inside:avoid-page}}
</style></head><body>
<header><h1>${esc(o.company || '')}${o.industry ? '（' + esc(o.industry) + '）' : ''} 網站藍圖</h1>
<div class="meta">${o.ref ? '藍圖編號 #' + esc(o.ref) + '｜' : ''}由 ${BP_BRAND} AI 智能架站企劃師產生｜${today}｜AI 示意稿，圖片位置為示意</div>
<div class="pal">${pal}</div><div class="meta">${esc(o.colorReason || '')}</div><nav>${nav}</nav></header>
<main>${pages}</main>
<footer>${o.ref ? '#' + esc(o.ref) + '｜' : ''}© ${new Date().getFullYear()} ${BP_BRAND} Antipode TechMaker｜本藍圖為 AI 規劃示意稿，版面與文案著作權屬${BP_BRAND}，未經授權請勿商業使用</footer>
<script>
(function(){function fit(){document.querySelectorAll('.pg[data-w]').forEach(function(p){var f=p.parentNode,W=+p.dataset.w,H=+p.dataset.h,k=Math.min(1,f.clientWidth/W);p.style.transform='scale('+k+')';f.style.height=Math.round(H*k)+'px';});}
window.addEventListener('resize',fit);fit();})();
</script>
</body></html>`;
}
function downloadBlueprint(o) {
  const html = blueprintHTML(o);
  const name = ((o.company || '網站') + '_網站藍圖' + (o.ref ? '_' + o.ref : '') + '_對蹠點.html').replace(/[\\/:*?"<>|]/g, '_');
  const blob = new Blob([html], {type: 'text/html;charset=utf-8'});
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a'); a.href = url; a.download = name;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 60000);
  return name;
}
