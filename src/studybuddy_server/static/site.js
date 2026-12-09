(() => {
  const $ = (s, r = document) => r.querySelector(s), $$ = (s, r = document) => [...r.querySelectorAll(s)];
  document.documentElement.classList.add('js');
  const calm = matchMedia('(prefers-reduced-motion: reduce)').matches;
  // Reduced motion: the hero video stays on its first frame (2026-10-13).
  const film = $('.hero-video');
  if (film && calm) { film.removeAttribute('autoplay'); film.pause(); film.controls = true; }
  // A phone that refuses to autoplay (iOS Low Power Mode, a data saver) left a still frame with nothing to
  // press (Ari, 2026-10-14: "the video isn't playing on the mobile website"): show the controls instead.
  if (film && !calm) { const tried = film.play && film.play(); if (tried && tried.catch) tried.catch(() => { film.controls = true; }); }
  // A phone plays the vertical cut (<source media>, chosen once at load), so the frame and the poster follow
  // the cut that was chosen, not the width now: a rotated phone keeps its tall frame (2026-10-14).
  if (film) {
    const tall = on => { film.classList.toggle('tall', on); if (on && film.dataset.posterPhone) film.poster = film.dataset.posterPhone; };
    // The video's own size once known (it may be known before this deferred script runs), else the width.
    const fit = () => tall(film.readyState >= 1 ? film.videoHeight > film.videoWidth : matchMedia('(max-width:600px)').matches);
    fit();
    film.addEventListener('loadedmetadata', fit);
  }

  // Words start visible. Hide them for the fade only while this script is
  // running and the visitor allows motion. Anything the observer misses is
  // shown after a moment, so a section cannot stay blank.
  const reveals = $$('.reveal');
  if (!calm && reveals.length && 'IntersectionObserver' in window) {
    const seen = el => el.classList.add('in');
    const io = new IntersectionObserver(es => es.forEach(e => {
      if (e.isIntersecting) { seen(e.target); io.unobserve(e.target); }
    }), { rootMargin: '0px 0px -8% 0px', threshold: .12 });
    const onScreen = el => {
      const r = el.getBoundingClientRect();
      return r.bottom > 0 && r.top < innerHeight * 0.92;
    };
    const waiting = [];
    reveals.forEach(el => { if (onScreen(el)) waiting.push(el); else io.observe(el); });
    document.documentElement.classList.add('motion');
    const tick = window.requestAnimationFrame || (fn => setTimeout(fn, 16));
    tick(() => waiting.forEach(seen));
    setTimeout(() => reveals.forEach(seen), 2500);
  }

  // intro words
  const words = [];
  ['#intro', '#intro2'].forEach(id => { const p = $(id); if (!p) return;
    p.innerHTML = p.textContent.split(' ').map(w => `<span class="w">${w}</span>`).join(' '); words.push(...$$('.w', p)); });

  // showcase tabs
  const tabs = $$('#tabs button'), imgs = $$('#panels picture'), bar = $('#bar'), cap = $('#cap');
  const caps = ['Your next class, a summary of the last one, and what’s due this week.', 'Everything due, soonest first, with its draft beside it.',
    'Mock exams, each chapter’s quiz, and today’s flashcards.', 'Each chapter’s notes, and each week in one summary.'];
  let cur = 0;
  const go = n => { cur = (n + tabs.length) % tabs.length;
    tabs.forEach((t, i) => t.setAttribute('aria-selected', i === cur));
    imgs.forEach((m, i) => m.classList.toggle('on', i === cur));
    bar.style.transform = `translateX(${cur * 100}%)`;
    cap.style.opacity = 0; setTimeout(() => { cap.textContent = caps[cur]; cap.style.opacity = 1; }, 200); };
  tabs.forEach((t, i) => t.onclick = () => go(i));
  if ($('#prev')) { $('#prev').onclick = () => go(cur - 1); $('#next').onclick = () => go(cur + 1); }

  // faq
  const rail = $$('#rail button'), qas = $$('#qas .qa');
  rail.forEach((b, i) => b.onclick = () => { rail.forEach((x, j) => x.setAttribute('aria-selected', j === i)); qas.forEach((q, j) => q.classList.toggle('on', j === i)); });
  $$('.q').forEach(q => { const b = $('button', q);
    b.insertAdjacentHTML('beforeend', '<svg width="14" height="14" viewBox="0 0 14 14" fill="none" stroke="currentColor" stroke-width="1.5"><path d="m2 5 5 5 5-5"/></svg>');
    b.setAttribute('aria-expanded', false);
    b.onclick = () => { const open = q.toggleAttribute('open-state'); b.setAttribute('aria-expanded', open); }; });

  // The card tilts toward the pointer with a glare, as the dashboard's member card does
  // (member-card.js); it rests at a slight angle. Reduced motion leaves it flat.
  const tilt = $('#tilt');
  if (tilt && !calm) {
    const MAX = 10;
    const move = e => { const r = tilt.getBoundingClientRect();
      const x = Math.min(1, Math.max(0, (e.clientX - r.left) / r.width)), y = Math.min(1, Math.max(0, (e.clientY - r.top) / r.height));
      tilt.style.setProperty('--rx', ((0.5 - y) * 2 * MAX).toFixed(2) + 'deg');
      tilt.style.setProperty('--ry', ((x - 0.5) * 2 * MAX).toFixed(2) + 'deg');
      tilt.style.setProperty('--gx', (x * 100).toFixed(1) + '%'); tilt.style.setProperty('--gy', (y * 100).toFixed(1) + '%');
      tilt.classList.add('is-hover'); };
    const leave = () => { ['--rx', '--ry', '--gx', '--gy'].forEach(p => tilt.style.removeProperty(p)); tilt.classList.remove('is-hover'); };
    tilt.addEventListener('pointermove', move); tilt.addEventListener('pointerdown', move);
    tilt.addEventListener('pointerleave', leave); tilt.addEventListener('pointercancel', leave);
    tilt.addEventListener('pointerup', e => { if (e.pointerType !== 'mouse') leave(); });
  }

  // The next member number, followed while the page is open (Ari, 2026-10-04): the server
  // keeps it for 30 s, so asking every 30 s while the tab is in view is enough. A number is
  // shown only while it was read in the last five minutes, the server's own cap: an outage
  // the page lives through goes back to the dots rather than keep a number nobody vouches for.
  const next = $('#next-no');
  if (next) {
    // A reading's age is the longer of two clocks (Codex, PR 116): performance.now() cannot be
    // moved back like the wall clock, and the wall clock keeps counting while a Mac sleeps, which
    // performance.now() may not. One ask at a time, given up after 10 s, and a smaller number
    // than the one shown is never taken.
    const NONE = '····', KEEP = 300000, now = () => [performance.now(), Date.now()];
    const age = t => { const [p, w] = now(); return Math.max(p - t[0], w - t[1]); };
    let freshAt = next.hasAttribute('data-none') || next.hasAttribute('data-kept') ? null : now(), busy = false;
    const shown = () => next.textContent === NONE ? 0 : parseInt(next.textContent, 10);
    const show = s => { if (s === next.textContent) return; next.textContent = s;
      if (s !== NONE) { next.classList.remove('tick'); void next.offsetWidth; next.classList.add('tick'); } };
    const expire = () => { if (freshAt === null || age(freshAt) >= KEEP) { freshAt = null; show(NONE); } };
    const ask = () => { if (document.hidden) return;
      expire();                                     // whether or not the last ask ever came back
      if (busy) return;
      busy = true;
      const stop = new AbortController(), giveUp = setTimeout(() => stop.abort(), 10000);
      fetch('/member/next', { signal: stop.signal }).then(r => {
        if (r.status === 503) { freshAt = null; show(NONE); return; }
        if (!r.ok) return;
        const fresh = /max-age/.test(r.headers.get('cache-control') || '');
        return r.json().then(d => {
          if (!Number.isInteger(d.next) || d.next < shown()) return;     // never back
          if (fresh) freshAt = now();                 // a kept number never renews the reading's age
          if (freshAt !== null) show(String(d.next).padStart(4, '0')); });
      }).catch(() => {}).finally(() => { clearTimeout(giveUp); busy = false; expire(); }); };
    setInterval(ask, 30000); document.addEventListener('visibilitychange', ask);
    if (freshAt === null) setTimeout(ask, 1500);   // drawn without a fresh number: ask soon
  }

  // scroll-linked: nav, intro words, card stack
  const nav = $('#nav'), cards = $$('#stack .card');
  let tick = false;
  const frame = () => { tick = false; const y = scrollY, vh = innerHeight;
    nav.classList.toggle('stuck', y > 24);
    words.forEach(w => w.classList.toggle('on', w.getBoundingClientRect().top < vh * .68));
    if (!calm && innerWidth > 820) cards.forEach((c, i) => { const nx = cards[i + 1]; if (!nx) return;
      const gap = nx.getBoundingClientRect().top - c.getBoundingClientRect().top;
      const t = Math.min(1, Math.max(0, 1 - gap / c.offsetHeight));
      c.style.transform = `scale(${1 - t * .05})`; c.style.setProperty('--shade', t * .45); }); };
  addEventListener('scroll', () => { if (!tick) { tick = true; requestAnimationFrame(frame); } }, { passive: true });
  frame();
})();
