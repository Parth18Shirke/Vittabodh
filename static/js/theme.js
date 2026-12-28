// Loaded before the page is drawn, so the wrong theme never flashes. Without a choice the page follows the device.
const systemDark = matchMedia("(prefers-color-scheme: dark)");
let chosen = null;
try {
  chosen = localStorage.getItem("theme");
} catch { /* the browser blocks storage */ }

function showTheme() {
  const theme = ["light", "dark"].includes(chosen) ? chosen : systemDark.matches ? "dark" : "light";
  document.documentElement.dataset.theme = theme;
  document.querySelector('meta[name="theme-color"]').content = theme === "dark" ? "#08191C" : "#EDF3F3";
  document.getElementById("theme")?.setAttribute("aria-label", `Switch to the ${theme === "dark" ? "light" : "dark"} theme`);
  document.dispatchEvent(new Event("themechange"));
  return theme;
}

showTheme();
systemDark.addEventListener("change", showTheme);
document.addEventListener("DOMContentLoaded", () => {
  showTheme(); // now the button exists
  document.getElementById("theme").addEventListener("click", () => {
    chosen = showTheme() === "dark" ? "light" : "dark";
    showTheme();
    try {
      localStorage.setItem("theme", chosen);
    } catch { /* it still works until the page is closed */ }
  });
});
