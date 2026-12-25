# ascii-eye

*can a robot have psychosis?*

An eye made of text characters. It follows your mouse and blinks when you click.

![The eye following the mouse while its colours, characters and pupil are changed in the options menu](demo.gif)

Everything is drawn by code, with no image files behind it.

## Run it

You need Python 3.

```
pip install -r requirements.txt
python ascii_eye.py
```

## Controls

| Input | What it does |
|---|---|
| Move the mouse | The eye follows it |
| Left click | Blink |
| Right click or `M` | Open the options menu |
| `F` | Fullscreen |
| `Esc` | Quit |

Following the mouse outside the window only works on Windows.

## Options

Pick the eye colour, the skin colour and the characters it is drawn with (mixed, binary, symbols, letters or blocks).
Sliders change the pupil, iris, brightness, skin, speed, blinking, glitches and character size.
**Randomize** picks a new look for you. Your choices are remembered in `settings.json`.

For smaller characters and more detail: `python ascii_eye.py --cell 4`

## Credits

Made by [alpharou9](https://github.com/alpharou9). Inspired by the ASCII eyes of larpmde and noah.tech on TikTok.
