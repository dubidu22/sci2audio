// The sci2audio interface's one script (#77, D-101): talks to the JSON API of this server
// only. Its strings come from the page's data block, in the page's language (D-256,
// D-288 to D-291).
"use strict";

const ANNOUNCE_EVERY = 30000; // ms between progress announcements, phase changes aside (D-253)
const LOST_AFTER = 5000; // ms an event stream may stay away before the page says the server is lost
const SHELF_EVERY = 2000; // ms between the shelf's questions on a page that holds no stream of the job

let STRINGS = {};

// A text with plural forms picks `one` for exactly 1, else `other`, by the value `n`: the
// rule of English and German (D-290).
function tr(key, values) {
  let text = STRINGS[key];
  if (text === undefined && values && "n" in values) {
    text = STRINGS[`${key}.${Number(values.n) === 1 ? "one" : "other"}`];
  }
  text = text ?? key;
  return text.replace(/\{(\w+)\}/g, (all, name) => (values && name in values ? values[name] : all));
}

// A decimal number with the page language's decimal sign, no trailing zeros, no grouping.
function decimal(value) {
  const text = Number(value).toFixed(2).replace(/\.?0+$/, "");
  return text.replace(".", STRINGS["common.decimal"] ?? ".");
}

// ---- the speed field (#651, templates/_speed.html) ------------------------------------------
// A speed always shows two decimals in the page's language, so its width never jumps.
function speedText(value) {
  return Number(value).toFixed(2).replace(".", STRINGS["common.decimal"] ?? ".");
}

// The speed a person typed: digits with a decimal comma or point, a × or x after them if
// they like; NaN for anything else (a sign, a letter, two decimal signs, nothing).
function parseSpeed(text) {
  const match = /^\s*(\d{0,3}(?:[.,]\d*)?)\s*[×xX]?\s*$/.exec(String(text));
  if (!match || !/\d/.test(match[1])) return NaN;
  return Number(match[1].replace(",", "."));
}

// A speed rounded to 0.01 and kept within its field's limits.
function roundSpeed(value, min, max) {
  return Math.min(max, Math.max(min, Math.round(value * 100) / 100));
}

const SPEED_KEYS = { ArrowUp: 0.01, ArrowDown: -0.01, PageUp: 0.1, PageDown: -0.1 };

// Wires a speed field: arrows ±0.01, Page keys ±0.10, Home and End the limits, its − and +
// buttons ±0.05; typed text is used on Enter or on leaving the field. Text that is no number
// marks the field invalid and shows its hint; leaving it then puts the last speed back.
// `said(value)` is the text screen readers hear; `changed(value)` is called on every change
// the person made (not on `set` from the page's own code).
function speedField(root, said, changed) {
  const min = Number(root.dataset.min);
  const max = Number(root.dataset.max);
  const box = root.querySelector(".speed-box");
  const hint = root.querySelector(".speed-hint");
  const steps = root.querySelectorAll(".speed-step");
  let value = roundSpeed(Number(box.dataset.value) || 1, min, max);

  function show() {
    box.value = speedText(value);
    box.setAttribute("aria-valuenow", value.toFixed(2));
    box.setAttribute("aria-valuetext", said(value));
    box.removeAttribute("aria-invalid");
    hint.hidden = true;
    // aria-disabled, not disabled: a button at its limit keeps the focus
    for (const step of steps) {
      const end = Number(step.dataset.by) < 0 ? value <= min : value >= max;
      step.setAttribute("aria-disabled", String(end));
    }
  }
  function set(to, byPerson) {
    const next = roundSpeed(to, min, max);
    const moved = next !== value;
    value = next;
    show();
    if (moved && byPerson) changed(value);
    return moved;
  }
  function commit() {
    const typed = parseSpeed(box.value);
    if (Number.isNaN(typed)) show(); // nothing is used: the last speed comes back
    else set(typed, true);
  }
  box.addEventListener("input", () => {
    const wrong = Number.isNaN(parseSpeed(box.value));
    if (wrong) box.setAttribute("aria-invalid", "true");
    else box.removeAttribute("aria-invalid");
    hint.hidden = !wrong;
  });
  box.addEventListener("change", commit);
  box.addEventListener("focus", () => box.select());
  box.addEventListener("keydown", (event) => {
    if (event.altKey || event.ctrlKey || event.metaKey) return;
    const typed = parseSpeed(box.value);
    const from = Number.isNaN(typed) ? value : typed;
    if (event.key in SPEED_KEYS) set(from + SPEED_KEYS[event.key], true);
    else if (event.key === "Home") set(min, true);
    else if (event.key === "End") set(max, true);
    else if (event.key === "Enter") {
      commit();
      return; // a form around it may still be sent (Settings)
    } else return;
    event.preventDefault();
    box.select();
  });
  for (const step of steps) {
    step.addEventListener("click", () => set(value + Number(step.dataset.by), true));
    step.disabled = false; // drawn disabled: a click before this ran would be lost (#350)
  }
  show();
  box.disabled = false; // drawn disabled: what is typed before this ran would be lost (#350)
  return {
    get value() {
      return value;
    },
    set,
  };
}

// The voice's speed: a slider for dragging, the speed field beside it for an exact value;
// both move together (#651).
function voiceSpeed(slider, onChange = () => {}) {
  const field = slider.parentElement.querySelector(".speed-field");
  const said = (value) => tr("voice.speed_value", { value: speedText(value) });
  const exact = speedField(field, said, (value) => {
    slider.value = value.toFixed(2);
    slider.setAttribute("aria-valuetext", said(value));
    onChange(value);
  });
  function slid() {
    exact.set(Number(slider.value), false);
    slider.setAttribute("aria-valuetext", said(Number(slider.value)));
    onChange(Number(slider.value));
  }
  slider.addEventListener("input", slid);
  slid();
  return () => exact.value;
}

// An error in the page's language: the table's sentence for its kind, then the app's own
// words as details in English (D-291); an unknown kind shows those words alone.
function failureOf(kind, words) {
  const reason = kind ? STRINGS[`error.${kind}`] : undefined;
  return reason === undefined ? { text: words || "" } : { text: reason, details: words };
}

function explain(error) {
  return error.failure || error.message;
}

function say(said, focus) {
  const message = document.getElementById("message");
  if (!message) return;
  sayIn(message, said);
  if (focus) message.focus();
}

// `said`, a string or failureOf's words, written into `element`
function sayIn(element, said) {
  if (typeof said === "string") {
    element.textContent = said;
    return;
  }
  element.textContent = said.text;
  if (said.details) {
    const details = document.createElement("span");
    details.lang = "en";
    details.textContent = said.details;
    element.append(` ${tr("common.details")} `, details);
  }
}

async function answer(url, options) {
  try {
    return await fetch(url, Object.assign({ credentials: "same-origin" }, options));
  } catch (error) {
    throw new Error(tr("js.lost"));
  }
}

// shared with the download, which reads a file, not JSON, when it is not refused
function refusal(response, data) {
  const failure = new Error(data.message || response.statusText);
  failure.kind = data.error;
  failure.data = data;
  failure.failure = failureOf(data.error, data.message || response.statusText);
  return failure;
}

async function send(url, options) {
  const response = await answer(url, options);
  const data = response.status === 204 ? {} : await response.json().catch(() => ({}));
  if (!response.ok) throw refusal(response, data);
  return data;
}

function json(method, body) {
  return { method, headers: { "content-type": "application/json" }, body: JSON.stringify(body) };
}

function documentGlossary(id, wire) {
  const box = document.getElementById("document-glossary");
  if (!box) return;
  const control = key => document.getElementById("override-" + key);
  const keys = ["meaning", "full", "say"];
  const status = control("status");
  const language = control("language");
  const short = control("short");
  let rows = JSON.parse(box.dataset.rows);
  const selected = row => row.language === language.value && row.short === short.value.trim();
  function load() {
    const row = rows.find(selected);
    for (const key of keys) control(key).value = row?.fields[key] || "";
    control("reset").disabled = !row;
  }
  function show() {
    control("saved").replaceChildren(...rows.map(row => {
      const button = document.createElement("button");
      button.type = "button";
      button.className = "sm";
      button.textContent = row.short + " · " + row.language.toUpperCase() + (row.unused ? " · " + box.dataset.unused : "");
      button.addEventListener("click", () => {
        language.value = row.language;
        short.value = row.short;
        load();
        control("meaning").focus();
      });
      return button;
    }));
    load();
  }
  async function save(reset) {
    const fields = {};
    if (!reset) {
      for (const key of keys) {
        const value = control(key).value.trim();
        if (value) fields[key] = value;
      }
    }
    const row = { language: language.value, short: short.value.trim(), fields };
    box.disabled = true;
    try {
      await send("/api/v1/documents/" + id + "/abbreviation", json("PUT", row));
      rows = rows.filter(other => !selected(other));
      if (Object.keys(fields).length) rows.push(row);
      show();
      status.textContent = status.dataset.saved;
    } catch (error) {
      status.textContent = explain(error);
    } finally {
      box.disabled = false;
      short.focus();
    }
  }
  short.addEventListener("change", load);
  language.addEventListener("change", load);
  wire(control("save"), () => save(false));
  wire(control("reset"), () => save(true));
  show();
  function reveal() {
    if (location.hash === "#document-glossary") {
      box.closest("details").open = true;
      box.focus();
    }
  }
  window.addEventListener("hashchange", reveal);
  reveal();
}

function reloadAt(hash) {
  history.replaceState(null, "", `${location.pathname}#${hash}`);
  location.reload();
}

// The element the page put the focus on as it loaded (`focusTarget`), if any: until the
// person moves the focus away from it, or from the page's start, the page may move it
let placed = null;

// A page that follows a job reloads when the job ends: a job's page at its result, the
// document page at the step's heading after an analysis. That element takes the focus when
// the person asked for the end (Pause, Cancel) or has not moved the focus from where the
// page or their click left it (the page's start, the element the page focused on load, the
// message Update or Analyse focuses); a person who went on keeps their place: the reloaded
// page gives the focus back to the element they were on, when it has one with the same id
// (#1147, #2024).
function reloadKeepingPlace(fragment, asked) {
  const now = document.activeElement;
  const untouched = !now || now === document.body || now === placed
    || now === document.getElementById("message");
  if (asked || untouched) {
    reloadAt(fragment);
    return;
  }
  history.replaceState({ focusBack: now.id || "" }, "", location.pathname + location.search);
  location.reload();
}

// True on a page reloaded by `reloadKeepingPlace` for a person who had moved on: nothing
// else takes the focus from where `focusTarget` gave it back
function focusKept() {
  return Boolean(history.state && typeof history.state.focusBack === "string");
}

// Follows a job's events (D-201): `progress` gets each progress, `end` the final job. A
// stream that breaks off is reopened by the browser on its own and stays CONNECTING while
// the server is away, so a stream that hasn't reopened LOST_AFTER ms after an error counts
// as lost: the page says so and stops trying.
// A page holds one stream per job, however many parts of it follow that job (#409): a
// browser keeps at most six connections to this server, and every open stream holds one
// for as long as its job runs. A part that follows later gets the latest progress at once.
// `quiet` is for a part that only shows the job on the side (the rail's shelf): it adds no
// word when the stream is lost, since the page's own part says so.
const STREAMS = new Map();

function follow(url, progress, end, quiet) {
  const part = { progress, end, quiet };
  const known = STREAMS.get(url);
  if (known) {
    known.parts.push(part);
    if (known.last) progress(known.last);
    return;
  }
  const events = new EventSource(url);
  const stream = { parts: [part], last: null };
  STREAMS.set(url, stream);
  let ended = false;
  let waiting = null;
  function told(shown) {
    stream.last = shown;
    stream.parts.forEach((each) => each.progress(shown));
  }
  function lost() {
    clearTimeout(waiting);
    events.close();
    STREAMS.delete(url);
    if (stream.parts.some((each) => !each.quiet)) say(tr("js.lost"), true);
  }
  events.addEventListener("open", () => {
    clearTimeout(waiting);
    waiting = null;
  });
  events.addEventListener("snapshot", (event) => {
    const job = JSON.parse(event.data);
    if (job.progress) told(job.progress);
  });
  events.addEventListener("progress", (event) => told(JSON.parse(event.data) || {}));
  events.addEventListener("end", (event) => {
    ended = true;
    events.close();
    STREAMS.delete(url);
    const job = JSON.parse(event.data);
    stream.parts.forEach((each) => each.end(job));
  });
  events.addEventListener("error", () => {
    if (ended) return;
    if (events.readyState === EventSource.CLOSED) lost();
    else if (waiting === null) waiting = setTimeout(lost, LOST_AFTER);
  });
}

// ---- the start page --------------------------------------------------------------------

async function openAndAnalyse(store) {
  say(tr("js.opening"));
  try {
    const doc = await store();
    try {
      await send("/api/v1/jobs", json("POST", { kind: "script", document: doc.id, settings: {} }));
    } catch (error) {
      // busy: the document page shows the running job and an Analyse button
    }
    location.assign(`/documents/${doc.id}`);
  } catch (error) {
    say(explain(error), true);
  }
}

function startPage() {
  const fileForm = document.getElementById("open-file");
  if (fileForm) {
    const open = () => {
      const body = new FormData(fileForm);
      openAndAnalyse(() => send(fileForm.dataset.api, { method: "POST", body }));
    };
    fileForm.addEventListener("submit", (event) => {
      event.preventDefault();
      open();
    });
    dropOnto(fileForm, open);
  }
  const textForm = document.getElementById("open-text");
  if (textForm) {
    textForm.addEventListener("submit", (event) => {
      event.preventDefault();
      const fields = new FormData(textForm);
      const body = { text: fields.get("text"), name: fields.get("name") || "" };
      openAndAnalyse(() => send(textForm.dataset.api, json("POST", body)));
    });
  }
}

