"""Jev on whether what someone said to the Fox tells it what they mean to get done (a goal to keep
them to), and whether it asks for anything: the companion Nouls to the ability Choice."""
import json, sys, time, concurrent.futures as cf
sys.path.insert(0, "."); sys.path.insert(0, "vm")
from importlib import import_module
import os; os.environ.setdefault("TYPESAFE_API_KEY", import_module("try-jev").key())
from chard import jev as J, questions as Q
CASES = [("gotta get these slides done before lunch", True), ("today I need to finish chapter 3", True),
         ("ok, tax return this morning, no excuses", True), ("I'm writing the grant application", True),
         ("the plan is to clear my inbox then do the budget", True), ("focus: thesis intro", True),
         ("I need to finish my essay, any tips?", False), ("what do you make of this?", False),
         ("close all this stuff", False), ("remind me to call mum at 5", False), ("lol", False),
         ("can you help me write the grant", False), ("I'm so tired today", False), ("I finished the slides!", False),
         ("open the airbnb listings in kyoto", False), ("I should probably eat something", False)]
jev = J.connect()
def one(case):
    a = jev.ask({"they_said_to_the_fox": case[0], "in_front_of_them": "a web browser showing an article"}, Q.request_questions(), purpose="probe")
    return case, a
t0 = time.monotonic()
with cf.ThreadPoolExecutor(16) as ex:
    rows = list(ex.map(one, CASES))
print(f"{len(CASES)} in parallel: {(time.monotonic() - t0) * 1000:.0f} ms")
for (said, want), a in rows:
    ab = a.choice("ability")
    print(f"{'GOAL' if want else '    '}  {said[:48]:<48} ability {ab[0]:<12} {ab[1]:.2f}  goal {a.yes('states_a_goal') or 0:.2f}  "
          f"asks {a.yes('asks_a_question') or 0:.2f}  -> {'goal' if Q.is_goal(a) else '-'}")
