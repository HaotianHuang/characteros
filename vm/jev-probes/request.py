"""Jev routing what they say to the Fox (chard/questions.request_questions), on phrasings the
regular expressions in daemon.wants_done do not catch: which would be done at once."""
import sys, concurrent.futures as cf
sys.path.insert(0, "."); sys.path.insert(0, "vm")
from importlib import import_module
import os; os.environ.setdefault("TYPESAFE_API_KEY", import_module("try-jev").key())
from chard.jev import Jev
from chard import questions as Q
SAID = ["make this page go away", "I'm done with this tab", "lose all these windows", "bin everything on screen",
        "can I get the files thing up", "bring up a terminal please", "where do I go to rename this?", "what's this about?",
        "show me how to export this as pdf", "add a sentence to finish my paragraph", "kill this window", "this page is boring"]
j = Jev(); j.warm()
def ask(said):
    return j.ask({"they_said_to_the_fox": said, "in_front_of_them": "a web page: On Exactitude in Science"}, Q.request_questions())
with cf.ThreadPoolExecutor(12) as ex:
    res = list(ex.map(ask, SAID))
for said, a in zip(SAID, res):
    ab, p = a.choice("ability"); cw = a.choice("close_what"); ow = a.choice("open_what")
    act = "DO " if p >= Q.ROUTE_SURE and ab in ("close", "open_program", "write_line") else "   "
    print(f"{act}{a.ms:4.0f}ms {said!r:45} {ab}:{p:.2f}  close={cw[0]}:{cw[1]:.2f} open={ow[0]}:{ow[1]:.2f}")
