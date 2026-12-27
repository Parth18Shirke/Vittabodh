import { api, openPrivatePage } from "/static/js/app.js";
import { drawScore, el, percent, signed } from "/static/js/ui.js";

const $ = (id) => document.getElementById(id);
const form = $("loan-form");
let shown = null; // the answers behind the result on screen

const answers = () => Object.fromEntries([...new FormData(form)].map(([name, value]) => [name, value.replace(/[,\s$%]/g, "")]));

function showErrors(message, fields = {}) {
  $("form-error").textContent = message;
  for (const input of form.elements) {
    if (!input.name) continue;
    $(`${input.name}-error`).textContent = fields[input.name] ?? "";
    input.setAttribute("aria-invalid", input.name in fields);
  }
  form.querySelector('[aria-invalid="true"]')?.focus();
}

function reasonRows(reasons, none) {
  if (!reasons.length) return [el("li", { className: "help" }, none)];
  return reasons.slice(0, 4).map((r) =>
    el("li", {}, el("span", {}, r.label, el("small", {}, r.value)), el("strong", {}, signed(r.points))));
}

function showResult({ result, saved }, rerun) {
  const approve = result.decision === "approve";
  $("empty").hidden = $("stale").hidden = true;
  $("result").hidden = false;
  const banner = $("decision");
  banner.className = `decision ${result.decision}`;
  banner.querySelector("use").setAttribute("href", `#i-${result.decision}`);
  banner.querySelector("h2").textContent = `The model would ${result.decision} this loan`;
  banner.querySelector("div p").textContent =
    `${percent(result.risk)} estimated risk of default. Loans are declined from ${percent(result.threshold)}.`;
  banner.querySelector(".score strong").textContent = result.elrs.total.toFixed(1);
  $("warnings").replaceChildren(...result.warnings.map((text) => el("p", { className: "note" }, text)));
  drawScore(result.elrs);
  const sum = Object.values(result.elrs.pillars).reduce((a, b) => a + b, result.elrs.start);
  $("capped").hidden = Math.abs(sum - result.elrs.total) < 0.5;
  $("reasons-for").replaceChildren(...reasonRows(result.reasons_for, "Nothing raised the score."));
  $("reasons-against").replaceChildren(...reasonRows(result.reasons_against, "Nothing lowered the score."));
  $("saved").textContent = saved ? "Saved to your history." : rerun ? "" : "Not saved: history is not available right now.";
  $("download-error").textContent = "";
}

async function showExplanation(application) {
  const box = $("explanation");
  const [text, source] = [box.querySelector(".text"), box.querySelector(".help")];
  text.replaceChildren(...[1, 2, 3].map(() => el("div", { className: "skeleton" })));
  source.textContent = "Writing the explanation.";
  try {
    const written = await (await api("/api/explanation", application)).json();
    if (application !== shown) return; // a newer result is on screen
    text.replaceChildren(...written.text.split(/\n+/).map((part) => el("p", {}, part)));
    source.textContent = written.source === "template"
      ? "Written from a fixed template using the numbers above."
      : "Written by a language model from the numbers above. It did not make the decision.";
  } catch (error) {
    if (application !== shown) return;
    text.replaceChildren();
    source.textContent = `${error.message} The result above is complete without it.`;
  }
}

async function assess(rerun = false) {
  const application = answers();
  const button = $("submit");
  button.disabled = true;
  button.textContent = "Assessing";
  try {
    const reply = await (await api(rerun ? "/api/assess?save=0" : "/api/assess", application)).json();
    showErrors("");
    shown = application;
    showResult(reply, rerun);
    showExplanation(application); // second request, so the decision never waits for it
    $("result").focus({ preventScroll: true });
    if ($("result").getBoundingClientRect().top > innerHeight * 0.6 || scrollY > $("result").offsetTop) $("result").scrollIntoView();
  } catch (error) {
    showErrors(error.message, error.fields);
  }
  button.disabled = false;
  button.textContent = "Assess this loan";
}

form.addEventListener("submit", (event) => {
  event.preventDefault();
  assess();
});

form.addEventListener("input", () => {
  if (shown) $("stale").hidden = JSON.stringify(answers()) === JSON.stringify(shown);
});

$("download").addEventListener("click", async () => {
  $("download").disabled = true;
  $("download-error").textContent = "";
  try {
    const link = URL.createObjectURL(await (await api("/api/report", shown)).blob());
    el("a", { href: link, download: "vittabodha-report.pdf" }).click();
    setTimeout(() => URL.revokeObjectURL(link), 10_000);
  } catch (error) {
    $("download-error").textContent = error.message;
  }
  $("download").disabled = false;
});

await openPrivatePage();
const earlier = JSON.parse(sessionStorage.getItem("open-assessment"));
if (earlier) { // sent here by the history page
  sessionStorage.removeItem("open-assessment");
  for (const [name, value] of Object.entries(earlier)) form.elements[name].value = value ?? "";
  assess(true);
}
