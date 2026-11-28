// Put into a page before ringOnPage and findOnPage (background.js): finds a run of words in the
// page's text even where it runs across a link or a bit of bold ("in a <a>naked short sale</a> on
// an account"), as a Range over them. Case, runs of spaces, curly quotes and dashes do not matter.
// If the run is not there as given, the longest part of it that is (of three words or more).
(() => {
  const SKIP = "script, style, noscript, template, textarea, characteros-ring, characteros-note";
  const tidy = (c) => ({ "‘": "'", "’": "'", "“": '"', "”": '"', "–": "-", "—": "-", " ": " " })[c] || c.toLowerCase();
  const tidied = (text) => [...String(text || "")].map(tidy).join("").replace(/\s+/g, " ").trim();

  function pageText() {
    // the page's text as one string, tidied, and for each of its characters the text node and offset it came from
    const walker = document.createTreeWalker(document.body, NodeFilter.SHOW_TEXT, {
      acceptNode: (n) => (n.parentElement && !n.parentElement.closest(SKIP) ? NodeFilter.FILTER_ACCEPT : NodeFilter.FILTER_REJECT) });
    let text = "";
    const from = [];
    for (let node = walker.nextNode(); node; node = walker.nextNode()) {
      const raw = node.textContent;
      for (let i = 0; i < raw.length; i++) {
        let c = tidy(raw[i]);
        if (/\s/.test(c)) {
          if (!text.length || text[text.length - 1] === " ") continue;
          c = " ";
        }
        text += c;
        from.push([node, i]);
      }
    }
    return { text, from };
  }

  function seen(range) {
    const r = range.getBoundingClientRect();
    if (!r.width || !r.height) return false;
    const el = range.startContainer.parentElement;
    if (!el) return false;
    const style = getComputedStyle(el);
    return style.visibility !== "hidden" && style.display !== "none";
  }

  function first(page, want) {
    // the first place `want` is in the page that can be seen, as a Range
    for (let at = page.text.indexOf(want); at >= 0; at = page.text.indexOf(want, at + 1)) {
      const [startNode, startAt] = page.from[at], [endNode, endAt] = page.from[at + want.length - 1];
      const range = document.createRange();
      range.setStart(startNode, startAt);
      range.setEnd(endNode, endAt + 1);
      if (seen(range)) return range;
    }
    return null;
  }

  globalThis.characterosWords = function (words) {
    const want = tidied(words);
    if (!want || !document.body) return null;
    const page = pageText();
    const whole = first(page, want);
    if (whole) return whole;
    const run = want.split(" ");
    for (let n = run.length - 1; n >= Math.min(3, run.length); n--) {   // (it misremembered a word: the longest part it got right)
      for (let i = 0; i + n <= run.length; i++) {
        const part = first(page, run.slice(i, i + n).join(" "));
        if (part) return part;
      }
    }
    return null;
  };
})();
