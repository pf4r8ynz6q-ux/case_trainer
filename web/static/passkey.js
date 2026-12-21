"use strict";
// Face ID or fingerprint sign-in (passkeys). Shown only where the browser offers passkeys.
// The browser does the check on the device; these functions pass its answers to the site.
// web/passkey.py does the checking on the server.

// The site sends bytes as base64url text; the browser wants them as bytes.
function fromBase64Url(text) {
  const padding = "=".repeat((4 - (text.length % 4)) % 4);
  const padded = text.replace(/-/g, "+").replace(/_/g, "/") + padding;
  return Uint8Array.from(atob(padded), (char) => char.charCodeAt(0));
}

async function post(address, fields) {
  const body = new FormData();
  for (const [name, value] of Object.entries(fields)) { body.append(name, value); }
  const response = await fetch(address, { method: "POST", body, credentials: "same-origin",
    headers: { Accept: "application/json" } });
  let data = {};
  try { data = await response.json(); } catch (error) { data = {}; }
  if (!response.ok) { throw new Error(data.error || "Something went wrong. Please try again."); }
  return data;
}

function friendly(error) {
  if (error && error.name === "NotAllowedError") { return "Face ID was cancelled or timed out."; }
  return (error && error.message) || "Something went wrong. Please try again.";
}

function csrfToken() {
  const field = document.querySelector('input[name="_csrf"]');
  return field ? field.value : "";
}

async function passkeysOnThisDevice() {
  if (!window.PublicKeyCredential || !navigator.credentials) { return false; }
  if (!PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable) { return false; }
  try { return await PublicKeyCredential.isUserVerifyingPlatformAuthenticatorAvailable(); }
  catch (error) { return false; }
}

function showNote(box, text) {
  const note = box.querySelector("[data-passkey-note]");
  if (note) { note.textContent = text; }
}

// Sign-in page: the Face ID button, then the password form stays as it is.
async function signInPage(box) {
  const go = box.querySelector("[data-passkey-go]");
  go.addEventListener("click", async () => {
    showNote(box, "");
    try {
      const options = await post("/login/passkey/options", { _csrf: csrfToken() });
      options.challenge = fromBase64Url(options.challenge);
      const credential = await navigator.credentials.get({ publicKey: options });
      const sent = await post(window.location.pathname + window.location.search,
        { _csrf: csrfToken(), credential: JSON.stringify(credential) });
      window.location.href = sent.next;
    } catch (error) {
      showNote(box, friendly(error));
    }
  });
  box.hidden = !(await passkeysOnThisDevice());
}

// Account page: add a device, after the password is checked on the server.
async function accountPage(box) {
  const current = box.querySelector("[data-passkey-current]");
  const add = box.querySelector("[data-passkey-add-go]");
  add.addEventListener("click", async () => {
    showNote(box, "");
    try {
      const options = await post("/account/passkey/options",
        { _csrf: csrfToken(), current: current.value });
      options.challenge = fromBase64Url(options.challenge);
      options.user.id = fromBase64Url(options.user.id);
      (options.excludeCredentials || []).forEach((item) => { item.id = fromBase64Url(item.id); });
      const credential = await navigator.credentials.create({ publicKey: options });
      await post("/account/passkey",
        { _csrf: csrfToken(), credential: JSON.stringify(credential) });
      window.location.reload();
    } catch (error) {
      showNote(box, friendly(error));
    }
  });
  box.hidden = !(await passkeysOnThisDevice());
}

document.addEventListener("DOMContentLoaded", () => {
  const login = document.querySelector("[data-passkey-login]");
  if (login) { signInPage(login); }
  const account = document.querySelector("[data-passkey-add]");
  if (account) { accountPage(account); }
});
