#!/usr/bin/env python3
"""Build the kobe.bot/shop product pages.

Reads shop/_data/products.json and writes one page per product to
shop/<slug>/index.html. Standard library only.

    python3 shop/_build.py
"""
import html
import json
import re
import sys
import unicodedata
from datetime import datetime
from pathlib import Path

SHOP = Path(__file__).resolve().parent
DATA = SHOP / "_data" / "products.json"
SKIP_INDUSTRIES = {"AI Assistants"}  # the shop front no longer lists them
SKIP_IDS = {"18585"}  # removed from n8n: no text, no workflow picture
STRIPE_ID = "15932"

MONTHS = ("January February March April May June July August September "
          "October November December").split()


# ---------------------------------------------------------------- helpers

def slugify(title):
    """Same rule as the comment and the slugify() script in shop/index.html."""
    s = unicodedata.normalize("NFKD", title).encode("ascii", "ignore").decode()
    s = re.sub(r"['’]", "", s.lower()).replace("&", " and ")
    return re.sub(r"[^a-z0-9]+", "-", s).strip("-")


def esc(text):
    return html.escape(str(text), quote=True)


def plain_date(value):
    """'2026-05-24T17:54:02.172Z' -> 'May 24, 2026'. Empty string if unusable."""
    if not value or not isinstance(value, str):
        return ""
    try:
        d = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        m = re.match(r"(\d{4})-(\d{2})-(\d{2})", value.strip())
        if not m:
            return ""
        try:
            d = datetime(int(m.group(1)), int(m.group(2)), int(m.group(3)))
        except ValueError:
            return ""
    return "%s %d, %d" % (MONTHS[d.month - 1], d.day, d.year)


# ------------------------------------------------------- Markdown -> HTML

SAFE_URL = re.compile(r"^(https?://|mailto:|tel:|/|#|\?|\./|\.\./)", re.I)
CODE_SPAN = re.compile(r"(?<!`)(`+)(?!`)(.+?)(?<!`)\1(?!`)", re.S)
BACKSLASH = re.compile(r"\\([!-/:-@\[-`{-~])")
LINK = re.compile(
    r"\[((?:[^\[\]]|\[[^\[\]]*\])*)\]"                      # [label]
    r"\(\s*(<[^<>\n]*>|[^\s()]*(?:\([^\s()]*\)[^\s()]*)*)"   # (url
    r"(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)"                  #  "title")
)
AUTOLINK = re.compile(r"<((?:https?://|mailto:)[^\s<>]+)>", re.I)
BARE_URL = re.compile(r"(?<![\w/])https?://[^\s<>\x00\x01]+", re.I)
PLACEHOLDER = re.compile(r"\x00(\d+)\x00")
HARD_BREAK = "\x01"


