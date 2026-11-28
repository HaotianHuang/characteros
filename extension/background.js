// Reports open tabs to the daemon on this machine once a second and carries out the
// commands it sends back. It talks only to 127.0.0.1; nothing leaves the computer from here.
const ENDPOINT = "http://127.0.0.1:7878/browser";
let running = false;
let pages = {}; // tab id -> what we read from that page, sent with the next report
let sensed = []; // what sense.js saw in the pages since the last report, oldest first
let wake = null; // cuts the wait before the next report short (something worth telling at once)

// What the pages are doing, from sense.js in each of them: kept for the next report, and when it
// matters (a video watched again, words copied, a new address) the report goes at once.
chrome.runtime.onMessage.addListener((message, sender) => {
  if (!message || !message.sense || !sender.tab) return;
  sensed.push(Object.assign(message.sense, { tab: sender.tab.id, active: !!sender.tab.active, window: sender.tab.windowId,
                                            frame: !!sender.frameId }));   // (from a frame inside the page: an embedded player, a post)
  if (sensed.length > 800) sensed = sensed.slice(-500);   // (a page gone wild: the newest is what matters)
  if (message.urgent && wake) wake();
});

// What the pages ask the network for, by kind (a stream of video, the next screenful of a
// feed): only where to and what kind, never what was sent or what came back.
const fetched = {}; // tab id -> {kind: count}, since the last report
if (chrome.webRequest) {
  chrome.webRequest.onCompleted.addListener((d) => {
    if (d.tabId < 0) return;
    const kinds = fetched[d.tabId] || (fetched[d.tabId] = {});
    kinds[d.type] = (kinds[d.type] || 0) + 1;
  }, { urls: ["<all_urls>"] });
}

// A document the browser shows in its own viewer (a PDF), where no page script runs: told by
// what the server said it was, so the characters can read its words apart (chard/documents.py).
if (chrome.webRequest && chrome.webRequest.onHeadersReceived) {
  chrome.webRequest.onHeadersReceived.addListener((d) => {
    if (d.tabId < 0 || !/^https?:/.test(d.url)) return;
    const kind = (d.responseHeaders || []).find((h) => h.name.toLowerCase() === "content-type");
    if (!kind || !/application\/pdf/i.test(kind.value || "")) return;
    setTimeout(() => chrome.tabs.get(d.tabId).then((tab) => {
      if (!tab || tab.url !== d.url) return;   // (gone elsewhere since)
      sensed.push({ kind: "doc", mime: "pdf", tab: tab.id, url: d.url, title: tab.title || "", t: Date.now(),
                    active: !!tab.active, window: tab.windowId, frame: false });
      if (wake) wake();
    }).catch(() => {}), 1500);
  }, { urls: ["<all_urls>"], types: ["main_frame"] }, ["responseHeaders"]);
}

// A file they downloaded (a paper, say): where it went, from where, while that page was in front;
// a PDF's words can then be read where it landed (chard/documents.py). Never from a private
// site: sense.py lets go of any such, by where it came from.
if (chrome.downloads && chrome.downloads.onChanged) {
  chrome.downloads.onChanged.addListener((delta) => {
    if (!delta.state || delta.state.current !== "complete") return;
    chrome.downloads.search({ id: delta.id }).then(async ([item]) => {
      const from = (item && (item.finalUrl || item.url)) || "";
      if (!item || item.incognito || !/^https?:/.test(from)) return;
      const [tab] = await chrome.tabs.query({ active: true, lastFocusedWindow: true });
      if (!tab || !/^https?:/.test(tab.url || "")) return;
      sensed.push({ kind: "download", tab: tab.id, url: tab.url, title: tab.title || "", t: Date.now(), active: true,
                    window: tab.windowId, frame: false, file: item.filename || "", from, mime: item.mime || "", bytes: item.fileSize || 0 });
      if (wake) wake();
    }).catch(() => {});
  });
}

// Runs inside the page: its title, any selected text, its main text, and what the person
// has typed into it (a writing pad, a form, an editor), which is not part of a page's text.
// Passwords and the like are never read.
async function readPage() {
  const main = document.querySelector("article, main, [role=main]") || document.body;
  const typed = [];
  // A Google Doc (or Sheet, or Slides) draws its words as a picture, so there is nothing in
  // the page to read. But the page may ask Google for the document as plain text, as the
  // person themselves could from the File menu: so that is what is read.
  const doc = location.pathname.match(/^\/(document|spreadsheets|presentation)\/d\/([^/]+)/);
  if (doc) {
    try {
      const kind = { document: "txt", spreadsheets: "csv", presentation: "txt" }[doc[1]];
      const answer = await fetch(`${location.origin}/${doc[1]}/d/${doc[2]}/export?format=${kind}`, { credentials: "include" });
      const words = answer.ok ? (await answer.text()).trim() : "";
      if (words.length >= 12 && !/^\s*<(!doctype|html)/i.test(words)) typed.push(words.slice(-6000));
    } catch (e) {
      // Not allowed, or offline: the daemon falls back on looking at the screen.
    }
  }
  const secret = /pass|secret|card|cvv|cvc|ssn|token|pin\b|otp/i;
  for (const box of document.querySelectorAll("textarea, input, [contenteditable=''], [contenteditable='true'], [role=textbox]")) {
    const kind = (box.getAttribute("type") || "text").toLowerCase();
    if (box.tagName === "INPUT" && !["text", "search", ""].includes(kind)) continue;
    const hint = [box.name, box.id, box.getAttribute("autocomplete"), box.getAttribute("aria-label"), box.placeholder].join(" ");
    if (secret.test(hint)) continue;
    const words = (box.value !== undefined ? box.value : box.innerText || "").trim();
    if (words.length < 12) continue;
    typed.push(words.replace(/[ \t]+/g, " ").slice(-6000)); // the end of a long piece is the newest part
    if (typed.length >= 4) break;
  }
  // Where the links go (for a character reading round a subject in its own room).
  const links = [];
  for (const a of document.querySelectorAll("a[href]")) {
    const words = (a.innerText || "").replace(/\s+/g, " ").trim();
    if (words.length < 3 || !/^https?:/.test(a.href) || links.some((l) => l[1] === a.href)) continue;
    links.push([words.slice(0, 120), a.href.slice(0, 400)]);
    if (links.length >= 40) break;
  }
  return {
    title: document.title,
    description: document.querySelector('meta[name="description"]')?.content || "",
    selection: String(getSelection()).slice(0, 2500),
    text: (main?.innerText || "").replace(/\s+/g, " ").slice(0, 12000),
    typed,
    links: JSON.stringify(links),
    viewport: JSON.stringify([innerWidth, innerHeight, devicePixelRatio]),
  };
}

