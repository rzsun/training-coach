(function () {
  var dataEl = document.getElementById("dashboard-data");
  if (!dataEl) return;

  var data;
  try {
    data = JSON.parse(dataEl.textContent || "{}");
  } catch (e) {
    return;
  }

  var runsByDate = data.runsByDate || {};
  var liftsByDate = data.liftsByDate || {};
  var briefingsByDate = data.briefingsByDate || {};
  var todayIso = data.today || new Date().toISOString().slice(0, 10);
  var selectedDate = data.defaultBriefingDate || todayIso;

  var gridEl = document.getElementById("cal-grid");
  var monthLabelEl = document.getElementById("cal-month-label");
  var prevBtn = document.getElementById("cal-prev");
  var nextBtn = document.getElementById("cal-next");
  var todayBtn = document.getElementById("cal-today");
  var selectEl = document.getElementById("briefing-date-select");
  var subtitleEl = document.getElementById("briefing-subtitle");
  var scorecardHeadingEl = document.getElementById("scorecard-heading");
  var scorecardListEl = document.getElementById("scorecard-list");
  var notesListEl = document.getElementById("notes-list");
  var recapListEl = document.getElementById("recap-list");

  var initParts = (todayIso || selectedDate).split("-").map(Number);
  var viewYear = initParts[0] || new Date().getFullYear();
  var viewMonth = (initParts[1] || 1) - 1; // 0-indexed

  var monthNames = [
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November", "December"
  ];

  function pad(n) {
    return n < 10 ? "0" + n : String(n);
  }

  function renderBriefing(dateIso) {
    var b = briefingsByDate[dateIso];
    if (!b) return;
    selectedDate = dateIso;
    if (selectEl && selectEl.value !== dateIso) {
      selectEl.value = dateIso;
    }
    if (subtitleEl) {
      subtitleEl.textContent = "Showing " + dateIso;
    }
    if (scorecardHeadingEl) {
      scorecardHeadingEl.textContent =
        "📊 Weekly Scorecard" + (b.scorecard_meta ? " (" + b.scorecard_meta + ")" : "");
    }
    if (scorecardListEl) {
      scorecardListEl.innerHTML = (b.scorecard && b.scorecard.length)
        ? b.scorecard.map(function (x) { return "<li>" + x + "</li>"; }).join("")
        : "<li class='muted'>No scorecard available.</li>";
    }
    if (notesListEl) {
      notesListEl.innerHTML = (b.notes && b.notes.length)
        ? b.notes.map(function (x) { return "<li>" + x + "</li>"; }).join("")
        : "<li class='muted'>No coaching notes for this date.</li>";
    }
    if (recapListEl) {
      recapListEl.innerHTML = (b.recap && b.recap.length)
        ? b.recap.map(function (x) { return "<li>" + x + "</li>"; }).join("")
        : "<li class='muted'>No weekly recap items yet.</li>";
    }
    renderCalendar();
  }

  function renderCalendar() {
    if (!gridEl) return;
    if (monthLabelEl) {
      monthLabelEl.textContent = monthNames[viewMonth] + " " + viewYear;
    }

    var firstDay = new Date(viewYear, viewMonth, 1);
    var startOffset = (firstDay.getDay() + 6) % 7; // Monday = 0
    var daysInMonth = new Date(viewYear, viewMonth + 1, 0).getDate();
    var totalCells = Math.ceil((startOffset + daysInMonth) / 7) * 7;

    var html = [];
    for (var i = 0; i < totalCells; i++) {
      var dayNum = i - startOffset + 1;
      var cellDate = new Date(viewYear, viewMonth, dayNum);
      var cellYear = cellDate.getFullYear();
      var cellMonth = cellDate.getMonth();
      var cellDay = cellDate.getDate();
      var isOutside = cellMonth !== viewMonth;
      var iso = cellYear + "-" + pad(cellMonth + 1) + "-" + pad(cellDay);
      var runs = runsByDate[iso] || [];
      var lifts = liftsByDate[iso] || [];
      var hasBriefing = Boolean(briefingsByDate[iso]);

      var classes = ["cal-day"];
      if (isOutside) classes.push("cal-day-outside");
      if (iso === todayIso) classes.push("cal-day-today");
      if (iso === selectedDate) classes.push("cal-day-selected");
      if (hasBriefing) classes.push("cal-day-has-briefing");

      function toneStyle(tone) {
        if (!tone) return "";
        return ' style="color:var(--' + tone + ');background:var(--' + tone + '-soft);border-left:2.5px solid var(--' + tone + ');"';
      }

      var pills = [];
      runs.forEach(function (r) {
        pills.push(
          '<a class="cal-pill cal-pill-run"' + toneStyle(r.tone) + ' href="runs/' + encodeURIComponent(r.id) + '.html" title="' +
          String(r.name || "Run").replace(/"/g, "&quot;") + '">' +
          '<span class="cal-pill-icon">🏃 </span>' + Number(r.dist || 0).toFixed(1) + '<span class="cal-pill-unit"> mi</span></a>'
        );
      });
      lifts.forEach(function (l) {
        var wk = l.week_of ? 'lifts/' + encodeURIComponent(l.week_of) + '.html' : 'lifts/index.html';
        pills.push(
          '<a class="cal-pill cal-pill-lift"' + toneStyle(l.tone) + ' href="' + wk + '" title="' +
          String(l.summary || "Strength").replace(/"/g, "&quot;") + '"><span class="cal-pill-icon">🏋️ </span>Lift</a>'
        );
      });

      var dot = hasBriefing ? '<span class="cal-briefing-dot" title="Daily briefing available"></span>' : "";
      html.push(
        '<div class="' + classes.join(" ") + '" data-date="' + iso + '">' +
          '<div class="cal-day-head"><span class="cal-day-num">' + cellDay + '</span>' + dot + '</div>' +
          '<div class="cal-pills">' + pills.join("") + '</div>' +
        '</div>'
      );
    }
    gridEl.innerHTML = html.join("");
  }

  if (gridEl) {
    gridEl.addEventListener("click", function (e) {
      if (e.target.closest("a")) return;
      var cell = e.target.closest(".cal-day[data-date]");
      if (!cell) return;
      var iso = cell.getAttribute("data-date");
      if (briefingsByDate[iso]) {
        renderBriefing(iso);
      }
    });
  }

  if (selectEl) {
    selectEl.addEventListener("change", function () {
      if (selectEl.value) {
        renderBriefing(selectEl.value);
      }
    });
  }

  if (prevBtn) {
    prevBtn.addEventListener("click", function () {
      viewMonth -= 1;
      if (viewMonth < 0) { viewMonth = 11; viewYear -= 1; }
      renderCalendar();
    });
  }

  if (nextBtn) {
    nextBtn.addEventListener("click", function () {
      viewMonth += 1;
      if (viewMonth > 11) { viewMonth = 0; viewYear += 1; }
      renderCalendar();
    });
  }

  if (todayBtn) {
    todayBtn.addEventListener("click", function () {
      var parts = todayIso.split("-").map(Number);
      viewYear = parts[0];
      viewMonth = parts[1] - 1;
      if (briefingsByDate[todayIso]) {
        renderBriefing(todayIso);
      } else {
        renderCalendar();
      }
    });
  }

  renderCalendar();
})();
