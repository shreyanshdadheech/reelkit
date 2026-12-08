#!/usr/bin/env python3
"""
md2doc.py  -  turn a markdown file into something readable in Google Docs, Word
              or anywhere else. No internet, no account.

    python3 md2doc.py scripts/my-script.md
        writes my-script.html and my-script.rtf next to it

    python3 md2doc.py scripts/my-script.md --clipboard
        also puts it on the clipboard as FORMATTED text (Mac only), so you can
        open a Google Doc, press Cmd+A then Cmd+V and it pastes with real
        headings, bold and tables instead of showing ## and ** everywhere

    python3 md2doc.py scripts/my-script.md --docx
        also writes a .docx you can upload to Google Drive

Why this exists: pasting raw markdown into Google Docs shows you the symbols,
not the formatting, and Docs only converts markdown on paste if you install a
browser extension. This does it without any of that.
"""

import argparse
import html as html_mod
import os
import re
import subprocess
import sys

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
from _common import IS_MAC, banner, die, ok, run, say, step, warn

CSS = """
body { font-family: Helvetica, Arial, sans-serif; font-size: 11pt;
       line-height: 1.45; color: #111111; }
h1 { font-size: 22pt; margin: 22pt 0 8pt 0; }
h2 { font-size: 16pt; margin: 18pt 0 6pt 0; }
h3 { font-size: 13pt; margin: 14pt 0 4pt 0; }
h4 { font-size: 11pt; margin: 12pt 0 4pt 0; }
p  { margin: 0 0 8pt 0; }
li { margin: 0 0 4pt 0; }
blockquote { margin: 8pt 0 8pt 16pt; padding-left: 10pt;
             border-left: 3px solid #999999; color: #333333; }
table { border-collapse: collapse; margin: 10pt 0; width: 100%; }
th, td { border: 1px solid #999999; padding: 5pt 7pt;
         font-size: 10pt; text-align: left; vertical-align: top; }
th { background-color: #eeeeee; font-weight: bold; }
code { font-family: Menlo, Consolas, monospace; font-size: 10pt;
       background-color: #f2f2f2; }
pre  { font-family: Menlo, Consolas, monospace; font-size: 9.5pt;
       background-color: #f2f2f2; padding: 8pt; margin: 8pt 0; }
hr { border: none; border-top: 1px solid #bbbbbb; margin: 16pt 0; }
"""


def inline(text):
    """Bold, italic, code and links, inside a line of text."""
    text = html_mod.escape(text, quote=False)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*\*(.+?)\*\*\*", r"<strong><em>\1</em></strong>", text)
    text = re.sub(r"\*\*(.+?)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<![\w*])\*([^*\n]+)\*(?![\w*])", r"<em>\1</em>", text)
    text = re.sub(r"(?<![\w_])__(.+?)__(?![\w_])", r"<strong>\1</strong>", text)
    text = re.sub(r"\[([^\]]+)\]\(([^)]+)\)", r'<a href="\2">\1</a>', text)
    return text


def split_row(line):
    line = line.strip()
    if line.startswith("|"):
        line = line[1:]
    if line.endswith("|"):
        line = line[:-1]
    return [c.strip() for c in line.split("|")]


def is_divider(line):
    return bool(re.match(r"^\s*\|?[\s:\-|]+\|?\s*$", line)) and "-" in line


def convert(md):
    out = []
    lines = md.replace("\r\n", "\n").split("\n")
    i, n = 0, len(lines)
    para, in_code = [], False

    def flush():
        # Join the lines BEFORE formatting, otherwise a **bold** that runs over
        # a line break never closes and the stars show up in the document.
        if para:
            joined = "\u0000".join(para)
            out.append("<p>" + inline(joined).replace("\u0000", "<br>") + "</p>")
            para.clear()

    while i < n:
        line = lines[i]

        if line.strip().startswith("```"):
            flush()
            i += 1
            buf = []
            while i < n and not lines[i].strip().startswith("```"):
                buf.append(html_mod.escape(lines[i]))
                i += 1
            i += 1
            out.append("<pre>" + "\n".join(buf) + "</pre>")
            continue

        if not line.strip():
            flush()
            i += 1
            continue

        if re.match(r"^\s*(---+|\*\*\*+|___+)\s*$", line):
            flush()
            out.append("<hr>")
            i += 1
            continue

        m = re.match(r"^(#{1,6})\s+(.*)$", line)
        if m:
            flush()
            lvl = min(len(m.group(1)), 4)
            out.append(f"<h{lvl}>{inline(m.group(2).strip())}</h{lvl}>")
            i += 1
            continue

        # table: a pipe row followed by a dashed divider
        if line.strip().startswith("|") and i + 1 < n and is_divider(lines[i + 1]):
            flush()
            head = split_row(line)
            i += 2
            rows = []
            while i < n and lines[i].strip().startswith("|"):
                rows.append(split_row(lines[i]))
                i += 1
            t = ["<table><tr>"]
            t += [f"<th>{inline(c)}</th>" for c in head]
            t.append("</tr>")
            for r in rows:
                r += [""] * (len(head) - len(r))
                t.append("<tr>" + "".join(f"<td>{inline(c)}</td>"
                                          for c in r[:len(head)]) + "</tr>")
            t.append("</table>")
            out.append("".join(t))
            continue

        if line.strip().startswith(">"):
            flush()
            buf = []
            while i < n and lines[i].strip().startswith(">"):
                buf.append(re.sub(r"^\s*>\s?", "", lines[i]))
                i += 1
            inner = convert("\n".join(buf)) if any(b.strip() for b in buf) else ""
            out.append(f"<blockquote>{inner}</blockquote>")
            continue

        for pat, tag, grp in ((r"^\s*([-*+])\s+(.*)$", "ul", 2),
                              (r"^\s*\d+[.)]\s+(.*)$", "ol", 1)):
            if not re.match(pat, line):
                continue
            flush()
            items, cur = [], None
            while i < n:
                mm = re.match(pat, lines[i])
                if mm:
                    if cur is not None:
                        items.append(cur)
                    cur = mm.group(grp).strip()
                    i += 1
                    continue
                nxt = lines[i]
                # a wrapped line belongs to the bullet above it, it is not a
                # new paragraph. Without this the second line escapes the bullet.
                if (cur is not None and nxt.strip()
                        and not re.match(r"^\s*(#{1,6}\s|>|\||```|---|\*\*\*)", nxt)
                        and not re.match(r"^\s*([-*+]|\d+[.)])\s", nxt)):
                    cur += " " + nxt.strip()
                    i += 1
                    continue
                break
            if cur is not None:
                items.append(cur)
            out.append(f"<{tag}>" +
                       "".join(f"<li>{inline(x)}</li>" for x in items) +
                       f"</{tag}>")
            break
        else:
            para.append(line.strip())
            i += 1
        continue

    flush()
    return "\n".join(out)


