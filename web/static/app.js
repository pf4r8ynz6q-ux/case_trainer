"use strict";
// Special-character buttons, confirm dialogs and the quiz search. No inline scripts (CSP).
let lastAnswerBox = null;  // the answer box the umlaut buttons type into

function insertChar(char) {
  const box = lastAnswerBox && lastAnswerBox.isConnected ? lastAnswerBox
    : document.querySelector("input.answer:not([disabled])");
  if (!box) { return; }
  const start = box.selectionStart ?? box.value.length;
  const end = box.selectionEnd ?? start;
  box.setRangeText(char, start, end, "end");
  box.focus();
}

// What a freshly shown quiz card needs: the word-order pieces, and which box gets the umlauts.
function initQuizCard(root) {
  root.querySelectorAll(".tiles").forEach(initTiles);
  root.querySelectorAll(".pairs").forEach(initPairs);
  root.querySelectorAll(".listen").forEach(initListen);
  lastAnswerBox = root.querySelector("input.answer:not([disabled])");
}

document.addEventListener("DOMContentLoaded", () => {
  const toggle = document.getElementById("menu-toggle");
  if (toggle) {
    const setMenu = (open) => {
      document.body.classList.toggle("menu-open", open);
      toggle.setAttribute("aria-expanded", String(open));
    };
    toggle.addEventListener("click", () => setMenu(!document.body.classList.contains("menu-open")));
    document.getElementById("menu-backdrop").addEventListener("click", () => setMenu(false));
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape") { setMenu(false); }
    });
  }
  // A mouse wheel over the tab rows scrolls them sideways (they have no vertical scroll).
  document.addEventListener("wheel", (event) => {
    const row = event.target.closest(".slides");
    if (!row || row.scrollWidth <= row.clientWidth) { return; }
    if (getComputedStyle(row).flexDirection !== "row") { return; }
    if (Math.abs(event.deltaY) <= Math.abs(event.deltaX)) { return; }
    row.scrollLeft += event.deltaY;
    event.preventDefault();
  }, { passive: false });
  fitAboveKeyboard();
  answerKeys();
  document.addEventListener("focusin", (event) => {
    if (event.target.matches("input.answer")) { lastAnswerBox = event.target; }
  });
  // Delegated, so they keep working after the quiz card is swapped in place (liveQuiz)
  document.addEventListener("click", (event) => {
    const char = event.target.closest("button.char");
    if (char) { insertChar(char.dataset.char); return; }
    const confirmed = event.target.closest("button[data-confirm]");
    if (confirmed && !window.confirm(confirmed.dataset.confirm)) { event.preventDefault(); }
  });
  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!window.confirm(form.dataset.confirm)) { event.preventDefault(); }
    });
  });
  initQuizCard(document);
  initSpeech();
  liveQuiz();
  liveSettings();
  initMenu(document.getElementById("filter"));
  localTimes(document);
  closeNotices();
});

// Times are stored in UTC; show them in the time zone of the device.
function localTimes(root) {
  root.querySelectorAll("time[data-local]").forEach((item) => {
    const moment = new Date(item.dateTime);
    if (Number.isNaN(moment.getTime())) { return; }
    const style = { day: "numeric", month: "short", year: "numeric" };
    if (item.dataset.local === "time") { style.hour = "numeric"; style.minute = "2-digit"; }
    item.textContent = moment.toLocaleString([], style);
  });
}

// The notification at the top: gone at once, and marked as read in the background.
function closeNotices() {
  document.addEventListener("submit", async (event) => {
    const form = event.target;
    if (event.defaultPrevented || !form.matches("form[data-close-notice]") || !window.fetch) {
      return;
    }
    event.preventDefault();
    const box = form.closest(".notice");
    const data = new FormData(form);
    box.hidden = true;
    const main = document.getElementById("main");
    if (main) { main.focus({ preventScroll: true }); }
    try {
      const response = await fetch(form.getAttribute("action"), { method: "POST", body: data,
        credentials: "same-origin", keepalive: true, headers: { "X-Live": "1" } });
      if (!response.ok) { throw new Error(String(response.status)); }
      showUnread((await response.json()).unread);
      box.remove();
    } catch (error) { box.hidden = false; }  // still unread: say so instead of losing it
  });
}

