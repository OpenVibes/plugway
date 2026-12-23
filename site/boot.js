// Decides before the first paint: with JavaScript the tiles fold, with WebGL and motion the 3D story runs.
(function (d) {
  d.classList.add("js");
  try { if (!matchMedia("(prefers-reduced-motion: reduce)").matches && document.createElement("canvas").getContext("webgl2")) d.classList.add("live"); } catch (e) {}
})(document.documentElement);
