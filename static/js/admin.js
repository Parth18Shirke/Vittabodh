import { api, openPrivatePage } from "/static/js/app.js";
import { $, el, percent } from "/static/js/ui.js";

const status = $("status");
let chart;

/** A colour from the style sheet as the browser really paints it, in the theme that is on. */
function colour(name) {
  const probe = el("i");
  probe.style.color = `var(--${name})`;
  document.body.append(probe);
  const value = getComputedStyle(probe).color;
  probe.remove();
  return value;
}

function drawHistogram(counts) {
  const canvas = $("histogram");
  const labels = counts.map((_, i) => `${i * 10}\u2013${i * 10 + 10}`);
  canvas.setAttribute("aria-label", `Loans by score: ${labels.map((name, i) => `${name}: ${counts[i]}`).join(", ")}`);
  Object.assign(Chart.defaults.font, { family: '"Anek Latin", sans-serif', size: 14 });
  Chart.defaults.color = colour("mid");
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) Chart.defaults.animation = false;
  chart?.destroy();
  chart = new Chart(canvas, {
    type: "bar",
    data: { labels, datasets: [{
      data: counts, backgroundColor: counts.map((_, i) => colour(i < 5 ? "hurt" : "helped")), borderRadius: 6, categoryPercentage: 0.94, barPercentage: 1,
    }] },
    options: {
      maintainAspectRatio: false,
      scales: {
        x: { grid: { display: false }, ticks: { maxRotation: 0, font: { size: 12.5 } }, title: { display: true, text: "ELRS score" } },
        y: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: colour("line") }, border: { display: false } },
      },
      plugins: {
        legend: { display: false },
        tooltip: {
          backgroundColor: colour("ink"), titleColor: colour("ground"), bodyColor: colour("ground"), padding: 10, cornerRadius: 10, displayColors: false,
          callbacks: { label: ({ raw, dataIndex }) => `${raw} ${raw === 1 ? "loan" : "loans"}, ${dataIndex < 5 ? "declined" : "approved"}` },
        },
      },
    },
  });
}

await openPrivatePage();
try {
  const { live, model } = await (await api("/api/admin/stats")).json();
  if (!live.assessments) {
    status.textContent = "No loans have been saved yet, so there is nothing to total.";
  } else {
    status.textContent = `${live.assessments.toLocaleString()} ${live.assessments === 1 ? "loan" : "loans"} saved by ${live.people.toLocaleString()} ${live.people === 1 ? "person" : "people"}.`;
    const rows = [
      ["Approved", percent(live.approval_rate), percent(model.approval_rate)],
      ["Average risk of default", percent(live.average_risk), percent(model.default_rate)],
      ["Approved loans that went unpaid", "Not known", percent(model.default_rate_if_approved)],
      ["Sorting risky from safe (ROC-AUC)", "Not known", model.roc_auc.toFixed(3)],
    ];
    document.querySelector("#stats tbody").replaceChildren(...rows.map(([name, ...values]) =>
      el("tr", {}, el("th", { scope: "row" }, name), ...values.map((v) => el("td", { className: "number" }, v)))));
    $("stats").hidden = false;
    drawHistogram(live.elrs_histogram);
    document.addEventListener("themechange", () => drawHistogram(live.elrs_histogram));
  }
} catch (error) {
  status.textContent = error.message;
}