def to_clipboard_html(body_html):
    """
    Put the content on the clipboard as HTML.

    This is the flavour Chrome and Google Docs actually read. RTF does not work:
    Docs ignores it and you get plain text with the markdown symbols still in it.
    We send plain semantic tags with no CSS, so Docs maps h1 to its own Heading 1
    and the document looks native rather than pasted.
    """
    hexed = body_html.encode("utf-8").hex().upper()
    script = f"set the clipboard to \u00abdata HTML{hexed}\u00bb"
    _, rc = run(["osascript", "-e", script])
    return rc == 0


def to_clipboard_rtf(rtf_path):
    """Put FORMATTED text on the Mac clipboard, not the raw symbols."""
    script = (f'set the clipboard to (read (POSIX file "{rtf_path}") '
              f'as \u00abclass RTF \u00bb)')
    _, rc = run(["osascript", "-e", script])
    return rc == 0


def main():
    ap = argparse.ArgumentParser(description="Markdown to something readable.")
    ap.add_argument("markdown")
    ap.add_argument("--clipboard", action="store_true",
                    help="put it on the clipboard as formatted text (Mac)")
    ap.add_argument("--gdocs", action="store_true",
                    help="put it on the clipboard as HTML, ready to paste "
                         "straight into a Google Doc with real headings")
    ap.add_argument("--docx", action="store_true", help="also write a .docx")
    ap.add_argument("--out", default=None)
    a = ap.parse_args()

    if not os.path.isfile(a.markdown):
        die(f"No such file:\n  {a.markdown}")

    with open(a.markdown, encoding="utf-8") as f:
        md = f.read()

    stem = os.path.splitext(os.path.abspath(a.out or a.markdown))[0]
    title = html_mod.escape(os.path.basename(stem))
    body = convert(md)
    page = (f"<!DOCTYPE html><html><head><meta charset='utf-8'>"
            f"<title>{title}</title><style>{CSS}</style></head>"
            f"<body>{body}</body></html>")

    banner(f"Formatting: {os.path.basename(a.markdown)}")
    html_path = stem + ".html"
    with open(html_path, "w", encoding="utf-8") as f:
        f.write(page)
    ok(f"wrote {os.path.basename(html_path)}")

    rtf_path = stem + ".rtf"
    _, rc = run(["textutil", "-convert", "rtf", "-output", rtf_path, html_path])
    have_rtf = rc == 0 and os.path.exists(rtf_path)
    if have_rtf:
        ok(f"wrote {os.path.basename(rtf_path)}")
    elif IS_MAC:
        warn("could not make the .rtf")

    if a.docx:
        docx_path = stem + ".docx"
        _, rc = run(["textutil", "-convert", "docx", "-output", docx_path,
                     html_path])
        if rc == 0 and os.path.exists(docx_path):
            ok(f"wrote {os.path.basename(docx_path)}")
        else:
            warn("could not make the .docx")

    if a.gdocs:
        if not IS_MAC:
            warn("--gdocs only works on a Mac")
        elif to_clipboard_html(body):
            ok("HTML is on your clipboard, ready for Google Docs")
        else:
            warn("could not put the HTML on the clipboard")

    if a.clipboard:
        if not IS_MAC:
            warn("--clipboard only works on a Mac")
        elif have_rtf and to_clipboard_rtf(rtf_path):
            ok("formatted text is on your clipboard")
            say("")
            say("  Now open the Google Doc, click in it, press Cmd+A, then Cmd+V.")
            say("  It will paste with real headings, bold and tables.")
        else:
            warn("could not put it on the clipboard")

    say("")


if __name__ == "__main__":
    main()
