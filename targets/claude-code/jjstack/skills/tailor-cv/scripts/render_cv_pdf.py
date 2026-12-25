#!/usr/bin/env python3
"""Render a Markdown CV into a clean, single-page Letter PDF using headless Chrome/Chromium."""

import argparse
import html
import pathlib
import re
import shutil
import subprocess
import sys
import tempfile

CHROME_CANDIDATES = [
    "/Applications/Google Chrome.app/Contents/MacOS/Google Chrome",
    "/Applications/Brave Browser.app/Contents/MacOS/Brave Browser",
    "/Applications/Microsoft Edge.app/Contents/MacOS/Microsoft Edge",
    "google-chrome",
    "google-chrome-stable",
    "chromium",
    "chromium-browser",
]


def find_chrome() -> str | None:
    for candidate in CHROME_CANDIDATES:
        if pathlib.Path(candidate).is_file():
            return candidate
        found = shutil.which(candidate)
        if found:
            return found
    return None


def inline_md(text: str) -> str:
    text = html.escape(text)
    text = re.sub(
        r"\[([^\]]+)\]\((https?://[^)]+)\)",
        r'<a href="\2">\1</a>',
        text,
    )
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    text = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", text)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    return text


def render_markdown(md_text: str) -> str:
    lines = md_text.splitlines()
    out = []
    in_ul = False
    i = 0

    def close_ul() -> None:
        nonlocal in_ul
        if in_ul:
            out.append("</ul>")
            in_ul = False

    while i < len(lines):
        line = lines[i].strip()
        if not line:
            close_ul()
            i += 1
            continue
        if line == "---":
            close_ul()
            i += 1
            continue
        if line.startswith("### "):
            close_ul()
            title_html = inline_md(line[4:])
            if i + 1 < len(lines):
                nxt = lines[i + 1].strip()
                if nxt.startswith("*") and nxt.endswith("*") and not nxt.startswith("**"):
                    meta_html = inline_md(nxt[1:-1])
                    out.append(
                        f'<div class="entry-head"><h3>{title_html}</h3>'
                        f'<span class="meta">{meta_html}</span></div>'
                    )
                    i += 2
                    continue
            out.append(f"<h3>{title_html}</h3>")
        elif line.startswith("## "):
            close_ul()
            out.append(f"<h2>{inline_md(line[3:])}</h2>")
        elif line.startswith("# "):
            close_ul()
            out.append(f"<h1>{inline_md(line[2:])}</h1>")
        elif line.startswith("- "):
            if not in_ul:
                out.append("<ul>")
                in_ul = True
            out.append(f"<li>{inline_md(line[2:])}</li>")
        else:
            close_ul()
            out.append(f"<p>{inline_md(line)}</p>")
        i += 1

    close_ul()
    return "\n".join(out)


HTML_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <title>{title}</title>
  <style>
    @page {{
      size: letter;
      margin: {margin};
    }}
    * {{
      box-sizing: border-box;
      -webkit-print-color-adjust: exact;
      print-color-adjust: exact;
    }}
    body {{
      margin: 0;
      padding: 0;
      color: #1a1a1a;
      background: #ffffff;
      font-family: -apple-system, BlinkMacSystemFont, "Helvetica Neue", Arial, sans-serif;
      font-size: {font_size};
      line-height: 1.33;
      hyphens: none;
    }}
    h1 {{
      margin: 0 0 2px 0;
      font-size: 19pt;
      font-weight: 700;
      letter-spacing: -0.02em;
      color: #111827;
    }}
    h1 + p {{
      margin: 0 0 3px 0;
      font-size: 10pt;
      color: #b91c1c;
    }}
    h1 + p + p {{
      margin: 0 0 8px 0;
      font-size: 8.2pt;
      color: #4b5563;
      white-space: nowrap;
    }}
    h2 {{
      margin: 10px 0 5px 0;
      padding-bottom: 2px;
      font-size: 9.4pt;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: #b91c1c;
      border-bottom: 1.25px solid #e5e7eb;
    }}
    .entry-head {{
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      gap: 12px;
      margin: 7px 0 2px 0;
    }}
    .entry-head h3 {{ margin: 0; }}
    .entry-head .meta {{
      font-size: 8.3pt;
      color: #4b5563;
      font-style: italic;
      white-space: nowrap;
    }}
    h3 {{
      margin: 7px 0 2px 0;
      font-size: 9.6pt;
      font-weight: 700;
      color: #111827;
    }}
    p {{ margin: 3px 0; }}
    ul {{ margin: 2px 0 5px 0; padding-left: 15px; }}
    li {{ margin: 2.5px 0; }}
    a {{ color: #1d4ed8; text-decoration: none; }}
    code {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      font-size: 8pt;
      background: #f3f4f6;
      padding: 0.5px 3px;
      border-radius: 2px;
      color: #111827;
    }}
  </style>
</head>
<body>
  {body}
</body>
</html>
"""


def main() -> int:
    parser = argparse.ArgumentParser(description="Render a Markdown CV to a 1-page Letter PDF.")
    parser.add_argument("input_md", type=pathlib.Path, help="Input Markdown CV path.")
    parser.add_argument("output_pdf", type=pathlib.Path, help="Output PDF path.")
    parser.add_argument("--font-size", default="9pt", help="Body font size (default: 9pt).")
    parser.add_argument(
        "--margin", default="0.38in 0.48in", help='CSS @page margin (default: "0.38in 0.48in").'
    )
    parser.add_argument("--html-only", type=pathlib.Path, help="Write HTML only and skip Chrome.")
    args = parser.parse_args()

    input_md = args.input_md.expanduser().resolve()
    output_pdf = args.output_pdf.expanduser().resolve()
    if not input_md.is_file():
        print(f"Error: Markdown file not found: {input_md}", file=sys.stderr)
        return 1

    md_text = input_md.read_text(encoding="utf-8")
    first_h1 = next((ln[2:].strip() for ln in md_text.splitlines() if ln.startswith("# ")), input_md.stem)
    rendered_html = HTML_TEMPLATE.format(
        title=html.escape(f"{first_h1} — CV"),
        margin=args.margin,
        font_size=args.font_size,
        body=render_markdown(md_text),
    )

    if args.html_only:
        html_out = args.html_only.expanduser().resolve()
        html_out.parent.mkdir(parents=True, exist_ok=True)
        html_out.write_text(rendered_html, encoding="utf-8")
        print(f"Wrote HTML to {html_out}")
        return 0

    chrome = find_chrome()
    if not chrome:
        print("Error: Google Chrome or Chromium was not found on this machine.", file=sys.stderr)
        return 1

    output_pdf.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.TemporaryDirectory(prefix="tailor-cv-") as tmpdir:
        tmp_path = pathlib.Path(tmpdir)
        html_file = tmp_path / "cv.html"
        profile_dir = tmp_path / "chrome-profile"
        html_file.write_text(rendered_html, encoding="utf-8")

        cmd = [
            chrome,
            "--headless=new",
            "--disable-gpu",
            f"--user-data-dir={profile_dir}",
            "--no-pdf-header-footer",
            f"--print-to-pdf={output_pdf}",
            html_file.as_uri(),
        ]
        result = subprocess.run(cmd, check=False)
        if result.returncode != 0 or not output_pdf.is_file():
            print(f"Error: Chrome failed to render PDF (exit {result.returncode}).", file=sys.stderr)
            return result.returncode or 1

    print(f"Wrote PDF to {output_pdf}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
