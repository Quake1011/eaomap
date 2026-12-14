// Loaded before first paint in the React shell and the server-rendered pages.
(() => {
  const key = "eao.theme.v1";
  const media = matchMedia("(prefers-color-scheme: dark)");
  const root = document.documentElement;
  const valid = value => ["system", "light", "dark"].includes(value);

  function read() {
    try {
      const current = localStorage.getItem(key);
      if (valid(current)) return current;
      const previous = JSON.parse(localStorage.getItem("eao.map.settings.v1") || "{}")?.theme;
      if (valid(previous)) {
        try { localStorage.setItem(key, previous); } catch { /* read-only storage */ }
        return previous;
      }
    } catch { /* storage disabled or invalid legacy data */ }
    return "system";
  }

  let choice = read();
  function apply() {
    const dark = choice === "dark" || (choice === "system" && media.matches);
    root.dataset.theme = dark ? "dark" : "light";
    root.dataset.themeChoice = choice;
    root.style.colorScheme = root.dataset.theme;
    document.querySelector('meta[name="theme-color"]')?.setAttribute("content", dark ? "#0d192a" : "#2e4ea4");
    document.querySelectorAll("select[data-site-theme]").forEach(select => { select.value = choice; });
    window.dispatchEvent(new Event("eao-theme-change"));
  }

  window.setSiteTheme = value => {
    if (!valid(value)) return;
    choice = value;
    try { localStorage.setItem(key, value); } catch { /* retain this tab's selection */ }
    apply();
  };
  window.addEventListener("storage", event => {
    if (event.key !== key && event.key !== null) return;
    choice = read();
    apply();
  });
  window.addEventListener("pageshow", event => {
    if (event.persisted) { choice = read(); apply(); }
  });
  media.addEventListener("change", () => { if (choice === "system") apply(); });
  document.addEventListener("change", event => {
    if (event.target.matches("select[data-site-theme]")) window.setSiteTheme(event.target.value);
  });
  document.addEventListener("DOMContentLoaded", apply, { once: true });
  apply();
})();
