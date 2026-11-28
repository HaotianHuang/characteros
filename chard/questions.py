"""Every question the Fox asks Jev, and the thresholds its code reads them by, in one place.

Each question asks for one judgment a person could make at a glance about what the Fox can see.
What the Fox *does* with the answers is decided in code (glance.py), never by a question: so
there is no "should the Fox react?" here, only "is this page about their goal?" and the like.

Edit the wording here, then run `python3 vm/jev-probes/glance.py` in the VM to see the answers
on the probe pages change.
"""

YES = 0.7   # a Noul above this reads as yes
NO = 0.3    # below this as no; between the two, the page does not settle it

# What the person is doing on a page: what the Fox's body does about it follows from this.
ACTIVITY = {
    "reading_to_learn": "Reading an article, paper, documentation or tutorial to understand something.",
    "writing": "Writing or editing their own document, code, email or post.",
    "watching": "Watching a video, film or stream.",
    "listening": "Listening to music or a podcast.",
    "shopping": "Looking at products, prices or bookings to buy.",
    "socialising": "Reading or writing messages, feeds, posts or comments among other people.",
    "searching": "Looking at a list of search results.",
    "chores": "Doing a chore: a form, settings, a bill, an account, email triage.",
    "playing": "Playing a game.",
}

# How what is on the page feels: the Fox's face follows it.
TONE = {
    "light": "Cheerful, funny or playful.",
    "neutral": "Plain and matter-of-fact.",
    "heavy": "Sad, worrying or grim: bad news, illness, loss, disaster.",
    "heated": "Angry or quarrelsome: an argument, an outrage, a fight in the comments.",
}

INTEREST_LEVELS = [
    "Routine: a page nobody would remark on.",
    "Mildly interesting: a curious friend might glance over.",
    "Interesting: a curious friend would want to say something about it.",
    "Fascinating: a curious friend would lean in at once.",
]


def page_questions(has_goal: bool, has_interests: bool) -> dict:
    """The questions about a page that has just come in front of them (a new tab, a new page,
    a switch to another tab). Asked all at once; code reads the ones it needs (fan-out)."""
    q = {
        "activity": {"type": "choice", "instructions": "What is the person doing on `page`?", "criteria": ACTIVITY},
        "private": {"type": "noul",
                    "instructions": "Is `page` private to the person: their bank or money, health records, "
                                    "passwords or login, or their private messages?",
                    "criteria": {"true": "A bank account, medical record, password or sign-in form, or a private inbox or chat.",
                                 "false": "A public article, shop, video, search, document or feed."}},
        "broken": {"type": "noul", "instructions": "Does `page` show an error: not found, failed to load, or something went wrong?"},
        "tone": {"type": "choice", "instructions": "How does what is on `page` feel?", "criteria": TONE},
        "interest": {"type": "score", "instructions": "How interesting would a curious, well-read friend find `page`?",
                     "criteria": INTEREST_LEVELS},
        "pastime": {"type": "noul", "instructions": "Is `page` entertainment: something read or watched for fun, not for work or study?",
                    "criteria": {"true": "Entertainment, gossip, games, sport, memes, a fun video or feed.",
                                 "false": "Work, study, news to stay informed, reference, tools or chores."}},
    }
    if has_goal:
        q["on_goal"] = {"type": "noul", "instructions": "Is `page` about what the person says they are `working_on`?"}
    if has_interests:
        q["their_interest"] = {"type": "noul", "instructions": "Is `page` about one of `their_interests`?"}
    return q


