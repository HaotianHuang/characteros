// Runs in the page's own world, before the page does: when the page fetches something for
// itself (the next screenful of a feed, a post's replies, a video's details), the words in what
// came back are picked out and handed to sense.js, which sends them on to the characters on this
// machine. So a character knows what a feed holds even before it is drawn, and without a picture
// of the screen. Only what came back is looked at, never what the page sent (a form, a
// password), and only the parts that read as words (titles, texts, names, captions); nothing is
// changed, held up or sent anywhere else.
(() => {
  if (window.__characterosTap) return;
  window.__characterosTap = true;
  const PRIVATE = /(^|\.)(mail|webmail|outlook|accounts|login|signin|auth|id|pay|messages)\.|bank|paypal|stripe\.com|wise\.com|wallet|1password|bitwarden|lastpass|proton\.me|whatsapp|messenger\.com|signal\.|telegram|slack\.com|discord(app)?\.com|teams\.(microsoft|live)|chat\.google|web\.skype|zoom\.us|element\.io|health|patient|clinic|medical|mygov|tax/i;
  if (PRIVATE.test(location.hostname)) return;
  const SKIP = /login|signin|sign_in|oauth|auth|token|password|passwd|session|checkout|payment|billing|\/dm\b|direct_messages|messages|inbox|conversation|account\/settings/i;
  const WORDS = new Set(["text", "full_text", "title", "name", "description", "body", "content", "caption", "summary", "headline",
    "snippet", "subtitle", "alt", "alt_text", "selftext", "bio", "excerpt", "display_name", "screen_name", "username", "author",
    "channel", "channel_name", "question", "answer", "transcript", "note", "comment", "subject", "lede", "dek",
    "simpletext", "shortdescription", "content_text", "contenttext", "headline_text", "comment_text", "story_text"]);
  const SHORT = new Set(["name", "screen_name", "username", "author", "display_name", "channel", "channel_name"]);
  const MAX_BYTES = 3_000_000;
  const CHROME_WORDS = /^(sign in|log in|want to (watch|subscribe|join)|autoplay is|save to playlist|you may also like|unsubscribe|subscribe to|show (more|less)|view all|see all|add to queue|report this|share this|turn on notifications|cookies? (help|policy))\b/i;
  const COUNT = /^(\d[\d,.:]*\s*(views?|minutes?|seconds?|hours?|days?|weeks?|months?|years?|likes?|comments?|replies|[kmb])?[\s,.]*)+(ago)?$/i;

  // Who wrote a post or a comment: a handle beside its words, or in the object around them (a
  // tweet's author is in its "core", next to its "legacy" words), never inside a list (a thread's
  // replies, each by someone else). Asked of what a post holds, so its words say who said them.
  const SAID = new Set(["full_text", "text", "selftext", "body", "comment_text", "content", "story_text"]);
  const AUTHORS = ["screen_name", "username", "author", "author_name", "authorname", "displayname", "display_name", "channel_name",
    "login", "handle"];   // (GitHub's author: {login}; Bluesky's: {handle})
  let asked = new WeakMap();   // (each object asked once per reading: a feed's posts share what is around them)
  function authorOf(start, most) {
    const before = asked.get(start);
    if (before && most in before) return before[most];
    const found = authorSearch(start, most);
    asked.set(start, Object.assign(before || {}, { [most]: found }));
    return found;
  }
  function authorSearch(start, most) {
    const queue = [[start, 0]];
    for (let n = 0; n < queue.length && n < 300; n++) {
      const [o, d] = queue[n];
      for (const name of AUTHORS) {
        for (const k in o) {
          const a = o[k];
          if (k.toLowerCase() === name && typeof a === "string" && a.length >= 2 && a.length <= 60 && !/^https?:/.test(a)) return a.trim();
        }
      }
      if (d >= most) continue;
      for (const k in o) {
        const c = o[k];
        // (not into a quoted or answered post, nor who is signed in, nor a store of many things by
        // name ("User:9", Apollo's), where the first name found is anyone's)
        if (c && typeof c === "object" && !Array.isArray(c) && !/quoted|retweeted|repl(y|ies)|parent|children|session|viewer|current_?user|logged|(my|current|own|logged_?in)_?account|accounts|^me$|^[A-Z]\w*:/i.test(k)) queue.push([c, d + 1]);
      }
    }
    return "";
  }

  const MINE = /^(viewer|me|current_?user|logged_?in_?(user|account)?|my_?(account|profile)|current_?account|session|self_?user)$/;
  function pick(data, words = WORDS) {
    asked = new WeakMap();
    const out = [];
    const seen = new Set();
    let nodes = 0;
    const walk = (v, key, depth, up = [], by = "") => {
      if (out.length >= 80 || ++nodes > 40000 || depth > 48) return;
      if (typeof v === "string") {
        if (!words.has(key)) return;
        // (a post's words sent as markup, as Mastodon sends them: the words alone)
        const plain = /<\/?[a-z][^>]*>/i.test(v) ? v.replace(/<br\s*\/?>|<\/p>/gi, " ").replace(/<[^>]+>/g, "")
          .replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;|&apos;/g, "'")
          .replace(/&nbsp;/g, " ").replace(/&#(\d{1,6});/g, (m, n) => (+n < 0x110000 ? String.fromCodePoint(+n) : m))
          .replace(/&#x([0-9a-f]{1,6});/gi, (m, n) => (parseInt(n, 16) < 0x110000 ? String.fromCodePoint(parseInt(n, 16)) : m)) : v;
        const s = plain.replace(/\s+/g, " ").trim();
        if (s.length < (SHORT.has(key) ? 2 : 16) || /^(https?:|data:|blob:)/.test(s) || /^[\w-]{20,}$/.test(s) || seen.has(s)) return;
        if (COUNT.test(s) || /^[A-Z][A-Z0-9_]{3,}$/.test(s)) return;   // (a count, a duration, an icon's name: not words)
        if (CHROME_WORDS.test(s)) return;   // (the site's own buttons and prompts, not what anyone said)
        seen.add(s);
        out.push((SHORT.has(key) ? `${key}: ` : "") + s.slice(0, 500) + (by && by !== s ? ` (by ${by})` : ""));
        return;
      }
      // (the objects around this one, up to the nearest list: a long post's words are a few
      // levels below the post, and its author; past a list is someone else's)
      if (Array.isArray(v)) { for (const x of v) walk(x, key, depth + 1, []); return; }
      if (v && typeof v === "object") {
        let author = "", beside = "";
        const keys = Object.keys(v);
        if (keys.some((k) => SAID.has(k.toLowerCase()) && typeof v[k] === "string" && v[k].length >= 16)) {
          author = authorOf(v, 2);
          // (the objects just around it, not far up: a store holding everything is no post's own)
          for (let i = up.length - 1; i >= Math.max(0, up.length - 3) && !author; i--) {
            if (Object.keys(up[i]).length <= 40) author = authorOf(up[i], 6);
          }
        }
        // (a story's or a post's title, by whoever is named right beside it: a Hacker News story, a Reddit post)
        if (keys.some((k) => /^(title|headline)$/i.test(k) && typeof v[k] === "string" && v[k].length >= 16)) beside = authorOf(v, 0);
        const around = [...up, v].slice(-4);
        for (const k in v) {
          const lk = k.toLowerCase();
          if (MINE.test(lk)) continue;   // (who is looking, their own name and account: not what the page says)
          walk(v[k], lk, depth + 1, around, SAID.has(lk) ? author : lk === "title" || lk === "headline" ? beside : "");
        }
      }
    };
    walk(data, "", 0);
    return out;
  }

  // A video's captions come as a stream of short pieces of words: put back together into what is said.
  // What is said in a video, by when: put together in half minutes, each marked with where in the
  // video it begins ("said in the video at 1:30: ..."), so what was said where they are, or in the
  // part they went back over, can be told (chard/sense.py). Without timings, as it comes.
  const STRETCH = 30;
  const clock = (s) => `${Math.floor(s / 60)}:${String(Math.floor(s % 60)).padStart(2, "0")}`;
  function stretches(timed) {
    const by = new Map();
    for (const [at, words] of timed) {
      const start = Math.floor(at / STRETCH) * STRETCH;
      by.set(start, (by.get(start) || "") + words);
    }
    const out = [];
    for (const [start, words] of [...by.entries()].sort((a, b) => a[0] - b[0])) {
      const said = words.replace(/\s+/g, " ").trim();
      if (said && out.length < 160) out.push(`said in the video at ${clock(start)}: ${said.slice(0, 600)}`);
    }
    return out;
  }
  function captions(data) {
    if (data && Array.isArray(data.events) && data.events.some((e) => e && Number.isFinite(e.tStartMs))) {
      return stretches(data.events.filter((e) => e && Array.isArray(e.segs))
        .map((e) => [(e.tStartMs || 0) / 1000, e.segs.map((g) => (g && typeof g.utf8 === "string" ? g.utf8 : "")).join("") + " "]));
    }
    const words = [];
    const walk = (v, depth) => {
      if (words.length > 20000 || depth > 12) return;
      if (Array.isArray(v)) { for (const x of v) walk(x, depth + 1); return; }
      if (v && typeof v === "object") {
        if (typeof v.utf8 === "string") words.push(v.utf8);
        for (const k in v) if (k !== "utf8") walk(v[k], depth + 1);
      }
    };
    walk(data, 0);
    const said = words.join("").replace(/\s+/g, " ").trim();
    const out = [];
    for (let i = 0; i < said.length && out.length < 40; i += 500) out.push("said in the video: " + said.slice(i, i + 500));
    return out;
  }

  // A video's chapters, as YouTube sends them with the page (each a title, and where it begins).
  function chapters(data) {
    const out = [];
    const seen = new Set();
    let nodes = 0;
    const words = (t) => (typeof t === "string" ? t : t && (t.simpleText || (Array.isArray(t.runs) ? t.runs.map((r) => r.text).join("") : ""))) || "";
    const walk = (v, depth) => {
      if (out.length >= 60 || ++nodes > 60000 || depth > 40 || !v || typeof v !== "object") return;
      if (Array.isArray(v)) { for (const x of v) walk(x, depth + 1); return; }
      const start = Number(v.timeRangeStartMillis);
      const title = words(v.title).replace(/\s+/g, " ").trim();
      if (Number.isFinite(start) && title && !seen.has(start)) {
        seen.add(start);
        out.push(`chapter of the video at ${clock(start / 1000)}: ${title.slice(0, 160)}`);
      }
      for (const k in v) walk(v[k], depth + 1);
    };
    walk(data, 0);
    return out;
  }

  // Captions that come as a file of timed lines (WebVTT, SubRip), as most players other than
  // YouTube's fetch them: the numbers and markup dropped, the lines put back together by when.
  function cues(raw) {
    const timed = [];
    let at = 0;
    let last = "";
    for (const line of raw.split(/\r?\n/)) {
      const l = line.trim();
      const when = /^(?:(\d+):)?(\d{1,2}):(\d{2})[.,]\d+\s*-->/.exec(l);
      if (when) {
        at = Number(when[1] || 0) * 3600 + Number(when[2]) * 60 + Number(when[3]);
        continue;
      }
      if (!l || /^(WEBVTT|NOTE|STYLE|REGION|\d+$)/.test(l)) continue;
      const said = l.replace(/<[^>]+>/g, "").trim();
      if (said && said !== last) timed.push([at, said + " "]);
      last = said;
    }
    return stretches(timed);
  }

  // A piece of a page fetched to be put into it (the next comments, a thread's replies, the next
  // page of results), as many sites now do instead of sending data: its readable lines. Parsed,
  // never run (DOMParser runs no scripts) and never put into the page.
  const READABLE = "h1, h2, h3, h4, p, li, blockquote, figcaption, td, dd, [slot=comment], [slot=text-body], [slot=title]";
  function readable(raw) {
    let doc;
    try {
      doc = new DOMParser().parseFromString(raw, "text/html");
    } catch (e) {
      return [];   // (a page that allows no such parsing: Trusted Types)
    }
    const out = [];
    const seen = new Set();
    for (const el of doc.querySelectorAll(READABLE)) {
      if (out.length >= 60) break;
      if (el.querySelector(READABLE)) continue;   // (the innermost: no line twice)
      const t = (el.textContent || "").replace(/\s+/g, " ").trim();
      if (t.split(" ").length < 6 || seen.has(t) || el.closest("nav, footer, header, form, [aria-hidden=true]")) continue;
      seen.add(t);
      // (who wrote it, where the page says so: a Reddit comment's author="...", data-author, a byline in it)
      const holder = el.closest("[author], [data-author], [data-username]");
      const by = holder ? (holder.getAttribute("author") || holder.getAttribute("data-author") || holder.getAttribute("data-username") || "").trim() : "";
      out.push(t.slice(0, 500) + (by && by.length <= 60 ? ` (by ${by})` : ""));
    }
    return out;
  }

  // A stream of JSON one line at a time (NDJSON), or a server-rendered React page's own stream
  // ("1:[...]" lines, text/x-component), where the words a person reads are a node's children.
  const RENDERED = new Set([...WORDS, "children"]);
  function lines(raw, rendered) {
    const out = [];
    for (const line of raw.split("\n").slice(0, 4000)) {
      if (out.length >= 80) break;
      const json = rendered ? line.replace(/^[0-9a-f]+:/i, "") : line;
      if (!/^[\[{"]/.test(json)) continue;
      try {
        for (const t of pick(JSON.parse(json), rendered ? RENDERED : WORDS)) if (out.length < 80 && !out.includes(t)) out.push(t);
      } catch (e) {
        // (not a line of data)
      }
    }
    return out;
  }

  let sentThisSecond = 0;
  setInterval(() => { sentThisSecond = 0; }, 1000);
  const post = (from, texts) => {
    sentThisSecond += 1;
    for (let i = 0; i < texts.length; i += 60) {   // (sixty at a time, as extension/sense.js takes them: a long video's captions all of them)
      window.postMessage({ __characterosTap: { from, texts: texts.slice(i, i + 60) } }, location.origin === "null" ? "*" : location.origin);
    }
  };

  // Captions in the page's own video (a <track> of timed lines): read from the video itself, so
  // they are known without the page fetching them where it can be seen. A track they haven't
  // turned on is loaded without being shown, and read once its lines have all come.
  const tracksRead = new WeakMap();
  function videoCaptions() {
    if (PRIVATE_PAGE.test(location.pathname)) return;
    const lang = String(navigator.language || "en").slice(0, 2).toLowerCase();
    for (const video of document.querySelectorAll("video")) {
      const tracks = [...(video.textTracks || [])].filter((t) => t.kind === "subtitles" || t.kind === "captions");
      const track = tracks.find((t) => t.mode === "showing") || tracks.find((t) => String(t.language || "").toLowerCase().startsWith(lang)) || tracks[0];
      if (!track || tracksRead.get(track) === "read") continue;
      if (track.mode === "disabled") { track.mode = "hidden"; continue; }
      const count = track.cues ? track.cues.length : 0;
      if (!count || tracksRead.get(track) !== count) { tracksRead.set(track, count); continue; }   // (still coming)
      tracksRead.set(track, "read");
      const said = stretches([...track.cues].map((c) => [c.startTime, String(c.text || "").replace(/<[^>]+>/g, "").replace(/\s+/g, " ").trim() + " "]));
      if (said.length) post("(the captions of the video in the page)", said);
    }
  }
  setInterval(videoCaptions, 3000);
  function handData(from, data) {
    if (PRIVATE_PAGE.test(location.pathname)) return;
    const texts = /timedtext|caption|subtitle|transcript/i.test(from) ? captions(data) : [];
    // (a video's chapters come in its page, and in what the player fetches for the next video)
    if (/youtube/.test(location.hostname) && /youtubei\/v1\/(next|player)|\(in the page\)/.test(from)) texts.push(...chapters(data));
    const told = new Set(texts.map((t) => t.replace(/^chapter of the video at [\d:]+: /, "")));   // (a chapter's title once, with its time)
    for (const t of pick(data)) if (texts.length < 80 && !told.has(t)) texts.push(t);
    if (texts.length) post(from, texts);
  }
  const PRIVATE_PAGE = /^\/(messages|inbox|direct|dm|chat|conversations?|notifications\/messages|settings|account|i\/flow|login|signin|checkout|payment|billing|wallet)(\/|$)/i;
  // More than a few at once (a feed's page loading a dozen things in one go): the rest are read
  // a moment later, when the page is idle, rather than let go; only past a bound are any let go.
  const later = [];
  let laterBytes = 0;
  const idle = (fn) => (window.requestIdleCallback ? window.requestIdleCallback(fn, { timeout: 1500 }) : setTimeout(fn, 250));
  function drain() {
    if (!later.length) return;
    if (sentThisSecond >= 4) { setTimeout(drain, 300); return; }
    const [from, raw, kind] = later.shift();
    laterBytes -= raw.length;
    hand(from, raw, kind);
    if (later.length) idle(drain);
  }
  function hand(from, raw, kind = "") {
    if (!raw || raw.length > MAX_BYTES || PRIVATE_PAGE.test(location.pathname)) return;
    if (sentThisSecond >= 4) {
      if (later.length < 24 && laterBytes + raw.length < 12_000_000) {
        later.push([from, raw, kind]);
        laterBytes += raw.length;
        if (later.length === 1) setTimeout(drain, 300);
      }
      return;
    }
    let texts = null;
    if (/vtt|subrip/.test(kind) || /\.(vtt|srt)$/i.test(from)) texts = cues(raw);
    else if (/html/.test(kind)) texts = raw.length < 800000 ? readable(raw) : [];
    else if (/x-component|ndjson|jsonl|json-seq/.test(kind)) texts = lines(raw, /x-component/.test(kind));
    if (texts !== null) {
      if (texts.length) post(from, texts);
      return;
    }
    let data;
    try {
      data = JSON.parse(raw.replace(/^\)\]\}'[^\n]*\n/, "").replace(/^for\s*\(;;\);/, ""));
    } catch (e) {
      // (not one piece of JSON: perhaps one to a line; otherwise not words in a form we read)
      if (/^[\[{]/.test(raw) && raw.includes("\n")) {
        const each = lines(raw, false);
        if (each.length) post(from, each);
      }
      return;
    }
    handData(from, data);
  }
  const short = (url) => {
    try { const u = new URL(url, location.href); return u.host + u.pathname.slice(0, 120); } catch (e) { return ""; }
  };
  const wanted = (url) => !SKIP.test(url);

  // Fetched ahead in case they go there (a framework fetching every link on the screen, a page
  // fetched as the pointer passes over its link): not this page's, so not read.
  const PREFETCH = /^(next-router-prefetch|x-purpose|purpose|sec-purpose|x-moz|x-sveltekit-prefetch|turbo-prefetch|x-turbo-prefetch)$/i;
  function ahead(args) {
    try {
      const seen = [];
      const add = (h) => {
        if (!h) return;
        if (typeof h.forEach === "function" && !Array.isArray(h)) h.forEach((v, k) => seen.push([k, v]));
        else if (Array.isArray(h)) for (const [k, v] of h) seen.push([k, v]);
        else for (const k of Object.keys(h)) seen.push([k, h[k]]);
      };
      if (args[0] && typeof args[0] === "object" && args[0].headers) add(args[0].headers);
      if (args[1] && args[1].headers) add(args[1].headers);
      return seen.some(([k, v]) => PREFETCH.test(String(k)) && (/^next|turbo|sveltekit/i.test(String(k)) || /prefetch|preview/i.test(String(v))));
    } catch (e) {
      return false;
    }
  }

  // Each is wrapped in a Proxy, so to the page it is still its own native function (its name, its
  // toString, its statics, instanceof, a class built on it), only listened beside.
  if (window.fetch) {
    window.fetch = new Proxy(window.fetch, {
      apply(real, self, args) {
        const answer = Reflect.apply(real, self, args);
        try {
          const url = String(args[0] && args[0].url ? args[0].url : args[0]);
          if (wanted(url) && !ahead(args)) {
            answer.then((res) => {
              const kind = res.headers.get("content-type") || "";
              const size = Number(res.headers.get("content-length") || 0);
              if (!/json|javascript|text\/plain|graphql|x-component|text\/html|vtt|subrip/.test(kind) || size > MAX_BYTES) return;
              res.clone().text().then((raw) => hand(short(url), raw, kind)).catch(() => {});
            }).catch(() => {});
          }
        } catch (e) {
          // whatever it was, the page's own fetch goes on as it would have
        }
        return answer;
      },
    });
  }

  // What the page brought with it rather than fetched: the data a site puts into the first page
  // (a video's details and its comments, a feed's first posts, an article's own description).
  const broughtDone = new Set();
  function brought(tries = 0) {
    const from = location.host + location.pathname.slice(0, 120) + " (in the page)";
    let waiting = false;
    for (const name of ["ytInitialData", "ytInitialPlayerResponse", "__NEXT_DATA__", "__NUXT__", "__APOLLO_STATE__", "__INITIAL_STATE__", "__PRELOADED_STATE__"]) {
      try {
        const v = window[name];
        if (!v || typeof v !== "object" || broughtDone.has(v)) continue;
        if (sentThisSecond >= 4) { waiting = true; continue; }   // (busy this second: in a moment)
        broughtDone.add(v);
        handData(from, v);
      } catch (e) {
        // (not ours to read)
      }
    }
    for (const el of document.querySelectorAll('script[type="application/ld+json"], script#__NEXT_DATA__, script[type="application/json"][data-target]')) {
      if (broughtDone.has(el) || el.textContent.length >= MAX_BYTES) continue;
      broughtDone.add(el);
      hand(from, el.textContent);
    }
    if (waiting && tries < 5) setTimeout(() => brought(tries + 1), 1100);
  }
  if (document.readyState === "complete") setTimeout(brought, 300);
  else addEventListener("load", () => setTimeout(brought, 300), { once: true });

  // Words that come down a socket as they happen (a live chat, a feed updating itself).
  if (window.WebSocket) {
    let socketSent = 0;
    setInterval(() => { socketSent = 0; }, 5000);
    window.WebSocket = new Proxy(window.WebSocket, {
      construct(Real, args, made) {
        const sock = Reflect.construct(Real, args, made);
        try {
          const where = String(args[0]);
          if (wanted(where)) {
            sock.addEventListener("message", (e) => {
              if (typeof e.data === "string" && e.data.length < 200000 && socketSent < 3 && /^[\[{]/.test(e.data)) {
                socketSent += 1;
                hand(short(where), e.data);
              }
            });
          }
        } catch (e) {
          // the socket goes on as it would have
        }
        return sock;
      },
    });
  }

  // And down a one-way stream from the server (server-sent events: live comments, a score, a
  // feed's "new posts"), heard the same way and as sparingly.
  if (window.EventSource) {
    let streamSent = 0;
    setInterval(() => { streamSent = 0; }, 5000);
    window.EventSource = new Proxy(window.EventSource, {
      construct(Real, args, made) {
        const stream = Reflect.construct(Real, args, made);
        try {
          const where = String(args[0]);
          if (wanted(where)) {
            stream.addEventListener("message", (e) => {
              if (typeof e.data === "string" && e.data.length < 200000 && streamSent < 3 && /^[\[{]/.test(e.data)) {
                streamSent += 1;
                hand(short(where), e.data);
              }
            });
          }
        } catch (e) {
          // the stream goes on as it would have
        }
        return stream;
      },
    });
  }

  XMLHttpRequest.prototype.open = new Proxy(XMLHttpRequest.prototype.open, {
    apply(real, xhr, args) {
      try {
        const where = String(args[1]);
        if (wanted(where)) {
          xhr.addEventListener("load", () => {
            try {
              if (xhr.responseType === "" || xhr.responseType === "text") hand(short(where), xhr.responseText, xhr.getResponseHeader("content-type") || "");
              else if (xhr.responseType === "json" && xhr.response) hand(short(where), JSON.stringify(xhr.response));
            } catch (e) {
              // (an answer we may not read)
            }
          });
        }
      } catch (e) {
        // as above
      }
      return Reflect.apply(real, xhr, args);
    },
  });
})();