def md_inline(text):
    """Inline Markdown: code, links, bold, italic. Everything else is escaped."""
    stash = []  # (html, raw source) pairs, kept out of the way of later steps

    def put(markup, raw):
        stash.append((markup, raw))
        return "\x00%d\x00" % (len(stash) - 1)

    def raw_of(s):
        while PLACEHOLDER.search(s):
            s = PLACEHOLDER.sub(lambda m: stash[int(m.group(1))][1], s)
        return s

    def anchor(url, label_html):
        new_tab = ' target="_blank" rel="noopener noreferrer"' if re.match(r"https?://", url, re.I) else ""
        return '<a href="%s"%s>%s</a>' % (esc(url), new_tab, label_html)

    def code(m):
        body = m.group(2).replace("\n", " ")
        if len(body) > 2 and body[0] == " " and body[-1] == " " and body.strip():
            body = body[1:-1]
        return put("<code>%s</code>" % esc(body), m.group(0))

    def link(m):
        url = raw_of(m.group(2)).strip()
        if url.startswith("<") and url.endswith(">"):
            url = url[1:-1].strip()
        if not url or not SAFE_URL.match(url):
            return m.group(0)  # not a link we will emit; leave the text as written
        return put(anchor(url, span(m.group(1), links=False)), m.group(0))

    def bare(m):
        url = m.group(0)
        tail = ""
        while url and (url[-1] in ".,;:!?*_'\"”’]" or
                       (url[-1] == ")" and url.count(")") > url.count("("))):
            tail = url[-1] + tail
            url = url[:-1]
        return put(anchor(url, esc(url)), url) + tail

    def span(s, links=True):
        if links:
            s = LINK.sub(link, s)
            s = AUTOLINK.sub(lambda m: put(anchor(m.group(1), esc(m.group(1))), m.group(0)), s)
            s = BARE_URL.sub(bare, s)
        s = esc(s)
        s = re.sub(r"\*\*\*(?=\S)(.+?)(?<=\S)\*\*\*", r"<strong><em>\1</em></strong>", s)
        s = re.sub(r"\*\*(?=\S)(.+?)(?<=\S)\*\*", r"<strong>\1</strong>", s)
        s = re.sub(r"(?<![\w\x00])__(?=\S)(.+?)(?<=\S)__(?![\w\x00])", r"<strong>\1</strong>", s)
        s = re.sub(r"(?<![*\w])\*(?=[^\s*])(.+?)(?<=[^\s*])\*(?![*\w])", r"<em>\1</em>", s)
        s = re.sub(r"(?<![\w\x00])_(?=[^\s_])(.+?)(?<=[^\s_])_(?![\w\x00])", r"<em>\1</em>", s)
        return s

    text = text.replace("\x00", "")
    text = CODE_SPAN.sub(code, text)
    text = BACKSLASH.sub(lambda m: put(esc(m.group(1)), m.group(0)), text)
    out = span(text)
    while PLACEHOLDER.search(out):
        out = PLACEHOLDER.sub(lambda m: stash[int(m.group(1))][0], out)
    return out.replace(HARD_BREAK, "<br>")


FENCE = re.compile(r"^(\s*)(`{3,}|~{3,})\s*([^`]*)$")
HEADING = re.compile(r"^\s*(#{1,6})\s+(.*?)(?:\s+#+)?\s*$")
RULE = re.compile(r"^\s*([-*_])(?:\s*\1){2,}\s*$")
ITEM = re.compile(r"^(\s*)([-*+]|\d{1,9}[.)])\s+(\S.*)$")
TABLE_SEP = re.compile(r"^\s*\|?\s*:?-+:?\s*(\|\s*:?-+:?\s*)*\|?\s*$")
# Markdown heading level -> tag. The page's own <h1> is the product title.
HEADING_TAG = {1: "h2", 2: "h2", 3: "h3", 4: "h4", 5: "h5", 6: "h6"}


def _indent(line):
    return len(line) - len(line.lstrip(" "))


def _item(line):
    return None if RULE.match(line) else ITEM.match(line)


def _is_table_start(lines, i):
    return ("|" in lines[i] and i + 1 < len(lines)
            and "|" in lines[i + 1] and TABLE_SEP.match(lines[i + 1]))


def _starts_block(lines, i):
    line = lines[i]
    return bool(FENCE.match(line) or HEADING.match(line) or RULE.match(line)
                or _item(line) or _is_table_start(lines, i))


def _cells(row):
    row = row.strip()
    if row.startswith("|"):
        row = row[1:]
    if row.endswith("|") and not row.endswith("\\|"):
        row = row[:-1]
    return [c.strip().replace("\\|", "|") for c in re.split(r"(?<!\\)\|", row)]


def _fence_end(lines, i):
    """Index of the line that closes the fence opened at lines[i] (or len(lines))."""
    mark = FENCE.match(lines[i]).group(2)
    j = i + 1
    while j < len(lines):
        s = lines[j].strip()
        if s.startswith(mark[0] * len(mark)) and not s.strip(mark[0]):
            return j
        j += 1
    return j


