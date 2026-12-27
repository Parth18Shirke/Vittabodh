import {
  createUserWithEmailAndPassword, GoogleAuthProvider, sendPasswordResetEmail, signInWithEmailAndPassword, signInWithPopup,
} from "https://www.gstatic.com/firebasejs/13.5.1/firebase-auth.js";
import { auth } from "/static/js/app.js";

const $ = (id) => document.getElementById(id);
const wanted = new URLSearchParams(location.search).get("next");
const next = ["/apply", "/history", "/admin"].includes(wanted) ? wanted : "/apply";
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

async function attempt(action) {
  $("login-error").textContent = "";
  $("login-submit").disabled = $("google").disabled = true;
  try {
    await action();
  } catch (error) {
    console.error(error.code ?? error);
    $("login-error").textContent = MESSAGES[error.code] ?? "Sign-in did not work. Please try again.";
  }
  $("login-submit").disabled = $("google").disabled = false;
}

$("login-form").addEventListener("submit", (event) => {
  event.preventDefault();
  const enter = creating ? createUserWithEmailAndPassword : signInWithEmailAndPassword;
  attempt(async () => {
    await enter(auth, $("email").value.trim(), $("password").value);
    location.replace(next);
  });
});

$("google").addEventListener("click", () => attempt(async () => {
  await signInWithPopup(auth, new GoogleAuthProvider());
  location.replace(next);
}));

$("reset").addEventListener("click", () => attempt(async () => {
  await sendPasswordResetEmail(auth, $("email").value.trim());
  $("login-error").textContent = "If that email has an account, a reset link is on its way.";
}));

$("switch-mode").addEventListener("click", () => {
  creating = !creating;
  $("login-title").textContent = $("login-submit").textContent = creating ? "Create an account" : "Sign in";
  $("switch-mode").textContent = creating ? "I already have an account" : "Create an account";
  $("password").autocomplete = creating ? "new-password" : "current-password";
  $("reset").hidden = creating;
  $("login-error").textContent = "";
});