function showUnread(number) {
  const bell = document.querySelector(".bell");
  if (!bell) { return; }
  const count = bell.querySelector(".count");
  count.textContent = String(number);
  count.hidden = number === 0;
  bell.setAttribute("aria-label", `Notifications${number ? `, ${number} unread` : ""}`);
}

// The quiz menu: the search box, and the open and closed sections. A search opens every section
// and closes them again afterwards; only what the user opens or closes is remembered (with the
// account, so it is the same on every device).
function initMenu(filter) {
  if (!filter) { return; }
  const parts = [...document.querySelectorAll("details[data-key]")];
  const openOnes = () => parts.filter((part) => part.open).map((part) => part.dataset.key);
  let known = openOnes();  // what the site has saved
  let sending = false;
  const save = async (last) => {
    const now = openOnes();
    if (filter.value.trim() || now.join() === known.join() || (sending && !last)) { return; }
    known = now;
    sending = true;
    const data = new FormData();
    data.append("_csrf", document.querySelector("input[name=_csrf]").value);
    now.forEach((key) => data.append("open", key));
    try {  // keepalive: it still arrives when the tap after it opens a quiz
      await fetch(filter.dataset.save, { method: "POST", body: data, credentials: "same-origin",
        keepalive: true });
    } catch (error) { /* offline: the next change sends everything again */ }
    sending = false;
    save();  // something else may have been opened or closed meanwhile
  };
  document.addEventListener("toggle", () => save(), true);
  window.addEventListener("pagehide", () => save(true));
  filter.addEventListener("input", () => {
    const query = filter.value.trim().toLowerCase();
    document.querySelectorAll(".quiz-item").forEach((row) => {
      row.hidden = query !== "" && !row.dataset.search.includes(query);
    });
    parts.forEach((part) => { part.open = query !== "" || known.includes(part.dataset.key); });
  });
}

// Bring the chosen section and the chosen guide topic into view in the bars that slide.
function showCurrentTab(root) {
  root.querySelectorAll(".slides a[aria-current]").forEach((current) => {
    const bar = current.parentElement;
    const [from, to] = [bar.getBoundingClientRect(), current.getBoundingClientRect()];
    bar.scrollLeft += to.left - from.left - (bar.clientWidth - to.width) / 2;
    bar.scrollTop += to.top - from.top - (bar.clientHeight - to.height) / 2;
  });
}

// Reference tables: click a row (or press Enter) to show its examples in the box under the table.
// Without JavaScript the examples of every row stay listed below the table instead.
function initReference(root) {
  showCurrentTab(root);
  root.querySelectorAll("table.ref").forEach((table) => {
    const rows = [...table.querySelectorAll("tr.datarow")];
    const box = root.querySelector(".ex-box-body");
    const select = (chosen) => {
      rows.forEach((row) => {
        const on = row === chosen;
        row.classList.toggle("selected", on);
        row.setAttribute("aria-selected", String(on));
      });
      const item = document.getElementById(chosen.dataset.ex);
      box.innerHTML = item.innerHTML;
      box.className = "ex-box-body " + [...item.classList].filter((c) => c.startsWith("m-")).join(" ");
    };
    rows.forEach((row) => {
      row.tabIndex = 0;
      row.addEventListener("click", () => select(row));
      row.addEventListener("keydown", (event) => {
        if (event.key === "Enter" || event.key === " ") { event.preventDefault(); select(row); }
      });
    });
    const first = table.querySelector("tr.selected");
    if (first) { select(first); first.scrollIntoView({ block: "center" }); }
  });
}

// The reference opens beside the quiz question instead of leaving the page.
async function loadIntoPanel(panel, url) {
  const glue = url.includes("?") ? "&" : "?";
  const response = await fetch(url + glue + "fragment=1", { credentials: "same-origin" });
  if (!response.ok) { throw new Error(String(response.status)); }
  const body = panel.querySelector(".ref-body");
  body.innerHTML = await response.text();  // server-rendered, escaped HTML of our own site
  panel.hidden = false;
  document.getElementById("ref-backdrop").hidden = false;
  document.body.classList.add("has-panel");
  initReference(body);
  panel.scrollTop = 0;
}

