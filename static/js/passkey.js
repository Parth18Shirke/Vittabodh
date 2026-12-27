// Signing in with a fingerprint, face or device PIN. The browser and the device do the checking.
import { signInWithCustomToken } from "https://www.gstatic.com/firebasejs/13.5.1/firebase-auth.js";
import { api, auth, Friendly } from "/static/js/app.js";

const MESSAGES = {
  InvalidStateError: "It is already on for this device.",
  SecurityError: "Fingerprint sign-in does not work at this web address.",
};

/** Can this browser and device do it at all? */
export async function available() {
  const key = window.PublicKeyCredential;
  if (!key?.parseCreationOptionsFromJSON || !key.parseRequestOptionsFromJSON) return false;
  return key.isUserVerifyingPlatformAuthenticatorAvailable().catch(() => false);
}

async function askDevice(action, cancelled) {
  try {
    return (await action()).toJSON();
  } catch (error) {
    console.error(error.name);
    throw new Friendly(error.name === "NotAllowedError" ? cancelled : MESSAGES[error.name] ?? "Your device could not do this. Please try again.");
  }
}

/** Make a key on this device for the person who is signed in. */
export async function turnOn() {
  const options = await (await api("/api/passkeys/options", {})).json();
  const publicKey = PublicKeyCredential.parseCreationOptionsFromJSON(options);
  const answer = await askDevice(() => navigator.credentials.create({ publicKey }), "It was cancelled, so nothing was changed.");
  await api("/api/passkeys", answer);
}

export async function fingerprintSignIn() {
  const options = await (await api("/login/passkey/options", {})).json();
  const publicKey = PublicKeyCredential.parseRequestOptionsFromJSON(options);
  const answer = await askDevice(() => navigator.credentials.get({ publicKey }),
    "It was cancelled, or it is not turned on for this device yet. Sign in another way, then turn it on under Account.");
  const { token } = await (await api("/login/passkey", answer)).json();
  await signInWithCustomToken(auth, token);
}