// Runs inside the page: where on the page is the thing called `words` (a button, a link, a
// menu, a sentence)? Its box in the page's own pixels, the page's size, and whether it is a
// box for a password or the like (which no character ever types into).
// Runs inside the page: a ring drawn round `words` (a pen line, by hand), with the character's
// name on a tag and, if there is one, what it said about them on a note beneath: part of the page
// itself, so they scroll with it, stay with the words if the page reflows, and go with the tab.
// The newest ring is bright; older ones fade back. The note's ✕ puts both away. Resolves
// {box: [x, y, w, h] where the words are on the screen now, size}, or null if they are not there.
function ringOnPage(words, colour, name, note) {
  const want = String(words || "").toLowerCase().replace(/\s+/g, " ").trim();
  if (!want || !document.body) return null;
  colour = colour || "#e8772a";
  let target = null;   // a Range over the words, or an element (a button, a link) that is them
  const controls = document.querySelectorAll("button, a, [role=button], [role=menuitem], [role=tab], input[type=submit], input[type=button], label, summary, select");
  for (const el of controls) {
    const label = [el.innerText, el.value, el.getAttribute("aria-label"), el.getAttribute("title")].filter(Boolean).join(" ").toLowerCase().replace(/\s+/g, " ");
    if (label && label.length < want.length * 3 + 20 && label.includes(want) && el.getClientRects().length) { target = el; break; }
  }
  if (!target && globalThis.characterosWords) target = globalThis.characterosWords(want);   // (the words, even across a link: words.js)
  if (!target) return null;
  const rect = () => target.getBoundingClientRect();
  if (rect().top < 60 || rect().bottom > innerHeight - 60) window.scrollBy({ top: rect().top - innerHeight * 0.35, behavior: "instant" });
  for (const old of document.querySelectorAll("characteros-ring")) old.setAttribute("data-old", "");
  const all = [...document.querySelectorAll("characteros-ring")];
  if (all.length >= 6) all[0].remove();
  const host = document.createElement("characteros-ring");
  host.style.cssText = "position:absolute;z-index:2147483646;left:0;top:0;pointer-events:none;";
  const shadow = host.attachShadow({ mode: "open" });
  shadow.innerHTML = `<style>
    :host([data-old]) svg path{stroke-opacity:.38} :host([data-old]) .tag{opacity:.45}
    svg{position:absolute;left:0;top:0;overflow:visible}
    path{fill:none;stroke:${colour};stroke-width:2.6;stroke-linecap:round;stroke-dasharray:var(--len);stroke-dashoffset:var(--len);animation:draw .55s ease-out forwards}
    @keyframes draw{to{stroke-dashoffset:0}}
    .tag{position:absolute;white-space:nowrap;font:700 10px/1 system-ui,sans-serif;color:#fff;background:${colour};border-radius:8px;padding:3px 7px;
         letter-spacing:.03em;box-shadow:0 1px 3px #0003;animation:pop .3s .45s both}
    .card{position:absolute;pointer-events:auto;font:500 13px/1.35 system-ui,sans-serif;color:#2b2630;background:#fff7d6;
          border:1.5px solid ${colour};border-radius:3px 9px 9px 9px;padding:7px 24px 8px 10px;width:max-content;max-width:280px;
          box-shadow:2px 3px 8px #0002;transform:rotate(-.6deg);animation:pop .35s .55s both}
    .card .who{font-weight:700;color:${colour};font-size:10px;letter-spacing:.05em;text-transform:uppercase;margin-bottom:2px}
    .x{position:absolute;top:3px;right:5px;cursor:pointer;color:#a99;font-size:12px;border:0;background:none;padding:2px}
    @keyframes pop{from{opacity:0;transform:translateY(-3px) scale(.95)}to{opacity:1;transform:none}}</style>
    <svg><path/></svg><div class="tag"></div>${note ? '<div class="card"><button class="x" title="Put it away">✕</button><div class="who"></div><div class="say"></div></div>' : ""}`;
  shadow.querySelector(".tag").textContent = name || "";
  if (note) {
    shadow.querySelector(".who").textContent = name || "";
    shadow.querySelector(".say").textContent = note;
    shadow.querySelector(".x").onclick = () => { host.remove(); };
  }
  document.documentElement.appendChild(host);
  const path = shadow.querySelector("path"), svg = shadow.querySelector("svg"), tag = shadow.querySelector(".tag"), card = shadow.querySelector(".card");
  const wobble = Math.random() * 0.6 + 0.7;
  function place() {   // (in the page's own coordinates: it scrolls with it; again whenever anything moves)
    if (!host.isConnected) return;
    const r = rect();
    if (!r.width && !r.height) { host.style.display = "none"; return; }
    host.style.display = "";
    const pad = 7, w = r.width + pad * 2, h = r.height + pad * 2, x = r.left + scrollX - pad, y = r.top + scrollY - pad;
    const cx = x + w / 2, cy = y + h / 2, rx = w / 2 + 4, ry = h / 2 + 3;
    // an ellipse by hand: begun a little past the top, gone round, and overshooting where it began
    const pts = [];
    for (let i = 0; i <= 44; i++) {
      const a = -Math.PI / 2 - 0.35 + (i / 40) * Math.PI * 2;
      const k = 1 + 0.045 * Math.sin(i * wobble) + (i > 36 ? 0.06 * (i - 36) / 8 : 0);
      pts.push([cx + Math.cos(a) * rx * k, cy + Math.sin(a) * ry * k * (1 + 0.04 * Math.cos(i * 0.7))]);
    }
    path.setAttribute("d", "M" + pts.map((p) => p.map((n) => n.toFixed(1)).join(",")).join(" L"));
    path.style.setProperty("--len", Math.ceil(path.getTotalLength ? path.getTotalLength() : 2000));
    tag.style.left = `${cx + rx - 18}px`;
    tag.style.top = `${cy + ry - 4}px`;
    if (card) {
      card.style.left = `${Math.max(scrollX + 8, Math.min(x, scrollX + innerWidth - 300))}px`;
      card.style.top = `${cy + ry + 16}px`;
    }
  }
  place();
  let queued = false;
  const again = () => { if (!queued) { queued = true; requestAnimationFrame(() => { queued = false; place(); }); } };
  addEventListener("scroll", again, { capture: true, passive: true });   // (a box inside the page that scrolls, too)
  addEventListener("resize", again);
  new ResizeObserver(again).observe(document.body);
  const r = rect();
  return { box: [r.left, r.top, r.width, r.height], size: [innerWidth, innerHeight] };
}