function closePanel(panel) {
  panel.hidden = true;
  document.getElementById("ref-backdrop").hidden = true;
  document.body.classList.remove("has-panel");
}

document.addEventListener("DOMContentLoaded", () => {
  initReference(document);
  const panel = document.getElementById("ref-panel");
  if (!panel) { return; }
  const open = (url) => loadIntoPanel(panel, url).catch(() => { window.location.href = url; });
  document.addEventListener("click", (event) => {
    const link = event.target.closest("a.ref-link");
    if (link) { event.preventDefault(); open(link.href); }
  });
  panel.addEventListener("click", (event) => {
    const link = event.target.closest("a.tab, .topics a");
    if (link) { event.preventDefault(); open(link.href); }
  });
  document.getElementById("ref-close").addEventListener("click", () => closePanel(panel));
  document.getElementById("ref-backdrop").addEventListener("click", () => closePanel(panel));
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && !panel.hidden) { closePanel(panel); }
  });
});

// Phones and tablets: while the on-screen keyboard is open, the quiz fills exactly the part of the
// screen that is left (body.kb-open in style.css): the question scrolls, and the answer box, the
// umlauts and Check have rows of their own, so nothing can cover the box you type in.
let keyboardCheck = () => {};  // re-run after the quiz card changes
const KEYBOARD_MIN = 120;  // px; less than this is a browser toolbar or a keyboard's shortcut bar

function fitAboveKeyboard() {
  const view = window.visualViewport;
  if (!view || !document.querySelector(".quiz form")) { return; }
  const touch = window.matchMedia("(pointer: coarse)");
  const tallest = new Map();  // page width -> the most height seen, which is without a keyboard
  const update = () => {
    const width = Math.round(view.width * view.scale);
    const height = view.height * view.scale;
    const wasOpen = document.body.classList.contains("kb-open");
    // turned with the keyboard open: this width was never seen without it, so estimate
    const known = tallest.get(width) || (wasOpen ? window.screen.height * 0.8 : 0);
    tallest.set(width, Math.max(known, height, window.innerHeight));
    const typing = document.activeElement && document.activeElement.matches("input.answer");
    const open = Boolean(typing) && touch.matches && view.scale < 1.05  // not while zoomed in
      && tallest.get(width) - height > KEYBOARD_MIN;
    const root = document.documentElement.style;
    root.setProperty("--view-top", `${Math.round(view.offsetTop)}px`);
    root.setProperty("--view-height", `${Math.floor(view.height)}px`);
    document.body.classList.toggle("kb-open", open);
  };
  keyboardCheck = update;
  // Tapping Check (or an umlaut) while typing: keep the focus, and so the keyboard, where it
  // is. Otherwise iOS closes the keyboard on touch-down, the page changes its layout and
  // the button slides away from under the finger, so the tap is lost and needs repeating.
  // The tap is acted on when the finger lifts (a touch stays with the button it started on,
  // even if the page moves), and the browser's own click that may follow is ignored.
  const keepsKeyboard = ".quiz .buttons button, .quiz button.char, .quiz button.piece, "
    + ".quiz .listen button, .quiz button.say";
  let pressed = null;
  let swallowUntil = 0;
  document.addEventListener("pointerdown", (event) => {
    pressed = null;
    if (!document.body.classList.contains("kb-open")) { return; }
    pressed = event.target.closest(keepsKeyboard);
    if (pressed) { event.preventDefault(); }
  });
  document.addEventListener("pointerup", (event) => {
    const button = pressed;
    pressed = null;
    if (!button || event.pointerType === "mouse") { return; }
    event.preventDefault();
    swallowUntil = Date.now() + 600;
    if (button.matches("button.char")) { insertChar(button.dataset.char); return; }
    if (button.type !== "submit") {  // a piece, or Play: its own click handler does the work
      swallowUntil = 0;
      button.click();
      swallowUntil = Date.now() + 600;
    } else if (button.form.requestSubmit) { button.form.requestSubmit(button); } else { button.click(); }
  });
  document.addEventListener("click", (event) => {
    if (Date.now() < swallowUntil && event.target.closest(keepsKeyboard)) {
      event.preventDefault();
      event.stopImmediatePropagation();
    }
  }, true);
  view.addEventListener("resize", update);
  view.addEventListener("scroll", update);
  window.addEventListener("scroll", update, { passive: true });
  document.addEventListener("focusin", update);
  document.addEventListener("focusout", () => setTimeout(update, 50));
  update();
}

