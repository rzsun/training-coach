"""Render the zero-server Shoes tracker page (shoes.html).

Contains ZERO baked-in personal data. On first open, the page prompts for a
fine-grained GitHub PAT + repository (stored in localStorage) and reads/writes
data/shoes/shoes.json, data/shoes/assignments.json, and data/runs/activities.json
directly via the GitHub Contents API.
"""

from __future__ import annotations

from .formatting import render_pwa_head, render_topbar

SHOE_BRANDS = [
    "Nike",
    "ASICS",
    "Brooks",
    "Hoka",
    "Saucony",
    "New Balance",
    "Adidas",
    "On",
    "Altra",
    "Mizuno",
    "Puma",
    "Salomon",
    "Topo Athletic",
    "Under Armour",
    "Reebok",
    "Craft",
    "Diadora",
    "Karhu",
    "Norda",
    "Mount to Coast",
    "Other",
]


def render_shoes_page() -> str:
    """Render the self-contained shoes.html page."""
    brand_opts = "\n              ".join(
        f'<option value="{b}">{b}</option>' for b in SHOE_BRANDS
    )
    return f"""<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  {render_pwa_head(root="")}
  <title>Shoes — Training Coach</title>
  <script>(function(){{var t=localStorage.getItem('theme');if(t)document.documentElement.setAttribute('data-theme',t);}})();</script>
  <link rel="stylesheet" href="assets/style.css">
  <script src="assets/theme.js" defer></script>
  <script src="assets/shoes.js" defer></script>
</head>
<body>
  <div class="container">
    {render_topbar("runs", root="", is_detail=True)}

    <header class="hero">
      <div class="hero-header">
        <div>
          <h1>Shoe Rotation</h1>
          <div class="stat-sub" id="sync-status">Zero-server tracker backed by GitHub</div>
        </div>
        <div style="display:flex;gap:8px;align-items:center;">
          <button type="button" id="refresh-btn" class="btn btn-sm hidden">↻ Refresh</button>
          <button type="button" id="settings-btn" class="btn btn-sm hidden">⚙ Settings</button>
        </div>
      </div>
    </header>

    <section class="section" id="setup-section">
      <h2>Connect GitHub Data Repo</h2>
      <p class="stat-sub" style="margin-bottom:14px;">
        Enter a fine-grained GitHub Personal Access Token scoped only to your private data repo
        (<strong>Contents: Read and write</strong>). Stored locally in your browser only.
      </p>
      <form id="setup-form">
        <div class="form-grid">
          <div class="form-field">
            <label for="gh-repo">Repository (owner/repo)</label>
            <input id="gh-repo" class="form-input" type="text" required placeholder="username/training-coach-data" autocomplete="off" autocapitalize="none" spellcheck="false">
          </div>
          <div class="form-field">
            <label for="gh-branch">Branch</label>
            <input id="gh-branch" class="form-input" type="text" value="main" placeholder="main" autocomplete="off" autocapitalize="none">
          </div>
        </div>
        <div class="form-field" style="margin-top:12px;">
          <label for="gh-token">Fine-Grained GitHub PAT</label>
          <input id="gh-token" class="form-input" type="password" required placeholder="github_pat_..." autocomplete="off">
        </div>
        <div style="display:flex;gap:8px;margin-top:14px;flex-wrap:wrap;">
          <button type="submit" class="btn btn-primary">Connect &amp; Load Shoes</button>
          <button type="button" id="cancel-setup-btn" class="btn hidden">Cancel</button>
          <button type="button" id="disconnect-btn" class="btn btn-danger hidden">Disconnect</button>
        </div>
      </form>
    </section>

    <div id="app-content" class="hidden">
      <section class="section" id="active-shoes-section">
        <div class="section-head">
          <h2 style="margin:0;">Active Shoes</h2>
          <span class="stat-sub" id="active-shoes-count"></span>
        </div>
        <div id="active-shoes-list" class="shoe-list"></div>
      </section>

      <section class="section" id="recent-runs-section">
        <div class="section-head">
          <div>
            <h2 style="margin:0;">Recent Runs</h2>
            <div class="stat-sub">Change a run's shoe to save immediately</div>
          </div>
          <span class="stat-sub" id="recent-runs-count"></span>
        </div>
        <div id="recent-runs-list" class="shoe-list"></div>
        <div style="margin-top:12px;text-align:center;">
          <button type="button" id="show-more-runs-btn" class="btn btn-sm hidden">Show More Runs</button>
        </div>
      </section>

      <section class="section" id="add-shoe-section">
        <h2>Add New Shoe</h2>
        <form id="add-shoe-form">
          <div class="form-grid">
            <div class="form-field">
              <label for="shoe-brand">Brand</label>
              <select id="shoe-brand" class="form-select" required>
                <option value="" disabled selected>Select brand…</option>
                {brand_opts}
              </select>
            </div>
            <div class="form-field hidden" id="custom-brand-field">
              <label for="shoe-custom-brand">Custom Brand</label>
              <input id="shoe-custom-brand" class="form-input" type="text" placeholder="Enter brand name">
            </div>
            <div class="form-field">
              <label for="shoe-model">Model</label>
              <input id="shoe-model" class="form-input" type="text" required placeholder="e.g. Pegasus 41, Superblast 2">
            </div>
            <div class="form-field">
              <label for="shoe-initial">Initial Miles</label>
              <input id="shoe-initial" class="form-input" type="number" step="0.1" min="0" value="0">
            </div>
            <div class="form-field">
              <label for="shoe-max">Max Miles</label>
              <input id="shoe-max" class="form-input" type="number" step="10" min="50" value="400">
            </div>
          </div>
          <div class="form-field" style="margin-top:12px;">
            <label for="shoe-notes">Notes (optional)</label>
            <input id="shoe-notes" class="form-input" type="text" placeholder="e.g. Daily trainer, tempo &amp; race day">
          </div>
          <label class="form-check" style="margin-top:8px;">
            <input id="shoe-default" type="checkbox">
            <span>Set as default shoe for new runs</span>
          </label>
          <div style="margin-top:12px;">
            <button type="submit" id="add-shoe-submit" class="btn btn-primary">Add Shoe</button>
          </div>
        </form>
      </section>

      <section class="section hidden" id="retired-shoes-section">
        <details>
          <summary style="cursor:pointer;font-weight:700;font-size:16px;">
            Retired Shoes (<span id="retired-shoes-count">0</span>)
          </summary>
          <div id="retired-shoes-list" class="shoe-list" style="margin-top:12px;"></div>
        </details>
      </section>
    </div>

    <div id="toast" class="toast" role="status" aria-live="polite"></div>
  </div>
</body>
</html>
"""