def _blocks(lines):
    """Parse lines into a list of (kind, html) blocks."""
    out = []
    i, n = 0, len(lines)
    while i < n:
        line = lines[i]
        if not line.strip():
            i += 1
            continue

        m = FENCE.match(line)
        if m:
            end = _fence_end(lines, i)
            pad = len(m.group(1))
            body = [l[min(pad, _indent(l)):] for l in lines[i + 1:end]]
            lang = re.sub(r"[^\w+#.-]", "", m.group(3).strip().split(" ")[0]) if m.group(3).strip() else ""
            cls = ' class="language-%s"' % esc(lang) if lang else ""
            out.append(("pre", "<pre><code%s>%s</code></pre>" % (cls, esc("\n".join(body)))))
            i = end + 1
            continue

        m = HEADING.match(line)
        if m:
            tag = HEADING_TAG[len(m.group(1))]
            out.append(("h", "<%s>%s</%s>" % (tag, md_inline(m.group(2)), tag)))
            i += 1
            continue

        if RULE.match(line):
            out.append(("hr", "<hr>"))
            i += 1
            continue

        if _is_table_start(lines, i):
            head = _cells(line)
            aligns = []
            for c in _cells(lines[i + 1]):
                left, right = c.startswith(":"), c.endswith(":")
                aligns.append("center" if left and right else "right" if right else "left" if left else "")
            i += 2
            rows = []
            while i < n and lines[i].strip() and "|" in lines[i]:
                rows.append(_cells(lines[i]))
                i += 1

            def row_html(cells, tag):
                cells = (cells + [""] * len(head))[:len(head)]
                tds = []
                for k, c in enumerate(cells):
                    a = aligns[k] if k < len(aligns) else ""
                    style = ' style="text-align:%s"' % a if a else ""
                    tds.append("<%s%s>%s</%s>" % (tag, style, md_inline(c), tag))
                return "<tr>%s</tr>" % "".join(tds)

            out.append(("table",
                        '<div class="table-wrap"><table>\n<thead>%s</thead>\n<tbody>\n%s\n</tbody>\n</table></div>'
                        % (row_html(head, "th"), "\n".join(row_html(r, "td") for r in rows))))
            continue

        if _item(line):
            block, i = _list(lines, i)
            out.append(("list", block))
            continue

        # paragraph
        para = []
        while i < n and lines[i].strip() and not (para and _starts_block(lines, i)):
            raw = lines[i]
            hard = raw.endswith("  ") or raw.rstrip().endswith("\\")
            text = raw.strip()
            if text.endswith("\\"):
                text = text[:-1].rstrip()
            para.append(text + (HARD_BREAK if hard else ""))
            i += 1
        text = "\n".join(para)
        if text.endswith(HARD_BREAK):
            text = text[:-1]
        out.append(("p", "<p>%s</p>" % md_inline(text)))
    return out


def _list(lines, i):
    """Parse one list (with nested content) starting at lines[i]."""
    n = len(lines)
    first = ITEM.match(lines[i])
    base = len(first.group(1))
    ordered = first.group(2)[0].isdigit()
    start = int(first.group(2)[:-1]) if ordered else 1
    inner = base + 2  # lines indented at least this far belong to the item
    items = []

    while i < n:
        m = _item(lines[i])
        if not m or not (base <= len(m.group(1)) < inner) or m.group(2)[0].isdigit() != ordered:
            break
        first_line = m.group(3)
        hard = lines[i].endswith("  ")
        owned = []  # (line, is_lazy)
        i += 1
        while i < n:
            line = lines[i]
            if not line.strip():
                j = i
                while j < n and not lines[j].strip():
                    j += 1
                if j < n and _indent(lines[j]) >= inner:
                    owned.extend(("", False) for _ in range(j - i))
                    i = j
                    continue
                break
            if _indent(line) >= inner:
                if FENCE.match(line):  # keep the whole fence, whatever its indent
                    end = min(_fence_end(lines, i), n - 1)
                    owned.extend((l, False) for l in lines[i:end + 1])
                    i = end + 1
                else:
                    owned.append((line, False))
                    i += 1
                continue
            prev = owned[-1][0] if owned else first_line
            if _starts_block(lines, i) or not prev.strip():
                break
            owned.append((line.strip(), True))  # lazy continuation of the paragraph
            i += 1

        depths = [_indent(l) for l, lazy in owned if l.strip() and not lazy and _indent(l) >= inner]
        cut = min(depths) if depths else 0
        body = [first_line + ("  " if hard else "")]
        body += [l if lazy else l[min(cut, _indent(l)):] for l, lazy in owned]
        blocks = _blocks(body)
        if sum(1 for kind, _ in blocks if kind == "p") == 1 and blocks[0][0] == "p":
            blocks[0] = ("text", blocks[0][1][3:-4])  # tight item: no <p> wrapper
        items.append("<li>%s</li>" % "\n".join(h for _, h in blocks))

        # blank lines between items: carry on only if a sibling item follows
        j = i
        while j < n and not lines[j].strip():
            j += 1
        if j > i:
            nxt = _item(lines[j]) if j < n else None
            if nxt and base <= len(nxt.group(1)) < inner and nxt.group(2)[0].isdigit() == ordered:
                i = j
            else:
                break

    tag = "ol" if ordered else "ul"
    attr = ' start="%d"' % start if ordered and start != 1 else ""
    return "<%s%s>\n%s\n</%s>" % (tag, attr, "\n".join(items), tag), i