// Answer buttons: keys 1 to 9 press them (with a keyboard), as Enter does for typed answers.
function answerKeys() {
  document.addEventListener("keydown", (event) => {
    if (event.ctrlKey || event.metaKey || event.altKey || event.target.matches("input, textarea")) {
      return;
    }
    const buttons = [...document.querySelectorAll("button.choice:not([disabled])")];
    const button = buttons[Number(event.key) - 1];
    if (button) { event.preventDefault(); button.click(); }
  });
}

// Word order: tap the pieces in order to build the sentence in the answer box. The box stays a
// normal text box, so a keyboard works too ("Type instead" brings the phone keyboard back).
function initTiles(tray) {
  const box = tray.closest("form").querySelector(`input[name="${tray.dataset.for}"]`);
  if (!box) { return; }
  const form = tray.closest("form");
  const pieces = [...tray.querySelectorAll("button.piece")];
  const used = [];  // the tapped pieces, in order
  const show = () => {
    box.value = used.map((piece) => piece.textContent).join(" ");
    pieces.forEach((piece) => { piece.disabled = used.includes(piece); });
    tray.querySelector('[data-tile="undo"]').disabled = !used.length;
    tray.querySelector('[data-tile="clear"]').disabled = !used.length;
  };
  const typing = (on) => {
    box.inputMode = on ? "text" : "none";  // "none": no phone keyboard while tapping
    tray.querySelector('[data-tile="keyboard"]').hidden = on;
    form.classList.toggle("typing", on);
    if (on) { box.focus(); }
  };
  pieces.forEach((piece) => piece.addEventListener("click", () => { used.push(piece); show(); }));
  tray.querySelector('[data-tile="undo"]').addEventListener("click", () => { used.pop(); show(); });
  tray.querySelector('[data-tile="clear"]').addEventListener("click", () => {
    used.length = 0; show();
  });
  tray.querySelector('[data-tile="keyboard"]').addEventListener("click", () => typing(true));
  box.addEventListener("input", (event) => {  // typed by hand: the pieces no longer match
    if (event.isTrusted) { used.length = 0; pieces.forEach((piece) => { piece.disabled = false; }); }
  });
  const note = form.querySelector(".instructions[data-tap]");
  if (note) { note.textContent = note.dataset.tap; }
  form.classList.add("tapping");
  tray.hidden = false;
  typing(!window.matchMedia("(pointer: coarse)").matches);
  show();
}

// Check, Next and the answer buttons without reloading the page: the form is sent in the
// background and only the quiz card is replaced with the one in the answer. Anything unusual
// (an error page, a redirect to the results, no network) falls back to a normal page load.
function liveQuiz() {
  if (!window.fetch || !window.DOMParser || !document.querySelector("section.quiz form")) {
    return;
  }
  document.addEventListener("submit", async (event) => {
    const form = event.target;
    const submitter = event.submitter;
    if (event.defaultPrevented || !form.matches("section.quiz form")) { return; }
    if (submitter && submitter.name === "action" && submitter.value === "exit") { return; }
    event.preventDefault();
    if (form.getAttribute("aria-busy") === "true") { return; }  // already on its way
    form.setAttribute("aria-busy", "true");
    if (form.closest("[data-speaks]")) { unlockSpeech(); }
    if (submitter && submitter.name === "action" && submitter.value === "hint") {
      takeHint(form, submitter);
      return;
    }
    if (submitter && submitter.name === "action" && submitter.value === "check") {
      submitter.textContent = "Checking…";  // shown until the answer arrives
    }
    const data = new FormData(form);
    if (submitter && submitter.name) { data.append(submitter.name, submitter.value); }
    let response;
    try {
      const address = form.getAttribute("action") || window.location.href;  // not form.action:
      // the buttons are named "action", which hides that property
      response = await fetch(address, { method: "POST", body: data, credentials: "same-origin",
        headers: { "X-Quiz-Card": "1" } });  // the site then sends only the quiz card
    } catch (error) {
      plainSubmit(form, submitter);
      return;
    }
    const next = response.headers.get("X-Go");  // the round is over: the results (or the menu)
    if (response.ok && next) { window.location.href = next; return; }
    const kind = response.headers.get("Content-Type") || "";
    if (!response.ok || !kind.includes("text/html")) { plainSubmit(form, submitter); return; }
    const page = new DOMParser().parseFromString(await response.text(), "text/html");
    const fresh = page.querySelector("section.quiz");
    if (!fresh) { window.location.href = response.url; return; }  // an unexpected page
    showCard(document.adoptNode(fresh), fresh.dataset.title || page.title);
  });
}

