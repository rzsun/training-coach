(function () {
  var dataEl = document.getElementById("run-chart-data");
  var container = document.getElementById("run-pace-hr-chart");
  if (!dataEl || !container) return;

  var payload;
  try {
    payload = JSON.parse(dataEl.textContent || "{}");
  } catch (e) {
    return;
  }

  var pts = Array.isArray(payload.points) ? payload.points : [];
  var zones = payload.hr_zones || {};
  if (pts.length < 2) return;

  // Each point: [dist_mi, pace_min_per_mi, hr_bpm, elev_ft]
  var dists = pts.map(function (p) { return p[0]; });
  var paces = pts.map(function (p) { return p[1]; }).filter(function (v) { return v != null; });
  var hrs = pts.map(function (p) { return p[2]; }).filter(function (v) { return v != null; });
  var elevs = pts.map(function (p) { return p[3]; }).filter(function (v) { return v != null; });

  var hasPace = paces.length >= 2;
  var hasHr = hrs.length >= 2;
  var hasElev = elevs.length >= 2;
  if (!hasPace && !hasHr) return;

  var maxDist = Math.max.apply(null, dists);
  if (!(maxDist > 0)) return;

  function fmtPace(val) {
    if (val == null || !isFinite(val)) return "—";
    var totalSec = Math.round(val * 60);
    var m = Math.floor(totalSec / 60);
    var s = totalSec % 60;
    return m + ":" + (s < 10 ? "0" + s : String(s));
  }

  function hrZoneInfo(hr) {
    if (hr == null || !zones || !zones.z1_max) return null;
    if (hr <= zones.z1_max) return { code: "Z1", name: "Recovery", color: "#60a5fa" };
    if (hr <= zones.z2_max) return { code: "Z2", name: "Endurance", color: "#34d399" };
    if (hr <= zones.z3_max) return { code: "Z3", name: "Tempo", color: "#fbbf24" };
    if (hr <= zones.z4_max) return { code: "Z4", name: "Threshold", color: "#fb923c" };
    return { code: "Z5", name: "Anaerobic", color: "#f87171" };
  }

  // Compute robust Y bounds for pace (inverted: faster = smaller number = top)
  var pSorted = paces.slice().sort(function (a, b) { return a - b; });
  var pMin = hasPace ? pSorted[Math.floor(pSorted.length * 0.02)] : 6;
  var pMax = hasPace ? pSorted[Math.min(pSorted.length - 1, Math.ceil(pSorted.length * 0.98))] : 12;
  var pPad = Math.max(0.4, (pMax - pMin) * 0.15);
  var paceTop = Math.max(3.5, Math.floor((pMin - pPad) * 2) / 2);
  var paceBot = Math.min(20.0, Math.ceil((pMax + pPad) * 2) / 2);
  if (paceBot - paceTop < 1.5) {
    paceTop = Math.max(3.5, paceTop - 0.5);
    paceBot = paceTop + 2.0;
  }

  // Compute Y bounds for HR (bottom = lower HR, top = higher HR)
  var hrMinRaw = hasHr ? Math.min.apply(null, hrs) : 100;
  var hrMaxRaw = hasHr ? Math.max.apply(null, hrs) : 180;
  var hrMin = Math.floor((hrMinRaw - 8) / 10) * 10;
  var hrMax = Math.ceil((hrMaxRaw + 8) / 10) * 10;
  if (hrMax - hrMin < 30) {
    hrMin = Math.max(40, hrMin - 10);
    hrMax = hrMin + 40;
  }

  var elevMin = hasElev ? Math.min.apply(null, elevs) : 0;
  var elevMax = hasElev ? Math.max.apply(null, elevs) : 1;
  var elevSpan = Math.max(elevMax - elevMin, 20);

  // SVG coordinate system
  var W = 820;
  var H = 290;
  var padL = 56;
  var padR = 56;
  var padT = 18;
  var padB = 34;
  var plotW = W - padL - padR;
  var plotH = H - padT - padB;

  function xFor(dist) {
    return padL + (dist / maxDist) * plotW;
  }
  function yPace(p) {
    var clamped = Math.max(paceTop, Math.min(paceBot, p));
    return padT + ((clamped - paceTop) / (paceBot - paceTop)) * plotH;
  }
  function yHr(hr) {
    var clamped = Math.max(hrMin, Math.min(hrMax, hr));
    return padT + plotH - ((clamped - hrMin) / (hrMax - hrMin)) * plotH;
  }
  function yElev(e) {
    // Elevation fills bottom 20% of the chart
    var frac = (e - elevMin) / elevSpan;
    return padT + plotH - frac * (plotH * 0.20) - 4;
  }

  // Choose nice distance tick step
  var distStep = 0.5;
  if (maxDist <= 1.2) distStep = 0.2;
  else if (maxDist <= 3.0) distStep = 0.5;
  else if (maxDist <= 8.0) distStep = 1.0;
  else if (maxDist <= 16.0) distStep = 2.0;
  else distStep = 5.0;

  var svgParts = [];
  svgParts.push(
    '<svg class="run-ts-svg" viewBox="0 0 ' + W + ' ' + H + '" role="img" aria-label="Pace and Heart Rate over distance">'
  );

  // Clip path for plot area
  svgParts.push(
    '<defs><clipPath id="ts-plot-clip"><rect x="' + padL + '" y="' + padT + '" width="' + plotW + '" height="' + plotH + '"/></clipPath></defs>'
  );

  // HR Zone background bands (mapped to right HR axis)
  if (hasHr && zones && zones.z1_max && zones.z2_max && zones.z3_max && zones.z4_max) {
    var bandSpecs = [
      { code: "Z1", lo: 0, hi: zones.z1_max, color: "#60a5fa", op: 0.08 },
      { code: "Z2", lo: zones.z1_max, hi: zones.z2_max, color: "#34d399", op: 0.09 },
      { code: "Z3", lo: zones.z2_max, hi: zones.z3_max, color: "#fbbf24", op: 0.09 },
      { code: "Z4", lo: zones.z3_max, hi: zones.z4_max, color: "#fb923c", op: 0.09 },
      { code: "Z5", lo: zones.z4_max, hi: 300, color: "#f87171", op: 0.09 }
    ];
    svgParts.push('<g id="ts-hr-zones" clip-path="url(#ts-plot-clip)">');
    bandSpecs.forEach(function (b) {
      var lo = Math.max(b.lo, hrMin);
      var hi = Math.min(b.hi, hrMax);
      if (hi <= lo) return;
      var y1 = yHr(hi);
      var y2 = yHr(lo);
      var bh = y2 - y1;
      svgParts.push(
        '<rect x="' + padL + '" y="' + y1.toFixed(1) + '" width="' + plotW + '" height="' + bh.toFixed(1) + '" fill="' + b.color + '" fill-opacity="' + b.op + '"/>'
      );
      if (bh >= 16) {
        svgParts.push(
          '<text x="' + (padL + plotW - 6) + '" y="' + (y1 + 12).toFixed(1) + '" text-anchor="end" font-size="10" font-weight="600" fill="' + b.color + '" fill-opacity="0.75">' + b.code + '</text>'
        );
      }
    });
    // Zone boundary dashed lines
    [zones.z1_max, zones.z2_max, zones.z3_max, zones.z4_max].forEach(function (thr) {
      if (thr > hrMin && thr < hrMax) {
        var yt = yHr(thr).toFixed(1);
        svgParts.push(
          '<line x1="' + padL + '" y1="' + yt + '" x2="' + (padL + plotW) + '" y2="' + yt + '" stroke="var(--border)" stroke-dasharray="3 3" stroke-width="1"/>'
        );
      }
    });
    svgParts.push('</g>');
  }

  // Subtle vertical grid lines at distance ticks
  for (var d = 0; d <= maxDist + 1e-6; d += distStep) {
    var gx = xFor(d).toFixed(1);
    svgParts.push(
      '<line x1="' + gx + '" y1="' + padT + '" x2="' + gx + '" y2="' + (padT + plotH) + '" stroke="var(--border)" stroke-opacity="0.45" stroke-width="1"/>'
    );
    var lbl = d.toFixed(distStep < 1 ? 1 : 0) + " mi";
    svgParts.push(
      '<text x="' + gx + '" y="' + (padT + plotH + 18) + '" text-anchor="middle" font-size="11" fill="var(--muted)">' + lbl + '</text>'
    );
  }

  // Elevation shading at bottom
  if (hasElev) {
    var elevPts = [];
    var firstX = null;
    var lastX = null;
    for (var i = 0; i < pts.length; i++) {
      if (pts[i][3] == null) continue;
      var ex = xFor(pts[i][0]);
      var ey = yElev(pts[i][3]);
      if (firstX === null) firstX = ex;
      lastX = ex;
      elevPts.push(ex.toFixed(1) + "," + ey.toFixed(1));
    }
    if (elevPts.length >= 2) {
      var baseY = (padT + plotH).toFixed(1);
      var areaD = "M" + firstX.toFixed(1) + "," + baseY + " L" + elevPts.join(" L") + " L" + lastX.toFixed(1) + "," + baseY + " Z";
      svgParts.push(
        '<path id="ts-elev-path" d="' + areaD + '" fill="var(--muted)" fill-opacity="0.14" clip-path="url(#ts-plot-clip)"/>'
      );
    }
  }

  // Helper to build segmented path (breaks on nulls)
  function buildPath(valIdx, yFn) {
    var segs = [];
    var cur = [];
    for (var i = 0; i < pts.length; i++) {
      var v = pts[i][valIdx];
      if (v == null) {
        if (cur.length >= 2) segs.push("M" + cur.join(" L"));
        cur = [];
      } else {
        cur.push(xFor(pts[i][0]).toFixed(1) + "," + yFn(v).toFixed(1));
      }
    }
    if (cur.length >= 2) segs.push("M" + cur.join(" L"));
    return segs.join(" ");
  }

  // Pace line (left axis, sky blue)
  if (hasPace) {
    var paceD = buildPath(1, yPace);
    svgParts.push(
      '<path id="ts-pace-path" d="' + paceD + '" fill="none" stroke="var(--ts-pace)" stroke-width="1.9" stroke-linejoin="round" stroke-linecap="round" clip-path="url(#ts-plot-clip)"/>'
    );
  }

  // HR line (right axis, crimson/rose)
  if (hasHr) {
    var hrD = buildPath(2, yHr);
    svgParts.push(
      '<path id="ts-hr-path" d="' + hrD + '" fill="none" stroke="var(--ts-hr)" stroke-width="1.9" stroke-linejoin="round" stroke-linecap="round" clip-path="url(#ts-plot-clip)"/>'
    );
  }

  // Axes borders
  svgParts.push(
    '<line x1="' + padL + '" y1="' + padT + '" x2="' + padL + '" y2="' + (padT + plotH) + '" stroke="var(--border)" stroke-width="1"/>'
  );
  svgParts.push(
    '<line x1="' + (padL + plotW) + '" y1="' + padT + '" x2="' + (padL + plotW) + '" y2="' + (padT + plotH) + '" stroke="var(--border)" stroke-width="1"/>'
  );
  svgParts.push(
    '<line x1="' + padL + '" y1="' + (padT + plotH) + '" x2="' + (padL + plotW) + '" y2="' + (padT + plotH) + '" stroke="var(--border)" stroke-width="1"/>'
  );

  // Left Y-axis ticks (Pace)
  if (hasPace) {
    svgParts.push('<g id="ts-pace-axis">');
    var pTicks = 4;
    for (var t = 0; t <= pTicks; t++) {
      var pv = paceTop + (t / pTicks) * (paceBot - paceTop);
      var py = yPace(pv).toFixed(1);
      svgParts.push(
        '<text x="' + (padL - 8) + '" y="' + (parseFloat(py) + 4).toFixed(1) + '" text-anchor="end" font-size="11" fill="var(--ts-pace)">' + fmtPace(pv) + '</text>'
      );
    }
    svgParts.push('</g>');
  }

  // Right Y-axis ticks (HR)
  if (hasHr) {
    svgParts.push('<g id="ts-hr-axis">');
    var hTicks = 4;
    for (var t2 = 0; t2 <= hTicks; t2++) {
      var hv = Math.round(hrMin + (t2 / hTicks) * (hrMax - hrMin));
      var hy = yHr(hv).toFixed(1);
      svgParts.push(
        '<text x="' + (padL + plotW + 8) + '" y="' + (parseFloat(hy) + 4).toFixed(1) + '" text-anchor="start" font-size="11" fill="var(--ts-hr)">' + hv + '</text>'
      );
    }
    svgParts.push('</g>');
  }

  // Interactive hover crosshair & dots
  svgParts.push(
    '<g id="ts-hover" style="display:none;pointer-events:none;">' +
      '<line id="ts-crosshair" x1="0" y1="' + padT + '" x2="0" y2="' + (padT + plotH) + '" stroke="var(--text)" stroke-opacity="0.35" stroke-width="1" stroke-dasharray="3 2"/>' +
      '<circle id="ts-dot-pace" r="4" fill="var(--ts-pace)" stroke="var(--surface)" stroke-width="1.5" style="display:none;"/>' +
      '<circle id="ts-dot-hr" r="4" fill="var(--ts-hr)" stroke="var(--surface)" stroke-width="1.5" style="display:none;"/>' +
    '</g>'
  );

  // Transparent overlay for mouse/touch events
  svgParts.push(
    '<rect id="ts-hit" x="' + padL + '" y="' + padT + '" width="' + plotW + '" height="' + plotH + '" fill="transparent" style="cursor:crosshair;"/>'
  );

  svgParts.push('</svg>');

  var legendHtml =
    '<div class="ts-bar">' +
      '<div class="ts-legend" id="ts-legend">' +
        (hasPace ? '<button type="button" class="ts-legend-btn" data-series="pace" aria-pressed="true"><span class="ts-swatch ts-swatch-pace"></span>Pace (min/mi)</button>' : '') +
        (hasHr ? '<button type="button" class="ts-legend-btn" data-series="hr" aria-pressed="true"><span class="ts-swatch ts-swatch-hr"></span>Heart Rate (bpm)</button>' : '') +
        (hasElev ? '<button type="button" class="ts-legend-btn" data-series="elev" aria-pressed="true"><span class="ts-swatch ts-swatch-elev"></span>Elevation</button>' : '') +
      '</div>' +
      '<div class="ts-readout" id="ts-readout">Hover or drag to inspect</div>' +
    '</div>';

  container.innerHTML = legendHtml + '<div class="chart-wrap">' + svgParts.join("") + '</div>';

  var visible = { pace: hasPace, hr: hasHr, elev: hasElev };
  var pacePath = document.getElementById("ts-pace-path");
  var paceAxis = document.getElementById("ts-pace-axis");
  var hrPath = document.getElementById("ts-hr-path");
  var hrAxis = document.getElementById("ts-hr-axis");
  var hrZonesG = document.getElementById("ts-hr-zones");
  var elevPath = document.getElementById("ts-elev-path");

  function applyVisibility() {
    if (pacePath) pacePath.style.display = visible.pace ? "" : "none";
    if (paceAxis) paceAxis.style.display = visible.pace ? "" : "none";
    if (hrPath) hrPath.style.display = visible.hr ? "" : "none";
    if (hrAxis) hrAxis.style.display = visible.hr ? "" : "none";
    if (hrZonesG) hrZonesG.style.display = visible.hr ? "" : "none";
    if (elevPath) elevPath.style.display = visible.elev ? "" : "none";
  }

  var legendBtns = container.querySelectorAll(".ts-legend-btn");
  for (var b = 0; b < legendBtns.length; b++) {
    legendBtns[b].addEventListener("click", function () {
      var key = this.getAttribute("data-series");
      visible[key] = !visible[key];
      this.setAttribute("aria-pressed", visible[key] ? "true" : "false");
      this.classList.toggle("is-hidden", !visible[key]);
      applyVisibility();
    });
  }

  var svgEl = container.querySelector("svg");
  var hitEl = document.getElementById("ts-hit");
  var hoverG = document.getElementById("ts-hover");
  var crossEl = document.getElementById("ts-crosshair");
  var dotPace = document.getElementById("ts-dot-pace");
  var dotHr = document.getElementById("ts-dot-hr");
  var readoutEl = document.getElementById("ts-readout");

  function updateHover(clientX) {
    var rect = svgEl.getBoundingClientRect();
    var svgX = ((clientX - rect.left) / rect.width) * W;
    var dist = ((svgX - padL) / plotW) * maxDist;
    dist = Math.max(0, Math.min(maxDist, dist));

    // Binary search nearest point by distance
    var lo = 0, hi = pts.length - 1;
    while (lo < hi) {
      var mid = (lo + hi) >> 1;
      if (pts[mid][0] < dist) lo = mid + 1;
      else hi = mid;
    }
    var idx = lo;
    if (idx > 0 && Math.abs(pts[idx - 1][0] - dist) < Math.abs(pts[idx][0] - dist)) {
      idx = idx - 1;
    }
    var pt = pts[idx];
    var px = xFor(pt[0]);

    hoverG.style.display = "";
    crossEl.setAttribute("x1", px.toFixed(1));
    crossEl.setAttribute("x2", px.toFixed(1));

    if (visible.pace && pt[1] != null) {
      dotPace.setAttribute("cx", px.toFixed(1));
      dotPace.setAttribute("cy", yPace(pt[1]).toFixed(1));
      dotPace.style.display = "";
    } else {
      dotPace.style.display = "none";
    }

    if (visible.hr && pt[2] != null) {
      dotHr.setAttribute("cx", px.toFixed(1));
      dotHr.setAttribute("cy", yHr(pt[2]).toFixed(1));
      dotHr.style.display = "";
    } else {
      dotHr.style.display = "none";
    }

    var parts = ['<strong>' + pt[0].toFixed(2) + ' mi</strong>'];
    if (visible.pace && pt[1] != null) {
      parts.push('<span style="color:var(--ts-pace);font-weight:600;">' + fmtPace(pt[1]) + '/mi</span>');
    }
    if (visible.hr && pt[2] != null) {
      var z = hrZoneInfo(pt[2]);
      var zTag = z ? ' <span class="ts-zone-pill" style="background:' + z.color + '22;color:' + z.color + ';">' + z.code + '</span>' : '';
      parts.push('<span style="color:var(--ts-hr);font-weight:600;">' + pt[2] + ' bpm</span>' + zTag);
    }
    if (visible.elev && pt[3] != null) {
      parts.push('<span style="color:var(--muted);">' + pt[3] + ' ft</span>');
    }
    readoutEl.innerHTML = parts.join(' &middot; ');
  }

  function clearHover() {
    hoverG.style.display = "none";
    readoutEl.textContent = "Hover or drag to inspect";
  }

  hitEl.addEventListener("mousemove", function (e) { updateHover(e.clientX); });
  hitEl.addEventListener("mouseleave", clearHover);
  hitEl.addEventListener("touchstart", function (e) {
    if (e.touches && e.touches[0]) updateHover(e.touches[0].clientX);
  }, { passive: true });
  hitEl.addEventListener("touchmove", function (e) {
    if (e.touches && e.touches[0]) updateHover(e.touches[0].clientX);
  }, { passive: true });
})();