function findOnPage(words, mark, colour, stay) {
  const want = String(words || "").toLowerCase().replace(/\s+/g, " ").trim();
  if (!want) return null;
  const size = [innerWidth, innerHeight];
  const visible = (r) => r.width > 0 && r.height > 0 && r.bottom > 0 && r.top < innerHeight && r.right > 0 && r.left < innerWidth;
  // A control first: what a person would press.
  const controls = document.querySelectorAll("button, a, [role=button], [role=menuitem], [role=tab], input[type=submit], input[type=button], label, summary, select, [aria-label], [title]");
  for (const el of controls) {
    const name = [el.innerText, el.value, el.getAttribute("aria-label"), el.getAttribute("title")].filter(Boolean).join(" ").toLowerCase().replace(/\s+/g, " ");
    const r = el.getBoundingClientRect();
    if (name.includes(want) && visible(r)) return { box: [r.left, r.top, r.width, r.height], size, control: true };
  }
  // Else the words themselves, in the text (even across a link: words.js).
  const range = globalThis.characterosWords ? globalThis.characterosWords(want) : null;
  if (range) {
    const r = range.getBoundingClientRect();
    if (r.top < 0 || r.bottom > innerHeight) {
      if (stay) return null;   // (only what is on their screen: their page is not moved under them)
      range.startContainer.parentElement.scrollIntoView({ block: "center" });
    }
    const seen = range.getBoundingClientRect();
    if (mark && window.CSS && CSS.highlights) {
      // A pencil line under it, in the character's colour: it stays until the page is reloaded.
      const kept = CSS.highlights.get("characteros") || new Highlight();
      kept.add(range);
      CSS.highlights.set("characteros", kept);
      if (!document.getElementById("characteros-pencil")) {
        const style = document.createElement("style");
        style.id = "characteros-pencil";
        style.textContent = `::highlight(characteros) { text-decoration: underline wavy ${colour || "#b06a2a"} 2px; text-underline-offset: 4px; }`;
        document.head.appendChild(style);
      }
    }
    return { box: [seen.left, seen.top, seen.width, seen.height], size, control: false };
  }
  return null;
}

// Runs inside the page: a note from a character by the words `words`: the words get a wash of
// its colour, and a little card with its name and the note sits just under them (in a shadow
// root, so the page's own styles leave it alone; ✕ puts it away). Its box in the page's pixels.
function noteOnPage(words, note, colour, name) {
  const want = String(words || "").toLowerCase().replace(/\s+/g, " ").trim();
  if (!want || !document.body) return null;
  const range = globalThis.characterosWords ? globalThis.characterosWords(want) : null;   // (even across a link: words.js)
  if (!range) return null;
  const r0 = range.getBoundingClientRect();
  if (r0.top < 80 || r0.bottom > innerHeight - 140) {
    window.scrollBy({ top: r0.top - innerHeight * 0.3, behavior: "instant" });
  }
  if (window.CSS && CSS.highlights) {
    const kept = CSS.highlights.get("characteros-note") || new Highlight();
    kept.add(range);
    CSS.highlights.set("characteros-note", kept);
    if (!document.getElementById("characteros-note-style")) {
      const style = document.createElement("style");
      style.id = "characteros-note-style";
      style.textContent = `::highlight(characteros-note) { background-color: ${colour}38; text-decoration: underline ${colour} 2px; text-underline-offset: 3px; }`;
      document.head.appendChild(style);
    }
  }
  const r = range.getBoundingClientRect();
  const host = document.createElement("characteros-note");
  host.style.cssText = `position:absolute;z-index:2147483647;left:${Math.max(8, Math.min(r.left + scrollX, scrollX + innerWidth - 300))}px;` +
                       `top:${r.bottom + scrollY + 6}px;`;
  const shadow = host.attachShadow({ mode: "closed" });
  shadow.innerHTML = `<style>
    .card{font:500 13px/1.35 system-ui,sans-serif;color:#2b2630;background:#fff7ef;border:2px solid ${colour};border-radius:9px;
          padding:7px 26px 8px 10px;max-width:270px;box-shadow:0 3px 10px #0003;position:relative;animation:in .35s ease-out}
    .who{font-weight:700;color:${colour};font-size:11px;letter-spacing:.03em;text-transform:uppercase;margin-bottom:2px}
    .x{position:absolute;top:3px;right:6px;cursor:pointer;color:#a99;font-size:12px;border:0;background:none}
    .card:before{content:"";position:absolute;top:-8px;left:14px;border:7px solid transparent;border-bottom-color:${colour};border-top:0}
    @keyframes in{from{opacity:0;transform:translateY(-4px) scale(.96)}to{opacity:1;transform:none}}</style>
    <div class="card"><button class="x" title="Put it away">✕</button><div class="who"></div><div class="say"></div></div>`;
  shadow.querySelector(".who").textContent = name || "";
  shadow.querySelector(".say").textContent = note;
  shadow.querySelector(".x").onclick = () => host.remove();
  document.body.appendChild(host);
  return { box: [r.left, r.top, r.width, r.height], size: [innerWidth, innerHeight] };
}

