/* 🏆 한국형 실시간 티어 메이커 — app.js (의존성 0) */
(function () {
  'use strict';

  const TIERS = ['S', 'A', 'B', 'C', 'D'];
  const TIER_GRADE = { S: 5, A: 4, B: 3, C: 2, D: 1 };
  const PLACEHOLDER_SLOT_RE = /^0+[1-9]$|^0+$/;

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  // ───────────────────────────── 다국어 (KR / EN) ─────────────────────────────

  const I18N = window.RANK_I18N || { ko: {}, en: {}, server: {} };
  const STR = { ko: I18N.ko || {}, en: I18N.en || {} };
  const SERVER_EN = I18N.server || {};
  const LANG_KEY = 'rank_lang';
  const LANG_PATH_EN = /^\/en(\/|$)/i;

  // 우선순위: 1) URL ?lang= 또는 /en 경로  2) localStorage  3) navigator.language (ko* → ko, 그 외 en)
  function detectLang() {
    try {
      const url = new URL(window.location.href);
      const q = (url.searchParams.get('lang') || '').trim().toLowerCase();
      if (q === 'en' || q === 'ko') return q;
      if (LANG_PATH_EN.test(url.pathname)) return 'en';
      const saved = (localStorage.getItem(LANG_KEY) || '').trim().toLowerCase();
      if (saved === 'en' || saved === 'ko') return saved;
    } catch (err) { /* ignore */ }
    const nav = String(navigator.language || navigator.userLanguage || '').toLowerCase();
    return nav.indexOf('ko') === 0 ? 'ko' : 'en';
  }

  function makeId() {
    if (window.crypto && typeof crypto.randomUUID === 'function') return 'v-' + crypto.randomUUID();
    let out = 'v-';
    const chars = 'abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789';
    const arr = new Uint8Array(20);
    crypto.getRandomValues(arr);
    arr.forEach((b) => { out += chars[b % chars.length]; });
    return out;
  }

  function getVoterId() {
    try {
      let id = localStorage.getItem('rank_voter_id');
      if (id && /^[A-Za-z0-9_-]{8,64}$/.test(id)) return id;
      id = makeId();
      localStorage.setItem('rank_voter_id', id);
      return id;
    } catch (e) {
      return makeId();
    }
  }

  const state = {
    lang: detectLang(),
    cfg: null,
    voterId: getVoterId(),
    topics: [],
    category: 'all',
    sort: 'popular',
    search: '',
    topic: null,
    detail: null,
    board: { pool: [], S: [], A: [], B: [], C: [], D: [] },
    submitted: false,
    dirty: false,
    selectedItemId: null,
    suppressClick: false,
    draggingId: null,
    comments: [],
    reportTarget: null,
    deleteTarget: null,
    create: { items: [], emoji: '🏆', turnstileToken: '' },
    turnstile: { comment: '', create: '' },
    toastTimer: null,
    adActivated: {},
  };

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, (c) => (
      { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
    ));
  }

  function t(key, vars) {
    const dict = STR[state.lang] || STR.ko;
    let s = Object.prototype.hasOwnProperty.call(dict, key) ? dict[key] : (STR.ko[key] || key);
    if (vars) {
      s = s.replace(/\{(\w+)\}/g, (m, k) => (vars[k] === undefined || vars[k] === null ? m : String(vars[k])));
    }
    return s;
  }

  function loc(n) {
    return Number(n || 0).toLocaleString(state.lang === 'en' ? 'en-US' : 'ko-KR');
  }

  function catLabel(key, fallback) {
    const k = 'cat.' + key;
    const dict = STR[state.lang] || STR.ko;
    return dict[k] || STR.ko[k] || fallback || key;
  }

  function enSource(src) {
    return String(src || '').replace(/네이버/g, 'Naver').replace(/유튜브/g, 'YouTube');
  }

  // API가 돌려주는 한국어 메시지를 영어 UI에서 영어로 보여 준다. (ko 모드에서는 원문 그대로)
  function srv(msg) {
    if (!msg || state.lang !== 'en') return msg;
    const text = String(msg);
    if (Object.prototype.hasOwnProperty.call(SERVER_EN, text)) return SERVER_EN[text];
    let out = text;
    out = out.replace(/^아직 등급을 정하지 않은 항목이 (\d+)개 있어요\. 모든 항목을 배치해 주세요\.$/, (m, n) => `You still have ${n} item${n === '1' ? '' : 's'} to place. Please place every item.`);
    out = out.replace(/^자동 검색을 쓸 수 없어요\((.+)\)\. 항목을 직접 입력해 주세요\.$/, (m, inner) => `Auto search is unavailable (${srv(inner)}). Please type items in yourself.`);
    out = out.replace(/^(.+?) 검색 일일 한도\((\d+)회\)를 다 썼어요$/, (m, src, limit) => `The daily ${enSource(src)} search limit (${limit} calls) has been reached`);
    out = out.replace(/^(.+?) 검색 키가 설정되지 않았어요$/, (m, src) => `${enSource(src)} search API key is not configured`);
    out = out.replace(/^(.+?) 검색 호출에 실패했어요$/, (m, src) => `${enSource(src)} search request failed`);
    out = out.replace(/^(.+?) 검색 결과가 비어 있어요$/, (m, src) => `${enSource(src)} search returned no results`);
    return out;
  }

  function toast(message) {
    const el = $('#toast');
    if (!el) return;
    el.textContent = message;
    el.hidden = false;
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => { el.hidden = true; }, 2800);
  }

  async function api(path, options) {
    const opts = options || {};
    const headers = { 'X-Voter-Id': state.voterId };
    let body;
    if (opts.body !== undefined) {
      headers['Content-Type'] = 'application/json';
      body = JSON.stringify(opts.body);
    }
    let res;
    try {
      res = await fetch(path, { method: opts.method || 'GET', headers, body });
    } catch (err) {
      throw { status: 0, message: t('api.network'), data: null };
    }
    let data = null;
    try { data = await res.json(); } catch (err) { data = null; }
    if (!res.ok) {
      throw { status: res.status, message: srv((data && data.message) || '')
        || t('api.failed'), data };
    }
    return data;
  }

  function timeAgo(iso) {
    const ts = Date.parse(iso);
    if (!Number.isFinite(ts)) return '';
    const diff = Math.max(0, Date.now() - ts);
    const min = Math.floor(diff / 60000);
    if (min < 1) return t('time.justNow');
    if (min < 60) return t('time.minutesAgo', { n: min });
    const hr = Math.floor(min / 60);
    if (hr < 24) return t('time.hoursAgo', { n: hr });
    const day = Math.floor(hr / 24);
    if (day < 7) return t(day === 1 ? 'time.dayAgo' : 'time.daysAgo', { n: day });
    const d = new Date(ts);
    if (state.lang === 'en') {
      const months = ['Jan', 'Feb', 'Mar', 'Apr', 'May', 'Jun', 'Jul', 'Aug', 'Sep', 'Oct', 'Nov', 'Dec'];
      return `${months[d.getMonth()]} ${d.getDate()}, ${d.getFullYear()}`;
    }
    return `${d.getFullYear()}.${String(d.getMonth() + 1).padStart(2, '0')}.${String(d.getDate()).padStart(2, '0')}`;
  }

  // ───────────────────────────── 언어 적용 · 전환 ─────────────────────────────

  function setMetaContent(sel, value) {
    const el = document.querySelector(sel);
    if (el) el.setAttribute('content', value);
  }

  function currentCanonical() {
    return state.lang === 'en' ? 'https://rank.1yeol.com/en/' : 'https://rank.1yeol.com/';
  }

  function setDocTitle() {
    const onBoard = Boolean(state.detail && state.topic && $('#view-board') && !$('#view-board').hidden);
    document.title = onBoard ? `${state.topic.title}${t('doc.titleBoardSuffix')}` : t('doc.titleHome');
  }

  function applyStaticLang() {
    document.documentElement.lang = state.lang === 'en' ? 'en' : 'ko';
    setDocTitle();
    setMetaContent('meta[name="description"]', t('meta.desc'));
    setMetaContent('meta[name="keywords"]', t('meta.keywords'));
    setMetaContent('meta[property="og:locale"]', t('meta.ogLocale'));
    setMetaContent('meta[property="og:site_name"]', t('meta.siteName'));
    setMetaContent('meta[property="og:title"]', t('meta.ogTitle'));
    setMetaContent('meta[property="og:description"]', t('meta.ogDescription'));
    setMetaContent('meta[property="og:image:alt"]', t('meta.ogImageAlt'));
    setMetaContent('meta[property="og:url"]', currentCanonical());
    setMetaContent('meta[name="twitter:title"]', t('meta.ogTitle'));
    setMetaContent('meta[name="twitter:description"]', t('meta.twitterDesc'));
    const canonical = document.querySelector('link[rel="canonical"]');
    if (canonical) canonical.setAttribute('href', currentCanonical());
    const privacy = document.getElementById('footer-privacy');
    if (privacy) privacy.setAttribute('href', state.lang === 'en' ? '/en/privacy.html' : '/privacy.html');
    $$('[data-i18n-html]').forEach((el) => { el.innerHTML = t(el.getAttribute('data-i18n-html')); });
    $$('[data-i18n]').forEach((el) => { el.textContent = t(el.getAttribute('data-i18n')); });
    $$('[data-i18n-placeholder]').forEach((el) => { el.setAttribute('placeholder', t(el.getAttribute('data-i18n-placeholder'))); });
    $$('[data-i18n-aria-label]').forEach((el) => { el.setAttribute('aria-label', t(el.getAttribute('data-i18n-aria-label'))); });
    $$('[data-i18n-title]').forEach((el) => { el.setAttribute('title', t(el.getAttribute('data-i18n-title'))); });
    $$('.lang-btn').forEach((btn) => {
      const on = btn.getAttribute('data-lang') === state.lang;
      btn.classList.toggle('is-active', on);
      btn.setAttribute('aria-pressed', on ? 'true' : 'false');
    });
  }

  function applyLang() {
    applyStaticLang();
    if (state.detail && state.topic && $('#view-board') && !$('#view-board').hidden) {
      closeGradeBar();
      renderBoardHeader();
      renderBoard();
      renderComments();
      renderResults();
    } else if (state.topics && state.topics.length) {
      renderTopics();
    }
  }

  function setLang(next, opts) {
    if (next !== 'ko' && next !== 'en') return;
    const options = opts || {};
    state.lang = next;
    try { localStorage.setItem(LANG_KEY, next); } catch (err) { /* ignore */ }
    if (!options.skipUrl) {
      try {
        const url = new URL(window.location.href);
        const isEnPath = LANG_PATH_EN.test(url.pathname);
        if (next === 'en' && !isEnPath) url.pathname = '/en/';
        else if (next === 'ko' && isEnPath) url.pathname = '/';
        url.searchParams.delete('lang');
        window.history.replaceState({}, '', url.pathname + url.search + url.hash);
      } catch (err) { /* ignore */ }
    }
    applyLang();
  }

  function gradeLabel(grade) {
    return TIERS[5 - Number(grade)] || '';
  }

  // ───────────────────────────── 설정 · 광고 · Turnstile ─────────────────────────────

  function slotIdOf(slot) {
    if (!slot) return '';
    return typeof slot === 'string' ? slot : String(slot.id || '');
  }

  function cfgSlotEnabled(slotName) {
    const cfg = (state.cfg && state.cfg.adsense) || (window.RANK_CONFIG && window.RANK_CONFIG.adsense);
    if (!cfg || !cfg.enabled) return false;
    // /api/config는 슬롯 ID 문자열, index.html RANK_CONFIG는 {id, format, layout} 객체를 쓴다 — 둘 다 허용
    const id = slotIdOf(cfg.slots && cfg.slots[slotName]);
    if (!id) return false;
    return !PLACEHOLDER_SLOT_RE.test(id);
  }

  function activateAd(containerId) {
    if (state.adActivated[containerId]) return;
    const container = document.getElementById(containerId);
    if (!container) return;
    const ins = $('ins.adsbygoogle', container);
    const placeholder = $('.ad-placeholder', container);
    const slotName = containerId.replace('ad-', '');
    if (!cfgSlotEnabled(slotName) || !ins) {
      if (placeholder) placeholder.hidden = false;
      return;
    }
    if (placeholder) placeholder.hidden = true;
    state.adActivated[containerId] = true;
    try {
      (window.adsbygoogle = window.adsbygoogle || []).push({});
    } catch (err) { /* 광고 로더 미로드 시 무시 */ }
  }

  async function loadConfig() {
    try {
      const cfg = await api('/api/config');
      state.cfg = cfg;
      if (window.RANK_CONFIG) {
        window.RANK_CONFIG.adsense = cfg.adsense;
        window.RANK_CONFIG.turnstile = {
          enabled: Boolean(cfg.turnstileEnabled),
          siteKey: cfg.turnstileSiteKey || '',
          testMode: Boolean(cfg.turnstileTestMode),
        };
      }
    } catch (err) {
      state.cfg = {
        adsense: window.RANK_CONFIG ? window.RANK_CONFIG.adsense : { enabled: false },
        turnstileEnabled: false,
        turnstileSiteKey: '',
        turnstileTestMode: false,
      };
    }
    activateAd('ad-top');
    activateAd('ad-bottom');
    setupTurnstile();
  }

  function loadTurnstileScript() {
    return new Promise((resolve) => {
      if (window.turnstile) return resolve(true);
      const existing = document.querySelector('script[data-rank-turnstile]');
      if (existing) {
        existing.addEventListener('load', () => resolve(Boolean(window.turnstile)));
        existing.addEventListener('error', () => resolve(false));
        return;
      }
      const s = document.createElement('script');
      s.src = 'https://challenges.cloudflare.com/turnstile/v0/api.js?render=explicit';
      s.async = true;
      s.defer = true;
      s.setAttribute('data-rank-turnstile', '1');
      s.onload = () => resolve(Boolean(window.turnstile));
      s.onerror = () => resolve(false);
      document.head.appendChild(s);
    });
  }

  function turnstileCfg() {
    const c = state.cfg || {};
    return { enabled: Boolean(c.turnstileEnabled), siteKey: c.turnstileSiteKey || '', testMode: Boolean(c.turnstileTestMode) };
  }

  function setupTurnstile() {
    const tc = turnstileCfg();
    if (!tc.enabled) return;
    if (tc.testMode) {
      // 로컬 테스트 모드: 버튼 한 번으로 테스트 토큰을 발급한다.
      ['comment', 'create'].forEach((name) => {
        const box = document.getElementById(`${name}-turnstile`);
        if (!box) return;
        box.innerHTML = '<button type="button" class="btn btn-ghost btn-sm ts-test-btn" data-ts="' + name + '">' + esc(t('turnstile.testDone')) + '</button>';
        box.querySelector('button').addEventListener('click', (ev) => {
          state.turnstile[name] = 'local-test-pass';
          ev.currentTarget.textContent = t('turnstile.testVerified');
          ev.currentTarget.disabled = true;
        });
      });
      return;
    }
    if (!tc.siteKey) return;
    loadTurnstileScript().then((ok) => {
      if (!ok || !window.turnstile) return;
      try {
        window.turnstile.render('#comment-turnstile', {
          sitekey: tc.siteKey,
          callback: (token) => { state.turnstile.comment = token; },
          'expired-callback': () => { state.turnstile.comment = ''; },
        });
        window.turnstile.render('#create-turnstile', {
          sitekey: tc.siteKey,
          callback: (token) => { state.turnstile.create = token; },
          'expired-callback': () => { state.turnstile.create = ''; },
        });
      } catch (err) { /* 렌더 실패 시 서버 검증에 맡긴다 */ }
    });
  }

  // ───────────────────────────── 홈: 주제 목록 ─────────────────────────────

  function showHome() {
    state.topic = null;
    state.detail = null;
    $('#view-board').hidden = true;
    $('#view-home').hidden = false;
    setDocTitle();
    window.scrollTo({ top: 0, behavior: 'auto' });
  }

  async function loadTopics() {
    const grid = $('#topic-grid');
    const params = new URLSearchParams();
    params.set('category', state.category);
    params.set('sort', state.sort);
    if (state.search) params.set('q', state.search);
    try {
      const data = await api(`/api/topics?${params.toString()}`);
      state.topics = data.topics || [];
      renderTopics();
    } catch (err) {
      grid.innerHTML = `<div class="empty-state"><p>${esc(t('home.loadError'))}</p></div>`;
    }
  }

  function renderTopics() {
    const grid = $('#topic-grid');
    const topics = state.topics;
    let subs = 0;
    let comments = 0;
    topics.forEach((tp) => { subs += tp.submissionCount || 0; comments += tp.commentCount || 0; });
    $('#topic-summary').textContent = topics.length
      ? t('home.summary', { topics: topics.length, subs: loc(subs), comments: loc(comments) })
      : t('home.summaryEmpty');
    $('#topic-empty').hidden = topics.length > 0;
    if (!topics.length) { grid.innerHTML = ''; return; }

    grid.innerHTML = topics.map((tp) => {
      const preview = (tp.previewItems || []).slice(0, 3).map((name) => `<span>${esc(name)}</span>`).join('');
      const moreCount = Math.max(0, (tp.itemCount || 0) - 3);
      const more = moreCount > 0 ? `<span class="more">+${moreCount}</span>` : '';
      return `
        <article class="topic-card" data-id="${tp.id}">
          <div class="topic-card-top">
            <div class="topic-emoji" aria-hidden="true">${esc(tp.emoji)}</div>
            <div class="topic-badges">
              <span class="cat-badge ${esc(tp.category)}">${esc(catLabel(tp.category, tp.categoryLabel))}</span>
              ${tp.isPinned ? `<span class="pin-badge">${t('badge.featuredPinned')}</span>` : ''}
              ${tp.isSeed ? '' : `<span class="cat-badge etc">${t('badge.newTopic')}</span>`}
            </div>
          </div>
          <div class="topic-card-body">
            <h3 class="topic-title">${esc(tp.title)}</h3>
            <p class="topic-desc">${esc(tp.description || t('topic.defaultDesc'))}</p>
            <div class="topic-preview">${preview}${more}</div>
            <div class="topic-foot">
              <span>${t('card.participants', { n: loc(tp.submissionCount) })}</span>
              <span>${t('card.comments', { n: loc(tp.commentCount) })}</span>
              <span>${t('card.items', { n: Number(tp.itemCount) })}</span>
              <span class="lock-hint">${t('card.lockedHint')}</span>
            </div>
          </div>
          <button type="button" class="topic-card-btn" data-open-topic="${tp.id}">${t('card.rate')}</button>
        </article>`;
    }).join('');
  }

  // ───────────────────────────── 티어표 화면 ─────────────────────────────

  function setUrlTopic(key) {
    const url = new URL(window.location.href);
    url.searchParams.delete('t');
    if (key) url.searchParams.set('t', key);
    window.history.pushState({}, '', url.toString());
  }

  async function openTopic(key, opts) {
    const options = opts || {};
    try {
      const detail = await api(`/api/topics/${encodeURIComponent(key)}`);
      state.detail = detail;
      state.topic = detail.topic;
      state.submitted = Boolean(detail.stats && detail.stats.mySubmitted);
      state.dirty = false;
      state.selectedItemId = null;
      state.comments = detail.comments || [];
      state.board = { pool: [], S: [], A: [], B: [], C: [], D: [] };

      if (state.submitted) {
        detail.items.forEach((it) => {
          const tier = it.myTier || (it.myGrade ? gradeLabel(it.myGrade) : null);
          if (tier && state.board[tier]) state.board[tier].push(it.id);
          else state.board.pool.push(it.id);
        });
      } else {
        detail.items.forEach((it) => { state.board.pool.push(it.id); });
      }

      $('#view-home').hidden = true;
      $('#view-board').hidden = false;
      if (!options.keepUrl) setUrlTopic(detail.topic.id);
      document.title = `${detail.topic.title}${t('doc.titleBoardSuffix')}`;
      window.scrollTo({ top: 0, behavior: 'auto' });

      renderBoardHeader();
      renderBoard();
      renderComments();
      renderResults();
      closeGradeBar();
      activateAd('ad-mid');
    } catch (err) {
      toast(err.message || t('topic.notFound'));
      if (options.fromUrl) { showHome(); }
    }
  }

  function boardCountText(subs, comments) {
    return t('board.count', { subs: loc(subs), comments: loc(comments) });
  }

  function renderBoardHeader() {
    const d = state.detail;
    const tp = d.topic;
    $('#board-emoji').textContent = tp.emoji || '🏆';
    $('#board-category').textContent = catLabel(tp.category, tp.categoryLabel);
    $('#board-category').className = `cat-badge ${tp.category}`;
    $('#board-pin').hidden = !tp.isPinned;
    $('#board-count').textContent = boardCountText(tp.submissionCount, tp.commentCount);
    $('#board-title').textContent = tp.title;
    $('#crumb-title').textContent = tp.title;
    $('#board-desc').textContent = tp.description || t('topic.defaultDesc');
  }

  function itemById(id) {
    return (state.detail && state.detail.items || []).find((it) => it.id === id) || null;
  }

  function totalItemCount() {
    return (state.detail && state.detail.items || []).length;
  }

  function placedCount() {
    return TIERS.reduce((n, tier) => n + state.board[tier].length, 0);
  }

  function makeItemCard(item, tier) {
    const card = document.createElement('div');
    card.className = 'item-card';
    card.draggable = true;
    card.tabIndex = 0;
    card.dataset.itemId = String(item.id);
    card.dataset.tier = tier;
    card.setAttribute('role', 'button');
    card.setAttribute('aria-label', t('card.ariaSelect', { name: item.name }));
    card.title = t('card.tooltip');

    if (item.imageUrl) {
      const img = document.createElement('img');
      img.className = 'item-thumb';
      img.src = item.imageUrl;
      img.alt = '';
      img.loading = 'lazy';
      img.onerror = () => {
        const fb = document.createElement('span');
        fb.className = 'item-initial';
        fb.textContent = (item.name || '?').slice(0, 1);
        img.replaceWith(fb);
      };
      card.appendChild(img);
    } else {
      const initial = document.createElement('span');
      initial.className = 'item-initial';
      initial.textContent = (item.name || '?').slice(0, 1);
      card.appendChild(initial);
    }

    const text = document.createElement('span');
    text.className = 'item-text';
    const name = document.createElement('span');
    name.className = 'item-name';
    name.textContent = item.name;
    text.appendChild(name);
    if (item.hint) {
      const hint = document.createElement('span');
      hint.className = 'item-hint';
      hint.textContent = item.hint;
      text.appendChild(hint);
    }
    card.appendChild(text);

    card.addEventListener('click', (ev) => {
      ev.stopPropagation();
      if (state.suppressClick) { state.suppressClick = false; return; }
      selectItem(item.id);
    });
    card.addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter' || ev.key === ' ') {
        ev.preventDefault();
        selectItem(item.id);
      }
    });
    card.addEventListener('dragstart', (ev) => {
      state.draggingId = item.id;
      try {
        ev.dataTransfer.setData('text/plain', String(item.id));
        ev.dataTransfer.effectAllowed = 'move';
      } catch (err) { /* ignore */ }
      card.classList.add('dragging');
      closeGradeBar();
    });
    card.addEventListener('dragend', () => {
      card.classList.remove('dragging');
      state.draggingId = null;
      $$('.tier-row.drag-over-row').forEach((r) => r.classList.remove('drag-over-row'));
      $$('.tier-items.drag-over').forEach((r) => r.classList.remove('drag-over'));
    });
    return card;
  }

  function renderBoard() {
    const containers = {
      pool: $('#pool-items'), S: $('#tier-items-S'), A: $('#tier-items-A'),
      B: $('#tier-items-B'), C: $('#tier-items-C'), D: $('#tier-items-D'),
    };
    Object.keys(containers).forEach((tier) => {
      const box = containers[tier];
      box.innerHTML = '';
      state.board[tier].forEach((id) => {
        const item = itemById(id);
        if (item) box.appendChild(makeItemCard(item, tier));
      });
      if (!state.board[tier].length) {
        const hint = document.createElement('span');
        hint.className = 'tier-empty-hint';
        hint.textContent = tier === 'pool'
          ? t('board.poolDone')
          : t('board.dropHere');
        box.appendChild(hint);
      }
    });
    updateSubmitState();
  }

  function updateSubmitState() {
    const total = totalItemCount();
    const placed = placedCount();
    $('#board-progress').textContent = t('board.progress', { placed, total });
    const btn = $('#btn-submit');
    const ready = total > 0 && placed === total;
    btn.disabled = !ready;
    if (!ready) {
      btn.textContent = t('board.submitBtn');
      $('#submit-label').textContent = total
        ? t('submit.remaining', { n: total - placed })
        : t('submit.noItems');
      $('#submit-sub').textContent = t('submit.subNotReady');
    } else if (state.submitted && state.dirty) {
      btn.textContent = t('submit.btnDirty');
      $('#submit-label').textContent = t('submit.labelDirty');
      $('#submit-sub').textContent = t('submit.subDirty');
    } else if (state.submitted) {
      btn.textContent = t('submit.btnDone');
      $('#submit-label').textContent = t('submit.labelDone');
      $('#submit-sub').textContent = t('submit.subDone');
    } else {
      btn.textContent = t('board.submitBtn');
      $('#submit-label').textContent = t('submit.labelReady');
      $('#submit-sub').textContent = t('submit.subReady');
    }
  }

  function selectItem(id) {
    state.selectedItemId = id;
    $$('.item-card').forEach((c) => c.classList.toggle('is-selected', Number(c.dataset.itemId) === id));
    const item = itemById(id);
    if (!item) return;
    const tier = TIERS.find((t) => state.board[t].includes(id)) || 'pool';
    const bar = $('#grade-bar');
    $('#grade-bar-name').textContent = item.name;
    $('#grade-unplace').hidden = tier === 'pool';
    bar.hidden = false;
  }

  function closeGradeBar() {
    state.selectedItemId = null;
    const bar = $('#grade-bar');
    if (bar) bar.hidden = true;
    $$('.item-card.is-selected').forEach((c) => c.classList.remove('is-selected'));
  }

  function assignTier(itemId, tier) {
    if (!state.board[tier]) return;
    TIERS.concat(['pool']).forEach((t) => {
      const idx = state.board[t].indexOf(itemId);
      if (idx >= 0) state.board[t].splice(idx, 1);
    });
    state.board[tier].push(itemId);
    if (state.submitted) state.dirty = true;
    renderBoard();
    closeGradeBar();
  }

  async function submitTier() {
    if (!state.detail) return;
    const total = totalItemCount();
    if (placedCount() !== total || total === 0) {
      toast(t('submit.notPlaced'));
      return;
    }
    const grades = [];
    TIERS.forEach((tier) => {
      state.board[tier].forEach((id) => grades.push({ itemId: id, grade: tier }));
    });
    const btn = $('#btn-submit');
    btn.disabled = true;
    try {
      const data = await api(`/api/topics/${state.detail.topic.id}/submit`, {
        method: 'POST',
        body: { grades, voterId: state.voterId },
      });
      state.detail = data;
      state.topic = data.topic;
      state.submitted = true;
      state.dirty = false;
      state.comments = data.comments || state.comments;
      if (data.topic) {
        const idx = state.topics.findIndex((t) => t.id === data.topic.id);
        if (idx >= 0) state.topics[idx] = { ...state.topics[idx], ...data.topic };
      }
      renderBoardHeader();
      renderComments();
      renderResults();
      updateSubmitState();
      toast(srv(data.message) || t('submit.ok'));
      const section = $('#results-section');
      if (section && !section.hidden) {
        setTimeout(() => section.scrollIntoView({ behavior: 'smooth', block: 'start' }), 60);
      }
    } catch (err) {
      toast(err.message || t('submit.fail'));
      updateSubmitState();
    }
  }

  function renderResults() {
    const d = state.detail;
    if (!d) return;
    const locked = $('#results-locked');
    const section = $('#results-section');
    const stats = d.stats || {};
    if (!stats.mySubmitted) {
      locked.hidden = false;
      section.hidden = true;
      return;
    }
    locked.hidden = true;
    section.hidden = false;

    const avgGrade = stats.avgGrade;
    const avgTier = stats.avgTier;
    const myGrade = stats.myAvgGrade;
    const myTier = stats.myAvgTier;
    const delta = (avgGrade !== null && avgGrade !== undefined && myGrade !== null && myGrade !== undefined)
      ? Math.round((myGrade - avgGrade) * 10) / 10 : null;
    const deltaChip = delta === null ? ''
      : `<div class="sum-chip delta">${t('results.deltaChip', { delta: `${delta > 0 ? '+' : ''}${delta}` })}</div>`;
    $('#results-summary').innerHTML = `
      <div class="sum-chip all">${t('results.avg')} <b>${esc(avgTier || '?')} (${avgGrade === null || avgGrade === undefined ? '-' : esc(avgGrade)})</b></div>
      <div class="sum-chip mine">${t('results.mine')} <b>${esc(myTier || '?')} (${myGrade === null || myGrade === undefined ? '-' : esc(myGrade)})</b></div>
      <div class="sum-chip delta">${t('results.participantsChip', { n: loc(stats.submissionCount || 0), votes: loc(stats.totalItemVotes || 0) })}</div>
      ${deltaChip}`;

    let higher = 0; let lower = 0; let same = 0;
    const groups = { S: [], A: [], B: [], C: [], D: [] };
    (d.items || []).forEach((it) => {
      if (it.avgTier && groups[it.avgTier]) groups[it.avgTier].push(it);
      if (it.myGrade !== null && it.myGrade !== undefined && it.avgGrade !== null && it.avgGrade !== undefined) {
        const diff = it.myGrade - it.avgGrade;
        if (diff > 0.049) higher += 1;
        else if (diff < -0.049) lower += 1;
        else same += 1;
      }
    });
    TIERS.forEach((tier) => {
      groups[tier].sort((a, b) => (b.avgGrade || 0) - (a.avgGrade || 0));
    });

    $('#avg-board').innerHTML = TIERS.map((tier) => {
      const cards = groups[tier].map((it) => {
        let diffHtml = '';
        if (it.myGrade !== null && it.myGrade !== undefined) {
          const diff = it.myGrade - it.avgGrade;
          if (diff > 0.049) diffHtml = `<span class="diff-up">▲ +${Math.round(diff * 10) / 10}</span>`;
          else if (diff < -0.049) diffHtml = `<span class="diff-down">▼ ${Math.round(diff * 10) / 10}</span>`;
          else diffHtml = `<span class="diff-same">${t('results.same')}</span>`;
        }
        return `
          <div class="avg-card" data-item-id="${it.id}" data-avg-tier="${tier}">
            <div class="avg-card-top">
              <span class="avg-name">${esc(it.name)}</span>
              <span class="avg-score">${it.avgGrade !== null && it.avgGrade !== undefined ? esc(it.avgGrade) : '-'}</span>
            </div>
            <div class="avg-my">${t('results.myPick')} <span class="my-tag ${esc(it.myTier || '')}">${esc(it.myTier || '-')}</span> ${diffHtml}</div>
          </div>`;
      }).join('');
      return `
        <div class="avg-row t-${tier.toLowerCase()}" data-tier="${tier}">
          <div class="avg-label">${tier}</div>
          <div class="avg-items">${cards || `<span class="tier-empty-hint">${t('results.emptyTier')}</span>`}</div>
        </div>`;
    }).join('');
    $('#compare-note').textContent = t('results.compareNote', { higher, lower, same });
  }

  // ───────────────────────────── 티어표 PNG 저장 ─────────────────────────────

  function roundRectPath(ctx, x, y, w, h, radii) {
    const r = Array.isArray(radii) ? radii : [radii, radii, radii, radii];
    const [tl, tr, br, bl] = r;
    ctx.beginPath();
    ctx.moveTo(x + tl, y);
    ctx.lineTo(x + w - tr, y);
    ctx.quadraticCurveTo(x + w, y, x + w, y + tr);
    ctx.lineTo(x + w, y + h - br);
    ctx.quadraticCurveTo(x + w, y + h, x + w - br, y + h);
    ctx.lineTo(x + bl, y + h);
    ctx.quadraticCurveTo(x, y + h, x, y + h - bl);
    ctx.lineTo(x, y + tl);
    ctx.quadraticCurveTo(x, y, x + tl, y);
    ctx.closePath();
  }

  function fitText(ctx, text, maxWidth) {
    let s = String(text || '');
    if (ctx.measureText(s).width <= maxWidth) return s;
    while (s.length > 1 && ctx.measureText(s + '…').width > maxWidth) s = s.slice(0, -1);
    return s + '…';
  }

  function buildTierCanvas() {
    const d = state.detail;
    const tp = d.topic;
    const FONT = '"Noto Sans KR", "Noto Sans CJK KR", "Apple SD Gothic Neo", "Malgun Gothic", sans-serif';
    const W = 1080;
    const M = 44;
    const LABEL_W = 128;
    const CHIP_H = 52;
    const CHIP_FONT = `bold 25px ${FONT}`;
    const CHIP_PAD = 18;
    const CHIP_GAP = 10;
    const INNER_PAD_X = 16;
    const INNER_PAD_Y = 14;

    const measure = document.createElement('canvas').getContext('2d');
    measure.font = CHIP_FONT;
    const innerWidth = W - M * 2 - LABEL_W - INNER_PAD_X * 2;

    const rows = TIERS.map((tier) => {
      const chips = [];
      state.board[tier].forEach((id) => {
        const item = itemById(id);
        if (!item) return;
        let label = item.name;
        const maxChip = Math.min(300, innerWidth);
        while (label.length > 1 && measure.measureText(label).width + CHIP_PAD * 2 > maxChip) label = label.slice(0, -1);
        const w = Math.min(maxChip, measure.measureText(label).width + CHIP_PAD * 2);
        chips.push({ label, w });
      });
      // 줄바꿈 배치
      const lines = [];
      let cur = []; let curW = 0;
      chips.forEach((chip) => {
        const next = cur.length ? curW + CHIP_GAP + chip.w : chip.w;
        if (cur.length && next > innerWidth) { lines.push(cur); cur = [chip]; curW = chip.w; }
        else { cur.push(chip); curW = next; }
      });
      if (cur.length) lines.push(cur);
      const lineCount = Math.max(1, lines.length);
      const rowH = Math.max(92, INNER_PAD_Y * 2 + lineCount * CHIP_H + (lineCount - 1) * CHIP_GAP);
      return { tier, lines, rowH };
    });

    const HEADER_H = 192;
    const FOOTER_H = 96;
    const ROW_GAP = 14;
    const rowsTotal = rows.reduce((s, r) => s + r.rowH, 0) + ROW_GAP * (rows.length - 1);
    const H = HEADER_H + rowsTotal + FOOTER_H + 28;

    const canvas = document.createElement('canvas');
    canvas.width = W;
    canvas.height = H;
    const ctx = canvas.getContext('2d');

    // 배경
    ctx.fillStyle = '#FFF7E8';
    ctx.fillRect(0, 0, W, H);
    ctx.fillStyle = '#EADFC9';
    for (let y = 20; y < H; y += 30) {
      for (let x = 20; x < W; x += 30) {
        ctx.beginPath();
        ctx.arc(x, y, 1.4, 0, Math.PI * 2);
        ctx.fill();
      }
    }

    // 헤더
    ctx.fillStyle = '#1B1A17';
    ctx.font = `900 22px ${FONT}`;
    ctx.fillText(t('png.header'), M, 58);
    ctx.fillStyle = '#FFD84D';
    roundRectPath(ctx, M + 268, 39, 132, 28, 14);
    ctx.fill();
    ctx.fillStyle = '#1B1A17';
    ctx.font = `800 17px ${FONT}`;
    ctx.fillText(t('png.brand'), M + 284, 59);

    // 제목
    let titleFont = 52;
    ctx.font = `900 ${titleFont}px ${FONT}`;
    while (titleFont > 32 && ctx.measureText(tp.title).width > W - M * 2) {
      titleFont -= 2;
      ctx.font = `900 ${titleFont}px ${FONT}`;
    }
    const titleText = fitText(ctx, tp.title, W - M * 2);
    ctx.fillStyle = '#FFD84D';
    const tw = ctx.measureText(titleText).width;
    roundRectPath(ctx, M - 6, 92, tw + 20, 18, 6);
    ctx.fill();
    ctx.fillStyle = '#1B1A17';
    ctx.fillText(titleText, M, 142);

    // 서브 정보
    const stats = state.detail.stats || {};
    let sub = t('png.subMine', { n: totalItemCount() });
    if (stats.mySubmitted) {
      sub = t('png.subStats', {
        n: totalItemCount(),
        myTier: stats.myAvgTier || '-',
        myGrade: stats.myAvgGrade ?? '-',
        avgTier: stats.avgTier || '-',
        avgGrade: stats.avgGrade ?? '-',
        subs: stats.submissionCount || 0,
      });
    }
    ctx.font = `600 21px ${FONT}`;
    ctx.fillStyle = '#6D6457';
    ctx.fillText(fitText(ctx, sub, W - M * 2), M, 176);

    const colors = { S: '#FF5A5F', A: '#FF9F43', B: '#FFD84D', C: '#3EC27A', D: '#5B8DEF' };
    let y = HEADER_H;
    rows.forEach((row) => {
      // 행 배경
      ctx.fillStyle = '#FFFDF8';
      roundRectPath(ctx, M, y, W - M * 2, row.rowH, 18);
      ctx.fill();
      ctx.lineWidth = 3;
      ctx.strokeStyle = '#1B1A17';
      ctx.stroke();
      // 라벨
      ctx.fillStyle = colors[row.tier];
      roundRectPath(ctx, M, y, LABEL_W, row.rowH, [18, 0, 0, 18]);
      ctx.fill();
      ctx.lineWidth = 3;
      ctx.strokeStyle = '#1B1A17';
      ctx.stroke();
      ctx.fillStyle = row.tier === 'B' ? '#1B1A17' : '#FFFFFF';
      ctx.font = `900 58px ${FONT}`;
      ctx.textAlign = 'center';
      ctx.textBaseline = 'middle';
      ctx.fillText(row.tier, M + LABEL_W / 2, y + row.rowH / 2 + 3);
      ctx.textAlign = 'left';
      ctx.textBaseline = 'alphabetic';

      // 칩
      ctx.font = CHIP_FONT;
      if (!row.lines.length || !row.lines[0].length) {
        ctx.fillStyle = '#B3A78F';
        ctx.font = `600 20px ${FONT}`;
        ctx.fillText(t('png.empty'), M + LABEL_W + INNER_PAD_X, y + row.rowH / 2 + 7);
      } else {
        row.lines.forEach((line, li) => {
          let cx = M + LABEL_W + INNER_PAD_X;
          const cy = y + INNER_PAD_Y + li * (CHIP_H + CHIP_GAP);
          line.forEach((chip) => {
            ctx.fillStyle = '#FFFFFF';
            roundRectPath(ctx, cx, cy, chip.w, CHIP_H, 14);
            ctx.fill();
            ctx.lineWidth = 2.5;
            ctx.strokeStyle = '#1B1A17';
            ctx.stroke();
            ctx.fillStyle = '#1B1A17';
            ctx.font = CHIP_FONT;
            ctx.textAlign = 'center';
            ctx.textBaseline = 'middle';
            ctx.fillText(chip.label, cx + chip.w / 2, cy + CHIP_H / 2 + 2);
            ctx.textAlign = 'left';
            ctx.textBaseline = 'alphabetic';
            cx += chip.w + CHIP_GAP;
          });
        });
      }
      y += row.rowH + ROW_GAP;
    });

    // 푸터 + 워터마크
    const fy = H - FOOTER_H + 12;
    ctx.strokeStyle = '#1B1A17';
    ctx.lineWidth = 2;
    ctx.beginPath();
    ctx.setLineDash([8, 8]);
    ctx.moveTo(M, fy);
    ctx.lineTo(W - M, fy);
    ctx.stroke();
    ctx.setLineDash([]);
    ctx.fillStyle = '#1B1A17';
    ctx.font = `800 24px ${FONT}`;
    ctx.fillText(t('png.cta'), M, fy + 52);
    ctx.font = `700 20px ${FONT}`;
    ctx.fillStyle = '#6D6457';
    ctx.fillText(t('png.ctaSub'), M, fy + 82);

    ctx.font = `900 27px ${FONT}`;
    const wm = 'rank.1yeol.com';
    const wmW = ctx.measureText(wm).width;
    ctx.fillStyle = '#FFD84D';
    roundRectPath(ctx, W - M - wmW - 24, fy + 26, wmW + 24, 44, 12);
    ctx.fill();
    ctx.lineWidth = 2.5;
    ctx.strokeStyle = '#1B1A17';
    ctx.stroke();
    ctx.fillStyle = '#1B1A17';
    ctx.fillText(wm, W - M - wmW - 12, fy + 58);

    return canvas;
  }

  function saveTierPng() {
    if (!state.detail) return;
    const total = totalItemCount();
    if (placedCount() !== total || total === 0) {
      toast(t('png.needAll'));
      return;
    }
    let canvas;
    try {
      canvas = buildTierCanvas();
    } catch (err) {
      toast(t('png.buildFail'));
      return;
    }
    const filename = `tier-${state.detail.topic.slug || state.detail.topic.id}.png`;
    const download = (blob) => {
      if (!blob) { toast(t('png.unsupported')); return; }
      const url = URL.createObjectURL(blob);
      const a = document.createElement('a');
      a.href = url;
      a.download = filename;
      document.body.appendChild(a);
      a.click();
      a.remove();
      setTimeout(() => URL.revokeObjectURL(url), 4000);
      toast(t('png.saved'));
    };
    if (canvas.toBlob) {
      canvas.toBlob((blob) => download(blob), 'image/png');
    } else {
      try {
        const dataUrl = canvas.toDataURL('image/png');
        const bin = atob(dataUrl.split(',')[1]);
        const bytes = new Uint8Array(bin.length);
        for (let i = 0; i < bin.length; i += 1) bytes[i] = bin.charCodeAt(i);
        download(new Blob([bytes], { type: 'image/png' }));
      } catch (err) { toast(t('png.fail')); }
    }
  }

  // ───────────────────────────── 공유 ─────────────────────────────

  function topicShareUrl() {
    if (!state.detail) return window.location.href;
    return `${window.location.origin}/t/${state.detail.topic.id}`;
  }

  async function copyLink() {
    const url = topicShareUrl();
    let ok = false;
    try {
      if (navigator.clipboard && navigator.clipboard.writeText) {
        await navigator.clipboard.writeText(url);
        ok = true;
      }
    } catch (err) { ok = false; }
    if (!ok) {
      try {
        const ta = document.createElement('textarea');
        ta.value = url;
        ta.style.position = 'fixed';
        ta.style.left = '-9999px';
        document.body.appendChild(ta);
        ta.select();
        ok = document.execCommand('copy');
        ta.remove();
      } catch (err) { ok = false; }
    }
    toast(ok ? t('share.copied') : t('share.link', { url }));
    return ok;
  }

  async function shareTopic() {
    const url = topicShareUrl();
    const title = state.detail ? `${state.detail.topic.title}${t('doc.shareTitleSuffix')}` : t('share.titleDefault');
    if (navigator.share) {
      try {
        await navigator.share({ title, text: t('share.text'), url });
        return;
      } catch (err) {
        if (err && err.name === 'AbortError') return;
      }
    }
    await copyLink();
  }

  // ───────────────────────────── 댓글 ─────────────────────────────

  function nickOf(c) {
    const nick = (c && c.authorNick) || '';
    if (!nick || nick === '익명') return t('comments.anon');
    return nick;
  }

  function renderComments() {
    const list = $('#comment-list');
    const comments = state.comments || [];
    $('#comment-count').textContent = String(comments.length);
    $('#comments-empty').hidden = comments.length > 0;
    list.innerHTML = comments.map((c) => {
      const initial = nickOf(c).slice(0, 1) || t('comments.anonInitial');
      return `
        <div class="comment" data-id="${c.id}">
          <div class="comment-avatar" aria-hidden="true">${esc(initial)}</div>
          <div class="comment-main">
            <div class="comment-top">
              <span class="comment-nick">${esc(nickOf(c))}</span>
              <span class="comment-time" title="${esc(c.createdAt)}">${esc(timeAgo(c.createdAt))}</span>
            </div>
            <p class="comment-body">${esc(c.body)}</p>
            <div class="comment-actions">
              <button type="button" class="comment-action" data-action="report" data-id="${c.id}">${t('comments.reportBtn')}</button>
              <button type="button" class="comment-action" data-action="delete" data-id="${c.id}">${t('comments.deleteBtn')}</button>
            </div>
          </div>
        </div>`;
    }).join('');
  }

  async function submitComment(ev) {
    ev.preventDefault();
    if (!state.detail) return;
    const errorEl = $('#c-error');
    errorEl.hidden = true;
    const body = $('#c-body').value.trim();
    const nickname = $('#c-nick').value.trim();
    const password = $('#c-password').value.trim();
    if (body.length < 2 || body.length > 150) {
      errorEl.textContent = t('comment.errLen');
      errorEl.hidden = false;
      return;
    }
    if (!/^\d{4}$/.test(password)) {
      errorEl.textContent = t('comment.errPw');
      errorEl.hidden = false;
      return;
    }
    const tc = turnstileCfg();
    if (tc.enabled && !state.turnstile.comment) {
      errorEl.textContent = t('turnstile.required');
      errorEl.hidden = false;
      return;
    }
    const btn = $('#c-submit');
    btn.disabled = true;
    try {
      const data = await api(`/api/topics/${state.detail.topic.id}/comments`, {
        method: 'POST',
        body: {
          body, nickname, password,
          website: $('#c-website').value,
          turnstileToken: state.turnstile.comment || '',
          voterId: state.voterId,
        },
      });
      state.comments = [data.comment].concat(state.comments || []);
      state.detail.stats.commentCount = Number(state.detail.stats.commentCount || 0) + 1;
      state.detail.topic.commentCount = state.detail.stats.commentCount;
      $('#comment-count').textContent = String(state.comments.length);
      $('#board-count').textContent = boardCountText(state.detail.topic.submissionCount, state.detail.stats.commentCount);
      $('#c-body').value = '';
      $('#c-password').value = '';
      if (tc.enabled) {
        if (tc.testMode) {
          state.turnstile.comment = 'local-test-pass';
        } else if (window.turnstile) {
          state.turnstile.comment = '';
          try { window.turnstile.reset('#comment-turnstile'); } catch (err) { /* ignore */ }
        }
      }
      renderComments();
      toast(t('comment.created'));
    } catch (err) {
      errorEl.textContent = err.message || t('comment.createFail');
      errorEl.hidden = false;
    } finally {
      btn.disabled = false;
    }
  }

  function openReportModal(commentId) {
    const c = (state.comments || []).find((x) => x.id === commentId);
    if (!c) return;
    state.reportTarget = commentId;
    $('#report-quote').textContent = `“${c.body.slice(0, 90)}${c.body.length > 90 ? '…' : ''}” — ${nickOf(c)}`;
    $('#report-reason').value = 'spam';
    $('#report-detail').value = '';
    $('#report-error').hidden = true;
    $('#report-modal').hidden = false;
  }

  async function submitReport() {
    if (!state.reportTarget) return;
    const errorEl = $('#report-error');
    errorEl.hidden = true;
    try {
      const data = await api(`/api/comments/${state.reportTarget}/report`, {
        method: 'POST',
        body: {
          reason: $('#report-reason').value,
          detail: $('#report-detail').value.trim(),
          voterId: state.voterId,
        },
      });
      $('#report-modal').hidden = true;
      state.reportTarget = null;
      toast(srv(data.message) || t('report.ok'));
    } catch (err) {
      errorEl.textContent = err.message || t('report.fail');
      errorEl.hidden = false;
    }
  }

  function openDeleteModal(commentId) {
    const c = (state.comments || []).find((x) => x.id === commentId);
    if (!c) return;
    state.deleteTarget = commentId;
    $('#delete-quote').textContent = `“${c.body.slice(0, 90)}${c.body.length > 90 ? '…' : ''}” — ${nickOf(c)}`;
    $('#delete-password').value = '';
    $('#delete-error').hidden = true;
    $('#delete-modal').hidden = false;
    setTimeout(() => $('#delete-password').focus(), 30);
  }

  async function submitDelete() {
    if (!state.deleteTarget) return;
    const errorEl = $('#delete-error');
    errorEl.hidden = true;
    const password = $('#delete-password').value.trim();
    if (!/^\d{4}$/.test(password)) {
      errorEl.textContent = t('delete.errPw');
      errorEl.hidden = false;
      return;
    }
    try {
      const data = await api(`/api/comments/${state.deleteTarget}/delete`, {
        method: 'POST',
        body: { password },
      });
      const cid = state.deleteTarget;
      state.comments = (state.comments || []).filter((c) => c.id !== cid);
      if (state.detail && state.detail.stats) {
        state.detail.stats.commentCount = Math.max(0, Number(state.detail.stats.commentCount || 1) - 1);
        state.detail.topic.commentCount = state.detail.stats.commentCount;
        $('#board-count').textContent = boardCountText(state.detail.topic.submissionCount, state.detail.stats.commentCount);
      }
      $('#delete-modal').hidden = true;
      state.deleteTarget = null;
      renderComments();
      toast(srv(data.message) || t('delete.ok'));
    } catch (err) {
      errorEl.textContent = err.message || t('delete.fail');
      errorEl.hidden = false;
    }
  }

  // ───────────────────────────── 새 주제 만들기 ─────────────────────────────

  function resetCreateForm() {
    state.create = { items: [], emoji: '🏆', turnstileToken: '' };
    $('#t-title').value = '';
    $('#t-desc').value = '';
    $('#t-category').value = 'etc';
    $('#t-emoji').value = '🏆';
    $$('#emoji-picker button').forEach((b) => b.classList.toggle('is-active', b.dataset.emoji === '🏆'));
    $('#search-q').value = '';
    $('#search-results').innerHTML = '';
    $('#search-notice').hidden = true;
    $('#manual-item').value = '';
    $('#t-error').hidden = true;
    $('#t-website').value = '';
    renderSelectedItems();
  }

  function openCreateModal() {
    resetCreateForm();
    $('#create-modal').hidden = false;
    setTimeout(() => $('#t-title').focus(), 40);
  }

  function renderSelectedItems() {
    const items = state.create.items;
    $('#selected-count').textContent = `${items.length}/16`;
    const box = $('#selected-items');
    box.innerHTML = items.map((it, idx) => `
      <span class="selected-chip" data-idx="${idx}">
        ${it.imageUrl ? `<img src="${esc(it.imageUrl)}" alt="">` : ''}
        <span>${esc(it.name)}</span>
        <button type="button" class="chip-remove" data-idx="${idx}" aria-label="${esc(t('create.removeAria', { name: it.name }))}">✕</button>
      </span>`).join('');
  }

  function addCreateItem(item) {
    const name = String(item.name || '').replace(/\s+/g, ' ').trim().slice(0, 24);
    if (name.length < 1) return false;
    if (state.create.items.some((x) => x.name === name)) return false;
    if (state.create.items.length >= 16) { toast(t('create.maxItems')); return false; }
    state.create.items.push({
      name,
      hint: String(item.hint || '').slice(0, 40),
      imageUrl: /^https?:\/\//i.test(item.imageUrl || '') ? item.imageUrl : '',
    });
    renderSelectedItems();
    return true;
  }

  async function searchItems() {
    const q = $('#search-q').value.trim();
    const notice = $('#search-notice');
    const results = $('#search-results');
    if (q.length < 1) { toast(t('search.enter')); $('#search-q').focus(); return; }
    notice.hidden = true;
    results.innerHTML = `<span class="tier-empty-hint">${esc(t('search.searching'))}</span>`;
    $('#search-btn').disabled = true;
    try {
      const source = $('#search-source').value;
      const data = await api(`/api/search-items?q=${encodeURIComponent(q)}&source=${encodeURIComponent(source)}`);
      const items = data.items || [];
      if (data.notice) {
        notice.textContent = srv(data.notice);
        notice.hidden = false;
      }
      if (!items.length) {
        results.innerHTML = `<span class="tier-empty-hint">${esc(t('search.noResults'))}</span>`;
        return;
      }
      results.innerHTML = '';
      items.forEach((it) => {
        const btn = document.createElement('button');
        btn.type = 'button';
        btn.className = 'search-pick';
        btn.dataset.name = it.name;
        if (it.imageUrl) {
          const img = document.createElement('img');
          img.src = it.imageUrl;
          img.alt = '';
          img.loading = 'lazy';
          btn.appendChild(img);
        }
        const span = document.createElement('span');
        span.textContent = it.name;
        btn.appendChild(span);
        if (it.hint) {
          const em = document.createElement('em');
          em.textContent = srv(it.hint);
          btn.appendChild(em);
        }
        if (state.create.items.some((x) => x.name === it.name)) btn.classList.add('is-picked');
        btn.addEventListener('click', () => {
          if (state.create.items.some((x) => x.name === it.name)) {
            toast(t('search.duplicate'));
            return;
          }
          if (addCreateItem(it)) {
            btn.classList.add('is-picked');
            toast(t('search.added', { name: it.name }));
          }
        });
        results.appendChild(btn);
      });
    } catch (err) {
      results.innerHTML = '';
      notice.textContent = err.message || t('search.fail');
      notice.hidden = false;
    } finally {
      $('#search-btn').disabled = false;
    }
  }

  async function submitCreateTopic() {
    const errorEl = $('#t-error');
    errorEl.hidden = true;
    const title = $('#t-title').value.trim();
    if (title.length < 2 || title.length > 30) {
      errorEl.textContent = t('create.errTitle');
      errorEl.hidden = false;
      return;
    }
    if (state.create.items.length < 4) {
      errorEl.textContent = t('create.errItems');
      errorEl.hidden = false;
      return;
    }
    const tc = turnstileCfg();
    if (tc.enabled && !state.turnstile.create) {
      errorEl.textContent = t('turnstile.required');
      errorEl.hidden = false;
      return;
    }
    const btn = $('#t-submit');
    btn.disabled = true;
    try {
      const data = await api('/api/topics', {
        method: 'POST',
        body: {
          title,
          description: $('#t-desc').value.trim(),
          emoji: state.create.emoji,
          category: $('#t-category').value,
          items: state.create.items,
          website: $('#t-website').value,
          turnstileToken: state.turnstile.create || '',
          voterId: state.voterId,
        },
      });
      $('#create-modal').hidden = true;
      toast(srv(data.message) || t('create.created'));
      await openTopic(data.id);
    } catch (err) {
      const fields = err.data && err.data.fields;
      const fieldMsg = fields ? srv(Object.values(fields)[0]) : '';
      errorEl.textContent = fieldMsg || err.message || t('create.fail');
      errorEl.hidden = false;
    } finally {
      btn.disabled = false;
    }
  }

  // ───────────────────────────── 이벤트 바인딩 ─────────────────────────────

  function bindEvents() {
    // 홈: 검색 · 카테고리 · 정렬 · 주제 열기
    $('#topic-search-btn').addEventListener('click', () => {
      state.search = $('#topic-search').value.trim();
      loadTopics();
      document.getElementById('topics').scrollIntoView({ behavior: 'smooth', block: 'start' });
    });
    $('#topic-search').addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter') {
        ev.preventDefault();
        state.search = ev.currentTarget.value.trim();
        loadTopics();
      }
    });
    $('#category-chips').addEventListener('click', (ev) => {
      const btn = ev.target.closest('.chip');
      if (!btn) return;
      state.category = btn.dataset.category;
      $$('#category-chips .chip').forEach((c) => {
        const on = c === btn;
        c.classList.toggle('is-active', on);
        c.setAttribute('aria-selected', on ? 'true' : 'false');
      });
      loadTopics();
    });
    $$('.sort-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        state.sort = btn.dataset.sort;
        $$('.sort-btn').forEach((b) => b.classList.toggle('is-active', b === btn));
        loadTopics();
      });
    });
    $('#topic-grid').addEventListener('click', (ev) => {
      const btn = ev.target.closest('[data-open-topic]');
      if (btn) { openTopic(btn.dataset.openTopic); return; }
      const card = ev.target.closest('.topic-card');
      if (card) openTopic(card.dataset.id);
    });
    document.addEventListener('click', (ev) => {
      const opener = ev.target.closest ? ev.target.closest('[data-open-create]') : null;
      if (opener) openCreateModal();
    });
    $('#open-create-top').addEventListener('click', openCreateModal);
    $$('.lang-btn').forEach((btn) => {
      btn.addEventListener('click', () => {
        const next = btn.getAttribute('data-lang');
        if (next !== state.lang) setLang(next);
      });
    });
    $('#back-home').addEventListener('click', () => { setUrlTopic(null); showHome(); loadTopics(); });
    document.querySelector('.brand').addEventListener('click', (ev) => {
      ev.preventDefault();
      setUrlTopic(null);
      showHome();
      loadTopics();
    });
    document.querySelector('.nav-link[data-nav="home"]').addEventListener('click', (ev) => {
      ev.preventDefault();
      setUrlTopic(null);
      showHome();
    });

    // 티어표 보드: 드래그 앤 드롭
    $$('.tier-row').forEach((row) => {
      const tier = row.dataset.tier;
      const zone = $('.tier-items', row);
      const clearOver = () => {
        row.classList.remove('drag-over-row');
        if (zone) zone.classList.remove('drag-over');
      };
      row.addEventListener('dragenter', (ev) => {
        ev.preventDefault();
        row.classList.add('drag-over-row');
        if (zone) zone.classList.add('drag-over');
      });
      row.addEventListener('dragover', (ev) => {
        ev.preventDefault();
        if (ev.dataTransfer) ev.dataTransfer.dropEffect = 'move';
      });
      row.addEventListener('dragleave', (ev) => {
        if (ev.relatedTarget && row.contains(ev.relatedTarget)) return;
        clearOver();
      });
      row.addEventListener('drop', (ev) => {
        ev.preventDefault();
        clearOver();
        let id = null;
        try {
          const raw = ev.dataTransfer ? ev.dataTransfer.getData('text/plain') : '';
          if (raw) id = Number(raw);
        } catch (err) { id = null; }
        if (!id && state.draggingId) id = state.draggingId;
        if (!id) return;
        state.draggingId = null;
        state.suppressClick = true;
        setTimeout(() => { state.suppressClick = false; }, 80);
        assignTier(Number(id), tier);
      });
    });

    // 원터치 등급 바
    $('#grade-bar').addEventListener('click', (ev) => {
      const btn = ev.target.closest('.grade-btn');
      if (!btn) return;
      if (btn.id === 'grade-close') { closeGradeBar(); return; }
      if (!state.selectedItemId) return;
      if (btn.id === 'grade-unplace') { assignTier(state.selectedItemId, 'pool'); return; }
      const grade = btn.dataset.grade;
      if (grade && TIERS.includes(grade)) assignTier(state.selectedItemId, grade);
    });

    $('#btn-submit').addEventListener('click', submitTier);
    $('#btn-save-png').addEventListener('click', saveTierPng);
    $('#btn-copy-link').addEventListener('click', copyLink);
    $('#btn-share').addEventListener('click', shareTopic);

    // 댓글
    $('#comment-form').addEventListener('submit', submitComment);
    $('#comment-list').addEventListener('click', (ev) => {
      const btn = ev.target.closest('.comment-action');
      if (!btn) return;
      const id = Number(btn.dataset.id);
      if (btn.dataset.action === 'report') openReportModal(id);
      if (btn.dataset.action === 'delete') openDeleteModal(id);
    });
    $('#report-submit').addEventListener('click', submitReport);
    $('#delete-submit').addEventListener('click', submitDelete);
    $('#delete-password').addEventListener('keydown', (ev) => { if (ev.key === 'Enter') submitDelete(); });

    // 모달 닫기
    $$('[data-close-modal]').forEach((btn) => {
      btn.addEventListener('click', () => { document.getElementById(btn.dataset.closeModal).hidden = true; });
    });
    $$('.modal-overlay').forEach((overlay) => {
      overlay.addEventListener('click', (ev) => { if (ev.target === overlay) overlay.hidden = true; });
    });
    document.addEventListener('keydown', (ev) => {
      if (ev.key === 'Escape') {
        if (!$('#report-modal').hidden) { $('#report-modal').hidden = true; state.reportTarget = null; return; }
        if (!$('#delete-modal').hidden) { $('#delete-modal').hidden = true; state.deleteTarget = null; return; }
        if (!$('#create-modal').hidden) { $('#create-modal').hidden = true; return; }
        if (!$('#grade-bar').hidden) closeGradeBar();
      }
    });

    // 새 주제 모달
    $('#emoji-picker').addEventListener('click', (ev) => {
      const btn = ev.target.closest('button[data-emoji]');
      if (!btn) return;
      state.create.emoji = btn.dataset.emoji;
      $('#t-emoji').value = state.create.emoji;
      $$('#emoji-picker button').forEach((b) => b.classList.toggle('is-active', b === btn));
    });
    $('#search-btn').addEventListener('click', searchItems);
    $('#search-q').addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter') { ev.preventDefault(); searchItems(); }
    });
    $('#manual-add').addEventListener('click', () => {
      const input = $('#manual-item');
      const name = input.value.trim();
      if (!name) { input.focus(); return; }
      if (addCreateItem({ name, hint: '', imageUrl: '' })) input.value = '';
      else toast(t('manual.duplicate'));
    });
    $('#manual-item').addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter') { ev.preventDefault(); $('#manual-add').click(); }
    });
    $('#selected-items').addEventListener('click', (ev) => {
      const btn = ev.target.closest('.chip-remove');
      if (!btn) return;
      state.create.items.splice(Number(btn.dataset.idx), 1);
      renderSelectedItems();
    });
    $('#t-submit').addEventListener('click', submitCreateTopic);

    window.addEventListener('popstate', () => {
      const tk = new URLSearchParams(window.location.search).get('t');
      if (tk) openTopic(tk, { keepUrl: true, fromUrl: true });
      else showHome();
    });
  }

  async function init() {
    bindEvents();
    applyLang();
    await loadConfig();
    await loadTopics();
    const tk = new URLSearchParams(window.location.search).get('t');
    if (tk) openTopic(tk, { keepUrl: true, fromUrl: true });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init);
  else init();
})();
