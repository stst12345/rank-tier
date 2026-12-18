/* 🏆 티어메이커 관리자 — admin.js (의존성 0) */
(function () {
  'use strict';

  const $ = (sel, root) => (root || document).querySelector(sel);
  const $$ = (sel, root) => Array.from((root || document).querySelectorAll(sel));

  const state = {
    tab: 'dashboard',
    commentStatus: 'all',
    commentSearch: '',
    topicStatus: 'all',
    topicSearch: '',
    overview: null,
    comments: null,
    topics: null,
    toastTimer: null,
  };

  function esc(value) {
    return String(value == null ? '' : value).replace(/[&<>"']/g, (c) => (
      { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]
    ));
  }

  function fmt(n) {
    return Number(n || 0).toLocaleString('ko-KR');
  }

  function timeAgo(iso) {
    const t = Date.parse(iso);
    if (!Number.isFinite(t)) return '';
    const diff = Math.max(0, Date.now() - t);
    const min = Math.floor(diff / 60000);
    if (min < 1) return '방금 전';
    if (min < 60) return `${min}분 전`;
    const hr = Math.floor(min / 60);
    if (hr < 24) return `${hr}시간 전`;
    const day = Math.floor(hr / 24);
    if (day < 7) return `${day}일 전`;
    const d = new Date(t);
    return `${d.getFullYear()}.${String(d.getMonth() + 1).padStart(2, '0')}.${String(d.getDate()).padStart(2, '0')} ${String(d.getHours()).padStart(2, '0')}:${String(d.getMinutes()).padStart(2, '0')}`;
  }

  function toast(message) {
    const el = $('#toast');
    el.textContent = message;
    el.hidden = false;
    clearTimeout(state.toastTimer);
    state.toastTimer = setTimeout(() => { el.hidden = true; }, 2600);
  }

  class AuthError extends Error {}

  async function api(path, options) {
    const opts = options || {};
    const init = { method: opts.method || 'GET', headers: {}, credentials: 'same-origin' };
    if (opts.body !== undefined) {
      init.headers['Content-Type'] = 'application/json';
      init.body = JSON.stringify(opts.body);
    }
    let res;
    try {
      res = await fetch(path, init);
    } catch (err) {
      throw new Error('네트워크 연결을 확인해 주세요.');
    }
    let data = null;
    try { data = await res.json(); } catch (err) { data = null; }
    if (res.status === 401) {
      showLogin((data && data.message) || '관리자 로그인이 필요해요.');
      throw new AuthError('unauthorized');
    }
    if (!res.ok) {
      throw new Error((data && data.message) || '요청을 처리하지 못했어요.');
    }
    return data;
  }

  // ───────────────────────────── 로그인 ─────────────────────────────

  function showLogin(message) {
    $('#admin-app').hidden = true;
    $('#login-view').hidden = false;
    const err = $('#login-error');
    if (message) { err.textContent = message; err.hidden = false; } else { err.hidden = true; }
  }

  function showApp(username) {
    $('#login-view').hidden = true;
    $('#admin-app').hidden = false;
    if (username) $('#admin-who').textContent = username;
    switchTab(state.tab);
  }

  async function doLogin(ev) {
    ev.preventDefault();
    const err = $('#login-error');
    err.hidden = true;
    const username = $('#admin-username').value.trim();
    const password = $('#admin-password').value;
    if (!username || !password) {
      err.textContent = '아이디와 비밀번호를 입력해 주세요.';
      err.hidden = false;
      return;
    }
    const btn = $('#login-submit');
    btn.disabled = true;
    try {
      const data = await fetch('/api/admin/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        credentials: 'same-origin',
        body: JSON.stringify({ username, password }),
      }).then(async (res) => ({ status: res.status, data: await res.json().catch(() => null) }));
      if (data.status === 200 && data.data && data.data.ok) {
        $('#admin-password').value = '';
        showApp(data.data.username || username);
        return;
      }
      err.textContent = (data.data && data.data.message) || '아이디 또는 비밀번호가 올바르지 않아요.';
      err.hidden = false;
    } catch (e) {
      err.textContent = '로그인 요청에 실패했어요. 네트워크를 확인해 주세요.';
      err.hidden = false;
    } finally {
      btn.disabled = false;
    }
  }

  async function doLogout() {
    try { await api('/api/admin/logout', { method: 'POST', body: {} }); } catch (e) { /* ignore */ }
    showLogin('');
  }

  async function checkSession() {
    try {
      const data = await api('/api/admin/me');
      showApp(data.username || '');
    } catch (err) {
      if (err instanceof AuthError) return;
      showLogin('관리자 계정이 아직 설정되지 않았거나 서버에 문제가 있어요. ' + (err.message || ''));
    }
  }

  // ───────────────────────────── 탭 ─────────────────────────────

  function switchTab(tab) {
    state.tab = tab;
    $$('.tab-btn').forEach((b) => b.classList.toggle('is-active', b.dataset.tab === tab));
    $('#tab-dashboard').hidden = tab !== 'dashboard';
    $('#tab-comments').hidden = tab !== 'comments';
    $('#tab-topics').hidden = tab !== 'topics';
    if (!state.overview) $('#dash-updated').textContent = '불러오는 중…';
    if (tab === 'dashboard') loadDashboard();
    if (tab === 'comments') loadComments();
    if (tab === 'topics') loadTopics();
  }

  function refreshCurrent() {
    if (state.tab === 'dashboard') loadDashboard();
    if (state.tab === 'comments') loadComments();
    if (state.tab === 'topics') loadTopics();
  }

  // ───────────────────────────── 대시보드 ─────────────────────────────

  async function loadDashboard() {
    try {
      const data = await api('/api/admin/overview');
      state.overview = data.stats;
      renderDashboard();
    } catch (err) {
      if (err instanceof AuthError) return;
      $('#dash-updated').textContent = '불러오지 못했어요: ' + err.message;
    }
  }

  function renderDashboard() {
    const s = state.overview;
    if (!s) return;
    $('#dash-updated').textContent = `기준 ${s.today} (KST) · 마지막 갱신 ${timeAgo(s.generatedAt)}`;
    const t = s.totals;
    const today = s.todayStats;
    const cards = [
      { label: '📚 총 주제 수', value: fmt(t.topicCount), sub: `숨김 ${fmt(t.hiddenTopicCount)} · 사용자 생성 ${fmt(t.userTopicCount)}`, cls: '' },
      { label: '🏆 총 티어 제출', value: fmt(t.submissionCount), sub: '한 사람이 주제별 1회 제출', cls: '' },
      { label: '🎯 항목별 등급 점수', value: fmt(t.itemVoteCount), sub: 'S=5 · A=4 · B=3 · C=2 · D=1 누적', cls: '' },
      { label: '💬 총 댓글 수', value: fmt(t.commentCount), sub: `숨김 ${fmt(t.hiddenCommentCount)} · 신고 대기 댓글 ${fmt(t.reportedCommentCount)}`, cls: '' },
      { label: '📥 오늘 티어 제출', value: fmt(today.submissions), sub: `오늘 항목 점수 ${fmt(today.itemVotes)}`, cls: 'accent' },
      { label: '✍ 오늘 댓글', value: fmt(today.comments), sub: `${s.today} 자정 이후`, cls: 'accent' },
      { label: '🚨 신고 대기', value: fmt(t.openReportCount), sub: `신고된 댓글 ${fmt(t.reportedCommentCount)}개`, cls: t.openReportCount > 0 ? 'alert' : 'green' },
      { label: '🙋 사용자 생성 주제', value: fmt(t.userTopicCount), sub: '씨앗 주제 외에 방문자가 만든 주제', cls: 'green' },
    ];
    $('#stats-grid').innerHTML = cards.map((c) => `
      <div class="stat ${c.cls}">
        <div class="stat-label">${esc(c.label)}</div>
        <div class="stat-value">${c.value}</div>
        <div class="stat-sub">${esc(c.sub)}</div>
      </div>`).join('');

    // 7일 추이
    const days = s.days || [];
    const maxOf = (key) => Math.max(1, ...days.map((d) => Number(d[key] || 0)));
    const maxSub = maxOf('submissions');
    const maxCom = maxOf('comments');
    const maxVote = maxOf('itemVotes');
    const pct = (val, max) => (val > 0 ? Math.max(6, Math.round((val / max) * 100)) : 2);
    $('#trend-chart').innerHTML = days.map((d) => {
      const sub = Number(d.submissions || 0);
      const com = Number(d.comments || 0);
      const vote = Number(d.itemVotes || 0);
      const tip = `${d.date} · 제출 ${sub} · 댓글 ${com} · 점수 ${vote}`;
      return `
        <div class="trend-col" title="${esc(tip)}" data-date="${esc(d.date)}">
          <div class="trend-bars">
            <span class="trend-bar sub" style="height:${pct(sub, maxSub)}%"></span>
            <span class="trend-bar com" style="height:${pct(com, maxCom)}%"></span>
            <span class="trend-bar vote" style="height:${pct(vote, maxVote)}%"></span>
          </div>
          <span class="trend-label">${esc(d.label)}</span>
        </div>`;
    }).join('');
    $('#trend-table tbody').innerHTML = days.map((d) => `
      <tr><td>${esc(d.date)}</td><td>${fmt(d.submissions)}</td><td>${fmt(d.comments)}</td><td>${fmt(d.itemVotes)}</td></tr>`).join('');

    // TOP 10
    const top = s.topTopics || [];
    $('#top-topics-table tbody').innerHTML = top.length ? top.map((it, i) => `
      <tr>
        <td class="rank-num">${i + 1}</td>
        <td><div class="topic-cell"><span class="t-emoji">${esc(it.emoji)}</span><div><strong>${esc(it.title)}</strong><small>${esc(it.categoryLabel)}${it.isPinned ? ' · 📌 추천' : ''}</small></div></div></td>
        <td class="num">${fmt(it.submissionCount)}</td>
        <td class="num">${fmt(it.commentCount)}</td>
        <td class="num">${it.avgTier ? `<span class="pill tier">${esc(it.avgTier)}</span> ${esc(it.avgGrade ?? '')}` : '-'}</td>
      </tr>`).join('') : '<tr><td colspan="5" class="empty-admin">아직 주제가 없어요.</td></tr>';
  }

  // ───────────────────────────── 댓글 관리 ─────────────────────────────

  async function loadComments() {
    const params = new URLSearchParams();
    params.set('status', state.commentStatus);
    if (state.commentSearch) params.set('search', state.commentSearch);
    try {
      const data = await api(`/api/admin/comments?${params.toString()}`);
      state.comments = data;
      renderComments();
    } catch (err) {
      if (err instanceof AuthError) return;
      $('#admin-comment-list').innerHTML = `<div class="empty-admin">댓글을 불러오지 못했어요: ${esc(err.message)}</div>`;
    }
  }

  function renderComments() {
    const data = state.comments;
    if (!data) return;
    $('#cc-all').textContent = fmt(data.counts.all);
    $('#cc-visible').textContent = fmt(data.counts.visible);
    $('#cc-hidden').textContent = fmt(data.counts.hidden);
    $('#cc-reported').textContent = fmt(data.counts.reported);
    $('#comment-result-count').textContent = `총 ${fmt(data.total)}개 · 최신순`;
    const list = $('#admin-comment-list');
    if (!data.comments.length) {
      list.innerHTML = '<div class="empty-admin">조건에 맞는 댓글이 없어요.</div>';
      return;
    }
    list.innerHTML = data.comments.map((c) => {
      const badges = [];
      if (c.isHidden) badges.push('<span class="pill hidden">숨김</span>');
      else badges.push('<span class="pill active">공개</span>');
      if (c.reportCount > 0) badges.push(`<span class="pill deleted">신고 ${c.reportCount}건</span>`);
      if (c.topicStatus !== 'active') badges.push(`<span class="pill hidden">주제 ${esc(c.topicStatus)}</span>`);
      return `
        <article class="admin-comment ${c.isHidden ? 'is-hidden' : ''}" data-id="${c.id}">
          <div class="ac-main">
            <div class="ac-meta">
              ${badges.join(' ')}
              <span class="ac-nick">${esc(c.authorNick)}</span>
              <span class="ac-topic">${esc(c.topicTitle)}</span>
              <span title="${esc(c.createdAt)}">${esc(timeAgo(c.createdAt))}</span>
              <span>#${c.id}</span>
            </div>
            <p class="ac-body">${esc(c.body)}</p>
          </div>
          <div class="ac-actions">
            ${c.isHidden
              ? `<button type="button" class="act restore" data-action="restore" data-id="${c.id}">공개 복구</button>`
              : `<button type="button" class="act" data-action="hide" data-id="${c.id}">숨김</button>`}
            <button type="button" class="act danger" data-action="delete" data-id="${c.id}">영구 삭제</button>
          </div>
        </article>`;
    }).join('');
  }

  async function onCommentAction(ev) {
    const btn = ev.target.closest('[data-action]');
    if (!btn) return;
    const id = Number(btn.dataset.id);
    const action = btn.dataset.action;
    try {
      if (action === 'hide') {
        const data = await api(`/api/admin/comments/${id}/hide`, { method: 'POST', body: {} });
        toast(data.message || '댓글을 숨겼어요.');
      } else if (action === 'restore') {
        const data = await api(`/api/admin/comments/${id}/restore`, { method: 'POST', body: {} });
        toast(data.message || '댓글을 다시 공개했어요.');
      } else if (action === 'delete') {
        if (!window.confirm('이 댓글을 영구 삭제할까요? 되돌릴 수 없어요.')) return;
        const data = await api(`/api/admin/comments/${id}`, { method: 'DELETE' });
        toast(data.message || '댓글을 삭제했어요.');
      }
      await loadComments();
    } catch (err) {
      if (err instanceof AuthError) return;
      toast(err.message || '처리에 실패했어요.');
    }
  }

  // ───────────────────────────── 주제 관리 ─────────────────────────────

  async function loadTopics() {
    const params = new URLSearchParams();
    params.set('status', state.topicStatus);
    if (state.topicSearch) params.set('search', state.topicSearch);
    try {
      const data = await api(`/api/admin/topics?${params.toString()}`);
      state.topics = data;
      renderTopics();
    } catch (err) {
      if (err instanceof AuthError) return;
      $('#admin-topics-table tbody').innerHTML = `<tr><td colspan="8" class="empty-admin">주제를 불러오지 못했어요: ${esc(err.message)}</td></tr>`;
    }
  }

  function renderTopics() {
    const data = state.topics;
    if (!data) return;
    $('#tc-all').textContent = fmt(data.counts.all);
    $('#tc-active').textContent = fmt(data.counts.active);
    $('#tc-hidden').textContent = fmt(data.counts.hidden);
    $('#tc-deleted').textContent = fmt(data.counts.deleted);
    $('#topic-result-count').textContent = `총 ${fmt(data.total)}개`;
    const tbody = $('#admin-topics-table tbody');
    if (!data.topics.length) {
      tbody.innerHTML = '<tr><td colspan="8" class="empty-admin">조건에 맞는 주제가 없어요.</td></tr>';
      return;
    }
    tbody.innerHTML = data.topics.map((t) => {
      const badges = [];
      if (t.isPinned) badges.push('<span class="pill pin">📌 추천</span>');
      if (t.isSeed) badges.push('<span class="pill seed">씨앗</span>');
      else badges.push('<span class="pill new">사용자</span>');
      const actions = [];
      if (t.status !== 'deleted') {
        actions.push(t.isPinned
          ? `<button type="button" class="act" data-action="unpin" data-id="${t.id}">고정 해제</button>`
          : `<button type="button" class="act" data-action="pin" data-id="${t.id}">📌 고정</button>`);
        actions.push(t.status === 'hidden'
          ? `<button type="button" class="act restore" data-action="restore" data-id="${t.id}">공개 복구</button>`
          : `<button type="button" class="act" data-action="hide" data-id="${t.id}">숨김</button>`);
        actions.push(`<button type="button" class="act danger" data-action="delete" data-id="${t.id}">삭제</button>`);
      } else {
        actions.push('<span class="pill deleted">삭제됨</span>');
      }
      return `
        <tr data-id="${t.id}">
          <td><div class="topic-cell"><span class="t-emoji">${esc(t.emoji)}</span><div><strong>${esc(t.title)}</strong><small>${badges.join(' ')} · ${esc(t.slug)}</small></div></div></td>
          <td>${esc(t.categoryLabel)}</td>
          <td class="num">${fmt(t.itemCount)}</td>
          <td class="num">${fmt(t.submissionCount)}</td>
          <td class="num">${fmt(t.commentCount)} (${fmt(t.hiddenCommentCount)})</td>
          <td class="num">${t.avgTier ? `<span class="pill tier">${esc(t.avgTier)}</span> ${esc(t.avgGrade ?? '')}` : '-'}</td>
          <td><span class="pill ${esc(t.status)}">${t.status === 'active' ? '공개' : t.status === 'hidden' ? '숨김' : '삭제됨'}</span></td>
          <td><div class="actions">${actions.join('')}</div></td>
        </tr>`;
    }).join('');
  }

  async function onTopicAction(ev) {
    const btn = ev.target.closest('[data-action]');
    if (!btn) return;
    const id = Number(btn.dataset.id);
    const action = btn.dataset.action;
    try {
      if (action === 'delete') {
        if (!window.confirm('이 주제를 삭제할까요? 목록에서 감춰지며 되살릴 수 없어요.')) return;
        const data = await api(`/api/admin/topics/${id}`, { method: 'DELETE' });
        toast(data.message || '주제를 삭제했어요.');
      } else {
        const data = await api(`/api/admin/topics/${id}/${action}`, { method: 'POST', body: {} });
        toast(data.message || '주제를 수정했어요.');
      }
      await loadTopics();
    } catch (err) {
      if (err instanceof AuthError) return;
      toast(err.message || '처리에 실패했어요.');
    }
  }

  // ───────────────────────────── 바인딩 ─────────────────────────────

  function bindEvents() {
    $('#login-form').addEventListener('submit', doLogin);
    $('#logout-btn').addEventListener('click', doLogout);
    $('#refresh-btn').addEventListener('click', refreshCurrent);
    $$('.tab-btn').forEach((btn) => btn.addEventListener('click', () => switchTab(btn.dataset.tab)));

    $('#comment-status-chips').addEventListener('click', (ev) => {
      const btn = ev.target.closest('.fchip');
      if (!btn) return;
      state.commentStatus = btn.dataset.status;
      $$('#comment-status-chips .fchip').forEach((b) => b.classList.toggle('is-active', b === btn));
      loadComments();
    });
    $('#comment-search-btn').addEventListener('click', () => {
      state.commentSearch = $('#comment-search').value.trim();
      loadComments();
    });
    $('#comment-search').addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter') { ev.preventDefault(); $('#comment-search-btn').click(); }
    });
    $('#admin-comment-list').addEventListener('click', onCommentAction);

    $('#topic-status-chips').addEventListener('click', (ev) => {
      const btn = ev.target.closest('.fchip');
      if (!btn) return;
      state.topicStatus = btn.dataset.status;
      $$('#topic-status-chips .fchip').forEach((b) => b.classList.toggle('is-active', b === btn));
      loadTopics();
    });
    $('#topic-search-btn').addEventListener('click', () => {
      state.topicSearch = $('#topic-search').value.trim();
      loadTopics();
    });
    $('#topic-search').addEventListener('keydown', (ev) => {
      if (ev.key === 'Enter') { ev.preventDefault(); $('#topic-search-btn').click(); }
    });
    $('#admin-topics-table').addEventListener('click', onTopicAction);
  }

  document.addEventListener('DOMContentLoaded', () => {
    bindEvents();
    checkSession();
  });
})();