// Runs inside the page: the pencil marks kept in its margin (chard/margin.py), drawn quietly where
// the words are, never scrolling the page: a soft graphite underline under the words, and in the
// margin beside them a small note with who wrote it and when. A connection ("like Field Notes, Tue
// 17 Nov") opens that other page at its words. "rub out" forgets a mark for good. Marks follow
// their words if the page reflows. The ids of those that found their words.
function pencilOnPage(marks) {
  if (!document.body || !Array.isArray(marks)) return [];
  const kept = window.__characterosPencil || (window.__characterosPencil = { marks: new Map(), observer: null });
  const place = (entry) => {
    const r = entry.range.getBoundingClientRect();
    if (!r.width && !r.height) { entry.host.style.display = "none"; return; }
    let block = entry.range.startContainer.parentElement;
    while (block && getComputedStyle(block).display.startsWith("inline")) block = block.parentElement;
    const column = (block || document.body).getBoundingClientRect();
    const room = innerWidth - column.right;
    entry.host.style.display = "";
    if (room >= 190) {   // in the margin, beside the line
      entry.host.style.left = `${column.right + scrollX + 16}px`;
      entry.host.style.top = `${r.top + scrollY - 2}px`;
      entry.host.style.maxWidth = `${Math.min(220, room - 28)}px`;
    } else {             // no margin to speak of: small, just under the words
      entry.host.style.left = `${Math.max(8, Math.min(r.left + scrollX, scrollX + innerWidth - 230))}px`;
      entry.host.style.top = `${r.bottom + scrollY + 4}px`;
      entry.host.style.maxWidth = "220px";
    }
  };
  if (!document.getElementById("characteros-pencil-style")) {
    const style = document.createElement("style");
    style.id = "characteros-pencil-style";
    style.textContent = "::highlight(characteros-pencil) { text-decoration: underline #6d717a 1.5px; text-underline-offset: 4px; }";
    document.head.appendChild(style);
  }
  const lines = (window.CSS && CSS.highlights) ? (CSS.highlights.get("characteros-pencil") || new Highlight()) : null;
  const placed = [];
  for (const mark of marks) {
    if (kept.marks.has(mark.id)) { placed.push(mark.id); continue; }
    const want = String(mark.words || "").toLowerCase().replace(/\s+/g, " ").trim();
    const range = want && globalThis.characterosWords ? globalThis.characterosWords(want) : null;
    if (!range) continue;
    const host = document.createElement("characteros-pencil");
    host.style.cssText = "position:absolute;z-index:2147483646;pointer-events:auto;";
    const shadow = host.attachShadow({ mode: "closed" });
    shadow.innerHTML = `<style>
      .m{font:italic 13px/1.3 Georgia,"Iowan Old Style",serif;color:#4f535a;border-left:1.5px solid #9a9ea6;padding:1px 0 2px 8px;
         animation:in .6s ease-out}
      .by{font:600 10px/1.2 system-ui,sans-serif;color:#8a8e96;letter-spacing:.02em;margin-top:2px;font-style:normal}
      a{color:inherit;text-decoration:underline dotted #8a8e96;text-underline-offset:3px;cursor:pointer}
      .rub{font:10px system-ui,sans-serif;color:#a2a6ad;border:0;background:none;cursor:pointer;padding:0 0 0 6px;visibility:hidden}
      .m:hover .rub{visibility:visible}
      .paw{border-left:0;padding-left:0}
      .paw svg{display:block;width:22px;height:22px;fill:#6d717a;opacity:.85;transform:rotate(-14deg)}
      .paw .by{visibility:hidden}
      .paw:hover .by{visibility:visible}
      @keyframes in{from{opacity:0;transform:translateX(-4px)}to{opacity:1;transform:none}}</style>
      <div class="m"><span class="say"></span><div class="by"><span class="who"></span><button class="rub" title="Rub it out, for good">rub out</button></div></div>`;
    const say = shadow.querySelector(".say");
    if (mark.kind === "paw") {   // (only its paw print, where it found the crux: the words say it)
      shadow.querySelector(".m").classList.add("paw");
      shadow.querySelector(".m").title = mark.note || "the Fox found the crux here";
      say.innerHTML = `<svg viewBox="0 0 24 24" aria-label="a paw print"><ellipse cx="12" cy="16" rx="5.2" ry="4.4"/>
        <ellipse cx="5.2" cy="10.4" rx="2" ry="2.6"/><ellipse cx="9.4" cy="6.6" rx="2" ry="2.7"/>
        <ellipse cx="14.6" cy="6.6" rx="2" ry="2.7"/><ellipse cx="18.8" cy="10.4" rx="2" ry="2.6"/></svg>`;
    } else if (mark.link) {
      const a = document.createElement("a");
      a.href = mark.link; a.target = "_blank"; a.rel = "noopener"; a.textContent = mark.note;
      say.appendChild(a);
    } else {
      say.textContent = mark.note;
    }
    shadow.querySelector(".who").textContent = mark.by || "";
    shadow.querySelector(".rub").onclick = () => {
      host.remove();
      if (lines) lines.delete(range);
      kept.marks.delete(mark.id);
      chrome.runtime.sendMessage({ sense: { kind: "margin", erase: mark.id, t: Date.now(), url: location.href, title: document.title } });
    };
    document.body.appendChild(host);
    if (lines) lines.add(range);
    const entry = { range, host };
    kept.marks.set(mark.id, entry);
    place(entry);
    placed.push(mark.id);
  }
  if (lines) CSS.highlights.set("characteros-pencil", lines);
  if (!kept.observer && window.ResizeObserver) {   // (the page reflowed: the marks go with their words)
    let soon = null;
    kept.observer = new ResizeObserver(() => { clearTimeout(soon); soon = setTimeout(() => kept.marks.forEach(place), 120); });
    kept.observer.observe(document.body);
  }
  return placed;
}

// Runs inside the page: is the box that has the caret one for a secret?
function focusIsSecret() {
  let box = document.activeElement;
  while (box && box.tagName === "IFRAME" && box.contentDocument) box = box.contentDocument.activeElement;
  if (!box) return false;
  const kind = (box.getAttribute("type") || "").toLowerCase();
  const hint = [kind, box.name, box.id, box.getAttribute("autocomplete"), box.getAttribute("aria-label"), box.placeholder].join(" ");
  return kind === "password" || /pass|secret|card|cvv|cvc|ssn|token|pin\b|otp|one-time/i.test(hint);
}

// Runs inside the page: types at the caret, a letter at a time, as if at the keyboard (a
// character has dropped in to write a line). Resolves with how many letters went in. With
// `text` empty and `take` set, it takes that many letters back instead.
async function typeAtCaret(text, pace, take) {
  const secret = /pass|secret|card|cvv|cvc|ssn|token|pin\b|otp|one-time/i;
  const isPlain = (b) => b && (b.tagName === "TEXTAREA" || (b.tagName === "INPUT" && ["text", "search", ""].includes((b.type || "").toLowerCase())));
  let box = document.activeElement;
  while (box && box.tagName === "IFRAME" && box.contentDocument) box = box.contentDocument.activeElement;
  if (box && box.isContentEditable) while (box.parentElement && box.parentElement.isContentEditable) box = box.parentElement;
  if (!isPlain(box) && !(box && box.isContentEditable)) {
    // (the keyboard was elsewhere, in the Fox's own box say: the biggest place to write on the
    // page, a blank page's one sheet, at the end of what is in it; never a box for a secret)
    const hint = (b) => [b.type, b.name, b.id, b.getAttribute("autocomplete"), b.getAttribute("aria-label"), b.placeholder].join(" ");
    const area = (b) => { const r = b.getBoundingClientRect(); return r.width * r.height; };
    box = [...document.querySelectorAll("textarea, [contenteditable=''], [contenteditable=true], input")]
      .filter((b) => (isPlain(b) || b.isContentEditable) && !secret.test(hint(b)) && area(b) > 0)
      .sort((a, b) => area(b) - area(a))[0] || null;
    if (!box) return 0;
    box.focus();
    if (isPlain(box)) {
      box.setSelectionRange(box.value.length, box.value.length);
    } else {
      const range = box.ownerDocument.createRange();
      range.selectNodeContents(box);
      range.collapse(false);
      const sel = box.ownerDocument.getSelection();
      sel.removeAllRanges();
      sel.addRange(range);
    }
  }
  const plain = isPlain(box);
  const rich = !plain && box.isContentEditable;
  if (!plain && !rich) return 0;
  const doc = box.ownerDocument;
  if (take) {
    for (let n = 0; n < take; n++) {
      if (plain) {
        const at = box.selectionEnd;
        if (at > 0) box.setRangeText("", at - 1, at, "end");
        box.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "deleteContentBackward" }));
      } else {
        doc.execCommand("delete");
      }
    }
    return take;
  }
  let done = 0;
  for (const letter of text) {
    if (plain) {
      box.setRangeText(letter, box.selectionEnd, box.selectionEnd, "end");
      box.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertText", data: letter }));
    } else if (!doc.execCommand("insertText", false, letter)) {
      break;
    }
    done += 1;
    await new Promise((r) => setTimeout(r, pace * (0.5 + Math.random() * 1.1) + (".,;:!?".includes(letter) ? pace * 4 : 0)));
  }
  return done;
}