// Hint: only the text is added to the card, so what was typed or tapped so far stays as it is,
// and on a phone the keyboard stays open.
async function takeHint(form, button) {
  const data = new FormData(form);
  data.append("action", "hint");
  let fresh = null;
  try {
    const response = await fetch(form.getAttribute("action"), { method: "POST", body: data,
      credentials: "same-origin", headers: { "X-Quiz-Card": "1" } });
    if (response.ok) {
      const page = new DOMParser().parseFromString(await response.text(), "text/html");
      const card = page.querySelector("section.quiz");  // answered in another tab meanwhile
      if (card) { showCard(document.adoptNode(card), card.dataset.title); return; }
      fresh = page.querySelector(".hints");
    }
  } catch (error) { fresh = null; }
  if (!fresh) { plainSubmit(form, button); return; }
  form.removeAttribute("aria-busy");
  const box = form.querySelector(".hints");
  box.innerHTML = fresh.innerHTML;  // server-rendered, escaped HTML of our own site
  button.textContent = "More help";
  if (fresh.dataset.more === "0") {
    const next = form.querySelector("input.answer, button.choice, button[value='skip']");
    if (document.activeElement === button && next) { next.focus({ preventScroll: true }); }
    button.hidden = true;
  }
  if (document.body.classList.contains("kb-open")) { box.scrollTop = box.scrollHeight; }
  else { box.scrollIntoView({ block: "nearest" }); }
}

// Switches and choices on the settings pages (form[data-live]) without a page load: the form is
// sent in the background, then the page takes over the new look and content, and the focus stays
// where it was. If anything goes wrong the form is sent the ordinary way.
function liveSettings() {
  if (!window.fetch || !window.DOMParser) { return; }
  document.addEventListener("submit", async (event) => {
    const form = event.target;
    const submitter = event.submitter;
    if (event.defaultPrevented || !form.matches("form[data-live]")) { return; }
    event.preventDefault();
    if (form.getAttribute("aria-busy") === "true") { return; }
    form.setAttribute("aria-busy", "true");
    const data = new FormData(form);
    if (submitter && submitter.name) { data.append(submitter.name, submitter.value); }
    let page;
    try {
      const response = await fetch(form.getAttribute("action"),
        { method: "POST", body: data, credentials: "same-origin" });
      if (!response.ok) { throw new Error(String(response.status)); }
      page = new DOMParser().parseFromString(await response.text(), "text/html");
      if (!page.querySelector("main .settings")) { throw new Error("another page"); }
    } catch (error) {
      plainSubmit(form, submitter);
      return;
    }
    const root = document.documentElement;
    root.className = `${page.documentElement.className} js`;
    ["data-theme", "data-cb"].forEach((name) => {
      const value = page.documentElement.getAttribute(name);
      if (value === null) { root.removeAttribute(name); } else { root.setAttribute(name, value); }
    });
    localTimes(page);
    ["#main", ".tools", ".bell"].forEach((part) => {
      const old = document.querySelector(part);
      const fresh = page.querySelector(part);
      if (old && fresh) { old.replaceWith(document.adoptNode(fresh)); }
    });
    const pressed = submitter && submitter.id && document.getElementById(submitter.id);
    if (pressed) { pressed.focus({ preventScroll: true }); }
  });
}

function plainSubmit(form, submitter) {
  if (submitter && submitter.name) {
    const field = document.createElement("input");
    field.type = "hidden";
    field.name = submitter.name;
    field.value = submitter.value;
    form.appendChild(field);
  }
  form.submit();  // does not fire "submit" again
}

