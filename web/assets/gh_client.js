(function () {
  'use strict';

  const STORAGE_KEYS = {
    token: 'hc_gh_token',
    repo: 'hc_gh_repo',
    branch: 'hc_gh_branch',
  };

  const $ = (id) => document.getElementById(id);

  function escHtml(str) {
    return String(str == null ? '' : str)
      .replace(/&/g, '&amp;')
      .replace(/</g, '&lt;')
      .replace(/>/g, '&gt;')
      .replace(/"/g, '&quot;')
      .replace(/'/g, '&#39;');
  }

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
    localStorage.setItem(
      STORAGE_KEYS.repo,
      repo.trim().replace(/^https?:\/\/github\.com\//i, '').replace(/\.git$/i, '')
    );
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
    for (let i = 0; i < bytes.length; i++) {
      bytes[i] = bin.charCodeAt(i);
    }
    return new TextDecoder().decode(bytes);
  }

  function _ghHeaders(token, withContentType) {
    const h = {
      Authorization: `Bearer ${token}`,
      Accept: 'application/vnd.github+json',
      'X-GitHub-Api-Version': '2022-11-28',
    };
    if (withContentType) h['Content-Type'] = 'application/json';
    return h;
  }

  /**
   * Fetch a JSON file from the configured GitHub repo.
   * If `defaultValue` is provided (not undefined) and the file returns 404,
   * returns `{ data: defaultValue, sha: null }`. Handles >1MB files via Git Blobs API.
   */
  async function ghFetchJson(path, defaultValue) {
    const cfg = getConfig();
    const url = `https://api.github.com/repos/${cfg.repo}/contents/${path}?ref=${encodeURIComponent(cfg.branch)}`;
    const res = await fetch(url, {
      headers: _ghHeaders(cfg.token, false),
      cache: 'no-store',
    });

    if (res.status === 404 && defaultValue !== undefined) {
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
      const blobRes = await fetch(meta.git_url, {
        headers: _ghHeaders(cfg.token, false),
        cache: 'no-store',
      });
      if (!blobRes.ok) throw new Error(`GitHub ${blobRes.status} reading blob for ${path}`);
      const blob = await blobRes.json();
      text = decodeBase64Utf8(blob.content || '');
    } else if (defaultValue !== undefined) {
      return { data: defaultValue, sha: meta.sha || null };
    } else {
      text = decodeBase64Utf8(meta.content || '');
    }

    return { data: JSON.parse(text), sha: meta.sha || null };
  }

  /**
   * Write a JSON object to the configured GitHub repo via Contents API.
   * Returns the new blob SHA (or null).
   */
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
      headers: _ghHeaders(cfg.token, true),
      body: JSON.stringify(body),
    });

    if (!res.ok) {
      const errText = await res.text();
      throw new Error(`GitHub ${res.status} writing ${path}: ${errText.slice(0, 160)}`);
    }
    const out = await res.json();
    return out.content && out.content.sha ? out.content.sha : null;
  }

  function populateSetupForm(repoId, branchId, tokenId) {
    const cfg = getConfig();
    $(repoId).value = cfg.repo || '';
    $(branchId).value = cfg.branch || 'main';
    $(tokenId).value = cfg.token || '';
    return cfg;
  }

  window.HC = {
    STORAGE_KEYS,
    $,
    escHtml,
    showToast,
    setStatus,
    getConfig,
    saveConfig,
    clearConfig,
    populateSetupForm,
    encodeBase64Utf8,
    decodeBase64Utf8,
    ghFetchJson,
    ghPutJson,
  };
})();
