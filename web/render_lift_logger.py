"""Render the zero-server Log Lifts PWA page (lifts/log.html).

Contains ZERO baked-in personal data. On first open (if not already configured
in Shoes), prompts for a GitHub PAT + repo, stored in localStorage, and reads/
writes data/strength/strength_log.json directly via the GitHub Contents API.
"""

from __future__ import annotations

from datetime import datetime

from .formatting import render_pwa_head, render_topbar


def render_lift_logger_page() -> str:
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  {render_pwa_head(root="../")}
  <title>Log Lifts — Training Coach</title>
  <script>(function(){{var t=localStorage.getItem('theme');if(t)document.documentElement.setAttribute('data-theme',t);}})();</script>
  <link rel="stylesheet" href="../assets/style.css">
  <script src="../assets/theme.js" defer></script>
  <script src="../assets/lift_logger.js" defer></script>
</head>
<body class="lift-logger-body">
  <div class="container">
    {render_topbar("lifts", root="../", is_detail=True)}

    <header class="hero">
      <div class="hero-header">
        <h1>Log Lifts</h1>
        <span id="sync-status" class="badge badge-neutral">Not connected</span>
      </div>
      <div class="stat-sub">Log reps, edit weights, add/remove sets, and jot down how each set felt. Syncs directly to GitHub.</div>
    </header>

    <!-- First-run GitHub PAT Setup (shared with Shoes) -->
    <section id="setup-card" class="section hidden">
      <h2>Connect to GitHub</h2>
      <p class="stat-sub" style="margin-bottom:14px;">
        Uses the same fine-grained GitHub PAT as Shoes (scoped to <code>training-coach-data</code> with <strong>Contents: Read and write</strong>). Stored only in this device&rsquo;s <code>localStorage</code>.
      </p>
      <form id="setup-form">
        <div class="form-grid">
          <div class="form-field">
            <label for="cfg-repo">GitHub Repo (owner/repo)</label>
            <input id="cfg-repo" class="form-input" type="text" placeholder="username/training-coach-data" required autocomplete="off" autocapitalize="off">
          </div>
          <div class="form-field">
            <label for="cfg-branch">Branch</label>
            <input id="cfg-branch" class="form-input" type="text" value="main" required autocomplete="off" autocapitalize="off">
          </div>
          <div class="form-field" style="grid-column: 1 / -1;">
            <label for="cfg-token">Fine-Grained Personal Access Token</label>
            <input id="cfg-token" class="form-input" type="password" placeholder="github_pat_..." required autocomplete="off">
          </div>
        </div>
        <div style="margin-top:14px;display:flex;gap:8px;flex-wrap:wrap;">
          <button type="submit" class="btn btn-primary">Connect &amp; Load Lifts</button>
        </div>
      </form>
    </section>

    <!-- Main Logger UI -->
    <div id="app-content" class="hidden">
      <section class="section" style="padding:14px 16px;">
        <div class="lift-session-bar">
          <div class="form-field" style="flex:1;min-width:180px;">
            <label for="session-select">Workout Block</label>
            <select id="session-select" class="form-select"></select>
          </div>
          <div style="display:flex;gap:6px;align-items:flex-end;">
            <button id="btn-refresh" class="btn btn-sm" type="button">↻ Refresh</button>
            <button id="btn-settings" class="btn btn-sm" type="button">⚙</button>
          </div>
        </div>
        <div id="session-meta" class="stat-sub" style="margin-top:8px;"></div>
      </section>

      <div id="exercise-groups" class="lift-groups"></div>

      <section class="section" style="padding:14px 16px;">
        <div class="form-field">
          <label for="session-notes">Session Notes</label>
          <input id="session-notes" class="form-input" type="text" placeholder="Overall session notes (energy, soreness, etc.)">
        </div>
      </section>
    </div>

    <div class="footer">Generated {datetime.now().strftime("%Y-%m-%d %H:%M")}</div>
  </div>

  <!-- Sticky Save Bar -->
  <div id="save-bar" class="save-bar hidden">
    <div class="save-bar-inner">
      <span id="save-bar-text" class="save-bar-text">Unsaved changes</span>
      <div style="display:flex;gap:8px;">
        <button id="btn-discard" class="btn btn-sm" type="button">Discard</button>
        <button id="btn-save" class="btn btn-primary btn-sm" type="button">Save to GitHub</button>
      </div>
    </div>
  </div>

  <div id="toast" class="toast" role="status" aria-live="polite"></div>
</body>
</html>
"""