// Runs inside the page: changes the text they are writing directly, the way an editor's own
// commands do (so the page's undo takes it back too): each {find, put} puts `put` where `find`
// is ("" for find: at the end). The box is the one with the caret, else the biggest one on the
// page; never one for a secret. Resolves {done, back} where `back` undoes it, newest first, or
// {done: -1} for a box for a secret.
async function editInPage(edits, gap, pace, name, colour) {
  // Two-player, in any page (Act II): the Fox's words typed in at a person's pace, at a caret of its own (an
  // orange bar with its name on a flag), while theirs stays where they left it: they can go on writing
  // elsewhere in the same box, or anywhere in the page, and neither caret moves the other. (Write does the
  // same in its own window: desktop/write.py.) Inside editInPage: only the function injected comes along.
  async function writeBeside(box, doc, plain, rangeOf, edits, pace, name, colour) {
    const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
    const view = doc.defaultView;
    const flag = doc.createElement("div");
    flag.setAttribute("aria-hidden", "true");
    flag.style.cssText = "position:fixed;z-index:2147483647;pointer-events:none;width:2px;transition:left .08s,top .08s,opacity .6s;" +
      `background:${colour};left:-99px;top:-99px;height:18px`;
    const tag = doc.createElement("div");
    tag.textContent = name;
    tag.style.cssText = `position:absolute;left:0;bottom:100%;margin-bottom:1px;padding:1px 5px;border-radius:4px 4px 4px 0;` +
      `background:${colour};color:#fff;font:600 10px/14px system-ui,sans-serif;white-space:nowrap`;
    flag.appendChild(tag);
    doc.documentElement.appendChild(flag);
    // Where a place in a plain box is on the screen: a hidden twin of the box, its text up to there.
    const caretIn = (pos) => {
      const s = view.getComputedStyle(box);
      const twin = doc.createElement("div");
      for (const p of ["boxSizing", "width", "height", "overflowX", "overflowY", "borderTopWidth", "borderRightWidth", "borderBottomWidth",
        "borderLeftWidth", "paddingTop", "paddingRight", "paddingBottom", "paddingLeft", "fontStyle", "fontVariant", "fontWeight",
        "fontSize", "lineHeight", "fontFamily", "textAlign", "textTransform", "textIndent", "letterSpacing", "wordSpacing", "tabSize"]) twin.style[p] = s[p];
      twin.style.position = "absolute"; twin.style.visibility = "hidden"; twin.style.top = "0"; twin.style.left = "-9999px";
      twin.style.whiteSpace = box.tagName === "INPUT" ? "pre" : "pre-wrap"; twin.style.overflowWrap = "break-word";
      twin.textContent = box.value.slice(0, pos);
      const mark = doc.createElement("span");
      mark.textContent = box.value.slice(pos, pos + 1) || ".";
      twin.appendChild(mark);
      doc.body.appendChild(twin);
      const r = box.getBoundingClientRect();
      const at = { x: r.left + mark.offsetLeft - box.scrollLeft, y: r.top + mark.offsetTop - box.scrollTop,
        h: parseFloat(s.lineHeight) || parseFloat(s.fontSize) * 1.25 };
      twin.remove();
      return at;
    };
    const show = (at) => {
      if (!at) return;
      flag.style.left = `${Math.round(at.x)}px`; flag.style.top = `${Math.round(at.y)}px`; flag.style.height = `${Math.round(at.h)}px`;
    };
    const back = [];
    let done = 0;
    for (const edit of edits) {
      const find = String(edit.find || ""), put = spaced(find, String(edit.put || ""), find ? "" : lastChar());
      const pieces = put.match(/\S+\s*|\s+/g) || [];
      if (plain) {
        let at = find ? nearest(box.value, find, edit.at) : box.value.length;
        if (at < 0) continue;
        const put_in = (text, from, to) => {
          box.setRangeText(text, from, to, "preserve");   // (their selection kept, and moved along if it is after ours)
          box.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertText", data: text }));
        };
        if (find) put_in("", at, at + find.length);
        let written = "";
        for (const piece of pieces) {
          if (written && box.value.slice(at - written.length, at) !== written) {   // (they wrote before it meanwhile: found again)
            const tail = written.slice(-24), again = box.value.indexOf(tail);
            if (again < 0) break;
            at = again + tail.length;
          }
          show(caretIn(at));
          put_in(piece, at, at);
          at += piece.length;
          written += piece;
          show(caretIn(at));
          await sleep(pace * piece.length + (/[.!?]\s*$/.test(piece) ? 260 : /[,;:]\s*$/.test(piece) ? 120 : 0));
        }
      } else {
        const range = rangeOf(find, edit.at);
        if (!range) continue;
        const sel = doc.getSelection();
        // Their selection taken afresh each time ours borrows the page's, and given back straight after: they
        // type between our words, and a range kept from before would not have moved on with what they typed.
        let theirs = null, focused = null;
        const borrow = (r) => {
          theirs = sel.rangeCount ? sel.getRangeAt(0).cloneRange() : null;   // (live: it moves with our text)
          focused = doc.activeElement;
          box.focus({ preventScroll: true });
          sel.removeAllRanges();
          sel.addRange(r);
        };
        const restore = () => {
          sel.removeAllRanges();
          if (theirs) sel.addRange(theirs);
          if (focused && focused !== doc.activeElement && focused.focus) focused.focus({ preventScroll: true });
        };
        borrow(range);
        if (find) doc.execCommand("delete");
        let ours = sel.rangeCount ? sel.getRangeAt(0).cloneRange() : null;
        restore();
        for (const piece of pieces) {
          if (!ours) break;
          borrow(ours);
          const lines = piece.split("\n");
          lines.forEach((line, i) => {
            if (i) doc.execCommand("insertParagraph");
            if (line) doc.execCommand("insertText", false, line);
          });
          ours = sel.getRangeAt(0).cloneRange();
          restore();
          const r = ours.getClientRects()[0] || ours.getBoundingClientRect();
          if (r) show({ x: r.left, y: r.top, h: r.height || 18 });
          await sleep(pace * piece.length + (/[.!?]\s*$/.test(piece) ? 260 : /[,;:]\s*$/.test(piece) ? 120 : 0));
        }
      }
      back.unshift({ find: put, put: find, end: !find });
      done += 1;
    }
    await sleep(900);
    flag.style.opacity = "0";
    setTimeout(() => flag.remove(), 700);
    return { done, back };
  }
  const secret = /pass|secret|card|cvv|cvc|ssn|token|pin\b|otp|one-time/i;
  const kindOf = (b) => (b.getAttribute("type") || "").toLowerCase();
  const writable = (b) => b && (b.tagName === "TEXTAREA" || b.isContentEditable ||
    (b.tagName === "INPUT" && ["text", "search", ""].includes(kindOf(b))));
  let box = document.activeElement;
  while (box && box.tagName === "IFRAME" && box.contentDocument) box = box.contentDocument.activeElement;
  if (box && box.isContentEditable) while (box.parentElement && box.parentElement.isContentEditable) box = box.parentElement;
  if (!writable(box)) {
    const all = [...document.querySelectorAll("textarea, [contenteditable=''], [contenteditable='true'], [role=textbox]")].filter(writable);
    box = all.sort((a, b) => (b.value ?? b.innerText ?? "").length - (a.value ?? a.innerText ?? "").length)[0];
  }
  if (!box) return { done: 0, why: "nothing to write in" };
  const hint = [kindOf(box), box.name, box.id, box.getAttribute("autocomplete"), box.getAttribute("aria-label"), box.placeholder].join(" ");
  if (kindOf(box) === "password" || secret.test(hint)) return { done: -1 };
  const doc = box.ownerDocument;
  const plain = box.tagName === "TEXTAREA" || box.tagName === "INPUT";
  // In rich text, where the words are: a range over the text nodes that hold them.
  // Where `find` is in `text`: the one nearest `near` (where an undo's words were left), else the first.
  const nearest = (text, find, near) => {
    let best = text.indexOf(find);
    if (best < 0 || typeof near !== "number") return best;
    for (let i = text.indexOf(find, best + 1); i >= 0; i = text.indexOf(find, i + 1)) {
      if (Math.abs(i - near) < Math.abs(best - near)) best = i;
    }
    return best;
  };
  // Words of its own put in straight after theirs ("…about." + "The heron…"): the space between them a person
  // would type. Nothing before punctuation, or where there is a space already.
  const spaced = (find, put, prev) => (find || !put || !prev || /\s/.test(prev) || /^[\s.,;:!?)\]}'"…]/.test(put)) ? put : " " + put;
  const lastChar = () => plain ? box.value.slice(-1) : (box.textContent || "").slice(-1);
  const rangeOf = (find, near) => {
    const range = doc.createRange();
    rangeOf.at = undefined;
    if (!find) { range.selectNodeContents(box); range.collapse(false); return range; }
    const walker = doc.createTreeWalker(box, NodeFilter.SHOW_TEXT);
    const nodes = [];
    let text = "";
    for (let n = walker.nextNode(); n; n = walker.nextNode()) { nodes.push([n, text.length]); text += n.textContent; }
    const at = nearest(text, find, near);
    if (at < 0) return null;
    rangeOf.at = at;
    const place = (offset) => {
      for (let i = nodes.length - 1; i >= 0; i--) if (nodes[i][1] <= offset) return [nodes[i][0], Math.min(offset - nodes[i][1], nodes[i][0].length)];
      return null;
    };
    const [sn, so] = place(at), [en, eo] = place(at + find.length);
    range.setStart(sn, so);
    range.setEnd(en, eo);
    return range;
  };
  const back = [];
  let done = 0;
  if (pace > 0) return await writeBeside(box, doc, plain, rangeOf, edits, pace, name || "Fox", colour || "#e8772a");
  box.focus();
  for (const edit of edits) {
    const find = String(edit.find || ""), put = spaced(find, String(edit.put || ""), find ? "" : lastChar());
    let from;
    if (plain) {
      const at = find ? nearest(box.value, find, edit.at) : box.value.length;
      if (at < 0) continue;
      from = at;
      box.setSelectionRange(at, at + find.length);
      if (!doc.execCommand("insertText", false, put)) {
        box.setRangeText(put, at, at + find.length, "end");
        box.dispatchEvent(new InputEvent("input", { bubbles: true, inputType: "insertText", data: put }));
      }
    } else {
      const range = rangeOf(find, edit.at);
      if (!range) continue;
      from = rangeOf.at;
      const sel = doc.getSelection();
      sel.removeAllRanges();
      sel.addRange(range);
      const lines = put.split("\n");
      if (!put) doc.execCommand("delete");
      lines.forEach((line, i) => {
        if (i) doc.execCommand("insertParagraph");
        if (line) doc.execCommand("insertText", false, line);
      });
    }
    back.unshift(typeof from === "number" ? { find: put, put: find, end: !find, at: from } : { find: put, put: find, end: !find });
    done += 1;
    if (gap) await new Promise((r) => setTimeout(r, gap));
  }
  return { done, back };
}

