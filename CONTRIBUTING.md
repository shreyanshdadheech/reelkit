# Contributing to ReelKit

Pull requests are welcome, including very small ones. Fixing a typo in the README is a real contribution.

## Setting up

```bash
git clone https://github.com/<your-username>/reelkit.git
cd reelkit
bash setup.sh          # or setup_windows.bat on Windows
python3 caption.py --help
```

You need Python 3.9 or newer and ffmpeg on your PATH.

## Before you open a pull request

1. Run the script you changed on a real video or script file and paste the output in the PR. A screenshot of the terminal is fine.
2. Keep it to one thing. A PR that fixes one bug gets merged quickly. A PR that fixes four things and refactors the folder structure does not.
3. Do not add a dependency unless the script cannot work without it. Everything here runs offline and installs in one command, and that is the point of the project. If your feature needs a paid API or an account, it does not belong here.
4. Match the existing style: plain functions, no classes unless there is a reason, comments that explain why rather than what.

## What would genuinely help

- **More caption styles.** `_styles.py` is a plain dictionary. Adding one is about ten lines.
- **More free image and video sources** in `images.py` and `broll.py`. The only rule is that it must work with no API key, or with a free key the user can get in a minute.
- **Transliteration for other Indian languages.** `_translit.py` currently handles Devanagari for Hindi. Tamil, Telugu, Bengali, Marathi and Gujarati would all be useful and the structure is there.
- **Linux testing.** The code should work, but nobody has run it end to end on Linux.
- **A GUI.** Several people do not want a terminal. Any approach is fine as long as the scripts stay usable on their own.
- **Speed.** `images.py` downloads sequentially. Making it concurrent would be a good first real contribution.

## Reporting a bug

Open an issue using the bug report template. The two things that matter most are the exact command you ran and the full error, including the ffmpeg output if there is any.

If a caption render fails, run `ffmpeg -filters | grep overlay` and include the result. A surprising number of caption problems turn out to be an ffmpeg build that is missing something.

## Code of conduct

Be decent to people. See [CODE_OF_CONDUCT.md](CODE_OF_CONDUCT.md).

## Licence

By contributing you agree that your contribution is licensed under the MIT licence, the same as the rest of the project.
