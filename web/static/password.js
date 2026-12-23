"use strict";
// Choosing a new password: how strong it is while you type, a suggestion, and Show.
// Everything here happens in the browser; web/passwords.py has the same rules and the last word.

const LOOKALIKES = { 0: "o", 1: "i", 3: "e", 4: "a", 5: "s", 7: "t", "@": "a", $: "s", "!": "i" };

function withoutRows(text, rows) {
  let rest = text;
  rows.forEach((row) => [row, [...row].reverse().join("")].forEach((line) => {
    for (let size = line.length; size > 3; size -= 1) {
      for (let start = 0; start + size <= line.length; start += 1) {
        rest = rest.split(line.slice(start, start + size)).join("");
      }
    }
  }));
  return rest;
}

// Why the password is easy to guess, or "".
function easyToGuess(password, rules) {
  const text = password.toLowerCase();
  if (new Set(text).size < 6 || (text + text).slice(1, -1).includes(text)) {
    return "It repeats itself too much.";
  }
  if (withoutRows(text, rules.rows).length < 6) { return "Rows of letters or numbers are guessed first."; }
  const letters = (part) => part.replace(/[^\p{L}]/gu, "").length;
  const mine = rules.names().filter((name) => name.length > 2).find((name) => text.includes(name)
    && letters(text.split(name).join("")) < 5);
  if (mine) { return "Your name is most of it. Use other words."; }
  const plain = [...text].map((char) => LOOKALIKES[char] || char).join("");
  const rest = rules.common.reduce((left, word) => left.split(word).join(""), plain);
  if (rest !== plain && letters(rest) < 5) {
    return "Very common words are guessed first.";
  }
  return "";
}

// {level: 0 to 4, name, tip}
function strength(password, rules) {
  if (!password) { return { level: 0, name: "", tip: "" }; }
  const missing = rules.least - [...password].length;
  if (missing > 0) {
    return { level: 1, name: "Too short",
      tip: `${missing} more character${missing === 1 ? "" : "s"}. Add another word.` };
  }
  const easy = easyToGuess(password, rules);
  if (easy) { return { level: 1, name: "Weak", tip: easy }; }
  const kinds = [/\p{Ll}/u, /\p{Lu}/u, /\p{N}/u, /[^\p{L}\p{N}]/u]
    .filter((kind) => kind.test(password)).length;
  const points = [...password].length + 2 * (kinds - 1);
  if (points >= 20) { return { level: 4, name: "Strong", tip: "" }; }
  if (points >= 16) { return { level: 3, name: "Good", tip: "One more word makes it strong." }; }
  return { level: 2, name: "Fair", tip: "Add another word to make it stronger." };
}

// A whole number from 0 to limit - 1, each equally likely.
function pick(limit) {
  const box = new Uint32Array(1);
  const end = Math.floor(2 ** 32 / limit) * limit;
  do { window.crypto.getRandomValues(box); } while (box[0] >= end);
  return box[0] % limit;
}

function suggestion(words) {
  const chosen = new Set();
  while (chosen.size < 4) { chosen.add(words[pick(words.length)]); }
  return [...chosen, String(10 + pick(90))].join("-");
}

function initNewPassword(box) {
  const form = box.closest("form");
  const [first, second] = box.querySelectorAll("input");
  const [bar, tip, note] = [".strength", ".strength-tip", "[data-pw-note]"]
    .map((part) => box.querySelector(part));
  const show = box.querySelector("[data-pw-show]");
  const value = (name) => ((form.elements[name] || {}).value || "").toLowerCase();
  const rules = { least: Number(box.dataset.least), common: box.dataset.common.split(" "),
    rows: box.dataset.rows.split(" "),
    names: () => [value("username"), value("email"), value("email").split("@")[0]] };
  const update = () => {
    const now = strength(first.value, rules);
    bar.dataset.level = String(now.level);
    bar.hidden = tip.hidden = now.level === 0;
    const text = [now.name, now.tip].filter(Boolean).join(". ").replace("..", ".");
    if (tip.textContent !== text) { tip.textContent = text; }
    second.setCustomValidity(second.value && second.value !== first.value
      ? "The two passwords differ." : "");
  };
  const visible = (on) => {
    first.type = second.type = on ? "text" : "password";
    show.textContent = on ? "Hide" : "Show";
    show.setAttribute("aria-pressed", String(on));
  };
  box.querySelector("[data-pw-suggest]").addEventListener("click", () => {
    first.value = second.value = suggestion(box.dataset.words.split(" "));
    visible(true);
    note.hidden = false;
    note.textContent = "Filled in below, too. Save it in your password manager or write it down "
      + "before you go on. Tap again for another one.";
    update();
  });
  show.addEventListener("click", () => visible(first.type === "password"));
  form.addEventListener("input", (event) => {
    if (event.target === first) { note.hidden = true; }
    update();
  });
  // hidden again before it is sent: password managers save password boxes, and browsers remember
  // what was typed into plain ones
  form.addEventListener("submit", () => visible(false));
  box.querySelector(".pw-tools").hidden = false;
  update();
}

document.addEventListener("DOMContentLoaded", () => {
  document.querySelectorAll("[data-new-password]").forEach(initNewPassword);
});
