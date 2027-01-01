(function () {
  var root = document.documentElement;

  function isDark() {
    var t = root.getAttribute("data-theme");
    return t ? t === "dark" : !!(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
  }
  window.hcIsDark = isDark;

  function syncThemeColor() {
    var color = isDark() ? "#0f1115" : "#f6f7f9";
    var metas = document.querySelectorAll('meta[name="theme-color"]');
    if (metas.length) {
      metas.forEach(function (m, i) {
        if (i === 0) {
          m.removeAttribute("media");
          m.setAttribute("content", color);
        } else {
          m.remove();
        }
      });
    } else {
      var meta = document.createElement("meta");
      meta.name = "theme-color";
      meta.content = color;
      document.head.appendChild(meta);
    }
  }

  syncThemeColor();

  var btn = document.getElementById("theme-toggle");
  if (!btn) return;

  function render() {
    btn.textContent = isDark() ? "light" : "dark";
    syncThemeColor();
  }

  btn.addEventListener("click", function () {
    var next = isDark() ? "light" : "dark";
    root.setAttribute("data-theme", next);
    localStorage.setItem("theme", next);
    render();
    window.dispatchEvent(new CustomEvent("themechange", { detail: { theme: next } }));
  });

  render();
})();