function showCard(card, title) {
  const old = document.querySelector("section.quiz");
  const wasTop = old.getBoundingClientRect().top;
  old.replaceWith(card);
  document.title = title;
  initQuizCard(card);
  speakCard(card);
  keyboardCheck();
  const feedback = card.querySelector(".feedback");
  const focus = card.querySelector("[autofocus]:not([disabled])")
    || card.querySelector("input.answer:not([disabled]), button.choice:not([disabled])");
  if (focus) { focus.focus({ preventScroll: true }); }
  const fitted = document.body.classList.contains("kb-open");  // all in view, nothing to scroll
  const calm = window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (feedback) {
    feedback.classList.add("fresh");
    if (!fitted) {
      feedback.scrollIntoView({ block: "nearest", behavior: calm ? "auto" : "smooth" });
    }
    const ok = feedback.classList.contains("ok");
    if (!ok && navigator.vibrate && window.matchMedia("(pointer: coarse)").matches) {
      navigator.vibrate(35);
    }
  } else if (wasTop < 0 && !fitted) {
    card.scrollIntoView({ block: "start" });
  }
  const say = document.getElementById("announce");
  if (say) {  // screen readers: the new card is not announced by itself
    say.textContent = feedback ? feedback.textContent.replace(/\s+/g, " ").trim()
      : (card.querySelector(".prompt") || card).textContent.replace(/\s+/g, " ").trim();
  }
}

// Matching pairs: tap a word, then its meaning. The meaning's letter goes into the word's box,
// so Check sends the same form as typing the letters would. Tap a matched word to undo it.
function initPairs(board) {
  const form = board.closest("form");
  const words = [...board.querySelectorAll("button.pw")];
  const meanings = [...board.querySelectorAll("button.pm")];
  let picked = null;
  const boxOf = (word) => form.querySelector(`input[name="${word.dataset.box}"]`);
  const show = () => {
    const used = new Map(words.map((word) => [boxOf(word).value, word]));
    words.forEach((word, idx) => {
      const letter = boxOf(word).value;
      word.classList.toggle("picked", word === picked);
      word.dataset.n = letter ? String(idx + 1) : "";
      word.setAttribute("aria-pressed", String(word === picked));
    });
    meanings.forEach((meaning) => {
      const owner = used.get(meaning.dataset.letter);
      meaning.dataset.n = owner ? String(words.indexOf(owner) + 1) : "";
    });
  };
  words.forEach((word) => word.addEventListener("click", () => {
    boxOf(word).value = "";  // a matched word is freed again
    picked = word;
    show();
  }));
  meanings.forEach((meaning) => meaning.addEventListener("click", () => {
    if (!picked) { return; }
    words.forEach((word) => {  // a meaning belongs to one word only
      if (boxOf(word).value === meaning.dataset.letter) { boxOf(word).value = ""; }
    });
    boxOf(picked).value = meaning.dataset.letter;
    picked = words.find((word) => !boxOf(word).value) || null;
    show();
  }));
  const note = form.querySelector(".instructions[data-tap]");
  if (note) { note.textContent = note.dataset.tap; }
  form.classList.add("matching");
  board.hidden = false;
  picked = words.find((word) => !boxOf(word).value) || null;
  show();
}

// Reading aloud with the device's German voice: the speaker buttons (web/templates/_say.html),
// the listening quizzes, and every answer when that is switched on in Settings.
const speech = {
  listen: null,     // sentence of the listening question on screen, once it is fetched
  current: null,    // what is being read; kept here so that the browser does not drop it early
  button: null,     // the button that started it
  answered: "",     // answer that was read by itself last, so that a retype does not repeat it
  unlocked: false,  // iPhone and iPad only speak by themselves after a tap has made them speak
};

// Safari (iPhone and iPad) fills in the voices a little after the page has loaded, so an empty
// list at first is normal: wait for the browser to say the list is ready (or a short time).
function loadVoices() {
  const synth = window.speechSynthesis;
  return new Promise((resolve) => {
    const ready = synth.getVoices();
    if (ready.length) { resolve(ready); return; }
    const done = () => {
      synth.removeEventListener("voiceschanged", done);
      resolve(synth.getVoices());
    };
    synth.addEventListener("voiceschanged", done);
    setTimeout(done, 1500);  // some browsers never send the event
  });
}

