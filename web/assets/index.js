document.addEventListener("DOMContentLoaded", () => {
  const input = document.getElementById("run-search");
  const cards = Array.from(document.querySelectorAll(".run-card"));
  let visibleWeeks = null;

  function applyRunFilters() {
    const q = input ? input.value.trim().toLowerCase() : "";
    cards.forEach((c) => {
      const inRange = !visibleWeeks || visibleWeeks.has(c.dataset.week);
      const inSearch = !q || c.dataset.search.includes(q);
      c.style.display = inRange && inSearch ? "block" : "none";
    });
  }

  if (input) {
    input.addEventListener("input", applyRunFilters);
  }

  const dataEl = document.getElementById("weekly-mileage-data");
  const selectEl = document.getElementById("weekly-range");
  const chartEl = document.getElementById("weekly-chart");
  const summaryEl = document.getElementById("weekly-summary");
  if (!dataEl || !selectEl || !chartEl) return;

  let allWeeks;
  try {
    allWeeks = JSON.parse(dataEl.textContent);
  } catch (e) {
    return;
  }
  if (!Array.isArray(allWeeks) || allWeeks.length === 0) return;

  function sliceWeeks(rangeVal) {
    const n = allWeeks.length;
    if (rangeVal === "3m") return allWeeks.slice(Math.max(0, n - 12));
    if (rangeVal === "6m") return allWeeks.slice(Math.max(0, n - 26));
    if (rangeVal === "1y") return allWeeks.slice(Math.max(0, n - 52));
    if (rangeVal === "all") return allWeeks;
    if (/^\d{4}$/.test(rangeVal)) {
      return allWeeks.filter((w) => w[0].startsWith(rangeVal + "-"));
    }
    return allWeeks.slice(Math.max(0, n - 12));
  }

  function scrollToWeek(wk) {
    const matches = cards.filter(
      (c) => c.dataset.week === wk && c.style.display !== "none"
    );
    if (!matches.length) return;
    matches[0].scrollIntoView({ behavior: "smooth", block: "center" });
    matches.forEach((c) => {
      c.classList.remove("run-card-flash");
      void c.offsetWidth;
      c.classList.add("run-card-flash");
    });
  }

  function renderChart(rangeVal) {
    const slice = sliceWeeks(rangeVal);
    visibleWeeks = new Set(slice.map((w) => w[0]));
    applyRunFilters();

    if (!slice.length) {
      chartEl.innerHTML = '<div class="muted" style="font-size:13px;">No runs in this range.</div>';
      if (summaryEl) summaryEl.textContent = "";
      return;
    }

    const totalMi = slice.reduce((acc, w) => acc + w[1], 0);
    const avgMi = totalMi / slice.length;
    if (summaryEl) {
      summaryEl.textContent = `${totalMi.toFixed(1)} mi total · ${avgMi.toFixed(1)} mi/wk avg (${slice.length} wks)`;
    }

    const maxMi = Math.max(...slice.map((w) => w[1]), 1.0);
    const wSvg = 760;
    const hSvg = 155;
    const padL = 12, padR = 12, padT = 22, padB = 26;
    const chartW = wSvg - padL - padR;
    const chartH = hSvg - padT - padB;
    const n = slice.length;
    const slot = chartW / Math.max(n, 1);
    const barW = Math.max(2, Math.min(42, slot * 0.68));
    const showValLabels = n <= 16;
    const labelStep = n <= 14 ? 1 : n <= 30 ? 3 : n <= 60 ? 6 : Math.ceil(n / 10);
    const latestWk = allWeeks[allWeeks.length - 1][0];

    const parts = [];
    for (let i = 0; i < n; i++) {
      const [wk, mi] = slice[i];
      const bh = mi > 0 ? Math.max((mi / maxMi) * chartH, 2) : 0;
      const x = padL + i * slot + (slot - barW) / 2;
      const y = padT + chartH - bh;
      const fill = wk === latestWk ? "var(--blue-light)" : "var(--blue)";
      const rx = barW >= 6 ? 4 : 1;
      const gAttrs = mi > 0 ? ` class="week-bar" data-week="${wk}"` : "";
      const hitRect =
        mi > 0
          ? `<rect x="${(padL + i * slot).toFixed(1)}" y="${padT}" width="${slot.toFixed(1)}" height="${chartH + padB}" fill="transparent"></rect>`
          : "";

      parts.push(
        `<g${gAttrs}><title>Week of ${wk}: ${mi.toFixed(1)} mi${mi > 0 ? " (click to jump)" : ""}</title>` +
          hitRect +
          (bh > 0
            ? `<rect class="week-bar-rect" x="${x.toFixed(1)}" y="${y.toFixed(1)}" width="${barW.toFixed(1)}" height="${bh.toFixed(1)}" rx="${rx}" fill="${fill}" opacity="0.9"></rect>`
            : `<rect x="${x.toFixed(1)}" y="${(padT + chartH - 1).toFixed(1)}" width="${barW.toFixed(1)}" height="1" fill="var(--border)"></rect>`) +
          (showValLabels
            ? `<text x="${(x + barW / 2).toFixed(1)}" y="${(mi > 0 ? y - 6 : padT + chartH - 6).toFixed(1)}" text-anchor="middle" font-size="11" fill="${mi > 0 ? "var(--text)" : "var(--muted)"}" font-weight="${mi > 0 ? "600" : "400"}">${mi > 0 ? mi.toFixed(1) : "0"}</text>`
            : "") +
          (i % labelStep === 0 || i === n - 1
            ? `<text x="${(x + barW / 2).toFixed(1)}" y="${hSvg - 6}" text-anchor="middle" font-size="10" fill="var(--muted)">${n > 60 ? wk.slice(0, 7) : wk.slice(5)}</text>`
            : "") +
          `</g>`
      );
    }

    chartEl.innerHTML =
      `<div class="chart-wrap">` +
      `<svg viewBox="0 0 ${wSvg} ${hSvg}" width="100%" height="${hSvg}" role="img" aria-label="Weekly mileage">` +
      parts.join("") +
      `</svg></div>`;

    chartEl.querySelectorAll(".week-bar").forEach((g) => {
      g.addEventListener("click", () => scrollToWeek(g.dataset.week));
    });
  }

  selectEl.addEventListener("change", () => renderChart(selectEl.value));
  renderChart(selectEl.value);
});