async function typeInTab(tabId, text, pace, take) {
  try {
    const [{ result }] = await chrome.scripting.executeScript({ target: { tabId }, func: typeAtCaret, args: [text || "", pace || 45, take || 0] });
    pages[tabId] = { wrote: String(result || 0) };
  } catch (e) {
    pages[tabId] = { wrote: "0" };
  }
}

async function readTab(tabId) {
  try {
    const [{ result }] = await chrome.scripting.executeScript({ target: { tabId }, func: readPage });
    pages[tabId] = result;
  } catch (e) {
    pages[tabId] = { error: String(e) }; // browser pages and the like cannot be read
  }
}

// A character's hands inside a page: real presses and keys, delivered by the browser to the
// page alone, so the person's own pointer and keyboard are never touched. (The browser shows
// that it is being driven while this is going on.)
const KEYS = { Enter: [13, "\r"], Tab: [9, ""], Escape: [27, ""], Backspace: [8, ""], Delete: [46, ""], ArrowDown: [40, ""],
  ArrowUp: [38, ""], ArrowLeft: [37, ""], ArrowRight: [39, ""], Home: [36, ""], End: [35, ""], PageDown: [34, ""], PageUp: [33, ""], " ": [32, " "] };
const driving = new Set();

async function inputTab(tabId, actions) {
  const target = { tabId };
  if (!driving.has(tabId)) {
    try {
      await chrome.debugger.attach(target, "1.3");
    } catch (e) {
      if (!String(e).includes("already attached") && !String(e).includes("Another debugger")) throw e;
    }
    driving.add(tabId);
  }
  const send = (method, params) => chrome.debugger.sendCommand(target, method, params);
  let done = 0;
  for (const a of actions) {
    if (a.type === "click" || a.type === "move") {
      await send("Input.dispatchMouseEvent", { type: "mouseMoved", x: a.x, y: a.y, button: "none" });
      if (a.type === "click") {
        await send("Input.dispatchMouseEvent", { type: "mousePressed", x: a.x, y: a.y, button: "left", clickCount: 1 });
        await send("Input.dispatchMouseEvent", { type: "mouseReleased", x: a.x, y: a.y, button: "left", clickCount: 1 });
      }
    } else if (a.type === "scroll") {
      await send("Input.dispatchMouseEvent", { type: "mouseWheel", x: a.x, y: a.y, deltaX: 0, deltaY: a.dy || 400 });
    } else if (a.type === "text") {
      const [{ result: secret }] = await chrome.scripting.executeScript({ target: { tabId, allFrames: false }, func: focusIsSecret });
      if (secret) return -1; // never into a password box
      for (const letter of a.text) {
        await send("Input.insertText", { text: letter });
        if (a.pace) await new Promise((r) => setTimeout(r, a.pace * (0.5 + Math.random())));
      }
    } else if (a.type === "key") {
      const [code, text] = KEYS[a.key] || [a.key.toUpperCase().charCodeAt(0), a.mods ? "" : a.key];
      const base = { key: a.key, windowsVirtualKeyCode: code, modifiers: a.mods || 0 };
      await send("Input.dispatchKeyEvent", { type: text ? "keyDown" : "rawKeyDown", text: text || undefined, ...base });
      await send("Input.dispatchKeyEvent", { type: "keyUp", ...base });
    }
    done += 1;
    await new Promise((r) => setTimeout(r, 40));
  }
  return done;
}

