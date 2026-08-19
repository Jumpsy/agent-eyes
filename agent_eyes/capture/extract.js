/* Agent Eyes — in-page extraction.
 * Runs inside the target page. Returns one JSON blob describing the live
 * design system, every asset reference, and the UI's structural anatomy.
 * Reads the CSSOM, never guesses from pixels. */
(() => {
  const norm = (c) => {
    if (!c) return null;
    const s = String(c).trim();
    if (!s || s === 'none') return null;
    const m = s.match(/^rgba?\(([^)]+)\)$/i);
    if (!m) return s.toLowerCase();
    const p = m[1].split(/[,\s/]+/).filter(Boolean).map(Number);
    const [r, g, b] = p;
    const a = p.length > 3 ? p[3] : 1;
    if (a === 0) return null;                       // fully transparent = not a color
    const hex = '#' + [r, g, b].map((v) => Math.max(0, Math.min(255, v | 0)).toString(16).padStart(2, '0')).join('');
    return a < 1 ? `${hex}@${a.toFixed(2)}` : hex;
  };

  const bump = (map, key, el, role) => {
    if (key == null) return;
    const k = String(key);
    if (!map[k]) map[k] = { value: k, count: 0, roles: {}, sample: null };
    const e = map[k];
    e.count++;
    if (role) e.roles[role] = (e.roles[role] || 0) + 1;
    if (!e.sample && el) e.sample = sel(el);
  };

  const sel = (el) => {
    if (!el || el.nodeType !== 1) return null;
    const id = el.id ? `#${el.id}` : '';
    if (id) return el.tagName.toLowerCase() + id;
    const cls = (el.className && typeof el.className === 'string')
      ? '.' + el.className.trim().split(/\s+/).slice(0, 2).join('.')
      : '';
    return el.tagName.toLowerCase() + cls;
  };

  const abs = (u) => { try { return new URL(u, location.href).href; } catch { return null; } };

  const urlsFromCss = (v) => {
    const out = [];
    if (!v || v === 'none') return out;
    const re = /url\((['"]?)(.*?)\1\)/g;
    let m;
    while ((m = re.exec(v))) { const a = abs(m[2]); if (a) out.push(a); }
    return out;
  };

  // ---------- walk every rendered element ----------
  const colors = {}, bgColors = {}, textColors = {}, borderColors = {};
  const families = {}, sizes = {}, weights = {}, lineHeights = {}, letterSpacings = {};
  const radii = {}, shadows = {}, borders = {}, spacing = {}, zIndexes = {}, transitions = {};
  const gradients = {};
  const bgImages = new Set();

  const all = document.querySelectorAll('*');
  let visible = 0;

  for (const el of all) {
    const tag = el.tagName;
    if (tag === 'SCRIPT' || tag === 'STYLE' || tag === 'NOSCRIPT' || tag === 'META' || tag === 'LINK') continue;
    const r = el.getBoundingClientRect();
    const cs = getComputedStyle(el);
    if (cs.display === 'none' || cs.visibility === 'hidden' || cs.opacity === '0') continue;
    if (r.width === 0 && r.height === 0) continue;
    visible++;

    const area = Math.max(1, r.width * r.height);
    const hasText = [...el.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());

    // color
    const bg = norm(cs.backgroundColor);
    if (bg) { bump(bgColors, bg, el, 'background'); bump(colors, bg, el, 'background'); }
    if (hasText) {
      const fg = norm(cs.color);
      if (fg) { bump(textColors, fg, el, 'text'); bump(colors, fg, el, 'text'); }
    }
    if (cs.borderTopWidth !== '0px' || cs.borderBottomWidth !== '0px' ||
        cs.borderLeftWidth !== '0px' || cs.borderRightWidth !== '0px') {
      const bc = norm(cs.borderTopColor);
      if (bc) { bump(borderColors, bc, el, 'border'); bump(colors, bc, el, 'border'); }
      const bw = cs.borderTopWidth, bs = cs.borderTopStyle;
      if (bw && bw !== '0px' && bs !== 'none') bump(borders, `${bw} ${bs}`, el);
    }

    // gradients / background images
    const bi = cs.backgroundImage;
    if (bi && bi !== 'none') {
      if (/gradient\(/i.test(bi)) bump(gradients, bi.slice(0, 300), el);
      urlsFromCss(bi).forEach((u) => bgImages.add(u));
    }

    // typography — only where text actually renders
    if (hasText) {
      bump(families, cs.fontFamily, el);
      bump(sizes, cs.fontSize, el);
      bump(weights, cs.fontWeight, el);
      bump(lineHeights, cs.lineHeight, el);
      if (cs.letterSpacing && cs.letterSpacing !== 'normal') bump(letterSpacings, cs.letterSpacing, el);
    }

    // shape
    const rad = cs.borderRadius;
    if (rad && rad !== '0px') bump(radii, rad, el);
    const sh = cs.boxShadow;
    if (sh && sh !== 'none') bump(shadows, sh.slice(0, 300), el);
    if (cs.zIndex && cs.zIndex !== 'auto') bump(zIndexes, cs.zIndex, el);
    if (cs.transitionDuration && cs.transitionDuration !== '0s') {
      bump(transitions, `${cs.transitionProperty} ${cs.transitionDuration} ${cs.transitionTimingFunction}`.slice(0, 200), el);
    }

    // spacing rhythm — the numbers a design system is actually built on
    for (const p of ['paddingTop', 'paddingBottom', 'paddingLeft', 'paddingRight',
                     'marginTop', 'marginBottom', 'marginLeft', 'marginRight',
                     'rowGap', 'columnGap']) {
      const v = cs[p];
      if (v && v !== '0px' && v !== 'normal' && v.endsWith('px')) {
        const n = parseFloat(v);
        if (n > 0 && n <= 400) bump(spacing, `${n}px`, el);
      }
    }
    void area;
  }

  // ---------- CSS custom properties (the declared token layer) ----------
  const customProps = {};
  const mediaQueries = {};
  const fontFaces = [];
  let rulesReadable = 0, sheetsBlocked = 0;

  for (const sheet of document.styleSheets) {
    let rules;
    try { rules = sheet.cssRules; } catch { sheetsBlocked++; continue; }
    if (!rules) continue;
    const walk = (list) => {
      for (const rule of list) {
        rulesReadable++;
        if (rule.type === CSSRule.STYLE_RULE && rule.style) {
          for (const prop of rule.style) {
            if (prop.startsWith('--')) {
              const val = rule.style.getPropertyValue(prop).trim();
              if (val && !customProps[prop]) customProps[prop] = val;
            }
          }
        } else if (rule.type === CSSRule.MEDIA_RULE) {
          const t = rule.conditionText || rule.media?.mediaText;
          if (t) mediaQueries[t] = (mediaQueries[t] || 0) + 1;
          if (rule.cssRules) walk(rule.cssRules);
        } else if (rule.type === CSSRule.FONT_FACE_RULE && rule.style) {
          fontFaces.push({
            family: rule.style.getPropertyValue('font-family').replace(/['"]/g, '').trim(),
            weight: rule.style.getPropertyValue('font-weight').trim() || null,
            style: rule.style.getPropertyValue('font-style').trim() || null,
            display: rule.style.getPropertyValue('font-display').trim() || null,
            sources: urlsFromCss(rule.style.getPropertyValue('src')),
          });
        } else if (rule.cssRules) walk(rule.cssRules);
      }
    };
    try { walk(rules); } catch { sheetsBlocked++; }
  }

  // ---------- assets ----------
  const images = [];
  for (const img of document.querySelectorAll('img')) {
    const r = img.getBoundingClientRect();
    const src = img.currentSrc || img.src;
    if (!src) continue;
    images.push({
      url: abs(src), alt: img.alt || null,
      natural: { w: img.naturalWidth, h: img.naturalHeight },
      rendered: { w: Math.round(r.width), h: Math.round(r.height) },
      srcset: img.getAttribute('srcset') || null,
      loading: img.getAttribute('loading') || null,
      likelyLogo: /logo|brand|wordmark/i.test(`${src} ${img.alt} ${img.className}`),
    });
  }

  const inlineSvgs = [];
  for (const svg of document.querySelectorAll('svg')) {
    const r = svg.getBoundingClientRect();
    if (r.width === 0 && r.height === 0) continue;
    const markup = svg.outerHTML;
    if (markup.length > 60000) continue;
    inlineSvgs.push({
      markup,
      size: { w: Math.round(r.width), h: Math.round(r.height) },
      selector: sel(svg),
      cls: (svg.getAttribute('class') || '') + ' ' + (svg.parentElement?.getAttribute('class') || ''),
      likelyIcon: r.width <= 64 && r.height <= 64,
      likelyLogo: /logo|brand|wordmark/i.test(markup.slice(0, 400) + ' ' + (svg.getAttribute('class') || '')),
    });
  }

  const links = [...document.querySelectorAll('link')].map((l) => ({
    rel: l.rel, href: abs(l.href), type: l.type || null, sizes: l.getAttribute('sizes') || null,
    as: l.getAttribute('as') || null, crossOrigin: l.getAttribute('crossorigin') || null,
  }));
  const icons = links.filter((l) => /icon|apple-touch|mask-icon|manifest/i.test(l.rel || ''));

  const meta = {};
  for (const m of document.querySelectorAll('meta[property], meta[name]')) {
    const k = m.getAttribute('property') || m.getAttribute('name');
    const v = m.getAttribute('content');
    if (k && v && !meta[k]) meta[k] = v;
  }

  const videos = [...document.querySelectorAll('video')].map((v) => ({
    src: abs(v.currentSrc || v.src || ''),
    poster: v.poster ? abs(v.poster) : null,
    sources: [...v.querySelectorAll('source')].map((s) => abs(s.src)).filter(Boolean),
  })).filter((v) => v.src || v.sources.length || v.poster);

  // ---------- anatomy: the structural regions worth cropping ----------
  const RECIPES = [
    ['nav',     'header, nav, [role="navigation"], [class*="navbar" i], [class*="header" i]'],
    ['hero',    'main > section:first-of-type, [class*="hero" i], [class*="banner" i], section:first-of-type'],
    ['button',  'button, a[class*="btn" i], a[class*="button" i], [role="button"], input[type="submit"]'],
    ['card',    '[class*="card" i], article, [class*="tile" i]'],
    ['form',    'form, [class*="form" i]'],
    ['input',   'input:not([type="hidden"]):not([type="submit"]), textarea, select'],
    ['footer',  'footer, [role="contentinfo"], [class*="footer" i]'],
    ['modal',   '[role="dialog"], [class*="modal" i], [class*="drawer" i]'],
    ['table',   'table, [role="table"], [class*="table" i]'],
    ['pricing', '[class*="pricing" i], [class*="plan" i], [class*="tier" i]'],
    ['badge',   '[class*="badge" i], [class*="chip" i], [class*="pill" i], [class*="tag" i]'],
    ['avatar',  '[class*="avatar" i], [class*="profile-pic" i]'],
  ];

  const seen = new Set();
  const anatomy = [];
  for (const [kind, selector] of RECIPES) {
    let nodes = [];
    try { nodes = [...document.querySelectorAll(selector)]; } catch { continue; }
    let taken = 0;
    for (const el of nodes) {
      if (taken >= 6) break;
      const r = el.getBoundingClientRect();
      if (r.width < 8 || r.height < 8) continue;
      if (r.width > window.innerWidth * 3) continue;
      const cs = getComputedStyle(el);
      if (cs.display === 'none' || cs.visibility === 'hidden') continue;
      const key = `${Math.round(r.x)},${Math.round(r.y + scrollY)},${Math.round(r.width)},${Math.round(r.height)}`;
      if (seen.has(key)) continue;
      seen.add(key);
      el.setAttribute('data-agent-eyes-id', `${kind}-${taken}`);
      anatomy.push({
        kind, index: taken,
        marker: `[data-agent-eyes-id="${kind}-${taken}"]`,
        selector: sel(el),
        box: { x: Math.round(r.x), y: Math.round(r.y + scrollY), w: Math.round(r.width), h: Math.round(r.height) },
        text: (el.innerText || '').trim().slice(0, 160) || null,
      });
      taken++;
    }
  }

  // ---------- rank + shape the output ----------
  const rank = (map, limit = 40) => Object.values(map)
    .sort((a, b) => b.count - a.count)
    .slice(0, limit)
    .map((e) => ({
      value: e.value,
      count: e.count,
      roles: Object.keys(e.roles).sort((a, b) => e.roles[b] - e.roles[a]),
      sample: e.sample,
    }));

  // A design system's spacing scale is a handful of numbers used over and over.
  // Raw computed values are full of sub-pixel junk from rounding and rem maths
  // (3.71875px), so snap to the nearest half-pixel, merge, and keep only the
  // steps the page actually leans on. `rawScale` keeps the unfiltered truth.
  const rawScale = (map) => Object.values(map)
    .map((e) => ({ ...e, n: parseFloat(e.value) }))
    .filter((e) => !Number.isNaN(e.n))
    .sort((a, b) => a.n - b.n)
    .map((e) => ({ value: e.value, count: e.count }));

  const scale = (map, limit = 24) => {
    const merged = {};
    let total = 0;
    for (const e of Object.values(map)) {
      const n = parseFloat(e.value);
      if (Number.isNaN(n)) continue;
      const snapped = Math.round(n * 2) / 2;
      const key = `${snapped}px`;
      merged[key] = (merged[key] || 0) + e.count;
      total += e.count;
    }
    const floor = Math.max(2, Math.round(total * 0.005));
    return Object.entries(merged)
      .filter(([, count]) => count >= floor)
      .sort((a, b) => b[1] - a[1])
      .slice(0, limit)
      .sort((a, b) => parseFloat(a[0]) - parseFloat(b[0]))
      .map(([value, count]) => ({ value, count }));
  };

  return {
    url: location.href,
    title: document.title || null,
    lang: document.documentElement.lang || null,
    viewport: { w: window.innerWidth, h: window.innerHeight, dpr: devicePixelRatio },
    page: { scrollHeight: document.documentElement.scrollHeight, elements: all.length, visibleElements: visible },
    colorScheme: getComputedStyle(document.documentElement).colorScheme || null,

    design: {
      colors: { all: rank(colors, 48), background: rank(bgColors, 24), text: rank(textColors, 24), border: rank(borderColors, 16) },
      gradients: rank(gradients, 12),
      typography: {
        families: rank(families, 12),
        sizes: scale(sizes, 20),
        weights: rank(weights, 12),
        lineHeights: rank(lineHeights, 16),
        letterSpacings: rank(letterSpacings, 10),
        fontFaces,
      },
      spacing: scale(spacing),
      spacingRaw: rawScale(spacing),
      radii: rank(radii, 16),
      shadows: rank(shadows, 16),
      borders: rank(borders, 12),
      zIndexes: rank(zIndexes, 12),
      transitions: rank(transitions, 10),
      customProperties: customProps,
      breakpoints: Object.entries(mediaQueries).map(([q, n]) => ({ query: q, rules: n })).sort((a, b) => b.rules - a.rules).slice(0, 30),
    },

    assets: { images, inlineSvgs, icons, links: links.filter((l) => /stylesheet|preload|manifest/i.test(l.rel || '')), backgroundImages: [...bgImages], videos, meta },
    anatomy,
    diagnostics: { cssRulesRead: rulesReadable, styleSheetsBlocked: sheetsBlocked, styleSheets: document.styleSheets.length },
  };
})()
