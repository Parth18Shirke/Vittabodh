// The form. The result follows every change. Nothing is saved until the person presses Save.
import { api, openPrivatePage } from "/static/js/app.js";
import { $, el, pageData, sentence, showResult, spoken } from "/static/js/ui.js";

const form = $("loan-form");
const phrases = pageData("phrases");
const MONEY = ["loan_amount", "annual_income"];
const GAP = 200; // milliseconds between two requests while a slider moves. The server allows 300 a minute.
const REST = 900; // after this long without a change, the explanation is written and the result is read out

let shown; // { application, result } on screen
let before; // the same, for the loan that changes are compared with
let typing = null; // the box being typed in. Its mistakes are shown when the person leaves it.
let problems = {};

const clean = (value) => value.replace(/[,\s$%]/g, "");
const answers = () => Object.fromEntries([...new FormData(form)].map(([name, value]) => [name, clean(value)]));
const same = (a, b) => Object.keys(b).every((name) => String(a[name] ?? "") === String(b[name] ?? ""));
const sliderOf = (box) => box.closest(".field").querySelector(".slider");

// --- the form itself ---

function neat(box) {
  const number = Number(clean(box.value));
  if (MONEY.includes(box.name) && box.value.trim() && Number.isFinite(number)) box.value = number.toLocaleString("en-US");
}

function moveSlider(box) {
  const slider = sliderOf(box);
  const blank = !box.value.trim();
  slider.value = blank ? slider.min : clean(box.value);
  slider.style.setProperty("--fill", `${((slider.value - slider.min) / (slider.max - slider.min)) * 100}%`);
  box.closest(".field").classList.toggle("blank", blank);
}

function fill(application) {
  for (const [name, value] of Object.entries(application)) {
    const box = form.elements[name];
    box.value = value ?? "";
    if (box.type === "text") {
      neat(box);
      moveSlider(box);
    }
  }
}

function goTo(name) {
  const box = form.elements[name];
  const target = box instanceof RadioNodeList ? form.querySelector(`[name="${name}"]:checked`) ?? box[0] : box;
  target.closest(".field").scrollIntoView({ block: "center", behavior: matchMedia("(prefers-reduced-motion: reduce)").matches ? "auto" : "smooth" });
  target.focus({ preventScroll: true });
  target.select?.();
}

function drawSentence(application) {
  $("sentence").replaceChildren(...sentence(application, phrases, (name, text) => {
    const edited = String(application[name]) !== String(before.application[name] ?? "");
    const button = el("button", { className: `chip live${edited ? " edited" : ""}`, title: "Change this answer" }, text);
    button.addEventListener("click", () => goTo(name));
    return button;
  }));
}

function showProblems(message = "") {
  $("form-error").textContent = message;
  for (const box of form.querySelectorAll("input[name], select[name]")) {
    const text = box === typing ? "" : problems[box.name] ?? "";
    $(`${box.name}-error`).textContent = text;
    if (box.type !== "radio") box.setAttribute("aria-invalid", Boolean(text));
  }
  $("results").classList.toggle("old", Object.keys(problems).length > 0);
}

// --- asking for the result ---

let timer = null;
let lastAsked = 0;
let asking = false;
let resting;

function soon() {
  if (asking || timer) return; // the answer on its way will notice that something changed
  timer = setTimeout(refresh, Math.max(0, lastAsked + GAP - Date.now()));
}

async function refresh() {
  timer = null;
  asking = true;
  lastAsked = Date.now();
  const application = answers();
  try {
    const { result } = await (await api("/api/assess?save=0", application)).json();
    problems = {};
    showProblems();
    show({ application, result }, true);
  } catch (error) {
    problems = error.fields ?? {};
    showProblems(error.fields ? "" : error.message);
  }
  asking = false;
  if (!same(application, answers())) soon();
}

function show(next, moving = false) {
  shown = next;
  showResult(next.result, { was: before?.result.elrs.total, moving });
  drawMini(next.result);
  clearTimeout(resting);
  $("explanation").classList.add("old");
  resting = setTimeout(rest, moving ? REST : 0, next, moving);
}

function rest(now, moving) {
  if (moving) $("announce").textContent = spoken(now.result);
  explain(now);
}

