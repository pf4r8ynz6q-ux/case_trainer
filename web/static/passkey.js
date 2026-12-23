"use strict";
// Sign-in with a passkey (Face ID, fingerprint or device PIN). Shown only where the browser offers passkeys.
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
  if (error && error.name === "NotAllowedError") { return "The passkey was cancelled or timed out."; }
  if (error && error.name === "InvalidStateError") { return "This device is already set up."; }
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

// Sign-in page: the button below the password form.
async function signInPage(box) {
  const go = box.querySelector("[data-passkey-go]");
  go.addEventListener("click", async () => {
    showNote(box, "");
    try {
      const options = await post("/login/passkey/options", { _csrf: csrfToken() });
      options.challenge = fromBase64Url(options.challenge);
      const credential = await navigator.credentials.get({ publicKey: options });
      const sent = await post("/login/passkey" + window.location.search,
        { _csrf: csrfToken(), credential: JSON.stringify(credential) });
      window.location.href = sent.next;
    } catch (error) {
      showNote(box, friendly(error));
    }
  });
  box.hidden = !(await passkeysOnThisDevice());
}

// Settings, Security: the switch (or "Add this device") opens a small form. The password is checked
// on the server, then the device asks for Face ID, a fingerprint or its PIN.
async function settingsPage(form) {
  const opener = document.querySelector("[data-passkey-open]");
  const current = form.querySelector("[data-passkey-current]");
  opener.addEventListener("click", () => {
    form.hidden = !form.hidden;
    opener.setAttribute("aria-expanded", String(!form.hidden));
    if (!form.hidden) { current.focus(); }
  });
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    const go = form.querySelector("button");
    showNote(form, "");
    go.disabled = true;  // one question at a time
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
      showNote(form, friendly(error));
      go.disabled = false;
    }
  });
  if (await passkeysOnThisDevice()) {
    opener.disabled = false;
    opener.hidden = false;
  } else {
    const why = document.querySelector("[data-passkey-why]");
    if (why) { why.textContent = "This browser or device does not offer passkeys."; }
  }
}

// Quiz menu, once after signing up: a suggestion, only on devices that can do it.
async function offerPasskey(box) {
  box.querySelector("[data-offer-close]").addEventListener("click", () => {
    box.remove();
    document.getElementById("main").focus({ preventScroll: true });
  });
  box.hidden = !(await passkeysOnThisDevice());
}

document.addEventListener("DOMContentLoaded", () => {
  const offer = document.querySelector("[data-passkey-offer]");
  if (offer) { offerPasskey(offer); }
  const login = document.querySelector("[data-passkey-login]");
  if (login) { signInPage(login); }
  const setup = document.querySelector("[data-passkey-add]");
  if (setup) { settingsPage(setup); }
});
