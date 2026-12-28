import {
  createUserWithEmailAndPassword, GoogleAuthProvider, sendEmailVerification, sendPasswordResetEmail, signInWithEmailAndPassword,
  signInWithPopup, signOut,
} from "https://www.gstatic.com/firebasejs/13.5.1/firebase-auth.js";
import { auth, firstAnswer, Friendly } from "/static/js/app.js";
import { available, fingerprintSignIn } from "/static/js/passkey.js";

const $ = (id) => document.getElementById(id);
const wanted = new URLSearchParams(location.search).get("next");
const next = ["/apply", "/history", "/admin", "/account"].includes(wanted) ? wanted : "/apply";
let creating = false;

const MESSAGES = {
  "auth/invalid-credential": "That email and password do not match. Try again or reset your password.",
  "auth/invalid-email": "Please enter a full email address.",
  "auth/missing-password": "Please enter your password.",
  "auth/missing-email": "Please enter your email first.",
  "auth/email-already-in-use": "This email already has an account. Sign in instead.",
  "auth/weak-password": "Please use at least 6 characters.",
  "auth/password-does-not-meet-requirements": "Please choose a longer, stronger password.",
  "auth/too-many-requests": "Too many tries. Please wait a few minutes.",
  "auth/popup-blocked": "Your browser blocked the Google window. Allow pop-ups for this site and try again.",
  "auth/popup-closed-by-user": "",
  "auth/cancelled-popup-request": "",
  "auth/unauthorized-domain": "Google sign-in is not set up for this web address yet.",
  "auth/network-request-failed": "We could not reach the sign-in service. Check your connection.",
};

function say(text, look = "error") {
  for (const node of [$("login-error"), $("check-error")]) { // only one of them is on screen
    node.textContent = text;
    node.className = look;
  }
}

async function attempt(action) {
  const buttons = document.querySelectorAll("main .button");
  say("");
  for (const button of buttons) button.disabled = true;
  try {
    await action();
  } catch (error) {
    console.error(error.code ?? error);
    say(error instanceof Friendly ? error.message : MESSAGES[error.code] ?? "Sign-in did not work. Please try again.");
  }
  for (const button of buttons) button.disabled = false;
}

function showCheckEmail(open) {
  $("check-email").hidden = !open;
  $("login-form").hidden = $("login-intro").hidden = open;
  $("login-title").textContent = open ? "Check your email" : creating ? "Create an account" : "Sign in";
}

/** Go on to the app, or first ask the person to prove that the email is theirs. */
async function enter() {
  const { claims } = await auth.currentUser.getIdTokenResult(true); // a fresh token, because the link may just have been opened
  if (claims.email_verified === true) {
    location.replace(next);
    return true;
  }
  $("sent-to").textContent = auth.currentUser.email;
  showCheckEmail(true);
  return false;
}

async function enterOrSendEmail() {
  if (!(await enter())) await sendEmailVerification(auth.currentUser);
}

$("login-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const signIn = creating ? createUserWithEmailAndPassword : signInWithEmailAndPassword;
  attempt(async () => {
    await signIn(auth, $("email").value.trim(), $("password").value);
    await enterOrSendEmail();
  });
});

$("google").addEventListener("click", () => attempt(async () => {
  await signInWithPopup(auth, new GoogleAuthProvider());
  await enterOrSendEmail();
}));

$("fingerprint").addEventListener("click", () => attempt(async () => {
  await fingerprintSignIn();
  await enterOrSendEmail();
}));

$("opened").addEventListener("click", () => attempt(async () => {
  if (!(await enter())) throw new Friendly("We cannot see it yet. Open the link in the email and press the button on that page, then try again.");
}));

$("send-again").addEventListener("click", () => attempt(async () => {
  await sendEmailVerification(auth.currentUser);
  say("Sent. It can take a few minutes to arrive.", "help");
}));

$("other-email").addEventListener("click", () => attempt(async () => {
  await signOut(auth);
  showCheckEmail(false);
}));

$("reset").addEventListener("click", () => attempt(async () => {
  await sendPasswordResetEmail(auth, $("email").value.trim());
  say("If that email has an account, a reset link is on its way.", "help");
}));

$("switch-mode").addEventListener("click", () => {
  creating = !creating;
  $("login-title").textContent = $("login-submit").textContent = creating ? "Create an account" : "Sign in";
  $("switch-mode").textContent = creating ? "I already have an account" : "Create an account";
  $("password").autocomplete = creating ? "new-password" : "current-password";
  $("reset").hidden = creating;
  say("");
});

available().then((possible) => { $("fingerprint").hidden = $("fingerprint-help").hidden = !possible; });
if ((await firstAnswer).person) attempt(enter); // already signed in: go on, or finish confirming the email