// A file dropped onto the opener (#417): one file becomes the chosen file and opens as
// "Open and analyse" does (same request, so the same errors and size limit); the file
// input stays the keyboard way. The hint names dropping only once this is wired.
function dropOnto(form, open) {
  const input = form.querySelector('input[type="file"]');
  if (!input) return;
  let depth = 0; // dragenter and dragleave come for every child the file passes over
  const over = (on) => form.classList.toggle("over", on);
  const carriesFiles = (event) => [...(event.dataTransfer?.types || [])].includes("Files");
  form.addEventListener("dragenter", (event) => {
    if (!carriesFiles(event)) return;
    event.preventDefault();
    depth += 1;
    over(true);
  });
  form.addEventListener("dragover", (event) => {
    if (!carriesFiles(event)) return;
    event.preventDefault();
    event.dataTransfer.dropEffect = "copy";
  });
  form.addEventListener("dragleave", () => {
    depth = Math.max(depth - 1, 0);
    if (!depth) over(false);
  });
  form.addEventListener("drop", (event) => {
    if (!carriesFiles(event)) return;
    event.preventDefault();
    depth = 0;
    over(false);
    const dropped = event.dataTransfer.files;
    if (dropped.length !== 1) {
      say(tr("js.drop_one"), true);
      return;
    }
    input.files = dropped;
    open();
  });
  // a file dropped beside the opener would open in the tab and leave the app: the page
  // takes no file anywhere else (#446)
  for (const type of ["dragover", "drop"]) {
    document.addEventListener(type, (event) => {
      if (!carriesFiles(event) || form.contains(event.target)) return;
      event.preventDefault();
      event.dataTransfer.dropEffect = "none";
    });
  }
  const hint = document.getElementById("drop-hint");
  if (hint) hint.hidden = false;
}

// ---- the library's search (#416) ---------------------------------------------------------

// The text as the server's `library.folded` compares it: case and accents aside.
function folded(text) {
  return text.toLowerCase().normalize("NFKD").replace(/\p{M}/gu, "").replaceAll("ß", "ss");
}

// Filters the rows in place as the person types; the form itself still works (GET /?q=).
function librarySearch() {
  const form = document.getElementById("search");
  const input = document.getElementById("q");
  const region = document.getElementById("library");
  const none = document.getElementById("no-match");
  if (!form || !input || !region || !none) return;
  // a document is a row group: its row and the line of its actions (#1514)
  const rows = [...region.querySelectorAll("tbody[data-find]")];
  const filter = () => {
    // folded and cut as the server cuts it (#462), so the script and the page agree
    const query = input.value.split(/\s+/).filter(Boolean).join(" ").slice(0, 200);
    const words = folded(query).split(/\s+/).filter(Boolean);
    let shown = 0;
    for (const row of rows) {
      row.hidden = !words.every((word) => row.dataset.find.includes(word));
      if (!row.hidden) shown += 1;
    }
    const resume = document.getElementById("library-continue");
    if (resume) resume.hidden = Boolean(query);
    region.hidden = shown === 0;
    none.textContent = shown === 0 ? tr("library.search_none", { q: query }) : "";
    const url = new URL(location.href);
    if (query) url.searchParams.set("q", query);
    else url.searchParams.delete("q");
    history.replaceState(history.state, "", url);
  };
  input.addEventListener("input", filter);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    filter();
  });
}

// ---- a note's box, or the box of a card's back (#397, #1691) --------------------------------
// The Listen page's Captures tab and the Captures page (#1727) open the same box: its label,
// the text, ⌘ or Ctrl+Enter saves, Esc cancels, and near the server's limit what is left.
const CAPTURE_TEXT_LIMIT = 4000; // characters, as the server takes them
// what a box says, by the kind it is for
const CAPTURE_BOX_WORDS = {
  note: () => ({
    label: tr("capture.note_label"),
    placeholder: tr("capture.note_placeholder"),
    removing: tr("capture.removing"),
    open: tr("capture.draft_open"),
    edit: tr("capture.edit_note"),
  }),
  card: () => ({
    label: tr("capture.card_label"),
    placeholder: tr("capture.card_placeholder"),
    removing: tr("capture.removing_card"),
    open: tr("capture.draft_open_card"),
    edit: tr("capture.edit_card"),
  }),
};

// `key` makes the field's id; `saving` names the save button, `before` goes above the label
function captureBox(kind, value, key, { save, cancel, saving, before = [] }) {
  const words = CAPTURE_BOX_WORDS[kind]();
  const mod = /Mac|iPhone|iPad/.test(navigator.platform || navigator.userAgent) ? "⌘" : tr("capture.ctrl");
  const made = (tag, className, text) => {
    const element = document.createElement(tag);
    if (className) element.className = className;
    if (text !== undefined) element.textContent = text;
    return element;
  };
  const button = (className, text, then) => {
    const pressed = made("button", className, text);
    pressed.type = "button";
    pressed.addEventListener("click", then);
    return pressed;
  };
  const box = made("div", "cp-edit");
  const id = `${kind}-${key}`;
  const label = made("label", "", words.label);
  label.htmlFor = id;
  const area = made("textarea");
  area.id = id;
  area.dataset.kind = kind;
  area.rows = 4;
  area.maxLength = CAPTURE_TEXT_LIMIT;
  area.placeholder = words.placeholder;
  area.value = value;
  const hint = made("p", "hint cp-hint", tr("capture.save_hint", { mod }));
  hint.id = `${id}-hint`;
  const left = made("p", "hint cp-left");
  left.id = `${id}-left`;
  left.setAttribute("aria-live", "polite");
  area.setAttribute("aria-describedby", `${hint.id} ${left.id}`);
  const count = () => {
    const rest = CAPTURE_TEXT_LIMIT - area.value.length;
    left.textContent = rest <= 400 ? tr("capture.note_left", { n: rest }) : "";
  };
  area.addEventListener("input", count);
  count();
  area.addEventListener("keydown", (event) => {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) {
      event.preventDefault();
      save(area.value);
    } else if (event.key === "Escape") {
      event.preventDefault(); // the Listen page's panel stays open, and Focus is not left
      event.stopPropagation();
      cancel();
    }
  });
  const buttons = made("p", "buttons");
  buttons.append(
    button("sm primary", saving, () => save(area.value)),
    button("sm quiet", tr("capture.cancel"), cancel),
  );
  box.append(...before, label, area, hint, left, buttons);
  return box;
}

// the open box of a note or card being removed or saved: read-only, its live line saying why
function holdCaptureBox(area, on, said = "") {
  area.readOnly = on;
  area.setAttribute("aria-busy", String(on));
  const left = document.getElementById(`${area.id}-left`);
  if (on && left && said) left.textContent = said;
  if (!on) area.dispatchEvent(new Event("input")); // the count of what is left again
}

// ---- the Captures page (#398, ADR-008) ------------------------------------------------------
// Filters the rows in place by type and document; the form itself still works (GET /captures).
// Remove takes a capture out of its file at once; the toast's Undo puts it back (D-723 ruling
// 1). Its row stays in place, struck through, with Restore, until the page is left (#704):
// the page holds the whole capture the removal answered, since nothing removed is kept on
// disk, and Restore hands it back to be written where it was. A removed row is shown but not
// counted, and no file holds it. The changes go to the server one at a time, in the order
// asked, as on the Listen page (#397), so an Undo never runs before the removal it undoes
// has come back. Edit opens the Listen page's box in a note's or a card's row (#1727), one
// at a time: a draft is never thrown away without asking, so while one is open another Edit
// and Review cards go back to it, and a filter leaves its row shown.
function capturesPage() {
  const root = document.getElementById("captures");
  const form = document.getElementById("capture-filters");
  if (!root || !form) return;
  const from = document.getElementById("capture-from");
  const show = document.getElementById("capture-show");
  const kinds = [...form.querySelectorAll("button[data-kind]")];
  const groups = [...root.querySelectorAll(".capture-group")];
  const none = document.getElementById("captures-none");
  const summary = document.getElementById("captures-summary");
  const heading = document.getElementById("captures-title");
  const toast = document.getElementById("capture-toast");
  const toastFlag = document.getElementById("capture-toast-flag");
  const toastSaid = document.getElementById("capture-said");
  const undoButton = document.getElementById("capture-undo");
  const TOAST_FOR = 60000; // ms the toast's Undo stays, as on the Listen page
  let kind = kinds.find((button) => button.getAttribute("aria-pressed") === "true")?.dataset.kind || "all";
  const files = captureExport(() => ({ type: kind, document: from.value }));
  const rowsOf = (group) => [...group.querySelectorAll(".capture-row")];
  const kept = (row) => row.dataset.gone === undefined;
  // the cards of the documents in view, whatever type is shown, in the order the review
  // takes them: the documents as listed, each one's cards by their place in its text
  const review = cardReview(
    form,
    () =>
      groups
        .filter((group) => !from.value || group.dataset.document === from.value)
        .flatMap((group) =>
          rowsOf(group)
            .filter((row) => row.dataset.kind === "card" && kept(row))
            .sort((a, b) => Number(a.dataset.review) - Number(b.dataset.review)),
        ),
    () => !toOpenBox(), // its rows would hide a box open in one
  );
  let queue = Promise.resolve();
  let undo = null; // what the toast's Undo does
  let back = null; // where the focus goes when the toast it is in goes away
  let toastTimer = 0;
  const held = new Map(); // the page, not the disk, keeps what was removed (#704)
  let editing = null; // the row whose box is open: {row, box, saving}

  function filter() {
    const chosen = from.value;
    const counts = { all: 0, note: 0, quote: 0, card: 0, mark: 0 };
    let total = 0;
    let documents = 0;
    let anyShown = false;
    for (const group of groups) {
      const mine = !chosen || group.dataset.document === chosen;
      const rows = rowsOf(group).filter(kept);
      let visible = 0;
      for (const row of rowsOf(group)) {
        // a removed row stays where it was, so Restore is found where the capture was
        const out = !mine || (kind !== "all" && row.dataset.kind !== kind);
        row.hidden = out && row !== editing?.row;
        if (!row.hidden) visible += 1;
      }
      if (mine) {
        for (const row of rows) {
          counts.all += 1;
          counts[row.dataset.kind] += 1;
        }
      }
      total += rows.length;
      if (rows.length) documents += 1;
      group.querySelector("[data-group-count]").textContent = tr("captures.count", { n: rows.length });
      group.hidden = !(visible || (mine && group.dataset.off && kind === "all"));
      if (!group.hidden) anyShown = true;
    }
    for (const button of kinds) {
      button.setAttribute("aria-pressed", String(button.dataset.kind === kind));
      button.querySelector("[data-count]").textContent = counts[button.dataset.kind];
    }
    none.hidden = anyShown;
    files.shown(counts[kind], kind === "all" || kind === "card" ? counts.card : 0);
    review.counted(counts.card);
    summary.textContent = tr("captures.summary", {
      count: tr("captures.count", { n: total }),
      documents: tr("captures.documents", { n: documents }),
    });
    show.value = kind;
    const url = new URL(location.href);
    for (const [name, value] of [["type", kind === "all" ? "" : kind], ["from", chosen]]) {
      if (value) url.searchParams.set(name, value);
      else url.searchParams.delete(name);
    }
    history.replaceState(history.state, "", url);
  }

  for (const button of kinds) {
    button.addEventListener("click", (event) => {
      event.preventDefault(); // in place: the page, its focus and its toast stay
      kind = button.dataset.kind;
      filter();
    });
  }
  from.addEventListener("change", filter);
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    filter();
  });
  show.hidden = true; // the choice applies as it is made

  function flagOf(type) {
    const icon = root.querySelector(`.capture-row[data-kind="${type}"] .flag svg`);
    return icon ? [icon.cloneNode(true)] : [];
  }

  function tell(said, type, then = null) {
    clearTimeout(toastTimer);
    toastSaid.textContent = said;
    toastFlag.hidden = !type;
    toastFlag.className = type ? `flag f-${type}` : "flag";
    toastFlag.replaceChildren(...(type ? flagOf(type) : []));
    undo = then;
    undoButton.hidden = !then;
    toast.hidden = false;
    say(said); // the status line, for screen readers
    toastTimer = setTimeout(hideToast, TOAST_FOR);
  }

  function hideToast() {
    clearTimeout(toastTimer);
    const inside = toast.contains(document.activeElement);
    toast.hidden = true;
    toastSaid.textContent = ""; // a hidden toast says nothing a later check could read
    undo = null;
    if (inside) (back && back.isConnected && !back.closest("[hidden]") ? back : heading).focus();
  }

  undoButton.addEventListener("click", () => {
    const then = undo;
    hideToast();
    if (then) queue = queue.then(then);
  });

  const urlOf = (row) =>
    `/api/v1/documents/${encodeURIComponent(row.dataset.document)}/captures/${row.dataset.capture}`;

  async function call(url, options) {
    try {
      return await send(url, options);
    } catch (error) {
      hideToast();
      say(explain(error), true);
      return null;
    }
  }

  // no link: the capture it would play from is no longer saved
  function strike(row, gone) {
    row.classList.toggle("cancelled", gone);
    if (gone) row.dataset.gone = "";
    else delete row.dataset.gone;
    row.querySelector(".cp-gone").hidden = !gone;
    row.querySelector("button[data-remove]").hidden = gone;
    row.querySelector("button[data-restore]").hidden = !gone;
    const edit = row.querySelector("button[data-edit]");
    if (edit) edit.hidden = gone;
    const listen = row.querySelector(".cp-actions a");
    if (listen) listen.hidden = gone;
  }

  async function remove(row) {
    if (!kept(row)) return;
    const gone = await call(urlOf(row), { method: "DELETE" });
    if (!gone) return;
    const focused = row.contains(document.activeElement);
    held.set(row, gone.record);
    strike(row, true);
    back = row.querySelector("button[data-restore]");
    filter();
    tell(tr(`capture.removed_${gone.type}`), gone.type, () => restore(row));
    // the row stays, so the focus stays where the button pressed was
    if (focused) back.focus();
  }

  function putBack(row, capture) {
    held.delete(row);
    strike(row, false);
    filter();
    tell(tr("capture.restored"), capture.type);
    if (!row.hidden) row.querySelector("button[data-remove]").focus();
  }

  // the toast's Undo asks the server, which keeps it only 10 minutes (D-723 ruling 1)
  async function restore(row) {
    if (kept(row)) return;
    const capture = await call(`${urlOf(row)}/restore`, { method: "POST" });
    if (capture) putBack(row, capture);
  }

  // a write that fails leaves the row struck through, so Restore can be tried again
  async function writeBack(row) {
    if (kept(row) || !held.has(row)) return;
    const capture = await call(urlOf(row), json("PUT", held.get(row)));
    if (capture) putBack(row, capture);
  }

  // ---- a note's text and a card's back, in its row (#1727) ----

  function openArea() {
    return editing?.box.querySelector("textarea") ?? null;
  }

  function toOpenBox() {
    const area = openArea();
    if (!area) return false;
    area.focus();
    say(CAPTURE_BOX_WORDS[area.dataset.kind]().open);
    return true;
  }

  function edit(row) {
    if (!kept(row) || toOpenBox()) return;
    const note = row.querySelector(".cp-note");
    const actions = row.querySelector(".cp-actions");
    const box = captureBox(row.dataset.kind, note?.textContent ?? "", row.dataset.capture, {
      save: (words) => {
        hideToast(); // the toast's Undo was for the change before this one
        queue = queue.then(() => saveText(row, words));
      },
      cancel: () => closeBox(),
      saving: tr("captures.save"),
    });
    editing = { row, box, saving: false };
    if (note) note.hidden = true;
    actions.hidden = true;
    actions.before(box);
    say("");
    box.querySelector("textarea").focus();
  }

  // the focus goes back to Edit, or with the row filtered away, to the page's heading
  function closeBox() {
    if (!editing) return;
    const { row, box } = editing;
    editing = null;
    const inside = box.contains(document.activeElement);
    box.remove();
    const note = row.querySelector(".cp-note");
    if (note) note.hidden = false;
    row.querySelector(".cp-actions").hidden = false;
    filter();
    if (inside) (row.hidden ? heading : row.querySelector("button[data-edit]")).focus();
  }

  // through the Listen page's endpoint; a note or a card emptied is removed, with Undo
  async function saveText(row, words) {
    if (editing?.row !== row || editing.saving) return; // a second ⌘/Ctrl+Enter sends one
    if (!words.trim()) {
      closeBox();
      await remove(row);
      return;
    }
    const area = openArea();
    editing.saving = true;
    holdCaptureBox(area, true); // what is typed while it is sent would go with the box
    const saved = await call(urlOf(row), json("PATCH", { text: words }));
    editing.saving = false;
    if (!saved) {
      holdCaptureBox(area, false);
      return;
    }
    let note = row.querySelector(".cp-note");
    if (!note) {
      note = document.createElement("p");
      note.className = "cp-note";
      row.querySelector(".cp-gone").before(note);
    }
    note.textContent = saved.text;
    closeBox();
    const told = saved.page ? `capture.saved_${saved.type}_page` : `capture.saved_${saved.type}`;
    tell(tr(told, { page: saved.page }), saved.type); // the Listen page's words
  }

  root.addEventListener("click", (event) => {
    const editButton = event.target.closest("button[data-edit]");
    if (editButton) {
      edit(editButton.closest(".capture-row"));
      return;
    }
    const button = event.target.closest("button[data-remove], button[data-restore]");
    if (!button) return;
    const row = button.closest(".capture-row");
    hideToast(); // the toast's Undo was for the change before this one
    queue = queue.then(() => (button.dataset.remove ? remove(row) : writeBack(row)));
  });
  // drawn disabled: a click before this script ran would be lost (#350)
  for (const button of root.querySelectorAll("button[data-remove], button[data-edit]")) button.disabled = false;
  review.start.addEventListener("click", hideToast, { capture: true }); // its Undo is for the list
  review.counted(review.cards().length);
}

