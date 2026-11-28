// What is on the screen in this page and what they do with it, as it happens, for the
// characters on this machine: which posts, paragraphs and videos are in view and for how long,
// how fast they scroll, a video watched again and again, what they select, copy and press, what
// they type (never into a box for a secret), and the words the page itself fetched (from tap.js).
// It goes to background.js and from there to 127.0.0.1 only; nothing leaves the computer from
// here. It is so a character can follow along from the words themselves, without a picture of
// the screen.
(() => {
  if (window.__characterosSense) return;
  window.__characterosSense = true;

  const SECRET = /pass|secret|card|cvv|cvc|ssn|token|pin\b|otp|one-time|security.?code/i;
  const PRIVATE = /(^|\.)(mail|webmail|outlook|accounts|login|signin|auth|id|pay|messages)\.|bank|paypal|stripe\.com|wise\.com|wallet|1password|bitwarden|lastpass|proton\.me|whatsapp|messenger\.com|signal\.|telegram|slack\.com|discord(app)?\.com|teams\.(microsoft|live)|chat\.google|web\.skype|zoom\.us|element\.io|health|patient|clinic|medical|mygov|tax/i;
  if (PRIVATE.test(location.hostname)) return;   // (their mail, their bank, their messages: not watched at all)
  // In a frame inside a page (an embedded video, a post, a comments box) only what is played,
  // picked out and fetched there is told, as part of the page it is in; the page says the rest.
  const framed = window !== window.top;
  if (framed && innerWidth * innerHeight < 200 * 120) return;   // (a hidden or tiny frame: a tracker, not something to read)

  // A private page on a public site: their messages, their inbox, their account and its settings.
  // Checked each time, because a site can go there without loading a new page.
  const PRIVATE_PAGE = /^\/(messages|inbox|direct|dm|chat|conversations?|notifications\/messages|settings|account|i\/flow|login|signin|checkout|payment|billing|wallet)(\/|$)/i;
  const clean = (s, n) => String(s || "").replace(/\s+/g, " ").trim().slice(0, n);
  const send = (kind, data, urgent) => {
    if (PRIVATE_PAGE.test(location.pathname) && kind !== "nav") return;
    try {
      chrome.runtime.sendMessage({ sense: Object.assign({ kind, t: Date.now(), url: location.href, title: document.title }, data), urgent: !!urgent });
    } catch (e) {
      // The extension was reloaded under this page: nothing to say to any more.
    }
  };

  // ---- what is in view --------------------------------------------------------------------
  // A feed's posts first (a tweet, a Reddit post, a video's tile), then the blocks of a page's
  // writing that are not inside one of those.
  const POSTS = "article, [role=article], [data-testid=tweet], shreddit-post, ytd-rich-item-renderer, ytd-video-renderer, ytd-comment-thread-renderer, [data-testid=post-container], " +
    // (comments, each its own: Hacker News's rows, old Reddit's, and those a page marks as comments)
    "tr.comtr, .thing.comment > .entry, shreddit-comment > [slot=comment], [itemprop=comment], [itemtype$='/Comment']";
  const BLOCKS = "h1, h2, h3, h4, p, li, blockquote, pre, figure, td, video, img[alt]";
  const LEAFY = "p, li, td, h1, h2, h3, h4, blockquote, pre, table";
  const CHROME = "nav, [role=navigation], header, footer, aside, [role=complementary], [role=banner], [role=contentinfo], [aria-hidden=true], " +
    // (a site's own appeals and notices over its pages, cookie questions, and advertisements: not what they came to read)
    "#siteNotice, #centralNotice, .cn-fundraising, .frb, [id*=cookie i], [class*=cookie-banner i], [class*=consent i], " +
    "#onetrust-banner-sdk, #CybotCookiebotDialog, .adsbygoogle, [id^=google_ads], [data-ad-slot], [aria-label=Advertisement i], " +
    "[data-testid=placementTracking]";
  const ids = new WeakMap();
  let made = 0;
  const idOf = (el) => {
    if (!ids.has(el)) ids.set(el, `${el.tagName.toLowerCase()}-${++made}`);
    return ids.get(el);
  };
  const share = (r) => {   // how much of the screen it fills, and how much of it is on the screen
    const top = Math.max(0, r.top), bottom = Math.min(innerHeight, r.bottom);
    const seen = Math.max(0, bottom - top);
    return { ofScreen: seen / innerHeight, ofIt: r.height ? seen / r.height : 0 };
  };
  // What the pictures in a post show, where the site says (an Instagram photo's "May be an image
  // of a bird and water", a description its poster wrote): not avatars, emoji or a bare "Image".
  // A picture the site does not describe (X calls every photo just "Image") is still there, and
  // said to be, so the Fox knows there is something in the post that it has to look at to see.
  const DULL = /^(image|photo|picture|avatar|profile|emoji|gif|video)\b.{0,12}$/i;
  const BARE = (n) => n === 1 ? " [a picture the page doesn't describe]" : ` [${n} pictures the page doesn't describe]`;
  const pictured = (el) => {
    const said = [];
    let bare = 0;
    try {
      for (const img of el.querySelectorAll("img")) {
        const r = img.getBoundingClientRect();
        if (r.width < 100 || r.height < 60) continue;   // (avatars, emoji, icons)
        const alt = clean(img.alt || "", 200);
        if (alt.length < 12 || DULL.test(alt)) {
          bare++;
          continue;
        }
        if (said.length >= 3 || said.includes(alt) || (el.innerText || "").includes(alt)) continue;
        said.push(alt);
      }
    } catch (e) {
      return "";
    }
    return (said.length ? " [picture: " + said.join(" | ") + "]" : "") + (bare ? BARE(Math.min(bare, 9)) : "");
  };
  const textOf = (el) => {
    if (el.tagName === "VIDEO") return clean(el.closest(POSTS)?.innerText || el.getAttribute("aria-label") || document.title, 300);
    if (el.tagName === "IMG") {   // (a picture on its own: X's photo viewer, a page's big picture)
      const alt = clean(el.alt, 300), r = el.getBoundingClientRect();
      return alt.length < 12 || DULL.test(alt) ? (r.width >= 200 && r.height >= 120 ? BARE(1).trim() : alt) : alt;
    }
    return clean(el.innerText + pictured(el), 1200);
  };
  // A post's own address, where it has one (a tweet's time links to it; a Reddit post's comments do):
  // so that what held them can be opened again at the post itself, not at the feed it was in.
  const ownLink = (el) => {
    const a = el.querySelector?.("a[href] time")?.closest("a") ||
              el.querySelector?.("a[href*='/status/'], a[href*='/comments/'], a[href*='/posts/'], a[href*='/p/'], a[href*='/watch?v=']");
    return a ? whereTo(a) : "";
  };
  // The link out of a post to somewhere else (an article it shares), as "host/path": read ahead if the post holds them (chard/ahead.py).
  const outLink = (el) => {
    for (const a of el.querySelectorAll?.("a[href]") || []) {
      try {
        const u = new URL(a.href, location.href);
        const home = location.host.replace(/^www\./, "");
        // (a short link whose words name the site itself, "x.com/someone...", goes back to it: not an article)
        const shown = (a.innerText || "").trim().replace(/^https?:\/\//, "").replace(/^www\./, "");
        if (/^https?:$/.test(u.protocol) && u.host !== location.host && !u.host.endsWith("." + home) &&
            !shown.startsWith(home + "/") && !(home === "x.com" && shown.startsWith("twitter.com/"))) {
          return (u.host + u.pathname).slice(0, 200);
        }
      } catch (e) { /* not an address */ }
    }
    return "";
  };
  function inView() {
    const items = [];
    const taken = [];
    const consider = (el, kind) => {
      if (items.length >= 14) return;
      const r = el.getBoundingClientRect();
      if (r.bottom <= 0 || r.top >= innerHeight || r.width < 40) return;
      const s = share(r);
      if (s.ofIt < 0.4 && s.ofScreen < 0.35) return;
      const text = textOf(el);
      if (text.length < (kind === "post" ? 8 : 25) && el.tagName !== "VIDEO") return;
      items.push({ id: idOf(el), kind, tag: el.tagName.toLowerCase(), text, screen: +s.ofScreen.toFixed(2), whole: s.ofIt >= 0.95, top: +(Math.max(0, r.top) / innerHeight).toFixed(2),
                   media: !!(el.tagName === "VIDEO" || el.querySelector?.("video")), ...(kind === "post" && ownLink(el) ? { link: ownLink(el) } : {}),
                   ...(kind === "post" && outLink(el) ? { out: outLink(el) } : {}) });
      taken.push(el);
    };
    let looked = 0;
    // (the page's one <article>, of paragraphs, is the page itself, not a post in a feed: its paragraphs)
    const lone = document.querySelectorAll("article").length === 1 ? document.querySelector("article") : null;
    for (const el of document.querySelectorAll(POSTS)) {
      if (++looked > 400) break;
      if (el === lone && el.querySelectorAll("p").length >= 2) continue;
      if (taken.some((t) => t.contains(el))) continue;   // (a quoted post inside a post is part of it)
      // (a whole article is not one post: much taller than the screen, what is in view of it is
      // its paragraphs, not its first lines, however far down they are)
      if (el.getBoundingClientRect().height > innerHeight * 1.5) continue;
      consider(el, "post");
    }
    for (const el of document.querySelectorAll(BLOCKS)) {
      if (++looked > 2500 || items.length >= 14) break;
      if (taken.some((t) => t.contains(el) || el.contains(t))) continue;
      if (el.closest(CHROME)) continue;   // (the site's menus and contents lists, not what they are reading)
      if (/^(TD|LI|FIGURE)$/.test(el.tagName) && el.querySelector(LEAFY)) continue;   // (a cell holding a whole table: its cells instead)
      consider(el, "block");
    }
    items.sort((a, b) => a.top - b.top);
    return items;
  }

  // What their pointer rests on: the post or the paragraph, which is very often what "this" means.
  // Rests, not passes: on the way from what they were reading down to the Fox, the pointer crosses
  // other posts, and "this" is still the one it stayed on.
  const REST_MS = 700;
  let under = null, underAt = 0, passing = null, restTimer = null, link = null, passingLink = null, linkTimer = null;
  document.addEventListener("mouseover", (e) => {
    if (PRIVATE_PAGE.test(location.pathname)) {   // (a message, an inbox: nothing of it is kept, even here)
      under = window.__characterosUnder = link = null;
      return;
    }
    // (a link it rests on, too: where it goes, for "is this worth reading?")
    const a = e.target.closest?.("a[href]");
    if (a !== passingLink) {
      passingLink = a;
      clearTimeout(linkTimer);
      if (a) linkTimer = setTimeout(() => { if (passingLink === a) link = a; }, REST_MS);
    }
    const el = e.target.closest?.(POSTS) || e.target.closest?.(BLOCKS);
    if (!el || el === passing || inSecret(el)) return;
    passing = el;
    clearTimeout(restTimer);
    restTimer = setTimeout(() => {
      if (passing === el && el !== under) {
        under = window.__characterosUnder = el;
        underAt = Date.now() - REST_MS;
        if (link && !el.contains(link)) link = null;   // (a link it rested on in another post: not this one's)
      }
    }, REST_MS);
  }, { passive: true, capture: true });
  // Where a link goes, without what follows "?" or "#" (what a site tracks a click by is not its address).
  const whereTo = (a) => {
    try { const u = new URL(a.href, location.href); return /^https?:$/.test(u.protocol) ? (u.host + u.pathname).slice(0, 200) : ""; } catch (e) { return ""; }
  };
  document.addEventListener("mouseout", (e) => {
    if (!e.relatedTarget) { clearTimeout(restTimer); passing = null; }   // (out of the page: what it rested on stays)
  }, { passive: true, capture: true });
  const pointed = () => {
    if (!under || !under.isConnected) return null;
    const r = under.getBoundingClientRect();
    if (r.bottom <= 0 || r.top >= innerHeight) return null;
    const out = { id: idOf(under), text: textOf(under), since: Math.round((Date.now() - underAt) / 1000) };
    if (link && link.isConnected && under.contains(link) && whereTo(link)) {   // (as the post it is in, it stays on the way to the Fox)
      out.link = { text: clean(link.innerText || link.getAttribute("aria-label") || "", 160), to: whereTo(link) };
    }
    return out;
  };

  let moved = 0, lastY = scrollY, lastView = 0, settle = null;
  // When they last did anything here (moved the pointer, scrolled, typed): a screen left
  // untouched for minutes is not being read, whoever is at the computer (chard/sense.py).
  let lastInput = Date.now();
  for (const kind of ["pointermove", "pointerdown", "wheel", "scroll", "keydown", "touchstart"]) {
    addEventListener(kind, () => { lastInput = Date.now(); }, { capture: true, passive: true });
  }
  function view(why) {
    if (document.hidden) return;
    const now = Date.now();
    send("view", { why, items: inView(), y: Math.round(scrollY), height: document.documentElement.scrollHeight, screen: innerHeight,
                   moved: Math.round(moved), dt: lastView ? now - lastView : 0, focused: document.hasFocus(), pointer: pointed(),
                   idle: Math.round((now - lastInput) / 1000) });
    moved = 0;
    lastView = now;
  }
  if (!framed) addEventListener("scroll", () => {
    moved += Math.abs(scrollY - lastY);
    lastY = scrollY;
    clearTimeout(settle);
    settle = setTimeout(() => view("settled"), 350);   // where they stopped is what they are looking at
  }, { passive: true, capture: true });
  // (while it is on the screen, not only while it says it has the keyboard: some browsers never say
  // so, Chromium under sway among them, and the daemon knows from the compositor which window has it)
  if (!framed) setInterval(() => { if (!document.hidden) view("still"); }, 4000);

  // ---- the page's own words, now and as they change ---------------------------------------
  let sentText = "", sentAt = 0;
  function page(why) {
    const main = document.querySelector("article, main, [role=main]") || document.body;
    const text = clean(main?.innerText, 20000);
    if (why === "changed" && (Date.now() - sentAt < 15000 || Math.abs(text.length - sentText.length) < sentText.length * 0.1 + 200)) return;
    sentText = text;
    sentAt = Date.now();
    send("page", { why, text, lang: document.documentElement.lang || "", description: clean(document.querySelector('meta[name="description"]')?.content, 300) });
  }
  let changes = 0;
  if (!framed) {
    new MutationObserver((list) => { changes += list.length; }).observe(document.documentElement, { childList: true, subtree: true, characterData: true });
    setInterval(() => { if (changes > 30 && !document.hidden) { changes = 0; page("changed"); } }, 5000);
  }
  let where = location.href;
  if (!framed) setInterval(() => {   // (a page that changes its address without loading a new one: a feed, a web app)
    if (location.href !== where) {
      where = location.href;
      sentText = "";
      send("nav", {}, true);
      setTimeout(() => { page("loaded"); view("loaded"); }, 900);
    }
  }, 700);

  // ---- videos and sound ------------------------------------------------------------------
  const watched = new WeakMap();
  let clips = 0;
  const mediaOf = (el) => {
    // (one player can be reused for clip after clip, as YouTube's is: a new source is a new clip)
    const src = el.currentSrc || el.src || "";
    const m = watched.get(el);
    if (!m || m.src !== src) watched.set(el, { id: `${idOf(el)}-${++clips}`, src, last: 0, loops: 0, seekFrom: null, wasMuted: el.muted || el.volume === 0 });
    return watched.get(el);
  };
  // What the page tells the computer's own media controls is playing (a song, its artist, a
  // podcast's episode, a video's title): the name of the thing itself, when a page gives one.
  const named = () => {
    try {
      const m = navigator.mediaSession && navigator.mediaSession.metadata;
      if (!m || !m.title) return "";
      return [m.title, m.artist, m.album].filter(Boolean).join(" \u2014 ").slice(0, 200);
    } catch (e) {
      return "";
    }
  };
  // (an advertisement playing in the player, as YouTube's marks it: not what they chose to watch)
  const anAd = (el) => !!(el.closest?.(".ad-showing, .ad-interrupting") || document.querySelector(".html5-video-player.ad-showing"));
  const about = (el) => {
    const ad = anAd(el);
    return { media: mediaOf(el).id, of: el.tagName.toLowerCase(), duration: Number.isFinite(el.duration) ? Math.round(el.duration) : 0,
             at: Math.round(el.currentTime || 0), muted: !!el.muted, what: textOf(el.tagName === "VIDEO" ? el : (el.closest(POSTS) || el)),
             named: ad ? "" : named(), ad };
  };
  const on = (type, fn) => document.addEventListener(type, (e) => { if (e.target instanceof HTMLMediaElement) fn(e.target); }, true);
  on("play", (el) => send("media", Object.assign({ action: "play" }, about(el))));
  on("pause", (el) => { if (!el.ended) send("media", Object.assign({ action: "pause" }, about(el))); });
  on("ended", (el) => send("media", Object.assign({ action: "ended" }, about(el))));
  on("seeking", (el) => { mediaOf(el).seekFrom = mediaOf(el).last; });
  on("seeked", (el) => {
    const m = mediaOf(el);
    const from = m.seekFrom;
    // A clip set to loop goes round by seeking back to the start itself: that is round again
    // by itself, not taken back by them.
    if (from !== null && el.loop && el.duration && from > el.duration * 0.6 && el.currentTime < 0.8) {
      m.loops += 1;
      send("media", Object.assign({ action: "loop", loops: m.loops }, about(el)), true);
    } else if (from !== null && el.currentTime < from - Math.min(2, (el.duration || 10) * 0.3)) {
      send("media", Object.assign({ action: "back", from: Math.round(from) }, about(el)), true);
    }
    m.seekFrom = null;
    m.last = el.currentTime;
  });
  on("timeupdate", (el) => {
    const m = mediaOf(el);
    // Round again by itself (a looping clip): back near the start without anyone seeking.
    if (!el.seeking && m.seekFrom === null && m.last > 1.5 && el.currentTime < 0.8 && el.duration && m.last > el.duration * 0.6) {
      m.loops += 1;
      send("media", Object.assign({ action: "loop", loops: m.loops }, about(el)), true);
    }
    m.last = el.currentTime;
  });
  // Signs it took them: the sound turned on for a clip that began muted (a feed's autoplay), the
  // clip made to fill the screen, or played faster or slower.
  on("volumechange", (el) => {
    const m = mediaOf(el);
    if (m.wasMuted && !el.muted && el.volume > 0) send("media", Object.assign({ action: "unmuted" }, about(el)), true);
    m.wasMuted = el.muted || el.volume === 0;
  });
  on("ratechange", (el) => send("media", Object.assign({ action: "rate", rate: el.playbackRate }, about(el))));
  document.addEventListener("fullscreenchange", () => {
    const full = document.fullscreenElement;
    const el = full && (full.tagName === "VIDEO" ? full : full.querySelector?.("video"));
    if (el) send("media", Object.assign({ action: "fullscreen" }, about(el)), true);
  }, true);
  setInterval(() => {   // still playing: how far along
    for (const el of document.querySelectorAll("video, audio")) {
      if (!el.paused && !el.ended && el.readyState > 2) send("media", Object.assign({ action: "playing" }, about(el)));
    }
  }, 10000);

  // ---- what they pick out, press and write ------------------------------------------------
  const inSecret = (el) => {
    const box = el && (el.closest ? el.closest("input, textarea, [contenteditable]") : null);
    if (!box) return false;
    const hint = [box.type, box.name, box.id, box.getAttribute("autocomplete"), box.getAttribute("aria-label"), box.placeholder].join(" ");
    return (box.type || "").toLowerCase() === "password" || SECRET.test(hint);
  };
  let picked = null;
  document.addEventListener("selectionchange", () => {
    clearTimeout(picked);
    picked = setTimeout(() => {
      const sel = getSelection();
      const text = clean(String(sel), 1500);
      let top = null;   // (where it is on their screen, so the Fox's eyes can go there)
      try { if (sel.rangeCount) top = +(Math.max(0, sel.getRangeAt(0).getBoundingClientRect().top) / innerHeight).toFixed(2); } catch (e) {}
      if (text.length >= 3 && !inSecret(sel.anchorNode?.parentElement)) send("select", { text, top }, true);   // (at once: the Fox is seen to have it)
    }, 450);   // (settled: a pause that long mid-drag is rare, and a run of them is shown once)
  });
  document.addEventListener("copy", (e) => {
    if (inSecret(e.target)) return;
    send("copy", { text: clean(String(getSelection()), 1500) }, true);
  }, true);
  if (!framed) document.addEventListener("click", (e) => {
    const el = e.target.closest?.("a, button, [role=button], [role=tab], [role=menuitem], summary, label");
    if (!el || inSecret(el)) return;
    send("click", { text: clean(el.innerText || el.getAttribute("aria-label") || el.title, 160), href: (el.href || "").slice(0, 300) });
  }, true);
  const writing = new Map();
  if (!framed) document.addEventListener("input", (e) => {
    const box = e.target;
    if (!box || inSecret(box) || !(box.tagName === "TEXTAREA" || box.tagName === "INPUT" || box.isContentEditable)) return;
    if (box.tagName === "INPUT" && !["text", "search", ""].includes((box.type || "").toLowerCase())) return;
    writing.set(box, (writing.get(box) || 0) + 1);
  }, true);
  setInterval(() => {
    for (const [box, keys] of writing) {
      const words = box.value !== undefined ? box.value : box.innerText;
      send("typing", { keys, field: clean(box.getAttribute("aria-label") || box.placeholder || box.name || box.tagName, 60), text: String(words || "").slice(-1500) });
    }
    writing.clear();
  }, 3000);
  if (!framed) {
    document.addEventListener("visibilitychange", () => {
      if (!document.hidden) lastInput = Date.now();   // (come back to by a key the browser kept: they are here)
      send("focus", { visible: !document.hidden, focused: document.hasFocus() });
      if (!document.hidden) view("shown");   // (switched to: what is on its screen, at once, not at the next look round)
    });
    addEventListener("focus", () => { lastInput = Date.now(); send("focus", { visible: !document.hidden, focused: true }); });
    addEventListener("blur", () => send("focus", { visible: !document.hidden, focused: false }));
  }

  // ---- how they seem: the pointer, presses, scrolling and typing ---------------------------
  // Measured here, judged in chard/unease.py: shaking the pointer, quick presses on one spot or on
  // nothing, a press on something that cannot be pressed, circling one spot, hovering round a control
  // without pressing it, scrolling back and forth, opening section after section, deleting more than
  // typing, sending a form again as it was after it would not take it. Only positions, timings and
  // facts about what is under the pointer (a button, disabled, its name); never what is typed.
  if (!framed) {
    const moves = [], presses = [], scrolls = [], edits = [];
    let lastMove = 0, lastSentUnease = 0, wasCalm = true, sentForm = null;
    const CONTROL = "a[href], button, input, select, textarea, summary, label, [role=button], [role=link], [role=tab], [role=menuitem], " +
                    "[role=checkbox], [role=switch], [onclick], [contenteditable=true]";
    const nameOf = (el) => clean(el?.getAttribute?.("aria-label") || (el?.tagName === "INPUT" ? el.placeholder || el.name : el?.innerText) || el?.title || "", 60);
    addEventListener("pointermove", (e) => {
      const now = performance.now();
      if (now - lastMove < 33) return;   // (thirty times a second is plenty)
      lastMove = now;
      moves.push([now, e.clientX, e.clientY]);
      while (moves.length && now - moves[0][0] > 10000) moves.shift();
    }, { capture: true, passive: true });
    addEventListener("pointerdown", (e) => {
      const el = document.elementFromPoint(e.clientX, e.clientY) || e.target;
      const control = el?.closest?.(CONTROL);
      const off = control && (control.matches(":disabled") || control.closest("[disabled], [aria-disabled=true]"));
      const kind = off ? "disabled" : control ? (control.matches("[aria-expanded], summary") ? "section" : "control")
                 : (getSelection().toString() || el?.closest?.("p, li, h1, h2, h3, article, [role=article]")) ? "text" : "nothing";
      presses.push([performance.now(), e.clientX, e.clientY, kind, inSecret(control) ? "" : nameOf(control)]);
      while (presses.length > 40) presses.shift();
    }, { capture: true, passive: true });
    let scrolledTo = scrollY;
    addEventListener("scroll", () => {
      const dy = scrollY - scrolledTo;
      scrolledTo = scrollY;
      if (Math.abs(dy) < 2) return;
      const now = performance.now();
      const last = scrolls[scrolls.length - 1];
      if (last && Math.sign(last[1]) === Math.sign(dy) && now - last[0] < 600) { last[1] += dy; last[0] = now; }
      else scrolls.push([now, dy]);
      while (scrolls.length && now - scrolls[0][0] > 30000) scrolls.shift();
    }, { capture: true, passive: true });
    addEventListener("keydown", (e) => {
      if (e.isComposing || e.ctrlKey || e.metaKey) return;
      const deleting = e.key === "Backspace" || e.key === "Delete";
      if (deleting || e.key.length === 1) edits.push([performance.now(), deleting]);
      while (edits.length > 120) edits.shift();
    }, { capture: true, passive: true });
    addEventListener("submit", (e) => {
      const form = e.target;
      if (!(form instanceof HTMLFormElement)) return;
      let sum = 0;
      for (const el of form.elements) if (!inSecret(el)) for (const ch of String(el.value || "")) sum = (sum * 31 + ch.charCodeAt(0)) | 0;
      // (setTimeout: whether the page then said a field would not do)
      setTimeout(() => {
        const refused = !!form.querySelector(":invalid, [aria-invalid=true]");
        const again = sentForm && sentForm.sum === sum && sentForm.refused && performance.now() - sentForm.at < 60000;
        sentForm = { sum, refused, at: performance.now(), again };
      }, 400);
    }, { capture: true });

    const within = (list, ms, now) => list.filter((x) => now - x[0] <= ms);
    function measure() {
      const now = performance.now();
      const out = {};
      // Shaken: the pointer going back and forth at speed, in the last second and a bit.
      const fast = within(moves, 1200, now);
      let turns = 0, lastDir = 0;
      for (let i = 1; i < fast.length; i++) {
        const dx = fast[i][1] - fast[i - 1][1], dt = (fast[i][0] - fast[i - 1][0]) / 1000;
        if (dt > 0 && Math.abs(dx) / dt > 600) {
          const dir = Math.sign(dx);
          if (lastDir && dir !== lastDir) turns++;
          lastDir = dir;
        }
      }
      if (turns >= 2) out.shake = turns;   // (one quick turn is just moving)
      // Presses: on one spot, quickly; on nothing; on something that cannot be pressed; section after section.
      const recent = within(presses, 1500, now);
      const spot = recent.length ? recent[recent.length - 1] : null;
      if (spot) {
        const near = recent.filter((p) => Math.hypot(p[1] - spot[1], p[2] - spot[2]) < 30).length;
        if (near >= 2) out.same_spot = near;
      }
      const nothing = within(presses, 3000, now).filter((p) => p[3] === "nothing").length;
      if (nothing) out.on_nothing = nothing;
      const off = within(presses, 3000, now).filter((p) => p[3] === "disabled");
      if (off.length) { out.disabled = off.length; out.label = off[off.length - 1][4]; }
      const sections = within(presses, 20000, now).filter((p) => p[3] === "section").length;
      const progress = within(presses, 20000, now).filter((p) => p[3] === "control").length;
      if (sections >= 2) { out.sections = sections; out.other_presses = progress; }
      // Circling one spot: a long way round within a small ring, in the last three seconds.
      const ring = within(moves, 3000, now);
      if (ring.length > 20) {
        const cx = ring.reduce((a, m) => a + m[1], 0) / ring.length, cy = ring.reduce((a, m) => a + m[2], 0) / ring.length;
        const r = ring.reduce((a, m) => a + Math.hypot(m[1] - cx, m[2] - cy), 0) / ring.length;
        let path = 0;
        for (let i = 1; i < ring.length; i++) path += Math.hypot(ring[i][1] - ring[i - 1][1], ring[i][2] - ring[i - 1][2]);
        if (r >= 15 && r <= 110 && path >= 2 * Math.PI * r * 1.5) out.circling = Math.round(path / (2 * Math.PI * r) * 10) / 10;
      }
      // Hovering round one control without pressing it (moving, not resting: resting is reading).
      const hover = within(moves, 4000, now);
      if (hover.length > 30 && !within(presses, 4000, now).length) {
        const last = hover[hover.length - 1];
        const el = document.elementFromPoint(last[1], last[2])?.closest?.(CONTROL);
        if (el) {
          const b = el.getBoundingClientRect();
          const close = hover.every((m) => m[1] > b.left - 70 && m[1] < b.right + 70 && m[2] > b.top - 70 && m[2] < b.bottom + 70);
          let path = 0;
          for (let i = 1; i < hover.length; i++) path += Math.hypot(hover[i][1] - hover[i - 1][1], hover[i][2] - hover[i - 1][2]);
          if (close && path > 250) { out.hovering = 4; out.label = out.label || nameOf(el); }
        }
      }
      // Scrolling back and forth, pressing nothing: looking for something.
      const scroll = within(scrolls, 15000, now).filter((x) => Math.abs(x[1]) >= 200);
      let back = 0;
      for (let i = 1; i < scroll.length; i++) if (Math.sign(scroll[i][1]) !== Math.sign(scroll[i - 1][1])) back++;
      if (back && !within(presses, 15000, now).length) out.scroll_back = back;
      // Typing: deleting more than typing; a form sent again as it was after it would not take it.
      const typed = within(edits, 8000, now);
      const deleted = typed.filter((x) => x[1]).length;
      if (deleted >= 8 && deleted > typed.length - deleted) out.deleting = deleted;
      if (sentForm?.again && now - sentForm.at < 10000) out.sent_again = 1;
      const fresh = moves.length ? now - moves[moves.length - 1][0] : 1e9;
      if (Object.keys(out).filter((k) => k !== "label").length) {
        const where = spot && now - spot[0] < 3000 ? [spot[1], spot[2]] : moves.length ? [moves[moves.length - 1][1], moves[moves.length - 1][2]] : null;
        if (where) out.at = [Math.round(where[0] / innerWidth * 100) / 100, Math.round(where[1] / innerHeight * 100) / 100];
        if (!out.label && spot && now - spot[0] < 3000) out.label = spot[4];
        out.resting = fresh > 1500;
        if (now - lastSentUnease > 1000) { lastSentUnease = now; wasCalm = false; send("unease", { signals: out }); }
      } else if (!wasCalm && now - lastSentUnease > 1000) {
        wasCalm = true;
        lastSentUnease = now;
        send("unease", { signals: {} });   // (calm again: said once)
      }
    }
    setInterval(() => { if (!document.hidden) measure(); }, 250);
  }

  // ---- their own pencil (Act II, the Margin: "you write there too") --------------------------
  // Words picked out in the page's text (not in a box they type in): a small pencil in the margin
  // beside them. Pressed, a line to write on; Enter, and it is kept in the page's margin in their
  // name, there again whenever they come back (chard/margin.py draws it, so it can be rubbed out).
  // Only where the margin is kept at all (a grown-up's desk: the daemon says so).
  if (!framed) {
    let pencil = null;
    const hide = () => { if (pencil) { pencil.host.remove(); pencil = null; } };
    const offer = (range, words) => {
      hide();
      const r = range.getBoundingClientRect();
      let block = range.startContainer.parentElement;
      while (block && getComputedStyle(block).display.startsWith("inline")) block = block.parentElement;
      const column = (block || document.body).getBoundingClientRect();
      const room = innerWidth - column.right;
      const host = document.createElement("characteros-pencil-offer");
      host.style.cssText = "position:absolute;z-index:2147483646;";
      host.style.left = `${(room >= 190 ? column.right + 16 : Math.min(r.right + 8, innerWidth - 240)) + scrollX}px`;
      host.style.top = `${(room >= 190 ? r.top - 2 : r.bottom + 4) + scrollY}px`;
      const shadow = host.attachShadow({ mode: "closed" });
      shadow.innerHTML = `<style>
        button{font:15px/1 Georgia,serif;color:#6d717a;background:#fffdf8;border:1px solid #c9ccd2;border-radius:12px;
               width:26px;height:24px;cursor:pointer;box-shadow:0 1px 3px rgba(0,0,0,.12);padding:0}
        button:hover{color:#2f3237;border-color:#8a8e96}
        textarea{display:none;font:italic 13px/1.35 Georgia,"Iowan Old Style",serif;color:#3f4349;width:200px;height:3.2em;resize:none;
                 border:0;border-left:1.5px solid #9a9ea6;padding:1px 0 2px 8px;background:rgba(255,253,248,.94);outline:none}
        .by{display:none;font:600 10px/1.2 system-ui,sans-serif;color:#8a8e96;padding-left:9px}</style>
        <button title="A note in the margin">✎</button><textarea placeholder="a note in the margin"></textarea><div class="by">you · Enter keeps it</div>`;
      const button = shadow.querySelector("button"), line = shadow.querySelector("textarea"), by = shadow.querySelector(".by");
      button.addEventListener("mousedown", (e) => e.preventDefault());   // (the words stay picked out)
      button.addEventListener("click", () => {
        button.style.display = "none";
        line.style.display = "block";
        by.style.display = "block";
        pencil.writing = true;
        line.focus();
      });
      line.addEventListener("keydown", (e) => {
        e.stopPropagation();
        if (e.key === "Escape") hide();
        if (e.key === "Enter" && !e.shiftKey) {
          e.preventDefault();
          const note = clean(line.value, 300);
          if (note) {
            try {
              chrome.runtime.sendMessage({ sense: { kind: "margin", write: { words, note }, t: Date.now(), url: location.href,
                                                    title: document.title }, urgent: true });
            } catch (err) { /* (the extension was reloaded under this page) */ }
          }
          hide();
        }
      });
      document.body.appendChild(host);
      pencil = { host, writing: false };
    };
    chrome.storage.local.get("pencil", (got) => {
      if (!got || !got.pencil) return;
      let settle = null;
      document.addEventListener("selectionchange", () => {
        clearTimeout(settle);
        settle = setTimeout(() => {
          if (pencil && pencil.writing) return;   // (writing: their words stay as they were picked)
          const sel = getSelection();
          const words = clean(String(sel), 300);
          if (!sel.rangeCount || sel.isCollapsed || words.length < 3 || PRIVATE_PAGE.test(location.pathname)) { hide(); return; }
          const at = sel.anchorNode && (sel.anchorNode.nodeType === 1 ? sel.anchorNode : sel.anchorNode.parentElement);
          if (!at || at.closest("input, textarea, [contenteditable], characteros-pencil, characteros-pencil-offer")) { hide(); return; }
          offer(sel.getRangeAt(0), words);
        }, 350);
      });
      document.addEventListener("mousedown", (e) => {
        if (pencil && !pencil.writing && e.target !== pencil.host) hide();
      }, true);
    });
  }

  // ---- what the page fetched (tap.js, in the page's own world) ----------------------------
  addEventListener("message", (e) => {
    if (e.source !== window || !e.data || !e.data.__characterosTap) return;
    const net = e.data.__characterosTap;
    if (!Array.isArray(net.texts) || !net.texts.length) return;
    send("net", { from: String(net.from || "").slice(0, 200), texts: net.texts.slice(0, 60).map((t) => String(t).slice(0, 500)) });
  });

  if (!framed) {
    page("loaded");
    view("loaded");
  }
})();
