// Runs before the first paint so the page never flashes in the wrong theme.
(() => {
  const system = matchMedia("(prefers-color-scheme: light)");
  const saved = () => {
    try { return localStorage.getItem("plugway-theme") || "system"; } catch { return "system"; }
  };
  const apply = () => {
    const choice = saved();
    const theme = choice === "system" ? (system.matches ? "light" : "dark") : choice;
    document.documentElement.dataset.theme = theme;
    let meta = document.querySelector('meta[name="theme-color"]');
    if (!meta) {
      meta = document.createElement("meta");
      meta.name = "theme-color";
      document.head.append(meta);
    }
    meta.content = theme === "light" ? "#FBF5EA" : "#160B0E";
  };
  system.addEventListener("change", apply);
  window.plugwayTheme = {
    get: saved,
    set(choice) {
      try { localStorage.setItem("plugway-theme", choice); } catch { /* private mode: this page only */ }
      apply();
      if (saved() !== choice && choice !== "system") document.documentElement.dataset.theme = choice;
    },
  };
  apply();
})();
