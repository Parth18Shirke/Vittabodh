// Drawing results. No sign-in code here, so the home page example works for everyone.
export const percent = (x) => `${(x * 100).toFixed(1)}%`;
export const signed = (x) => `${x > 0 ? "+" : x < 0 ? "\u2212" : ""}${Math.abs(x).toFixed(1)}`;

/** el("p", { className: "help" }, "text", child). Text is never read as HTML. */
export function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

export const colour = (name) => getComputedStyle(document.documentElement).getPropertyValue(`--${name}`).trim();

export function chartDefaults() {
  Chart.defaults.font.family = "Inter, sans-serif";
  Chart.defaults.font.size = 12.5;
  Chart.defaults.color = colour("text-mid");
  Chart.defaults.maintainAspectRatio = false;
  Chart.defaults.plugins.legend.display = false;
  Object.assign(Chart.defaults.plugins.tooltip, {
    backgroundColor: colour("navy-600"), titleColor: colour("text-hi"), bodyColor: colour("text-mid"), borderColor: colour("line"),
    borderWidth: 1, padding: 10, displayColors: false,
  });
  if (matchMedia("(prefers-reduced-motion: reduce)").matches) Chart.defaults.animation = false;
}

let scoreChart;

/** Average borrower, plus or minus five pillars, equals the score. */
export function drawScore(elrs) {
  const steps = [["Average borrower", 0, elrs.start]];
  let level = elrs.start;
  for (const [name, points] of Object.entries(elrs.pillars)) steps.push([name, level, (level += points)]);
  steps.push(["ELRS score", 0, elrs.total]);
  const isTotal = (i) => i === 0 || i === steps.length - 1;
  const label = ([, from, to], i) => (isTotal(i) ? to.toFixed(1) : signed(to - from));

  document.querySelector("#score-table tbody").replaceChildren(
    ...steps.map((step, i) => el("tr", {}, el("th", { scope: "row" }, step[0]), el("td", { className: "number" }, label(step, i)))),
  );
  const canvas = document.getElementById("score-chart");
  canvas.setAttribute("aria-label", `Score of ${elrs.total} out of 100, starting from ${elrs.start} for an average borrower. The table below has every part.`);
  chartDefaults();

  const annotate = {
    id: "annotate",
    beforeDatasetsDraw({ ctx, chartArea, scales: { x } }) {
      ctx.save();
      ctx.strokeStyle = colour("text-low");
      ctx.setLineDash([4, 4]);
      ctx.beginPath();
      ctx.moveTo(x.getPixelForValue(50), chartArea.top - 6);
      ctx.lineTo(x.getPixelForValue(50), chartArea.bottom);
      ctx.stroke();
      ctx.fillStyle = colour("text-mid");
      ctx.font = "12px Inter, sans-serif";
      ctx.textAlign = "center";
      ctx.fillText("Cut-off 50", x.getPixelForValue(50), chartArea.top - 11);
      ctx.restore();
    },
    afterDatasetsDraw(chart) {
      const { ctx, scales: { x } } = chart;
      const bars = chart.getDatasetMeta(0).data;
      ctx.save();
      ctx.textBaseline = "middle";
      bars.forEach((bar, i) => {
        const [, from, to] = steps[i];
        if (i < bars.length - 1) { // a thin line carries the running score down to the next bar
          ctx.fillStyle = colour("text-low");
          ctx.fillRect(x.getPixelForValue(to), bar.y + bar.height / 2, 1, bars[i + 1].y - bar.y - bar.height);
        }
        ctx.font = `${isTotal(i) ? 600 : 500} 12.5px Inter, sans-serif`;
        ctx.fillStyle = colour("text-hi");
        ctx.fillText(label(steps[i], i), x.getPixelForValue(Math.max(from, to)) + 7, bar.y);
      });
      ctx.restore();
    },
  };
  const ends = steps.flatMap(([, from, to]) => [from, to]);
  scoreChart?.destroy();
  scoreChart = new Chart(canvas, {
    type: "bar",
    data: {
      labels: steps.map(([name]) => name),
      datasets: [{
        data: steps.map(([, from, to]) => [from, to]),
        backgroundColor: steps.map(([, from, to], i) => colour(isTotal(i) ? "total" : to >= from ? "helped" : "hurt")),
        borderRadius: 3, borderSkipped: false, maxBarThickness: 18, minBarLength: 2,
      }],
    },
    options: {
      indexAxis: "y",
      layout: { padding: { top: 26, right: 40 } },
      interaction: { mode: "y", intersect: false },
      scales: {
        x: { min: Math.min(0, ...ends), max: Math.max(100, ...ends), ticks: { stepSize: 25 }, grid: { color: colour("line") }, border: { display: false } },
        y: { grid: { display: false }, border: { display: false }, ticks: { color: colour("text-hi") } },
      },
      plugins: { tooltip: { callbacks: { label: ({ dataIndex: i }) => {
        const [, from, to] = steps[i];
        return isTotal(i) ? `${to.toFixed(1)} points` : `${signed(to - from)} points, from ${from.toFixed(1)} to ${to.toFixed(1)}`;
      } } } },
    },
    plugins: [annotate],
  });
}

const example = document.getElementById("example");
if (example) document.fonts.ready.then(() => drawScore(JSON.parse(example.textContent).elrs));