// ---- card review on the Captures page (#703, the cards spec on #702) ---------------------------
// One card at a time in place of the list, which would show each back in its row: the front,
// the sentence as printed (D-57), then the back on "Show the answer" (Space or Enter). Again
// (1) puts the card at the end of this session's queue, Got it (2) takes it out; Done for now
// (Esc) ends the session, as does the queue running empty. The session lives in the page
// alone: nothing is sent and nothing written. 1 and 2 follow the page's keys switch (#394);
// Space, Enter and Esc are no character keys and work either way, and on a button they are
// the button's. `ready` says whether a session may start now.
function cardReview(form, cards, ready) {
  const start = document.getElementById("review-start");
  const box = document.getElementById("card-review");
  const none = { start: document.createElement("button"), cards, counted() {} };
  if (!start || !box) return none;
  const opener = start.parentElement;
  const list = document.querySelector("#captures .capview");
  const count = document.getElementById("review-count");
  const position = document.getElementById("review-pos");
  const source = document.getElementById("review-from");
  const front = document.getElementById("review-front");
  const back = document.getElementById("review-back");
  const ask = document.getElementById("review-ask");
  const rate = document.getElementById("review-rate");
  let session = null; // { queue, total, done, shown }

  function counted(n) {
    count.textContent = n;
    start.disabled = n === 0;
  }

  function answered(shown) {
    session.shown = shown;
    back.hidden = !shown;
    ask.hidden = shown;
    rate.hidden = !shown;
  }

  function draw() {
    const row = session.queue[0];
    const quote = row.querySelector(".cp-text");
    front.textContent = quote.textContent.replace(/^“|”$/g, ""); // the row's own quotation marks
    if (quote.lang) front.lang = quote.lang;
    else front.removeAttribute("lang");
    back.textContent = row.querySelector(".cp-note")?.textContent ?? "";
    const paper = row.closest(".capture-group").querySelector("h2").textContent;
    source.textContent = tr("captures.review_from", { paper });
    position.textContent = tr("captures.review_of", { a: session.done + 1, b: session.total });
    answered(false);
    front.focus();
  }

  function open() {
    if (!ready()) return;
    const queue = cards();
    if (!queue.length) return;
    session = { queue, total: queue.length, done: 0, shown: false };
    say("");
    form.hidden = true;
    list.hidden = true;
    opener.hidden = true;
    box.hidden = false;
    draw();
  }

  function close(said) {
    session = null;
    box.hidden = true;
    front.textContent = "";
    back.textContent = "";
    form.hidden = false;
    list.hidden = false;
    opener.hidden = false;
    if (said) say(said);
    start.focus();
  }

  function reveal() {
    if (!session || session.shown) return;
    answered(true);
    back.focus();
  }

  function next(gotIt) {
    if (!session || !session.shown) return;
    const card = session.queue.shift();
    if (gotIt) session.done += 1;
    else session.queue.push(card);
    if (session.queue.length) draw();
    else close(tr("captures.review_finished", { n: session.total }));
  }

  start.addEventListener("click", open);
  document.getElementById("review-show").addEventListener("click", reveal);
  document.getElementById("review-again").addEventListener("click", () => next(false));
  document.getElementById("review-got").addEventListener("click", () => next(true));
  document.getElementById("review-done").addEventListener("click", () => close());
  document.addEventListener("keydown", (event) => {
    if (!session || event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
    if (document.querySelector("dialog[open]")) return; // the shortcuts sheet takes its keys
    const control = event.target instanceof Element && event.target.closest("button, a, input, select, textarea");
    if (event.key === "Escape") {
      event.preventDefault();
      close();
    } else if ((event.key === " " || event.key === "Enter") && !control) {
      event.preventDefault();
      reveal();
    } else if ((event.key === "1" || event.key === "2") && shortcutsOn() && !typing(event.target)) {
      event.preventDefault();
      next(event.key === "2");
    }
  });
  return { start, cards, counted };
}

// ---- the Captures page's files (#399, ADR-008 2.1 item 7) -------------------------------------
// Each target saves what the filters show (`current`) into the folder typed beside it. A file
// of that name already there is never replaced on the first press: the server refuses it,
// and the target asks in its place. "Replace it" sends the request the question is about,
// with the file and folder the server named, never what the field and the filters hold by
// then; the server refuses it again if that would be another file. Typing in the field or
// changing the filters ends the question as kept. "Keep it" and Escape leave the file and
// say so. A replace another program refused (it holds the file open, #990) names the file.
// Copy beside the Markdown file puts that file's text on the clipboard (#1048) and leaves an
// open question as it is (#1242); the page never reads the clipboard. Save as… (#1049) asks
// the server, which opens the system's save dialog through the app window (the page names
// no path: Cancel there leaves the state line as it was); in a plain browser it downloads
// the same file under the same name. Every state line has an icon and a word, and is a
// status line for screen readers.
function captureExport(current) {
  const aside = document.getElementById("capture-export");
  const none = { shown() {} };
  if (!aside) return none;
  const count = document.getElementById("export-count");
  const targets = [...aside.querySelectorAll(".target")];
  let shownNow = Number(count.dataset.n);
  let cardsNow = Number(count.dataset.cards); // the Anki file saves the cards alone (#1692)
  // how many captures a target would save: none, and its buttons are off
  const savedBy = (target) => (target.dataset.only === "card" ? cardsNow : shownNow);
  const questions = []; // each target's way to end its open question as kept
  let shownFor = current();
  // taken from an icon on the page: the script names no address, not even a namespace's
  const svgSpace = aside.querySelector("svg").namespaceURI;

  function icon(name) {
    const svg = document.createElementNS(svgSpace, "svg");
    svg.setAttribute("class", "i s");
    svg.setAttribute("aria-hidden", "true");
    svg.setAttribute("focusable", "false");
    const use = document.createElementNS(svgSpace, "use");
    use.setAttribute("href", `#i-${name}`);
    svg.append(use);
    return svg;
  }

  for (const target of targets) {
    const format = target.dataset.format;
    const field = document.getElementById(`export-folder-${format}`);
    const button = document.getElementById(`export-save-${format}`);
    const state = document.getElementById(`export-state-${format}`);
    const ask = document.getElementById(`export-ask-${format}`);
    const askTitle = document.getElementById(`export-ask-${format}-title`);
    const replace = ask.querySelector("button[data-replace]");
    const keep = ask.querySelector("button[data-keep]");
    let asked = null; // the question's file, and the request it is about
    let busy = false;

    function tell(kind, name, said) {
      state.dataset.state = kind;
      const words = document.createElement("span");
      if (typeof said === "string") {
        words.textContent = said;
      } else {
        words.textContent = said.text;
        if (said.details) {
          const details = document.createElement("span");
          details.lang = "en";
          details.textContent = said.details;
          words.append(` ${tr("common.details")} `, details);
        }
      }
      state.replaceChildren(icon(name), words);
    }

    function close() {
      ask.hidden = true;
      askTitle.textContent = "";
      asked = null;
    }

    // `yes`: the question answered "Replace it", whose request is sent as it was asked
    async function save(yes) {
      // one request at a time; the button stays enabled, so the focus stays on it
      if (busy) return;
      busy = true;
      close();
      const before = { kind: state.dataset.state, children: [...state.childNodes] };
      tell("saving", "download", tr("export.saving"));
      const wanted = current();
      const typed = field.value;
      const body = yes
        ? { ...yes.body, folder: yes.folder, file: yes.file, overwrite: true }
        : { format, folder: field.value, type: wanted.type, document: wanted.document };
      try {
        const saved = await send("/api/v1/captures/export", json("POST", body));
        tell("saved", "check", tr("export.saved", { file: saved.file, folder: saved.folder }));
      } catch (error) {
        const now = current();
        const moved =
          field.value !== typed || now.type !== wanted.type || now.document !== wanted.document;
        if (error.kind === "export-exists" && error.data && error.data.file && moved) {
          // the folder or the filters changed while it was on its way: a question now would
          // be about a request the page no longer shows, so nothing is asked and nothing saved
          tell("kept", "info", tr("export.kept", { file: error.data.file }));
        } else if (error.kind === "export-exists" && error.data && error.data.file) {
          const { file: _, overwrite: __, ...asking } = body;
          asked = { file: error.data.file, folder: error.data.folder, body: asking };
          state.dataset.state = before.kind; // nothing changed yet: the question says why
          state.replaceChildren(...before.children);
          askTitle.textContent = tr("export.exists", { file: asked.file });
          ask.hidden = false;
          askTitle.focus();
        } else {
          failed(error);
        }
      } finally {
        busy = false;
      }
    }

    // shared by Save and Save as…, so both name the file to close or check
    function failed(error) {
      const said = explain(error);
      let text = typeof said === "string" ? said : said.text;
      if (error.kind === "export-file-held" && error.data && error.data.file) {
        text = tr("export.held", { file: error.data.file }); // the one to close, by name
      } else if (error.kind === "export-file-refused" && error.data && error.data.file) {
        text = tr("export.refused", { file: error.data.file }); // the one to check (#1014)
      }
      tell("failed", "alert", {
        text: `${tr("export.failed")} ${text}`,
        details: typeof said === "string" ? "" : said.details,
      });
    }

    // fetched, not a link, so a refusal is said on the page instead of saved as a file
    async function download(wanted) {
      const query = new URLSearchParams({ format, type: wanted.type, document: wanted.document });
      const response = await answer(`/api/v1/captures/file?${query}`);
      if (!response.ok) throw refusal(response, await response.json().catch(() => ({})));
      const named = /filename\*=UTF-8''([^;]+)/i.exec(response.headers.get("content-disposition") || "");
      const file = named ? decodeURIComponent(named[1]) : `captures.${format}`;
      const url = URL.createObjectURL(await response.blob());
      const link = document.createElement("a");
      link.href = url;
      link.download = file;
      link.hidden = true;
      document.body.append(link);
      link.click();
      link.remove();
      setTimeout(() => URL.revokeObjectURL(url), 60000);
      return file;
    }

    async function saveAs() {
      if (busy) return;
      busy = true;
      close();
      const before = { kind: state.dataset.state, children: [...state.childNodes] };
      tell("saving", "download", tr("export.saving"));
      const wanted = current();
      try {
        if (aside.dataset.saveAs === "dialog") {
          const body = { format, type: wanted.type, document: wanted.document };
          const saved = await send("/api/v1/captures/save-as", json("POST", body));
          if (saved.file) {
            tell("saved", "check", tr("export.saved", { file: saved.file, folder: saved.folder }));
          } else {
            state.dataset.state = before.kind; // Cancel is no error: nothing to say
            state.replaceChildren(...before.children);
          }
        } else {
          const file = await download(wanted);
          tell("saved", "check", tr("export.downloaded", { file }));
        }
      } catch (error) {
        failed(error);
      } finally {
        busy = false;
      }
    }

    function kept(focus = true) {
      if (!asked) return;
      const file = asked.file;
      close();
      tell("kept", "info", tr("export.kept", { file }));
      if (focus) button.focus();
    }
    questions.push(() => kept(false));

    button.addEventListener("click", () => save(null));
    replace.addEventListener("click", () => {
      const yes = asked;
      if (!yes) return;
      button.focus(); // the question goes away with the button pressed in it
      save(yes);
    });
    keep.addEventListener("click", () => kept());
    ask.addEventListener("keydown", (event) => {
      if (event.key !== "Escape") return;
      event.preventDefault();
      kept();
    });
    // another folder typed: the question was about the one before
    field.addEventListener("input", () => kept(false));
    field.addEventListener("keydown", (event) => {
      if (event.key !== "Enter" || button.disabled) return;
      event.preventDefault();
      save(null);
    });
    button.disabled = savedBy(target) === 0; // drawn disabled: a click before this ran would be lost (#350)
    const saveAsButton = document.getElementById(`export-save-as-${format}`);
    saveAsButton.addEventListener("click", saveAs);
    saveAsButton.disabled = savedBy(target) === 0;

    const copy = document.getElementById(`export-copy-${format}`);
    if (!copy) continue;
    // The text is asked for after the press, and Safari writes only within the press: a
    // ClipboardItem takes the text as a promise and keeps the press. Without one, the
    // text is written once it is in. A refused write leaves the clipboard as it was.
    // no close(): copying answers nothing about the file, so an open question stays
    async function copyText() {
      if (busy) return;
      busy = true;
      tell("copying", "text", tr("export.copying"));
      const wanted = current();
      const query = new URLSearchParams({ type: wanted.type, document: wanted.document });
      let unread = null; // the server's refusal, apart from the clipboard's
      const asked = send(`/api/v1/captures/markdown?${query}`).catch((error) => {
        unread = error;
        throw error;
      });
      try {
        if (typeof ClipboardItem === "function" && navigator.clipboard?.write) {
          const blob = asked.then((got) => new Blob([got.text], { type: "text/plain" }));
          await navigator.clipboard.write([new ClipboardItem({ "text/plain": blob })]);
        } else {
          await navigator.clipboard.writeText((await asked).text);
        }
        const got = await asked;
        tell("copied", "check", tr("export.copied", { n: got.count }));
      } catch (error) {
        if (unread) {
          const said = explain(unread);
          tell("failed", "alert", {
            text: `${tr("export.copy_failed")} ${typeof said === "string" ? said : said.text}`,
            details: typeof said === "string" ? "" : said.details,
          });
        } else {
          tell("failed", "alert", tr("export.copy_refused"));
        }
      } finally {
        busy = false;
      }
    }
    copy.addEventListener("click", copyText);
    copy.disabled = savedBy(target) === 0;
  }

  return {
    // what the filters show now: the count line, and no button that would save nothing; a
    // question asked about what they showed before ends as kept
    shown(n, cards) {
      const now = current();
      if (n !== shownNow || cards !== cardsNow || now.type !== shownFor.type || now.document !== shownFor.document) {
        for (const end of questions) end();
      }
      shownNow = n;
      cardsNow = cards;
      shownFor = current();
      count.textContent = tr("export.count", { n });
      for (const button of aside.querySelectorAll("button[data-export], button[data-copy], button[data-save-as]")) {
        button.disabled = savedBy(button.closest(".target")) === 0;
      }
    },
  };
}

// ---- removing a document (#120, D-359 to D-362, #470) ---------------------------------------

function removal() {
  for (const button of document.querySelectorAll("button.remove-now")) {
    let sending = false;
    button.addEventListener("click", async () => {
      // one request per press; the button keeps the focus while it runs (D-361)
      if (sending) return;
      sending = true;
      button.setAttribute("aria-disabled", "true");
      say(tr("remove.removing"));
      let removed;
      try {
        // the box's "keep" tick; without audiobook files there is none, and nothing to keep
        const keep = button.closest("details")?.querySelector("input.remove-keep");
        const query = `keep_audiobook=${keep && keep.checked ? "true" : "false"}`;
        const url = `/api/v1/documents/${button.dataset.document}?${query}`;
        removed = await send(url, { method: "DELETE" });
      } catch (error) {
        sending = false;
        button.removeAttribute("aria-disabled");
        say(explain(error), true);
        return;
      }
      let text = tr("remove.done", { name: removed.name });
      // what happened to the audiobook files (#470, D-751)
      const parts = [];
      // whole folders (path == folder) come first and are not counted as files
      const chosen = removed.kept.filter((kept) => kept.reason === "kept-by-choice");
      const folders = removed.kept.filter(
        (kept) => kept.path === kept.folder && kept.reason !== "kept-by-choice",
      );
      const files = removed.kept.filter((kept) => kept.path !== kept.folder);
      const stayed = files.length + removed.kept_more;
      if (removed.deleted_files) parts.push(tr("remove.deleted", { n: removed.deleted_files }));
      if (chosen.length) {
        parts.push(tr("remove.stays_folder", { folder: chosen[chosen.length - 1].path }));
      }
      if (stayed) {
        const where = (files[0] ?? removed.kept[removed.kept.length - 1]).folder;
        parts.push(tr("remove.kept_some", { n: stayed, folder: where }));
      }
      if (folders.length) {
        parts.push(tr("remove.kept_folder", { n: folders.length, folder: folders[0].path }));
      }
      if (button.dataset.earlier) {
        parts.push(tr("remove.stays_earlier", { folder: button.dataset.earlier }));
      } else if (!parts.length && button.dataset.audio) parts.push(tr("remove.stays"));
      const stays = parts.join(" ");
      const page = document.getElementById("document");
      if (page) {
        // the document page: its steps make no sense any more; the result replaces them
        page.remove();
        // the header keeps the title; its tabs and meta lead to what is gone
        document.querySelectorAll(".paper-head .tabs, .paper-head .meta").forEach((part) => part.remove());
        const done = document.getElementById("removed");
        document.getElementById("removed-title").textContent = text;
        document.getElementById("removed-text").textContent = stays;
        done.hidden = false;
        document.getElementById("removed-title").focus();
        return;
      }
      // the library: the document's row leaves the table and the counts follow; the
      // message says what happened
      const row = button.closest("tbody");
      const table = row && row.parentElement;
      if (row) row.remove();
      const resume = document.getElementById("library-continue");
      if (resume?.dataset.document === button.dataset.document) resume.remove();
      const left = table ? table.querySelectorAll("tbody").length : 0;
      const count = document.getElementById("library-count");
      if (count) count.textContent = tr("library.sub", { n: left });
      const rail = document.getElementById("nav-library");
      if (rail) {
        const number = rail.querySelector(".count");
        if (number) number.textContent = String(left);
        const words = rail.querySelector(".visually-hidden");
        if (words) words.textContent = ` ${tr(left === 1 ? "nav.document" : "nav.documents")}`;
      }
      if (table && !left) {
        document.getElementById("library").remove();
        const none = document.getElementById("no-documents");
        if (none) none.hidden = false;
      }
      if (stays) text = `${text} ${stays}`;
      say(text, true);
    });
    button.disabled = false; // drawn disabled until this click is attached (#427)
  }
}

// ---- the remaining chapters, generated later (#726) -------------------------------------

// "Generate" on a chapter not made yet and "Generate the remaining chapters" start an audio
// job in the same project, with the settings its chapters were made with (keep_settings),
// into the folder its audiobook is in; the job page shows it, with Start listening (#724).
function generateButtons() {
  const buttons = document.querySelectorAll("button.generate, #generate-rest");
  for (const button of buttons) {
    button.addEventListener("click", async () => {
      const chapters = button.dataset.chapters
        ? JSON.parse(button.dataset.chapters)
        : [Number(button.dataset.chapter)];
      say(tr("js.starting"));
      try {
        const job = await send("/api/v1/jobs", json("POST", {
          kind: "audio",
          document: button.dataset.document,
          settings: { chapters, output_folder: button.dataset.output },
          keep_settings: true,
        }));
        location.assign(`/jobs/${job.id}`);
      } catch (error) {
        say(explain(error), true);
      }
    });
    button.disabled = false;
  }
}

// ---- an audiobook made again in place (#2351, templates/_regenerate.html) ------------------

// The job writes over the person's audiobook, so only the last button of the confirmation
// sends the request, once. Opening the box puts the focus on Cancel: a key pressed twice, or
// held, on the summary opens the box and closes it again.
function regenerateBox() {
  const box = document.getElementById("regenerate-box");
  if (!box) return;
  const summary = document.getElementById("regenerate-open");
  const cancel = document.getElementById("regenerate-cancel");
  const now = document.getElementById("regenerate-now");
  const voice = document.getElementById("regenerate-voice"); // the note that it is missing
  let sending = false;

  function close() {
    box.open = false;
    summary.focus();
  }
  box.addEventListener("toggle", () => {
    if (box.open) cancel.focus();
  });
  cancel.addEventListener("click", close);
  box.addEventListener("keydown", (event) => {
    if (event.key !== "Escape" || !box.open) return;
    event.preventDefault(); // on Listen Escape has other uses: this press closes the box only
    close();
  });
  now.addEventListener("click", async () => {
    if (voice) {
      say(voice.textContent, true);
      return;
    }
    if (sending) return;
    sending = true;
    now.setAttribute("aria-disabled", "true");
    say(tr("js.starting"));
    try {
      const job = await send("/api/v1/jobs", json("POST", {
        kind: "audio",
        document: now.dataset.document,
        regenerate: true,
      }));
      location.assign(`/jobs/${job.id}`);
    } catch (error) {
      sending = false;
      now.removeAttribute("aria-disabled");
      say(explain(error), true);
    }
  });
  // elsewhere on the page, where Generate would be while the book waits to be finished
  for (const opens of document.querySelectorAll("button.regenerate-opens")) {
    opens.addEventListener("click", () => {
      if (box.open) cancel.focus();
      else box.open = true;
      box.scrollIntoView({ block: "nearest" });
    });
    opens.disabled = false;
  }
  cancel.disabled = false; // drawn disabled until these clicks are attached (#427)
  now.disabled = false;
}

// ---- the whole audiobook as one file (#725) ---------------------------------------------

// The box's buttons ask for the file: one built before is saved at once; else the job page
// builds it, with its progress and Cancel. Chapters not made yet are named in the box, which
// then offers the ready ones as a partial file.
function bookBoxes() {
  for (const box of document.querySelectorAll("details.book")) {
    const now = box.querySelector("button.book-now");
    const partial = box.querySelector("button.book-partial");
    const missing = box.querySelector(".book-missing");
    const marks = box.querySelector("input.book-figure-marks");
    let sending = false;
    function syncMarks() {
      if (!marks) return;
      const kind = box.querySelector("input[type=radio]:checked")?.value || "m4b";
      marks.disabled = kind !== "m4b";
    }
    async function ask(partialOk, button) {
      if (sending) return;
      sending = true;
      button.setAttribute("aria-disabled", "true");
      const kind = box.querySelector("input[type=radio]:checked")?.value || "m4b";
      const payload = { kind, partial_ok: partialOk };
      if (marks && !marks.disabled && marks.checked) {
        payload.figure_marks = true;
      }
      const doc = button.dataset.document;
      say(tr("js.book_asking"));
      let answer;
      try {
        answer = await send(
          `/api/v1/documents/${doc}/book`,
          json("POST", payload),
        );
      } catch (error) {
        sending = false;
        button.removeAttribute("aria-disabled");
        if (error.kind === "missing-chapters" && error.data && error.data.chapters) {
          const list = missing.querySelector("ul");
          list.replaceChildren(
            ...error.data.chapters.map((title) => {
              const item = document.createElement("li");
              item.textContent = title;
              return item;
            }),
          );
          missing.hidden = false;
          partial.hidden = false;
          say("");
          missing.focus();
          return;
        }
        say(explain(error), true);
        return;
      }
      if (answer.job) {
        location.assign(`/jobs/${answer.job.id}`);
        return;
      }
      sending = false;
      button.removeAttribute("aria-disabled");
      const link = document.createElement("a");
      link.href = `/api/v1/documents/${doc}/audiobook/${encodeURIComponent(answer.name)}?download=true`;
      link.download = answer.name;
      link.hidden = true;
      document.body.append(link);
      link.click();
      link.remove();
      say(tr("js.book_saving", { name: answer.name }));
    }
    now.addEventListener("click", () => ask(false, now));
    partial.addEventListener("click", () => ask(true, partial));
    // a change of kind asks again from the start: the missing chapters are the same, but
    // the person chooses again whether a partial file will do
    for (const radio of box.querySelectorAll("input[type=radio]")) {
      radio.addEventListener("change", () => {
        missing.hidden = true;
        partial.hidden = true;
        syncMarks();
      });
    }
    syncMarks();
    now.disabled = false; // drawn disabled until this click is attached (#427)
    partial.disabled = false;
  }
}

// ---- the document page -----------------------------------------------------------------

function chosen(name) {
  return Array.from(document.querySelectorAll(`input[name=${name}]`));
}

// how often a term the paper defines is said in full and where that is counted (#1706),
// as chosen below the Acronyms switch, else as `shown` has them; the defaults when it names
// none, as the page names them only when not the defaults
const ACRONYM_DEFAULTS = { acronym_full_uses: 1, acronym_scope: "chapter" };
function acronymChoice(shown) {
  const uses = document.getElementById("acronym-full-uses");
  const scope = document.querySelector('input[name="acronym-scope"]:checked');
  return {
    acronym_full_uses: uses ? Number(uses.value) : (shown.acronym_full_uses ?? ACRONYM_DEFAULTS.acronym_full_uses),
    acronym_scope: scope ? scope.value : (shown.acronym_scope ?? ACRONYM_DEFAULTS.acronym_scope),
  };
}

// formulas, tables and figures, and code blocks have three choices in place of the switch
// (#2331): the kinds whose marked one is `choice`
function notices() {
  return Array.from(document.querySelectorAll(".cat-choice input"));
}
function noticesAs(choice) {
  return notices().filter((c) => c.checked && c.value === choice)
    .map((c) => c.closest(".cat-choice").dataset.category);
}

// the choices on the check form, in the order of the page's `shown` block; the text's
// language is part of them: changing it needs a new analysis (#212)
function controls(shown) {
  const language = document.getElementById("language");
  // drawn only while a text-step plugin is loaded (#688)
  const noPlugins = document.getElementById("no-plugins");
  const acronyms = acronymChoice(shown);
  const off = chosen("category").filter((c) => !c.checked).map((c) => c.value);
  const silent = noticesAs("silent").sort();
  return {
    switched_off: [...off, ...noticesAs("printed")].sort(),
    ...(silent.length ? { skipped_silently: silent } : {}),
    // in the list's order: the order they are read in (#119)
    chapters: chosen("chapter").filter((c) => c.checked).map((c) => Number(c.value)),
    language: language ? language.value : shown.language,
    ...(same(acronyms, ACRONYM_DEFAULTS) ? {} : acronyms),
    plugins: noPlugins ? !noPlugins.checked : shown.plugins,
    // the AI chooser's saved switch and model (#1659): chosen in Settings, compared here
    // like the choices above; drawn only while the report or the settings have it on
    ...JSON.parse(document.getElementById("document").dataset.savedAi || "{}"),
  };
}

function same(a, b) {
  return JSON.stringify(a) === JSON.stringify(b);
}

// Move up and Move down on the chapter list (#119): the list's order is the order the
// chapters are read in. The buttons are drawn disabled and enabled only once their clicks
// are bound, so no early click is lost (#350, #427). The focus stays on the pressed button,
// or goes to its sibling when that one becomes disabled at the end of the list.
function chapterOrder(changed) {
  const list = document.querySelector("ol.choices");
  if (!list || !list.querySelector(".move")) return;
  const items = () => Array.from(list.children);
  function mark() {
    const all = items();
    all.forEach((item, n) => {
      item.querySelector(".move-up").disabled = n === 0;
      item.querySelector(".move-down").disabled = n === all.length - 1;
    });
  }
  function move(item, by, button) {
    const all = items();
    const at = all.indexOf(item);
    const to = at + by;
    if (to < 0 || to >= all.length) return;
    if (by < 0) list.insertBefore(item, all[to]);
    else list.insertBefore(item, all[to].nextSibling);
    mark();
    const other = item.querySelector(by < 0 ? ".move-down" : ".move-up");
    (button.disabled ? other : button).focus();
    say(tr("js.moved", { title: item.dataset.title, n: to + 1, total: all.length }));
    changed();
  }
  for (const item of items()) {
    const up = item.querySelector(".move-up");
    const down = item.querySelector(".move-down");
    up.addEventListener("click", () => move(item, -1, up));
    down.addEventListener("click", () => move(item, 1, down));
  }
  mark();
}

// Carry a chapter draft through Voices and its download job in this tab only. Store
// indices, never chapter titles or document text. Storage may be disabled.
function keepVoiceDraft(draft) {
  try {
    if (draft) sessionStorage.setItem("voice-draft", JSON.stringify(draft));
    else sessionStorage.removeItem("voice-draft");
  } catch { /* Setup still works without a return shortcut. */ }
}

function voiceDraft() {
  let draft;
  try {
    draft = JSON.parse(sessionStorage.getItem("voice-draft"));
  } catch { return null; }
  if (typeof draft?.id !== "string" || !/^[0-9a-f]{16}$/.test(draft.id)) return null;
  if (location.pathname === draft.path) return draft;
  // Readers can inspect the privacy notice before consenting, then go back.
  if (document.querySelector("#nav-privacy[aria-current]")) return null;
  keepVoiceDraft(null);
  if (location.pathname === `/documents/${draft.id}` && location.hash === "#step-voice") {
    return draft;
  }
  return null;
}

function onVoiceLink(save) {
  const voices = document.getElementById("nav-voices");
  document.addEventListener("click", (event) => {
    if (event.defaultPrevented || event.ctrlKey || event.metaKey || event.shiftKey) return;
    if (event.target.closest("a")?.href === voices.href) save(voices.pathname);
  });
}

function prepareVoiceSetup(box, shown, draft) {
  const overview = box.querySelector(".overview");
  // Only reading options, never free text, folders or AI settings.
  const options = box.querySelectorAll(
    '#choices select, #choices input[type=radio], #choices input[type=checkbox]:not([name=chapter]), #letter-pace input'
  );
  onVoiceLink((path) => {
    const chapters = chosen("chapter");
    keepVoiceDraft({
      path, id: box.dataset.id, language: overview.dataset.language.split("-")[0],
      speed: document.getElementById("speed").value,
      reading: Object.fromEntries([...options].map((field) => [
        field.id, field.tagName === "SELECT" ? field.value : field.checked,
      ])),
      baseline: shown.chapters, order: chapters.map((c) => c.value),
      selected: chapters.filter((c) => c.checked).map((c) => c.value),
    });
  });
  // Another tab may have reanalysed the document in the meantime.
  if (!draft || !same(draft.baseline, shown.chapters)) return;
  const chapters = new Map(chosen("chapter").map((c) => [c.value, c]));
  if (!Array.isArray(draft.order) || !Array.isArray(draft.selected) ||
      !same([...draft.order].sort(), [...chapters.keys()].sort())) return;
  if (draft.speed) document.getElementById("speed").value = draft.speed;
  for (const field of options) {
    const value = draft.reading?.[field.id];
    if (field.tagName === "SELECT") {
      if ([...field.options].some((option) => option.value === value)) field.value = value;
    } else if (typeof value === "boolean") field.checked = value;
  }
  document.getElementById("acronym-full-uses")?.dispatchEvent(new Event("change"));
  const selected = new Set(draft.selected);
  for (const index of draft.order) {
    const input = chapters.get(index);
    input.checked = selected.has(index);
    const item = input.closest("li");
    item.parentElement.append(item);
  }
}

function documentPage(draft) {
  const box = document.getElementById("document");
  if (!box) return;
  const id = box.dataset.id;
  const shown = JSON.parse(box.dataset.shown);
  const make = document.getElementById("make");
  const makeNote = document.getElementById("make-note");
  const changed = document.getElementById("changed");
  const blockedFirst = make.dataset.blocked;

  function refresh() {
    if (!changed) return;
    const now = controls(shown);
    const differs = !same(now, shown);
    changed.hidden = !differs;
    document.getElementById("overview-chapters").textContent = tr("overview.count", {
      chosen: now.chapters.length, total: chosen("chapter").length,
    });
    document.getElementById("overview-heard").hidden = differs;
    document.getElementById("overview-update").hidden = !differs;
    const choose = document.getElementById("overview-choose");
    if (choose) choose.hidden = now.chapters.length > 0;
    document.getElementById("summary").hidden = differs;
    document.getElementById("effects").hidden = differs;
    // the language changes every rule and the voice, and the update button is below all
    // the changes: its own button sits beside the choice (#1511)
    const languageUpdate = document.getElementById("language-update");
    if (languageUpdate) languageUpdate.hidden = now.language === shown.language;
    // the controls differ from the report: the update comes first, as no chapter on the
    // report may be the very thing being changed; a missing analysis or voice stays first
    let blocked = blockedFirst;
    if (differs && (!blocked || blocked === "needs_chapters")) blocked = "needs_update";
    make.dataset.blocked = blocked;
    if (blocked) {
      make.setAttribute("aria-disabled", "true");
      makeNote.textContent = tr(`make.${blocked}`);
      makeNote.hidden = false;
    } else {
      make.removeAttribute("aria-disabled");
      makeNote.hidden = true;
    }
  }
  for (const input of [...chosen("category"), ...notices(), ...chosen("chapter")]) {
    input.addEventListener("change", refresh);
  }
  const languageChoice = document.getElementById("language");
  if (languageChoice) languageChoice.addEventListener("change", refresh);
  const pluginChoice = document.getElementById("no-plugins");
  if (pluginChoice) pluginChoice.addEventListener("change", refresh);
  // the explanation below the Acronyms switch follows the choice being made (#1706)
  const explained = document.getElementById("acronyms-explained");
  for (const input of [document.getElementById("acronym-full-uses"), ...chosen("acronym-scope")]) {
    if (!input) continue;
    input.addEventListener("change", () => {
      const now = acronymChoice(shown);
      const texts = JSON.parse(explained.dataset.texts);
      explained.textContent = texts[`${now.acronym_full_uses} ${now.acronym_scope}`];
      refresh();
    });
  }
  const all = document.getElementById("choose-all");
  const none = document.getElementById("choose-none");
  prepareVoiceSetup(box, shown, draft);
  chapterOrder(refresh);
  // the page's buttons are drawn disabled, so a click before this script ran waits instead
  // of doing nothing; each is enabled once its click is attached (#350, #427)
  function wire(button, click) {
    if (!button) return;
    button.addEventListener("click", click);
    button.disabled = false;
  }
  wire(all, () => { chosen("chapter").forEach((c) => { c.checked = true; }); refresh(); });
  wire(none, () => { chosen("chapter").forEach((c) => { c.checked = false; }); refresh(); });

  documentGlossary(id, wire);
  const personalChoice = () => document.getElementById("ignore-personal")?.checked
    ? { ignore_personal: true } : {};
  async function analyse(settings) {
    say(tr("js.analysing"), true);
    try {
      const job = await send("/api/v1/jobs", json("POST", { kind: "script", document: id, settings, ...personalChoice() }));
      follow(`/api/v1/jobs/${job.id}/events`, () => {}, () => reloadKeepingPlace("step-check"));
    } catch (error) {
      say(explain(error), true);
    }
  }
  const choices = document.getElementById("choices");
  if (choices) {
    choices.addEventListener("submit", (event) => {
      event.preventDefault();
      // none skipped silently is said too, and the acronyms' defaults: left out, the saved
      // ones would count (#2331, #2429)
      analyse({ skipped_silently: [], ...ACRONYM_DEFAULTS, ...controls(shown) });
    });
    const update = document.getElementById("update");
    if (update) update.disabled = false;
  }
  wire(document.getElementById("analyse"), () => analyse({}));
  wire(document.getElementById("list-folder"), async () => {
    try {
      await send("/api/v1/abbreviations/folder", json("POST", {}));
    } catch (error) {
      say(explain(error), true);
    }
  });
  wire(document.getElementById("list-reload"), () => {
    document.getElementById("ignore-personal").checked = false;
    if (choices) choices.requestSubmit();
    else analyse({});
  });
  if (box.dataset.events) {
    follow(box.dataset.events, () => {}, () => reloadKeepingPlace("step-check"));
  }

  const speed = voiceSpeed(document.getElementById("speed"), (value) => {
    document.getElementById("overview-speed").textContent = speedText(value) + "×";
  });
  // how fast the voice reads letters it spells out (#295)
  const letterPace = () => {
    const chosen = document.querySelector('input[name="letter-pace"]:checked');
    return chosen ? chosen.value : "normal";
  };
  const voice = document.getElementById("voice");
  voice.addEventListener("change", () => {
    document.getElementById("overview-voice").textContent = voice.selectedOptions[0].textContent;
  });
  // Preview, generation and saved settings share the same voice id.
  const narrators = document.getElementById("narration");
  if (narrators) {
    function chooseNarrator() {
      voice.value = narrators.querySelector("input:checked").value;
      document.getElementById("letter-pace").hidden = voice.value.startsWith("qwen_");
      voice.dispatchEvent(new Event("change"));
    }
    narrators.addEventListener("change", chooseNarrator);
    chooseNarrator();
  }
  const languageOf = (option) => ((option && option.dataset.language) || "").split("-")[0];
  // the voice to remember: the page's, unless the saved one speaks another language
  const rememberedVoice = (savedVoice) => {
    const savedOption = [...voice.options].find((option) => option.value === savedVoice);
    const same = !savedOption || languageOf(savedOption) === languageOf(voice.selectedOptions[0]);
    return same ? voice.value : savedVoice;
  };

  const preview = document.getElementById("preview");
  if (preview) {
    const audio = document.getElementById("preview-audio");
    // the sample sentence follows the voice's language, unless the person wrote their own
    const sample = document.getElementById("preview-text");
    const samples = JSON.parse(sample.dataset.samples || "{}");
    voice.addEventListener("change", () => {
      audio.pause();
      audio.removeAttribute("src");
      audio.hidden = true;
      const chosen = voice.selectedOptions[0];
      const language = ((chosen && chosen.dataset.language) || "en").split("-")[0];
      const own = !Object.values(samples).includes(sample.value);
      if (own || !samples[language]) return;
      sample.value = samples[language];
      sample.lang = language;
    });
    preview.addEventListener("submit", async (event) => {
      event.preventDefault();
      say(tr("js.listening"));
      try {
        const body = {
          voice: voice.value,
          speed: speed(),
          letter_pace: letterPace(),
          text: document.getElementById("preview-text").value,
        };
        const job = await send("/api/v1/voices/preview", json("POST", body));
        follow(`/api/v1/jobs/${job.id}/events`, () => {}, (ended) => {
          if (ended.state !== "done" || !ended.files.length) {
            say(ended.error ? failureOf(ended.error.error, ended.error.message) : tr(`job.state_${ended.state}`), true);
            return;
          }
          if (voice.value !== body.voice) return;
          audio.src = `/api/v1/jobs/${ended.id}/files/${encodeURIComponent(ended.files[0].name)}`;
          audio.hidden = false;
          say(tr("js.preview_ready"));
          audio.focus();
        });
      } catch (error) {
        say(explain(error), true);
      }
    });
    const listen = document.getElementById("preview-listen");
    if (listen) listen.disabled = false;
  }

  // The AI chooser before Make (#1659): this job's model and spending limit. Nothing here
  // sends anything; the figures are the report's, and the job asks only after Make.
  const aiCost = document.getElementById("ai-cost");
  const aiLimit = document.getElementById("ai-limit");
  const aiModels = aiCost ? JSON.parse(aiCost.dataset.models) : {};
  let aiModel = aiCost ? aiCost.dataset.model : null;
  function aiWarn() {
    const region = document.getElementById("ai-warning-region");
    const amount = aiLimit.valueAsNumber;
    const low = amount >= 0 && amount < Number(aiModels[aiModel].limit);
    const drawn = document.getElementById("ai-warning");
    if (!low) {
      if (drawn) drawn.remove();
      return;
    }
    if (drawn) return;  // said once: typing on does not announce it again
    const cheaper = aiCost.dataset.cheaper;
    const offer = cheaper && cheaper !== aiModel;
    const box = document.createElement("div");
    box.id = "ai-warning";
    box.className = "callout warn";
    const words = box.appendChild(document.createElement("div"));
    const text = words.appendChild(document.createElement("p"));
    text.textContent = tr("ai.low", { model: aiModels[aiModel].name });
    if (offer) {
      text.textContent += ` ${tr("ai.cheaper", { model: aiModels[cheaper].name, amount: aiModels[cheaper].amount })}`;
      const line = words.appendChild(document.createElement("p"));
      line.className = "buttons";
      const use = line.appendChild(document.createElement("button"));
      use.type = "button";
      use.className = "sm";
      use.id = "ai-use-cheaper";
      use.textContent = tr("ai.use", { model: aiModels[cheaper].name });
      use.addEventListener("click", () => {
        aiModel = cheaper;
        aiLimit.value = aiModels[cheaper].limit;
        document.getElementById("ai-about").textContent = aiModels[cheaper].about;
        document.getElementById("ai-limit-hint").textContent = aiModels[cheaper].hint;
        box.remove();
        aiLimit.focus();  // the button is gone: the focus goes to what it filled in
        say(tr("ai.switched", { model: aiModels[cheaper].name }));
      });
    }
    region.append(box);
  }
  if (aiLimit) aiLimit.addEventListener("input", aiWarn);

  wire(make, async () => {
    if (make.dataset.blocked) {
      makeNote.hidden = false;
      say(makeNote.textContent, true);
      return;
    }
    // this job's choices for the AI chooser, never remembered: the switch and the model
    // are saved in Settings, and a limit belongs to one document. A report made with the
    // switch off says so: left out, a switch turned on in Settings since would count (#2450)
    const ai = aiCost ? { ai: shown.ai, ai_model: aiModel } : { ai: false };
    if (aiLimit) {
      const amount = aiLimit.valueAsNumber;
      if (!(amount >= 0) || !Number.isFinite(amount)) {
        say(tr("ai.limit_needed"), true);
        return;
      }
      ai.ai_limit = amount;
    }
    const folder = document.getElementById("output-folder").value.trim();
    if (!/^(\/|[A-Za-z]:[\\/]|\\\\)/.test(folder)) {
      say(tr("js.folder_needed"), true);
      return;
    }
    say(tr("js.starting"));
    try {
      const saved = await send("/api/v1/settings");
      // the language the report on screen was made with (#212)
      const settings = {
        language: shown.language,
        switched_off: shown.switched_off,
        skipped_silently: shown.skipped_silently ?? [],
        // as the report on screen was made, like the switches (#1706)
        acronym_full_uses: shown.acronym_full_uses ?? ACRONYM_DEFAULTS.acronym_full_uses,
        acronym_scope: shown.acronym_scope ?? ACRONYM_DEFAULTS.acronym_scope,
        voice: voice.value,
        speed: speed(),
        letter_pace: letterPace(),
        subtitles: document.getElementById("subtitles").checked,
        output_folder: folder,
      };
      const job = await send("/api/v1/jobs", json("POST", {
        kind: "audio",
        document: id,
        ...personalChoice(),
        // the plugins, like the chapters, belong to this job and are not saved (#688)
        settings: { ...settings, chapters: shown.chapters, plugins: shown.plugins, ...ai },
      }));
      // remembered for the next document once the audiobook has started (D-246); a start
      // refused as busy changes nothing; chapters stay with the document. The voice is
      // remembered only in place of a voice of the same language (or none): a German book
      // read by the German voice keeps the English voice chosen before (#211)
      // the text's language belongs to this document and is not remembered (D-521)
      // a saved setting this page does not show stays as saved: the body is every saved
      // setting, and one left out would go back to its default (#1650)
      const remembered = {
        ...saved.settings,
        ...settings,
        language: saved.settings.language,
        voice: rememberedVoice(saved.settings.voice),
      };
      await send("/api/v1/settings", json("PUT", remembered)).catch(() => {});  // the job runs either way
      location.assign(`/jobs/${job.id}`);
    } catch (error) {
      say(explain(error), true);
    }
  });
  // a page drawn while the analysis still runs (or is just ending, its report already
  // there) reloads itself when it ends, which would cancel a start halfway: the remembered
  // choices and the move to the job page (#299). Make waits for the reloaded page; the
  // status already says the analysis is running.
  if (box.dataset.events) make.disabled = true;
  refresh();
}

// ---- the job page ----------------------------------------------------------------------

function describe(progress) {
  const parts = [];
  if (progress.phase) parts.push(STRINGS[`phase.${progress.phase}`] ?? progress.phase);
  if (progress.phase === "reading" && progress.pages) parts.push(tr("js.pages", { done: progress.page, n: progress.pages }));
  if (progress.chunks_total) parts.push(tr("js.sentences", { done: progress.chunks_done, n: progress.chunks_total }));
  if (progress.phase === "speaking") {
    if (progress.seconds_left == null) parts.push(tr("js.measuring"));
    else {
      const minutes = Math.max(1, Math.ceil(progress.seconds_left / 60));
      parts.push(tr("js.minutes_left", { n: minutes }));
    }
  }
  if (progress.bytes_total) parts.push(tr("js.percent", { n: Math.floor((100 * progress.bytes_done) / progress.bytes_total) }));
  if (progress.phase === "building" && progress.fraction != null) parts.push(tr("js.percent", { n: Math.floor(100 * progress.fraction) }));
  return parts.join(", ");
}

function fraction(progress) {
  if (progress.phase === "reading" && progress.pages) return progress.page / progress.pages;
  if (progress.chunks_total) return progress.chunks_done / progress.chunks_total;
  if (progress.bytes_total) return progress.bytes_done / progress.bytes_total;
  if (progress.phase === "building" && progress.fraction != null) return progress.fraction;
  return null;
}

// Speaks progress at most every ANNOUNCE_EVERY ms, and at once when the phase changes, so a
// screen reader is not flooded (D-253). The visible text follows every event. `also` is said
// whenever given, after the progress when that is due: the region is written once per event,
// since a screen reader (and a MutationObserver) hears only its last text of a task (#2006).
function announcer(region) {
  let last = 0;
  let phase = null;
  return (progress, text, also = "") => {
    const now = Date.now();
    const due = progress.phase !== phase || now - last >= ANNOUNCE_EVERY;
    if (due) {
      phase = progress.phase;
      last = now;
    }
    const said = [due ? text : "", also].filter(Boolean).join(". ");
    if (said) region.textContent = said;
  };
}

function jobPage() {
  const box = document.getElementById("job");
  if (!box) return;
  const kind = box.dataset.kind;
  const doc = box.dataset.document;

  // the page's buttons are drawn disabled, so a click before this script ran waits instead
  // of doing nothing; each is enabled once its click is attached (#177)
  const cancel = document.getElementById("job-cancel");
  let asked = false; // the person cancelled: the end is the answer to their click
  if (cancel) {
    cancel.addEventListener("click", async () => {
      asked = true;
      try {
        await send(box.dataset.cancel, { method: "POST" });
      } catch (error) {
        say(explain(error), true);
      }
    });
    cancel.disabled = false;
  }

  if (box.dataset.state !== "running") {
    // a job that ended before its page loaded: its result is what the person came for
    const result = document.getElementById("result");
    if (result && !location.hash && !focusKept()) result.focus();
    return;
  }
  const bar = document.getElementById("job-bar");
  const text = document.getElementById("job-progress");
  const announce = announcer(document.getElementById("job-status"));
  follow(box.dataset.events, (progress) => {
    const shown = describe(progress);
    text.textContent = shown;
    const part = fraction(progress);
    if (part == null) bar.removeAttribute("value");
    else bar.value = Math.round(100 * part);
    bar.setAttribute("aria-valuetext", shown);
    announce(progress, shown);
  }, () => {
    if (kind === "script" && doc) {
      location.assign(`/documents/${doc}#step-check`);
    } else {
      reloadKeepingPlace("result", asked);
    }
  });
}

// ---- the audiobook job inline on Prepare (#391) -----------------------------------------

// A size as the server writes it (`Strings.size`): bytes, KB or MB, decimal units.
function sizeText(n) {
  if (n >= 1000000) return tr("common.megabytes", { n: decimal((n / 1000000).toFixed(1)) });
  if (n >= 1000) return tr("common.kilobytes", { n: Math.round(n / 1000) });
  return tr("common.bytes", { n });
}

// Where the job stands, as pages._chapter_now (D-695, #1054): the current chapter counted
// from 1 (0 before the first chunk, one past the last once every one is written), how far it
// is (0 to 1), and whether its files are being written. The progress names the last finished
// chunk; when that one ended its chapter, the chapter stays the current one until it is
// playable, and only then the next one begins.
function chapterNow(progress) {
  const chapters = progress.chapters || 0;
  const nothing = { now: 0, part: 0, saving: false };
  if (progress.phase === "encoding" || progress.phase === "done") return { ...nothing, now: chapters + 1 };
  const number = progress.chapter_number || 0;
  if (progress.phase !== "speaking" || !number) return nothing;
  if (progress.chapter_done) {
    if (!(progress.playable || []).includes(progress.chapter)) return { now: number, part: 1, saving: true };
    return { ...nothing, now: number + 1 };
  }
  const total = progress.chapter_chunks_total || 0;
  const part = total ? Math.min(1, (progress.chapter_chunks_done || 0) / total) : 0;
  return { now: number, part, saving: false };
}

// Dollars as the server writes them (`pages._dollars`): two decimals, the page's decimal sign.
function dollarsText(amount) {
  const fixed = Number(amount).toFixed(2).replace(".", STRINGS["common.decimal"] ?? ".");
  return tr("ai.dollars", { amount: fixed });
}

// What the AI chooser decided and spent so far, as pages._ai_running draws it first (#1660):
// "" for a job without the chooser.
function aiLine(ai) {
  if (!ai || !ai.usage) return "";
  const usage = ai.usage;
  const tokens = (usage.input || 0) + (usage.output || 0) + (usage.cache_read || 0) + (usage.cache_write || 0);
  const cost = ai.cost || 0;
  // an estimate below half a cent would round to nothing
  let amount = cost > 0 && cost < 0.005
    ? tr("ai.under", { dollars: dollarsText(0.01) })
    : tr("ai.about", { dollars: dollarsText(cost) });
  if (ai.limit != null) amount = tr("ai.of", { amount, limit: dollarsText(ai.limit) });
  const line = tr("ai.running", { decided: ai.decided || 0, n: ai.to_ask || 0, tokens, amount });
  if (!ai.stopped) return line;
  const why = STRINGS[`ai.stopped_${String(ai.stopped).replace(/-/g, "_")}`] ?? STRINGS["ai.stopped_error"];
  const left = (ai.to_ask || 0) - (ai.decided || 0);
  return tr("ai.stopped", { line, why: left > 0 ? tr("ai.left", { why, n: left }) : why });
}

// The running card's words, as pages._running_lines draws them first.
function cardShown(progress) {
  const { now, part: chapterPart, saving } = chapterNow(progress);
  const chapters = progress.chapters || 0;
  const inChapter = progress.phase === "speaking" && now >= 1 && now <= chapters;
  let head;
  if (saving) {
    head = tr("making.saving", { n: now, total: chapters });
  } else if (inChapter) {
    head = tr("making.speaking", { n: now, total: chapters });
  } else {
    const words = STRINGS[`phase.${progress.phase}`] ?? tr("job.state_running");
    head = words.charAt(0).toUpperCase() + words.slice(1);
  }
  const part = fraction(progress);
  const left = [];
  if (part != null) left.push(tr("js.percent", { n: Math.floor(100 * Math.min(1, part)) }));
  if (progress.phase === "speaking") {
    if (progress.seconds_left == null) left.push(tr("js.measuring"));
    else left.push(tr("js.minutes_left", { n: Math.max(1, Math.ceil(progress.seconds_left / 60)) }));
  }
  const sentences = progress.chunks_total
    ? tr("js.sentences", { done: progress.chunks_done || 0, n: progress.chunks_total })
    : "";
  const percent = Math.floor(100 * chapterPart);
  const chapterLine = inChapter
    ? tr("making.chapter_part", { n: now, total: chapters, part: tr("js.percent", { n: percent }) })
    : "";
  // what a screen reader is told: the same words, as one sentence
  const ai = aiLine(progress.ai);
  const said = [head, chapterLine, sentences, ...left, ai].filter(Boolean).join(", ");
  return { head, left: left.join(" · "), said, part, now, chapters, sentences, chapterLine, percent, ai };
}

// One bar per chapter: done ones full, the current one as far as it is (`percent`), later
// ones empty (bars, not widths: the CSP forbids style attributes).
function drawSegments(box, chapters, now, percent) {
  if (!box) return;
  while (box.children.length < chapters) {
    const seg = document.createElement("progress");
    seg.className = "job-seg";
    seg.max = 100;
    seg.value = 0;
    box.append(seg);
  }
  Array.from(box.children).forEach((seg, n) => {
    seg.classList.toggle("done", n + 1 < now);
    seg.classList.toggle("now", n + 1 === now);
    seg.value = n + 1 < now ? 100 : n + 1 === now ? percent : 0;
  });
}

// The Listen tab once a chapter of the book is playable (#1054): the audiobook's record is
// written only at the job's end, so the page drew it as "No audio yet".
function listenTab(doc) {
  const off = document.querySelector("span#tab-listen.tab-off");
  if (!off) return;
  const link = document.createElement("a");
  link.href = `/documents/${doc}/listen`;
  link.id = "tab-listen";
  link.append(...off.childNodes);
  const words = link.querySelector("span");
  if (words) words.textContent = tr("paper.listen");
  off.replaceWith(link);
}

// Waits until the job is no longer running, asking the server, never trusting the stream
// alone: Cancel frees the speech cache only once the voice has stopped writing to it.
// Wait until the job at `url` has left "running"; give up after `limit` ms (a voice stuck
// in native code may ignore the cancel): then nothing may be deleted (#433)
async function stopped(url, limit) {
  const until = Date.now() + limit;
  for (;;) {
    const job = await send(url);
    if (job.state !== "running") return true;
    if (Date.now() >= until) return false;
    await new Promise((done) => setTimeout(done, 250));
  }
}

function makingCard() {
  const card = document.getElementById("making");
  if (!card) return;
  const id = card.dataset.job;
  const doc = card.dataset.document;
  const settings = JSON.parse(card.dataset.settings || "null") || {};
  const jobUrl = `/api/v1/jobs/${id}`;
  function wire(button, click) {
    if (!button) return;
    button.addEventListener("click", click);
    button.disabled = false;
  }

  // Resume, Make it again and Replace start the audiobook again with the job's settings;
  // the spoken sentences in the cache are used again (Pause is today's cancel, #391).
  // Resume keeps the paused job's own "replace" choice: a paused replace run would
  // otherwise stop at the audiobook it was already allowed to replace (D-733)
  // Keep the settings adds the chapters with the settings the others were made with (#726)
  // A paused Regenerate goes on as one: the server then reads the settings from the book (#2349)
  // Settings that don't name the AI switch leave it off: left out, the saved one would count,
  // and the person never turned it on for this job (#2410, ADR 0002)
  async function restart(overwrite, keepSettings = false, regenerate = false) {
    try {
      const body = {
        kind: "audio", document: doc, settings: { ai: false, ...settings },
        overwrite, keep_settings: keepSettings, regenerate,
      };
      const job = await send("/api/v1/jobs", json("POST", body));
      location.assign(`/jobs/${job.id}`);
    } catch (error) {
      say(explain(error), true);
    }
  }
  wire(document.getElementById("job-replace"), () => restart(true));
  wire(document.getElementById("job-keep-settings"), () => restart(false, true));
  wire(document.getElementById("job-again"), () =>
    restart(
      card.dataset.overwrite === "true",
      card.dataset.keepSettings === "true",
      card.dataset.regenerate === "true",
    ));

  // the DELETE goes out only from inside the confirm box, which names what is lost (D-733)
  const free = document.getElementById("cache-free");
  wire(free, async () => {
    try {
      await send(`/api/v1/documents/${doc}/chunks`, { method: "DELETE" });
      const text = document.getElementById("cache-text") || document.getElementById("job-kept");
      if (text) text.textContent = tr("js.freed");
      (document.getElementById("free-box") || free).remove();
      say(tr("js.freed"), true);
    } catch (error) {
      say(explain(error), true);
    }
  });

  if (card.dataset.state !== "running") {
    // a job that ended before its page loaded: its result is what the person came for
    const result = document.getElementById("result");
    if (result && location.pathname.startsWith("/jobs/") && !location.hash && !focusKept()) {
      result.focus();
    }
    return;
  }

  let leaving = false; // Cancel's own steps decide where the page goes next
  let paused = false; // the person paused: the end is the answer to their click
  wire(document.getElementById("job-pause"), async () => {
    paused = true;
    say(tr("js.pausing"));
    try {
      await send(card.dataset.cancel, { method: "POST" });
    } catch (error) {
      say(explain(error), true);
    }
  });

  // Cancel = Pause, then, once the job has stopped, free the speech cache (D-694): the
  // DELETE never goes out while the voice may still write a chunk
  const cancelBox = document.getElementById("cancel-box");
  const cancelSize = document.getElementById("cancel-size");
  if (cancelBox) {
    cancelBox.addEventListener("toggle", async () => {
      if (!cancelBox.open || !cancelSize) return;
      try {
        const found = await send(`/api/v1/documents/${doc}`);
        cancelSize.textContent = tr("making.cancel_size", { size: sizeText(found.speech_cache_bytes) });
      } catch (error) {
        // the size drawn with the page stays
      }
    });
  }
  const cancel = document.getElementById("job-cancel");
  wire(cancel, async () => {
    if (leaving) return;
    leaving = true;
    cancel.setAttribute("aria-disabled", "true");
    say(tr("js.cancelling"));
    try {
      await send(card.dataset.cancel, { method: "POST" });
    } catch (error) {
      if (error.kind !== "finished") {
        leaving = false;
        cancel.removeAttribute("aria-disabled");
        say(explain(error), true);
        return;
      }
    }
    try {
      if (!(await stopped(jobUrl, Number(card.dataset.stopWait)))) {
        leaving = false;
        cancel.removeAttribute("aria-disabled");
        say(tr("js.not_stopped"), true);
        return;
      }
      say(tr("js.deleting"));
      await send(`/api/v1/documents/${doc}/chunks`, { method: "DELETE" });
    } catch (error) {
      say(explain(error), true);
      leaving = false;
      cancel.removeAttribute("aria-disabled");
      return;
    }
    reloadAt("making");
  });

  const bar = document.getElementById("job-bar");
  const chapter = document.getElementById("job-chapter");
  const left = document.getElementById("job-left");
  const count = document.getElementById("job-progress");
  const chapterLine = document.getElementById("job-chapter-progress");
  const status = document.getElementById("job-status");
  const announce = announcer(status);
  // each chapter is playable as soon as it is spoken (#723): the first one shows "Start
  // listening" (#724), and each one is said, apart from the throttled progress (D-253)
  const listenBox = document.getElementById("start-listening-box");
  let ready = (card.dataset.playable || "").split(",").filter(Boolean).length;
  follow(card.dataset.events, (progress) => {
    const shown = cardShown(progress);
    chapter.textContent = shown.head;
    left.textContent = shown.left;
    count.textContent = shown.sentences;
    document.getElementById("job-details").hidden = !shown.sentences;
    if (shown.part == null) bar.removeAttribute("value");
    else bar.value = Math.round(100 * Math.min(1, shown.part));
    let segs = document.getElementById("job-segments");
    if (!segs && shown.chapters) {
      segs = document.createElement("span");
      segs.id = "job-segments";
      segs.className = "segs";
      segs.setAttribute("aria-hidden", "true");
      bar.after(segs);
    }
    drawSegments(segs, shown.chapters, shown.now, shown.percent);
    if (chapterLine) {
      chapterLine.textContent = shown.chapterLine;
      chapterLine.hidden = !shown.chapterLine;
    }
    // a job without the AI chooser has no such line; one that asks gets it with its first
    // figures (#1660)
    let aiText = document.getElementById("job-ai");
    if (!aiText && shown.ai) {
      aiText = document.createElement("p");
      aiText.id = "job-ai";
      aiText.className = "job-count";
      document.getElementById("job-details").after(aiText);
    }
    if (aiText) {
      aiText.textContent = shown.ai;
      aiText.hidden = !shown.ai;
    }
    bar.setAttribute("aria-valuetext", shown.said);
    const playable = (progress.playable || []).length;
    let chapterReady = "";
    if (listenBox && playable > ready) {
      ready = playable;
      listenBox.hidden = false;
      listenTab(doc);
      chapterReady = tr("player.chapter_ready", { n: playable });
    }
    announce(progress, shown.said, chapterReady);
  }, () => {
    if (!leaving) reloadKeepingPlace("result", paused);
  });
}

// ---- the voice setup page --------------------------------------------------------------

function voicePage(draft) {
  const back = document.getElementById("voice-back");
  if (back && draft) {
    back.href = `/documents/${encodeURIComponent(draft.id)}#step-voice`;
    back.hidden = false;
    for (const note of document.querySelectorAll(".recommendation")) {
      note.hidden = note.dataset.language !== draft.language;
    }
    onVoiceLink((path) => keepVoiceDraft({ ...draft, path }));
  }
  voiceSamples();
  for (const form of document.querySelectorAll("#voice-download, #qwen-download")) {
    const button = form.querySelector("button");
    button.disabled = false;
    form.addEventListener("submit", async (event) => {
      event.preventDefault();
      const consent = form.querySelector("#voice-consent");
      if (consent && !consent.checked) {
        consent.focus();
        return;
      }
      button.disabled = true;
      try {
        const job = await send("/api/v1/voices/download", json("POST", { consent: true, plan: form.dataset.plan }));
        if (draft) keepVoiceDraft({ ...draft, path: `/jobs/${job.id}` });
        location.assign(`/jobs/${job.id}`);
      } catch (error) {
        button.disabled = false;
        say(explain(error), true);
      }
    });
  }
}

// The voice cards' samples (#419): the document page's preview job with the sample sentence
// of the voice's language; one plays at a time, and the player keeps no position (D-664).
function voiceSamples() {
  const audio = document.getElementById("voice-sample");
  const buttons = [...document.querySelectorAll("button.voice-play")];
  if (!audio || !buttons.length) return;
  let playing = null; // the button whose sample is loading or playing
  let asked = 0; // a later click wins over a sample still being made
  const show = (button, on) => {
    button.setAttribute("aria-label", on ? button.dataset.stop : button.dataset.play);
    button.querySelector("span").textContent = on ? button.dataset.stopShort : button.dataset.playShort;
    button.querySelector("use").setAttribute("href", on ? "#i-pause" : "#i-play");
  };
  const stop = () => {
    asked += 1;
    audio.pause();
    audio.removeAttribute("src");
    audio.load();
    if (playing) show(playing, false);
    playing = null;
  };
  audio.addEventListener("ended", stop);
  for (const button of buttons) {
    button.addEventListener("click", async () => {
      const again = playing === button;
      stop();
      if (again) return;
      playing = button;
      show(button, true);
      const mine = asked;
      say(tr("js.listening"));
      try {
        const body = { voice: button.dataset.voice, speed: 1, text: button.dataset.text };
        const job = await send("/api/v1/voices/preview", json("POST", body));
        follow(`/api/v1/jobs/${job.id}/events`, () => {}, (ended) => {
          if (mine !== asked) return; // stopped, or another sample asked for since
          if (ended.state !== "done" || !ended.files.length) {
            stop();
            say(ended.error ? failureOf(ended.error.error, ended.error.message) : tr(`job.state_${ended.state}`), true);
            return;
          }
          audio.src = `/api/v1/jobs/${ended.id}/files/${encodeURIComponent(ended.files[0].name)}`;
          say("");
          audio.play().catch(() => stop());
        });
      } catch (error) {
        if (mine === asked) stop();
        say(explain(error), true);
      }
    });
    button.disabled = false;
  }
}

// ---- the rail: the running job on the shelf (#387) ---------------------------------------

function shelf() {
  const item = document.getElementById("shelf-job");
  if (!item) return;
  const state = document.getElementById("shelf-job-state");
  const bar = document.getElementById("shelf-job-bar");
  function shown(progress) {
    const words = STRINGS[`phase.${progress.phase}`] ?? state.textContent;
    const part = fraction(progress);
    if (part == null) {
      bar.removeAttribute("value");
      state.textContent = words;
    } else {
      const n = Math.floor(100 * Math.min(1, part));
      bar.value = n;
      state.textContent = tr("shelf.made", { phase: words, n });
    }
  }
  function ended(job) {
    state.textContent = tr(`job.state_${job.state}`);
    if (job.state === "done") bar.value = 100;
  }
  // a page that follows this job already (its job page, its document while analysing)
  // feeds the shelf from its own stream
  if (STREAMS.has(item.dataset.events)) {
    follow(item.dataset.events, shown, ended, true);
    return;
  }
  // every other page holds no stream for the shelf: it asks now and then, never while the
  // tab is hidden, and stops once the job has ended
  let timer = null;
  let asking = false;
  let over = false;
  async function ask() {
    timer = null;
    if (over || asking || document.hidden) return;
    asking = true;
    try {
      const job = await send(item.dataset.job);
      if (job.state !== "running") {
        over = true;
        ended(job);
      } else if (job.progress) {
        shown(job.progress);
      }
    } catch (error) {
      over = true; // the server is gone or forgot the job: the shelf keeps its last words
    } finally {
      asking = false;
    }
    if (!over && !document.hidden && timer === null) timer = setTimeout(ask, SHELF_EVERY);
  }
  document.addEventListener("visibilitychange", () => {
    if (document.hidden) {
      clearTimeout(timer);
      timer = null;
    } else if (timer === null) {
      ask();
    }
  });
  timer = setTimeout(ask, SHELF_EVERY);
}

// ---- the Settings page (#388) -----------------------------------------------------------

// The update check's switch (#217): the server keeps the choice and makes the request,
// never this page.
function updatesSwitch() {
  const form = document.getElementById("updates");
  if (!form) return;
  const box = document.getElementById("settings-updates");
  if (!box) return;
  form.addEventListener("submit", (event) => event.preventDefault());
  box.addEventListener("change", async () => {
    const enabled = box.checked;
    box.disabled = true;
    try {
      await send(form.dataset.api, json("PUT", { enabled }));
      say(enabled ? tr("js.updates_on") : tr("js.updates_off"), true);
    } catch (error) {
      // off holds for this run even when it could not be saved: show the server's state
      box.checked = await send(form.dataset.api).then((now) => now.enabled, () => !enabled);
      say(explain(error), true);
    } finally {
      box.disabled = false;
    }
  });
  box.disabled = false;
}

// The AI chooser's key (#1689): the server stores it in the system keychain and answers
// where the key is, never the key. The field is emptied once the key is stored. Returns
// what shows the server's answer, so the switch can show the field when it is turned on.
function aiKey() {
  const form = document.getElementById("ai-key");
  const field = document.getElementById("settings-ai-key");
  const store = document.getElementById("ai-key-store");
  const remove = document.getElementById("ai-key-remove");
  const status = document.getElementById("ai-status");
  if (!form || !field || !store || !remove || !status) return () => {};
  function show(view) {
    form.hidden = !view.shown;
    status.textContent = view.status;
    remove.hidden = !view.stored;
    field.disabled = !view.usable;
    store.disabled = !view.usable;
    remove.disabled = false;
  }
  async function change(options, said) {
    store.disabled = true;
    remove.disabled = true;
    try {
      show(await send(form.dataset.api, options));
      field.value = "";
      say(said, true);
    } catch (error) {
      // the typed key stays in the field, to be put right
      say(explain(error), true);
      store.disabled = field.disabled;
      remove.disabled = false;
    }
  }
  form.addEventListener("submit", (event) => {
    event.preventDefault();
    if (!field.value.trim()) {
      field.focus();
      return;
    }
    change(json("POST", { key: field.value }), tr("js.ai_key_stored"));
  });
  remove.addEventListener("click", () => change({ method: "DELETE" }, tr("js.ai_key_removed")));
  const usable = form.dataset.usable === "yes";
  field.disabled = !usable;
  store.disabled = !usable;
  remove.disabled = false;
  return async () => show(await send(form.dataset.api));
}

// The AI chooser's switch and model (#1659): two saved settings, written with every other
// saved setting as it is now. The page sends nothing to a model, and neither does this.
function aiSwitch() {
  const form = document.getElementById("ai");
  if (!form) return;
  const box = document.getElementById("settings-ai");
  const model = document.getElementById("settings-ai-model");
  // the privacy page's heading has the form's id, and this runs on every page
  if (!box || !model) return;
  const keyShown = aiKey();
  form.addEventListener("submit", (event) => event.preventDefault());
  async function save(said) {
    box.disabled = true;
    model.disabled = true;
    try {
      const saved = (await send(form.dataset.api)).settings;
      await send(form.dataset.api, json("PUT", { ...saved, ai: box.checked, ai_model: model.value }));
      say(said(), true);
      // with the switch on the key's field shows; off, the status is the environment's
      await keyShown().catch(() => {});
    } catch (error) {
      // show what is saved, not what was clicked
      const now = await send(form.dataset.api).then((got) => got.settings, () => null);
      if (now) {
        box.checked = now.ai;
        model.value = now.ai_model;
      }
      say(explain(error), true);
    } finally {
      box.disabled = false;
      model.disabled = false;
    }
  }
  box.addEventListener("change", () => save(() => (box.checked ? tr("js.ai_on") : tr("js.ai_off"))));
  model.addEventListener("change", () => save(() => tr("js.ai_model", { model: model.selectedOptions[0].textContent })));
  box.disabled = false;
  model.disabled = false;
}

const LAYOUT_ROUTE = "/api/v1/player/layout";
const dropLayout = () => send(LAYOUT_ROUTE, { method: "DELETE", keepalive: true });

// Each area's size before the listener sizes it (#2312, #2317): the figures pane 320 px wide,
// 360 px in a window at least 1440 px wide, the footnote strip a fifth of the window's height.
// player.js fits it to the room the window leaves; Settings steps from it (#2468).
const WIDE_WINDOW = "(min-width: 1440px)";
const STRIP_INITIAL = 0.2;
function paneInitial() {
  return window.matchMedia(WIDE_WINDOW).matches ? 360 : 320;
}

// that size in whole percent of this window, as Settings' size fields hold it
function areaDefault(area) {
  if (area === "footnotes") return Math.round(STRIP_INITIAL * 100);
  return Math.round((paneInitial() / document.documentElement.clientWidth) * 100);
}

// The Listen page's layout (#2321, spec #2294 decision 22): each area's switch and size save
// themselves through the route the Listen page itself uses, without loading the page again, so
// the arrow keys can step through the sizes. One request after the other, so the last choice
// is the one kept, and each outlives the page: a size is saved as the person leaves its field,
// often by a click on a link. Reset layout (#2322) goes the same way, after what was chosen
// before it, and shows both areas' defaults at once.
// An empty field is the default size, from which a number field's own first step would go to
// its least value, the smallest area: the first step goes from the default instead. A number
// the field refuses is marked and said, and the switch beside it is saved with the size saved
// before (#2468).
function areaLayouts() {
  let sent = Promise.resolve();
  const resets = [];
  for (const form of document.querySelectorAll(".area-layout")) {
    const { area, size } = form.elements;
    const shown = form.querySelector('[role="switch"]');
    let kept = size.value === "" ? null : Number(size.value);
    resets.push(() => {
      shown.checked = true;
      size.value = "";
      kept = null;
      size.removeAttribute("aria-invalid");
    });
    const save = () => {
      if (size.validity.valid) {
        size.removeAttribute("aria-invalid");
        kept = size.value === "" ? null : Number(size.value);
      }
      const body = { area: area.value, state: shown.checked ? "shown" : "minimised", size: kept };
      sent = sent
        .then(() => send(LAYOUT_ROUTE, { ...json("PUT", body), keepalive: true }))
        .catch((error) => say(explain(error), true));
    };
    const refused = () => {
      size.setAttribute("aria-invalid", "true");
      const name = form.querySelector(`label[for="${size.id}"]`).textContent;
      say(tr("js.layout_size_invalid", { name, most: size.max }));
    };
    const stepped = (step) => {
      const least = Number(size.min);
      size.value = String(Math.min(Math.max(areaDefault(area.value) + step, least), Number(size.max)));
      size.dispatchEvent(new Event("input", { bubbles: true }));
      size.dispatchEvent(new Event("change", { bubbles: true }));
    };
    form.addEventListener("change", (event) => {
      if (event.target === size && !size.validity.valid) refused();
      else save();
    });
    form.addEventListener("submit", (event) => {
      event.preventDefault();
      save();
    });
    // Enter in a refused field: said here, not in the browser's own bubble
    size.addEventListener("invalid", (event) => {
      event.preventDefault();
      refused();
    });
    size.addEventListener("keydown", (event) => {
      const step = { ArrowUp: 1, ArrowDown: -1 }[event.key];
      if (!step || size.value !== "" || size.validity.badInput) return;
      if (event.altKey || event.ctrlKey || event.metaKey) return;
      event.preventDefault();
      stepped(step);
    });
    // the field's own arrow buttons: up in its upper half, down in its lower
    let up = true;
    let before = size.value;
    size.addEventListener("focus", () => {
      before = size.value;
    });
    size.addEventListener("pointerdown", (event) => {
      up = event.offsetY < size.clientHeight / 2;
    });
    size.addEventListener("input", (event) => {
      const fromEmpty = before === "" && !event.inputType && event.isTrusted && size.value === size.min;
      before = size.value;
      if (fromEmpty) {
        stepped(up ? 1 : -1);
        before = size.value;
      } else if (size.validity.valid) {
        size.removeAttribute("aria-invalid");
      }
    });
    form.querySelector(".save-line").hidden = true;
  }
  document.getElementById("layout-reset")?.addEventListener("submit", (event) => {
    event.preventDefault();
    for (const reset of resets) reset();
    sent = sent
      .then(dropLayout)
      .then(() => say(tr("js.layout_reset")))
      .catch((error) => say(explain(error), true));
  });
}

// ---- the window's own View menu (#2324, spec #2294 decision 21) -----------------------------
// The app's window runs `windowView("figures")`, or another of its items' names, in the page it
// shows (`view_script` in window.py): that way round, so no page can call the app. Every page
// has the receiver. The Listen page adds its areas (player.js); elsewhere only Reset layout
// acts: on Settings as its own button does, which shows the default layout and keeps what is
// typed and not yet saved, as loading the page again would not.
const windowViews = {
  reset: () => {
    const form = document.getElementById("layout-reset");
    if (form) form.requestSubmit();
    else {
      dropLayout().then(
        () => say(tr("js.layout_reset")),
        (error) => say(explain(error), true),
      );
    }
  },
};

function windowView(view) {
  windowViews[view]?.();
}

// The footnote hint's fields (#2336, spec #2294 decision 18), one per language. The server
// alone checks the words and stores a language's default as no entry. `texts` is what is
// typed, without the white space at its ends, which is never spoken; `refused` marks the
// fields whose words an error names and answers what to say, null when it names none.
function footnoteHints() {
  const group = document.getElementById("footnote-hint");
  const fields = [...group.querySelectorAll("input")];
  for (const field of fields) {
    field.addEventListener("input", () => field.removeAttribute("aria-invalid"));
    const own = document.getElementById(`footnote-hint-default-${field.lang}`);
    own.addEventListener("click", () => {
      field.value = field.dataset.default;
      field.removeAttribute("aria-invalid");
      field.focus(); // a screen reader says what now stands there
    });
    own.disabled = false;
  }
  return {
    texts() {
      const typed = {};
      for (const field of fields) {
        field.value = field.value.trim();
        field.removeAttribute("aria-invalid");
        typed[field.lang] = field.value;
      }
      return typed;
    },
    refused(error) {
      // "footnote_hints en: ..." from the settings, "footnote_hints.en: ..." from the API's limit
      const wrong = fields.filter((field) => error.message.includes(`footnote_hints ${field.lang}:`)
        || error.message.includes(`footnote_hints.${field.lang}:`));
      if (!wrong.length) return null;
      for (const field of wrong) field.setAttribute("aria-invalid", "true");
      return { text: tr("js.footnote_hint_invalid", { most: group.dataset.most }), details: error.message };
    },
  };
}

// The Listening section's switches and the cue save themselves through their forms' own GET,
// without loading the page again, as the Layout section does: a reload threw the focus to the
// page's top, and a cue pressed after a switch it had not saved threw the switch's choice away
// (#2468). Their buttons are for pages without the script. One request after the other, so the
// last choice is the one kept. Not `keepalive`: such a request that is answered by a redirect
// never ended in Chromium, and a switch is saved as it is pressed, not as the page is left.
function listeningChoices() {
  let sent = Promise.resolve();
  function keep(form, chosen) {
    const query = new URLSearchParams(new FormData(form));
    if (chosen) query.append(chosen.name, chosen.value); // the last value of a name counts
    sent = sent
      .then(() => answer(`${form.action}?${query}`))
      .then((response) => {
        if (!response.ok) throw refusal(response, {});
      })
      .catch((error) => say(explain(error), true));
  }
  for (const name of ["scroll", "announce", "keys", "sounds"]) {
    const box = document.getElementById(`settings-${name}`);
    if (!box) continue;
    const save = () => {
      keep(box.form);
      if (name === "keys") keysShown(box.checked);
    };
    box.addEventListener("change", save);
    box.form.addEventListener("submit", (event) => {
      event.preventDefault();
      save();
    });
    document.getElementById(`${name}-save-line`).hidden = true;
  }
  const cue = document.getElementById("silent-cue");
  cue?.addEventListener("submit", (event) => {
    event.preventDefault();
    const chosen = event.submitter;
    if (!chosen) return;
    for (const button of cue.querySelectorAll("button[name]")) {
      button.setAttribute("aria-pressed", String(button === chosen));
    }
    keep(cue, chosen);
  });
}

// What the page draws of the keyboard shortcuts as it loads (base.html), drawn again when the
// Settings switch changes them without a reload: the page's scripts read `data-keys`, and the
// rail's item shows the key ? while it opens the sheet
function keysShown(on) {
  const root = document.documentElement;
  if (on) delete root.dataset.keys;
  else root.dataset.keys = "off";
  const item = document.getElementById("keys-open");
  const shown = item?.querySelector("kbd");
  if (!on) shown?.remove();
  else if (item && !shown) {
    const key = document.createElement("kbd");
    key.setAttribute("aria-hidden", "true");
    key.textContent = "?";
    item.append(key);
  }
}

function settingsPage() {
  listeningChoices();
  areaLayouts();
  updatesSwitch();
  aiSwitch();
  const form = document.getElementById("defaults");
  if (!form) return;
  const folder = document.getElementById("settings-folder");
  const speed = voiceSpeed(document.getElementById("settings-speed"));
  for (const link of document.querySelectorAll(".settings-jump a")) {
    document.getElementById(link.hash.slice(1)).tabIndex = -1;
  }
  const hints = footnoteHints();
  const save = document.getElementById("settings-save");
  form.addEventListener("submit", async (event) => {
    event.preventDefault();
    if (!folder.value.trim()) {
      folder.focus();
      return;
    }
    say(tr("settings.saving"));
    try {
      // the settings as saved now, with only these three changed: switches, voice and letter
      // pace someone chose elsewhere are kept
      const saved = (await send(form.dataset.api)).settings;
      saved.output_folder = folder.value.trim();
      saved.speed = speed();
      saved.footnote_hints = hints.texts();
      await send(form.dataset.api, json("PUT", saved));
      say(tr("settings.saved"), true);
    } catch (error) {
      say(hints.refused(error) ?? explain(error), true);
    }
  });
  save.disabled = false;
}

// True while the person types: the page's keys leave such a field alone (#394). A select
// counts too, since letters and arrows choose in it.
const NOT_TYPED = new Set(["button", "checkbox", "radio", "range", "submit", "reset", "color", "file", "image"]);

// The page-wide single keys, unless switched off in Settings (#394): then only
// Esc and the rail's Keyboard shortcuts item are left.
function shortcutsOn() {
  return document.documentElement.dataset.keys !== "off";
}

function typing(target) {
  if (!(target instanceof Element)) return false;
  if (target.closest("textarea, select, [contenteditable]:not([contenteditable='false'])")) return true;
  return target instanceof HTMLInputElement && !NOT_TYPED.has(target.type);
}

// The keyboard shortcuts sheet (#394): a modal dialog, opened by ? on every page (unless the
// keys are switched off) and by the rail's item; Esc or its button closes it, and the focus
// goes back where it was.
function shortcutsSheet() {
  const sheet = document.getElementById("keys");
  const open = document.getElementById("keys-open");
  const close = document.getElementById("keys-close");
  if (!sheet || !open || !close || typeof sheet.showModal !== "function") return;
  let opener = null;
  function show() {
    if (sheet.open) return;
    opener = document.activeElement;
    sheet.showModal();
  }
  open.addEventListener("click", show);
  close.addEventListener("click", () => sheet.close());
  sheet.addEventListener("close", () => {
    if (opener && opener !== document.body && opener.isConnected) opener.focus();
    opener = null;
  });
  document.addEventListener("keydown", (event) => {
    if (event.key !== "?" || event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) return;
    if (!shortcutsOn() || typing(event.target) || document.querySelector("dialog[open]")) return;
    event.preventDefault();
    show(); // a held ? opens it once: the open sheet stops the repeats above
  });
  open.disabled = false; // drawn disabled until here (#350, #427)
  close.disabled = false;
}

// ---- quitting the app without a window (#215, D-797) ---------------------------------------

function quitPage() {
  const button = document.getElementById("quit-now");
  if (!button) return;
  button.addEventListener("click", async () => {
    button.disabled = true;
    try {
      await send(button.dataset.api, { method: "POST" });
    } catch (error) {
      button.disabled = false;
      say(error.failure || error.message, true);
      return;
    }
    document.getElementById("quit-ask").hidden = true;
    const done = document.getElementById("quit-done");
    done.hidden = false;
    done.focus();
  });
  button.disabled = false; // drawn disabled until here (#350, #427)
}

// The app without a window (launched as "browser", #215): the server stops by itself after
// 15 minutes without a request while no job runs. Reading sends none, so a page that is in
// sight asks for the job list once a minute; a hidden or closed tab lets it stop (#631).
const KEEP_ALIVE_EVERY = 60_000;

function keepAlive() {
  const url = document.body.dataset.keepAlive;
  if (!url) return;
  window.setInterval(() => {
    if (document.visibilityState !== "visible") return;
    const done = document.getElementById("quit-done");
    if (done && !done.hidden) return; // Quit was pressed
    fetch(url, { cache: "no-store" }).catch(() => {}); // gone: nothing left to keep
  }, KEEP_ALIVE_EVERY);
}

// A radio button the arrow keys reach is focused by the keyboard, but WebKit does not count
// it so: `:focus-visible` stays off, and the choice just made would show no focus ring
// (#2517). The class gives it the ring until it loses the focus.
function radioRings() {
  let arrowed = false; // the last key pressed was an arrow, and no pointer was pressed since
  document.addEventListener("keydown", (event) => (arrowed = /^Arrow/.test(event.key)), true);
  document.addEventListener("pointerdown", () => (arrowed = false), true);
  document.addEventListener("focusin", (event) => {
    const radio = event.target;
    if (arrowed && radio instanceof HTMLInputElement && radio.type === "radio") radio.classList.add("arrowed");
  });
  document.addEventListener("focusout", (event) => event.target.classList?.remove("arrowed"));
}

function focusTarget() {
  if (focusKept()) {
    const back = history.state.focusBack && document.getElementById(history.state.focusBack);
    history.replaceState(null, "", location.pathname + location.search);
    if (back) back.focus({ preventScroll: true });
    return;
  }
  if (!location.hash) return;
  const target = document.getElementById(location.hash.slice(1));
  if (!target || !target.hasAttribute("tabindex")) return;
  target.focus();
  placed = target;
  // the fragment has done its work: left in the address, WebKit scrolls to it and focuses
  // it once more when the page has loaded, under a key press or click made in the meantime
  history.replaceState(null, "", location.pathname + location.search);
}

document.addEventListener("DOMContentLoaded", () => {
  const data = document.getElementById("strings");
  STRINGS = data ? JSON.parse(data.textContent) : {};
  startPage();
  librarySearch();
  capturesPage();
  removal();
  bookBoxes();
  generateButtons();
  regenerateBox();
  const draft = voiceDraft();
  documentPage(draft);
  makingCard();
  jobPage();
  voicePage(draft);
  settingsPage();
  shelf();
  shortcutsSheet();
  quitPage();
  keepAlive();
  radioRings();
  focusTarget();
});
