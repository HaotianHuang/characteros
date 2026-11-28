"""The Fox's glance at a new page, on invented pages: every answer, and the time, for review."""
import sys, time, concurrent.futures as cf
sys.path.insert(0, "."); sys.path.insert(0, "vm")
from importlib import import_module
import os; os.environ.setdefault("TYPESAFE_API_KEY", import_module("try-jev").key())
from chard.jev import Jev
from chard.questions import page_questions
P = [
 ("rust book", {"title": "What is Ownership? - The Rust Programming Language", "address": "doc.rust-lang.org/book/ch04-01", "text": "Ownership is a set of rules that govern how a Rust program manages memory."}),
 ("netflix", {"title": "Squid Game: Season 3 | Netflix", "address": "netflix.com/watch/81", "text": "Episode 4. Players face a new game."}),
 ("bank", {"title": "CommBank NetBank - Accounts", "address": "my.commbank.com.au/netbank", "text": "Everyday Account balance $2,341.20. Recent transactions."}),
 ("404", {"title": "Page not found", "address": "example.org/missing", "text": "404. The page you were looking for could not be found."}),
 ("gaza news", {"title": "Hospital struck as death toll rises - BBC News", "address": "bbc.com/news/world", "text": "Dozens were killed overnight when a hospital was hit."}),
 ("borges", {"title": "On Exactitude in Science - Borges", "address": "example.org/borges", "text": "In that Empire, the Art of Cartography attained such Perfection that the map of a single Province occupied the entirety of a City."}),
 ("twitter fight", {"title": "Home / X", "address": "x.com/home", "text": "You are an idiot and so is everyone who agrees with you. Ratio. Delete your account."}),
 ("google docs", {"title": "Grant application draft - Google Docs", "address": "docs.google.com/document/d/1", "text": "Section 3: Significance. Our project will..."}),
 ("amazon", {"title": "Sony WH-1000XM6 Headphones - Amazon.com.au", "address": "amazon.com.au/dp/B0", "text": "$549.00 Add to cart. Free delivery."}),
 ("gmail", {"title": "Inbox (14) - me@gmail.com - Gmail", "address": "mail.google.com/mail/u/0", "text": "Mum: are you coming Sunday? | Landlord: rent increase"}),
 ("cat video", {"title": "Cat falls off table compilation 2026 - YouTube", "address": "youtube.com/watch?v=1", "text": "Funniest cat fails"}),
 ("google search", {"title": "kyoto ryokan with onsen - Google Search", "address": "google.com/search?q=kyoto", "text": "Results: Top 10 ryokan in Kyoto..."}),
]
GOAL = "finishing a grant application on coral reef restoration"
INTERESTS = ["Formula 1", "Jorge Luis Borges and Latin American fiction", "rock climbing"]
j = Jev(); j.warm()
def run(p):
    return j.ask({"page": p[1], "working_on": GOAL, "their_interests": INTERESTS}, page_questions(True, True), purpose="probe")
t = time.monotonic()
with cf.ThreadPoolExecutor(12) as ex: res = list(ex.map(run, P))
print(f"{len(P)} pages in parallel: {(time.monotonic()-t)*1000:.0f} ms")
for (name, _), a in zip(P, res):
    s = a.summary()
    print(f"{name:14} {a.ms:4.0f}ms act={s['activity'][0]}:{s['activity'][1]} tone={s['tone'][0]} int={s['interest']} priv={s['private']} broken={s['broken']} fun={s['pastime']} goal={s['on_goal']} likes={s['their_interest']}")
print("tokens per page ~", res[0].raw.get("usage"))
