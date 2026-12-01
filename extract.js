// Runs inside each product page (desktop and mobile). Collects every element the
// monitor checks. Only what is visible at the current viewport counts as "shown".
() => {
  const abs = (u) => { try { return u ? new URL(u, location.href).href : ''; } catch (e) { return u || ''; } };
  // Links: drop tracking parameters Shopify adds to recommendation links (pr_*, _pos, _sid…)
  const linkAbs = (u) => {
    const a = abs(u);
    try {
      const x = new URL(a);
      [...x.searchParams.keys()].forEach((k) => { if (/^(pr_|_pos|_sid|_ss|_psq|_fid|_v$|utm_)/.test(k)) x.searchParams.delete(k); });
      return x.href;
    } catch (e) { return a; }
  };
  const visible = (el) => {
    if (!el) return false;
    let n = el;
    while (n && n !== document.documentElement) {
      const cs = getComputedStyle(n);
      if (cs.display === 'none' || cs.visibility === 'hidden') return false;
      n = n.parentElement;
    }
    return true;
  };
  // The URL this device will actually show: loaded src, else the <picture> source
  // whose media query matches, else srcset/src/data-src.
  // data: URIs are lazy-load placeholders, not the real image — look past them.
  const real = (u) => (u && !/^data:/i.test(u.trim())) ? u : '';
  const effectiveSrc = (i) => {
    if (real(i.currentSrc)) return abs(i.currentSrc);
    const pic = i.closest('picture');
    if (pic) {
      for (const s of pic.querySelectorAll('source')) {
        if (!s.media || matchMedia(s.media).matches) {
          const first = real((s.getAttribute('srcset') || s.getAttribute('data-srcset') || '').split(',')[0].trim().split(' ')[0]);
          if (first) return abs(first);
        }
      }
    }
    const pick = (v) => real((v || '').split(',').pop().trim().split(' ')[0]);
    return abs(real(i.getAttribute('data-src')) || pick(i.getAttribute('data-srcset')) || pick(i.getAttribute('srcset'))
      || real(i.getAttribute('src')) || '');
  };
  const img = (i) => ({
    src: effectiveSrc(i),
    placeholder: /^data:/i.test((i.currentSrc || i.getAttribute('src') || '').trim()),
    alt: i.getAttribute('alt') || '',
    complete: i.complete,
    naturalWidth: i.naturalWidth,
    visible: visible(i),
  });
  const text = (el) => (el ? (el.innerText || el.textContent || '') : '').replace(/\s+/g, ' ').trim();

  const out = { url: location.href, title: document.title, sections: {}, links: [] };

  // 1. Listing images
  const main = document.querySelector('.product__media-list');
  const thumbs = document.querySelector('.thumbnail-list');
  out.sections.gallery = {
    present: !!main,
    main: main ? [...main.querySelectorAll('img')].map(img) : [],
    thumbs: thumbs ? [...thumbs.querySelectorAll('img')].map(img) : [],
  };

  // 2a. Flavour / colour swatches
  const swRoot = document.querySelector('.color-swatch');
  const seenF = new Set();
  out.sections.flavours = {
    present: !!swRoot,
    visible: visible(swRoot),
    items: swRoot ? [...swRoot.querySelectorAll('a')].filter((a) => {
      const k = a.getAttribute('href') + '|' + text(a);
      if (seenF.has(k)) return false; seenF.add(k); return true;
    }).map((a) => ({
      label: text(a) || (a.querySelector('img') ? a.querySelector('img').alt : ''),
      href: a.getAttribute('href') || '',
      absHref: linkAbs(a.getAttribute('href')),
      active: a.classList.contains('active') || a.getAttribute('aria-current') === 'page',
      img: a.querySelector('img') ? img(a.querySelector('img')) : null,
    })) : [],
  };

  // 2b. Weight packs
  const packRoot = document.querySelector('.bf-pack');
  out.sections.weights = {
    present: !!packRoot,
    visible: visible(packRoot),
    items: packRoot ? [...packRoot.querySelectorAll('.bf-pack__opt')].map((a) => ({
      label: text(a.querySelector('.bf-pack__weight')) || text(a).split(' ').slice(0, 2).join(' '),
      href: a.getAttribute('href') || '',
      absHref: linkAbs(a.getAttribute('href')),
      active: a.classList.contains('is-selected') || a.classList.contains('active'),
      tag: a.tagName,
      img: a.querySelector('img') ? img(a.querySelector('img')) : null,
    })) : [],
  };

  // 3. Key benefits — the theme renders a desktop copy and a mobile copy
  const kbs = [...document.querySelectorAll('.key-benefits')];
  const kb = kbs.find(visible) || null;
  out.sections.keyBenefits = {
    present: kbs.length > 0,
    visibleCopy: !!kb,
    heading: kb ? text(kb.querySelector('h1,h2,h3,h4')) : '',
    slides: kb ? [...kb.querySelectorAll('.swiper-slide')].filter((s) => !s.classList.contains('swiper-slide-duplicate')).map((s) => ({
      text: text(s),
      img: s.querySelector('img') ? img(s.querySelector('img')) : null,
    })) : [],
  };

  // 4. Lab reports
  const labWrap = document.querySelector('.labreportaccordia')
    || ([...document.querySelectorAll('button, summary, h2, h3')].find((b) => /^lab reports?$/i.test(text(b))) || {}).parentElement
    || null;
  out.sections.labReports = {
    present: !!labWrap,
    links: labWrap ? [...labWrap.querySelectorAll('a')].map((a) => ({
      label: text(a), href: a.getAttribute('href') || '', absHref: linkAbs(a.getAttribute('href')),
    })) : [],
  };

  // 5. A+ content
  const ap = document.querySelector('.aplus-images');
  out.sections.aplus = {
    present: !!ap,
    images: ap ? [...ap.querySelectorAll('img')].map(img) : [],
  };

  // Everything else: every link on the page
  out.links = [...document.querySelectorAll('a[href]')].map((a) => ({
    href: a.getAttribute('href'), absHref: linkAbs(a.getAttribute('href')), label: text(a).slice(0, 60),
  }));
  return out;
}
