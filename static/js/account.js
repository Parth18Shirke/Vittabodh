import { signOut } from "https://www.gstatic.com/firebasejs/13.5.1/firebase-auth.js";
import { api, auth, openPrivatePage } from "/static/js/app.js";
import { available, turnOn } from "/static/js/passkey.js";
import { el } from "/static/js/ui.js";

const $ = (id) => document.getElementById(id);

/** Run a button's action and show what went wrong, if anything. */
async function attempt(buttons, message, action) {
  message.textContent = "";
  $("again").hidden = true;
  for (const button of buttons) button.disabled = true;
  try {
    await action();
  } catch (error) {
    if (error.reason === "sign_in_again") {
      $("again").querySelector("span").textContent = error.message;
      $("again").hidden = false;
      $("again").querySelector("button").focus();
    } else message.textContent = error.message;
  }
  for (const button of buttons) button.disabled = false;
}

$("again").querySelector("button").addEventListener("click", async () => {
  await signOut(auth);
  location.assign("/login?next=/account");
});

// --- fingerprint sign-in ---

async function showFingerprint() {
  const state = $("fingerprint-state");
  try {
    const [{ passkeys }, possible] = await Promise.all([api("/api/account").then((reply) => reply.json()), available()]);
    state.textContent = passkeys === 0 ? "It is off." : `It is on for ${passkeys} ${passkeys === 1 ? "device" : "devices"}.`;
    if (!possible) state.textContent += " This browser or device cannot do it. On Windows, set up Windows Hello first.";
    $("turn-on").hidden = !possible;
    $("turn-off").hidden = passkeys === 0;
  } catch (error) {
    state.textContent = error.message;
    $("turn-on").hidden = $("turn-off").hidden = true;
  }
}

const switches = [$("turn-on"), $("turn-off")];
$("turn-on").addEventListener("click", () => attempt(switches, $("fingerprint-error"), async () => {
  await turnOn();
  await showFingerprint();
}));
$("turn-off").addEventListener("click", () => attempt(switches, $("fingerprint-error"), async () => {
  await api("/api/passkeys", undefined, "DELETE");
  await showFingerprint();
}));

// --- deleting, always with a second question ---

function deletion(id, path, done) {
  const box = $(id);
  const [ask, confirm, yes, no, message] = ["[data-ask]", "[data-confirm]", "[data-yes]", "[data-no]", ".help"].map((s) => box.querySelector(s));
  const questionOpen = (open) => {
    ask.hidden = open;
    confirm.hidden = !open;
    (open ? no : ask).focus();
  };
  ask.addEventListener("click", () => {
    message.textContent = "";
    questionOpen(true);
  });
  no.addEventListener("click", () => questionOpen(false));
  yes.addEventListener("click", () => attempt([yes, no], message, async () => {
    const reply = await (await api(path, undefined, "DELETE")).json();
    questionOpen(false);
    await done(reply, message);
  }));
}

deletion("delete-history", "/api/history", ({ deleted }, message) => {
  message.textContent = deleted === 0 ? "There was nothing to delete." : `Deleted ${deleted} ${deleted === 1 ? "assessment" : "assessments"}.`;
});
deletion("delete-account", "/api/account", async () => {
  sessionStorage.clear();
  await signOut(auth);
  const title = $("account-title");
  title.textContent = "Your account is deleted";
  title.parentElement.replaceChildren(title,
    el("p", { className: "lead" }, "Your history, your fingerprint sign-in and your login are gone."),
    el("p", {}, "If fingerprint sign-in was on, your device may still list VittaBodha under its saved passkeys. It no longer opens anything, and you can remove it there."));
  title.focus();
});

await openPrivatePage();
$("who").textContent = auth.currentUser.email ?? "a user without an email";
await showFingerprint();
