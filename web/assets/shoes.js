(function () {
  'use strict';

  const M_TO_MI = 1609.344;
  const STORAGE_KEYS = {
    token: 'tc_gh_token',
    repo: 'tc_gh_repo',
    branch: 'tc_gh_branch',
  };

  const PATHS = {
    shoes: 'data/shoes/shoes.json',
    assignments: 'data/shoes/assignments.json',
    activities: 'data/runs/activities.json',
  };

  const state = {
    shoes: [],
    shoesSha: null,
    assignments: {},
    assignmentsSha: null,
    runs: [],
    runsShown: 25,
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

  function clearConfig() {
    localStorage.removeItem(STORAGE_KEYS.token);
    localStorage.removeItem(STORAGE_KEYS.repo);
    localStorage.removeItem(STORAGE_KEYS.branch);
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
    for (let i = 0; i < bin.length; i++) {
      bytes[i] = bin.charCodeAt(i);
    }
    return new TextDecoder().decode(bytes);
  }

  async function ghFetchFile(path, defaultValue) {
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

    if (res.status === 404) {
      return { data: defaultValue, sha: null };
    }
    if (!res.ok) {
      const errText = await res.text();
      throw new Error(`GitHub ${res.status} reading ${path}: ${errText.slice(0, 140)}`);
    }

    const meta = await res.json();
    let text;
    if (meta.content && meta.encoding === 'base64') {
      text = decodeBase64Utf8(meta.content);
    } else if (meta.git_url) {
      // Files > 1MB: fetch via Git Blobs API
      const blobRes = await fetch(meta.git_url, {
        headers: {
          Authorization: `Bearer ${cfg.token}`,
          Accept: 'application/vnd.github+json',
          'X-GitHub-Api-Version': '2022-11-28',
        },
        cache: 'no-store',
      });
      if (!blobRes.ok) throw new Error(`GitHub ${blobRes.status} reading blob for ${path}`);
      const blob = await blobRes.json();
      text = decodeBase64Utf8(blob.content || '');
    } else {
      return { data: defaultValue, sha: meta.sha || null };
    }

    return { data: JSON.parse(text), sha: meta.sha || null };
  }

  async function ghPutFile(path, dataObj, sha, message) {
    const cfg = getConfig();
    const url = `https://api.github.com/repos/${cfg.repo}/contents/${path}`;
    const body = {
      message,
      content: encodeBase64Utf8(JSON.stringify(dataObj, null, 2) + '\n'),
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
      throw new Error(`GitHub ${res.status} writing ${path}: ${errText.slice(0, 160)}`);
    }
    const result = await res.json();
    return result.content && result.content.sha ? result.content.sha : null;
  }

  function slugify(str) {
    return String(str || '')
      .toLowerCase()
      .replace(/[^a-z0-9]+/g, '-')
      .replace(/^-+|-+$/g, '') || 'shoe';
  }

  function uniqueShoeId(base) {
    const ids = new Set(state.shoes.map((s) => String(s.id)));
    if (!ids.has(base)) return base;
    let n = 2;
    while (ids.has(`${base}-${n}`)) n++;
    return `${base}-${n}`;
  }

  function computeTotals() {
    const milesByShoe = {};
    const countByShoe = {};
    for (const r of state.runs) {
      const rid = String(r.id);
      const sid = state.assignments[rid];
      if (!sid) continue;
      const mi = Number(r.distance || 0) / M_TO_MI;
      milesByShoe[sid] = (milesByShoe[sid] || 0) + mi;
      countByShoe[sid] = (countByShoe[sid] || 0) + 1;
    }
    return { milesByShoe, countByShoe };
  }

  function escapeHtml(str) {
    return String(str == null ? '' : str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;');
  }

  function renderShoes() {
    const { milesByShoe, countByShoe } = computeTotals();
    const active = state.shoes.filter((s) => (s.status || 'active') === 'active');
    const retired = state.shoes.filter((s) => s.status === 'retired');

    $('active-shoes-count').textContent = `${active.length} active`;
    const activeList = $('active-shoes-list');

    if (active.length === 0) {
      activeList.innerHTML = '<div class="stat-sub">No active shoes yet. Add one below to start tracking mileage.</div>';
    } else {
      activeList.innerHTML = active
        .map((s) => {
          const sid = String(s.id);
          const initMi = Number(s.initial_miles || 0);
          const runMi = Number(milesByShoe[sid] || 0);
          const totalMi = initMi + runMi;
          const maxMi = Number(s.max_miles || 400);
          const pct = maxMi > 0 ? Math.round((totalMi / maxMi) * 100) : 0;
          const barPct = Math.min(100, pct);
          const runsCount = countByShoe[sid] || 0;
          const barClass =
            pct >= 100 ? 'shoe-bar-overdue' : pct >= 80 ? 'shoe-bar-approaching' : 'shoe-bar-ok';
          const badges = [];
          if (s.is_default) badges.push('<span class="badge badge-green">Default</span>');
          if (pct >= 100) badges.push('<span class="badge badge-red">Overdue</span>');
          else if (pct >= 80) badges.push('<span class="badge badge-amber">Approaching</span>');

          const name = s.name || `${s.brand || ''} ${s.model || ''}`.trim() || sid;
          return `
            <div class="shoe-card">
              <div class="shoe-card-head">
                <div>
                  <div class="shoe-name">${escapeHtml(name)}</div>
                  <div class="shoe-meta">${totalMi.toFixed(1)} / ${maxMi.toFixed(0)} mi (${pct}%) · ${runsCount} run${runsCount === 1 ? '' : 's'}${s.notes ? ' · ' + escapeHtml(s.notes) : ''}</div>
                </div>
                <div style="display:flex;gap:6px;flex-wrap:wrap;justify-content:flex-end;">${badges.join('')}</div>
              </div>
              <div class="shoe-bar-track">
                <div class="shoe-bar-fill ${barClass}" style="width:${barPct}%;"></div>
              </div>
              <div class="shoe-actions">
                ${s.is_default ? '' : `<button type="button" class="btn btn-sm" data-action="set-default" data-id="${escapeHtml(sid)}">Set Default</button>`}
                <button type="button" class="btn btn-sm btn-danger" data-action="retire" data-id="${escapeHtml(sid)}">Retire</button>
              </div>
            </div>
          `;
        })
        .join('');
    }

    const retiredSection = $('retired-shoes-section');
    const retiredList = $('retired-shoes-list');
    $('retired-shoes-count').textContent = String(retired.length);
    if (retired.length === 0) {
      retiredSection.classList.add('hidden');
    } else {
      retiredSection.classList.remove('hidden');
      retiredList.innerHTML = retired
        .map((s) => {
          const sid = String(s.id);
          const totalMi = Number(s.initial_miles || 0) + Number(milesByShoe[sid] || 0);
          const maxMi = Number(s.max_miles || 400);
          const runsCount = countByShoe[sid] || 0;
          const name = s.name || `${s.brand || ''} ${s.model || ''}`.trim() || sid;
          return `
            <div class="shoe-card" style="opacity:0.78;">
              <div class="shoe-card-head">
                <div>
                  <div class="shoe-name">${escapeHtml(name)}</div>
                  <div class="shoe-meta">${totalMi.toFixed(1)} / ${maxMi.toFixed(0)} mi · ${runsCount} runs${s.retired_date ? ' · Retired ' + escapeHtml(s.retired_date) : ''}</div>
                </div>
                <span class="badge badge-neutral">Retired</span>
              </div>
            </div>
          `;
        })
        .join('');
    }
  }

  function renderRuns() {
    const list = $('recent-runs-list');
    const total = state.runs.length;
    const slice = state.runs.slice(0, state.runsShown);
    $('recent-runs-count').textContent = `${slice.length} of ${total}`;

    if (total === 0) {
      list.innerHTML = '<div class="stat-sub">No runs found in data/runs/activities.json.</div>';
      $('show-more-runs-btn').classList.add('hidden');
      return;
    }

    const activeShoes = state.shoes.filter((s) => (s.status || 'active') === 'active');
    const retiredShoes = state.shoes.filter((s) => s.status === 'retired');

    const buildOptions = (selectedId) => {
      const opts = ['<option value="">Unassigned</option>'];
      for (const s of activeShoes) {
        const sid = String(s.id);
        const label = s.name || `${s.brand || ''} ${s.model || ''}`.trim() || sid;
        opts.push(`<option value="${escapeHtml(sid)}"${sid === selectedId ? ' selected' : ''}>${escapeHtml(label)}</option>`);
      }
      for (const s of retiredShoes) {
        const sid = String(s.id);
        const label = (s.name || `${s.brand || ''} ${s.model || ''}`.trim() || sid) + ' (Retired)';
        opts.push(`<option value="${escapeHtml(sid)}"${sid === selectedId ? ' selected' : ''}>${escapeHtml(label)}</option>`);
      }
      return opts.join('');
    };

    list.innerHTML = slice
      .map((r) => {
        const rid = String(r.id);
        const assigned = state.assignments[rid] || '';
        const dateStr = String(r.start_date_local || r.start_date || '').slice(0, 10);
        const distMi = (Number(r.distance || 0) / M_TO_MI).toFixed(2);
        const name = r.name || 'Run';
        return `
          <div class="run-shoe-row">
            <div class="run-shoe-info">
              <div style="font-weight:600;font-size:14px;">${escapeHtml(name)}</div>
              <div class="shoe-meta">${escapeHtml(dateStr)} · ${distMi} mi</div>
            </div>
            <select class="run-shoe-select" data-run-id="${escapeHtml(rid)}" aria-label="Shoe for ${escapeHtml(name)}">
              ${buildOptions(assigned)}
            </select>
          </div>
        `;
      })
      .join('');

    const moreBtn = $('show-more-runs-btn');
    if (state.runsShown < total) {
      moreBtn.classList.remove('hidden');
    } else {
      moreBtn.classList.add('hidden');
    }
  }

  function renderAll() {
    renderShoes();
    renderRuns();
  }

  async function loadAllData() {
    const cfg = getConfig();
    if (!cfg.token || !cfg.repo) {
      showSetup(false);
      return;
    }
    setStatus(`Loading from ${cfg.repo}…`);
    $('setup-section').classList.add('hidden');
    $('app-content').classList.remove('hidden');
    $('refresh-btn').classList.remove('hidden');
    $('settings-btn').classList.remove('hidden');

    try {
      const [shoesRes, assignRes, actRes] = await Promise.all([
        ghFetchFile(PATHS.shoes, []),
        ghFetchFile(PATHS.assignments, {}),
        ghFetchFile(PATHS.activities, []),
      ]);
      state.shoes = Array.isArray(shoesRes.data) ? shoesRes.data : [];
      state.shoesSha = shoesRes.sha;
      state.assignments = assignRes.data && typeof assignRes.data === 'object' ? assignRes.data : {};
      state.assignmentsSha = assignRes.sha;
      const allActs = Array.isArray(actRes.data) ? actRes.data : [];
      state.runs = allActs.filter((a) => a && (a.type === 'Run' || a.sport_type === 'Run'));
      renderAll();
      setStatus(`Synced with ${cfg.repo}`);
    } catch (err) {
      console.error(err);
      setStatus('Sync error — check Settings');
      showToast(err.message || 'Failed to load from GitHub', 4500);
    }
  }

  function showSetup(allowCancel) {
    const cfg = getConfig();
    $('gh-repo').value = cfg.repo;
    $('gh-branch').value = cfg.branch || 'main';
    $('gh-token').value = cfg.token;
    $('setup-section').classList.remove('hidden');
    $('cancel-setup-btn').classList.toggle('hidden', !allowCancel);
    $('disconnect-btn').classList.toggle('hidden', !cfg.token);
    if (!allowCancel) {
      $('app-content').classList.add('hidden');
      $('refresh-btn').classList.add('hidden');
      $('settings-btn').classList.add('hidden');
    }
  }

  async function saveShoesToGitHub(message) {
    const newSha = await ghPutFile(PATHS.shoes, state.shoes, state.shoesSha, message);
    state.shoesSha = newSha;
  }

  async function saveAssignmentsToGitHub(message) {
    const sorted = {};
    for (const k of Object.keys(state.assignments).sort()) {
      sorted[k] = state.assignments[k];
    }
    const newSha = await ghPutFile(PATHS.assignments, sorted, state.assignmentsSha, message);
    state.assignmentsSha = newSha;
  }

  // Event listeners
  $('setup-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    saveConfig($('gh-token').value, $('gh-repo').value, $('gh-branch').value);
    await loadAllData();
  });

  $('settings-btn').addEventListener('click', () => showSetup(true));
  $('cancel-setup-btn').addEventListener('click', () => $('setup-section').classList.add('hidden'));
  $('disconnect-btn').addEventListener('click', () => {
    clearConfig();
    showSetup(false);
    setStatus('Disconnected');
    showToast('Credentials cleared');
  });
  $('refresh-btn').addEventListener('click', () => loadAllData());

  $('shoe-brand').addEventListener('change', (e) => {
    const isOther = e.target.value === 'Other';
    $('custom-brand-field').classList.toggle('hidden', !isOther);
    $('shoe-custom-brand').required = isOther;
  });

  $('add-shoe-form').addEventListener('submit', async (e) => {
    e.preventDefault();
    const rawBrand = $('shoe-brand').value;
    const brand = rawBrand === 'Other' ? $('shoe-custom-brand').value.trim() : rawBrand;
    const model = $('shoe-model').value.trim();
    if (!brand || !model) return;

    const btn = $('add-shoe-submit');
    btn.disabled = true;
    try {
      const name = `${brand} ${model}`.trim();
      const id = uniqueShoeId(slugify(name));
      const hasDefault = state.shoes.some((s) => s.is_default && (s.status || 'active') === 'active');
      const isDefault = $('shoe-default').checked || !hasDefault;
      if (isDefault) {
        state.shoes.forEach((s) => { s.is_default = false; });
      }
      const today = new Date().toISOString().slice(0, 10);
      state.shoes.push({
        id,
        brand,
        model,
        name,
        status: 'active',
        is_default: isDefault,
        initial_miles: Number($('shoe-initial').value || 0),
        max_miles: Number($('shoe-max').value || 400),
        acquired_date: today,
        retired_date: null,
        notes: $('shoe-notes').value.trim(),
      });
      await saveShoesToGitHub(`Add shoe: ${name}`);
      $('add-shoe-form').reset();
      $('custom-brand-field').classList.add('hidden');
      $('shoe-custom-brand').required = false;
      renderAll();
      showToast(`Added ${name}`);
    } catch (err) {
      console.error(err);
      showToast(err.message || 'Failed to add shoe', 4000);
      await loadAllData();
    } finally {
      btn.disabled = false;
    }
  });

  $('active-shoes-list').addEventListener('click', async (e) => {
    const btn = e.target.closest('button[data-action]');
    if (!btn) return;
    const action = btn.dataset.action;
    const sid = btn.dataset.id;
    const shoe = state.shoes.find((s) => String(s.id) === sid);
    if (!shoe) return;

    btn.disabled = true;
    try {
      if (action === 'set-default') {
        state.shoes.forEach((s) => { s.is_default = String(s.id) === sid; });
        await saveShoesToGitHub(`Set default shoe: ${shoe.name || sid}`);
        renderAll();
        showToast(`Default set to ${shoe.name || sid}`);
      } else if (action === 'retire') {
        if (!confirm(`Retire "${shoe.name || sid}"?`)) {
          btn.disabled = false;
          return;
        }
        shoe.status = 'retired';
        shoe.is_default = false;
        shoe.retired_date = new Date().toISOString().slice(0, 10);
        await saveShoesToGitHub(`Retire shoe: ${shoe.name || sid}`);
        renderAll();
        showToast(`Retired ${shoe.name || sid}`);
      }
    } catch (err) {
      console.error(err);
      showToast(err.message || 'Update failed', 4000);
      await loadAllData();
    }
  });

  $('recent-runs-list').addEventListener('change', async (e) => {
    const sel = e.target.closest('select[data-run-id]');
    if (!sel) return;
    const rid = sel.dataset.runId;
    const newShoeId = sel.value;
    const prevShoeId = state.assignments[rid] || '';

    if (newShoeId) {
      state.assignments[rid] = newShoeId;
    } else {
      delete state.assignments[rid];
    }
    renderShoes();
    sel.disabled = true;

    try {
      const shoe = state.shoes.find((s) => String(s.id) === newShoeId);
      const label = shoe ? shoe.name : 'unassigned';
      await saveAssignmentsToGitHub(`Assign run ${rid} -> ${label}`);
      showToast(`Saved: ${label}`);
    } catch (err) {
      console.error(err);
      if (prevShoeId) state.assignments[rid] = prevShoeId;
      else delete state.assignments[rid];
      sel.value = prevShoeId;
      renderShoes();
      showToast(err.message || 'Failed to save assignment', 4000);
    } finally {
      sel.disabled = false;
    }
  });

  $('show-more-runs-btn').addEventListener('click', () => {
    state.runsShown += 25;
    renderRuns();
  });

  // Boot
  loadAllData();
})();
