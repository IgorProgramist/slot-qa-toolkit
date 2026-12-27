"""The shared look of the pages of the package, and the little markdown our own notes use."""

import re
from html import escape

# The same look on the older pages; on screen only, so a printed page and the PDF stay light.
SCREEN_THEME = (
    "@media screen{:root{--bg:#0a0a0a;--panel:#161412;--line:#2c2824;--cream:#fff1d6;--muted:#b9ad97;--orange:#ff5a1f}"
    "body{background:var(--bg);color:var(--cream)}"
    "h1,h2{font-family:Anton,Impact,'Arial Narrow',sans-serif;font-weight:400;text-transform:uppercase;letter-spacing:.02em}"
    "h2{border-bottom:3px solid var(--orange)}a,.toc a,summary{color:var(--orange)}"
    ".sub,small,.step small,.tile small,tr.not_run td.st{color:var(--muted)}"
    "table,nav{background:var(--panel);color:var(--cream)}th{background:#221f1b}td,th,.card,.step,.tile,nav{border-color:var(--line)}"
    ".card,.step,.tile{background:var(--panel);color:var(--cream)}.step{border-top-color:var(--orange)}"
    "header{background:var(--panel);color:var(--cream);border-bottom:3px solid var(--orange)}"
    "code{background:#2a2621;color:var(--cream)}pre{background:#000;border:1px solid var(--line)}"
    ".tab,.filter,input{background:var(--panel);color:var(--cream);border-color:var(--line)}"
    ".tab.on,.filter.on{background:var(--orange);color:#0a0a0a}"
    "tr.pass td.st{color:#6fcf8e}tr.fail td.st{color:#ff8a75}.board .hit{background:#5a2a14}"
    "svg text{fill:var(--cream)}}"
)

# The colours are those of atata.games; offline: no remote font or picture.
STYLE = """:root{--bg:#0a0a0a;--panel:#161412;--line:#2c2824;--cream:#fff1d6;--muted:#b9ad97;--orange:#ff5a1f}
*{box-sizing:border-box;margin:0;padding:0}
body{background:var(--bg);color:var(--cream);font:16px/1.6 "IBM Plex Sans",Segoe UI,system-ui,sans-serif}
main{max-width:1040px;margin:0 auto;padding:40px 24px 64px}
header{display:flex;flex-wrap:wrap;gap:24px;align-items:center;border-bottom:3px solid var(--orange);padding-bottom:28px}
header svg{width:190px;height:auto;flex:none}
h1,h2,.num{font-family:Anton,Impact,"Arial Narrow",sans-serif;font-weight:400;letter-spacing:.02em;text-transform:uppercase}
h1{font-size:clamp(30px,5vw,48px);line-height:1.1}
.who{color:var(--muted)}
.intro{font-size:18px;margin-top:24px}
a{color:var(--orange)}
h2{font-size:26px;margin:44px 0 16px}
.stats{display:grid;grid-template-columns:repeat(auto-fit,minmax(150px,1fr));gap:12px;margin-top:28px}
.stat{background:var(--panel);border:1px solid var(--line);padding:16px}
.num{font-size:40px;color:var(--orange);line-height:1}
.finding{background:var(--panel);border-left:5px solid var(--orange);padding:14px 18px;margin-bottom:12px}
.finding b{color:var(--orange)}
.round{color:var(--muted);font-size:13px;margin-top:4px}
.shot img{max-width:100%;border:1px solid var(--line)}.shot figcaption{color:var(--muted);font-size:14px}
table{border-collapse:collapse;width:100%;font-size:14px}td,th{border:1px solid var(--line);padding:8px;text-align:left;vertical-align:top}
li.ai{border-top:1px solid var(--line);padding:10px 0}
ol.cards{list-style:none;display:grid;grid-template-columns:repeat(auto-fit,minmax(280px,1fr));gap:14px}
.cards a{display:block;height:100%;background:var(--panel);border:1px solid var(--line);padding:18px;color:inherit;text-decoration:none}
.cards a:hover,.cards a:focus-visible{border-color:var(--orange);outline:none}
.cards strong{display:block;font-size:18px;color:var(--orange)}
.cards span{display:block;color:var(--muted);font-size:14px}
ul{list-style:none}
.bugs{display:flex;flex-wrap:wrap;gap:8px}.bugs a{display:block;border:1px solid var(--line);padding:4px 10px;text-decoration:none}
li.question{border-top:1px solid var(--line);padding:12px 0}
@media (max-width:700px){main,body{overflow-wrap:anywhere}table{display:block;overflow-x:auto}pre{white-space:pre-wrap}img,svg{max-width:100%;height:auto}header svg{width:150px}.toc{columns:1}}
"""

