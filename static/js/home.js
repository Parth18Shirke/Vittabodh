// The home page example. Every mix of answers was scored on the server, so pressing one is instant and needs no sign-in.
import { $, el, pageData, sentence, showResult, spoken } from "/static/js/ui.js";

const examples = pageData("examples");
const phrases = pageData("phrases");
const choices = Object.fromEntries(Object.keys(examples[0].application).map((name) => [name, [...new Set(examples.map((e) => e.application[name]))]]));
let shown = examples[0].application;

function chip(name, text) {
  if (choices[name].length < 2) return el("b", { className: "chip" }, text);
  const button = el("button", { className: "chip live edited", title: "Press to change this answer" }, text);
  button.dataset.name = name;
  button.addEventListener("click", () => {
    const [a, b] = choices[name];
    draw({ ...shown, [name]: shown[name] === a ? b : a });
    document.querySelector(`[data-name="${name}"]`).focus({ preventScroll: true });
  });
  return button;
}

function draw(application) {
  const { result } = examples.find((e) => Object.entries(application).every(([name, value]) => e.application[name] === value));
  const first = application === shown;
  shown = application;
  $("sentence").replaceChildren(...sentence(application, phrases, chip));
  showResult(result);
  if (!first) $("announce").textContent = spoken(result);
}

draw(shown);
