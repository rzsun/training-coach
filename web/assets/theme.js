(function () {
  var root = document.documentElement;

  function isDark() {
    var t = root.getAttribute("data-theme");
    return t ? t === "dark" : !!(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
  }
  window.hcIsDark = isDark;

  var btn = document.getElementById("theme-toggle");
  if (!btn) return;

  function render() {
    btn.textContent = isDark() ? "light" : "dark";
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
