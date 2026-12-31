(function () {
  const el = document.getElementById("run-map");
  const dataEl = document.getElementById("run-map-data");
  if (!el || !dataEl || typeof L === "undefined") return;

  let points;
  try {
    points = JSON.parse(dataEl.textContent);
  } catch (e) {
    return;
  }
  if (!Array.isArray(points) || points.length < 2) return;

  function isDark() {
    const t = document.documentElement.getAttribute("data-theme");
    return t ? t === "dark" : !!(window.matchMedia && window.matchMedia("(prefers-color-scheme: dark)").matches);
  }

  function tileUrl(dark) {
    return dark
      ? "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Dark_Gray_Base/MapServer/tile/{z}/{y}/{x}"
      : "https://server.arcgisonline.com/ArcGIS/rest/services/Canvas/World_Light_Gray_Base/MapServer/tile/{z}/{y}/{x}";
  }

  const dark = isDark();
  const map = L.map(el, {
    scrollWheelZoom: false,
    attributionControl: true,
  });

  const tiles = L.tileLayer(tileUrl(dark), {
    maxZoom: 16,
    attribution: "Tiles &copy; Esri",
  }).addTo(map);

  const polyline = L.polyline(points, {
    color: dark ? "#6cb6ff" : "#268bd2",
    weight: 4,
    opacity: 0.92,
    lineJoin: "round",
  }).addTo(map);

  window.addEventListener("themechange", function () {
    const d = isDark();
    tiles.setUrl(tileUrl(d));
    polyline.setStyle({ color: d ? "#6cb6ff" : "#268bd2" });
  });

  L.circleMarker(points[0], {
    radius: 5,
    color: "#ffffff",
    weight: 2,
    fillColor: "#34d399",
    fillOpacity: 1,
  }).addTo(map);

  L.circleMarker(points[points.length - 1], {
    radius: 5,
    color: "#ffffff",
    weight: 2,
    fillColor: "#f87171",
    fillOpacity: 1,
  }).addTo(map);

  map.fitBounds(polyline.getBounds(), { padding: [24, 24] });
})();