function germanVoice(voices) {
  return voices.find((voice) => voice.lang === "de-DE")
    || voices.find((voice) => voice.lang.toLowerCase().startsWith("de")) || null;
}

function stopSpeaking() {
  if (!window.speechSynthesis) { return; }
  if (speech.button) { speech.button.classList.remove("speaking"); }
  speech.button = null;
  speech.current = null;
  window.speechSynthesis.cancel();
}

// Reads the text; resolves to false when the device has no German voice.
async function speak(text, rate, button) {
  stopSpeaking();
  const spoken = new SpeechSynthesisUtterance(text);
  spoken.lang = "de-DE";
  spoken.rate = rate;
  speech.current = spoken;
  speech.button = button || null;
  const finished = () => {
    if (speech.current !== spoken) { return; }  // something else is being read by now
    if (speech.button) { speech.button.classList.remove("speaking"); }
    speech.button = null;
    speech.current = null;
  };
  spoken.addEventListener("end", finished);
  spoken.addEventListener("error", finished);
  if (button) { button.classList.add("speaking"); }
  const voice = germanVoice(await loadVoices());
  if (speech.current !== spoken) { return true; }  // stopped while the voices were loading
  if (voice) { spoken.voice = voice; }
  window.speechSynthesis.speak(spoken);
  return voice !== null;
}

function initSpeech() {
  if (!window.speechSynthesis) { return; }
  loadVoices();  // so that the first tap does not have to wait for them
  document.addEventListener("click", async (event) => {
    const button = event.target.closest("button.say");
    if (!button) { return; }
    speech.unlocked = true;
    if (speech.button === button) { stopSpeaking(); return; }  // a second tap stops
    const found = await speak(button.dataset.text, 0.95, button);
    if (!found && !document.querySelector(".no-voice")) {
      const note = document.createElement("span");
      note.className = "no-voice muted small";
      note.setAttribute("role", "status");
      note.textContent = " No German voice found on this device: the accent may be off.";
      button.after(note);
    }
  });
  window.addEventListener("pagehide", stopSpeaking);
}

// Called while the tap on Check is being handled: an empty text, so that the answer may be read
// when it arrives a moment later.
function unlockSpeech() {
  if (speech.unlocked || !window.speechSynthesis) { return; }
  speech.unlocked = true;
  const silent = new SpeechSynthesisUtterance(" ");
  silent.volume = 0;
  window.speechSynthesis.speak(silent);
}

// A new card is on screen: read the answer if that is switched on, and stop at a new question.
function speakCard(card) {
  if (!window.speechSynthesis) { return; }
  if (card.querySelector("form.phase-0")) { stopSpeaking(); speech.answered = ""; return; }
  const text = card.dataset.auto;
  if (!text || text === speech.answered) { return; }
  speech.answered = text;
  speak(text, 0.95, card.querySelector(".feedback button.say"));
}

async function sentence(box) {
  if (speech.listen === null) {
    const response = await fetch(box.dataset.say, { credentials: "same-origin" });
    if (!response.ok) { throw new Error(String(response.status)); }
    speech.listen = (await response.json()).text;
  }
  return speech.listen;
}

function initListen(box) {
  speech.listen = null;  // a new question
  const note = box.querySelector(".listen-note");
  if (!window.speechSynthesis) {
    note.textContent = "This browser cannot read text aloud. Use “Show the sentence” instead.";
  }
  box.querySelectorAll("button[data-rate]").forEach((button) => {
    button.addEventListener("click", async () => {
      if (!window.speechSynthesis) { return; }
      try {
        if (!(await speak(await sentence(box), Number(button.dataset.rate)))) {
          note.textContent = "No German voice found on this device: the accent may be off.";
        }
      } catch (error) {
        note.textContent = "The sentence could not be loaded. Try again.";
      }
      const answer = box.closest("form").querySelector("input.answer:not([disabled])");
      if (answer && !window.matchMedia("(pointer: coarse)").matches) { answer.focus(); }
    });
  });
  const reveal = box.querySelector("[data-reveal]");
  if (reveal) {
    reveal.addEventListener("click", async () => {
      try { note.textContent = await sentence(box); } catch (error) {
        note.textContent = "The sentence could not be loaded. Try again.";
      }
    });
  }
}
