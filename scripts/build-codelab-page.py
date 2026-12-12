#!/usr/bin/env python3
# SPDX-FileCopyrightText: 2026 Jemima Manwana
# SPDX-License-Identifier: GPL-3.0-or-later
"""Build docs/codelab/index.html (the GitHub Pages codelab) from docs/codelab.md.

The Markdown stays the single source. Run from the repo root:
    python3 -m venv /tmp/mdv && /tmp/mdv/bin/pip install markdown pymdown-extensions
    /tmp/mdv/bin/python scripts/build-codelab-page.py
The page makes no external requests; it works without JavaScript (all steps on one page).
"""
import html
import os
import re
import sys

import markdown

SRC = "docs/codelab.md"
OUT = "docs/codelab/index.html"
SITE = "docs/index.html"
REPO = "https://github.com/jemimamanwana/qnx-sdc"

md_text = open(SRC, encoding="utf-8").read()
md_text = re.sub(r"\A<!--.*?-->\s*", "", md_text, flags=re.S)

title = re.search(r"^# (?:Codelab: )?(.+)$", md_text, re.M).group(1).strip()
title = title[0].upper() + title[1:]
head, *rest = re.split(r"^## ", md_text, flags=re.M)
sections = []
for chunk in rest:
    heading, _, body = chunk.partition("\n")
    sections.append((heading.strip(), body.strip().rstrip("-").strip()))

tagline = re.search(r"^\*\*(.+?)\*\*\s*$", head, re.M).group(1)
meta_rows = re.findall(r"^\| (Time|Level|You need) \| (.+?) \|$", head, re.M)


def loosen_lists(text):
    """GitHub starts a list right after a paragraph line; Python-Markdown needs a blank line."""
    out, fence = [], False
    for line in text.split("\n"):
        if line.lstrip().startswith("```"):
            fence = not fence
        if (not fence and re.match(r"(- |\d+\. )", line) and out and out[-1].strip()
                and not re.match(r"\s*(- |\d+\. )", out[-1]) and not out[-1].startswith((" ", "|"))):
            out.append("")
        out.append(line)
    return "\n".join(out)


def render(text):
    return markdown.markdown(
        loosen_lists(text), extensions=["tables", "sane_lists", "pymdownx.superfences"], output_format="html5"
    )


def inline(text):
    out = render(text).strip()
    return re.sub(r"^<p>(.*)</p>$", r"\1", out, flags=re.S)


def link_repo_paths(h):
    """Link inline `code` that names a file or folder in this repo (not inside <pre> or <a>)."""
    parts = re.split(r"(<pre.*?</pre>|<a\b.*?</a>)", h, flags=re.S)

    def sub(m):
        raw = html.unescape(m.group(1))
        path = raw.rstrip("/")
        if "/" in path and " " not in path and not path.startswith(("/", "~", ".")) and os.path.exists(path):
            kind = "tree" if os.path.isdir(path) else "blob"
            return f'<a class="path" href="{REPO}/{kind}/main/{path}"><code>{m.group(1)}</code></a>'
        return m.group(0)

    for i in range(0, len(parts), 2):
        parts[i] = re.sub(r"<code>([^<]+)</code>", sub, parts[i])
    return "".join(parts)


def decorate(h, sid):
    # Checkpoints
    def cp(m):
        return (
            f'<section class="cp" aria-label="Checkpoint"><p class="cp-h">Checkpoint</p>'
            f"<p>{m.group(1)}</p>"
            f'<label class="cp-ok"><input type="checkbox" data-cp="{sid}"> I see this</label></section>'
        )

    h = re.sub(r"<p>✅ <strong>Checkpoint:</strong>\s*(.*?)</p>", cp, h, flags=re.S)

    # Callouts
    def note(m):
        body = m.group(1)
        kind = "qnx" if "QNX note" in body[:60] else "warn" if "If every" in body[:60] else "tip"
        return f'<aside class="note {kind}">{body}</aside>'

    h = re.sub(r"<blockquote>\s*(.*?)\s*</blockquote>", note, h, flags=re.S)

    # Code blocks: copy button + quiet shell comments
    def code(m):
        pre = m.group(0)
        pre = re.sub(r"(^|(?<=\s))(#[^\n<]*)", r'<span class="c">\2</span>', pre, flags=re.M)
        return f'<div class="code">{pre}<button class="copy" type="button">Copy</button></div>'

    h = re.sub(r"<pre.*?</pre>", code, h, flags=re.S)
    h = re.sub(r"<table>(.*?)</table>", r'<div class="tw"><table>\1</table></div>', h, flags=re.S)
    return link_repo_paths(h)


