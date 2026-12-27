import { api, openPrivatePage } from "/static/js/app.js";
import { chartDefaults, colour, el, percent } from "/static/js/ui.js";

const status = document.getElementById("status");

function drawHistogram(counts) {
  const canvas = document.getElementById("histogram");
  const labels = counts.map((_, i) => `${i * 10}\u2013${i * 10 + 10}`);
  canvas.setAttribute("aria-label", `Assessments by score: ${labels.map((name, i) => `${name}: ${counts[i]}`).join(", ")}`);
  chartDefaults();
  new Chart(canvas, {
    type: "bar",
    data: { labels, datasets: [{ data: counts, backgroundColor: colour("helped"), borderRadius: 4, categoryPercentage: 0.94, barPercentage: 1 }] },
    options: {
      scales: {
        x: { grid: { display: false }, ticks: { maxRotation: 0, font: { size: 11 } }, title: { display: true, text: "ELRS score" } },
        y: { beginAtZero: true, ticks: { precision: 0 }, grid: { color: colour("line") }, border: { display: false } },
      },
      plugins: { tooltip: { callbacks: { label: ({ raw }) => `${raw} assessment${raw === 1 ? "" : "s"}` } } },
    },
  });
}

await openPrivatePage();
try {
  const { live, model } = await (await api("/api/admin/stats")).json();
  if (!live.assessments) {
    status.textContent = "No assessments have been saved yet, so there is nothing to total.";
  } else {
    status.textContent = `${live.assessments.toLocaleString()} assessments by ${live.people.toLocaleString()} ${live.people === 1 ? "person" : "people"}.`;
    const rows = [
      ["Approved", percent(live.approval_rate), percent(model.approval_rate)],
      ["Average risk of default", percent(live.average_risk), percent(model.default_rate)],
      ["Approved loans that went unpaid", "Not known", percent(model.default_rate_if_approved)],
      ["Sorting risky from safe (ROC-AUC)", "Not known", model.roc_auc.toFixed(3)],
    ];
    document.querySelector("#stats tbody").replaceChildren(...rows.map(([name, ...values]) =>
      el("tr", {}, el("th", { scope: "row" }, name), ...values.map((v) => el("td", { className: "number" }, v)))));
    document.getElementById("stats").hidden = false;
    drawHistogram(live.elrs_histogram);
  }
} catch (error) {
  status.textContent = error.message;
}
