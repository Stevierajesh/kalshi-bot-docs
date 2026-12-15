from __future__ import annotations

import html
import json
import re
import shutil
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "documentation"
SITE = ROOT / "site"
DIST = SITE / "dist"

DOC_ORDER = [
    ("README.md", "Start here", "Documentation map"),
    ("01-overview.md", "Start here", "Overview"),
    ("02-timeline.md", "Start here", "Timeline"),
    ("03-configuration.md", "Operate", "Configuration"),
    ("04-cloud.md", "Operate", "Cloud setup"),
    ("05-execution-and-bugs.md", "Operate", "Execution & bugs"),
    ("08-kalshi-api-notes.md", "Operate", "Kalshi API notes"),
    ("09-open-items.md", "Operate", "Open items"),
    ("06-backtest.md", "Measure", "Backtest"),
    ("07-live-results.md", "Measure", "Live results"),
    ("10-cashout-backtest.md", "Measure", "Cash-out study"),
    ("11-loss-study.md", "Measure", "Loss study"),
    ("12-five-studies.md", "Measure", "Five studies"),
    ("13-robustness.md", "Measure", "Robustness"),
    ("14-shadow-trading.md", "Operate", "Shadow trading"),
]


def slugify(value: str) -> str:
    value = re.sub(r"<[^>]+>", "", value)
    value = value.lower().strip()
    value = re.sub(r"[^\w\s-]", "", value)
    return re.sub(r"[-\s]+", "-", value).strip("-") or "section"


def inline_markdown(value: str) -> str:
    """Small, safe Markdown inline renderer for the documentation's syntax."""
    value = html.escape(value, quote=False)
    code_tokens: list[str] = []

    def save_code(match: re.Match[str]) -> str:
        code_tokens.append(f"<code>{match.group(1)}</code>")
        return f"\x00CODE{len(code_tokens) - 1}\x00"

    value = re.sub(r"`([^`]+)`", save_code, value)
    value = re.sub(
        r"\[([^\]]+)\]\(([^)]+)\)",
        lambda m: f'<a href="{html.escape(normalize_link(m.group(2)), quote=True)}">{m.group(1)}</a>',
        value,
    )
    value = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", value)
    value = re.sub(r"__([^_]+)__", r"<strong>\1</strong>", value)
    value = re.sub(r"(?<!\*)\*([^*]+)\*(?!\*)", r"<em>\1</em>", value)
    value = re.sub(r"~~([^~]+)~~", r"<del>\1</del>", value)
    for index, token in enumerate(code_tokens):
        value = value.replace(f"\x00CODE{index}\x00", token)
    return value


def normalize_link(link: str) -> str:
    link = link.strip()
    if link.endswith(".md"):
        return Path(link).with_suffix(".html").name
    if link.startswith("#"):
        return link
    return link


def is_table_separator(line: str) -> bool:
    cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
    return bool(cells) and all(re.fullmatch(r":?-{3,}:?", cell) for cell in cells)


def render_table(lines: list[str]) -> str:
    rows = []
    for line in lines:
        cells = [cell.strip() for cell in line.strip().strip("|").split("|")]
        rows.append(cells)
    if not rows:
        return ""
    head, body = rows[0], rows[2:]  # rows[1] is the |---| separator
    parts = ['<div class="table-wrap"><table><thead><tr>']
    parts.extend(f"<th>{inline_markdown(cell)}</th>" for cell in head)
    parts.append("</tr></thead>")
    if body:
        parts.append("<tbody>")
        for row in body:
            parts.append("<tr>")
            for index in range(len(head)):
                cell = row[index] if index < len(row) else ""
                parts.append(f"<td>{inline_markdown(cell)}</td>")
            parts.append("</tr>")
        parts.append("</tbody>")
    parts.append("</table></div>")
    return "".join(parts)


