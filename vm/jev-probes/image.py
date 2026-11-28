"""Jev on a screenshot: can it find things for the Fox's cursor, and say what covers what?"""
import base64, http.client, json, sys, time, uuid
sys.path.insert(0, "vm"); from importlib import import_module
key = import_module("try-jev").key
png = open(sys.argv[1], "rb").read()
ref = f"shot-{uuid.uuid4()}"
body = {"model": "jev-latest", "state": {"screen": ref},
        "assets": {ref: {"type": "image", "format": "png", "data_base64": base64.b64encode(png).decode()}},
        "questions": {
            "title": {"type": "box", "instructions": "Where is the big heading of the article in `screen`?"},
            "close_tab": {"type": "box", "instructions": "Where is the small cross that closes the browser tab in `screen`?"},
            "fox": {"type": "box", "instructions": "Where is the pixel-art fox in `screen`?"},
            "bubble_covers": {"type": "noul", "instructions": "Does a speech bubble in `screen` cover part of the article text?"},
            "app": {"type": "choice", "instructions": "Which kind of program fills most of `screen`?",
                    "criteria": {"web_browser": "A web browser showing a page.", "text_editor": "A writing or code editor.",
                                 "file_manager": "A file browser.", "terminal": "A command-line terminal.", "video": "A video player."}}}}
c = http.client.HTTPSConnection("api.typesafe.ai", timeout=20)
for i in range(2):
    t = time.monotonic()
    c.request("POST", "/v1/systemone", json.dumps(body), {"Authorization": f"Bearer {key()}",
              "Content-Type": "application/json", "TypeSafe-Danger-Zone-Images": "true"})
    r = c.getresponse(); d = r.read()
    print(f"{(time.monotonic()-t)*1000:.0f} ms, status {r.status}, {len(png)//1024} KB png")
out = json.loads(d)
W, H = 1280, 720
for k, a in out.get("answers", {}).items():
    if a["type"] == "box":
        b = a["box"]; print(k, {s: round(v, 3) for s, v in b.items()}, "px:", int(b["left"]*W), int(b["top"]*H), int(b["right"]*W), int(b["bottom"]*H), "conf", a.get("confidence"))
    else:
        print(k, {x: y for x, y in a.items() if x != "type"})
print(out.get("usage") or d[:400])
