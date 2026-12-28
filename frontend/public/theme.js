// Runs before the first paint, as a file because the CSP forbids inline scripts.
// src/lib/theme.ts takes over from here; both use the same key and attribute.
(function () {
  var pref = null;
  try {
    pref = localStorage.getItem("aws.theme");
  } catch (e) {
    /* storage can be blocked */
  }
  var theme =
    pref === "light" || pref === "dark"
      ? pref
      : matchMedia("(prefers-color-scheme: light)").matches
        ? "light"
        : "dark";
  document.documentElement.dataset.theme = theme;
  var meta = document.querySelector("meta[name=theme-color]");
  if (meta) meta.content = theme === "light" ? "#ffffff" : "#0a0b0d";
})();