# Overview diagram: reuse the one on the project page
site = open(SITE, encoding="utf-8").read()
diagram = re.search(r'<div class="diagram">.*?</svg></div>', site, re.S).group(0)

pages = []  # (id, nav label, h2, minutes, html)
build = dict(sections)["What you'll build"]
build = re.sub(r"```.*?```\s*", "", build, count=1, flags=re.S)
learn = dict(sections)["What you'll learn"]
meta = "".join(f"<tr><th scope=\"row\">{k}</th><td>{inline(v)}</td></tr>" for k, v in meta_rows)
overview = (
    f'<div class="tw"><table class="meta"><tbody>{meta}</tbody></table></div>'
    f"<h3>What you'll build</h3>{diagram}{render(build)}"
    f"<h3>What you'll learn</h3>{render(learn)}"
    '<p class="caveat">Research and demo use only. Not for clinical use.</p>'
)
pages.append(("overview", "Overview", "Before you start", 5, decorate(overview, "overview")))

for heading, body in sections:
    m = re.match(r"Step (\d+)\. (.+?) \((.+)\)$", heading)
    if m:
        n, name, dur = m.groups()
        mins = int(re.search(r"\d+", dur).group(0))
        sid = f"step-{n}"
        nav, h2 = f"{n}. {name}", f"Step {n}. {name}"
        extra = f'<p class="dur">{html.escape(dur)}</p>'
    elif heading in ("What you'll build", "What you'll learn"):
        continue
    else:
        sid = re.sub(r"[^a-z]+", "-", heading.lower()).strip("-")
        nav = h2 = heading
        mins = 3 if heading == "Clean up" else 0
        extra = ""
    pages.append((sid, nav, h2, mins, extra + decorate(render(body), sid)))

# ECG progress strip: one beat per page
CELL = 56
beat = "l10,0 l3,-4 l3,4 l5,0 l2,3 l3,-20 l3,26 l3,-9 l8,0 l5,-6 l5,6 l6,0"
strip = "".join(
    f'<path class="b" data-i="{i}" d="M{i * CELL},30 {beat}"/>' for i in range(len(pages))
)
strip_w = CELL * len(pages)

nav_items = "".join(
    f'<li><a href="#{pid}" data-i="{i}"><span class="tick" aria-hidden="true"></span>'
    f'<span class="nl">{html.escape(label)}</span>'
    f'{f"<span class=nm>{mins} min</span>" if mins else ""}</a></li>'
    for i, (pid, label, _, mins, _) in enumerate(pages)
)

body_pages = []
for i, (pid, label, h2, mins, content) in enumerate(pages):
    prev_a = (
        f'<a class="btn back" href="#{pages[i - 1][0]}">Back</a>' if i else "<span></span>"
    )
    next_a = (
        f'<a class="btn next" href="#{pages[i + 1][0]}">Next: {html.escape(pages[i + 1][2])}</a>'
        if i + 1 < len(pages)
        else f'<a class="btn next" href="{REPO}">Open the repo on GitHub</a>'
    )
    body_pages.append(
        f'<section class="page" id="{pid}" data-min="{mins}" data-step="{pid[5:] if pid.startswith("step-") else ""}" aria-labelledby="h-{pid}">'
        f'<h2 id="h-{pid}" tabindex="-1">{html.escape(h2)}</h2>{content}'
        f'<nav class="pager" aria-label="Step navigation">{prev_a}{next_a}</nav></section>'
    )

total = sum(p[3] for p in pages)
nsteps = sum(1 for p in pages if p[0].startswith("step-"))
css_diagram = "\n".join(
    l for l in re.search(r"<style>(.*?)</style>", site, re.S).group(1).splitlines()
    if re.match(r"\.(diagram|box|bt|edge|zone)|@media \(max-width:560px\)\{\.diagram", l.strip())
)

