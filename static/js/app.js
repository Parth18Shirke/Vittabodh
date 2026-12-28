// Shared by every page: signing in and out, and calling the server as the signed-in person.
import { initializeApp } from "https://www.gstatic.com/firebasejs/13.5.1/firebase-app.js";
import { getAuth, onAuthStateChanged, signOut } from "https://www.gstatic.com/firebasejs/13.5.1/firebase-auth.js";

export const auth = getAuth(initializeApp(JSON.parse(document.getElementById("firebase-config").textContent)));

/** An error whose message was written for the person using the app. */
export class Friendly extends Error {}

// Settles once, when Firebase knows whether someone is signed in.
export const firstAnswer = new Promise((resolve) => {
  onAuthStateChanged(auth, async (person) => {
    // These claims only decide what to show. The server checks the admin role and the email itself.
    const claims = person && (await person.getIdTokenResult().catch(() => null))?.claims;
    const show = { in: Boolean(person), out: !person, admin: claims?.admin === true };
    for (const node of document.querySelectorAll("[data-when]")) node.hidden = !show[node.dataset.when];
    resolve({ person, claims });
  });
});

document.getElementById("sign-out").addEventListener("click", async () => {
  sessionStorage.clear();
  await signOut(auth);
  location.assign("/");
});

/** Show a private page to a signed-in person, or send them to sign in or confirm their email first. */
export async function openPrivatePage() {
  const { person, claims } = await firstAnswer;
  if (!person || (claims && claims.email_verified !== true)) {
    location.replace(`/login?next=${encodeURIComponent(location.pathname)}`);
    return new Promise(() => {}); // stop here while the browser moves on
  }
  document.querySelector(".waiting").remove();
  document.querySelector("[data-private]").hidden = false;
}

/** Call the server, as the signed-in person if there is one. Throws only Friendly errors. */
export async function api(path, body, method = body ? "POST" : "GET") {
  const send = async (freshToken) => {
    const token = await auth.currentUser?.getIdToken(freshToken);
    const headers = { "Content-Type": "application/json", ...(token && { Authorization: `Bearer ${token}` }) };
    return fetch(path, { method, headers, body: body && JSON.stringify(body) });
  };
  let reply;
  try {
    reply = await send(false);
    if (reply.status === 401 && auth.currentUser) reply = await send(true);
  } catch {
    throw new Friendly("We could not reach the server. Check your connection and try again.");
  }
  if (reply.ok) return reply;
  const problem = await reply.json().catch(() => ({}));
  throw Object.assign(new Friendly(problem.error ?? "Something went wrong. Please try again."), { fields: problem.fields, reason: problem.reason });
}
