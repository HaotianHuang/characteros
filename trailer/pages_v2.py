"""Single-workflow staged HTML pages for CharacterOS Trailer v2.

Every page belongs to ONE cohesive user task ("Why Small Tools Beat Bloated Platforms")
so there are zero disconnected vignettes, zero 127.0.0.1 URL bars (via --app or clean
framing), and huge 22-26px readability at 360px mobile width.
"""
from __future__ import annotations

ESSAY_HTML = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>The Small Tool Advantage — Field Notes</title>
<style>
  body { margin: 0; background: #fffdf8; color: #1c1917; font-family: Georgia, "Liberation Serif", serif; }
  .bar { padding: 14px 42px; border-bottom: 1px solid #e7e2d8; font-family: Inter, sans-serif;
         font-size: 13px; font-weight: 800; letter-spacing: .09em; text-transform: uppercase; color: #c2571a; }
  article { max-width: 720px; margin: 26px 42px; }
  h1 { font-size: 36px; line-height: 1.15; margin: 0 0 18px; letter-spacing: -.02em; }
  p { font-size: 24px; line-height: 1.55; margin: 0 0 22px; color: #292524; }
  .hl { background: #fde68a; padding: 2px 4px; border-radius: 4px; }
  .muted { color: #57534e; }
</style>
</head>
<body>
  <div class="bar">Field Notes · Software Craft</div>
  <article>
    <h1>The Small Tool Advantage</h1>
    <p>Every platform promises to be your entire workspace, then locks your notes, history, and context inside its own silo.</p>
    <p id="crux">Small tools win when your context lives in plain files on your own disk.</p>
    <p class="muted">When your memory belongs to the operating system instead of one chat tab, every model you switch to starts warm instead of blind.</p>
    <p class="muted">You stop copy-pasting five paragraphs of background every morning just to ask a six-word question.</p>
    <p class="muted">The tool stays tiny, fast, and honest; your context compounds across weeks.</p>
  </article>
</body>
</html>
"""

FEED_HTML = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>Why does every AI forget what I read 5 minutes ago? — Dev Forum</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; background: #f4f5f7; color: #18181b; font-family: Inter, sans-serif; }
  .top { background: #181c26; color: #fff; padding: 12px 32px; font-weight: 800; font-size: 16px; display: flex; align-items: center; gap: 12px; }
  .dot { width: 10px; height: 10px; border-radius: 50%; background: #ee7c34; display: inline-block; }
  .wrap { max-width: 820px; margin: 22px 32px; }
  h1 { font-size: 27px; margin: 0 0 16px; letter-spacing: -.02em; }
  .post { background: #fff; border: 1px solid #e4e4e7; border-radius: 14px; padding: 18px 22px; margin-bottom: 14px;
          box-shadow: 0 2px 6px rgba(0,0,0,.04); }
  .post.focus { border: 2.5px solid #ee7c34; background: #fffaf5; }
  .who { font-size: 14px; font-weight: 700; color: #71717a; margin-bottom: 6px; }
  .who b { color: #18181b; }
  .body { font-size: 21px; line-height: 1.45; }
</style>
</head>
<body>
  <div class="top"><span class="dot"></span> Dev Forum · Discussion</div>
  <div class="wrap">
    <h1>Why does every AI forget what I just read 5 minutes ago?</h1>
    <div class="post">
      <div class="who"><b>@maya_k</b> · 18m ago · 142 upvotes</div>
      <div class="body">I read three docs, highlight a line, switch to a chat window — and have to re-explain my entire morning from scratch.</div>
    </div>
    <div class="post focus" id="keyreply">
      <div class="who"><b>@linus_b</b> · 9m ago · 289 upvotes</div>
      <div class="body">Because memory lives inside the chatbot, not the OS. You should own one portable context file and plug it into Claude, GPT, Gemini, or local Llama.</div>
    </div>
    <div class="post">
      <div class="who"><b>@dev_r</b> · 4m ago · 64 upvotes</div>
      <div class="body">100%. No vendor lock-in. Let the OS track what held my eye and export clean Markdown or MCP.</div>
    </div>
  </div>
</body>
</html>
"""

ANY_LLM_CHAT_HTML = """<!doctype html>
<html>
<head>
<meta charset="utf-8">
<title>Any LLM Workspace — Portable Context</title>
<style>
  * { box-sizing: border-box; }
  body { margin: 0; background: #0f1219; color: #f4f5f7; font-family: Inter, sans-serif; height: 100vh; display: flex; flex-direction: column; }
  .bar { display: flex; align-items: center; justify-content: space-between; padding: 14px 28px;
         background: #161b26; border-bottom: 1px solid #262e3f; }
  .models { display: flex; gap: 10px; }
  .m { padding: 7px 16px; border-radius: 999px; font-size: 15px; font-weight: 700; color: #9aa4b8;
       background: #1f2636; border: 1.5px solid #2d374c; transition: all .25s; }
  .m.on { color: #fff; background: #ee7c34; border-color: #ee7c34; box-shadow: 0 0 16px rgba(238,124,52,.4); }
  .tag { font-size: 13px; font-weight: 700; color: #9aa4b8; letter-spacing: .04em; text-transform: uppercase; }
  .chat { flex: 1; padding: 24px 36px; display: flex; flex-direction: column; gap: 16px; overflow: hidden; }
  .ctx { align-self: flex-end; max-width: 78%; background: #1a2333; border: 1.5px solid #ee7c34; border-radius: 14px;
         padding: 12px 18px; display: none; animation: pop .28s ease-out; }
  .ctx-h { font-size: 13px; font-weight: 800; color: #ee7c34; letter-spacing: .04em; text-transform: uppercase; margin-bottom: 4px; }
  .ctx-b { font-family: "DejaVu Sans Mono", monospace; font-size: 14px; color: #cbd5e1; white-space: pre-line; }
  .user { align-self: flex-end; background: #263147; border-radius: 16px 16px 4px 16px; padding: 14px 20px;
          font-size: 22px; font-weight: 600; display: none; animation: pop .25s ease-out; }
  .ai { align-self: flex-start; max-width: 88%; background: #161b26; border: 1px solid #2a3347; border-radius: 16px 16px 16px 4px;
        padding: 18px 22px; font-size: 20px; line-height: 1.5; display: none; animation: pop .25s ease-out; }
  .ai b { color: #fdba74; }
  .ai .hdr { font-size: 13px; font-weight: 800; color: #60a5fa; text-transform: uppercase; letter-spacing: .06em; margin-bottom: 8px; }
  @keyframes pop { from { opacity: 0; transform: translateY(8px); } to { opacity: 1; transform: none; } }
</style>
</head>
<body>
  <div class="bar">
    <div class="models">
      <div class="m on" id="m-gpt">ChatGPT</div>
      <div class="m" id="m-gem">Gemini</div>
      <div class="m" id="m-cld">Claude</div>
      <div class="m" id="m-loc">Local Llama</div>
    </div>
    <div class="tag">Fresh Chat · Zero Prior History</div>
  </div>
  <div class="chat">
    <div class="ctx" id="ctx">
      <div class="ctx-h">📋 Pasted · CharacterOS Context (Past 24 Hours · 4,820 chars)</div>
      <div class="ctx-b"># What the Fox took in (Today)
- Read: The Small Tool Advantage ("Small tools win when your context lives in plain files...")
- Held you: @linus_b on OS-level memory vs. chatbot silos (289 upvotes)
- Drafting: Small Tools Memo.md (co-written with The Fox)</div>
    </div>
    <div class="user" id="user">turn my morning into a crisp launch memo</div>
    <div class="ai" id="ai">
      <div class="hdr" id="ai-hdr">ChatGPT · Grounded in your CharacterOS context</div>
      <div id="ai-text"></div>
    </div>
  </div>
<script>
const ANSWER = "<b>Why We Built OS-Level Memory</b><br>" +
  "1. <b>The Silo Trap:</b> As <i>Field Notes</i> put it, small tools win when context lives in plain files on your own disk.<br>" +
  "2. <b>The Fix (@linus_b's point):</b> Move memory from the chatbot into the OS — then port it to <b>ChatGPT, Gemini, Claude, or local models</b> in one click.";
function runDemo() {
  setTimeout(() => { document.getElementById("ctx").style.display = "block"; }, 300);
  setTimeout(() => { document.getElementById("user").style.display = "block"; }, 950);
  setTimeout(() => {
    const ai = document.getElementById("ai");
    const txt = document.getElementById("ai-text");
    ai.style.display = "block";
    // Reveal smoothly in two quick chunks for crisp 60fps legibility
    txt.innerHTML = "<b>Why We Built OS-Level Memory</b><br>1. <b>The Silo Trap:</b> As <i>Field Notes</i> put it, small tools win when context lives in plain files on your own disk.";
  }, 1550);
  setTimeout(() => {
    document.getElementById("ai-text").innerHTML = ANSWER;
  }, 2400);
  // Highlight model portability across Gemini -> Claude -> Local Llama
  setTimeout(() => {
    document.getElementById("m-gpt").classList.remove("on");
    document.getElementById("m-gem").classList.add("on");
    document.getElementById("ai-hdr").textContent = "Gemini · Same CharacterOS context";
  }, 3550);
  setTimeout(() => {
    document.getElementById("m-gem").classList.remove("on");
    document.getElementById("m-loc").classList.add("on");
    document.getElementById("ai-hdr").textContent = "Local Llama · Same CharacterOS context";
  }, 4450);
}
let started = false;
function triggerDemo() {
  if (started) return;
  started = true;
  runDemo();
}
window.addEventListener("click", triggerDemo);
window.addEventListener("keydown", triggerDemo);
setTimeout(triggerDemo, 8000);
</script>
</body>
</html>
"""


def write_v2_site(folder):
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "essay.html").write_text(ESSAY_HTML)
    (folder / "feed.html").write_text(FEED_HTML)
    (folder / "any-llm.html").write_text(ANY_LLM_CHAT_HTML)
