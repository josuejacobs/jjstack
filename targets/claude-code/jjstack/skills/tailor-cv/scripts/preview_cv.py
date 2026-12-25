#!/usr/bin/env python3
"""Zero-dependency local HTTP server to preview a Markdown CV on refresh."""

import argparse
import html
import http.server
import pathlib
import re
import socketserver
import sys


def inline_md(text: str) -> str:
    text = html.escape(text)
    text = re.sub(
        r"\[([^\]]+)\]\((https?://[^)]+)\)",
        r'<a href="\2" target="_blank" rel="noopener noreferrer">\1</a>',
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


PAGE_TEMPLATE = """<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8" />
  <meta name="viewport" content="width=device-width, initial-scale=1" />
  <title>CV Preview — {filename}</title>
  <style>
    :root {{
      --text: #1a1a1a;
      --muted: #4b5563;
      --accent: #b91c1c;
      --border: #e5e7eb;
      --bg: #f3f4f6;
      --paper: #ffffff;
    }}
    * {{ box-sizing: border-box; }}
    body {{
      margin: 0;
      padding: 28px 16px;
      background: var(--bg);
      color: var(--text);
      font-family: -apple-system, BlinkMacSystemFont, "Helvetica Neue", Arial, sans-serif;
      font-size: 13.5px;
      line-height: 1.42;
      hyphens: none;
    }}
    .page {{
      max-width: 820px;
      margin: 0 auto;
      background: var(--paper);
      padding: 40px 48px;
      border-radius: 6px;
      box-shadow: 0 2px 12px rgba(0, 0, 0, 0.08);
    }}
    h1 {{
      margin: 0 0 2px 0;
      font-size: 26px;
      font-weight: 700;
      letter-spacing: -0.02em;
      color: #111827;
    }}
    h1 + p {{
      margin: 0 0 4px 0;
      font-size: 14.5px;
      color: var(--accent);
    }}
    h1 + p + p {{
      margin: 0 0 12px 0;
      font-size: 12.5px;
      color: var(--muted);
    }}
    h2 {{
      margin: 16px 0 6px 0;
      padding-bottom: 3px;
      font-size: 13px;
      font-weight: 700;
      text-transform: uppercase;
      letter-spacing: 0.06em;
      color: var(--accent);
      border-bottom: 1.5px solid var(--border);
    }}
    .entry-head {{
      display: flex;
      justify-content: space-between;
      align-items: baseline;
      gap: 12px;
      margin: 10px 0 2px 0;
    }}
    .entry-head h3 {{ margin: 0; }}
    .entry-head .meta {{
      font-size: 12px;
      color: var(--muted);
      font-style: italic;
      white-space: nowrap;
    }}
    h3 {{
      margin: 10px 0 2px 0;
      font-size: 14px;
      font-weight: 700;
      color: #111827;
    }}
    p {{ margin: 4px 0; }}
    ul {{ margin: 3px 0 8px 0; padding-left: 18px; }}
    li {{ margin: 3px 0; }}
    a {{ color: #1d4ed8; text-decoration: none; }}
    a:hover {{ text-decoration: underline; }}
    code {{
      font-family: ui-monospace, SFMono-Regular, Menlo, Monaco, Consolas, monospace;
      font-size: 12px;
      background: #f3f4f6;
      padding: 1px 4px;
      border-radius: 3px;
    }}
    @media print {{
      body {{ background: #fff; padding: 0; font-size: 9pt; line-height: 1.33; }}
      .page {{ box-shadow: none; padding: 0; max-width: none; border-radius: 0; }}
    }}
  </style>
</head>
<body>
  <main class="page">
    {body}
  </main>
</body>
</html>
"""


class ReusableTCPServer(socketserver.TCPServer):
    allow_reuse_address = True


def make_handler(md_path: pathlib.Path):
    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            if self.path not in ("/", "/index.html"):
                self.send_error(404)
                return
            body = render_markdown(md_path.read_text(encoding="utf-8"))
            content = PAGE_TEMPLATE.format(
                filename=html.escape(md_path.name),
                body=body,
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(content)))
            self.end_headers()
            self.wfile.write(content)

        def log_message(self, fmt: str, *args) -> None:
            sys.stdout.write(f"[cv-preview] {self.address_string()} - {fmt % args}\n")
            sys.stdout.flush()

    return Handler


def main() -> int:
    parser = argparse.ArgumentParser(description="Serve a Markdown CV with live reload on refresh.")
    parser.add_argument("markdown_file", type=pathlib.Path, help="Path to the Markdown CV file.")
    parser.add_argument("--host", default="127.0.0.1", help="Bind address (default: 127.0.0.1).")
    parser.add_argument("--port", type=int, default=4321, help="Preferred port (default: 4321).")
    args = parser.parse_args()

    md_path = args.markdown_file.expanduser().resolve()
    if not md_path.is_file():
        print(f"Error: Markdown file not found: {md_path}", file=sys.stderr)
        return 1

    handler = make_handler(md_path)
    try:
        httpd = ReusableTCPServer((args.host, args.port), handler)
    except OSError:
        httpd = ReusableTCPServer((args.host, 0), handler)

    actual_port = httpd.server_address[1]
    with httpd:
        print(f"Serving {md_path} at http://{args.host}:{actual_port}", flush=True)
        httpd.serve_forever()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
