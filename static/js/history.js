import { api, openPrivatePage } from "/static/js/app.js";
import { el, percent } from "/static/js/ui.js";

const status = document.getElementById("status");
const purposes = JSON.parse(document.getElementById("purposes").textContent);
const when = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

function row({ created, application, risk, elrs, decision }) {
  const open = el("button", { className: "text-link" }, "Open");
  open.addEventListener("click", () => {
    sessionStorage.setItem("open-assessment", JSON.stringify(application));
    location.assign("/apply");
  });
  const number = (text) => el("td", { className: "number" }, text);
  return el("tr", {},
    el("td", {}, when.format(new Date(created))), number(`$${application.loan_amount.toLocaleString("en-US")}`),
    el("td", { className: "wide-only" }, purposes[application.purpose]), number(percent(risk)),
    el("td", { className: "number wide-only" }, elrs.toFixed(1)),
    el("td", {}, el("span", { className: `tag ${decision}` }, decision === "approve" ? "Approve" : "Decline")), el("td", {}, open));
}

await openPrivatePage();
try {
  const { assessments } = await (await api("/api/history")).json();
  if (assessments.length) {
    status.hidden = true;
    document.getElementById("list").hidden = false;
    document.querySelector("#list tbody").replaceChildren(...assessments.map(row));
  } else {
    status.replaceChildren("You have not assessed a loan yet. ", el("a", { href: "/apply" }, "Assess your first loan"));
  }
} catch (error) {
  status.textContent = error.message;
}
