(function () {
  'use strict';

  // Shares the exact same GitHub PAT config as shoes.js
  const STORAGE_KEYS = {
    token: 'tc_gh_token',
    repo: 'tc_gh_repo',
    branch: 'tc_gh_branch',
  };
  const LOG_PATH = 'data/strength/strength_log.json';
  const DRAFT_PREFIX = 'tc_lift_draft_';

  const state = {
    log: null,        // full parsed strength_log.json
    sha: null,        // GitHub blob sha
    sessionIdx: -1,   // index in state.log.sessions
    dirty: false,
    busy: false,
  };

  const $ = (id) => document.getElementById(id);

  function showToast(msg, durationMs) {
    const el = $('toast');
    if (!el) return;
    el.textContent = msg;
    el.classList.add('show');
    clearTimeout(showToast._t);
    showToast._t = setTimeout(() => el.classList.remove('show'), durationMs || 2600);
  }

  function setStatus(msg) {
    const el = $('sync-status');
    if (el) el.textContent = msg;
  }

  function getConfig() {
    return {
      token: localStorage.getItem(STORAGE_KEYS.token) || '',
      repo: localStorage.getItem(STORAGE_KEYS.repo) || '',
      branch: localStorage.getItem(STORAGE_KEYS.branch) || 'main',
    };
  }

  function saveConfig(token, repo, branch) {
    localStorage.setItem(STORAGE_KEYS.token, token.trim());
    localStorage.setItem(STORAGE_KEYS.repo, repo.trim().replace(/^https?:\/\/github\.com\//i, '').replace(/\.git$/i, ''));
    localStorage.setItem(STORAGE_KEYS.branch, (branch || 'main').trim() || 'main');
  }

  function encodeBase64Utf8(str) {
    const bytes = new TextEncoder().encode(str);
    let bin = '';
    for (let i = 0; i < bytes.length; i++) {
      bin += String.fromCharCode(bytes[i]);
    }
    return btoa(bin);
  }

  function decodeBase64Utf8(b64) {
    const bin = atob(b64.replace(/\n/g, ''));
    const bytes = new Uint8Array(bin.length);
    for (let i = 0; i < bytes.length; i++) {
      bytes[i] = bin.charCodeAt(i);
    }
    return new TextDecoder().decode(bytes);
  }

  function escHtml(s) {
    return String(s == null ? '' : s)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  async function ghFetchJson(path) {
    const cfg = getConfig();
    const url = `https://api.github.com/repos/${cfg.repo}/contents/${path}?ref=${encodeURIComponent(cfg.branch)}`;
    const res = await fetch(url, {
      headers: {
        Authorization: `Bearer ${cfg.token}`,
        Accept: 'application/vnd.github+json',
        'X-GitHub-Api-Version': '2022-11-28',
      },
      cache: 'no-store',
    });
    if (!res.ok) {
      const errText = await res.text();
      throw new Error(`GitHub ${res.status}: ${errText.slice(0, 140)}`);
    }
    const meta = await res.json();
    const text = decodeBase64Utf8(meta.content || '');
    return { data: JSON.parse(text), sha: meta.sha };
  }

  async function ghPutJson(path, obj, sha, message) {
    const cfg = getConfig();
    const url = `https://api.github.com/repos/${cfg.repo}/contents/${path}`;
    const body = {
      message,
      content: encodeBase64Utf8(JSON.stringify(obj, null, 2) + '\n'),
      branch: cfg.branch,
    };
    if (sha) body.sha = sha;
    const res = await fetch(url, {
      method: 'PUT',
      headers: {
        Authorization: `Bearer ${cfg.token}`,
        Accept: 'application/vnd.github+json',
        'Content-Type': 'application/json',
        'X-GitHub-Api-Version': '2022-11-28',
      },
      body: JSON.stringify(body),
    });
    if (!res.ok) {
      const errText = await res.text();
      throw new Error(`GitHub ${res.status}: ${errText.slice(0, 140)}`);
    }
    const out = await res.json();
    return out.content ? out.content.sha : null;
  }

  function currentSession() {
    if (!state.log || !Array.isArray(state.log.sessions)) return null;
    return state.log.sessions[state.sessionIdx] || null;
  }

  function draftKey(weekOf) {
    return DRAFT_PREFIX + weekOf;
  }

  function saveDraft() {
    const sess = currentSession();
    if (!sess || !sess.week_of) return;
    try {
      localStorage.setItem(draftKey(sess.week_of), JSON.stringify({
        sets: sess.sets,
        notes: sess.notes || '',
      }));
    } catch (_) {}
  }

  function clearDraft(weekOf) {
    if (!weekOf) return;
    localStorage.removeItem(draftKey(weekOf));
  }

  function markDirty() {
    state.dirty = true;
    saveDraft();
    updateSaveBar();
  }

  function updateSaveBar() {
    const bar = $('save-bar');
    if (!bar) return;
    if (state.dirty) {
      bar.classList.remove('hidden');
      const sess = currentSession();
      const logged = (sess && sess.sets ? sess.sets : []).filter((s) => !s.is_warmup && String(s.actual || '').trim() !== '').length;
      const total = (sess && sess.sets ? sess.sets : []).filter((s) => !s.is_warmup).length;
      $('save-bar-text').textContent = `Unsaved · ${logged}/${total} working sets logged`;
    } else {
      bar.classList.add('hidden');
    }
  }

  function parseTargetQuickFill(target) {
    const m = String(target || '').match(/(\d+)/);
    return m ? m[1] : '';
  }

  function renderSessionSelect() {
    const sel = $('session-select');
    if (!sel || !state.log) return;
    const sessions = state.log.sessions || [];
    sel.innerHTML = '';
    // Show newest first in dropdown
    for (let i = sessions.length - 1; i >= 0; i--) {
      const s = sessions[i];
      const opt = document.createElement('option');
      opt.value = String(i);
      const badge = s.status === 'completed' ? '✓' : (s.status === 'skipped' ? '⏭' : '●');
      opt.textContent = `${badge} ${s.label || ('Week of ' + s.week_of)}`;
      if (i === state.sessionIdx) opt.selected = true;
      sel.appendChild(opt);
    }
  }

  function renderWorkout() {
    const sess = currentSession();
    const container = $('exercise-groups');
    const metaEl = $('session-meta');
    const notesEl = $('session-notes');
    if (!sess || !container) return;

    const working = (sess.sets || []).filter((s) => !s.is_warmup);
    const loggedWorking = working.filter((s) => String(s.actual || '').trim() !== '').length;
    if (metaEl) {
      const parts = [
        sess.coach || '',
        `${loggedWorking}/${working.length} working sets logged`,
        sess.status ? sess.status.toUpperCase() : '',
      ].filter(Boolean);
      metaEl.textContent = parts.join(' · ');
    }
    if (notesEl) {
      notesEl.value = sess.notes || '';
    }

    // Group sets by exercise while preserving original indices
    const groups = [];
    const groupMap = {};
    (sess.sets || []).forEach((s, idx) => {
      const ex = s.exercise || 'Exercise';
      if (!groupMap[ex]) {
        groupMap[ex] = { exercise: ex, items: [] };
        groups.push(groupMap[ex]);
      }
      groupMap[ex].items.push({ set: s, idx });
    });

    if (!groups.length) {
      container.innerHTML = '<div class="section muted">No sets in this workout block.</div>';
      return;
    }

    container.innerHTML = groups.map((g) => {
      let workNum = 0;
      const rowsHtml = g.items.map(({ set, idx }) => {
        const isWu = Boolean(set.is_warmup);
        if (!isWu) workNum += 1;
        const badgeHtml = isWu
          ? '<span class="badge badge-neutral">Warmup</span>'
          : `<span class="badge" style="color:var(--accent);background:var(--accent-soft);">Set ${workNum}</span>`;
        const isDone = String(set.actual || '').trim() !== '';
        const quickRep = parseTargetQuickFill(set.target);
        const coachCue = set.coach ? `<span class="lift-cue">${escHtml(set.coach)}</span>` : '';

        return `
          <div class="lift-set-card${isWu ? ' is-warmup' : ''}${isDone ? ' is-done' : ''}" data-idx="${idx}">
            <div class="lift-set-head">
              <div style="display:flex;align-items:center;gap:6px;flex-wrap:wrap;">
                ${badgeHtml}
                <span class="lift-target">Tgt: <strong>${escHtml(set.target || '—')}</strong></span>
                ${coachCue}
              </div>
              <button type="button" class="lift-del-btn" data-action="delete" data-idx="${idx}" aria-label="Remove set" title="Remove set">×</button>
            </div>
            <div class="lift-set-inputs">
              <div class="lift-input-group">
                <label>Weight</label>
                <input type="text" inputmode="decimal" class="form-input lift-num-input" data-field="weight" data-idx="${idx}" value="${escHtml(set.weight || '')}" placeholder="lb">
              </div>
              <div class="lift-input-group">
                <label>Reps</label>
                <input type="text" inputmode="numeric" class="form-input lift-num-input" data-field="actual" data-idx="${idx}" value="${escHtml(set.actual || '')}" placeholder="${escHtml(set.target || 'reps')}">
              </div>
              <button type="button" class="btn lift-check-btn${isDone ? ' done' : ''}" data-action="quickfill" data-idx="${idx}" data-fill="${escHtml(quickRep)}" aria-label="Log target reps" title="Tap to fill target reps">✓</button>
            </div>
            <input type="text" class="form-input lift-note-input" data-field="notes" data-idx="${idx}" value="${escHtml(set.notes || '')}" placeholder="How did it feel?">
          </div>
        `;
      }).join('');

      return `
        <section class="section lift-ex-card">
          <div class="lift-ex-head">
            <input type="text" class="lift-ex-name-input" data-rename-from="${escHtml(g.exercise)}" value="${escHtml(g.exercise)}" aria-label="Exercise name">
            <button type="button" class="btn btn-sm" data-action="addset" data-exercise="${escHtml(g.exercise)}">+ Set</button>
          </div>
          <div class="lift-set-list">${rowsHtml}</div>
        </section>
      `;
    }).join('');
  }

  function handleContainerInput(e) {
    const el = e.target;
    if (!el || !el.dataset) return;
    const sess = currentSession();
    if (!sess) return;

    if (el.dataset.renameFrom !== undefined) {
      const oldName = el.dataset.renameFrom;
      const newName = el.value.trim();
      if (!newName || newName === oldName) return;
      (sess.sets || []).forEach((s) => {
        if (s.exercise === oldName) s.exercise = newName;
      });
      el.dataset.renameFrom = newName;
      const card = el.closest('.lift-ex-card');
      const addBtn = card ? card.querySelector('button[data-action="addset"]') : null;
      if (addBtn) addBtn.dataset.exercise = newName;
      markDirty();
      return;
    }

    if (el.dataset.idx === undefined) return;
    const idx = Number(el.dataset.idx);
    const field = el.dataset.field;
    if (!sess.sets[idx] || !field) return;

    sess.sets[idx][field] = el.value;
    if (field === 'actual') {
      const card = el.closest('.lift-set-card');
      const isDone = el.value.trim() !== '';
      if (card) card.classList.toggle('is-done', isDone);
      const btn = card ? card.querySelector('.lift-check-btn') : null;
      if (btn) btn.classList.toggle('done', isDone);
    }
    markDirty();
  }

  function handleContainerClick(e) {
    const btn = e.target.closest('button[data-action]');
    if (!btn) return;
    const sess = currentSession();
    if (!sess) return;

    const action = btn.dataset.action;
    if (action === 'delete') {
      const idx = Number(btn.dataset.idx);
      if (idx >= 0 && idx < sess.sets.length) {
        sess.sets.splice(idx, 1);
        markDirty();
        renderWorkout();
      }
    } else if (action === 'quickfill') {
      const idx = Number(btn.dataset.idx);
      const set = sess.sets[idx];
      if (!set) return;
      if (String(set.actual || '').trim() !== '') {
        set.actual = '';
      } else {
        set.actual = btn.dataset.fill || set.target || '5';
      }
      markDirty();
      renderWorkout();
    } else if (action === 'addset') {
      const ex = btn.dataset.exercise;
      let insertAt = sess.sets.length;
      let template = { exercise: ex, weight: '', target: '', actual: '', coach: 'Work', notes: '', is_warmup: false };
      for (let i = sess.sets.length - 1; i >= 0; i--) {
        if (sess.sets[i].exercise === ex) {
          insertAt = i + 1;
          const prev = sess.sets[i];
          template = {
            row: null,
            exercise: ex,
            weight: prev.weight || '',
            target: prev.target || '',
            actual: '',
            coach: prev.is_warmup ? 'Work' : (prev.coach || 'Work'),
            notes: '',
            is_warmup: false,
          };
          break;
        }
      }
      sess.sets.splice(insertAt, 0, template);
      markDirty();
      renderWorkout();
    }
  }

  async function saveToGitHub() {
    if (state.busy || !state.log) return;
    const sess = currentSession();
    if (!sess) return;

    state.busy = true;
    const saveBtn = $('btn-save');
    if (saveBtn) {
      saveBtn.disabled = true;
      saveBtn.textContent = 'Saving…';
    }
    setStatus('Saving…');

    try {
      // Update session completion state based on logged sets
      const hasAnyActual = (sess.sets || []).some((s) => {
        const a = String(s.actual || '').trim();
        return a !== '' && a.toUpperCase() !== 'SKIPPED';
      });
      if (hasAnyActual) {
        sess.completed = true;
        sess.skipped = false;
        sess.status = 'completed';
        if (!sess.completed_date) {
          sess.completed_date = new Date().toISOString().slice(0, 10);
        }
      } else if (sess.status === 'completed') {
        sess.completed = false;
        sess.status = 'planned';
        sess.completed_date = null;
      }

      sess.updated_at_utc = new Date().toISOString().replace(/\.\d{3}Z$/, 'Z');
      sess.updated_by = 'pwa';

      const msg = `Log lift: ${sess.label || sess.week_of} (PWA)`;
      const newSha = await ghPutJson(LOG_PATH, state.log, state.sha, msg);
      if (newSha) state.sha = newSha;
      state.dirty = false;
      clearDraft(sess.week_of);
      updateSaveBar();
      renderSessionSelect();
      renderWorkout();
      setStatus('Saved');
      showToast('Workout saved to GitHub');
    } catch (err) {
      setStatus('Save failed');
      showToast(err.message || 'Failed to save', 4000);
    } finally {
      state.busy = false;
      if (saveBtn) {
        saveBtn.disabled = false;
        saveBtn.textContent = 'Save to GitHub';
      }
    }
  }

  async function loadFromGitHub() {
    setStatus('Loading…');
    try {
      const res = await ghFetchJson(LOG_PATH);
      state.log = res.data;
      state.sha = res.sha;
      const sessions = state.log.sessions || [];

      // Pick requested ?week=YYYY-MM-DD, or latest planned session, or newest session
      const params = new URLSearchParams(window.location.search);
      const reqWeek = params.get('week');
      let idx = -1;
      if (reqWeek) {
        idx = sessions.findIndex((s) => s.week_of === reqWeek);
      }
      if (idx === -1) {
        for (let i = sessions.length - 1; i >= 0; i--) {
          if (sessions[i].status === 'planned') {
            idx = i;
            break;
          }
        }
      }
      if (idx === -1 && sessions.length) {
        idx = sessions.length - 1;
      }
      state.sessionIdx = idx;

      // Restore any local offline draft for this session
      const sess = currentSession();
      if (sess && sess.week_of) {
        const rawDraft = localStorage.getItem(draftKey(sess.week_of));
        if (rawDraft) {
          try {
            const draft = JSON.parse(rawDraft);
            if (Array.isArray(draft.sets)) {
              sess.sets = draft.sets;
              sess.notes = draft.notes || '';
              state.dirty = true;
              showToast('Restored unsaved local draft');
            }
          } catch (_) {}
        }
      }

      $('setup-card').classList.add('hidden');
      $('app-content').classList.remove('hidden');
      renderSessionSelect();
      renderWorkout();
      updateSaveBar();
      setStatus('Synced');
    } catch (err) {
      setStatus('Error');
      showToast(err.message || 'Failed to load lifts', 4000);
      $('setup-card').classList.remove('hidden');
    }
  }

  function showSetup() {
    const cfg = getConfig();
    $('cfg-repo').value = cfg.repo || '';
    $('cfg-branch').value = cfg.branch || 'main';
    $('cfg-token').value = cfg.token || '';
    $('setup-card').classList.remove('hidden');
    $('app-content').classList.add('hidden');
    setStatus('Setup needed');
  }

  function init() {
    const setupForm = $('setup-form');
    if (setupForm) {
      setupForm.addEventListener('submit', (e) => {
        e.preventDefault();
        saveConfig($('cfg-token').value, $('cfg-repo').value, $('cfg-branch').value);
        loadFromGitHub();
      });
    }

    const sel = $('session-select');
    if (sel) {
      sel.addEventListener('change', () => {
        if (state.dirty && !confirm('You have unsaved changes. Switch workout anyway?')) {
          sel.value = String(state.sessionIdx);
          return;
        }
        state.dirty = false;
        state.sessionIdx = Number(sel.value);
        updateSaveBar();
        renderWorkout();
      });
    }

    const groups = $('exercise-groups');
    if (groups) {
      groups.addEventListener('input', handleContainerInput);
      groups.addEventListener('click', handleContainerClick);
    }

    const notesEl = $('session-notes');
    if (notesEl) {
      notesEl.addEventListener('input', () => {
        const sess = currentSession();
        if (!sess) return;
        sess.notes = notesEl.value;
        markDirty();
      });
    }

    const saveBtn = $('btn-save');
    if (saveBtn) saveBtn.addEventListener('click', saveToGitHub);

    const discardBtn = $('btn-discard');
    if (discardBtn) {
      discardBtn.addEventListener('click', () => {
        const sess = currentSession();
        if (sess) clearDraft(sess.week_of);
        state.dirty = false;
        updateSaveBar();
        loadFromGitHub();
      });
    }

    const refreshBtn = $('btn-refresh');
    if (refreshBtn) refreshBtn.addEventListener('click', loadFromGitHub);

    const settingsBtn = $('btn-settings');
    if (settingsBtn) settingsBtn.addEventListener('click', showSetup);

    const cfg = getConfig();
    if (cfg.token && cfg.repo) {
      loadFromGitHub();
    } else {
      showSetup();
    }
  }

  document.addEventListener('DOMContentLoaded', init);
})();
