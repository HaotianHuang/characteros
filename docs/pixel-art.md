# Pixel art, drawn in code

[← All docs](README.md)

The Fox and the Owl are not pictures at all. `shell/liveart.py` draws them afresh for every
frame from a few soft shapes on a 64 by 48 grid, with hard edges and a dark outline, so a
chest rises, a tail sways, ears twitch, eyes blink and legs keep step with the ground they
cover, and it is still crisp pixel art. The Fox is the fox of Desktop Fox (the same shapes
and poses, by the same author); the Owl is drawn the same way. `"live": "fox"` in a pack's
`body` asks for it; a pack without it shows the sprites in its folder, which is also what
happens where numpy is missing. `python3 -m shell.liveart sheet.png` draws every pose.

The other characters are sprites drawn by code, so they cost nothing and every frame is the same creature.
`art/quadruped.py` is one four-legged skeleton with species (fox, cat, bunny, pup) as small
configs; `art/pixel_owl.py` is the Teacher.

```bash
python3 art/draw.py --sheet                                  # redraw every shipped character
python3 art/draw.py make moss --species cat --fur '#6f8f5a'  # sprites for a new creature
```
