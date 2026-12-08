"""
The caption styles. Four of them, picked with --style 1 / 2 / 3 / 4.

Every number here was measured off real reels, not guessed. The sources are
studio/refs_layout/FORMAT-SPEC.md and T7/WTFastEDITS/02_measurements/.

  1  varun    small, quiet, white on a soft grey pill. Format A, Varun Mayya.
  2  sajal    the yellow pill with black type. Format B, Sajal Goel.
  3  bold     big heavy white with a thick black outline. Your own old look,
              the one the quantum reel used.
  4  always   white on a near solid dark box, plus a thin outline.
              This is the fancy one, fixed so the words can NEVER disappear
              into the background.

size_div : caption height = video height / size_div. Bigger number = smaller text.
pos      : how far up from the bottom, 0.30 means 30 percent up the frame.
"""

STYLES = {
    "1": {
        "name": "varun", "font": "Inter-Variable.ttf",
        "size_div": 46, "pos": 0.26, "words": 3, "upper": False,
        "fill": (255, 255, 255, 255),
        "box": True, "box_fill": (58, 58, 58, 205), "radius_div": 3.5,
        "pad_div": 3.0, "stroke_div": 0, "stroke_fill": (0, 0, 0, 255),
        "note": "small white on a grey pill, measured off Varun Mayya",
    },
    "2": {
        "name": "sajal", "font": "Poppins-SemiBold.ttf",
        "size_div": 38, "pos": 0.30, "words": 4, "upper": False,
        "fill": (17, 17, 17, 255),
        "box": True, "box_fill": (251, 243, 0, 255), "radius_div": 2.6,
        "pad_div": 2.2, "stroke_div": 0, "stroke_fill": (0, 0, 0, 255),
        "note": "the #FBF300 yellow pill with black type, measured off Sajal Goel",
    },
    "3": {
        "name": "bold", "font": "Anton-Regular.ttf",
        "size_div": 20, "pos": 0.30, "words": 3, "upper": True,
        "fill": (255, 255, 255, 255),
        "box": False, "box_fill": None, "radius_div": 4.0,
        "pad_div": 4.0, "stroke_div": 9, "stroke_fill": (0, 0, 0, 255),
        "note": "big heavy white with a thick black outline, your old viral look",
    },
    "4": {
        "name": "always", "font": "Poppins-SemiBold.ttf",
        "size_div": 26, "pos": 0.28, "words": 3, "upper": False,
        "fill": (255, 255, 255, 255),
        "box": True, "box_fill": (10, 10, 10, 229), "radius_div": 4.0,
        "pad_div": 2.6, "stroke_div": 16, "stroke_fill": (0, 0, 0, 255),
        "note": "white on a near solid dark box AND an outline, never disappears",
    },
}

ALIASES = {"varun": "1", "a": "1",
           "sajal": "2", "b": "2", "yellow": "2",
           "bold": "3", "original": "3", "quantum": "3",
           "always": "4", "fancy": "4", "box": "4"}


def get_style(key):
    key = str(key or "3").strip().lower()
    key = ALIASES.get(key, key)
    if key not in STYLES:
        raise KeyError(key)
    return dict(STYLES[key])


def list_styles():
    lines = []
    for k, s in STYLES.items():
        lines.append(f"  {k}  {s['name']:<8} {s['note']}")
    return "\n".join(lines)
