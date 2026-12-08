# ReelKit

**Offline command line tools for making short vertical videos. Captions, loudness, stock images, b-roll and a pre-post checker. No API keys, no subscriptions, no cloud.**

![Python](https://img.shields.io/badge/python-3.9%2B-blue)
![Licence](https://img.shields.io/badge/licence-MIT-green)
![Platform](https://img.shields.io/badge/platform-macOS%20%7C%20Windows%20%7C%20Linux-lightgrey)
![No API keys](https://img.shields.io/badge/API%20keys-none-success)

ReelKit is eight small Python scripts for people who make vertical short video (Instagram Reels, YouTube Shorts, TikTok) and edit it themselves. It burns word timed captions, fixes audio loudness to platform spec, finds free stock images and b-roll, and checks a video before it goes out.

Everything runs on your own machine. Nothing is uploaded anywhere. There is no account, no key and nothing to pay for.

---

## What it does

| Tool | What it does | Typical run |
|---|---|---|
| `caption.py` | Transcribes speech and burns captions into the video, in 4 styles | 30 to 90 s |
| `loudness.py` | Fixes audio to -14 LUFS without touching the picture | 3 s |
| `finish.py` | Loudness plus 1080x1920 plus H.264, ready to upload | 10 s |
| `check.py` | Judges a video before posting and says what is wrong | 5 s |
| `images.py` | Reads a script and downloads matching free images, ranked by quality | 1 to 3 min |
| `broll.py` | Finds free video clips and reframes them to vertical | 1 to 3 min |
| `ideas.py` | Pulls today's headlines from 18 free feeds and scores them | 20 s |
| `scriptcheck.py` | Checks a script before you record it: length, hedging, structure | instant |

---

## Why this exists

Most tools for this are paid, cloud based, or both. Captions alone commonly cost a monthly subscription. ReelKit does the repetitive parts locally, for free, in a form you can read and change.

Three design decisions worth knowing about:

**Captions are drawn with Pillow and composited with ffmpeg `overlay`, not with the `ass`, `subtitles` or `drawtext` filters.** Many ffmpeg builds ship without libass and libfreetype, in which case those filters do not exist and the render dies with "No such filter". Compositing with `overlay` works on every ffmpeg build, and produces byte identical output on macOS, Windows and Linux.

**Video quality is preserved.** `loudness.py` stream copies the video (`-c:v copy`), so fixing audio costs zero generations of quality. Caption burning re-encodes at CRF 13, which is visually lossless for upload.

**Hinglish is transliterated, not translated.** Whisper writes Hindi in Devanagari. `_translit.py` converts it to Roman script offline, with syllable aware schwa deletion, so `मैं सीधा F tier में डालता हूँ` becomes `main seedha F tier mein daalta hoon` rather than an English translation.

---

## Install

**macOS**

```bash
git clone https://github.com/shreyanshdadheech/reelkit.git
cd reelkit
bash setup.sh
```

**Windows**

```bat
git clone https://github.com/shreyanshdadheech/reelkit.git
cd reelkit
setup_windows.bat
```

Requirements: Python 3.9 or newer, and ffmpeg on your PATH. The setup script installs the Python packages and tells you if ffmpeg is missing.

Every script explains itself:

```bash
python3 caption.py --help
```

---

## The seven tools

### 1. Captions

```bash
python3 caption.py myreel.mov --roman --style 3
```

Transcribes with Whisper, chunks into readable caption cards, and burns them in. Works on any resolution including 4K.

| Flag | What it does |
|---|---|
| `--style 1..4` | Caption look. See below |
| `--pos 0.30` | Height, as a fraction from the bottom. Also accepts `bottom`, `low`, `middle`, `high`, `top` |
| `--roman` | Hinglish in Roman letters instead of Devanagari |
| `--english` | Translate to English |
| `--device cuda` | Use an NVIDIA GPU |
| `--device mlx` | Use Apple silicon GPU via Metal |
| `--model` | Whisper model size, default `medium` |
| `--words N` | Words per caption card |
| `--crf 13` | Encode quality, lower is better |
| `--no-burn` | Write `.srt` and `.ass` only, do not touch the video |
| `--font`, `--size` | Override the font file and size |

**Caption styles**

```
--style 1   small white text on a grey pill
--style 2   yellow pill, black text
--style 3   large white text, thick black outline   (default)
--style 4   white text on a solid dark box, never disappears into the background
```

See them all with `python3 caption.py --list-styles`.

### 2. Loudness

```bash
python3 loudness.py myreel.mov
```

Measures with EBU R128 and applies a two pass `loudnorm` to -14 LUFS, which is what Instagram, YouTube and TikTok normalise to. The video stream is copied, not re-encoded, so the picture is untouched. Quiet audio is the single most common reason a good video underperforms.

### 3. Finish

```bash
python3 finish.py myreel.mov
```

Loudness, 1080x1920, H.264, AAC. One command from a 4K phone file to an upload ready MP4.

### 4. Check before posting

```bash
python3 check.py myreel_FINAL.mp4
```

Reports duration, resolution, file size, loudness, how long before the first visual change, the longest still stretch, the number of visual changes and the longest silence. Writes contact sheets of the opening and ending frames so you can see what a viewer sees first and last.

### 5. Images for a script

```bash
python3 images.py myscript.md --render --cutout
```

Reads a plain markdown script, works out what each line needs on screen, then searches **Wikimedia Commons, Openverse, NASA Images and the Internet Archive**, downloads candidates in bulk and ranks them on sharpness, detail, contrast, colourfulness and how clean the background is. Writes a `<name>_images/` folder with `INDEX.md` and `CREDITS.md`.

`--render` biases ranking towards clean product render style images. `--cutout` also writes background removed versions. `--terms "exact thing"` overrides the search words.

When a line has nothing worth showing, it says so rather than inventing a picture.

### 6. B-roll

```bash
python3 broll.py myscript.md --seconds 6
```

Finds freely licensed video from NASA, the Internet Archive and Wikimedia, trims it and reframes to 1080x1920.

### 7. Ideas

```bash
python3 ideas.py
```

Pulls headlines from 18 free RSS and Atom feeds, deduplicates near identical stories, and scores each on whether there is a real object, a widely known name, a number, or a first. Written with stdlib `xml.etree`, so there is no feedparser dependency.

---

## A normal day

```bash
python3 ideas.py                          # pick something
python3 images.py script.md --render      # get the pictures
python3 broll.py script.md                # get the clips
                                          # shoot and cut it yourself
python3 caption.py cut.mov --roman        # burn the captions
python3 finish.py cut_captioned.mp4       # make it upload ready
python3 check.py cut_captioned_FINAL.mp4  # last look before posting
```

---

## GPU support

| Machine | Flag | Backend |
|---|---|---|
| NVIDIA, for example RTX 3060 12GB | `--device cuda` | faster-whisper on CTranslate2 |
| Apple silicon | `--device mlx` | mlx-whisper on Metal |
| Anything else | `--device cpu` | faster-whisper on CPU |
| Auto detect | `--device auto` | default |

Tested on an RTX 3060 12GB class card and on Apple silicon.

---

## Optional: better search words

If [Ollama](https://ollama.com) is running locally, `images.py` and `ideas.py` use it to pick better search terms and sharper hooks. This is entirely optional. Without it they fall back to built in heuristics and still work. No cloud model is ever called.

---

## Contributing

Pull requests are welcome, including small ones. See [CONTRIBUTING.md](CONTRIBUTING.md) for how to set up and what is worth working on. Good first issues are labelled.

Things that would genuinely help: more caption styles, more free image and video sources, better transliteration for languages other than Hindi, Linux testing, and a GUI.

---

## Licence

MIT. See [LICENSE](LICENSE).

Bundled fonts are SIL Open Font Licence 1.1 and their licence texts are included in [`fonts/licenses/`](fonts/licenses). See [fonts/README.md](fonts/README.md).

---

## Keywords

instagram reels captions python, youtube shorts captions, burn subtitles into video ffmpeg, whisper captions offline, faster-whisper cuda, mlx-whisper apple silicon, hinglish transliteration, devanagari to roman transliteration python, hindi subtitles reels, audio loudness normalization -14 LUFS, EBU R128 loudnorm ffmpeg, free stock images api no key, wikimedia commons image search script, openverse api python, nasa images api, public domain b-roll, vertical video 1080x1920, short form video automation, offline video editing tools, no subscription caption tool, reel editing toolkit
