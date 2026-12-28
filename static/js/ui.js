// Drawing results. No sign-in code here, so the home page examples work for everyone.
export const $ = (id) => document.getElementById(id);
export const percent = (x) => `${(x * 100).toFixed(1)}%`;
export const signed = (x) => `${x > 0 ? "+" : x < 0 ? "\u2212" : ""}${Math.abs(x).toFixed(1)}`;
export const dollars = (x) => `$${Number(x).toLocaleString("en-US")}`;
export const pageData = (id) => JSON.parse($(id).textContent);

/** el("p", { className: "help" }, "text", child). Text is never read as HTML. */
export function el(tag, props = {}, ...children) {
  const node = Object.assign(document.createElement(tag), props);
  node.append(...children);
  return node;
}

export function icon(name) {
  const svg = document.createElementNS("http://www.w3.org/2000/svg", "svg");
  svg.setAttribute("class", "icon");
  svg.setAttribute("aria-hidden", "true");
  svg.append(document.createElementNS("http://www.w3.org/2000/svg", "use"));
  svg.firstChild.setAttribute("href", `#i-${name}`);
  return svg;
}

/** The loan as one sentence. chip(name, text) makes the node for each answer. An answer that is missing shows as "?". */
export function sentence(a, phrases, chip) {
  const has = (name) => a[name] !== null && a[name] !== "" && a[name] !== undefined;
  const number = (name, text) => chip(name, has(name) && Number.isFinite(Number(a[name])) ? text(Number(a[name])) : "?");
  const years = (n) => (n < 1 ? "under 1 year in the job" : n === 1 ? "1 year in the job" : `${n} years in the job`);
  return [
    "Borrow ", number("loan_amount", dollars), " to ", chip("purpose", phrases.purpose[a.purpose] ?? "?"),
    ", earning ", number("annual_income", dollars), " a year, with ", number("debt_to_income", (n) => `${n}%`),
    " of it going to debts, a FICO score of ", number("credit_score", String), ", ",
    has("years_in_job") ? number("years_in_job", years) : chip("years_in_job", "no answer about the job"),
    ", and ", chip("home_ownership", phrases.home_ownership[a.home_ownership] ?? "?"), ".",
  ];
}

// --- the scale from 0 to 100 ---

function drawScale(total, was) {
  const scale = document.querySelector(".scale");
  scale.style.setProperty("--at", `${total}%`);
  scale.style.setProperty("--from", `${Math.min(50, total)}%`);
  scale.style.setProperty("--rest", `${100 - Math.max(50, total)}%`);
  const moved = was !== undefined && Math.abs(was - total) >= 0.5;
  $("was").hidden = !moved;
  const apart = (Math.abs(was - total) / 100) * scale.clientWidth;
  $("was-label").hidden = !moved || apart < 95; // closer than this, it would sit on top of "This loan"
  if (moved) {
    scale.style.setProperty("--was", `${was}%`);
    $("was-label").textContent = `Before: ${was.toFixed(1)}`;
  }
}

// --- one tile for each part of the score ---

const CLASS = {
  "Credit Health": "credit", "Debt Burden": "debt", "Income & Stability": "income", "Asset & Collateral": "home", "Profile Risk": "purpose",
};
const tiles = new Map();

function tile(pillar) {
  if (!tiles.has(pillar)) {
    const badge = el("p", { className: "badge" });
    const points = el("p", { className: "points" });
    const factors = el("ul", { className: "factors" });
    const node = el("li", { className: `tile ${CLASS[pillar]}` }, el("div", { className: "tile-top" }, el("h3", {}, pillar), badge), points, factors);
    tiles.set(pillar, { node, badge, points, factors });
  }
  return tiles.get(pillar);
}

function fillTile(pillar, points, reasons) {
  const t = tile(pillar);
  const [look, name, word] = points > 0 ? ["helped", "up", "Helped"] : points < 0 ? ["hurt", "down", "Hurt"] : ["even", "level", "No change"];
  t.points.textContent = signed(points);
  if (t.badge.dataset.look !== look) {
    t.badge.dataset.look = look;
    t.badge.className = `badge ${look}`;
    t.badge.replaceChildren(icon(name), word);
  }
  const rows = reasons.filter((r) => r.pillar === pillar);
  t.factors.replaceChildren(...(rows.length
    ? rows.map((r) => el("li", {}, el("span", {}, r.label, el("small", {}, r.value)), el("b", {}, signed(r.points))))
    : [el("li", {}, el("span", {}, "This answer hardly mattered."))]));
}

const calm = matchMedia("(prefers-reduced-motion: reduce)");

/** Put the biggest effect first. Each tile glides from where it was, and can be caught halfway. */
function rank(pillars) {
  const order = Object.keys(pillars).sort((a, b) => Math.abs(pillars[b]) - Math.abs(pillars[a])).map((name) => tile(name).node);
  const list = $("tiles");
  if (order.every((node, i) => list.children[i] === node)) return;
  const before = new Map(order.map((node) => [node, node.isConnected && node.getBoundingClientRect()]));
  list.replaceChildren(...order);
  if (calm.matches) return;
  for (const [node, from] of before) {
    if (!from) continue;
    for (const old of node.getAnimations()) old.cancel();
    const to = node.getBoundingClientRect();
    const [x, y] = [from.left - to.left, from.top - to.top];
    if (x || y) node.animate([{ transform: `translate(${x}px, ${y}px)` }, { transform: "none" }], { duration: 280, easing: "cubic-bezier(0.23, 1, 0.32, 1)" });
  }
}

function fillSum({ start, pillars, total }) {
  const rows = [["Average borrower", start.toFixed(1)], ...Object.entries(pillars).map(([name, x]) => [name, signed(x)]), ["ELRS score", total.toFixed(1)]];
  document.querySelector("#sum tbody").replaceChildren(
    ...rows.map(([name, points]) => el("tr", {}, el("th", { scope: "row" }, name), el("td", { className: "number" }, points))));
  const parts = Object.values(pillars).reduce((a, b) => a + b, start);
  $("capped").hidden = Math.abs(parts - total) < 0.5;
}

let settling;

/** Show a result. `was` is an earlier score to compare with. While a slider moves, the tiles keep their places until it rests. */
export function showResult({ risk, threshold, decision, elrs, reasons_for, reasons_against, warnings }, { was, moving = false } = {}) {
  const verdict = $("verdict");
  verdict.classList.toggle("approve", decision === "approve");
  verdict.classList.toggle("decline", decision !== "approve");
  $("decision").textContent = decision === "approve" ? "Approve" : "Decline";
  $("risk").textContent = `The model sees a ${percent(risk)} risk of default. It declines loans from ${percent(threshold)}.`;
  $("total").textContent = elrs.total.toFixed(1);
  drawScale(elrs.total, was);
  $("warnings").replaceChildren(...warnings.map((text) => el("p", { className: "note" }, icon("note"), el("span", {}, text))));
  $("why").replaceChildren("An average borrower scores ", el("b", {}, elrs.start.toFixed(1)), ". These answers made it ", el("b", {}, elrs.total.toFixed(1)), ".");
  for (const [pillar, points] of Object.entries(elrs.pillars)) fillTile(pillar, points, [...reasons_for, ...reasons_against]);
  fillSum(elrs);
  clearTimeout(settling);
  if (moving && $("tiles").children.length) settling = setTimeout(rank, 350, elrs.pillars);
  else rank(elrs.pillars);
}

export const spoken = ({ risk, decision, elrs }) =>
  `The model would ${decision} this loan. Score ${elrs.total.toFixed(1)} out of 100, ${percent(risk)} risk of default.`;