def md_to_html(md):
    """Small Markdown renderer: headings, paragraphs, nested lists, bold,
    italic, inline code, fenced code, links, rules and tables. HTML is escaped."""
    lines = (md or "").replace("\r\n", "\n").replace("\r", "\n").expandtabs(4).split("\n")
    return "\n".join(h for _, h in _blocks(lines))


# ------------------------------------------------------------------- page

# Sizes are the template picture's pixels at its 2000px width, written in rem
# with 1rem = 10px there. The root size follows the window so the layout keeps
# the picture's proportions on smaller screens.
CSS = """
  :root {
    --bg: #fafafa;
    --ink: #1c1c1c;
    --soft: #4d4d4d;
    --panel: #f1f1f1;
    --pill: #dddddd;
    --pink: #ffb3c8;
    --pink-ink: #8f1f47;
    --code-bg: #fde3ea;
    --code-ink: #e0306c;
    --sans: Inter, "Inter Variable", -apple-system, BlinkMacSystemFont, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
    --mono: ui-monospace, "SF Mono", SFMono-Regular, Menlo, Consolas, "Liberation Mono", monospace;
  }
  * { box-sizing: border-box; }
  html { font-size: clamp(7.2px, 0.5vw, 10px); -webkit-text-size-adjust: 100%; }
  body {
    margin: 0;
    background: var(--bg);
    color: var(--ink);
    font-family: var(--sans);
    font-size: 2.25rem;
    line-height: 2.9rem;
    letter-spacing: -0.005em;
    -webkit-font-smoothing: antialiased;
  }
  a { color: inherit; }
  :focus-visible { outline: 2px solid var(--ink); outline-offset: 3px; }

  .page {
    display: grid;
    grid-template-columns: 49.2fr 101.8fr;
    grid-template-areas: "head shot" "meta desc";
    column-gap: 6rem;
    row-gap: 12.8rem;
    max-width: 200rem;
    margin: 0 auto;
    padding: 1rem 15.8rem 14rem;
  }
  .page.bare { grid-template-areas: "head shot"; }
  .head { grid-area: head; min-width: 0; }
  .shot { grid-area: shot; min-width: 0; }
  .meta { grid-area: meta; min-width: 0; }
  .desc { grid-area: desc; min-width: 0; }

  .back {
    display: inline-block;
    margin-top: 0.1rem;
    font-size: 1.8rem;
    line-height: 2.4rem;
    color: var(--soft);
    text-decoration: none;
  }
  .back:hover { color: var(--ink); }
  h1 {
    margin: 4.4rem 0 0;
    font-size: 5.2rem;
    line-height: 5.55rem;
    font-weight: 500;
    letter-spacing: -0.022em;
    overflow-wrap: break-word;
  }
  .cta {
    display: inline-flex;
    align-items: center;
    height: 5.5rem;
    margin-top: 4.4rem;
    padding: 0 3.7rem;
    border-radius: 999px;
    background: var(--pink);
    color: var(--pink-ink);
    font-family: var(--mono);
    font-size: 1.75rem;
    line-height: 1;
    letter-spacing: 0.04em;
    text-transform: uppercase;
    text-decoration: none;
    white-space: nowrap;
  }
  .cta:hover { filter: brightness(0.96); }

  .shot {
    aspect-ratio: 1018 / 687;
    border-radius: 4rem;
    background: var(--panel);
    overflow: hidden;
  }
  .shot img { display: block; width: 100%; height: 100%; object-fit: contain; }

  .meta section + section { margin-top: 6.2rem; }
  .meta h2 {
    margin: 0 0 2.4rem;
    font-family: var(--mono);
    font-size: max(1.2rem, 11px);
    line-height: 1.4rem;
    font-weight: 400;
    letter-spacing: 0.06em;
    text-transform: uppercase;
    color: var(--soft);
  }
  .meta p { margin: 0; font-size: 2.1rem; line-height: 2.8rem; }
  .creator { display: flex; align-items: center; gap: 1.1rem; }
  .verified { flex: none; width: 2.1rem; height: 2.1rem; }
  .pills { display: flex; flex-wrap: wrap; gap: 1rem; margin: 0; padding: 0; list-style: none; }
  .pills li {
    display: inline-flex;
    align-items: center;
    min-height: 4.7rem;
    padding: 0.8rem 1.6rem;
    border-radius: 2.4rem;
    background: var(--pill);
    color: var(--soft);
    font-family: var(--mono);
    font-size: 1.8rem;
    line-height: 2.2rem;
    letter-spacing: 0.02em;
  }

  .desc { overflow-wrap: break-word; }
  .desc > :first-child { margin-top: 0; }
  .desc > :last-child { margin-bottom: 0; }
  .desc h2 { margin: 7.6rem 0 4.6rem; font-size: 4rem; line-height: 4.8rem; font-weight: 500; letter-spacing: -0.015em; }
  .desc h3 { margin: 5.6rem 0 2.6rem; font-size: 2.9rem; line-height: 3.6rem; font-weight: 500; letter-spacing: -0.01em; }
  .desc h4, .desc h5, .desc h6 { margin: 4.2rem 0 2rem; font-size: 2.25rem; line-height: 2.9rem; font-weight: 600; }
  .desc h2 strong, .desc h3 strong { font-weight: inherit; }
  .desc p { margin: 0 0 2.1rem; }
  .desc ul, .desc ol { margin: 0 0 2.1rem; padding-left: 4.5rem; }
  .desc li { margin: 0 0 2.1rem; padding-left: 0.3rem; }
  .desc li:last-child { margin-bottom: 0; }
  .desc li > ul, .desc li > ol { margin: 1.2rem 0 0; }
  .desc li li { margin-bottom: 1.2rem; }
  .desc li > p { margin-bottom: 1.2rem; }
  .desc li > :last-child { margin-bottom: 0; }
  .desc li > pre, .desc li > .table-wrap { margin-top: 1.2rem; }
  .desc strong { font-weight: 600; }
  .desc a { text-decoration: underline; text-underline-offset: 0.18em; text-decoration-thickness: 1px; }
  .desc code {
    padding: 0.25rem 0.9rem;
    border-radius: 0.7rem;
    background: var(--code-bg);
    color: var(--code-ink);
    font-family: var(--mono);
    font-size: 0.93em;
    -webkit-box-decoration-break: clone;
    box-decoration-break: clone;
  }
  .desc pre {
    margin: 0 0 2.1rem;
    padding: 2.2rem 2.6rem;
    border-radius: 1.6rem;
    background: var(--panel);
    overflow-x: auto;
    font-size: 1.8rem;
    line-height: 2.6rem;
  }
  .desc pre code { padding: 0; border-radius: 0; background: none; color: inherit; font-size: inherit; white-space: pre; }
  .desc hr { margin: 6rem 0; border: 0; border-top: 1px solid var(--pill); }
  .table-wrap { margin: 0 0 2.1rem; overflow-x: auto; }
  .desc table { width: 100%; border-collapse: collapse; font-size: 1.9rem; line-height: 2.6rem; }
  .desc th, .desc td { padding: 1.2rem 1.6rem; border-bottom: 1px solid var(--pill); text-align: left; vertical-align: top; }
  .desc th { font-weight: 600; }

  @media (max-width: 900px) {
    html { font-size: 7.6px; }
    .page {
      grid-template-columns: minmax(0, 1fr);
      grid-template-areas: "head" "shot" "desc" "meta";
      row-gap: 40px;
      padding: 16px 20px 72px;
    }
    .page.bare { grid-template-areas: "head" "shot"; }
    h1 { margin-top: 24px; }
    .cta { margin-top: 28px; }
    .shot { border-radius: 20px; }
    .meta { padding-top: 40px; border-top: 1px solid var(--pill); }
    .desc ul, .desc ol { padding-left: 3.4rem; }
  }
"""

