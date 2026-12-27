// Shared by every page: signing in and out, and calling the server as the signed-in person.
import { initializeApp } from "https://www.gstatic.com/firebasejs/13.5.1/firebase-app.js";
import { getAuth, onAuthStateChanged, signOut } from "https://www.gstatic.com/firebasejs/13.5.1/firebase-auth.js";

export const auth = getAuth(initializeApp(JSON.parse(document.getElementById("firebase-config").textContent)));

// Settles once, when Firebase knows whether someone is signed in.
const firstAnswer = new Promise((resolve) => {
  onAuthStateChanged(auth, async (person) => {
    // This only decides which links to show. The server checks the admin role itself.
    const admin = person ? (await person.getIdTokenResult().catch(() => null))?.claims.admin === true : false;
    const show = { in: Boolean(person), out: !person, admin };
    for (const node of document.querySelectorAll("[data-when]")) node.hidden = !show[node.dataset.when];
    resolve(person);
  });
});

document.getElementById("sign-out").addEventListener("click", async () => {
  sessionStorage.clear();
  await signOut(auth);
  location.assign("/");
});

/** Show a private page to a signed-in person, or send them to sign in first. */
export async function openPrivatePage() {
  if (!(await firstAnswer)) {
    location.replace(`/login?next=${encodeURIComponent(location.pathname)}`);
    return new Promise(() => {}); // stop here while the browser moves on
  }
  document.querySelector("[data-private]").hidden = false;
}

/** Call the server. Throws an Error whose message can be shown as it is. */
export async function api(path, body) {
  const send = async (freshToken) =>
    fetch(path, {
      method: body ? "POST" : "GET",
      headers: { Authorization: `Bearer ${await auth.currentUser.getIdToken(freshToken)}`, "Content-Type": "application/json" },
      body: body && JSON.stringify(body),
    });
  let reply;
  try {
    reply = await send(false);
    if (reply.status === 401) reply = await send(true);
  } catch {
    throw new Error("We could not reach the server. Check your connection and try again.");
  }
  if (reply.ok) return reply;
  const problem = await reply.json().catch(() => ({}));
  throw Object.assign(new Error(problem.error ?? "Something went wrong. Please try again."), { fields: problem.fields });
}