async function explain(now) {
  const box = $("explanation");
  const [text, source] = [box.querySelector(".text"), box.querySelector(".source")];
  if (!text.children.length) text.replaceChildren(...[1, 2, 3].map(() => el("div", { className: "skeleton" })));
  try {
    const written = await (await api("/api/explanation", now.application)).json();
    if (now !== shown) return; // a newer result is on screen
    text.replaceChildren(...written.text.split(/\n+/).map((part) => el("p", {}, part)));
    source.textContent = written.source === "template"
      ? "Written from a fixed template using the numbers above."
      : "Written by a language model from the numbers above. It did not make the decision.";
  } catch (error) {
    if (now !== shown) return;
    text.replaceChildren();
    source.textContent = `${error.message} The result above is complete without it.`;
  }
  box.classList.remove("old");
}

// --- what happens when something is pressed or typed ---

function changed() {
  const now = answers();
  const back = same(now, before.application);
  drawSentence(now);
  $("undo").hidden = back;
  $("hint").textContent = back ? before.hint : "Your changes are not saved yet. Press Save to keep this loan.";
  $("save").disabled = back && before.saved;
  $("save").textContent = $("save").disabled ? "Saved" : "Save this loan";
  $("saved").textContent = "";
  soon();
}

form.addEventListener("input", ({ target }) => {
  if (target.type === "range") {
    const box = target.closest(".field").querySelector("input[name]");
    box.value = target.value;
    neat(box);
    moveSlider(box);
  } else if (target.type === "text") {
    typing = target;
    moveSlider(target);
  }
  changed();
});

form.addEventListener("change", ({ target }) => {
  if (target.type !== "text") return;
  typing = null;
  neat(target);
  showProblems();
});

form.addEventListener("submit", (event) => { // Enter in a box: take the number, do not save
  event.preventDefault();
  document.activeElement.dispatchEvent(new Event("change", { bubbles: true }));
});

form.addEventListener("click", ({ target }) => {
  const ask = target.closest(".ask");
  if (!ask) return;
  const help = $(ask.getAttribute("aria-controls"));
  help.hidden = !help.hidden;
  ask.setAttribute("aria-expanded", !help.hidden);
});

$("undo").addEventListener("click", () => {
  typing = null;
  problems = {};
  showProblems();
  fill(before.application);
  changed();
  $("loan_amount").focus();
});

$("save").addEventListener("click", async () => {
  const application = answers();
  typing = null;
  $("save").disabled = true;
  $("save").textContent = "Saving";
  let saved = false;
  try {
    const reply = await (await api("/api/assess", application)).json();
    ({ saved } = reply);
    problems = {};
    showProblems();
    if (saved) before = { application, result: reply.result, saved, hint: "This loan is saved in your history." };
    show({ application, result: reply.result });
    if (same(application, answers())) changed();
    if (saved) $("saved").replaceChildren("Saved. ", el("a", { href: "/history" }, "See your history"));
    else $("saved").textContent = "Not saved: history is not available right now.";
  } catch (error) {
    problems = error.fields ?? {};
    showProblems(error.message);
    const first = Object.keys(problems)[0];
    if (first) goTo(first);
  }
  $("save").disabled = saved && same(application, answers());
  $("save").textContent = $("save").disabled ? "Saved" : "Save this loan";
});

$("download").addEventListener("click", async () => {
  $("download").disabled = true;
  $("download-error").textContent = "";
  try {
    const link = URL.createObjectURL(await (await api("/api/report", shown.application)).blob());
    el("a", { href: link, download: "vittabodha-report.pdf" }).click();
    setTimeout(() => URL.revokeObjectURL(link), 10_000);
  } catch (error) {
    $("download-error").textContent = error.message;
  }
  $("download").disabled = false;
});

// --- a small copy of the result, so phones can see it while a slider moves ---

function drawMini({ decision, elrs }) {
  const mini = $("mini");
  mini.className = `mini ${decision}`;
  mini.querySelector(".mini-word").textContent = decision === "approve" ? "Approve" : "Decline";
  mini.querySelector("strong").textContent = elrs.total.toFixed(1);
  mini.querySelector(".mini-scale").style.setProperty("--at", `${elrs.total}%`);
}

new IntersectionObserver(([{ isIntersecting }]) => { $("mini").hidden = isIntersecting; }).observe($("verdict"));

// --- start with the example, or with the loan opened on the history page ---

await openPrivatePage();
const opened = JSON.parse(sessionStorage.getItem("open-assessment"));
sessionStorage.removeItem("open-assessment");
const example = pageData("example");
if (opened) {
  before = { application: opened, saved: true, hint: "This loan is saved in your history. Change any answer to compare." };
  fill(opened);
  changed();
  try {
    before.result = (await (await api("/api/assess?save=0", opened)).json()).result;
  } catch { /* the request made by changed() shows the problem */ }
} else {
  before = { ...example, hint: $("hint").textContent };
  fill(example.application);
  drawSentence(example.application);
  show(example);
}
