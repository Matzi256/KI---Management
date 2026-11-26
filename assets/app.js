/* Global Fashion storefront — renders everything from window.GF (assets/data.js). */
(() => {
  const GF = window.GF;
  // Source descriptions are machine-cased ("Men'S", "Short -Sleeved") — tidy them once
  const tidy = s => s.replace(/'S\b/g, "'s").replace(/ -(?=\w)/g, "-");
  GF.products.forEach(p => { p.name = tidy(p.name); p.de = tidy(p.de); });
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const esc = s => String(s).replace(/[&<>"']/g, c => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));

  const DEPT = { Feminine: "Women", Masculine: "Men", Children: "Kids" };
  const COUNTRY = { "中国": "China", Deutschland: "Germany", "España": "Spain" };
  const CITY = { "上海": "Shanghai", "北京": "Beijing", "广州": "Guangzhou", "深圳": "Shenzhen", "重庆": "Chongqing" };
  const cityName = c => CITY[c] ? `${CITY[c]} <span class="muted">${c}</span>` : esc(c);
  const countryName = c => COUNTRY[c] || c;

  const fmtMoney = n => "$" + n.toFixed(2);
  const fmtBig = n => n >= 1e9 ? (n / 1e9).toFixed(1) + "B" : n >= 1e6 ? (n / 1e6).toFixed(1) + "M" : n >= 1e3 ? Math.round(n / 1e3) + "K" : String(n);
  const fmtInt = n => n.toLocaleString("en-US");

  /* ---------- Colour & garment illustrations ---------- */
  const COLORS = {
    BLUE: "#2f4a7a", TURQUOISE: "#3f9a9a", YELLOW: "#e2c14a", BLACK: "#222", WHITE: "#f4f1ea",
    SILVER: "#b8bcc2", NEUTRAL: "#cdbfa8", RED: "#a8322d", LILAC: "#b6a2c9", MUSTARD: "#c79a2b",
    GREEN: "#4f6b4a", PINK: "#e2a8b4", BEIGE: "#d9c6a5", GOLD: "#c6a14a", BURGUNDY: "#6b1f2e",
  };
  const HOUSE = ["#e8e0d0", "#3a3a3a", "#26324a", "#b88a5a", "#6b6b4a", "#8c6f5e", "#d6cfc4"];
  const BACKS = ["#ece4d8", "#e6ddd2", "#efe9e1", "#e3e0d8", "#eadfd6", "#e9e4da"];
  const LINGERIE_HOUSE = ["#e8c4bc", "#1f1b1c", "#efe6da", "#d2b296", "#6b1f2e", "#c9b3cf"];
  const garmentColor = p => {
    if (p.color) return COLORS[p.color];
    const pal = lingerieKind(p) ? LINGERIE_HOUSE : HOUSE;
    return pal[p.id % pal.length];
  };
  const colorLabel = p => p.color ? p.color[0] + p.color.slice(1).toLowerCase() : "House colour";

  const SHAPES = {
    tee: { d: "M62 52 88 40q12 12 24 0l26 12 30 32-20 18-12-10v122H64V92l-12 10-20-18Z", det: "M88 40q12 16 24 0" },
    sweater: { d: "M64 48 88 38q12 12 24 0l24 10 20 22 18 116-22 4-14-92v118H66V98l-14 92-22-4 16-116Z", det: "M88 38q12 16 24 0M66 206h68M48 180l20 3M152 180l-20 3" },
    coat: { d: "M66 36 90 26l10 44 10-44 24 10 22 22 18 140-20 4-12-90 4 120H52l4-120-12 90-20-4 18-140Z", det: "M90 26 82 74l18 18M110 26l8 48-18 18M100 92v130M93 120h2M93 150h2M93 180h2" },
    blazer: { d: "M66 40 90 30l10 40 10-40 24 10 22 22 16 116-20 4-12-80v86H60V102l-12 80-20-4 16-116Z", det: "M90 30l-8 40 18 22M110 30l8 40-18 22M100 92v96M74 150h18M108 150h18" },
    dress: { d: "M82 28h8q10 14 20 0h8l4 46q-6 18-2 30l42 112H38l42-112q4-12-2-30Z", det: "M80 104q20 8 40 0M60 216q40-10 80 0" },
    shirt: { d: "M64 48 86 38l14 14 14-14 22 10 20 22 18 116-22 4-14-92v118H66V98l-14 92-22-4 16-116Z", det: "M86 38l14 22 14-22M100 60v156M97 90h6M97 120h6M97 150h6M97 180h6" },
    pants: { d: "M66 30h68l12 196h-36l-10-140-10 140H54Z", det: "M66 44h68M100 44v40M76 44l4 24M124 44l-4 24" },
    skirt: { d: "M70 54h60l34 150q-64 14-128 0Z", det: "M70 68h60M84 68l-12 132M116 68l12 132M100 68v138" },
    hoodie: { d: "M64 56 82 46q-6-30 18-32 24 2 18 32l18 10 20 22 18 112-22 4-14-90v112H66V100l-14 90-22-4 16-112Z", det: "M82 46q18 18 36 0M94 60v26M106 60v26M72 160h56v30H72z" },
    pajama: { d: "M66 46 88 36l12 12 12-12 22 10 20 22 14 70-20 6-12-50v62H72v-62l-12 50-20-6 14-70Z", det: "M88 36l12 18 12-18M100 54v90M66 46l-12 22M134 46l12 22M72 128h56" },
    bag: { d: "M44 92h112l14 120H30Z", det: "M70 92q0-56 30-56t30 56M44 110h112M88 140h24" },
    onesie: { d: "M72 40q28 18 56 0l30 26-14 22-12-8v86q0 30-22 36l-10-10-10 10q-22-6-22-36V80l-12 8-14-22Z", det: "M72 40q28 22 56 0M100 60v120M96 80h8M96 104h8M96 128h8" },
  };
  const shapeFor = sub => {
    const s = sub.toLowerCase();
    if (s.startsWith("baby")) return "onesie";
    if (s.includes("girl")) return "dress";
    if (s.includes("accessor")) return "bag";
    if (s.includes("coat")) return "coat";
    if (s.includes("suit")) return "blazer";
    if (s.includes("dress")) return "dress";
    if (s.includes("skirt")) return "skirt";
    if (s.includes("pants")) return "pants";
    if (s.includes("sport")) return "hoodie";
    if (s.includes("pajama") || s.includes("lingerie") || s.includes("underwear")) return "pajama";
    if (s.includes("t-shirt")) return "tee";
    if (s.includes("shirt") || s.includes("blouse")) return "shirt";
    return "sweater";
  };
  /* ---------- Lingerie: detailed drawings (bras, sets, bodysuits, nightwear) ---------- */
  function lingerieKind(p) {
    if (p.sub !== "Lingerie and Pajamas") return null;
    const n = p.name.toLowerCase();
    if (n.includes("sports bra")) return "sportsBra";
    if (n.includes("lingerie set")) return "set";
    if (n.startsWith("body")) return "bodysuit";
    if (/\bbra\b/.test(n)) return "bra";
    if (n.includes("nightgown") || n.includes("doll")) return "nightgown";
    return null; // pajamas & sweaters keep the regular silhouettes
  }
  const fabric = (d, c, lace) => `<path d="${d}" fill="${c.fill}" stroke="${c.edge}" stroke-width=".8"/>`
    + (lace ? `<path d="${d}" fill="${c.lace}"/>` : "") + `<path d="${d}" fill="url(#shade)"/>`;
  const picot = (d, c, w = 2.6, gap = 4.6) => `<path d="${d}" fill="none" stroke="${c.trim}" stroke-width="${w}" stroke-linecap="round" stroke-dasharray="0 ${gap}"/>`;
  const stitch = (d, c) => `<path d="${d}" fill="none" stroke="${c.line}" stroke-width=".9" stroke-dasharray="2.4 2"/>`;
  const seam = (d, c) => `<path d="${d}" fill="none" stroke="${c.line}" stroke-width="1.1" stroke-linecap="round"/>`;
  const strap = (x0, y0, x1, y1, c, w = 3) => {
    const mx = x0 + (x1 - x0) * .55, my = y0 + (y1 - y0) * .55;
    return `<path d="M${x0} ${y0}L${x1} ${y1}" stroke="${c.edge}" stroke-width="${w + 1.4}" stroke-linecap="round"/>
      <path d="M${x0} ${y0}L${x1} ${y1}" stroke="${c.fill}" stroke-width="${w}" stroke-linecap="round"/>
      <rect x="${mx - 3}" y="${my - 2}" width="6" height="4" rx="1" fill="none" stroke="${c.trim}" stroke-width="1"/>`;
  };
  const bow = (x, y, c) => `<g fill="${c.bow}"><path d="M${x} ${y}q-7-6-8 0q1 6 8 0q7-6 8 0q-1 6-8 0Z"/><circle cx="${x}" cy="${y}" r="1.7"/></g>
    <path d="M${x - 1} ${y + 1}l-3 7M${x + 1} ${y + 1}l3 7" stroke="${c.bow}" stroke-width="1.2" stroke-linecap="round"/>`;
  const flower = (x, y, c) => `<g fill="${c.trim}">${[0, 72, 144, 216, 288].map(a => `<circle cx="${(x + 2.4 * Math.cos(a * Math.PI / 180)).toFixed(1)}" cy="${(y + 2.4 * Math.sin(a * Math.PI / 180)).toFixed(1)}" r="1.5"/>`).join("")}</g><circle cx="${x}" cy="${y}" r="1" fill="${c.bow}"/>`;
  const mirror = pts => pts.flatMap(([x, y]) => [[x, y], [200 - x, y]]);

  function braArt(c) {
    const n = c.name.toLowerCase();
    const cupL = "M99 114C92 94 82 82 70 76C57 85 46 101 41 120Q70 142 99 135Z";
    const cupR = "M101 114C108 94 118 82 130 76C143 85 154 101 159 120Q130 142 101 135Z";
    const laceL = "M99 114C92 94 82 82 70 76C59 84 50 96 45 108Q74 100 99 114Z";
    const laceR = "M101 114C108 94 118 82 130 76C141 84 150 96 155 108Q126 100 101 114Z";
    const band = "M40 118Q70 140 100 134Q130 140 160 118L163 136Q130 158 100 152Q70 158 37 136Z";
    const collar = n.includes("high collar");
    let s = (collar ? fabric("M70 18Q100 30 130 18L131 27Q100 39 69 27Z", c, true) + picot("M69 27Q100 39 131 27", c, 2, 3.6) : "")
      + strap(70, 77, 74, collar ? 25 : 24, c) + strap(130, 77, 126, collar ? 25 : 24, c)
      + fabric(band, c) + stitch("M41 124Q70 146 100 140Q130 146 159 124", c) + stitch("M38 131Q70 152 100 146Q130 152 162 131", c)
      + seam("M37 127v8M163 127v8", c)
      + fabric(cupL, c) + fabric(cupR, c) + fabric(laceL, c, true) + fabric(laceR, c, true)
      + picot("M45 108Q74 100 99 114", c) + picot("M155 108Q126 100 101 114", c)
      + picot("M99 114C92 94 82 82 70 76", c, 2, 3.4) + picot("M101 114C108 94 118 82 130 76", c, 2, 3.4)
      + seam("M70 77Q64 104 70 138M130 77Q136 104 130 138", c)
      + stitch("M44 122Q70 141 98 133M156 122Q130 141 102 133", c);
    if (n.includes("pearl")) s += mirror([[95, 104], [90, 96], [84, 89], [77, 82]]).map(([x, y]) => `<circle cx="${x}" cy="${y}" r="2.3" fill="#fbf8f2" stroke="rgba(0,0,0,.25)" stroke-width=".6"/>`).join("");
    if (n.includes("floral") || n.includes("embroider")) s += mirror([[58, 118], [80, 122], [68, 128]]).map(([x, y]) => flower(x, y, c)).join("");
    return s + bow(100, 119, c);
  }
  function sportsBraArt(c) {
    const body = "M64 30H82Q100 72 118 30H136Q138 80 160 104L162 150Q100 162 38 150L40 104Q62 80 64 30Z";
    return fabric(body, c)
      + `<path d="M40 128Q100 140 160 128L162 150Q100 162 38 150Z" fill="rgba(0,0,0,.14)"/>`
      + `<path d="M82 30Q100 72 118 30" fill="none" stroke="${c.trim}" stroke-width="2.4"/>`
      + seam("M66 62Q74 98 70 130M134 62Q126 98 130 130", c)
      + stitch("M40 132Q100 144 160 132M39 146Q100 158 161 146", c)
      + stitch("M60 116Q100 102 140 116", c);
  }
  function pantiesArt(c, style, y) {
    const shapes = {
      high: "M58 0H142L141 26Q120 34 108 66H92Q80 34 59 26Z",
      thong: "M54 2Q100 12 146 2L130 22Q108 36 103 60H97Q92 36 70 22Z",
      brief: "M56 4Q100 12 144 4L136 30Q112 40 106 62H94Q88 40 64 30Z",
    };
    const legs = {
      high: "M141 26Q120 34 108 66M59 26Q80 34 92 66",
      thong: "M130 22Q108 36 103 60M70 22Q92 36 97 60",
      brief: "M136 30Q112 40 106 62M64 30Q88 40 94 62",
    };
    const waist = style === "high" ? "M58 0H142V9H58Z" : "M84 9Q100 12 116 9L108 30Q102 40 100 50Q98 40 92 30Z";
    return `<g transform="translate(0 ${y})">${fabric(shapes[style], c)}${fabric(waist, c, true)}
      ${picot(style === "high" ? "M58 9H142" : "M84 9L92 30Q98 40 100 50Q102 40 108 30L116 9", c, 2, 3.6)}
      ${picot(legs[style], c, 2, 3.6)}${bow(100, style === "high" ? 5 : 9, c)}</g>`;
  }
  function setArt(c) {
    const n = c.name.toLowerCase();
    const style = n.includes("high") ? "high" : n.includes("thong") || n.includes("tanga") ? "thong" : "brief";
    return `<g transform="translate(15 -10) scale(.85)">${braArt(c)}</g>` + pantiesArt(c, style, 150);
  }
  function bodysuitArt(c) {
    const n = c.name.toLowerCase();
    const body = "M64 98C66 82 72 72 78 70C88 70 96 80 100 92C104 80 112 70 122 70C128 72 134 82 136 98L138 132Q130 160 136 186L122 214Q110 220 104 232H96Q90 220 78 214L64 186Q70 160 62 132Z";
    let s = strap(76, 72, 80, 24, c) + strap(124, 72, 120, 24, c)
      + fabric(body, c)
      + fabric("M64 98C66 82 72 72 78 70C88 70 96 80 100 92Q84 102 63 114Z", c, true)
      + fabric("M136 98C134 82 128 72 122 70C112 70 104 80 100 92Q116 102 137 114Z", c, true)
      + picot("M63 114Q84 102 100 92Q116 102 137 114", c)
      + picot("M64 98C66 82 72 72 78 70C88 70 96 80 100 92C104 80 112 70 122 70C128 72 134 82 136 98", c, 2, 3.4)
      + stitch("M63 118Q100 132 137 118", c)
      + seam("M74 132Q82 160 76 188M126 132Q118 160 124 188", c)
      + picot("M64 186L78 214Q90 220 96 232M136 186L122 214Q110 220 104 232", c, 2, 3.6);
    if (n.includes("lace-up") || n.includes("cross")) {
      const ys = [100, 112, 124, 136, 148];
      s += ys.map(y => `<circle cx="94" cy="${y}" r="1.6" fill="none" stroke="${c.trim}"/><circle cx="106" cy="${y}" r="1.6" fill="none" stroke="${c.trim}"/>`).join("")
        + `<path d="${ys.slice(0, -1).map((y, i) => `M94 ${y}L106 ${ys[i + 1]}M106 ${y}L94 ${ys[i + 1]}`).join("")}" stroke="${c.trim}" stroke-width="1"/>`;
    }
    return s + bow(100, 96, c);
  }
  function nightgownArt(c) {
    const skirt = "M68 112Q100 120 132 112Q152 160 170 220Q100 234 30 220Q48 160 68 112Z";
    const bodice = "M70 96C72 80 78 72 82 70C90 70 96 78 100 90C104 78 110 70 118 70C122 72 128 80 130 96L132 112Q100 120 68 112Z";
    return strap(80, 72, 84, 24, c, 2.2) + strap(120, 72, 116, 24, c, 2.2)
      + fabric(skirt, c)
      + seam("M84 124Q76 172 62 224M100 122Q102 176 98 232M116 124Q124 172 138 224", c)
      + fabric("M33 210Q100 224 167 210L170 220Q100 234 30 220Z", c, true)
      + picot("M30 220Q100 234 170 220", c, 3.4, 5.4)
      + fabric(bodice, c, true)
      + picot("M70 96C72 80 78 72 82 70C90 70 96 78 100 90C104 78 110 70 118 70C122 72 128 80 130 96", c, 2, 3.4)
      + `<path d="M68 112Q100 120 132 112" fill="none" stroke="${c.bow}" stroke-width="3"/>`
      + bow(100, 117, c);
  }
  // a bra on its own only fills the top half of the frame, so centre and enlarge it
  const centred = fn => c => `<g transform="translate(-12 22) scale(1.12)">${fn(c)}</g>`;
  const LINGERIE = { bra: centred(braArt), sportsBra: centred(sportsBraArt), set: setArt, bodysuit: bodysuitArt, nightgown: nightgownArt };

  function garmentSVG(p, opts = {}) {
    const kind = lingerieKind(p);
    const fill = opts.fill || garmentColor(p);
    const bg = opts.bg || BACKS[p.id % BACKS.length];
    const light = parseInt(fill.slice(1, 3), 16) + parseInt(fill.slice(3, 5), 16) + parseInt(fill.slice(5, 7), 16) > 560;
    const stroke = light ? "rgba(0,0,0,.28)" : "rgba(255,255,255,.28)";
    let art;
    if (kind) {
      art = LINGERIE[kind]({
        fill, name: p.name, line: stroke,
        edge: light ? "rgba(0,0,0,.2)" : "rgba(0,0,0,.35)",
        trim: light ? "rgba(70,35,35,.5)" : "rgba(255,255,255,.7)",
        bow: light ? "rgba(70,35,35,.55)" : "rgba(255,255,255,.8)",
        lace: light ? "url(#laceD)" : "url(#laceL)",
      });
    } else {
      const sh = SHAPES[shapeFor(p.sub)];
      art = `<path d="${sh.d}" fill="${fill}" stroke="${light ? "rgba(0,0,0,.18)" : "none"}" stroke-width="1"/>
        <path d="${sh.d}" fill="url(#shade)"/>
        <path d="${sh.det}" fill="none" stroke="${stroke}" stroke-width="1.4" stroke-linecap="round"/>`;
    }
    return `<svg viewBox="0 0 200 250" preserveAspectRatio="xMidYMid slice" role="img" aria-label="${esc(p.name)}">
      <rect width="200" height="250" fill="${bg}"/>
      <ellipse cx="100" cy="236" rx="70" ry="6" fill="rgba(0,0,0,.07)"/>
      <g transform="translate(0 4)">${art}</g>
    </svg>`;
  }

  /* ---------- Campaigns: they recur yearly, so project them onto today ---------- */
  const latestYear = GF.campaigns.reduce((y, c) => Math.max(y, +c.start.slice(0, 4)), 0);
  const fullYear = latestYear - 1; // last year with the full set of campaigns
  // A campaign without categories in the source (e.g. Black Friday) applies storewide
  const yearly = GF.campaigns.filter(c => c.start.startsWith(fullYear)).map(c => {
    const items = c.items.filter(i => typeof i === "string");
    return { ...c, items, all: items.length < c.items.length, md0: c.start.slice(5), md1: c.end.slice(5) };
  });
  const today = new Date(); today.setHours(0, 0, 0, 0);
  const atYear = (md, y) => new Date(`${y}-${md}T00:00:00`);
  yearly.forEach(c => {
    let y = today.getFullYear();
    if (atYear(c.md1, y) < today) y++;
    c.from = atYear(c.md0, y);
    c.to = atYear(c.md1, y); c.to.setHours(23, 59, 59);
    c.live = c.from <= today && today <= c.to;
  });
  yearly.sort((a, b) => a.from - b.from);
  const live = yearly.find(c => c.live);
  const next = live || yearly[0];
  const saleFor = p => live && (live.all || live.items.includes(`${p.cat} · ${p.sub}`)) ? live.pct : 0;

  function renderAnnounce() {
    const el = $("#announce");
    const tick = () => {
      const target = live ? next.to : next.from;
      let s = Math.max(0, Math.floor((target - Date.now()) / 1000));
      const d = Math.floor(s / 86400); s %= 86400;
      const h = Math.floor(s / 3600); s %= 3600;
      const m = Math.floor(s / 60);
      const cd = `${d}d ${String(h).padStart(2, "0")}h ${String(m).padStart(2, "0")}m`;
      el.innerHTML = live
        ? `<strong>${esc(next.name)} — ${Math.round(next.pct * 100)}% off</strong> on selected styles · ends in <span class="cd">${cd}</span>`
        : `Next up: <strong>${esc(next.name)} · ${Math.round(next.pct * 100)}% off</strong> starts ${next.from.toLocaleDateString("en-GB", { day: "numeric", month: "long" })}<span class="cd">${cd}</span>`;
    };
    tick(); setInterval(tick, 30000);
  }

  /* ---------- Shop server: session, A/B variant, tracking ---------- */
  // Recommendations come from the shop server (python shop_server.py). Opened as a plain file,
  // the shop still works and the recommendation areas simply stay hidden.
  const ONLINE = location.protocol.startsWith("http");
  const local = {
    get(k, d) { try { return JSON.parse(localStorage.getItem(k)) ?? d; } catch { return d; } },
    set(k, v) { try { v == null ? localStorage.removeItem(k) : localStorage.setItem(k, JSON.stringify(v)); } catch { /* storage unavailable */ } },
  };
  const session = {
    visitor: local.get("gf-visitor", null),
    customer: local.get("gf-customer", null), // signed-in customer {id, name, country}
    country: local.get("gf-country", null),   // ship-to country of a guest
  };
  if (!session.visitor) { session.visitor = Math.random().toString(36).slice(2, 12); local.set("gf-visitor", session.visitor); }
  const forced = new URLSearchParams(location.search).get("variant"); // ?variant=A|B pins the A/B group for demos
  if (forced === "A" || forced === "B") local.set("gf-variant", forced);
  session.variant = local.get("gf-variant", null);
  session.consent = local.get("gf-consent", null);   // "yes" | "no" | null = not asked yet (§ 25 TDDDG)
  session.personal = local.get("gf-personal", true); // false = objected to personalisation (Art. 21 GDPR)
  // Without personalisation the customer number is only sent with an order, never for recommendations
  const ident = (withCustomer = false) => ({
    visitor: session.visitor, variant: session.variant, consent: session.consent === "yes",
    customer: withCustomer || session.personal ? session.customer?.id ?? null : null,
  });

  async function api(path, body) {
    if (!ONLINE) return null;
    try {
      const id = ident(path === "/api/order");
      const qs = new URLSearchParams(Object.entries(id).filter(([, v]) => v != null));
      const r = body
        ? await fetch(path, { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ...id, ...body }) })
        : await fetch(path + (path.includes("?") ? "&" : "?") + qs);
      if (!r.ok) return null;
      const data = await r.json();
      if (data.catalog) addProducts(data.catalog);
      return data;
    } catch { return null; }
  }
  // Tracking only with consent
  const track = (type, placement = null, product = null, value = null) =>
    session.consent === "yes" ? api("/api/event", { type, placement, product, value }) : null;
  // AI recommendations are labelled as such; customers see a reason but no economic details
  const AI_INFO = "Selected automatically by an AI system from purchase patterns and the items you're looking at.";
  const aiTag = res => res?.ai ? ` <span class="ai-tag" title="${AI_INFO}">AI pick</span>` : "";
  const reasonOf = (res, q) => res?.reasons?.[q.id] || "";
  const whyHTML = reason => reason ? `<div class="why">${esc(reason)}</div>` : "";
  // Recommended styles can come from the full catalogue, not only the bestsellers in data.js
  function addProducts(list) {
    list.forEach(p => { if (!byId.has(p.id)) { p.name = tidy(p.name); p.de = tidy(p.de); byId.set(p.id, p); } });
  }
  const defaultSize = p => p.sizes[Math.floor(p.sizes.length / 2)];
  const recsOf = ids => ids.map(id => byId.get(id)).filter(Boolean);

  /* ---------- Bag (localStorage, guarded) ---------- */
  const store = {
    get() { try { return JSON.parse(localStorage.getItem("gf-bag") || "[]"); } catch { return []; } },
    set(v) { try { localStorage.setItem("gf-bag", JSON.stringify(v)); } catch { /* storage unavailable */ } },
  };
  let bag = store.get();
  const byId = new Map(GF.products.map(p => [p.id, p]));
  const unitPrice = p => +(p.price * (1 - saleFor(p))).toFixed(2);

  function addToBag(p, size, placement = null, quiet = false) {
    const hit = bag.find(i => i.id === p.id && i.size === size);
    hit ? hit.qty++ : bag.push({ id: p.id, size, qty: 1, placement });
    store.set(bag); renderBag();
    track("add", placement, p.id, unitPrice(p));
    if (!quiet) toast(`Added to bag — ${p.name} (${size})`);
  }
  async function restoreBag() {
    const missing = [...new Set(bag.filter(i => !byId.has(i.id)).map(i => i.id))];
    if (missing.length) await api("/api/products?ids=" + missing.join(","));
    bag = bag.filter(i => byId.has(i.id)).map(({ bundle, ...i }) => i); // bags saved before bundles had no discount
    store.set(bag); renderBag();
  }
  function renderBag() {
    $("#bagCount").textContent = bag.reduce((n, i) => n + i.qty, 0);
    const box = $("#bagItems");
    if (!bag.length) {
      box.innerHTML = `<div class="bag-empty"><p>Your bag is empty</p>Discover our bestsellers and add a favourite.</div>`;
    } else {
      box.innerHTML = bag.map((i, idx) => {
        const p = byId.get(i.id);
        if (!p) return ""; // style from the full catalogue, still loading from the shop server
        return `<div class="bag-item">
          <div class="img">${garmentSVG(p)}</div>
          <div><div class="n">${esc(p.name)}</div><div class="s">${colorLabel(p)} · Size ${esc(i.size)}</div>
            <div class="qty"><button data-q="-1" data-i="${idx}" aria-label="Decrease">−</button><span>${i.qty}</span><button data-q="1" data-i="${idx}" aria-label="Increase">+</button></div><br>
            <button class="remove" data-rm="${idx}">Remove</button></div>
          <div class="price">${fmtMoney(unitPrice(p) * i.qty)}</div>
        </div>`;
      }).join("");
    }
    $("#bagTotal").textContent = fmtMoney(bagTotal());
    refreshCartRecs();
  }
  const bagTotal = () => bag.reduce((s, i) => s + (byId.has(i.id) ? unitPrice(byId.get(i.id)) * i.qty : 0), 0);

  // Bag: the top 5 recommendations for exactly this bag, each with a short reason
  let cartT;
  const refreshCartRecs = () => { clearTimeout(cartT); cartT = setTimeout(renderCartRecs, 200); };
  async function renderCartRecs() {
    const items = [...new Set(bag.map(i => i.id))];
    const total = bagTotal();
    const res = items.length ? await api("/api/cart", { items, total }) : null;
    const bar = $("#shipBar"), box = $("#bagRecs");
    if (!res) { bar.hidden = true; box.innerHTML = ""; return; }
    bar.innerHTML = (res.missing > 0 ? `<span>You're <b>${fmtMoney(res.missing)}</b> away from free shipping</span>` : `<span><b>Free shipping</b> unlocked on this order</span>`)
      + `<div class="ship-track"><div class="ship-fill" style="width:${Math.min(100, total / res.free_shipping * 100)}%"></div></div>`;
    bar.hidden = false;
    const row = (q, placement) => `<div class="rec-row" data-placement="${placement}">
      <div class="img" data-open="${q.id}">${garmentSVG(q)}</div>
      <div><div class="n" data-open="${q.id}">${esc(q.name)}</div>${whyHTML(reasonOf(res, q))}${priceHTML(q)}</div>
      <button class="btn-mini" data-add="${q.id}">Add</button></div>`;
    const look = recsOf(res.look);
    box.innerHTML = look.length ? `<div class="bag-recs"><p class="eyebrow">Complete the look${aiTag(res)}</p>${look.map(q => row(q, "cart")).join("")}</div>` : "";
    if (look.length) track("impression", "cart", null, look.length);
  }
  $("#bagRecs").addEventListener("click", e => {
    const add = e.target.closest("[data-add]");
    if (add) { const q = byId.get(+add.dataset.add); addToBag(q, defaultSize(q), add.closest("[data-placement]").dataset.placement); }
  });
  $("#bagItems").addEventListener("click", e => {
    const q = e.target.closest("[data-q]"), rm = e.target.closest("[data-rm]");
    if (q) { const it = bag[+q.dataset.i]; it.qty += +q.dataset.q; if (it.qty < 1) bag.splice(+q.dataset.i, 1); }
    else if (rm) bag.splice(+rm.dataset.rm, 1);
    else return;
    store.set(bag); renderBag();
  });
  const openDrawer = () => { $("#drawer").hidden = false; $("#overlay").hidden = false; };
  const closeDrawer = () => { $("#drawer").hidden = true; $("#overlay").hidden = true; };
  $("#bagBtn").onclick = openDrawer;
  $("#closeDrawer").onclick = closeDrawer;
  $("#overlay").onclick = closeDrawer;
  $("#checkoutBtn").onclick = async () => {
    if (!bag.length) { toast("Your bag is empty."); return; }
    const items = bag.map(i => ({ id: i.id, size: i.size, qty: i.qty, price: unitPrice(byId.get(i.id)), placement: i.placement }));
    const res = await api("/api/order", { items, total: bagTotal() });
    if (!res) { toast("This is a demo store — no payment is taken."); return; }
    bag = []; store.set(bag); renderBag(); closeDrawer();
    toast(`Thank you! Order ${res.order_id} is confirmed — no payment is taken.`);
    renderForYou(); // the order is now part of the customer's history
  };

  let toastT;
  function toast(msg) {
    const t = $("#toast"); t.textContent = msg; t.hidden = false;
    clearTimeout(toastT); toastT = setTimeout(() => (t.hidden = true), 2600);
  }

  /* ---------- Product card & modal ---------- */
  const rankOf = new Map([...GF.products].sort((a, b) => b.sold - a.sold).map((p, i) => [p.id, i + 1]));
  function priceHTML(p) {
    const pct = saleFor(p);
    return pct ? `<span class="price"><s>${fmtMoney(p.price)}</s><span class="now">${fmtMoney(unitPrice(p))}</span></span>` : `<span class="price">${fmtMoney(p.price)}</span>`;
  }
  function cardHTML(p, showRank, placement, reason = "") {
    const pct = saleFor(p);
    const badges = [
      showRank && rankOf.has(p.id) ? `<span class="badge rank">No. ${rankOf.get(p.id)}</span>` : "",
      pct ? `<span class="badge sale">−${Math.round(pct * 100)}%</span>` : "",
      p.ret < 0.04 ? `<span class="badge">Kept by 96%+</span>` : "",
    ].join("");
    return `<article class="card" data-id="${p.id}" tabindex="0"${placement ? ` data-placement="${placement}"` : ""}>
      <div class="img">${garmentSVG(p)}<div class="badges">${badges}</div>
        <button class="quick" data-quick="${p.id}">Quick add · ${esc(defaultSize(p))}</button></div>
      <div class="meta"><div><div class="name">${esc(p.name)}</div>
        <div class="sub-cat"><span class="swatch" style="background:${garmentColor(p)}"></span>${DEPT[p.cat]} · ${esc(p.sub)}</div>${whyHTML(reason)}</div>
        ${priceHTML(p)}</div>
    </article>`;
  }
  document.addEventListener("click", e => {
    const placement = e.target.closest("[data-placement]")?.dataset.placement || null;
    const quick = e.target.closest("[data-quick]");
    if (quick) { const p = byId.get(+quick.dataset.quick); addToBag(p, defaultSize(p), placement); return; }
    const open = e.target.closest("[data-open]") || e.target.closest(".card");
    if (!open) return;
    const p = byId.get(+(open.dataset.open || open.dataset.id));
    if (placement) track("click", placement, p.id);
    openModal(p, placement);
  });
  document.addEventListener("keydown", e => {
    if (e.key === "Enter" && e.target.classList?.contains("card")) openModal(byId.get(+e.target.dataset.id), e.target.dataset.placement || null);
    if (e.key === "Escape") closeDrawer();
  });

  function openModal(p, placement = null) {
    const m = $("#modal");
    if (m.open) m.close();
    let size = null;
    m.dataset.id = p.id;
    delete m.dataset.size;
    m.innerHTML = `<div class="modal-grid">
      <div class="img">${garmentSVG(p)}</div>
      <div class="modal-body">
        <button class="icon-btn close-modal" aria-label="Close"><svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18"/></svg></button>
        <p class="eyebrow" style="margin:0">${DEPT[p.cat]} · ${esc(p.sub)}</p>
        <h3>${esc(p.name)}</h3>
        <div class="de">${esc(p.de)}</div>
        ${priceHTML(p)}
        <div><div class="opt-label">Colour</div><span class="swatch" style="background:${garmentColor(p)}"></span>${colorLabel(p)}</div>
        <div><div class="opt-label">Size</div><div class="sizes">${p.sizes.map(s => `<button class="size" data-size="${esc(s)}">${esc(s)}</button>`).join("")}</div></div>
        <button class="btn btn-dark full" id="addBtn">Select a size</button>
        <div class="facts">
          <div><b>${rankOf.has(p.id) ? "No. " + rankOf.get(p.id) : "—"}</b>bestseller rank</div>
          <div><b>${fmtInt(p.sold)}</b>pieces sold</div>
          <div><b>${Math.round((1 - p.ret) * 100)}%</b>kept, not returned</div>
        </div>
        <p class="muted" style="margin:0;font-size:.8rem">Style no. ${p.id} · Free returns in any of our ${GF.kpi.stores} stores.</p>
      </div></div>
      <div class="modal-recs" id="modalRecs" hidden></div>`;
    const addBtn = $("#addBtn", m);
    $$(".size", m).forEach(b => b.onclick = () => {
      $$(".size", m).forEach(x => x.classList.remove("active"));
      b.classList.add("active"); size = m.dataset.size = b.dataset.size;
      addBtn.textContent = `Add to bag — ${fmtMoney(unitPrice(p))}`;
    });
    addBtn.onclick = () => { if (!size) { toast("Please choose a size first."); return; } addToBag(p, size, placement); m.close(); };
    $(".close-modal", m).onclick = () => m.close();
    m.onclick = e => { if (e.target === m) m.close(); };
    m.showModal();
    renderModalRecs(p, m, placement);
  }

  // Product page: the top 5 for this product — 2 as "frequently bought together", 3 as "customers also bought"
  async function renderModalRecs(p, m, placement) {
    const res = await api(`/api/product/${p.id}`);
    if (!res || !m.open || +m.dataset.id !== p.id) return;
    const box = $("#modalRecs", m);
    const bundle = recsOf(res.bundle), also = recsOf(res.also);
    let html = "";
    if (bundle.length) {
      const items = [p, ...bundle];
      const total = items.reduce((s, q) => s + unitPrice(q), 0);
      html += `<div><h4>Frequently bought together${aiTag(res)}</h4><div class="fbt">
        <div class="fbt-items">${items.map((q, i) => `${i ? `<span class="fbt-plus">+</span>` : ""}
          <div class="fbt-item${i ? "" : " anchor"}"${i ? ` data-open="${q.id}" data-placement="bundle"` : ""}>
            <div class="img">${garmentSVG(q)}</div><div class="n">${esc(q.name)}</div>${i ? whyHTML(reasonOf(res, q)) : ""}${priceHTML(q)}</div>`).join("")}</div>
        <div class="fbt-sum"><span class="muted">Total for all ${items.length}</span><span class="total">${fmtMoney(total)}</span>
          <button class="btn btn-dark" id="bundleBtn">Add all ${items.length} to bag</button></div></div></div>`;
    }
    if (also.length) html += `<div><h4>Customers also bought${aiTag(res)}</h4><div class="mini-grid">${also.map(q => cardHTML(q, false, "product", reasonOf(res, q))).join("")}</div></div>`;
    box.innerHTML = html;
    box.hidden = !html;
    if (bundle.length) track("impression", "bundle", p.id, bundle.length);
    if (also.length) track("impression", "product", p.id, also.length);
    const btn = $("#bundleBtn", box);
    if (btn) btn.onclick = () => {
      addToBag(p, m.dataset.size || defaultSize(p), placement, true);
      bundle.forEach(q => addToBag(q, defaultSize(q), "bundle", true));
      toast(`Added to your bag — ${bundle.length + 1} pieces`);
      m.close();
    };
  }

  /* ---------- Hero, KPIs, tiles ---------- */
  function renderHero() {
    const k = GF.kpi;
    const pick = (sub, color) => GF.products.find(p => p.sub === sub && p.color === color) || GF.products.find(p => p.sub === sub);
    const pieces = [pick("Coats and Blazers", "BURGUNDY"), pick("Dresses and Jumpsuits", "BLACK"), pick("Accessories", "BEIGE")].filter(Boolean);
    const tones = ["#e3d6c6", "#d9c2b8", "#e8e1d6"];
    $("#heroArt").innerHTML = pieces.map((p, i) => `<div class="piece">${garmentSVG(p, { bg: tones[i] })}</div>`).join("")
      + `<div class="stamp"><span><b>${k.stores}</b>stores</span></div>`;
    const items = [
      [fmtBig(k.units), "pieces sold since 2023"],
      [fmtBig(k.customers), "customers worldwide"],
      [`${k.stores} / ${k.countries}`, "stores / countries"],
      [`${((1 - k.returnRate) * 100).toFixed(1)}%`, "of pieces are kept"],
    ];
    $("#kpis").innerHTML = items.map(([b, s]) => `<li><b>${b}</b><span>${s}</span></li>`).join("");
    $("#keepQuote").innerHTML = `Of ${fmtBig(k.units)} pieces sold, <b>${((1 - k.returnRate) * 100).toFixed(1)}%</b> found a home and stayed there.`;
    $("#footerCountries").textContent = [...new Set(GF.stores.map(s => countryName(s.country)))].join(" · ");
  }
  function renderTiles() {
    const fills = { Feminine: ["#7a2430", "#d9b8b0"], Masculine: ["#26324a", "#c8c2b6"], Children: ["#c79a2b", "#e6dccb"] };
    const subFor = { Feminine: "Dresses and Jumpsuits", Masculine: "Coats and Blazers", Children: "Baby (0-12 months)" };
    $("#catTiles").innerHTML = ["Feminine", "Masculine", "Children"].map(cat => {
      const c = GF.categories.find(x => x.cat === cat);
      const fake = { id: 1, sub: subFor[cat], name: DEPT[cat] };
      return `<a class="cat-tile reveal" href="#shop" data-cat="${cat}">
        <div class="art">${garmentSVG(fake, { fill: fills[cat][0], bg: fills[cat][1] })}</div>
        <span class="arrow"><svg viewBox="0 0 24 24" width="18" fill="none" stroke="currentColor" stroke-width="1.6"><path d="M7 17 17 7M9 7h8v8"/></svg></span>
        <div><h3>${DEPT[cat]}</h3><p>${fmtInt(c.n)} styles · ${fmtBig(c.sold)} sold</p></div>
      </a>`;
    }).join("");
  }

  /* ---------- Bestseller rail ---------- */
  function renderRail() {
    const top = [...GF.products].sort((a, b) => b.sold - a.sold).slice(0, 12);
    $("#rail").innerHTML = top.map(p => cardHTML(p, true)).join("");
    $$("[data-rail]").forEach(b => b.onclick = () => {
      const rail = $(b.dataset.target || "#rail");
      rail.scrollBy({ left: +b.dataset.rail * rail.clientWidth * .8, behavior: "smooth" });
    });
  }

  /* ---------- Personal recommendations and account ---------- */
  async function renderForYou() {
    const country = !session.customer && session.country ? `?country=${encodeURIComponent(session.country)}` : "";
    const res = await api("/api/home" + country);
    const sec = $("#foryou");
    const list = res ? recsOf(res.products) : [];
    if (!list.length) { sec.hidden = true; return; }
    $("#foryouTitle").textContent = res.title;
    $("#foryouSub").innerHTML = esc(res.sub) + aiTag(res);
    $("#foryouRail").innerHTML = list.map(p => cardHTML(p, false, "home", reasonOf(res, p))).join("");
    sec.hidden = false;
    track("impression", "home", null, list.length);
  }

  const COUNTRIES = [...new Set(GF.stores.map(s => s.country))];
  const closeBtn = `<button class="icon-btn close-modal" aria-label="Close"><svg viewBox="0 0 24 24"><path d="M6 6l12 12M18 6 6 18"/></svg></button>`;
  function renderAccountBtn() {
    $("#accountName").textContent = session.customer ? session.customer.name.split(" ")[0] : "Sign in";
    $("#accountBtn").classList.toggle("in", !!session.customer);
  }
  function setCustomer(c) {
    session.customer = c ? { id: c.id, name: c.name, country: c.country } : null;
    local.set("gf-customer", session.customer);
    renderAccountBtn(); renderForYou(); refreshCartRecs();
    toast(c ? `Welcome back, ${c.name.split(" ")[0]}.` : "You're signed out.");
  }
  async function openAccount() {
    const m = $("#accountModal");
    if (session.customer) {
      const c = (await api(`/api/customer/${session.customer.id}`)) || session.customer;
      m.innerHTML = `<div class="account-body">${closeBtn}
        <p class="eyebrow" style="margin:0">Your account</p><h3>${esc(c.name)}</h3>
        <div class="profile-facts"><div><b>${esc(countryName(c.country))}</b>country</div><div><b>${c.age ?? "—"}</b>age</div><div><b>${c.orders ?? "—"}</b>styles bought</div></div>
        <p class="muted" style="font-size:.8rem">Customer no. ${c.id} · ${session.personal ? "Your picks are based on everything you've bought with us." : "Personalised picks are switched off."}
          <button class="link-btn" data-privacy>Privacy settings</button></p>
        <button class="btn btn-ghost" id="signOut">Sign out</button></div>`;
      $("#signOut", m).onclick = () => { setCustomer(null); m.close(); };
    } else {
      const demo = (await api("/api/demo-customers")) || [];
      m.innerHTML = `<div class="account-body">${closeBtn}
        <p class="eyebrow" style="margin:0">Welcome back</p><h3>Sign in</h3>
        <p>Enter your customer number to see picks based on your purchases.</p>
        <form class="account-form" id="signInForm"><input inputmode="numeric" pattern="[0-9]+" required placeholder="Customer number" aria-label="Customer number"><button class="btn btn-dark" type="submit">Sign in</button></form>
        ${demo.length ? `<div><div class="opt-label">Or try a demo customer</div><div class="demo-list">${demo.map(d => `<button class="demo" data-cid="${d.id}"><b>${esc(d.name)}</b><span>${esc(countryName(d.country))} · ${d.age} · ${d.orders} styles</span></button>`).join("")}</div></div>` : ""}
        <div><div class="opt-label">Or shop as a guest from</div><select id="guestCountry"><option value="">Choose a country</option>${COUNTRIES.map(c => `<option value="${esc(c)}"${c === session.country ? " selected" : ""}>${esc(countryName(c))}</option>`).join("")}</select></div>
        <p class="muted" style="font-size:.8rem">How we use your purchases for recommendations: <button class="link-btn" data-privacy>Privacy settings</button></p>
      </div>`;
      $("#signInForm", m).onsubmit = async e => {
        e.preventDefault();
        const c = await api(`/api/customer/${encodeURIComponent(e.target.querySelector("input").value.trim())}`);
        if (!c) { toast(ONLINE ? "We couldn't find that customer number." : "Signing in needs the shop server."); return; }
        setCustomer(c); m.close();
      };
      $$(".demo", m).forEach(b => b.onclick = () => { setCustomer(demo.find(d => d.id === +b.dataset.cid)); m.close(); });
      $("#guestCountry", m).onchange = e => {
        session.country = e.target.value || null;
        local.set("gf-country", session.country);
        renderForYou(); m.close();
        if (session.country) toast(`Shopping from ${countryName(session.country)}.`);
      };
    }
    $(".close-modal", m).onclick = () => m.close();
    m.onclick = e => { if (e.target === m) m.close(); };
    m.showModal();
  }
  $("#accountBtn").onclick = openAccount;

  /* ---------- Privacy: consent for tracking (§ 25 TDDDG) and objection to personalisation (Art. 21 GDPR) ---------- */
  function setConsent(value) {
    session.consent = value;
    local.set("gf-consent", value);
    $("#consentBar").hidden = true;
  }
  function renderConsent() {
    if (!ONLINE || session.consent) return; // as a plain file nothing is tracked anyway
    const bar = $("#consentBar");
    bar.innerHTML = `<div class="wrap consent-inner">
      <p><b>Your privacy.</b> With your consent we measure which recommendations help you — views, clicks, items added and orders.
        Recommendations marked <span class="ai-tag">AI pick</span> are selected automatically by an AI system.</p>
      <div class="consent-actions">
        <button class="link-btn" data-privacy>Details</button>
        <button class="btn btn-ghost" data-consent="no">Decline</button>
        <button class="btn btn-dark" data-consent="yes">Accept</button>
      </div></div>`;
    bar.hidden = false;
  }
  function openPrivacy() {
    const m = $("#privacyModal");
    if ($("#accountModal").open) $("#accountModal").close();
    m.innerHTML = `<div class="account-body">${closeBtn}
      <p class="eyebrow" style="margin:0">Privacy</p><h3>Recommendations &amp; your data</h3>
      <p>Recommendations marked <span class="ai-tag">AI pick</span> are chosen automatically by an AI system. It looks at purchase
        patterns of all customers, the items you're viewing or have in your bag and — if you're signed in — your purchase history.
        It never changes prices and makes no decision with legal effect about you.</p>
      <label class="toggle"><input type="checkbox" id="pvTrack"${session.consent === "yes" ? " checked" : ""}>
        <span><b>Measure recommendations</b>Record views, clicks, items added and orders so we can evaluate our recommendations.
        Only with your consent (§ 25 TDDDG); you can withdraw it here at any time.</span></label>
      <label class="toggle"><input type="checkbox" id="pvPersonal"${session.personal ? " checked" : ""}>
        <span><b>Personalised recommendations</b>Use my purchase history for personal picks, based on our legitimate interest
        (Art. 6(1)(f) GDPR). Untick to object (Art. 21 GDPR) — you'll then see the same picks as a guest.</span></label>
      <button class="btn btn-dark" id="pvSave">Save settings</button></div>`;
    $("#pvSave", m).onclick = () => {
      setConsent($("#pvTrack", m).checked ? "yes" : "no");
      session.personal = $("#pvPersonal", m).checked;
      local.set("gf-personal", session.personal);
      m.close(); renderForYou(); refreshCartRecs();
      toast("Your privacy settings are saved.");
    };
    $(".close-modal", m).onclick = () => m.close();
    m.onclick = e => { if (e.target === m) m.close(); };
    m.showModal();
  }
  document.addEventListener("click", e => {
    const c = e.target.closest("[data-consent]");
    if (c) { setConsent(c.dataset.consent); toast(c.dataset.consent === "yes" ? "Thanks — you can change this in Privacy settings." : "Nothing is tracked. You can change this in Privacy settings."); return; }
    if (e.target.closest("[data-privacy]")) { e.preventDefault(); openPrivacy(); }
  });

  /* ---------- Shop grid with filters ---------- */
  const state = { cat: "all", sub: "all", color: "all", sort: "sold", q: "", shown: 24 };
  function renderChips() {
    const cats = [["all", "All"], ["Feminine", "Women"], ["Masculine", "Men"], ["Children", "Kids"]];
    $("#catChips").innerHTML = cats.map(([v, l]) => `<button class="chip${state.cat === v ? " active" : ""}" data-v="${v}">${l}</button>`).join("");
    const subs = state.cat === "all" ? [...new Set(Object.values(GF.subs).flat())] : GF.subs[state.cat];
    $("#subSelect").innerHTML = `<option value="all">All categories</option>` + subs.map(s => `<option${s === state.sub ? " selected" : ""}>${esc(s)}</option>`).join("");
    const colors = Object.keys(COLORS).sort();
    $("#colorSelect").innerHTML = `<option value="all">All colours</option>` + colors.map(c => `<option value="${c}"${c === state.color ? " selected" : ""}>${c[0] + c.slice(1).toLowerCase()}</option>`).join("");
  }
  function filtered() {
    const q = state.q.trim().toLowerCase();
    let list = GF.products.filter(p =>
      (state.cat === "all" || p.cat === state.cat) &&
      (state.sub === "all" || p.sub === state.sub) &&
      (state.color === "all" || p.color === state.color) &&
      (!q || (p.name + " " + p.de + " " + p.sub + " " + (p.color || "") + " " + DEPT[p.cat]).toLowerCase().includes(q)));
    const sorters = { sold: (a, b) => b.sold - a.sold, priceAsc: (a, b) => a.price - b.price, priceDesc: (a, b) => b.price - a.price, ret: (a, b) => a.ret - b.ret };
    return list.sort(sorters[state.sort]);
  }
  function renderGrid() {
    const list = filtered();
    const title = [state.cat !== "all" ? DEPT[state.cat] : "", state.sub !== "all" ? state.sub : ""].filter(Boolean).join(" — ");
    $("#shopTitle").textContent = state.q ? `Results for “${state.q}”` : title || "All styles";
    $("#resultCount").textContent = `${fmtInt(list.length)} bestselling styles${list.length > state.shown ? ` · showing ${state.shown}` : ""}`;
    $("#grid").innerHTML = list.length ? list.slice(0, state.shown).map(p => cardHTML(p)).join("") : `<div class="empty">No styles match — try another filter.</div>`;
    $("#moreBtn").hidden = list.length <= state.shown;
  }
  const update = (patch) => { Object.assign(state, patch, { shown: 24 }); renderChips(); renderGrid(); };
  $("#catChips").addEventListener("click", e => { const c = e.target.closest(".chip"); if (c) update({ cat: c.dataset.v, sub: "all" }); });
  $("#subSelect").onchange = e => update({ sub: e.target.value });
  $("#colorSelect").onchange = e => update({ color: e.target.value });
  $("#sortSelect").onchange = e => update({ sort: e.target.value });
  $("#moreBtn").onclick = () => { state.shown += 24; renderGrid(); };
  let searchT;
  $("#search").addEventListener("input", e => {
    clearTimeout(searchT);
    searchT = setTimeout(() => { update({ q: e.target.value }); if (e.target.value) $("#shop").scrollIntoView({ behavior: "smooth" }); }, 250);
  });
  document.addEventListener("click", e => {
    const a = e.target.closest("[data-cat]");
    if (a) { update({ cat: a.dataset.cat, sub: "all", q: "" }); $("#search").value = ""; $("#mainNav").classList.remove("open"); }
  });
  $("#menuBtn").onclick = () => $("#mainNav").classList.toggle("open");
  $$("#mainNav a").forEach(a => a.addEventListener("click", () => $("#mainNav").classList.remove("open")));

  /* ---------- Sale calendar ---------- */
  function renderCalendar() {
    const doy = d => (d - new Date(d.getFullYear(), 0, 1)) / 864e5;
    const pctOfYear = md => doy(atYear(md, 2001)) / 365 * 100;
    const months = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
    const todayPct = doy(today) / 365 * 100;
    const rows = [...yearly].sort((a, b) => a.md0.localeCompare(b.md0)).map(c => {
      const l = pctOfYear(c.md0), w = Math.max(pctOfYear(c.md1) - l + 100 / 365, 0);
      const cls = c.live ? "live" : c === next ? "next" : "";
      const scope = c.all ? "Storewide" : `${c.items.length} categories · ${[...new Set(c.items.map(i => DEPT[i.split(" · ")[0]]))].join(", ")}`;
      const days = Math.round((c.to - c.from) / 864e5) + 1;
      return `<div class="cal-row ${cls}">
        <div class="info"><h4>${esc(c.name)}</h4><span>${c.from.toLocaleDateString("en-GB", { day: "numeric", month: "short" })}${days > 1 ? " – " + c.to.toLocaleDateString("en-GB", { day: "numeric", month: "short" }) : ""} · ${scope}</span></div>
        <div class="cal-bar-wrap"><div class="today-line" style="left:${todayPct}%"></div><div class="cal-bar" style="left:min(${l}%, calc(100% - 46px));width:${w}%" title="${c.all ? "All categories" : c.items.map(esc).join("\n")}">−${Math.round(c.pct * 100)}%</div></div>
      </div>`;
    }).join("");
    $("#calendar").innerHTML = `<div class="cal-row cal-head"><div></div><div class="cal-months">${months.map(m => `<span>${m}</span>`).join("")}<i class="today-tag" style="left:${todayPct}%">Today</i></div></div>` + rows;
  }

  /* ---------- Monthly pieces sold (single series, hover tooltip) — no revenue figures on the shop ---------- */
  function renderChart() {
    const data = GF.months;
    const W = 820, H = 300, M = { t: 24, r: 8, b: 30, l: 44 };
    const iw = W - M.l - M.r, ih = H - M.t - M.b;
    const max = Math.max(...data.map(d => d.units));
    const step = Math.ceil(max / 4 / 5e4) * 5e4;
    const top = step * 4;
    const bw = iw / data.length;
    const y = v => M.t + ih - v / top * ih;
    const peaks = new Set([...data].sort((a, b) => b.units - a.units).slice(0, 2).map(d => d.m));
    let g = "";
    for (let v = 0; v <= top; v += step) g += `<line class="grid-line" x1="${M.l}" x2="${W - M.r}" y1="${y(v)}" y2="${y(v)}"/><text class="axis-label" x="${M.l - 8}" y="${y(v) + 4}" text-anchor="end">${v / 1e3}k</text>`;
    const bars = data.map((d, i) => {
      const x = M.l + i * bw, w = bw - 4;
      const yy = y(d.units);
      // bar with 4px rounded top, square at baseline
      const path = `M${x + 2} ${M.t + ih}V${yy + 4}q0-4 4-4h${w - 8}q4 0 4 4V${M.t + ih}Z`;
      const lab = d.m.endsWith("-01") ? `<text class="axis-label" x="${x + 2}" y="${H - 8}">${d.m.slice(0, 4)}</text>` : "";
      const note = peaks.has(d.m) ? `<text class="note" x="${x + bw / 2}" y="${yy - 8}" text-anchor="middle">${Math.round(d.units / 1e3)}k</text>` : "";
      return `<g data-i="${i}"><rect class="hit" x="${x}" y="${M.t}" width="${bw}" height="${ih}"/><path class="bar${peaks.has(d.m) ? " peak" : ""}" d="${path}"/>${note}${lab}</g>`;
    }).join("");
    $("#monthChart").innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Bar chart of pieces sold per month">${g}<line x1="${M.l}" x2="${W - M.r}" y1="${M.t + ih}" y2="${M.t + ih}" stroke="#bfb3a3"/>${bars}</svg>`;
    const first = new Date(data[0].m + "-01"), last = new Date(data.at(-1).m + "-01");
    const mf = d => d.toLocaleDateString("en-GB", { month: "short", year: "numeric" });
    $("#chartMeta").textContent = `${mf(first)} – ${mf(last)} · total ${fmtBig(GF.kpi.units)} pieces`;

    const tip = $("#tooltip"), card = $(".chart-card");
    $("#monthChart svg").addEventListener("mousemove", e => {
      const gEl = e.target.closest("g[data-i]");
      if (!gEl) { tip.hidden = true; return; }
      const d = data[+gEl.dataset.i];
      const r = card.getBoundingClientRect();
      tip.innerHTML = `<b>${fmtBig(d.units)} pieces</b>${new Date(d.m + "-01").toLocaleDateString("en-GB", { month: "long", year: "numeric" })}`;
      tip.style.left = (e.clientX - r.left) + "px"; tip.style.top = (e.clientY - r.top) + "px";
      tip.hidden = false;
    });
    $("#monthChart svg").addEventListener("mouseleave", () => (tip.hidden = true));

    const total = GF.categories.reduce((s, c) => s + c.sold, 0);
    const maxSold = Math.max(...GF.categories.map(c => c.sold));
    $("#deptBars").innerHTML = [...GF.categories].sort((a, b) => b.sold - a.sold).map(c => `
      <div class="dept">
        <div class="dept-top"><strong>${DEPT[c.cat]}</strong><span>${fmtBig(c.sold)} pieces · ${Math.round(c.sold / total * 100)}%</span></div>
        <div class="dept-track"><div class="dept-fill" data-w="${c.sold / maxSold * 100}"></div></div>
        <small>${fmtInt(c.n)} styles in the range</small>
      </div>`).join("");
  }

  /* ---------- Store map ---------- */
  let activeCountry = "all";
  function renderStores() {
    const W = 1000, H = 330;
    const lon0 = -130, lon1 = 135, lat0 = 18, lat1 = 62;
    const px = lon => (lon - lon0) / (lon1 - lon0) * W;
    const py = lat => (lat1 - lat) / (lat1 - lat0) * H;
    const maxUnits = Math.max(...GF.stores.map(s => s.units));
    let gl = "";
    for (let lo = -120; lo <= 130; lo += 10) gl += `<line class="gl" x1="${px(lo)}" x2="${px(lo)}" y1="0" y2="${H}"/>`;
    for (let la = 20; la <= 60; la += 10) gl += `<line class="gl" x1="0" x2="${W}" y1="${py(la)}" y2="${py(la)}"/>`;
    const regions = [["North America", -98, 52], ["Europe", 2, 60], ["China", 108, 44]]
      .map(([n, lo, la]) => `<text class="region" x="${px(lo)}" y="${py(la)}" text-anchor="middle">${n}</text>`).join("");
    const dots = [...GF.stores].sort((a, b) => b.units - a.units).map(s =>
      `<circle class="dot" data-s="${s.id}" data-c="${esc(s.country)}" cx="${px(s.lon)}" cy="${py(s.lat)}" r="${4 + Math.sqrt(s.units / maxUnits) * 14}"><title>${CITY[s.city] || s.city}: ${fmtBig(s.units)} pieces sold</title></circle>`).join("");
    $("#map").innerHTML = `<svg viewBox="0 0 ${W} ${H}" role="img" aria-label="Map of store locations sized by pieces sold">${gl}${regions}${dots}<g id="mapLbl"></g></svg>`;

    const countries = [...new Set(GF.stores.map(s => s.country))];
    $("#countryChips").innerHTML = [["all", "All countries"], ...countries.map(c => [c, countryName(c)])]
      .map(([v, l]) => `<button class="chip${v === activeCountry ? " active" : ""}" data-country="${esc(v)}">${esc(l)}</button>`).join("");

    const ranked = [...GF.stores].sort((a, b) => b.units - a.units);
    const rank = new Map(ranked.map((s, i) => [s.id, i + 1]));
    const list = GF.stores.filter(s => activeCountry === "all" || s.country === activeCountry);
    $("#storeList").innerHTML = list.sort((a, b) => b.units - a.units).map(s => `
      <div class="store" data-s="${s.id}">
        <span class="country">${esc(countryName(s.country))}</span>
        <h4>${cityName(s.city)}</h4>
        <dl><dt>Pieces sold</dt><dd>${fmtBig(s.units)}</dd><dt>Team</dt><dd>${s.emp} people</dd></dl>
        <span class="rank-pill">#${rank.get(s.id)} of ${GF.stores.length} by pieces sold</span>
      </div>`).join("");
    $$("#map .dot").forEach(d => d.classList.toggle("dim", activeCountry !== "all" && d.dataset.c !== activeCountry));
  }
  function highlightStore(id) {
    $$("#map .dot").forEach(d => d.classList.toggle("on", +d.dataset.s === id));
    $$(".store").forEach(d => d.classList.toggle("on", +d.dataset.s === id));
    const s = GF.stores.find(x => x.id === id), dot = $(`#map .dot[data-s="${id}"]`);
    $("#mapLbl").innerHTML = s && dot ? `<text class="lbl" x="${+dot.getAttribute("cx")}" y="${+dot.getAttribute("cy") - +dot.getAttribute("r") - 6}" text-anchor="middle">${esc(CITY[s.city] || s.city)} · ${fmtBig(s.units)} pieces</text>` : "";
  }
  $("#countryChips").addEventListener("click", e => { const c = e.target.closest("[data-country]"); if (c) { activeCountry = c.dataset.country; renderStores(); } });
  $("#map").addEventListener("mouseover", e => { const d = e.target.closest(".dot"); if (d) highlightStore(+d.dataset.s); });
  $("#map").addEventListener("mouseleave", () => highlightStore(null));
  $("#storeList").addEventListener("mouseover", e => { const d = e.target.closest(".store"); if (d) highlightStore(+d.dataset.s); });

  $("#newsForm").addEventListener("submit", e => { e.preventDefault(); e.target.reset(); toast(`You're on the list — see you at the ${next.name}.`); });

  /* ---------- Reveal on scroll ---------- */
  function setupReveal() {
    $$(".section-head, .insight-grid, .map-card, .calendar").forEach(el => el.classList.add("reveal"));
    const io = new IntersectionObserver(entries => entries.forEach(en => {
      if (!en.isIntersecting) return;
      en.target.classList.add("in");
      $$(".dept-fill", en.target).forEach(f => (f.style.width = f.dataset.w + "%"));
      io.unobserve(en.target);
    }), { threshold: .12 });
    $$(".reveal").forEach(el => io.observe(el));
  }

  renderAnnounce(); renderHero(); renderTiles(); renderRail();
  renderChips(); renderGrid(); renderCalendar(); renderChart(); renderStores(); renderBag();
  renderAccountBtn(); renderForYou(); restoreBag();
  showDemoNotice(renderConsent);

  // Notice before entering: university project, not a real shop. Shown once per browser session;
  // it can only be closed with the button, so nobody enters the shop without having seen it.
  function showDemoNotice(then) {
    let seen = false;
    try { seen = sessionStorage.getItem("gf-notice") === "1"; } catch { /* storage unavailable */ }
    const m = $("#demoNotice");
    if (seen || !m?.showModal) { then(); return; }
    let ok = false;
    m.addEventListener("cancel", e => e.preventDefault());
    // browsers may still close a dialog on Esc without prior user interaction: then simply reopen it
    m.addEventListener("close", () => { if (!ok) m.showModal(); });
    $("#demoNoticeOk", m).onclick = () => {
      ok = true;
      try { sessionStorage.setItem("gf-notice", "1"); } catch { /* storage unavailable */ }
      m.close(); then();
    };
    m.showModal();
  }
  setupReveal();
})();