def render_markdown(markdown: str) -> tuple[str, list[dict[str, str]], str]:
    lines = markdown.replace("\r\n", "\n").split("\n")
    output: list[str] = []
    headings: list[dict[str, str]] = []
    first_title = ""
    used_ids: dict[str, int] = {}
    index = 0

    def heading_id(title: str) -> str:
        base = slugify(re.sub(r"[*_`]", "", title))
        count = used_ids.get(base, 0)
        used_ids[base] = count + 1
        return base if count == 0 else f"{base}-{count + 1}"

    while index < len(lines):
        line = lines[index]
        stripped = line.strip()
        if not stripped:
            index += 1
            continue

        if stripped.startswith("```"):
            language = stripped[3:].strip()
            index += 1
            code_lines = []
            while index < len(lines) and not lines[index].strip().startswith("```"):
                code_lines.append(lines[index])
                index += 1
            if index < len(lines):
                index += 1
            lang_attr = f' data-language="{html.escape(language, quote=True)}"' if language else ""
            output.append(f'<div class="code-wrap"><pre{lang_attr}><code>{html.escape(chr(10).join(code_lines))}</code></pre></div>')
            continue

        heading_match = re.match(r"^(#{1,3})\s+(.+?)\s*#*$", stripped)
        if heading_match:
            level = len(heading_match.group(1))
            title = heading_match.group(2).strip()
            anchor = heading_id(title)
            if not first_title and level == 1:
                first_title = re.sub(r"[*_`]", "", title)
            if level > 1:
                headings.append({"title": re.sub(r"[*_`]", "", title), "anchor": anchor, "level": str(level)})
            output.append(f'<h{level} id="{anchor}">{inline_markdown(title)}</h{level}>')
            index += 1
            continue

        if index + 1 < len(lines) and "|" in line and is_table_separator(lines[index + 1]):
            table_lines = [line, lines[index + 1]]
            index += 2
            while index < len(lines) and lines[index].strip() and "|" in lines[index]:
                table_lines.append(lines[index])
                index += 1
            output.append(render_table(table_lines))
            continue

        if re.match(r"^\s*(?:[-*+] |\d+\. )", line):
            ordered = bool(re.match(r"^\s*\d+\. ", line))
            tag = "ol" if ordered else "ul"
            output.append(f"<{tag}>")
            while index < len(lines):
                item_match = re.match(r"^\s*(?:[-*+] |\d+\. )(.*)$", lines[index])
                if not item_match:
                    break
                item = item_match.group(1)
                checked = None
                if item.startswith("[x] ") or item.startswith("[X] ") or item.startswith("[ ] "):
                    checked = item[1].lower() == "x"
                    item = item[4:]
                marker = ""
                if checked is not None:
                    marker = f'<span class="check {"checked" if checked else ""}">{"✓" if checked else ""}</span>'
                output.append(f'<li>{marker}{inline_markdown(item)}</li>')
                index += 1
            output.append(f"</{tag}>")
            continue

        if stripped.startswith(">"):
            quote_lines = []
            while index < len(lines) and lines[index].strip().startswith(">"):
                quote_lines.append(re.sub(r"^\s*>\s?", "", lines[index]))
                index += 1
            output.append(f'<blockquote>{inline_markdown(" ".join(quote_lines))}</blockquote>')
            continue

        if stripped in {"---", "***", "___"}:
            output.append("<hr>")
            index += 1
            continue

        paragraph = [stripped]
        index += 1
        while index < len(lines):
            next_line = lines[index]
            next_stripped = next_line.strip()
            if not next_stripped or next_stripped.startswith("```") or re.match(r"^(#{1,3})\s+", next_stripped):
                break
            if re.match(r"^\s*(?:[-*+] |\d+\. )", next_line) or next_stripped.startswith(">"):
                break
            if index + 1 < len(lines) and "|" in next_line and is_table_separator(lines[index + 1]):
                break
            paragraph.append(next_stripped)
            index += 1
        output.append(f'<p>{inline_markdown(" ".join(paragraph))}</p>')

    return "\n".join(output), headings, first_title


