"""Jev routing what someone said to the Fox to one of its abilities: accuracy and time."""
import http.client, json, sys, time, concurrent.futures as cf
sys.path.insert(0, "vm"); from importlib import import_module
key = import_module("try-jev").key
ABILITIES = {
    "talk": "Answer in words: a question about ideas, an opinion, small talk, or what they think of something.",
    "point": "Point at one button, link, menu or bit of text on their screen so they can find it.",
    "show": "Show them, step by step on the screen, how to do something in a program.",
    "do_for_them": "Do a task in a program or website for them, with its own cursor, while they watch.",
    "open_page": "Open a web page or a search for something they want to see.",
    "close": "Close a window or tab or everything that is open.",
    "write_line": "Write the next sentence of what they are writing.",
    "look_up": "Go away and read around a question, then come back with what it found.",
    "remind": "Bring something back to them at a later time.",
    "set_goal": "Note down what they say they are meant to be working on.",
}
CASES = [("what do you make of this?", "talk"), ("show me how to make a new folder", "show"),
         ("where's the download button", "point"), ("close all this stuff", "close"),
         ("open the airbnb listings in kyoto", "open_page"), ("I'm stuck, what comes next", "write_line"),
         ("remind me to call mum at 5", "remind"), ("today I need to finish chapter 3", "set_goal"),
         ("can you find out whether borges ever visited iceland", "look_up"),
         ("book me the cheapest of these flights", "do_for_them"), ("is this argument any good?", "talk"),
         ("shut this tab", "close"), ("how do I change the font in here", "show"), ("lol", "talk"),
         ("fill in this form with my usual details", "do_for_them")]
def ask(said):
    c = http.client.HTTPSConnection("api.typesafe.ai", timeout=10)
    body = {"model": "jev-latest",
            "state": {"they_said_to_the_fox": said, "in_front_of_them": "a web browser showing an article"},
            "questions": {"ability": {"type": "choice", "instructions": "What does the person want the Fox to do about `they_said_to_the_fox`?", "criteria": ABILITIES},
                          "asks_action": {"type": "noul", "instructions": "Is `they_said_to_the_fox` a request for something to be done on the computer?",
                                          "criteria": {"true": "They ask for something to be opened, closed, written, found, shown or done.", "false": "They ask a question, give an opinion, or chat."}}}}
    t = time.monotonic()
    c.request("POST", "/v1/systemone", json.dumps(body), {"Authorization": f"Bearer {key()}", "Content-Type": "application/json"})
    out = json.loads(c.getresponse().read()); ms = (time.monotonic()-t)*1000
    return out["answers"], ms
t0 = time.monotonic()
with cf.ThreadPoolExecutor(16) as ex:
    results = list(ex.map(lambda c: ask(c[0]), CASES))
print(f"all {len(CASES)} in parallel: {(time.monotonic()-t0)*1000:.0f} ms")
right = 0
for (said, want), (a, ms) in zip(CASES, results):
    got = a["ability"]["choice"]; p = a["ability"]["probabilities"][got]; right += got == want
    print(f"{'ok ' if got == want else 'XX '} {ms:4.0f}ms {said!r:55} -> {got} {p:.2f} (want {want}) action={a['asks_action']['noul']}")
print(f"{right}/{len(CASES)} right")
