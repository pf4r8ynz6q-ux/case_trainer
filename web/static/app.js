"use strict";
// Special-character buttons, confirm dialogs and the quiz search. No inline scripts (CSP).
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
    const row = event.target.closest(".tabs, .topics");
    if (!row || row.scrollWidth <= row.clientWidth) { return; }
    if (getComputedStyle(row).flexDirection !== "row") { return; }
    if (Math.abs(event.deltaY) <= Math.abs(event.deltaX)) { return; }
    row.scrollLeft += event.deltaY;
    event.preventDefault();
  }, { passive: false });
  let last = document.querySelector("input.answer:not([disabled])");
  document.addEventListener("focusin", (event) => {
    if (event.target.matches("input.answer")) { last = event.target; }
  });
  document.querySelectorAll("button.char").forEach((button) => {
    button.addEventListener("click", () => {
      if (!last) { return; }
      const start = last.selectionStart ?? last.value.length;
      const end = last.selectionEnd ?? start;
      last.setRangeText(button.dataset.char, start, end, "end");
      last.focus();
    });
  });
  document.querySelectorAll("button[data-confirm]").forEach((button) => {
    button.addEventListener("click", (event) => {
      if (!window.confirm(button.dataset.confirm)) { event.preventDefault(); }
    });
  });
  document.querySelectorAll("form[data-confirm]").forEach((form) => {
    form.addEventListener("submit", (event) => {
      if (!window.confirm(form.dataset.confirm)) { event.preventDefault(); }
    });
  });
  const filter = document.getElementById("filter");
  if (filter) {
    filter.addEventListener("input", () => {
      const query = filter.value.trim().toLowerCase();
      document.querySelectorAll(".quiz-item").forEach((row) => {
        row.hidden = query !== "" && !row.dataset.search.includes(query);
      });
      if (query) { document.querySelectorAll("details").forEach((d) => { d.open = true; }); }
    });
  }
});

// Reference tables: click a row (or press Enter) to show its examples in the box under the table.
// Without JavaScript the examples of every row stay listed below the table instead.
function showCurrentTab(root) {
  const current = root.querySelector(".tabs a[aria-current], .topics a[aria-current]");
  if (!current) { return; }
  const row = current.parentElement;
  const gap = current.getBoundingClientRect().left - row.getBoundingClientRect().left;
  row.scrollLeft += gap - (row.clientWidth - current.offsetWidth) / 2;
}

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
  document.querySelectorAll("a.ref-link").forEach((link) => {
    link.addEventListener("click", (event) => { event.preventDefault(); open(link.href); });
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