def plain_text(markdown: str) -> str:
    text = re.sub(r"```.*?```", " ", markdown, flags=re.S)
    text = re.sub(r"[#*_`>|\[\](){}]", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def page_name(filename: str) -> str:
    return "index.html" if filename == "README.md" else Path(filename).with_suffix(".html").name


def page_meta(filename: str, title: str, markdown: str) -> dict[str, str]:
    if filename == "README.md":
        description = "A field guide to the Kalshi 15-minute combo bot, its cloud operations, and the backtests behind it."
        number = "HOME"
    else:
        description = ""
        for paragraph in re.split(r"\n\s*\n", markdown):
            candidate = paragraph.strip()
            if candidate and not candidate.startswith("#") and not candidate.startswith("```") and not candidate.startswith("|"):
                description = plain_text(candidate)[:190]
                break
        description = description or "Project documentation for the risk-averse Kalshi bot."
        number = Path(filename).stem.split("-", 1)[0]
    return {"file": filename, "href": page_name(filename), "title": title, "description": description, "number": number}


def render_nav(pages: list[dict[str, str]], current: str) -> str:
    groups: list[str] = []
    for group in ("Start here", "Operate", "Measure"):
        items = [page for page in pages if page["group"] == group]
        links = []
        for page in items:
            active = " active" if page["file"] == current else ""
            links.append(
                f'<a class="nav-link{active}" href="{page["href"]}" aria-current="{"page" if active else "false"}">'
                f'<span class="nav-number">{page["number"]}</span><span>{html.escape(page["nav_title"])}</span></a>'
            )
        groups.append(f'<div class="nav-group"><div class="nav-label">{group}</div>{"".join(links)}</div>')
    return "".join(groups)


def build_page(page: dict[str, str], pages: list[dict[str, str]], content: str, headings: list[dict[str, str]], title: str, summary: str, search_data: str) -> str:
    toc = "".join(
        f'<a class="toc-link level-{heading["level"]}" href="#{heading["anchor"]}">{html.escape(heading["title"])}</a>'
        for heading in headings
    )
    prev_page = pages[page["index"] - 1] if page["index"] > 0 else None
    next_page = pages[page["index"] + 1] if page["index"] + 1 < len(pages) else None
    prev_next = f'''<nav class="page-turns" aria-label="Chapter navigation">
      {f'<a class="turn previous" href="{prev_page["href"]}"><span>Previous</span><strong>{html.escape(prev_page["nav_title"])}</strong></a>' if prev_page else '<span></span>'}
      {f'<a class="turn next" href="{next_page["href"]}"><span>Next</span><strong>{html.escape(next_page["nav_title"])}</strong></a>' if next_page else '<span></span>'}
    </nav>'''
    home_intro = '''<div class="home-kpis">
      <div><strong>12</strong><span>documentation pages</span></div>
      <div><strong>11</strong><span>numbered chapters</span></div>
      <div><strong>Dec 14</strong><span>latest field notes</span></div>
    </div>''' if page["file"] == "README.md" else ""
    return f'''<!doctype html>
<html lang="en">
<head>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <meta name="description" content="{html.escape(summary, quote=True)}">
  <title>{html.escape(title)} · risk-averse docs</title>
  <link rel="stylesheet" href="assets/styles.css">
</head>
<body>
  <div class="app-shell">
    <aside class="sidebar" id="sidebar">
      <div class="brand"><a href="index.html"><span class="brand-mark">ra</span><span><strong>risk-averse</strong><small>project docs</small></span></a></div>
      <button class="mobile-close" type="button" data-close-menu aria-label="Close navigation">×</button>
      <div class="search-box">
        <label for="doc-search">Search the docs</label>
        <div class="search-input"><span>⌕</span><input id="doc-search" type="search" placeholder="Search chapters…" autocomplete="off"><kbd>/</kbd></div>
        <div class="search-results" id="search-results" aria-live="polite"></div>
      </div>
      <nav class="doc-nav" aria-label="Documentation chapters">{render_nav(pages, page["file"])}</nav>
      <div class="sidebar-footer"><span class="status-dot"></span>Static, local-first docs<br><span class="muted">Updated Dec 14, 2026</span></div>
    </aside>
    <div class="page-wrap">
      <header class="topbar"><button class="menu-button" type="button" data-open-menu aria-label="Open navigation">☰ <span>Chapters</span></button><div class="crumb">risk-averse <span>/</span> {html.escape(page["nav_title"])}</div><div class="source-link">source: documentation/{html.escape(page["file"])}</div></header>
      <main class="main-content">
        <div class="reading-column">
          <div class="eyebrow">{page["number"]} <span>·</span> {html.escape(page["group"])}</div>
          <h1 class="page-title">{html.escape(title)}</h1>
          <p class="page-summary">{html.escape(summary)}</p>
          {home_intro}
          <div class="content-card"><article class="markdown-body">{content}</article></div>
          {prev_next}
        </div>
        <aside class="toc" aria-label="On this page"><div class="toc-title">On this page</div>{toc or '<span class="toc-empty">This page is a quick read.</span>'}</aside>
      </main>
    </div>
  </div>
  <div class="scrim" data-close-menu></div>
  <script>window.DOCS = {search_data}; window.CURRENT_DOC = {json.dumps(page["file"])};</script>
  <script src="assets/app.js"></script>
</body>
</html>'''


def main() -> None:
    if DIST.exists():
        shutil.rmtree(DIST)
    (DIST / "assets").mkdir(parents=True)
    shutil.copy2(SITE / "assets" / "styles.css", DIST / "assets" / "styles.css")
    shutil.copy2(SITE / "assets" / "app.js", DIST / "assets" / "app.js")

    pages: list[dict[str, str]] = []
    parsed: dict[str, tuple[str, list[dict[str, str]], str, str]] = {}
    for index, (filename, group, nav_title) in enumerate(DOC_ORDER):
        markdown = (DOCS / filename).read_text(encoding="utf-8")
        content, headings, title = render_markdown(markdown)
        meta = page_meta(filename, title, markdown)
        meta.update({"group": group, "nav_title": nav_title, "index": index})
        pages.append(meta)
        parsed[filename] = (content, headings, title, markdown)

    search_records = []
    for page in pages:
        _, headings, title, markdown = parsed[page["file"]]
        search_records.append({
            "file": page["file"],
            "href": page["href"],
            "title": title,
            "nav_title": page["nav_title"],
            "group": page["group"],
            "text": plain_text(markdown)[:1600],
            "headings": [heading["title"] for heading in headings],
        })
    search_data = json.dumps(search_records, ensure_ascii=False).replace("</", "<\\/")

    for page in pages:
        content, headings, title, markdown = parsed[page["file"]]
        summary = page_meta(page["file"], title, markdown)["description"]
        output = build_page(page, pages, content, headings, title, summary, search_data)
        (DIST / page["href"]).write_text(output, encoding="utf-8")

    print(f"Built {len(pages)} pages in {DIST}")


if __name__ == "__main__":
    main()