EXTRA = ("\nul,ol{padding-left:20px}ul{list-style:disc}pre{background:var(--panel);border:1px solid var(--line);padding:12px;"
         "overflow-x:auto}code{color:var(--cream)}h3{margin:20px 0 8px;color:var(--orange)}p,ul,ol,table{margin:8px 0}")


def shell(title: str, body: str, back: str = "") -> str:
    link = f'<p class="intro"><a href="{escape(back)}">← На першу сторінку</a></p>' if back else ""
    return ('<!DOCTYPE html>\n<html lang="uk"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            f"<title>{escape(title)}</title><style>{STYLE}{EXTRA}</style></head><body><main>"
            f"<header><div><h1>{escape(title)}</h1></div></header>{link}{body}</main></body></html>\n")


def _inline(text: str) -> str:
    text = escape(text, quote=False)
    text = re.sub(r"`([^`]+)`", r"<code>\1</code>", text)
    text = re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)
    return re.sub(r"\[([^\]]+)\]\(([^)\s]+)\)", r'<a href="\2">\1</a>', text)


def _table(lines: list[str]) -> str:
    rows = [[cell.strip() for cell in line.strip().strip("|").split("|")] for line in lines]
    rows = [row for row in rows if not all(re.fullmatch(r":?-+:?", cell) for cell in row)]
    out = ["<tr>" + "".join(f"<th>{_inline(c)}</th>" for c in rows[0]) + "</tr>"]
    out += ["<tr>" + "".join(f"<td>{_inline(c)}</td>" for c in row) + "</tr>" for row in rows[1:]]
    return "<table>" + "".join(out) + "</table>"


def markdown(text: str) -> str:
    """Headings (one level down: the page has its own h1), paragraphs, lists, tables, indented code."""
    text = re.sub(r"\A---\n.*?\n---\n", "", text.replace("\r\n", "\n"), flags=re.S)
    out = []
    for block in re.split(r"\n\s*\n", text.strip("\n")):
        lines = block.split("\n")
        if heading := re.match(r"(#{1,4}) (.*)", lines[0]):
            level = min(len(heading[1]) + 1, 4)
            out.append(f"<h{level}>{_inline(heading[2])}</h{level}>")
            lines = lines[1:]
            if not lines:
                continue
        if all(line.startswith("    ") for line in lines):
            out.append("<pre>" + escape("\n".join(line[4:] for line in lines), quote=False) + "</pre>")
        elif all(line.lstrip().startswith("|") for line in lines):
            out.append(_table(lines))
        elif re.match(r"\s*(-|\d+\.) ", lines[0]):
            tag = "ul" if lines[0].lstrip().startswith("-") else "ol"
            items: list[str] = []
            for line in lines:
                if found := re.match(r"\s*(?:-|\d+\.) (.*)", line):
                    items.append(found[1])
                else:
                    items[-1] += " " + line.strip()
            out.append(f"<{tag}>" + "".join(f"<li>{_inline(item)}</li>" for item in items) + f"</{tag}>")
        else:
            out.append(f"<p>{_inline(' '.join(line.strip() for line in lines))}</p>")
    return "".join(out)