# What someone said to the Fox: which of its abilities they want. Code then does it, or hands the
# words to Claude when it is talk, or when the answer is unsure.
ABILITIES = {
    "talk": "Answer in words: a question about ideas, an opinion, small talk, or what they think of something.",
    "point": "Point at one button, link, menu or bit of text on their screen so they can find it.",
    "show": "Show them, step by step on the screen, how to do something in a program.",
    "do_for_them": "Do a task in a program or website for them, with its own cursor, while they watch.",
    "open_page": "Open a web page or a search for something they want to see.",
    "open_program": "Open one of the computer's programs: the browser, the writing program, files, the notebook or a terminal.",
    "close": "Close a window or tab or everything that is open.",
    "write_line": "Write just the next sentence of what they are writing, once.",
    "write_together": "Write alongside them, at the same time: take on a part of what they are writing (a section, a paragraph, "
                      "an argument) and keep writing it while they write theirs.",
    "look_up": "Go away and read around a question, then come back with what it found.",
    "remind": "Bring something back to them at a later time.",
    "set_goal": "Note down what they say they are meant to be working on.",
}

ROUTE_SURE = 0.75   # an ability at least this likely is done at once (close, open a program, write a line);
#                     below it, or for anything else, the request goes to Claude as before, with the ability as a hint
DEED_SURE = 0.6     # how sure it must be of *which* window or program, as well
ALL_SURE = 0.8      # ...and surer still before it shuts everything they have open


def request_questions() -> dict:
    return {
        "ability": {"type": "choice", "instructions": "What does the person want the Fox to do about `they_said_to_the_fox`?",
                    "criteria": ABILITIES},
        "close_what": {"type": "choice", "instructions": "What do they want closed?",
                       "criteria": {"close windows": "Everything that is open.", "close window": "The window in front.",
                                    "close tab": "The browser tab in front."}},
        "open_what": {"type": "choice", "instructions": "Which program do they want opened?",
                      "criteria": {"open web": "The web browser, or a web page.", "open write": "The writing program.",
                                   "open files": "The file browser.", "open notebook": "The notebook they keep with the Fox.",
                                   "open terminal": "A command-line terminal."}},
        "names_a_page": {"type": "noul", "instructions": "Does `they_said_to_the_fox` name a website, page or thing to look at on the web?"},
        # (the companions to "set_goal", which on its own is seldom sure: a goal is a statement, and asks for nothing)
        "states_a_goal": {"type": "noul",
                          "instructions": "Does `they_said_to_the_fox` say what the person means to get done or work on, now or today?",
                          "criteria": {"true": "A task or piece of work they intend to do: 'finish chapter 3 today', 'slides before lunch'.",
                                       "false": "A question, a request, a feeling, something already done, or chat."}},
        "asks_a_question": {"type": "noul", "instructions": "Does `they_said_to_the_fox` ask a question or ask for advice?"},
    }


DEEDS = ("point", "show", "do_for_them", "open_page", "open_program", "close", "look_up", "remind")


def is_goal(answers) -> bool:
    """They told the Fox what they mean to get done, and asked it nothing: a goal to keep them to.
    ("I need to finish my essay, any tips?" is a question, for a turn; "remind me to call mum at 5",
    a thing to do.)"""
    ability, sure = answers.choice("ability")
    if ability == "set_goal" and sure >= ROUTE_SURE:
        return True
    return (answers.yes("states_a_goal") or 0) >= YES and (answers.yes("asks_a_question") or 1) <= NO \
        and not (ability in DEEDS and sure >= ROUTE_SURE)


def held_questions(has_interests: bool) -> dict:
    """The questions about something that held them in a page (a post they stayed on, a clip they
    watched round again): how it feels, and whether it is the kind of thing they love."""
    q = {
        "tone": {"type": "choice", "instructions": "How does `what_held_them` feel?", "criteria": TONE},
        "funny": {"type": "noul", "instructions": "Is `what_held_them` meant to make people laugh?",
                  "criteria": {"true": "A joke, a meme, a funny clip or a witty remark.",
                               "false": "News, an opinion, information, an advert or an ordinary update."}},
        "interest": {"type": "score", "instructions": "How interesting would a curious, well-read friend find `what_held_them`?",
                     "criteria": INTEREST_LEVELS},
    }
    if has_interests:
        q["their_interest"] = {"type": "noul", "instructions": "Is `what_held_them` about one of `their_interests`?"}
    return q