// The room's mood (chard/mood.py): after long enough in feeds today, each turn of the wheel moves
// the page less far, up to a little under half as far. Never stuck: the keys, the scrollbar and
// links all work as ever, and ctrl+wheel (zoom) and sideways scrolling are left alone. Runs in
// the page (the extension's own world there); weight 0 makes it light again.
function heavyScroll(weight) {
  window.__characterosHeavy = Math.max(0, Math.min(1, weight));
  if (window.__characterosHeavyOn) return window.__characterosHeavy;
  window.__characterosHeavyOn = true;
  const scroller = (el) => {
    for (let n = el; n && n !== document.body && n !== document.documentElement; n = n.parentElement) {
      if (/(auto|scroll)/.test(getComputedStyle(n).overflowY) && n.scrollHeight > n.clientHeight + 4) return n;
    }
    return document.scrollingElement || document.documentElement;
  };
  addEventListener("wheel", (e) => {
    const heavy = window.__characterosHeavy || 0;
    if (heavy <= 0 || e.ctrlKey || e.defaultPrevented || Math.abs(e.deltaX) > Math.abs(e.deltaY)) return;
    if (e.target.closest?.("canvas, iframe, video, [role=slider], input[type=range]")) return;   // (a map, a player: theirs)
    const unit = e.deltaMode === 1 ? 16 : e.deltaMode === 2 ? innerHeight : 1;
    e.preventDefault();
    scroller(e.target).scrollBy({ top: e.deltaY * unit * (1 - 0.55 * heavy), behavior: "instant" });
  }, { passive: false, capture: true });
  return window.__characterosHeavy;
}

async function releaseTab(tabId) {
  if (driving.delete(tabId)) await chrome.debugger.detach({ tabId }).catch(() => {});
}

chrome.debugger.onDetach.addListener((source) => driving.delete(source.tabId)); // (the person pressed Cancel on the bar)

let answers = {}; // what was asked for by token -> the answer, sent with the next report

async function answer(command) {
  const token = String(command.ask);
  try {
    if (command.input_tab !== undefined) {
      answers[token] = await inputTab(command.input_tab, command.actions || []);
    } else if (command.release_tab !== undefined) {
      await releaseTab(command.release_tab);
      answers[token] = 1;
    } else if (command.find_in_tab !== undefined) {
      await chrome.scripting.executeScript({ target: { tabId: command.find_in_tab }, files: ["words.js"] });
      const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: command.find_in_tab }, func: findOnPage,
        args: [command.words, !!command.mark, command.colour || "", !!command.stay] });
      answers[token] = result;
    } else if (command.edit_tab !== undefined) {
      const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: command.edit_tab }, func: editInPage,
        args: [command.edits || [], command.gap || 0, command.pace || 0, command.name || "", command.colour || ""] });
      answers[token] = result;
    } else if (command.ring_tab !== undefined) {
      await chrome.scripting.executeScript({ target: { tabId: command.ring_tab }, files: ["words.js"] });
      const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: command.ring_tab }, func: ringOnPage,
        args: [command.words || "", command.colour || "#e8772a", command.name || "", command.note || ""] });
      answers[token] = result;
    } else if (command.note_tab !== undefined) {
      await chrome.scripting.executeScript({ target: { tabId: command.note_tab }, files: ["words.js"] });
      const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: command.note_tab }, func: noteOnPage,
        args: [command.words || "", command.note || "", command.colour || "#e8772a", command.name || ""] });
      answers[token] = result;
    } else if (command.pencil_tab !== undefined) {
      await chrome.scripting.executeScript({ target: { tabId: command.pencil_tab }, files: ["words.js"] });
      const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: command.pencil_tab }, func: pencilOnPage,
        args: [command.marks || []] });
      answers[token] = result;
    } else if (command.heavy_tab !== undefined) {
      const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: command.heavy_tab }, func: heavyScroll,
        args: [Number(command.weight) || 0] });
      answers[token] = result;
    } else if (command.forget_url !== undefined) {
      // Tossed into the Fox's fireplace (chard/fireplace.py): out of the browser's history too, every visit, with or without its #part.
      const bare = String(command.forget_url).split("#")[0];
      const visits = await chrome.history.search({ text: bare, startTime: 0, maxResults: 200 });
      let gone = 0;
      for (const item of visits) {
        if (item.url.split("#")[0] === bare) { await chrome.history.deleteUrl({ url: item.url }); gone += 1; }
      }
      await chrome.history.deleteUrl({ url: command.forget_url });
      answers[token] = gone;
    } else if (command.activate_tab !== undefined) {
      await chrome.tabs.update(command.activate_tab, { active: true });   // (in front in its window; the window keeps its place)
      answers[token] = 1;
    } else if (command.navigate_tab !== undefined) {
      await chrome.tabs.update(command.navigate_tab, { url: command.url });
      answers[token] = 1;
    } else if (command.open_url !== undefined) {
      const tab = await chrome.tabs.create({ url: command.open_url, active: command.active !== false });
      answers[token] = tab.id;
    } else if (command.under_in !== undefined) {
      // Where the post or paragraph their pointer rests on is (sense.js keeps it, in this
      // extension's own world of the page): so "this" can be pointed at the moment they say it.
      const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: command.under_in },
        func: () => {
          const el = window.__characterosUnder;
          if (!el || !el.isConnected) return null;
          if (/^\/(messages|inbox|direct|dm|chat|conversations?|notifications\/messages|settings|account|i\/flow|login|signin|checkout|payment|billing|wallet)(\/|$)/i.test(location.pathname)) return null;   // (a private page of the site: as sense.js)
          const r = el.getBoundingClientRect();
          if (r.bottom <= 0 || r.top >= innerHeight || r.width < 8) return null;
          return { box: [r.x, Math.max(0, r.y), r.width, Math.min(r.bottom, innerHeight) - Math.max(0, r.y)], size: [innerWidth, innerHeight],
                   text: String(el.innerText || "").replace(/\s+/g, " ").trim().slice(0, 200) };
        } });
      answers[token] = result;
    } else if (command.scroll_tab !== undefined) {
      // Where the page is scrolled to ([x, y]), and with a `y`, scrolled there first: the desk rewound by the Fox's
      // tail (chard/tape.py) puts each page back where it was.
      const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: command.scroll_tab },
        func: (y) => { if (typeof y === "number") scrollTo({ top: y, behavior: "instant" }); return [scrollX, scrollY]; },
        args: [typeof command.y === "number" ? command.y : null] });
      answers[token] = result;
    } else if (command.history_tab !== undefined) {
      // Back or forward in that tab's own history, to the page at `url` (it comes back as it was, scrolled where it
      // was). The browser skips a page in its history that was reached with no press of theirs; then the tab is
      // sent to `url` itself, and scrolled to `y`.
      const id = command.history_tab;
      const loaded = async () => {   // (answered once the page is there, for what comes next to find it)
        for (let i = 0; i < 50; i++) {
          await new Promise((r) => setTimeout(r, 100));
          const tab = await chrome.tabs.get(id);
          if (tab.status === "complete" && i > 1) return tab;
        }
        return chrome.tabs.get(id);
      };
      const same = (a, b) => !b || a === b || a.split("#")[0] === b.split("#")[0];
      try {
        if (command.way === "forward") await chrome.tabs.goForward(id);
        else await chrome.tabs.goBack(id);
      } catch (e) { /* (nowhere to go in its history) */ }
      let tab = await loaded();
      let how = "history";
      if (!same(tab.url, command.url)) {
        await chrome.tabs.update(id, { url: command.url });
        tab = await loaded();
        how = "address";
        if (typeof command.y === "number") {
          await chrome.scripting.executeScript({ target: { tabId: id }, args: [command.y],
            func: (y) => new Promise((r) => setTimeout(() => { scrollTo({ top: y, behavior: "instant" }); r(); }, 150)) });
        }
      }
      answers[token] = how;
    } else if (command.viewport_of !== undefined) {
      const [{ result }] = await chrome.scripting.executeScript({ target: { tabId: command.viewport_of },
        func: () => [innerWidth, innerHeight, devicePixelRatio, outerWidth, outerHeight] });
      answers[token] = result;
    }
  } catch (e) {
    answers[token] = { error: String(e).slice(0, 200) };
  }
}