page = f"""<!DOCTYPE html>
<!-- SPDX-FileCopyrightText: 2026 Jemima Manwana -->
<!-- SPDX-License-Identifier: GPL-3.0-or-later -->
<!-- Generated from docs/codelab.md by scripts/build-codelab-page.py; edit the Markdown, not this file. -->
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Codelab: {html.escape(title)}</title>
<meta name="description" content="{html.escape(tagline)} A hands-on codelab for QNX 8.0, about {total} minutes. Research and demo use only.">
<style>
:root{{
  --paper:#FFF8F6; --grid:#F6D9D5; --grid2:#EDB3AC; --ink:#1B2233; --muted:#5E6675;
  --alarm:#B3122E; --link:#0B6E73; --rule:#E9D6D2; --ok:#0B6E73; --okbg:#E7F3F2; --warnbg:#FCEDEF;
  --head:"Bahnschrift SemiCondensed","Bahnschrift","DIN Condensed","DIN Alternate","Roboto Condensed","Arial Narrow",sans-serif;
  --body:system-ui,-apple-system,"Segoe UI",Roboto,"Helvetica Neue",Arial,sans-serif;
  --mono:ui-monospace,"Cascadia Mono",Consolas,"SF Mono",Menlo,monospace;
}}
*{{box-sizing:border-box}}
html{{background:var(--paper);color:var(--ink);font:17px/1.6 var(--body);scroll-padding-top:10.5rem}}
body{{margin:0}}
a{{color:var(--link);text-underline-offset:.18em}}
a:focus-visible,button:focus-visible,input:focus-visible,summary:focus-visible,h2:focus-visible{{outline:3px solid var(--link);outline-offset:3px;border-radius:2px}}
h2:focus{{outline:none}}
.skip{{position:absolute;left:-999px}} .skip:focus{{left:1rem;top:1rem;z-index:9;background:#fff;padding:.4rem .7rem}}

/* Top bar: title, the ECG progress strip, what's left */
.bar{{position:sticky;top:0;z-index:5;background:var(--paper);border-bottom:1px solid var(--grid2)}}
.bar-in{{max-width:76rem;margin:0 auto;padding:.7rem 1.25rem .55rem;display:grid;grid-template-columns:1fr auto;gap:.15rem 1rem;align-items:end}}
.home{{font:600 .95rem var(--head);color:var(--muted);text-decoration:none}}
.bar h1{{font:600 1.35rem/1.15 var(--head);margin:0;grid-column:1}}
.left{{margin:0;grid-column:2;grid-row:1/3;text-align:right;font-size:.9rem;color:var(--muted);white-space:nowrap}}
.left b{{display:block;font:600 1.05rem var(--head);color:var(--ink)}}
.trace{{grid-column:1/3;display:block;width:100%;height:40px;margin-top:.3rem;
  background-image:linear-gradient(var(--grid) 1px,transparent 1px),linear-gradient(90deg,var(--grid) 1px,transparent 1px);background-size:8px 8px}}
.trace .b{{fill:none;stroke:#B9A5A2;stroke-width:1.6;stroke-linejoin:round;vector-effect:non-scaling-stroke}}
.trace .b.done{{stroke:var(--alarm)}}
.trace .b.now{{stroke:var(--alarm);stroke-width:2.6}}
@media (prefers-reduced-motion:no-preference){{
  .trace .b.now{{stroke-dasharray:1;stroke-dashoffset:1;animation:draw .7s ease-out forwards}}
  @keyframes draw{{to{{stroke-dashoffset:0}}}}
}}

/* Layout */
.wrap{{max-width:76rem;margin:0 auto;padding:0 1.25rem;display:grid;grid-template-columns:17rem minmax(0,1fr);gap:2.5rem}}
.toc{{position:sticky;top:7.2rem;align-self:start;max-height:calc(100vh - 8rem);overflow:auto;padding:1.4rem 0 2rem}}
.toc summary{{font:600 1rem var(--head);cursor:pointer;padding:.5rem 0;list-style:none}}
.toc summary::-webkit-details-marker{{display:none}}
.toc ol{{list-style:none;margin:0;padding:0}}
.toc nav a{{display:grid;grid-template-columns:1.1rem 1fr auto;gap:.5rem;align-items:baseline;padding:.42rem .5rem;border-radius:4px;color:var(--ink);text-decoration:none;font-size:.93rem;line-height:1.35}}
.toc nav a:hover{{background:#fff}}
.toc nav a[aria-current="step"]{{background:#fff;box-shadow:inset 3px 0 0 var(--alarm);font-weight:600}}
.tick{{width:.8rem;height:.8rem;border:1.5px solid #C9B9B6;border-radius:50%;align-self:center}}
.toc nav a.done .tick{{border-color:var(--ok);background:var(--ok) url("data:image/svg+xml,%3Csvg xmlns='http://www.w3.org/2000/svg' viewBox='0 0 10 10'%3E%3Cpath d='M2 5.2l2 2 4-4.4' fill='none' stroke='white' stroke-width='1.6'/%3E%3C/svg%3E") center/100% no-repeat}}
.nm{{color:var(--muted);font-size:.82rem;white-space:nowrap}}
.tools{{margin-top:1rem;padding-top:.9rem;border-top:1px solid var(--rule);display:flex;flex-direction:column;gap:.35rem;align-items:flex-start}}
.link-btn{{background:none;border:0;padding:0;font:inherit;font-size:.9rem;color:var(--link);text-decoration:underline;text-underline-offset:.18em;cursor:pointer}}

main{{min-width:0;padding:1.4rem 0 4rem;max-width:46rem}}
.page{{padding-bottom:1rem}}
.js .page[hidden]{{display:none}}
.all .page{{border-bottom:1px solid var(--grid2);margin-bottom:2rem}}
h2{{font:600 clamp(1.7rem,4vw,2.25rem)/1.1 var(--head);margin:.4rem 0 .5rem}}
h3{{font:600 1.3rem/1.2 var(--head);margin:2rem 0 .6rem}}
.dur{{color:var(--muted);margin:0 0 1.2rem;font-size:.95rem}}
p,ul,ol{{margin:0 0 1rem}}
li{{margin:.25rem 0}} li>.code{{margin:.6rem 0}}
code{{font-family:var(--mono);font-size:.88em;background:#fff;border:1px solid var(--rule);border-radius:3px;padding:.05em .3em;overflow-wrap:anywhere}}
a.path code{{border-color:#B9D9D7}}
.code{{position:relative;margin:0 0 1.1rem}}
.code pre{{background:var(--ink);color:#F3EEEC;border-radius:4px;padding:1rem 1.1rem;padding-right:4.6rem;overflow-x:auto;margin:0;font:14.5px/1.65 var(--mono);tab-size:4}}
.code pre code{{background:none;border:0;padding:0;font-size:inherit;color:inherit;overflow-wrap:normal}}
.code .c{{color:#A9B0BC}}
.copy{{position:absolute;top:.5rem;right:.5rem;font:600 .8rem var(--body);color:var(--ink);background:#F3EEEC;border:0;border-radius:3px;padding:.3rem .6rem;cursor:pointer;min-height:32px}}
.copy:hover{{background:#fff}}
.no-js .copy{{display:none}}

.cp{{border:1.5px solid var(--ok);background:var(--okbg);border-radius:4px;padding:.8rem 1rem .7rem;margin:1.4rem 0}}
.cp-h{{font:600 1.05rem var(--head);color:var(--ok);margin:0 0 .3rem}}
.cp p{{margin:0 0 .6rem}}
.cp-ok{{display:inline-flex;align-items:center;gap:.5rem;font-weight:600;font-size:.95rem;cursor:pointer;min-height:44px}}
.cp-ok input{{width:1.2rem;height:1.2rem;accent-color:var(--ok);margin:0}}
.note{{border-left:3px solid var(--ink);background:#fff;padding:.8rem 1rem;margin:1.4rem 0;border-radius:0 4px 4px 0}}
.note p:last-child{{margin:0}}
.note.qnx{{border-left-color:var(--alarm)}}
.note.warn{{background:var(--warnbg);border-left-color:var(--alarm)}}
.note.tip{{border-left-color:var(--ok)}}
.caveat{{color:var(--muted);font-size:.95rem}}
.tw{{overflow-x:auto;margin:0 0 1.2rem}}
table{{border-collapse:collapse;width:100%;font-size:.93rem}}
th,td{{text-align:left;vertical-align:top;padding:.55rem .7rem .55rem 0;border-bottom:1px solid var(--rule)}}
thead th{{font:600 1rem var(--head);border-bottom:1.5px solid var(--ink)}}
.meta th{{font:600 1rem var(--head);width:6.5rem}}
.meta tr:first-child th,.meta tr:first-child td{{border-top:1.5px solid var(--ink)}}
{css_diagram}
.diagram{{margin:0 0 1.2rem}}

.pager{{display:flex;justify-content:space-between;gap:1rem;margin-top:2.4rem;padding-top:1.2rem;border-top:1px solid var(--rule)}}
.btn{{display:inline-flex;align-items:center;min-height:44px;padding:.55rem 1rem;border-radius:4px;text-decoration:none;font-weight:600;font-size:.95rem}}
.btn.back{{color:var(--ink);border:1.5px solid var(--ink)}}
.btn.next{{background:var(--ink);color:#fff;text-align:right}}
.btn.next:hover{{background:var(--alarm)}}
.no-js .pager,.all .pager{{display:none}}
footer{{border-top:1px solid var(--rule);color:var(--muted);font-size:.88rem;padding:1.5rem 1.25rem 3rem;max-width:76rem;margin:0 auto}}
.sr{{position:absolute;width:1px;height:1px;overflow:hidden;clip:rect(0 0 0 0)}}

@media (max-width:860px){{
  html{{scroll-padding-top:7.5rem}}
  .wrap{{grid-template-columns:1fr;gap:0}}
  .toc{{position:static;max-height:none;padding:.6rem 0 0;border-bottom:1px solid var(--rule)}}
  .toc summary::after{{content:" (show)";color:var(--muted);font-weight:400}}
  .toc[open] summary::after{{content:" (hide)"}}
  .left{{font-size:.8rem}} .left b{{font-size:.95rem}}
  .bar h1{{font-size:1.1rem}}
}}
@media (max-width:560px){{
  html{{font-size:16px}}
  .home{{display:none}}
  .code pre{{font-size:13.5px}}
  .btn.next{{max-width:70%}}
}}
@media print{{
  .bar,.toc,.pager,.copy,.cp-ok,.skip{{display:none!important}}
  .wrap{{display:block}} .page{{display:block!important}}
  .code pre{{background:#fff;color:#000;border:1px solid #999;white-space:pre-wrap}}
}}
</style>
</head>
<body class="no-js">
<a class="skip" href="#main">Skip to the step</a>
<header class="bar"><div class="bar-in">
  <a class="home" href="../">qnx-sdc</a>
  <h1>{html.escape(title)}</h1>
  <p class="left" id="left" aria-live="polite"><b>{nsteps} steps</b>about {total} min</p>
  <svg class="trace" viewBox="0 0 {strip_w} 40" preserveAspectRatio="none" aria-hidden="true">{strip}</svg>
</div></header>

<div class="wrap">
<details class="toc" id="toc" open>
  <summary>Steps</summary>
  <nav aria-label="Codelab steps"><ol>{nav_items}</ol></nav>
  <div class="tools">
    <button class="link-btn" type="button" id="all">Show all steps on one page</button>
    <button class="link-btn" type="button" id="reset">Clear my checkpoints</button>
    <a href="{REPO}/blob/main/docs/codelab.md" style="font-size:.9rem">Read it as Markdown</a>
  </div>
</details>
<main id="main">
{"".join(body_pages)}
</main>
</div>
<p class="sr" id="say" aria-live="polite"></p>
<footer>
  <p>By Jemima Manwana, GPL-3.0-or-later. Something not matching a checkpoint? <a href="{REPO}/issues/new">Open an issue</a>.</p>
  <p>QNX is a trademark of BlackBerry Limited. Dräger is a trademark of Drägerwerk AG &amp; Co. KGaA. IEEE 11073 is a standard of the IEEE. This project is not affiliated with or endorsed by them.</p>
</footer>
<script>
(() => {{
  const b = document.body; b.classList.replace("no-js", "js");
  const pages = [...document.querySelectorAll(".page")];
  const links = [...document.querySelectorAll(".toc a[data-i]")];
  const beats = [...document.querySelectorAll(".trace .b")];
  const left = document.getElementById("left"), say = document.getElementById("say");
  const toc = document.getElementById("toc");
  const KEY = "qnxsdc-codelab-v1";
  let st; try {{ st = JSON.parse(localStorage.getItem(KEY)) || {{}}; }} catch (e) {{ st = {{}}; }}
  st.cp = st.cp || {{}}; st.seen = st.seen || {{}};
  const save = () => {{ try {{ localStorage.setItem(KEY, JSON.stringify(st)); }} catch (e) {{}} }};
  let cur = 0;

  function marks() {{
    pages.forEach((p, i) => {{
      const boxes = [...p.querySelectorAll("[data-cp]")];
      const done = boxes.length ? boxes.every(x => x.checked) : !!st.seen[p.id];
      links[i].classList.toggle("done", done);
      links[i].setAttribute("aria-label", links[i].querySelector(".nl").textContent + (done ? ", done" : ""));
    }});
  }}
  function show(i, focus) {{
    i = Math.max(0, Math.min(pages.length - 1, i)); cur = i;
    if (!b.classList.contains("all")) pages.forEach((p, k) => p.hidden = k !== i);
    links.forEach((a, k) => k === i ? a.setAttribute("aria-current", "step") : a.removeAttribute("aria-current"));
    beats.forEach((s, k) => {{ s.classList.toggle("done", k < i); s.classList.remove("now"); }});
    void beats[i].getBoundingClientRect(); beats[i].classList.add("now");
    const mins = pages.slice(i).reduce((t, p) => t + (+p.dataset.min || 0), 0);
    const name = pages[i].querySelector("h2").textContent;
    const step = pages[i].dataset.step;
    left.innerHTML = `<b>${{step ? `Step ${{step}} of {nsteps}` : name}}</b>` + (mins ? `about ${{mins}} min left` : i === pages.length - 1 ? "you're done" : "");
    document.title = name + " (qnx-sdc codelab)";
    st.seen[pages[i].id] = 1; st.last = pages[i].id; save(); marks();
    if (focus) {{
      if (b.classList.contains("all")) pages[i].scrollIntoView();
      else {{ window.scrollTo(0, 0); pages[i].querySelector("h2").focus({{preventScroll: true}}); }}
      if (matchMedia("(max-width:860px)").matches) toc.open = false;
    }}
  }}
  const idx = id => pages.findIndex(p => p.id === id);
  function route(focus) {{
    const id = decodeURIComponent(location.hash.slice(1));
    let i = idx(id);
    if (i < 0) {{ const inner = id && document.getElementById(id); i = inner ? pages.findIndex(p => p.contains(inner)) : -1; }}
    show(i < 0 ? 0 : i, focus);
  }}
  addEventListener("hashchange", () => route(true));
  addEventListener("keydown", e => {{
    if (e.altKey || e.ctrlKey || e.metaKey || e.shiftKey || /INPUT|TEXTAREA|SELECT/.test(e.target.tagName)) return;
    if (b.classList.contains("all")) return;
    const go = e.key === "ArrowRight" ? cur + 1 : e.key === "ArrowLeft" ? cur - 1 : null;
    if (go === null || go < 0 || go >= pages.length) return;
    location.hash = pages[go].id;
  }});

  document.querySelectorAll("[data-cp]").forEach((x, n) => {{
    const k = x.dataset.cp + ":" + n; x.checked = !!st.cp[k];
    x.addEventListener("change", () => {{ st.cp[k] = x.checked; save(); marks();
      say.textContent = x.checked ? "Checkpoint marked as done." : "Checkpoint cleared."; }});
  }});
  document.getElementById("reset").addEventListener("click", () => {{
    st = {{cp: {{}}, seen: {{}}}}; save();
    document.querySelectorAll("[data-cp]").forEach(x => x.checked = false); show(cur, false);
    say.textContent = "Checkpoints cleared.";
  }});
  const allBtn = document.getElementById("all");
  allBtn.addEventListener("click", () => {{
    const on = b.classList.toggle("all");
    allBtn.textContent = on ? "Show one step at a time" : "Show all steps on one page";
    pages.forEach((p, k) => p.hidden = on ? false : k !== cur);
    say.textContent = on ? "Showing all steps." : "Showing one step at a time.";
  }});

  document.querySelectorAll(".copy").forEach(btn => btn.addEventListener("click", async () => {{
    const text = btn.parentElement.querySelector("pre").innerText.replace(/\\n$/, "");
    let ok = false;
    try {{ await navigator.clipboard.writeText(text); ok = true; }} catch (e) {{
      const r = document.createRange(); r.selectNodeContents(btn.parentElement.querySelector("pre"));
      const s = getSelection(); s.removeAllRanges(); s.addRange(r);
    }}
    btn.textContent = ok ? "Copied" : "Press Ctrl+C"; say.textContent = ok ? "Copied to the clipboard." : "Text selected.";
    setTimeout(() => btn.textContent = "Copy", 1600);
  }}));

  if (matchMedia("(max-width:860px)").matches) toc.open = false;
  if (!location.hash && st.last && idx(st.last) > 0) history.replaceState(null, "", "#" + st.last);
  route(false);
  if (!b.classList.contains("all")) {{ window.scrollTo(0, 0); addEventListener("load", () => requestAnimationFrame(() => window.scrollTo(0, 0))); }}
}})();
</script>
</body>
</html>
"""

os.makedirs(os.path.dirname(OUT), exist_ok=True)
open(OUT, "w", encoding="utf-8").write(page)
print(f"{OUT}: {len(pages)} pages, {total} min, {len(page)} bytes", file=sys.stderr)