CHECK = ('<svg class="verified" viewBox="0 0 21 21" role="img" aria-label="Verified">'
         '<circle cx="10.5" cy="10.5" r="10.5" fill="#ffb3c8"/>'
         '<path d="M6.3 10.8l2.8 2.8 5.6-6" fill="none" stroke="#8f1f47" stroke-width="1.7" '
         'stroke-linecap="round" stroke-linejoin="round"/></svg>')

PAGE = """<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{title} | kobe.bot</title>
<style>{css}</style>
</head>
<body>
<main class="page{bare}">
  <header class="head">
    <a class="back" href="/shop/">← Back to Intel</a>
    <h1>{title}</h1>
{button}
  </header>
{shot}
{lower}
</main>
</body>
</html>
"""


def render_page(p):
    title = esc(p.get("title", "").strip())
    source = (p.get("source") or "").strip()
    shot = (p.get("screenshot") or "").strip()
    description = (p.get("description_md") or "").strip()

    button = ""
    if source:
        button = ('    <a class="cta" href="%s" target="_blank" rel="noopener noreferrer">Use for free</a>'
                  % esc(source))
    figure = ""
    if shot:
        figure = ('  <div class="shot"><img src="%s" alt="Workflow diagram: %s"></div>'
                  % (esc(shot), title))

    lower = ""
    if description:
        meta = []
        creator = (p.get("creator") or "").strip()
        if creator:
            meta.append('<section><h2>Created by</h2><p class="creator"><span>%s</span>%s</p></section>'
                        % (esc(creator), CHECK if p.get("creatorVerified") else ""))
        published = plain_date(p.get("createdAt"))
        if published:
            meta.append("<section><h2>Published</h2><p>%s</p></section>" % esc(published))
        cats = [c.strip() for c in (p.get("n8nCategories") or []) if isinstance(c, str) and c.strip()]
        if cats:
            meta.append('<section><h2>Categories</h2><ul class="pills">%s</ul></section>'
                        % "".join("<li>%s</li>" % esc(c) for c in cats))
        industry = (p.get("industry") or "").strip()
        if industry:
            meta.append('<section><h2>Industry</h2><ul class="pills"><li>%s</li></ul></section>'
                        % esc(industry))
        lower = ('  <aside class="meta">\n    %s\n  </aside>\n  <article class="desc">\n%s\n  </article>'
                 % ("\n    ".join(meta), md_to_html(description)))

    return PAGE.format(title=title, css=CSS, bare="" if description else " bare",
                       button=button, shot=figure, lower=lower)


def main():
    products = json.loads(DATA.read_text(encoding="utf-8"))
    seen = {}
    written = 0
    stripe_path = None
    for p in products:
        if p.get("industry") in SKIP_INDUSTRIES or p.get("id") in SKIP_IDS:
            continue
        slug = slugify(p.get("title", ""))
        if not slug:
            sys.exit("Product %s has no usable title for a slug." % p.get("id"))
        if slug in seen:
            sys.exit("Slug clash: %r is used by products %s and %s." % (slug, seen[slug], p.get("id")))
        if slug.startswith("_") or (SHOP / slug).is_file():
            sys.exit("Slug %r would overwrite a shop file." % slug)
        seen[slug] = p.get("id")
        out = SHOP / slug / "index.html"
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(render_page(p), encoding="utf-8")
        written += 1
        if str(p.get("id")) == STRIPE_ID:
            stripe_path = out
    print("Wrote %d product pages." % written)
    print("Stripe page (id %s): %s" % (STRIPE_ID, stripe_path if stripe_path else "not written"))


if __name__ == "__main__":
    main()