async function tick() {
  const tabs = await chrome.tabs.query({}); // an extension API call also keeps this worker alive
  const sending = pages;
  const answering = answers;
  const sense = sensed;
  const traffic = Object.assign({}, fetched);
  pages = {};
  answers = {};
  sensed = [];
  for (const id of Object.keys(fetched)) delete fetched[id];
  const response = await fetch(ENDPOINT, {
    method: "POST",
    headers: { "Content-Type": "application/json", "X-CharacterOS": "1" },
    body: JSON.stringify({
      tabs: tabs.map((t) => ({ id: t.id, url: t.url || "", title: t.title || "", active: t.active })),
      pages: sending,
      answers: answering,
      sense,
      traffic,
    }),
  });
  const { commands } = await response.json();
  for (const command of commands) {
    if (command.margin_on !== undefined) {   // (their own pencil in a page's margin: sense.js offers it only where it is kept)
      chrome.storage.local.set({ pencil: !!command.margin_on });
    } else if (Number.isInteger(command.close_tab)) {
      chrome.tabs.remove(command.close_tab).catch(() => {});
    } else if (Number.isInteger(command.focus_tab)) {
      // Bring a tab to the front: its window too, if it is in another one.
      chrome.tabs.update(command.focus_tab, { active: true })
        .then((tab) => chrome.windows.update(tab.windowId, { focused: true }))
        .catch(() => {});
    } else if (Number.isInteger(command.type_tab)) {
      await typeInTab(command.type_tab, command.text, command.pace, command.take);
    } else if (Number.isInteger(command.read_tab)) {
      await readTab(command.read_tab);
    } else if (command.ask !== undefined) {
      await answer(command);
    }
  }
  return commands.some((c) => Number.isInteger(c.read_tab) || Number.isInteger(c.type_tab) || c.ask !== undefined);
}

async function loop() {
  if (running) return;
  running = true;
  for (;;) {
    let hurry = false;
    try {
      hurry = await tick();
    } catch (e) {
      // The daemon is not running; keep trying quietly.
    }
    // A character is waiting on a page we just read: report straight away. Otherwise twice a
    // second while the pages have things to tell, once a second when they are quiet, and at
    // once when something matters (sense.js says which).
    await new Promise((resolve) => {
      const timer = setTimeout(resolve, hurry ? 50 : sensed.length ? 500 : 1000);
      wake = () => { clearTimeout(timer); wake = null; resolve(); };
    });
    wake = null;
  }
}

// One request kept waiting at the daemon, answered the moment a character has a command for the
// browser (to read a page, point in it, press or type): then it reports at once, for it, rather
// than at the next report, a second away. (chard/browser.py, /browser/wait)
let listening = false;
async function listen() {
  if (listening) return;
  listening = true;
  for (;;) {
    const began = Date.now();
    let ready = false;
    try {
      const response = await fetch(ENDPOINT + "/wait", {
        method: "POST", headers: { "Content-Type": "application/json", "X-CharacterOS": "1" }, body: "{}",
      });
      ready = response.ok && (await response.json()).ready === true;
    } catch (e) {
      // The daemon is not running, or is older than this: the reports go on as before.
    }
    if (ready && wake) wake();
    // (never round and round: a daemon that answers at once, without a command, is asked again later)
    const gap = ready ? 100 : Date.now() - began < 1000 ? 5000 : 0;
    if (gap) await new Promise((r) => setTimeout(r, gap));
  }
}

// A page the browser was started with (desktop/open-site.sh) is now and then never opened: with
// an extension loaded from the command line, Chromium leaves the first tab with its address
// pending and nothing asked for, a blank "Untitled" for good. Asked once more, it opens.
const nudged = new Set();
function unstick() {
  chrome.tabs.query({}).then((tabs) => {
    for (const t of tabs) {
      // (a web address only: never a mail link or another program's, which would ask again)
      if (t.url || !/^https?:/.test(t.pendingUrl || "") || t.status !== "complete" || nudged.has(t.id)) continue;
      nudged.add(t.id);
      chrome.tabs.update(t.id, { url: t.pendingUrl }).catch(() => {});
    }
  }).catch(() => {});
}
for (const ms of [800, 2500, 6000]) setTimeout(unstick, ms);

chrome.runtime.onStartup.addListener(() => { loop(); listen(); });
chrome.runtime.onInstalled.addListener(() => { loop(); listen(); });
chrome.alarms.create("wake", { periodInMinutes: 0.5 });
chrome.alarms.onAlarm.addListener(() => { loop(); listen(); });
loop();
listen();
