import { api, openPrivatePage } from "/static/js/app.js";
import { $, dollars, el, icon, pageData, percent } from "/static/js/ui.js";

const phrases = pageData("phrases");
const when = new Intl.DateTimeFormat(undefined, { dateStyle: "medium", timeStyle: "short" });

function row({ created, application, risk, elrs, decision }) {
  const word = decision === "approve" ? "Approve" : "Decline";
  const dot = el("i", { className: `dot ${decision}` });
  dot.style.left = `${elrs}%`;
  $("dots").append(dot);
  const open = el("button", { className: "loan" },
    el("span", { className: `stamp ${decision}` }, icon(decision), el("b", {}, elrs.toFixed(1)), el("span", {}, word)),
    el("span", { className: "loan-what" }, el("b", {}, `${dollars(application.loan_amount)} to ${phrases.purpose[application.purpose]}`),
      el("small", {}, `${percent(risk)} risk, FICO score ${application.credit_score}, earning ${dollars(application.annual_income)}`)),
    el("time", { dateTime: created }, when.format(new Date(created))),
    el("span", { className: "loan-open" }, "Open"));
  open.addEventListener("click", () => {
    sessionStorage.setItem("open-assessment", JSON.stringify(application));
    location.assign("/apply");
  });
  for (const [event, on] of [["pointerenter", true], ["focus", true], ["pointerleave", false], ["blur", false]]) {
    open.addEventListener(event, () => dot.classList.toggle("on", on));
  }
  return el("li", {}, open);
}

await openPrivatePage();
const status = $("status");
try {
  const { assessments } = await (await api("/api/history")).json();
  if (assessments.length) {
    const approved = assessments.filter((a) => a.decision === "approve").length;
    status.textContent = `${assessments.length === 50 ? "Your latest 50" : assessments.length} ${assessments.length === 1 ? "loan" : "loans"}, ${approved} the model would approve. Open one to see its reasons or change an answer.`;
    $("loans").replaceChildren(...assessments.map(row));
    $("list").hidden = false;
  } else {
    status.replaceChildren("You have not saved a loan yet. ", el("a", { href: "/apply" }, "Assess your first loan"));
  }
} catch (error) {
  status.textContent = error.message;
}
