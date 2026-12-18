/* Block-based blueprint renderer shared by /planner, the admin lead viewer and the downloaded file.
   Input: the planner result {track, company, industry, hours, features, colors, site, edu, sdg, oa_id, ref}. */
(function (G) {
  const E = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;'}[c]));
  const hx = h => { h = String(h || '#888888').replace('#', ''); if (h.length === 3) h = h.split('').map(c => c + c).join(''); return [0, 2, 4].map(i => parseInt(h.substr(i, 2), 16) || 0); };
  const lum = h => { const [r, g, b] = hx(h); return (0.2126 * r + 0.7152 * g + 0.0722 * b) / 255; };
  const mix = (a, b, t) => '#' + hx(a).map((v, i) => Math.round(v * (1 - t) + hx(b)[i] * t).toString(16).padStart(2, '0')).join('');
  const SDG = {1: ['#E5243B', '消除貧窮'], 2: ['#DDA63A', '終結飢餓'], 3: ['#4C9F38', '健康與福祉'], 4: ['#C5192D', '優質教育'], 5: ['#FF3A21', '性別平權'],
    6: ['#26BDE2', '潔淨水與衛生'], 7: ['#FCC30B', '可負擔的潔淨能源'], 8: ['#A21942', '合適的工作及經濟成長'], 9: ['#FD6925', '工業化、創新及基礎建設'],
    10: ['#DD1367', '減少不平等'], 11: ['#FD9D24', '永續城鄉'], 12: ['#BF8B2E', '負責任的消費與生產'], 13: ['#3F7E44', '氣候行動'], 14: ['#0A97D9', '保育海洋生態'],
    15: ['#56C02B', '保育陸域生態'], 16: ['#00689D', '和平、正義及健全制度'], 17: ['#19486A', '多元夥伴關係']};
  const WD = ['日', '一', '二', '三', '四', '五', '六'];
  const IMG = "url(\"data:image/svg+xml;charset=utf-8," + encodeURIComponent('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 400 260" preserveAspectRatio="xMidYMid slice"><rect width="400" height="260" fill="#C4CBD3"/><circle cx="110" cy="95" r="22" fill="#F1F3F5"/><path d="M0 200 C60 150 110 160 160 205 C220 120 260 60 320 70 C360 80 385 120 400 150 V260 H0Z" fill="#F1F3F5"/></svg>') + "\")";

  function theme(cols) {
    const c = (cols || []).map(x => x.hex || x);
    const [c1, c2, c3, c4, c5] = [c[0] || '#2B4C7E', c[1] || '#8FA3BF', c[2] || '#C9A227', c[3] || '#14213D', c[4] || '#F5F7FA'];
    const btn = (lum(c3) > 0.15 && lum(c3) < 0.62) ? c3 : (lum(c1) < 0.62 ? c1 : c4);
    const head = lum(c1) < 0.62 ? c1 : c4;
    return {c1, c2, c3, c4, c5, btn, head, heroText: lum(c1) < 0.6 ? '#fff' : c4, band: btn, bandText: lum(btn) < 0.6 ? '#fff' : c4};
  }
  const has = (r, f) => (r.features || []).includes(f);
  function pages(r) {
    const p = [{id: 'home', name: '首頁'}];
    if (r.track === 'regulated') p.push({id: 'shop', name: '商城'}, {id: 'cal', name: '活動日曆'});
    else {
      p.push({id: 'svc', name: '服務'});
      if (has(r, 'cart')) p.push({id: 'shop', name: '商城'});
      if (has(r, 'booking')) p.push({id: 'cal', name: '活動日曆'});
    }
    if (has(r, 'social')) p.push({id: 'fb', name: '我們的FB動態'});
    if (has(r, 'form')) p.push({id: 'contact', name: '聯繫我們'});
    p.push({id: 'admin', name: '我的商店後台'});
    return p;
  }

  /* ---------- blocks ---------- */
  const sec = (inner, cls, style) => `<section class="b ${cls || ''}" ${style ? `style="${style}"` : ''}><div class="w">${inner}</div></section>`;
  const head2 = (eb, title, center, btn) => `<div class="hd ${center ? 'ctr' : ''}"><div>${eb ? `<div class="eb">${E(eb)}</div>` : ''}<h2>${E(title)}</h2></div>${btn ? `<a class="ob">${E(btn)}</a>` : ''}</div>`;
  const img = (cls) => `<div class="im ${cls || ''}"></div>`;
  const md = iso => { const d = new Date(iso + 'T00:00:00'); return `${d.getMonth() + 1}/${d.getDate()}（${WD[d.getDay()]}）`; };

  function hero(r) {
    const h = r.site.hero;
    return `<section class="b hero"><div class="w hw"><div class="ht"><div class="eb">${E(h.eyebrow)}</div><h1>${E(h.title)}</h1><p>${E(h.subtitle)}</p><a class="btn sq">${E(h.cta)}</a></div>${img('hi')}</div></section>`;
  }
  function banner(t) { return `<section class="b banner"><div class="w"><h1>${E(t)}</h1></div></section>`; }
  function products(r, n) {
    const ps = (r.site.products || []).slice(0, n);
    return sec(head2('店長推薦', '精選商品', false, r.track === 'regulated' ? '去採購' : '') + `<div class="g3">${ps.map(p => `<div class="cd">${img()}<div class="cb"><h3>${E(p.name)}</h3><div class="pr">${E(p.price)}</div><p>${E(p.desc)}</p><a class="btn pill">查看商品</a></div></div>`).join('')}</div>`);
  }
  function testimonials() {
    const one = `<div class="tc"><div class="av"></div><div class="qm">“</div><p>（請換成顧客的真實回饋）</p><b>顧客暱稱</b><small>購買的商品或參加的活動</small></div>`;
    return sec(head2('來自真實顧客的回饋', '顧客怎麼說', true) + `<div class="g3">${one}${one}${one}</div>`, 'band');
  }
  function eventCards(r) {
    const ev = r.site.events || [], sch = r.site.schedule || [];
    const cards = ev.map((e, i) => { const s = sch.find(x => x.ev === i); return `<div class="cd">${img()}<div class="cb"><h3>${E(e.name)}</h3><div class="pr">${s ? md(s.date) : ''} ${E(e.time)}</div><p>地點：${E(e.place)}</p><a class="btn pill">立即預約</a></div></div>`; });
    return sec(head2('歡迎報名', '近期活動', false, '查看更多') + `<div class="g3">${cards.join('')}</div>`);
  }
  function fbFeed(r, limit) {
    const all = r.site.fb_posts || [], posts = limit ? all.slice(0, limit) : all;
    const more = limit && all.length ? `<div style="text-align:center;margin-top:6px"><a class="ob" data-goto="fb">查看全部 FB 動態 →</a></div>` : '';
    const ago = d => d < 7 ? `${d} day${d > 1 ? 's' : ''} ago` : `${Math.round(d / 7)} week${d >= 14 ? 's' : ''} ago`;
    const card = p => `<div class="fp"><div class="fph"><span class="fpa"></span><div><b>${E(r.company)}</b><small>${ago(p.days_ago)}</small></div></div><div class="fpt">${E(p.text)}</div><div class="fpm">🖼 Photo</div><div class="fpl">View on Facebook<br>Share</div></div>`;
    const cols = [[], [], []]; posts.forEach((p, i) => cols[i % 3].push(card(p)));
    if (!posts.length) cols[0].push('<p class="mu">（串接後會自動顯示粉絲專頁的最新貼文）</p>');
    return sec(`<div class="fbx"><div class="fbt"><b>${E(r.company)}</b><div>${E(r.site.fb_bio || '')}</div></div><div class="fbc">${cols.map(c => `<div>${c.join('')}</div>`).join('')}</div>${more}</div>`);
  }
  function faq(r) {
    const f = r.site.faq || [];
    if (!f.length) return '';
    return sec(head2('FAQ', '常見問題', true) + `<div class="fq">${f.map((x, i) => `<details ${i ? '' : 'open'}><summary>${E(x.q)}</summary><p>${E(x.a)}</p></details>`).join('')}</div>`);
  }
  function form(r) {
    return sec(`<div class="fm"><div><div class="eb">CONTACT</div><h2>有任何問題，歡迎留言</h2><p>留下聯絡方式，我們會盡快回覆你。</p>${r.hours ? `<p class="mu">營業時間：${E(r.hours)}</p>` : ''}</div><div class="fi2"><div class="in">姓名</div><div class="in">電話</div><div class="in">Email</div><div class="in ta">想詢問的內容</div><a class="btn sq">送出</a></div></div>`, 'soft');
  }
  function calc(r) {
    const c = r.site.calc;
    return sec(`<div class="cc"><h2>${E(c.title)}</h2><div class="cf">${c.fields.map(f => `<label>${E(f)}<div class="in">請輸入</div></label>`).join('')}</div><div class="cr"><span>${E(c.result)}</span><b>NT$ ——</b></div>${c.note ? `<p class="mu">${E(c.note)}</p>` : ''}<a class="btn sq">立即試算</a></div>`);
  }
  function newsletter(r) {
    const n = r.site.newsletter;
    return sec(`<div class="nl"><div><h2>${E(n.title)}</h2><p>${E(n.desc)}</p></div><div class="nf"><div class="in">輸入你的 Email</div><a class="btn sq">訂閱</a></div></div>`, 'soft');
  }
  function services(r, big) {
    const s = r.site.services || [];
    return sec(head2('SERVICES', big ? '服務項目' : '我們提供的服務', !big) + `<div class="g3">${s.map(x => `<div class="sv"><span class="ic"></span><h3>${E(x.title)}</h3><p>${E(x.desc)}</p>${big ? '<a class="ob">了解更多</a>' : ''}</div>`).join('')}</div>`);
  }
  function about(r) {
    const a = r.site.about;
    return sec(`<div class="ab">${img('ai')}<div><div class="eb">ABOUT</div><h2>${E(a.title)}</h2><p>${E(a.story)}</p></div></div>`) +
      sec(head2('', '我們的堅持', true) + `<div class="g3">${(a.values || []).map(v => `<div class="sv"><span class="ic"></span><h3>${E(v.title)}</h3><p>${E(v.desc)}</p></div>`).join('')}</div>`, 'soft');
  }
  function shop(r) {
    const ps = r.site.products || [];
    return banner('商城') + sec(`<div class="sb"><span>顯示第 1 至 ${ps.length} 項結果，共 ${ps.length} 項</span><span class="sel">預設排序 ▾</span></div><div class="g4">${ps.map(p => `<div class="sp">${img('si')}<h3>${E(p.name)}</h3><div class="pr">${E(p.price)}</div><small>${E(p.tag)}</small><a class="btn sq">加入購物車</a></div>`).join('')}</div>`);
  }
  function calendar(r) {
    const ev = r.site.events || [], sch = r.site.schedule || [];
    const first = sch.length ? new Date(sch[0].date + 'T00:00:00') : new Date();
    const y = first.getFullYear(), m = first.getMonth(), start = new Date(y, m, 1).getDay(), days = new Date(y, m + 1, 0).getDate();
    const today = new Date(); const isToday = d => today.getFullYear() === y && today.getMonth() === m && today.getDate() === d;
    let cells = '';
    for (let i = 0; i < start; i++) cells += '<div class="dc em"></div>';
    for (let d = 1; d <= days; d++) {
      const iso = `${y}-${String(m + 1).padStart(2, '0')}-${String(d).padStart(2, '0')}`;
      const evs = sch.filter(s => s.date === iso).map(s => `<span class="ch">${E((ev[s.ev] || {}).name)}</span>`).join('');
      cells += `<div class="dc"><span class="dn ${isToday(d) ? 'td' : ''}">${d}</span>${evs}</div>`;
    }
    const list = sch.map(s => { const e = ev[s.ev] || {}; return `<div class="er"><b>${md(s.date)}</b><strong>${E(e.name)}</strong><span class="mu">${E(e.price)}</span><a class="btn pill sm">預約</a></div>`; }).join('');
    return sec(`<h1 class="pt">活動日曆</h1><div class="mn"><span class="ar">‹</span><b>${y} 年 ${m + 1} 月</b><span class="ar">›</span></div><div class="cal">${WD.map(w => `<div class="wd">${w}</div>`).join('')}${cells}</div><h3 class="lt">近期活動</h3><div class="el">${list}</div>`);
  }
  /* teaching-material tool: upload + generate (demo); results are pre-generated from the form answers */
  function eduTool(r) {
    const ed = r.edu || {};
    const units = (ed.units || []).map((u, i) => `<div class="un"><b>單元 ${i + 1}｜${E(u.title)}</b><small>學習目標：${E(u.goal)}</small><ul>${(u.points || []).map(p => `<li>${E(p)}</li>`).join('')}</ul>${u.quiz ? `<div class="qz">小測驗：${E(u.quiz)}</div>` : ''}</div>`).join('');
    return `<div class="edt" data-edu><div class="up"><div class="upi">⬆</div><b>上傳店家資料</b><small>員工手冊、商品說明、作業流程…（PDF／Word／Excel）</small><div class="fch">📄 店家簡介.pdf <span>示意</span></div></div>
      <div class="eo"><label>教材類型<div class="in">新進人員入門教材 ▾</div></label><label>適用對象<div class="in">${E(ed.audience || '新進夥伴')}</div></label></div>
      <a class="btn sq edb" data-act="edu-gen">✨ 一鍵生成教材</a><div class="eld">正在整理資料、產生教材…</div>
      <div class="ers">${units ? `<div class="et">${E(ed.title)}</div>${units}<div class="mu">可再產生考核題庫、匯出 Word／PDF</div>` : '<p class="mu">教材示範暫時無法產生</p>'}</div></div>`;
  }
  function admin(r) {
    const menu = [['ov', '總覽'], ['', '圖片與檔案'], ['', '網站頁面'], ['', '訂單與商店'], ['', '商品'], ['', '金流與物流'], ['', '商店資料'], ['', '銷售報表'], ['', '客服按鈕'], ['edu', '教學教材'], ['', '預約管理'], ['', 'FB 動態牆'], ['', '查看我的商店'], ['', '登出']];
    return `<div class="adm"><aside><div class="lg">${E(r.company)}<small>商店後台</small></div>${menu.map(([k, x]) => `<div class="mi ${k === 'ov' ? 'on' : ''}" ${k ? `data-act="adm-${k}"` : ''}>${x}${k === 'edu' ? ' <span class="nw">NEW</span>' : ''}</div>`).join('')}</aside><main>
      <div data-view="ov"><h1>營運總覽</h1><div class="ag">
        <div class="pn"><h4>商店狀態</h4><div class="kv"><span>本月淨銷售額</span><b>NT$0</b></div><div class="kv"><span>正在等待處理</span><b>0 筆訂單</b></div><div class="kv"><span>庫存不足</span><b>0 個商品</b></div></div>
        <div class="pn"><h4>快速開始</h4><a class="btn sq blk">＋ 新增商品</a><a class="btn sq blk">查看訂單</a><a class="btn sq blk">查看我的商店</a></div>
      </div><p class="mu" style="margin-top:14px">👉 點左側「教學教材」試試教材一鍵生成</p></div>
      <div data-view="edu" style="display:none"><h1>教學教材</h1>${eduTool(r)}</div>
      <p class="nt">此為後台示意畫面，正式開通後由專人協助設定。</p></main></div>`;
  }
  /* --- blocks rearranged from 版型1 服務頁 / 版型2 關於頁 / 版型3 聯繫我們 --- */
  function heroTri(r, variant) {   // left dark text panel + centre image + right light column
    const h = r.site.hero, ab = r.site.about || {};
    const right = variant === 'info'
      ? [['營業時間', r.hours || '請店家填寫'], ['電話', '請店家填寫'], ['地址', '請店家填寫'], ['LINE', '加入好友諮詢'], ['服務方式', '來店／線上預約']].map(([k, v]) => `<div class="tri-i"><b>${E(k)}</b><span>${E(v)}</span></div>`).join('')
      : `<p>${E((ab.story || '').slice(0, 90))}${(ab.story || '').length > 90 ? '…' : ''}</p><b class="tri-l">${E(ab.title || '關於我們')}</b><a class="tri-a">閱讀更多 →</a>`;
    const title = variant === 'info' ? '我們的服務' : h.title, sub = variant === 'info' ? ((r.site.services || []).map(x => x.title).join('・')) : h.subtitle;
    return `<section class="b tri"><div class="w trw"><div class="tri-t"><div class="eb">${E(h.eyebrow)}</div><h1>${E(title)}</h1><p>${E(sub)}</p><a class="btn sq lt">${E(h.cta)}</a></div>${img('tri-m')}<div class="tri-r">${right}</div></div></section>`;
  }
  function intro(r) {               // 版型2 關於頁 #2: text left, image right
    const a = r.site.about || {};
    return sec(`<div class="ab rev"><div><div class="eb">ABOUT</div><h2>${E(a.title)}</h2><p>${E(a.story)}</p><a class="btn sq" style="margin-top:16px">認識我們</a></div>${img('ai')}</div>`);
  }
  function productsSmall(r) {       // 版型1 服務頁 #3: title + 3 columns small image + text
    const ps = (r.site.products || []).slice(0, 3);
    return sec(head2('店長推薦', '精選商品', false) + `<div class="g3">${ps.map(p => `<div class="ps">${img('psi')}<h3>${E(p.name)}</h3><div class="pr">${E(p.price)}</div><p>${E(p.desc)}</p><a class="ob">查看商品</a></div>`).join('')}</div>`);
  }
  function quoteBand() {            // 版型1 服務頁 #8: dark band, icon, quote, button
    return `<section class="b qb"><div class="w"><div class="qi">“</div><h2>（請換成顧客的真實回饋）</h2><p>顧客暱稱｜購買的商品或參加的活動</p><a class="btn sq lt">看更多顧客分享</a></div></section>`;
  }
  function lineCta(r) {             // 版型1 服務頁 #5: full-width image, centred title + button
    return `<section class="b lc"><div class="w"><h2>加入 ${E(r.company)} LINE 好友</h2><p>最新消息、預約與優惠，第一時間通知你</p><a class="btn sq" style="background:#06C755">加入好友</a></div></section>`;
  }
  function svcChecker(r) {          // 版型2 關於頁 #3: title + 2x3 checkerboard of text tiles and images
    const sv = r.site.services || [];
    const t = i => sv[i] ? `<div class="ck-t"><h3>${E(sv[i].title)}</h3><p>${E(sv[i].desc)}</p></div>` : img('ck-i');
    return sec(head2('SERVICES', '服務項目', false) + `<div class="ck">${t(0)}${img('ck-i')}${t(1)}${img('ck-i')}${t(2)}${img('ck-i')}</div>`);
  }
  function faqGrid(r) {             // 版型2 關於頁 #4: title + 2-column Q&A
    const f = r.site.faq || [];
    if (!f.length) return '';
    return sec(head2('FAQ', '常見問題', false) + `<div class="fg">${f.map(x => `<div><h3>${E(x.q)}</h3><p>${E(x.a)}</p></div>`).join('')}</div>`);
  }
  function course(r) {              // 版型2 關於頁 #5: light text panel left + big image right
    const a = r.site.about || {}, v = a.values || [];
    return sec(`<div class="co"><div class="co-t"><div class="eb">OUR PROMISE</div><h2>我們的堅持</h2>${v.map(x => `<p><b>${E(x.title)}</b>　${E(x.desc)}</p>`).join('')}<a class="btn sq" style="margin-top:14px">預約諮詢</a></div>${img('co-i')}</div>`);
  }
  function contactPage(r) {         // 版型3 聯繫我們: hero, info band, form, newsletter
    const info = [['☎', '電話', '請店家填寫'], ['✉', 'Email', '請店家填寫'], ['⌖', '地址', r.hours ? '營業時間 ' + r.hours : '請店家填寫']];
    return `<section class="b ch1"><div class="w chw"><div><h1>有任何問題，<br>歡迎與我們聯繫</h1><p>不論是商品、預約或合作洽詢，留下訊息後我們會盡快回覆你。</p></div>${img('ch-i')}</div></section>
      <section class="b ib"><div class="w ibw">${info.map(([i, t, v]) => `<div><span class="ibi">${i}</span><b>${t}</b><small>${E(v)}</small></div>`).join('')}</div></section>
      ${sec(`<h2 style="text-align:center">留言給我們</h2><div class="cf2"><div class="row2"><div class="in">姓名</div><div class="in">Email</div></div><div class="in">主旨</div><div class="in ta">想詢問的內容</div><a class="btn sq">送出</a></div>`)}
      ${has(r, 'newsletter') ? newsletterSplit(r) : ''}`;
  }
  function newsletterSplit(r) {     // 版型3 #4: image left + dark panel with email input
    const n = r.site.newsletter;
    return sec(`<div class="ns">${img('ns-i')}<div class="ns-p"><h2>${E(n.title)}</h2><p>${E(n.desc)}</p><div class="nf"><div class="in">輸入你的 Email</div><a class="btn sq lt">訂閱</a></div></div></div>`);
  }
  function header(r, cur) {
    const ps = pages(r), items = ps.filter(p => p.id !== 'admin').map(p => [p.id, p.name]).concat([['admin', '我的商店後台']]);
    const icons = (r.track === 'regulated' || has(r, 'cart')) ? '<span class="hi1">◯</span><span class="hi1">🛒</span>' : '';
    return `<header class="hdr"><div class="w hw2"><b class="logo">${E(r.company)}</b><nav>${items.map(([id, t]) => `<a ${id ? `data-goto="${id}"` : ''} class="${id === cur ? 'on' : ''}">${t}</a>`).join('')}</nav><div class="hic">${icons}</div></div></header>`;
  }
  function footer(r) {
    const sd = (r.sdg || []).filter(n => SDG[n]);
    const sdg = sd.length ? `<div class="fsdg"><div class="st">本店關注的永續發展目標</div><div class="sr">${sd.map(n => `<div class="sq2" style="background:${SDG[n][0]}"><b>${n}</b><span>${SDG[n][1]}</span></div>`).join('')}</div></div>` : '<div class="fsdg"></div>';
    return `<footer class="ftr"><div class="w"><div class="fc">${sdg}<div class="fmid"><b class="fn">${E(r.company)}</b>${r.hours ? `<p>營業時間：${E(r.hours)}</p>` : ''}<p>地址、電話（請店家填寫）</p></div><div class="fk">${pages(r).filter(p => p.id !== 'admin').map(p => `<a data-goto="${p.id}">${p.name}</a>`).join('')}</div></div><div class="cp">© ${new Date().getFullYear()} ${E(r.company)} All rights reserved.</div></div></footer>`;
  }
  function pageBody(r, id) {
    if (id === 'admin') return admin(r);
    const nlHome = has(r, 'newsletter') && !has(r, 'form');
    let b = '';
    if (id === 'home') {
      if (r.track === 'regulated') {
        b = hero(r) + products(r, 3) + testimonials() + eventCards(r) + faq(r);
        if (has(r, 'social')) b += fbFeed(r, 3);
      } else {
        b = heroTri(r, 'news') + intro(r);
        if (has(r, 'products')) b += productsSmall(r);
        if (has(r, 'booking')) b += eventCards(r);
        b += quoteBand();
        if (has(r, 'social')) b += fbFeed(r, 3);
        b += lineCta(r);
      }
      if (nlHome) b += newsletterSplit(r);
    } else if (id === 'svc') b = heroTri(r, 'info') + svcChecker(r) + faqGrid(r) + course(r);
    else if (id === 'shop') b = shop(r);
    else if (id === 'cal') b = calendar(r);
    else if (id === 'contact') b = contactPage(r);
    else if (id === 'fb') b = banner('我們的FB動態') + fbFeed(r);
    return header(r, id) + b + footer(r);
  }

  /* ---------- floating contact widget (AI 客服 + 社群整合) ---------- */
  const ICON = {
    ai: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 2l1.8 5.2L19 9l-5.2 1.8L12 16l-1.8-5.2L5 9l5.2-1.8zM19 14l.9 2.6 2.6.9-2.6.9L19 21l-.9-2.6-2.6-.9 2.6-.9z"/></svg>',
    line: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 3C6.5 3 2 6.6 2 11c0 3.9 3.5 7.2 8.3 7.9.3.1.8.2.9.5.1.3.1.7 0 1l-.1.9c0 .3-.2 1 .9.5s5.9-3.5 8-6C21.4 14.3 22 12.7 22 11c0-4.4-4.5-8-10-8z"/></svg>',
    msg: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 2C6.4 2 2 6.1 2 11.7c0 2.9 1.2 5.5 3.2 7.3v3.5l3-1.7c1.2.3 2.5.5 3.8.5 5.6 0 10-4.1 10-9.6S17.6 2 12 2zm1 12.9l-2.5-2.7-5 2.7 5.5-5.8 2.6 2.7 4.9-2.7z"/></svg>',
    mail: '<svg viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="2"><rect x="3" y="5" width="18" height="14" rx="2"/><path d="M3 7l9 6 9-6"/></svg>',
    map: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 2a7 7 0 00-7 7c0 5.2 7 13 7 13s7-7.8 7-13a7 7 0 00-7-7zm0 9.5A2.5 2.5 0 1112 6.5a2.5 2.5 0 010 5z"/></svg>',
    chat: '<svg viewBox="0 0 24 24" fill="currentColor"><path d="M12 3C6.5 3 2 6.8 2 11.5c0 2.3 1.1 4.4 2.9 5.9L4 21l4.2-2.1c1.2.4 2.5.6 3.8.6 5.5 0 10-3.8 10-8.5S17.5 3 12 3z"/></svg>'
  };
  function widget(r) {
    const items = [['ai', '線上客服', '#EAF2FF', '#2F6BFF'], ['line', 'LINE', '#E3F8EC', '#06C755'], ['msg', 'Messenger', '#E9E5FF', '#6A5BFF'], ['mail', 'Email', '#E5E7EB', '#4B5563'], ['map', '地圖導航', '#FFE1E1', '#E53935']];
    const chat = (r.site.chat || []).map(c => `<div class="u">${E(c.q)}</div><div class="a">${E(c.a)}</div>`).join('');
    const oa = encodeURIComponent(r.oa_id || '@your_line_oa');
    return `<div class="wg open" data-wg>
      <div class="wp on" data-panel="ai"><div class="wh" style="background:#2F6BFF">${ICON.ai}<b>線上客服</b><span data-act="close">✕</span></div><div class="wb"><div class="a">你好！這裡是 ${E(r.company)} 線上客服，有什麼可以幫你？</div>${chat}</div><div class="wi">輸入訊息…<span class="mu">示意</span></div></div>
      <div class="wp" data-panel="line"><div class="wh" style="background:#06C755">${ICON.line}<b>${E(r.company)} 官方帳號</b><span data-act="close">✕</span></div><div class="wb ln"><div class="a">感謝你的詢問！加入好友後，就能直接在 LINE 和我們聊聊 😊</div><a class="lb" target="_blank" rel="noopener" data-act="line-go" href="https://line.me/R/ti/p/${oa}">加入好友開始諮詢</a></div></div>
      <div class="wt" data-toast></div>
      <div class="wl">${items.map(([k, t, bg, fg]) => `<div class="wr" data-act="${k}"><span class="lab">${t}</span><span class="ci" style="background:${bg};color:${fg}">${ICON[k]}</span></div>`).join('')}</div>
      <div class="wm2"><span class="lab">聯絡我們</span><span class="mb" data-act="toggle" data-drag title="可拖曳移動">${ICON.chat}<i>✕</i></span></div></div>`;
  }
  function bindWidget(root) {
    let dragged = false;
    root.addEventListener('pointerdown', ev => {
      const h = ev.target.closest('[data-drag]'); if (!h) return;
      ev.preventDefault();
      const wg = h.closest('[data-wg]'), box = wg.offsetParent || document.body;
      const sx = ev.clientX, sy = ev.clientY, r0 = wg.getBoundingClientRect(), b0 = box.getBoundingClientRect();
      const fixed = getComputedStyle(wg).position === 'fixed';
      dragged = false;
      const mv = e => {
        const dx = e.clientX - sx, dy = e.clientY - sy;
        if (!dragged && Math.abs(dx) + Math.abs(dy) < 6) return;
        dragged = true; e.preventDefault();
        const W = fixed ? innerWidth : b0.width, H = fixed ? innerHeight : b0.height;
        const L = Math.max(0, Math.min(W - r0.width, r0.left - (fixed ? 0 : b0.left) + dx));
        const T = Math.max(0, Math.min(H - r0.height, r0.top - (fixed ? 0 : b0.top) + dy));
        wg.style.left = L + 'px'; wg.style.top = T + 'px'; wg.style.right = 'auto'; wg.style.bottom = 'auto';
        wg.classList.toggle('pr', L < 320);  // near the left edge: open chat windows on the right side
      };
      const up = () => { removeEventListener('pointermove', mv); removeEventListener('pointerup', up); };
      addEventListener('pointermove', mv); addEventListener('pointerup', up);
    });
    root.addEventListener('click', ev => {
      const t = ev.target.closest('[data-act]'); if (!t) return;
      const act = t.dataset.act;
      if (act === 'line-go') { if (window.PL_LINE_GO) { ev.preventDefault(); window.PL_LINE_GO(); } return; }
      if (act === 'edu-gen') {
        const ed = t.closest('[data-edu]'); ed.classList.remove('done'); ed.classList.add('busy');
        setTimeout(() => { ed.classList.remove('busy'); ed.classList.add('done'); }, 1400); return;
      }
      if (act.indexOf('adm-') === 0) {
        const adm = t.closest('.adm'), v = act.slice(4);
        adm.querySelectorAll('[data-view]').forEach(x => x.style.display = x.dataset.view === v ? '' : 'none');
        adm.querySelectorAll('.mi').forEach(x => x.classList.toggle('on', x === t)); return;
      }
      if (act === 'toggle' && dragged) { dragged = false; return; }
      const wg = t.closest('[data-wg]'); if (!wg) return;
      const panels = wg.querySelectorAll('[data-panel]'), toast = wg.querySelector('[data-toast]');
      panels.forEach(p => p.classList.remove('on')); toast.classList.remove('on');
      if (act === 'toggle') wg.classList.toggle('open');
      else if (act === 'ai' || act === 'line') wg.querySelector(`[data-panel="${act}"]`).classList.add('on');
      else if (act !== 'close') { toast.textContent = '示意：正式網站會連到你的 ' + ({msg: 'Messenger', mail: 'Email', map: 'Google 地圖'}[act] || ''); toast.classList.add('on'); }
    });
  }

  function css(t, scope) {
    const S = scope || '.bp';
    return `${S}{--c1:${t.c1};--c2:${t.c2};--c4:${t.c4};--c5:${t.c5};--bt:${t.btn};--hd:${t.head};color:#2a2f3a;font-family:"Noto Sans TC","Microsoft JhengHei","PingFang TC",system-ui,sans-serif;background:#fff;line-height:1.6;font-size:15px;position:relative}
${S} *{box-sizing:border-box}${S} h1,${S} h2,${S} h3,${S} p{margin:0}${S} a{cursor:pointer;text-decoration:none}
${S} .w{max-width:1040px;margin:0 auto;padding:0 5%}${S} .b{padding:46px 0}${S} .mu{color:#8a909c;font-size:13px}${S} .nt{font-size:12px;color:#8a909c;margin-top:12px;text-align:center}
${S} .eb{font-size:13px;color:#8a909c;letter-spacing:1px;margin-bottom:4px}${S} h2{font-size:26px;color:var(--hd);font-weight:800}
${S} .hd{display:flex;justify-content:space-between;align-items:flex-end;gap:12px;margin-bottom:22px;flex-wrap:wrap}${S} .hd.ctr{justify-content:center;text-align:center}
${S} .btn{display:inline-block;background:var(--bt);color:#fff;font-weight:700;font-size:14px;padding:9px 22px;text-align:center}${S} .btn.pill{border-radius:999px;display:block}${S} .btn.sq{border-radius:3px}${S} .btn.sm{padding:5px 16px;font-size:13px;display:inline-block}${S} .btn.blk{display:block;margin:8px 0}
${S} .ob{border:2px solid var(--c1);color:var(--c1);padding:6px 18px;font-weight:700;font-size:13px;display:inline-block}
${S} .im{background:${IMG} center/cover no-repeat;border-radius:10px;aspect-ratio:3/2}
${S} .hdr{border-bottom:1px solid #eef0f3;background:#fff}${S} .hw2{display:flex;align-items:center;justify-content:space-between;gap:14px;padding-top:18px;padding-bottom:18px}
${S} .logo{font-size:20px;color:var(--hd);font-weight:800;white-space:nowrap}${S} nav{display:flex;gap:22px;flex-wrap:wrap;justify-content:center}${S} nav a{color:var(--c4);font-weight:700;font-size:14px}${S} nav a.on{color:var(--bt)}${S} .hic{display:flex;gap:12px;color:var(--c1)}
${S} .hero{background:var(--c1);color:${t.heroText}}${S} .hw{display:grid;grid-template-columns:1.1fr 1fr;gap:28px;align-items:center;padding-top:30px;padding-bottom:30px}
${S} .hero .eb{color:${t.heroText};opacity:.8}${S} .hero h1{font-size:40px;line-height:1.25;font-weight:900;margin:6px 0 16px}${S} .hero p{opacity:.92;margin-bottom:22px}${S} .hi{aspect-ratio:4/3;border-radius:0}
${S} .banner{background:var(--c1);text-align:center;padding:56px 0}${S} .banner h1{color:${t.heroText};font-size:40px;font-weight:900}
${S} .g3{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:18px}${S} .g4{display:grid;grid-template-columns:repeat(auto-fit,minmax(170px,1fr));gap:20px}
${S} .cd{background:#fff;border-radius:12px;box-shadow:0 4px 18px rgba(20,30,50,.08);padding:10px}${S} .cb{padding:12px 6px 6px}${S} .cb h3{color:var(--c1);font-size:16px}${S} .pr{color:var(--bt);font-weight:700;font-size:14px;margin:6px 0}${S} .cb p{font-size:13px;color:#6b7280;margin-bottom:14px}
${S} .band{background:${t.band};color:${t.bandText}}${S} .band h2{color:${t.bandText}}${S} .band .eb{color:${t.bandText};opacity:.85}
${S} .tc{background:#fff;color:#2a2f3a;border-radius:12px;padding:24px 16px;text-align:center}${S} .av{width:60px;height:60px;border-radius:50%;margin:0 auto;background:${IMG} center/cover;box-shadow:0 2px 8px rgba(0,0,0,.15)}${S} .qm{color:var(--bt);font-size:34px;font-weight:900;line-height:1;margin-top:10px}${S} .tc p{margin:6px 0 14px;font-size:14px}${S} .tc b{color:var(--bt);display:block}${S} .tc small{color:#8a909c}
${S} .soft{background:var(--c5)}
${S} .fb{background:#fff;border:1px solid #e6e9ef;border-radius:10px;padding:12px}${S} .fh{display:flex;gap:10px;align-items:center;margin-bottom:8px}${S} .fh small{display:block;color:#8a909c;font-size:12px}${S} .fa{width:36px;height:36px;border-radius:50%;background:var(--c1);color:#fff;display:flex;align-items:center;justify-content:center;font-weight:800}${S} .fl{margin-left:auto;background:#1877F2;color:#fff;width:22px;height:22px;border-radius:50%;text-align:center;font-weight:900;font-size:14px;line-height:22px}${S} .fb p{font-size:14px;margin-bottom:10px}${S} .fi{border-radius:6px}${S} .ff{font-size:12px;color:#6b7280;margin-top:8px;border-top:1px solid #eef0f3;padding-top:8px}
${S} .fq{max-width:760px;margin:0 auto}${S} details{border:1px solid #e6e9ef;border-radius:10px;margin-bottom:10px;background:#fff}${S} summary{cursor:pointer;padding:14px 16px;font-weight:700;color:var(--c4);list-style:none}${S} summary::after{content:"＋";float:right;color:var(--bt)}${S} details[open] summary::after{content:"－"}${S} details p{padding:0 16px 14px;color:#4b5563;font-size:14px}
${S} .fm{display:grid;grid-template-columns:1fr 1.2fr;gap:28px}${S} .fm p{margin-top:8px}${S} .in{border:1px solid #d9dde4;border-radius:6px;background:#fff;color:#9aa3b2;padding:10px 12px;font-size:14px;margin-bottom:10px}${S} .in.ta{height:90px}
${S} .cc{max-width:620px;margin:0 auto;background:#fff;border-radius:14px;box-shadow:0 4px 18px rgba(20,30,50,.08);padding:26px;text-align:center}${S} .cf{display:grid;grid-template-columns:repeat(auto-fit,minmax(160px,1fr));gap:12px;margin:18px 0;text-align:left}${S} .cf label{font-size:13px;color:#4b5563}${S} .cr{background:var(--c5);border-radius:10px;padding:14px;display:flex;justify-content:space-between;align-items:center;margin-bottom:10px}${S} .cr b{color:var(--bt);font-size:22px}${S} .cc .btn{margin-top:10px}
${S} .nl{display:flex;justify-content:space-between;align-items:center;gap:20px;flex-wrap:wrap}${S} .nl p{margin-top:6px;color:#4b5563}${S} .nf{display:flex;gap:8px;flex:1;max-width:420px}${S} .nf .in{flex:1;margin:0}
${S} .sv{background:#fff;border:1px solid #e6e9ef;border-radius:12px;padding:22px}${S} .ic{display:block;width:44px;height:44px;border-radius:50%;background:${mix(t.c1, '#ffffff', .8)};position:relative;margin-bottom:12px}${S} .ic::after{content:"";position:absolute;inset:30%;border-radius:30%;background:var(--c1)}${S} .sv h3{color:var(--c4);font-size:17px;margin-bottom:6px}${S} .sv p{color:#6b7280;font-size:14px;margin-bottom:10px}
${S} .ab{display:grid;grid-template-columns:1fr 1.2fr;gap:30px;align-items:center}${S} .ab p{margin-top:10px;color:#4b5563}
${S} .sb{display:flex;justify-content:space-between;font-size:13px;color:var(--c4);margin-bottom:18px}${S} .sel{background:#f3f4f6;padding:5px 14px}${S} .sp{text-align:center}${S} .si{border-radius:0;aspect-ratio:1/1}${S} .sp h3{color:var(--c1);font-size:16px;margin-top:12px}${S} .sp small{display:block;font-weight:700;font-size:12px;margin-bottom:8px}
${S} .pt{color:var(--c1);font-size:32px;font-weight:900;margin-bottom:20px}${S} .mn{display:flex;justify-content:center;align-items:center;gap:16px;margin-bottom:14px}${S} .mn b{color:var(--c1);font-size:20px}${S} .ar{width:30px;height:30px;border:1px solid #e6e9ef;border-radius:50%;text-align:center;line-height:28px}
${S} .cal{display:grid;grid-template-columns:repeat(7,1fr);border:1px solid #ece8e2;border-radius:10px;overflow:hidden;background:#faf8f5}${S} .wd{text-align:center;font-weight:700;padding:8px 0;background:#f3efe9;font-size:13px}${S} .dc{min-height:78px;border-top:1px solid #ece8e2;border-left:1px solid #ece8e2;padding:5px;font-size:12px;color:#6b7280}${S} .dc:nth-child(7n+1){border-left:0}${S} .dn{display:inline-block;width:22px;height:22px;line-height:22px;text-align:center}${S} .dn.td{background:var(--bt);color:#fff;border-radius:50%;font-weight:700}${S} .ch{display:block;background:${mix(t.btn, '#ffffff', .82)};color:#4b5563;border-radius:4px;padding:2px 6px;margin-top:3px;font-size:11px;white-space:nowrap;overflow:hidden;text-overflow:ellipsis}
${S} .lt{color:var(--c1);margin:26px 0 10px}${S} .el{border:1px solid #e6e9ef;border-radius:10px}${S} .er{display:flex;align-items:center;gap:16px;padding:12px 16px;border-top:1px solid #eef0f3}${S} .er:first-child{border-top:0}${S} .er b{color:var(--bt);min-width:90px}${S} .er .btn{margin-left:auto}
${S} .ftr{background:var(--c4);color:rgba(255,255,255,.85);padding:34px 0 18px;font-size:14px}${S} .fc{display:flex;justify-content:space-between;gap:20px;flex-wrap:wrap}${S} .fn{color:#fff;font-size:18px;display:block;margin-bottom:6px}${S} .fk{display:flex;gap:18px;flex-wrap:wrap}${S} .fk a{color:#fff}${S} .cp{border-top:1px solid rgba(255,255,255,.15);margin-top:20px;padding-top:12px;font-size:12px;text-align:center;opacity:.7}
${S} .sdg{margin-top:22px}${S} .st{font-size:13px;margin-bottom:8px;color:#fff}${S} .sr{display:flex;gap:8px;flex-wrap:wrap}${S} .sq2{width:86px;height:86px;border-radius:4px;color:#fff;padding:6px;display:flex;flex-direction:column}${S} .sq2 b{font-size:26px;line-height:1;font-weight:900}${S} .sq2 span{font-size:11px;line-height:1.3;margin-top:auto;font-weight:700}
${S} .adm{display:grid;grid-template-columns:200px 1fr;min-height:640px;background:#f3f4f6}${S} aside{background:#1e2533;color:#cfd5df;padding-bottom:20px}${S} .lg{background:#fff;color:var(--c4);font-weight:800;padding:16px;font-size:16px}${S} .lg small{display:block;color:#8a909c;font-weight:400;font-size:12px}${S} .mi{padding:9px 16px;font-size:14px}${S} .mi.on{background:var(--bt);color:#fff;font-weight:700}
${S} .adm main{padding:20px}${S} .adm h1{font-size:22px;font-weight:400;margin-bottom:14px}${S} .ag{display:grid;grid-template-columns:repeat(auto-fit,minmax(240px,1fr));gap:14px}${S} .pn{background:#fff;border:1px solid #dfe3e8;border-radius:6px;padding:14px}${S} .pn.wide{grid-column:1/-1}${S} .pn h4{margin:0 0 10px;font-size:15px}${S} .tg{font-size:11px;background:${mix(t.btn, '#ffffff', .8)};color:var(--c4);padding:1px 7px;border-radius:6px;font-weight:400}
${S} .kv{display:flex;justify-content:space-between;border-bottom:1px solid #f0f2f5;padding:6px 0;font-size:13px}${S} .et{font-weight:700;margin-bottom:8px}${S} .et small{font-weight:400;color:#8a909c;margin-left:8px}${S} .un{border-left:3px solid var(--bt);padding:6px 12px;margin-bottom:10px;background:#fafbfc}${S} .un small{display:block;color:#6b7280}${S} .un ul{margin:4px 0;padding-left:18px;font-size:13px}${S} .qz{font-size:13px;color:var(--c4);background:${mix(t.c1, '#ffffff', .88)};padding:4px 8px;border-radius:4px}
${S} .bq,${S} .ba{font-size:13px;padding:6px 10px;border-radius:8px;margin-top:8px}${S} .bq{background:#f3f4f6}${S} .ba{background:${mix(t.c1, '#ffffff', .85)}}${S} .bq small,${S} .ba small{display:block;font-size:11px;color:#8a909c}
${S} .wg{position:absolute;right:14px;bottom:14px;z-index:50;pointer-events:auto;user-select:none;-webkit-user-select:none;display:flex;flex-direction:column;align-items:flex-end;gap:10px;font-size:14px}${S} .wl{display:none;flex-direction:column;align-items:flex-end;gap:10px}${S} .wg.open .wl{display:flex}
${S} .wr,${S} .wm2{display:flex;align-items:center;gap:10px;cursor:pointer}${S} .lab{background:#fff;border-radius:999px;padding:6px 14px;font-weight:700;box-shadow:0 2px 10px rgba(0,0,0,.12);white-space:nowrap}${S} .ci{width:46px;height:46px;border-radius:50%;display:flex;align-items:center;justify-content:center}${S} .ci svg{width:22px;height:22px}
${S} .mb{width:58px;height:58px;border-radius:50%;background:var(--bt);color:#fff;display:flex;align-items:center;justify-content:center;box-shadow:0 4px 14px rgba(0,0,0,.2)}${S} .mb svg{width:26px;height:26px}${S} .mb i{display:none;font-style:normal;font-size:26px}${S} .wg.open .mb svg{display:none}${S} .wg.open .mb i{display:block}${S} .wg.open .wm2 .lab{display:none}
${S} .wp{display:none;position:absolute;right:calc(100% + 12px);bottom:0;width:290px;max-width:calc(100vw - 40px);background:#fff;border-radius:14px;box-shadow:0 8px 30px rgba(0,0,0,.22);overflow:hidden}${S} .wg.pr .wp{right:auto;left:calc(100% + 12px)}${S} .wg.narrow .lab{display:none}${S} .wg.narrow .wp{width:var(--pw,240px);right:calc(100% + 8px)}${S} .wg.narrow .wb{max-height:210px}${S} .wg.narrow .ci{width:40px;height:40px}${S} .wg.narrow .mb{width:50px;height:50px}${S} .wg.narrow{right:8px;bottom:8px;gap:8px}${S} .wg.narrow .wl{gap:8px} .wp{display:none;width:290px;background:#fff;border-radius:14px;box-shadow:0 8px 30px rgba(0,0,0,.22);overflow:hidden}${S} .wp.on{display:block}${S} .wh{color:#fff;display:flex;align-items:center;gap:8px;padding:10px 12px}${S} .wh svg{width:20px;height:20px}${S} .wh span{margin-left:auto;cursor:pointer}${S} .wb{padding:12px;max-height:260px;overflow:auto;background:#f5f7fb}${S} .wb.ln{background:#8CABD9}
${S} .wb .a,${S} .wb .u{max-width:85%;padding:8px 11px;border-radius:14px;margin-bottom:8px;font-size:13px}${S} .wb .a{background:#fff}${S} .wb .u{background:#2F6BFF;color:#fff;margin-left:auto}${S} .wb.ln .a{background:#fff}${S} .lb{display:block;background:#06C755;color:#fff;text-align:center;border-radius:8px;padding:9px;font-weight:700}${S} .wi{display:flex;justify-content:space-between;padding:10px 12px;color:#9aa3b2;border-top:1px solid #eef0f3}
${S} .btn.lt{background:#fff;color:var(--c4)}
${S} .tri{padding:0}${S} .trw{display:grid;grid-template-columns:1fr 1.25fr .8fr;max-width:1200px;padding:0}${S} .tri-t{background:var(--c4);color:#fff;padding:36px 28px}${S} .tri-t .eb{color:#fff;opacity:.7}${S} .tri-t h1{font-size:30px;line-height:1.3;font-weight:900;margin:8px 0 14px}${S} .tri-t p{opacity:.85;font-size:14px;margin-bottom:22px}
${S} .tri-m{border-radius:0;aspect-ratio:auto;min-height:340px}${S} .tri-r{background:#f3f4f6;padding:26px 20px;font-size:14px}${S} .tri-i{margin-bottom:14px}${S} .tri-i b{display:block;color:var(--c4)}${S} .tri-i span{color:#6b7280;font-size:13px}${S} .tri-r p{color:#4b5563;line-height:1.8}${S} .tri-l{display:block;margin-top:16px;color:var(--c4)}${S} .tri-a{color:var(--bt);font-weight:700;font-size:13px}
${S} .ab.rev{grid-template-columns:1.1fr 1fr}${S} .ps h3{color:var(--c4);font-size:16px;margin-top:12px}${S} .ps p{color:#6b7280;font-size:13px;margin-bottom:10px}${S} .psi{width:96px;aspect-ratio:1/1;border-radius:4px}
${S} .qb{background:var(--c4);color:#fff;text-align:center}${S} .qb h2{color:#fff;font-size:22px;margin:6px auto 10px;max-width:700px}${S} .qb p{opacity:.8;margin-bottom:18px}${S} .qi{font-size:40px;font-weight:900;color:var(--bt);line-height:1}
${S} .lc{background:linear-gradient(rgba(20,25,35,.45),rgba(20,25,35,.45)),${IMG} center/cover;color:#fff;text-align:center;padding:80px 0}${S} .lc h2{color:#fff}${S} .lc p{margin:8px 0 18px;opacity:.9}
${S} .ck{display:grid;grid-template-columns:repeat(3,1fr);gap:14px}${S} .ck-t{background:var(--c4);color:#fff;padding:22px;min-height:180px}${S} .ck-t h3{font-size:18px;margin-bottom:10px}${S} .ck-t p{opacity:.85;font-size:14px}${S} .ck-i{border-radius:0;aspect-ratio:auto;min-height:180px}
${S} .fg{display:grid;grid-template-columns:1fr 1fr;gap:22px 34px}${S} .fg h3{color:var(--c4);font-size:16px;margin-bottom:6px}${S} .fg p{color:#4b5563;font-size:14px}
${S} .co{display:grid;grid-template-columns:.9fr 1.3fr;border:1px solid #eef0f3}${S} .co-t{background:#f3f4f6;padding:28px}${S} .co-t p{color:#4b5563;font-size:14px;margin-top:8px}${S} .co-t b{color:var(--c4)}${S} .co-i{border-radius:0;aspect-ratio:auto;min-height:300px}
${S} .ch1{padding:40px 0 0}${S} .chw{display:grid;grid-template-columns:1fr 1.2fr;gap:30px;align-items:center}${S} .ch1 h1{font-size:34px;line-height:1.35;font-weight:900;color:var(--c4)}${S} .ch1 p{color:#4b5563;margin-top:14px}${S} .ch-i{aspect-ratio:4/3;border-radius:0}
${S} .ib{background:var(--c4);color:#fff;padding:26px 0}${S} .ibw{display:grid;grid-template-columns:repeat(3,1fr);gap:20px}${S} .ibw b{display:block}${S} .ibw small{opacity:.8}${S} .ibi{float:left;margin-right:10px;font-size:20px;color:var(--bt)}
${S} .cf2{max-width:740px;margin:22px auto 0}${S} .row2{display:grid;grid-template-columns:1fr 1fr;gap:12px}${S} .cf2 .in.ta{height:130px}
${S} .ns{display:grid;grid-template-columns:1fr 1fr}${S} .ns-i{border-radius:0;aspect-ratio:auto;min-height:240px}${S} .ns-p{background:var(--c4);color:#fff;padding:34px}${S} .ns-p h2{color:#fff}${S} .ns-p p{opacity:.85;margin:8px 0 18px}${S} .ns .nf{max-width:none;align-items:center}${S} .nf .in{margin:0}
${S} .fbx{max-width:900px;margin:0 auto}${S} .fbt{margin-bottom:18px;font-size:14px;white-space:pre-line;color:#333}${S} .fbt b{display:block;color:var(--bt);font-size:18px;margin-bottom:4px}
${S} .fbc{display:grid;grid-template-columns:repeat(3,1fr);gap:22px;align-items:start}${S} .fp{border-bottom:1px solid #ddd;padding-bottom:12px;margin-bottom:16px;font-size:13px;color:#222}${S} .fph{display:flex;gap:8px;align-items:center;margin-bottom:8px}${S} .fph b{color:var(--bt);font-size:12px;display:block}${S} .fph small{color:#888;font-size:11px}${S} .fpa{width:30px;height:30px;border-radius:50%;background:#d9dce1;flex:none}
${S} .fpt{white-space:pre-line;line-height:1.65}${S} .fpm{margin:10px 0 6px;color:#444}${S} .fpl{font-size:10px;color:#888;line-height:1.3}
${S} .fc{align-items:flex-start}${S} .fsdg{flex:0 0 200px}${S} .fmid{min-width:200px}${S} .fsdg .sr{display:grid;grid-template-columns:repeat(3,62px);gap:6px}${S} .fsdg .sq2{width:62px;height:62px;padding:4px}${S} .fsdg .sq2 b{font-size:20px}${S} .fsdg .sq2 span{font-size:9px}${S} .fk{flex:0 1 240px;justify-content:flex-end;gap:8px 16px}${S} .fth{display:grid;grid-template-columns:repeat(3,34px);gap:6px}${S} .fth i{display:block;width:34px;height:34px;background:${IMG} center/cover;opacity:.75}${S} .fmid{text-align:center;flex:1}
${S} .mb{touch-action:none;cursor:grab}${S} .nw{font-size:10px;background:var(--bt);color:#fff;border-radius:6px;padding:0 5px}
${S} .edt{background:#fff;border:1px solid #dfe3e8;border-radius:8px;padding:16px;max-width:760px}${S} .up{border:2px dashed #c9d1dc;border-radius:10px;padding:18px;text-align:center;background:#fafbfc}${S} .upi{font-size:24px;color:var(--bt)}${S} .up small{display:block;color:#8a909c;margin:4px 0 10px}${S} .fch{display:inline-block;background:#eef2f7;border-radius:6px;padding:4px 10px;font-size:13px}${S} .fch span{color:#8a909c;font-size:11px}
${S} .eo{display:grid;grid-template-columns:1fr 1fr;gap:12px;margin:14px 0 4px}${S} .eo label{font-size:13px;color:#4b5563}${S} .edb{display:block;font-size:15px;padding:11px}${S} .eld,${S} .ers{display:none;margin-top:14px}${S} .edt.busy .eld{display:block;color:var(--bt);font-weight:700}${S} .edt.done .ers{display:block}
${S} .wt{display:none;background:#1f2937;color:#fff;font-size:12px;padding:7px 12px;border-radius:8px;max-width:260px}${S} .wt.on{display:block}
@media (max-width:640px){${S} .hw,${S} .fm,${S} .ab,${S} .ab.rev,${S} .trw,${S} .ck,${S} .fg,${S} .co,${S} .chw,${S} .ibw,${S} .ns,${S} .fbc{grid-template-columns:1fr}${S} .fmid{text-align:left}${S} .hero h1{font-size:28px}${S} .banner h1{font-size:30px}${S} nav{gap:12px}${S} .hw2{flex-wrap:wrap}${S} .adm{grid-template-columns:1fr}${S} aside{display:none}${S} .dc{min-height:56px}${S} .ch{font-size:10px}${S} .er{flex-wrap:wrap;gap:6px}}
`;
  }

  /* Mount one page into `view` (a scrolling box); the widget sits in view.parentNode, outside the scroll. */
  function mountSite(view, r, pageId, onNav) {
    const t = theme(r.colors);
    let st = document.getElementById('bp-style');
    if (!st) { st = document.createElement('style'); st.id = 'bp-style'; document.head.appendChild(st); }
    st.textContent = css(t, '.bp');
    view.innerHTML = `<div class="bp">${pageBody(r, pageId)}</div>`;
    if (!view._bpBound) { bindWidget(view); view._bpBound = true; }
    view.scrollTop = 0;
    const frame = view.parentNode;
    frame.style.position = 'relative';
    let wg = frame.querySelector(':scope > .bp.wgbox');
    if (wg) wg.remove();
    if (pageId !== 'admin') {
      wg = document.createElement('div'); wg.className = 'bp wgbox'; wg.style.cssText = 'position:absolute;inset:0;background:none;z-index:40;pointer-events:none';
      wg.innerHTML = widget(r); frame.appendChild(wg); bindWidget(wg);
      if (frame.clientWidth < 640) {  // phones: icons only, chat window beside them, sized to the screen
        const w = wg.querySelector('[data-wg]'); w.classList.add('narrow');
        w.style.setProperty('--pw', Math.max(200, frame.clientWidth - 96) + 'px');
      }
    }
    view.querySelectorAll('[data-goto]').forEach(a => a.onclick = () => onNav && onNav(a.dataset.goto));
  }

  const BRAND_ZH = '對蹠點科技文化', BRAND_EN = 'Antipode TechMaker', BRAND = BRAND_ZH + ' ' + BRAND_EN;
  /* Standalone downloadable file: all pages as tabs, watermark, contact widget. */
  function siteDocHTML(r, brand) {
    brand = brand || BRAND;
    const t = theme(r.colors), ps = pages(r);
    const wsvg = `<svg xmlns="http://www.w3.org/2000/svg" width="480" height="280"><g transform="rotate(-24 240 140)" fill="${t.c4}" fill-opacity="0.15" text-anchor="middle"><text x="240" y="135" font-family="Noto Sans TC, Microsoft JhengHei, PingFang TC, sans-serif" font-size="30" font-weight="700">${BRAND_ZH}</text><text x="240" y="165" font-family="Arial, sans-serif" font-size="16" letter-spacing="2">${BRAND_EN}</text></g></svg>`;
    const wm = 'url("data:image/svg+xml;charset=utf-8,' + encodeURIComponent(wsvg) + '")';
    const tabs = ps.map((p, i) => `<a class="tb ${i ? '' : 'on'}" data-tab="${p.id}">${p.name}</a>`).join('');
    const body = ps.map((p, i) => `<div class="pg" data-page="${p.id}" ${i ? 'style="display:none"' : ''}>${pageBody(r, p.id)}</div>`).join('');
    const pal = (r.colors || []).map(c => `<span class="sw"><i style="background:${E(c.hex)}"></i>${E(c.hex)} ${E(c.role || '')}</span>`).join('');
    return `<!doctype html><html lang="zh-Hant"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width, initial-scale=1"><title>${E(r.company)} 網站藍圖｜${brand}</title>
<style>body{margin:0;background:#eef1f6;font-family:"Noto Sans TC","Microsoft JhengHei","PingFang TC",system-ui,sans-serif;-webkit-print-color-adjust:exact;print-color-adjust:exact}
.top{background:#fff;padding:16px 20px;border-bottom:1px solid #e3e7ef}.top h1{margin:0;font-size:20px}.top .m{color:#6b7385;font-size:13px;margin-top:4px}.sw{display:inline-flex;align-items:center;gap:4px;font-size:12px;color:#6b7385;margin:8px 10px 0 0}.sw i{width:16px;height:16px;border-radius:4px;display:inline-block}
.tbs{display:flex;gap:8px;flex-wrap:wrap;margin-top:10px}.tb{padding:6px 14px;border:1px solid #e3e7ef;border-radius:999px;cursor:pointer;font-size:14px}.tb.on{background:${t.btn};color:#fff;border-color:${t.btn}}
.frame{max-width:1200px;margin:16px auto 70px;background:#fff;box-shadow:0 6px 24px rgba(20,33,61,.12);position:relative;overflow:hidden}.frame .bp .wg{position:fixed}
.wmk{position:absolute;inset:0;pointer-events:none;z-index:45;background-image:${wm}}.bar{position:fixed;left:0;right:0;bottom:0;z-index:60;background:${t.c4};color:#fff;font-size:12px;text-align:center;padding:7px 10px;opacity:.95}
.frame .bp .wg{bottom:44px}@media print{.bar{position:static}.frame .bp .wg{display:none}}
${css(t, '.bp')}</style></head><body>
<div class="top"><h1>${E(r.company)}${r.industry ? '（' + E(r.industry) + '）' : ''} 網站藍圖</h1><div class="m">${r.ref ? '藍圖編號 #' + E(r.ref) + '｜' : ''}由 ${brand} 架站企劃師產生｜示意稿，圖片位置為示意</div><div>${pal}</div><div class="tbs">${tabs}</div></div>
<div class="frame"><div class="bp">${body}${widget(r)}</div><div class="wmk"></div></div>
<div class="bar">${r.ref ? '#' + E(r.ref) + '｜' : ''}© ${new Date().getFullYear()} ${brand}｜本藍圖為規劃示意稿，版面與文案著作權屬${BRAND_ZH}，未經授權請勿商業使用</div>
<script>(function(){var bp=document.querySelector('.frame .bp');function go(id){document.querySelectorAll('[data-page]').forEach(function(p){p.style.display=p.dataset.page===id?'':'none'});document.querySelectorAll('[data-tab]').forEach(function(b){b.classList.toggle('on',b.dataset.tab===id)});var w=bp.querySelector('[data-wg]');if(w)w.style.display=id==='admin'?'none':'';window.scrollTo(0,0);}
document.addEventListener('click',function(e){var t=e.target.closest('[data-tab],[data-goto]');if(t){go(t.dataset.tab||t.dataset.goto);return;}});
(${bindWidget.toString()})(bp);})();</script></body></html>`;
  }
  function downloadSite(r) {
    const html = siteDocHTML(r);
    const name = ((r.company || '網站') + '_網站藍圖' + (r.ref ? '_' + r.ref : '') + '_對蹠點.html').replace(/[\\/:*?"<>|]/g, '_');
    const url = URL.createObjectURL(new Blob([html], {type: 'text/html;charset=utf-8'}));
    const a = document.createElement('a'); a.href = url; a.download = name; document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
    return name;
  }
  /* ---------- PNG export: page -> SVG foreignObject -> canvas (+ watermark drawn on canvas) ---------- */
  function pagePNG(r, pageId, brand) {
    brand = brand || BRAND;
    const W = 1200, t = theme(r.colors);
    const host = document.createElement('div');
    host.style.cssText = 'position:absolute;left:-100000px;top:0;width:' + W + 'px';
    let body = pageBody(r, pageId);
    if (pageId === 'admin') body = body.replace('data-view="edu" style="display:none"', 'data-view="edu"').replace('<div data-view="ov">', '<div data-view="ov" style="display:none">').replace('class="edt"', 'class="edt done"').replace('class="mi on" data-act="adm-ov"', 'class="mi" data-act="adm-ov"').replace('class="mi " data-act="adm-edu"', 'class="mi on" data-act="adm-edu"');
    host.innerHTML = `<div class="bpx" style="width:${W}px"><style>${css(t, '.bpx')}</style><div class="bpx">${body}</div></div>`;
    document.body.appendChild(host);
    const el = host.firstElementChild, H = Math.ceil(el.scrollHeight);
    const xhtml = new XMLSerializer().serializeToString(el);
    document.body.removeChild(host);
    const svg = `<svg xmlns="http://www.w3.org/2000/svg" width="${W}" height="${H}"><foreignObject x="0" y="0" width="100%" height="100%">${xhtml}</foreignObject></svg>`;
    return new Promise((resolve, reject) => {
      const im = new Image();
      im.onload = () => {
        try {
          const band = 40, cv = document.createElement('canvas');
          cv.width = W; cv.height = H + band;
          const g = cv.getContext('2d');
          g.fillStyle = '#fff'; g.fillRect(0, 0, W, H + band); g.drawImage(im, 0, 0);
          g.save(); g.globalAlpha = 0.14; g.fillStyle = t.c4;
          const ZH = 'bold 30px "Noto Sans TC","Microsoft JhengHei","PingFang TC",sans-serif', EN = '16px Arial,sans-serif';
          for (let y = 90; y < H; y += 280) for (let x = (Math.round(y / 280) % 2) * 240 - 80; x < W + 240; x += 480) {
            g.save(); g.translate(x, y); g.rotate(-0.42); g.textAlign = 'center';
            g.font = ZH; g.fillText(BRAND_ZH, 0, 0); g.font = EN; g.fillText(BRAND_EN, 0, 28); g.restore();
          }
          g.restore();
          g.fillStyle = t.c4; g.fillRect(0, H, W, band);
          g.fillStyle = '#fff'; g.font = '14px "Noto Sans TC","Microsoft JhengHei","PingFang TC",sans-serif'; g.textAlign = 'center';
          g.fillText(`${r.ref ? '#' + r.ref + '｜' : ''}© ${new Date().getFullYear()} ${brand}｜網站藍圖示意稿，未經授權請勿商業使用`, W / 2, H + 26);
          cv.toBlob(b => b ? resolve(b) : reject(new Error('toBlob failed')), 'image/png');
        } catch (e) { reject(e); }
      };
      im.onerror = () => reject(new Error('render failed'));
      im.src = 'data:image/svg+xml;charset=utf-8,' + encodeURIComponent(svg);
    });
  }
  function saveBlob(blob, name) {
    const url = URL.createObjectURL(blob), a = document.createElement('a');
    a.href = url; a.download = name.replace(/[\\/:*?"<>|]/g, '_'); document.body.appendChild(a); a.click(); a.remove();
    setTimeout(() => URL.revokeObjectURL(url), 60000);
  }
  async function downloadPNG(r, pageIds) {
    const names = [], ps = pages(r);
    for (const id of pageIds) {
      const pg = ps.find(p => p.id === id) || {name: id};
      const name = `${r.company || '網站'}_網站藍圖${r.ref ? '_' + r.ref : ''}_${pg.name}.png`;
      saveBlob(await pagePNG(r, id), name); names.push(name);
      if (pageIds.length > 1) await new Promise(ok => setTimeout(ok, 700));
    }
    return names;
  }
  G.SiteMock = {pages, mountSite, siteDocHTML, downloadSite, downloadPNG, pagePNG, SDG, eduTool, theme, css, bindWidget};
})(window);
