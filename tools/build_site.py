#!/usr/bin/env python3
"""Build the personal website (site/) from the LaTeX CV files.

Usage, from the site root:   python3 tools/build_site.py

Source of truth (edit these in Overleaf, then paste the changed files here):
    Jesus_Vazquez_CV/cv.tex          section order (\\input lines)
    Jesus_Vazquez_CV/cv/*.tex        one file per CV section
    tools/abstracts.json             optional abstracts, keyed by paper slug
    content/cv/VAZQUEZ-CV.pdf        the compiled CV (copied to site/cv/)

Generated pages:  site/index.html, site/research/, site/publications/, site/cv/
Static files that this script does not touch:  site/assets/  (style.css, site.js, images)
"""
import datetime
import html
import json
import re
import shutil
import sys
import unicodedata
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
CV_DIR = ROOT / "Jesus_Vazquez_CV"
SECTIONS_DIR = CV_DIR / "cv"
ABSTRACTS = ROOT / "tools" / "abstracts.json"
PDF_SRC = ROOT / "content" / "cv" / "VAZQUEZ-CV.pdf"
OUT = ROOT / "site"

BUILD_ID = datetime.datetime.now().strftime("%Y%m%d%H%M%S")  # busts browser caches
NAME = "Jesus E. Vazquez"
EMAIL_USER, EMAIL_DOMAIN = "jvazqu18", "jh.edu"
LINKS = [
    ("Google Scholar", "https://scholar.google.com/citations?user=QywOz04AAAAJ"),
    ("ORCID", "https://orcid.org/0000-0002-3166-1632"),
    ("GitHub", "https://github.com/jesusepfvazquez"),
    ("LinkedIn", "https://www.linkedin.com/in/jesusepfvazquez/"),
]
SKIP_SECTIONS = set()  # kept off the public page; the PDF still has them

# ------------------------------------------------------------------ research areas
AREAS = [
    {
        "title": "Right-Censored Covariates and Confounders",
        "blurb": "Regression and causal inference when a time-to-event covariate or confounder is only partly observed.",
        "keywords": ["censored covariate", "missing covariate", "outcome dependent right",
                     "conditional mean imputation", "target trial", "right-censored confounder",
                     "right-censored marker", "latent severity"],
        "text": (
            "In many cohort studies, a covariate is a time-to-event variable that is only partly "
            "observed. In Huntington disease studies, for example, age at clinical diagnosis is "
            "unknown for participants who have not yet been diagnosed at their last visit. I develop "
            "robust and efficient estimators for regression models with right-censored covariates "
            "and study the links between right-censored and missing covariates. I also formalize "
            "identification conditions for observational studies in which a confounder, or its "
            "proxy, is right-censored. The estimators are applied to Huntington disease progression data."
        ),
    },
    {
        "title": "Federated Learning with Incomplete Data",
        "blurb": "Joint inference across clinical sites without sharing individual-level data.",
        "keywords": ["federated"],
        "text": (
            "Clinical sites often cannot share individual-level data, and each site can have its own "
            "missingness patterns. I develop federated inverse probability weighting estimators that "
            "combine site-level summaries into valid joint inference, together with a variance "
            "correction that accounts for the estimated weights."
        ),
    },
    {
        "title": "Huntington Disease Applications",
        "blurb": "Methods motivated by, and applied to, Huntington disease cohorts.",
        "keywords": ["huntington"],
        "text": (
            "The methods above are motivated by studies of Huntington disease. Applied projects with "
            "clinical collaborators cover disease progression, family-level outcomes, and clinical "
            "characteristics of patients across cohorts."
        ),
    },
    {
        "title": "Applied Collaborations",
        "blurb": "Statistical design and analysis with clinical and public health collaborators.",
        "keywords": [],
        "text": (
            "I collaborate with clinical and public health researchers on statistical design and "
            "analysis. Recent projects cover cardiovascular and kidney health after preterm birth, "
            "pulmonary infection, dermatology, physical activity measurement, neuroimaging, and "
            "environmental health."
        ),
    },
]

# ================================================================== LaTeX -> HTML
_unknown = set()
ACCENT = {"'": "\u0301", "`": "\u0300", "^": "\u0302", '"': "\u0308", "~": "\u0303"}
SYMBOLS = {"&": "&amp;", "%": "%", "$": "$", "#": "#", "_": "_", "{": "{", "}": "}",
           " ": " ", ",": " ", ";": " ", ":": " ", "!": ""}
IGNORE_CMDS = {"footnotesize", "small", "large", "Large", "scriptsize", "normalsize", "noindent",
               "centering", "par", "relax", "hfill", "medskip", "smallskip", "bigskip"}
SPACE_CMDS = {"enskip", "quad", "qquad", "thinspace"}


def strip_comments(s):
    return re.sub(r"(?<!\\)%[^\n]*", "", s)


def read_group(s, i):
    """s[i] == '{'. Return (raw inside, index after the matching '}')."""
    depth = 0
    for j in range(i, len(s)):
        c = s[j]
        if c == "\\":
            continue
        if c == "{" and (j == 0 or s[j - 1] != "\\"):
            depth += 1
        elif c == "}" and (j == 0 or s[j - 1] != "\\"):
            depth -= 1
            if depth == 0:
                return s[i + 1:j], j + 1
    raise ValueError("unbalanced braces near: " + s[i:i + 80])


def read_arg(s, i):
    while i < len(s) and s[i].isspace():
        i += 1
    if i < len(s) and s[i] == "{":
        return read_group(s, i)
    return (s[i] if i < len(s) else ""), i + 1


def _math(m):
    m = m.replace(" ", "")
    if m in ("^*", "^{*}"):
        return "*"
    if m in ("^{\\dagger}", "^\\dagger"):
        return "†"
    return html.escape(re.sub(r"[\\{}^]", "", m))


def _accent(mark, s, i):
    if i < len(s) and s[i] == "{":
        arg, i = read_group(s, i)
    else:
        arg, i = (s[i] if i < len(s) else ""), i + 1
    arg = arg.strip()
    if arg in ("\\i", "i"):
        arg = "i"
    ch = arg[:1]
    return unicodedata.normalize("NFC", ch + ACCENT[mark]) + arg[1:], i


def _conv(s, i, in_group):
    out = []
    n = len(s)
    while i < n:
        c = s[i]
        if c == "}":
            i += 1
            if in_group:
                return "".join(out), i
            continue
        if c == "{":
            body, i = _conv(s, i + 1, True)
            out.append(body)
            continue
        if c == "~":
            out.append("\u00a0")
            i += 1
            continue
        if c == "$":
            j = s.find("$", i + 1)
            if j < 0:
                i += 1
                continue
            out.append(_math(s[i + 1:j]))
            i = j + 1
            continue
        if c == "\\":
            m = re.match(r"\\([A-Za-z]+)\*?[ \t]*", s[i:])
            if m:
                name, i = m.group(1), i + m.end()
                if name in ("bf", "bfseries", "it", "itshape", "em", "sl"):
                    body, i = _conv(s, i, in_group)
                    tag = "strong" if name in ("bf", "bfseries") else "em"
                    out.append(f"<{tag}>{body}</{tag}>")
                    return "".join(out), i
                if name in ("textbf", "textit", "emph", "underline", "textsc", "text", "mbox",
                            "textsubscript", "textsuperscript", "textrm", "textsf"):
                    arg, i = read_arg(s, i)
                    body = _conv(arg, 0, False)[0]
                    tag = {"textbf": "strong", "textit": "em", "emph": "em",
                           "textsubscript": "sub", "textsuperscript": "sup"}.get(name)
                    out.append(f"<{tag}>{body}</{tag}>" if tag else body)
                elif name == "href":
                    url, i = read_arg(s, i)
                    text, i = read_arg(s, i)
                    url = re.sub(r"\\([_%&#])", r"\1", url.strip())
                    body = _conv(text, 0, False)[0] or html.escape(url)
                    out.append(f'<a href="{html.escape(url, quote=True)}" target="_blank" '
                               f'rel="noopener">{body}</a>')
                elif name in ("newline", "linebreak"):
                    out.append(" ")
                elif name == "cdotp":
                    out.append("·")
                elif name in SPACE_CMDS:
                    out.append(" ")
                elif name == "i":
                    out.append("i")
                elif name in ("hspace", "vspace", "color"):
                    _, i = read_arg(s, i)
                elif name in IGNORE_CMDS:
                    pass
                else:
                    _unknown.add(name)
                continue
            nxt = s[i + 1:i + 2]
            if nxt == "\\":
                out.append(" ")
                i += 2
            elif nxt in ACCENT:
                text, i = _accent(nxt, s, i + 2)
                out.append(html.escape(text))
            elif nxt in SYMBOLS:
                out.append(SYMBOLS[nxt])
                i += 2
            else:
                i += 2
            continue
        if s.startswith("---", i):
            out.append("—")
            i += 3
        elif s.startswith("--", i):
            out.append("–")
            i += 2
        elif s.startswith("``", i):
            out.append("“")
            i += 2
        elif s.startswith("''", i):
            out.append("”")
            i += 2
        else:
            out.append(html.escape(c, quote=False))
            i += 1
    return "".join(out), i


def conv(s):
    s = strip_comments(s)
    s = re.sub(r"\\vskip\s*-?[\d.]+\s*(?:em|ex|pt|cm|mm)", "", s)
    out = re.sub(r"\s+", " ", _conv(s, 0, False)[0]).strip()
    out = re.sub(r"\s*\(GPA:[^)]*\)", "", out)  # GPA stays in the PDF only
    return re.sub(r"\s*\([^()]*@[^()]*\)", "", out)  # referee emails stay in the PDF only


def plain(h):
    return html.unescape(re.sub(r"<[^>]+>", "", h)).strip()


def slug(s):
    return re.sub(r"[^a-z0-9]+", "-", plain(s).lower()).strip("-")


# ================================================================== CV parser
def split_items(raw):
    return [x for x in re.split(r"\\item\b", raw)[1:] if x.strip()]


def honors_in(raw):
    """All \\cvhonor{a}{b}{c}{d} groups inside raw text."""
    res = []
    for m in re.finditer(r"\\cvhonor\b", raw):
        i, args = m.end(), []
        for _ in range(4):
            a, i = read_arg(raw, i)
            args.append(a)
        res.append(args)
    return res


def parse_section(body):
    """Return a list of blocks: sub, entry, list, honor."""
    blocks = []
    pos = 0
    pat = re.compile(r"\\(cvsubsection|cventry|cvparagraph|cvhonor)\b")
    while True:
        m = pat.search(body, pos)
        if not m:
            break
        kind, i = m.group(1), m.end()
        if kind == "cvsubsection":
            arg, i = read_arg(body, i)
            blocks.append(("sub", conv(arg)))
        elif kind == "cventry":
            args = []
            for _ in range(5):
                a, i = read_arg(body, i)
                args.append(a)
            blocks.append(("entry", args))
        elif kind == "cvparagraph":
            arg, i = read_arg(body, i)
            e = re.search(r"\\begin\{etaremune\}(.*)\\end\{etaremune\}", arg, re.S)
            items = []
            for it in split_items(e.group(1) if e else arg):
                sub = []
                hm = re.search(r"\\begin\{cvhonors_smaller\}(.*?)\\end\{cvhonors_smaller\}", it, re.S)
                if hm:
                    sub = honors_in(hm.group(1))
                    it = it[:hm.start()] + it[hm.end():]
                items.append((it, sub))
            blocks.append(("list", items))
        else:  # cvhonor
            args = []
            for _ in range(4):
                a, i = read_arg(body, i)
                args.append(a)
            blocks.append(("honor", args))
        pos = i
    return blocks


def parse_cv():
    order = re.findall(r"^\s*\\input\{cv/([^}]+?)(?:\.tex)?\}", (CV_DIR / "cv.tex").read_text(
        encoding="utf-8"), re.M)
    sections = []
    for name in order:
        if name in SKIP_SECTIONS:
            continue
        text = strip_comments((SECTIONS_DIR / f"{name}.tex").read_text(encoding="utf-8"))
        m = re.search(r"\\cvsection\{", text)
        title, end = read_group(text, m.end() - 1)
        sections.append({"file": name, "title": conv(title), "blocks": parse_section(text[end:])})
    return sections


# ------------------------------------------------------------------ CV rendering
def desc_html(raw):
    raw = raw.strip()
    if not raw:
        return ""
    m = re.search(r"\\begin\{cvitems\}(.*?)\\end\{cvitems\}", raw, re.S)
    lead = conv(raw[:m.start()]) if m else conv(raw)
    parts = f"<p>{lead}</p>" if lead else ""
    if m:
        items = "".join(f"<li>{conv(x)}</li>" for x in split_items(m.group(1)))
        parts += f"<ul>{items}</ul>"
    return parts


def date_html(d):
    return conv(d).replace(" - ", " – ")


def render_entry(a, bold_sub=False):
    role, org, loc, date, desc = a
    role_h, org_h, loc_h, date_h = conv(role), conv(org), conv(loc), date_html(date)
    head = org_h or role_h
    sub = role_h if org_h else ""
    sub_h = (f'<span class="deg">{sub}</span>' if bold_sub else f"<em>{sub}</em>") if sub else ""
    meta = " · ".join(x for x in (sub_h, loc_h) if x)
    return {
        "date": date_h,
        "html": f'<h4>{head}</h4>' + (f'<p class="meta">{meta}</p>' if meta else "") + desc_html(desc),
    }


def render_blocks(blocks, bold_sub=False):
    out, entries, honors = [], [], []

    def flush_entries():
        nonlocal entries
        if entries:
            out.append('<div class="entries">' + "".join(
                f'<article class="entry"><div class="entry-date">{e["date"]}</div>'
                f'<div class="entry-body">{e["html"]}</div></article>' for e in entries) + "</div>")
            entries = []

    def flush_honors():
        nonlocal honors
        if honors:
            rows = "".join(
                f'<article class="entry"><div class="entry-date">{date_html(h[3])}</div><div class="entry-body">'
                f'<h4>{conv(h[0])}</h4><p class="meta">{conv(h[1])}'
                + (f" · {conv(h[2])}" if conv(h[2]) else "") + "</p></div></article>" for h in honors)
            out.append(f'<div class="entries">{rows}</div>')
            honors = []

    for kind, val in blocks:
        if kind != "entry":
            flush_entries()
        if kind != "honor":
            flush_honors()
        if kind == "sub":
            if val.startswith("†") or val.startswith("<sup"):
                out.append(f'<p class="note">{val}</p>')
            else:
                out.append(f'<h3 class="subhead">{val}</h3>')
        elif kind == "entry":
            role, org, loc, date, desc = val
            has_desc = bool(strip_comments(desc).strip())
            if not (conv(org) or conv(loc) or conv(date) or has_desc):
                flush_entries()
                out.append(f'<p class="note">{conv(role)}</p>')  # legend row
            elif not (conv(org) or conv(loc) or conv(date)) and entries:
                # continuation row (e.g. a second degree printed under the first)
                entries[-1]["html"] += f'<h5>{conv(role)}</h5>' + desc_html(desc)
            else:
                entries.append(render_entry(val, bold_sub))
        elif kind == "list":
            lis = []
            for raw, sub in val:
                extra = ""
                if sub:
                    extra = "<ul class=\"venues\">" + "".join(
                        f"<li>{conv(h[0])}, {conv(h[1])}, {conv(h[2])}, {conv(h[3])}</li>"
                        for h in sub) + "</ul>"
                lis.append(f"<li>{conv(raw)}{extra}</li>")
            out.append(f'<ol class="cv-list" reversed>{"".join(lis)}</ol>')
        elif kind == "honor":
            honors.append(val)
    flush_entries()
    flush_honors()
    return "".join(out)


# ================================================================== papers
STATUS = {"Under Review": "review", "Published Peer-Reviewed": "published",
          "In Progress": "progress", "Published Abstracts": "abstract"}
TYPE_LABEL = {"published": "Journal article", "review": "Preprint", "abstract": "Conference abstract"}
MONTHS = {m: i + 1 for i, m in enumerate(
    ["jan", "feb", "mar", "apr", "may", "jun", "jul", "aug", "sep", "oct", "nov", "dec"])}


def parse_papers():
    text = strip_comments((SECTIONS_DIR / "papers.tex").read_text(encoding="utf-8"))
    papers = []
    for sec in re.split(r"\\cvsubsection\{", text)[1:]:
        sec = "{" + sec
        name, end = read_group(sec, 0)
        status = STATUS.get(plain(conv(name)))
        if not status:
            continue
        body = re.search(r"\\begin\{etaremune\}(.*?)\\end\{etaremune\}", sec[end:], re.S)
        for item in split_items(body.group(1)):
            papers.append(parse_paper(item, status))
    return papers


def parse_paper(raw, status):
    raw = raw.strip()
    idx = raw.index("\\textbf{")
    authors_raw = raw[:idx].strip()
    title, end = read_group(raw, idx + len("\\textbf"))
    rest = raw[end:]
    venue = ""
    m = re.search(r"\\textit\{", rest)
    if m:
        venue = plain(conv(read_group(rest, m.end() - 1)[0])).rstrip(".")
    url = label = ""
    m = re.search(r"\\href\{", rest)
    if m:
        url, j = read_group(rest, m.end() - 1)
        label = plain(conv(read_group(rest, j)[0]))
    date = ""
    m = re.search(r"([A-Za-z]{3})[a-z]* (\d{1,2}), (20\d\d)", rest)
    if m and m.group(1).lower() in MONTHS:
        date = f"{m.group(3)}-{MONTHS[m.group(1).lower()]:02d}-{int(m.group(2)):02d}"
    else:
        y = re.search(r"\b(20\d\d)\b", rest)
        if y:
            date = f"{y.group(1)}-01-01"
    authors = [a.strip() for a in authors_raw.split(";") if a.strip()]
    p = {"title": plain(conv(title)).rstrip("."), "title_html": conv(title).rstrip("."), "authors": authors, "venue": venue,
         "url": url.strip(), "label": label, "date": date, "year": date[:4], "status": status}
    first = re.sub(r"[^a-z]", "", plain(conv(authors[0])).split(",")[0].lower())
    words = [w for w in re.findall(r"[a-z0-9]+", p["title"].lower())
             if w not in {"a", "an", "the", "of", "in", "for", "and", "with", "to", "from", "on"}]
    p["slug"] = "-".join([first, p["year"] or "nd"] + words[:4])
    return p


def authors_html(p):
    parts = []
    for a in p["authors"]:
        h = conv(a)
        parts.append(f'<span class="me">{h}</span>' if "vazquez" in plain(h).lower()[:8] else h)
    text = "; ".join(parts)
    return text if plain(text).endswith((".", "†")) else text + "."


def link_html(p):
    if not p["url"]:
        return ""
    return f' <a class="plink" href="{html.escape(p["url"], quote=True)}" target="_blank" rel="noopener">{html.escape(p["label"] or "Link")}</a>'


def status_chip(p):
    label = {"published": "Published", "review": "Under review", "progress": "In preparation",
             "abstract": "Abstract"}[p["status"]]
    return f'<span class="chip {p["status"]}">{label}</span>'


def venue_year(p):
    if p["status"] in ("published", "abstract"):
        return f'<em>{html.escape(p["venue"])}</em>, {p["year"]}' if p["venue"] else p["year"]
    if p["status"] == "review":
        v = f'<em>{html.escape(p["venue"])}</em>, ' if p["venue"] else ""
        return v + "expected 2026"
    return ""


def paper_li(p, abstracts=None, with_type=False):
    ab = (abstracts or {}).get(p["slug"], "")
    ab_html = ""
    if ab:
        ab_html = ('<details class="abs"><summary>Abstract</summary><p>'
                   + html.escape(ab).replace("\\n", "<br>").replace("\n", "<br>") + "</p></details>")
    title = p["title_html"]
    return (f'<li class="paper"><div class="paper-title">{title}</div>'
            f'<div class="paper-authors">{authors_html(p)}</div>'
            f'<div class="paper-venue">{status_chip(p)} {venue_year(p)}{link_html(p)}</div>{ab_html}</li>')


# ================================================================== page shell
def shell(title, path, body, description):
    nav = [("Home", "/"), ("Research", "/research/"), ("Publications", "/publications/"),
           ("Talks and Teaching", "/talks/"), ("PANO Lab", "/mentoring/"), ("Other Opportunities", "/opportunities/"), ("CV", "/cv/")]
    cur = ' class="active" aria-current="page"'
    links = "".join(f'<a href="{u}"{cur if u == path else ""}>{t}</a>' for t, u in nav)
    today = datetime.date.today().strftime("%B %d, %Y").replace(" 0", " ")
    ext = " · ".join(f'<a href="{u}" target="_blank" rel="noopener">{t}</a>' for t, u in LINKS)
    full_title = NAME if path == "/" else f"{title} · {NAME}"
    return f"""<!doctype html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>{html.escape(full_title)}</title>
<meta name="description" content="{html.escape(description, quote=True)}">
<link rel="icon" href="/favicon.ico?v={BUILD_ID}" sizes="any">
<link rel="icon" type="image/png" sizes="32x32" href="/assets/favicon-32.png?v={BUILD_ID}">
<link rel="apple-touch-icon" href="/assets/apple-touch-icon.png?v={BUILD_ID}">
<link rel="stylesheet" href="/assets/style.css?v={BUILD_ID}">
</head>
<body>
<header class="site-header"><div class="wrap bar">
  <a class="brand" href="/">{NAME}</a>
  <nav class="nav" aria-label="Main">{links}</nav>
</div></header>
<main>
{body}
</main>
<footer class="site-footer"><div class="wrap foot">
  <div>
    <div class="foot-name">{NAME}, Ph.D.</div>
    <div>Department of Biostatistics, Johns Hopkins Bloomberg School of Public Health</div>
    <div><a class="mail" data-u="{EMAIL_USER}" data-d="{EMAIL_DOMAIN}" href="#">{EMAIL_USER} [at] {EMAIL_DOMAIN}</a></div>
  </div>
  <div class="foot-right">
    <div>{ext}</div>
    <div class="muted">Updated {today}</div>
  </div>
</div></footer>
<script src="/assets/site.js?v={BUILD_ID}"></script>
<script data-goatcounter="https://jesusepfvazquez.goatcounter.com/count" async src="https://gc.zgo.at/count.js"></script>
</body>
</html>
"""


def write(path, text):
    p = OUT / path
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(text, encoding="utf-8")


# ================================================================== pages
def assign_areas(papers):
    buckets = [[] for _ in AREAS]
    for p in papers:
        if p["status"] == "abstract":
            continue
        t = p["title"].lower()
        for i, area in enumerate(AREAS):
            if any(k in t for k in area["keywords"]) or i == len(AREAS) - 1:
                buckets[i].append(p)
                break
    order = {"published": 0, "review": 1, "progress": 2}
    for b in buckets:
        b.sort(key=lambda p: (order[p["status"]], -int(p["year"] or 0)))
    return buckets


def page_home(papers, abstracts):
    buckets = assign_areas(papers)
    rows = ""
    for n, (area, items) in enumerate(zip(AREAS, buckets), 1):
        rows += (f'<a class="area-row" href="/research/#{slug(area["title"])}">'
                 f'<span class="num">{n:02d}</span><span class="area-title">{area["title"]}</span>'
                 f'<span class="area-text">{html.escape(area["blurb"])}</span></a>')
    recent = sorted([p for p in papers if p["status"] in ("published", "review")],
                    key=lambda p: (p["date"], p["status"] == "published"), reverse=True)[:5]
    recent_html = "".join(paper_li(p) for p in recent)
    news_items = json.loads((ROOT / "tools" / "news.json").read_text(encoding="utf-8"))
    NEWS_EXTRA = ' class="news-extra"'
    news_html = "".join(
        f'<li{NEWS_EXTRA if k >= 5 else ""}><span class="news-date">{html.escape(n["date"])}</span>'
        + (f'<a href="{html.escape(n["url"])}">{html.escape(n["text"])}</a>' if n.get("url") else html.escape(n["text"]))
        + "</li>" for k, n in enumerate(news_items))
    link_row = " ".join(f'<a href="{u}" target="_blank" rel="noopener">{t}</a>' for t, u in LINKS)
    body = f"""
<section class="wrap hero">
  <div class="hero-text">
    <p class="overline">Postdoctoral Fellow · Biostatistics · Johns Hopkins</p>
    <h1>{NAME}, Ph.D.</h1>
    <p class="lead">I develop statistical methods for incomplete and distributed data, with applications across neurological, pulmonary, and cardiovascular health.</p>
    <p class="cta">
      <a class="btn" href="/research/">Research</a>
      <a class="btn ghost" href="/cv/">CV</a>
    </p>
    <p class="links">{link_row} <a class="mail" data-u="{EMAIL_USER}" data-d="{EMAIL_DOMAIN}" href="#">Email</a></p>
  </div>
  <figure class="portrait"><img src="/assets/jesus_circle.jpg?v={BUILD_ID}" alt="Portrait of {NAME}" width="800" height="800"></figure>
</section>

<section class="wrap section" id="about">
  <div class="cols">
    <h2>About</h2>
    <div class="prose">
      <p>I am a Postdoctoral Fellow in the Department of Biostatistics at the <a href="https://publichealth.jhu.edu" target="_blank" rel="noopener">Johns Hopkins Bloomberg School of Public Health</a>, where I hold the <a href="https://facultyaffairs.jhu.edu/initiatives/deia/ppdf/" target="_blank" rel="noopener">Johns Hopkins Provost Postdoctoral Fellowship</a> under <a href="https://www.elizabethstuart.org" target="_blank" rel="noopener">Dr. Elizabeth A. Stuart</a>. I completed my Ph.D. in Biostatistics at the University of North Carolina at Chapel Hill under <a href="https://tpgarcia.github.io" target="_blank" rel="noopener">Dr. Tanya P. Garcia</a>. My dissertation developed robust and efficient estimators for regression models with right-censored covariates, with applications to Huntington disease progression.</p>
      <p>My research focuses on settings where data are incomplete or distributed: censoring, missingness, and data that cannot leave the institutions that collect them. Currently, I am working on federated learning frameworks that let multiple clinical sites draw joint inferences without sharing individual-level data. I collaborate across health domains, including neurological disease, pulmonary health, preterm kidney health, cardiovascular outcomes, and physical activity.</p>
    </div>
  </div>
</section>

<section class="wrap section" id="news">
  <div class="section-head"><h2>Recent News</h2><a class="more" href="/publications/">Full publication list</a></div>
  <ul class="news">{news_html}</ul>
</section>

<section class="wrap section" id="areas">
  <div class="section-head"><h2>Research areas</h2><a class="more" href="/research/">All papers by area</a></div>
  <div class="area-rows">{rows}</div>
</section>

<section class="wrap section" id="contact">
  <div class="cols">
    <h2>Get in touch</h2>
    <div class="callout">
      <h3>Open to new collaborations</h3>
      <p>I enjoy working with students and collaborators on incomplete data, causal questions, and public health problems. Projects often grow into papers, and I like to write them together. Researchers from other fields are welcome too. Johns Hopkins students can start on the PANO Lab page; I am currently mentoring only students based at Johns Hopkins. Researchers can send an email.</p>
      <p class="cta"><a class="btn" href="/mentoring/">Explore the PANO Lab</a> <a class="btn ghost mail" data-u="{EMAIL_USER}" data-d="{EMAIL_DOMAIN}" href="#">Email me</a></p>
    </div>
  </div>
</section>
"""
    write("index.html", shell("Home", "/", body,
          "Jesus E. Vazquez, Postdoctoral Fellow in Biostatistics at Johns Hopkins. Statistical methods for incomplete and distributed data."))


# Titles kept off the Research page (they stay in the CV and its PDF).
HIDE_FROM_RESEARCH = ["Robustness of parametric maximum likelihood estimation"]


def page_research(papers, abstracts):
    papers = [p for p in papers if not any(h.lower() in p["title"].lower() for h in HIDE_FROM_RESEARCH)]
    buckets = assign_areas(papers)
    nav = "".join(f'<a href="#{slug(a["title"])}">{a["title"]}</a>' for a, b in zip(AREAS, buckets) if b)
    secs = ""
    n = 0
    for area, items in zip(AREAS, buckets):
        if not items:
            continue
        n += 1
        lis = "".join(paper_li(p, abstracts) for p in items)
        secs += (f'<section class="area-block" id="{slug(area["title"])}">'
                 f'<div class="area-head"><span class="num">{n:02d}</span><h2>{area["title"]}</h2></div>'
                 f'<p class="area-desc">{html.escape(area["text"])}</p><ul class="papers">{lis}</ul></section>')
    body = f"""
<section class="wrap page-head">
  <p class="overline">Research</p>
  <h1>Statistical methods for incomplete and distributed data</h1>
  <p class="lead">The work sits under a partial observation framework and is motivated by studies of Huntington disease, pulmonary health, and cardiovascular outcomes. Each area lists its papers: published, under review, and in preparation. † marks senior authorship.</p>
  <nav class="jump" aria-label="Research areas">{nav}</nav>
</section>
<div class="wrap">{secs}</div>
"""
    write("research/index.html", shell("Research", "/research/", body,
          "Research areas and papers: right-censored covariates, causal inference, federated learning, and Huntington disease applications."))



PRES_SRC = ROOT / "content" / "presentations"
PRESENTATIONS = [
    {
        "title": "The Binomial Distribution",
        "id": "binomial",
        "kind": "Teaching Demonstration, Introduction to Biostatistics, October 2026",
        "pdf": "binomial-distribution-slides.pdf",
        "preview": "binomial-preview.jpg",
        "slides": "binomial-distribution-slides.pdf",
        "text": ("Teaching demonstration for an introductory biostatistics class. The slides define the binomial "
                 "setting, the probability formula, the mean and variance, and the cumulative distribution, using a clinic "
                 "flu-testing example. The second half uses the binomial distribution to estimate the size of a population "
                 "that is hard to count, with a pebble-jar activity and R simulations."),
        "paper": None,
        "extra": "binomial-simulations.html",
        "extra_label": "R simulations",
        "video": "https://youtu.be/LEBHiUieLOI",
    },
    {
        "title": "Modeling Huntington disease progression on an anchored time scale",
        "id": "anchored-time-scale",
        "kind": "Research Seminar, Department of Biostatistics, Epidemiology and Informatics, Perelman School of Medicine, University of Pennsylvania, December 11, 2026",
        "pdf": "anchored-time-scale-2026-slides.pdf",
        "preview": "anchored-time-scale-preview.jpg",
        "slides": "anchored-time-scale-2026-slides.pdf",
        "text": ("Short talk on how Huntington disease severity changes in the years before the onset of mild cognitive "
                 "impairment, using PREDICT-HD data. Time to onset anchors the time scale, but the age at onset is "
                 "right-censored for most participants and censoring depends on the outcome. The talk shows why the "
                 "complete case estimator is biased in that setting and presents corrections based on reweighting."),
        "paper": "/research/#right-censored-covariates-and-confounders",
    },
    {
        "title": "When covariates are censored: methods motivated by Huntington disease",
        "id": "censored-covariates",
        "kind": "Research Seminar, Department of Biostatistics and Data Science, Wake Forest University School of Medicine, 2026",
        "pdf": "censored-covariates-2026-slides.pdf",
        "preview": "censored-covariates-preview.jpg",
        "slides": "censored-covariates-2026-slides.pdf",
        "text": ("Overview of my research on right-censored covariates, motivated by the age at diagnosis in Huntington "
                 "disease. The talk presents estimators for a right-censored covariate and when each is robust or efficient, "
                 "extends them to censoring that depends on the outcome, and applies them to cognition before diagnosis in "
                 "PREDICT-HD. It closes with a research program that includes trainee-led work and extensions to "
                 "multi-site research."),
        "paper": "/research/#right-censored-covariates-and-confounders",
    },
    {
        "title": "Causal inference with a right-censored marker of disease progression",
        "id": "retreat",
        "kind": "JHU Biostatistics Retreat Presentation, October 2, 2026",
        "pdf": "retreat-vazquez-slides.pdf",
        "preview": "retreat-vazquez-preview.jpg",
        "slides": "retreat-vazquez-slides.pdf",
        "text": ("How to adjust for disease severity when it is not measured. A proxy built from the age at "
                 "disease onset and the current age carries similar information, but the age at onset is "
                 "right-censored. The page sets up the statistical problem and shows simulation results "
                 "for the complete case and IPW estimators across censoring rates."),
        "paper": "/research/#" + "right-censored-covariates-and-confounders",
    },
    {
        "title": "Matching estimators to censoring rate improves inference with outcome-dependent right-censored covariates",
        "id": "compstat",
        "kind": "COMPSTAT 2026, Athens, Greece, August 27, 2026",
        "pdf": None,
        "preview": "compstat-preview.jpg",
        "slides": "compstat-2026-slides.pdf",
        "text": ("Talk on Huntington disease data where the age at onset is right-censored and censoring depends on "
                 "the outcome. The talk compares estimators across censoring rates and shows that choosing the "
                 "estimator to match the censoring rate improves inference."),
        "paper": "https://doi.org/10.48550/arXiv.2511.15929",
        "paper_label": "Paper on arXiv",
    },
    {
        "title": "Federated learning with incomplete data: when to use complete cases and when to weight",
        "id": "ibc",
        "kind": "International Biometric Conference, Seoul, South Korea, July 14, 2026",
        "pdf": None,
        "preview": "ibc-preview.jpg",
        "slides": "ibc-2026-slides.pdf",
        "text": ("Talk on federated learning when each site has missing data, motivated by pleural infection "
                 "outcomes across hospitals. The talk covers when the complete case estimator is enough and "
                 "when a weighted estimator is needed, and how to correct its variance."),
        "paper": "https://arxiv.org/abs/2605.20125",
        "paper_label": "Paper on arXiv",
    },
    {
        "title": "Federated learning with incomplete data: a weighted approach with variance correction",
        "id": "t32",
        "kind": "CIDI T32 Meeting, Johns Hopkins, March 10, 2026",
        "pdf": None,
        "preview": "t32-preview.jpg",
        "slides": "t32-2026-slides.pdf",
        "text": ("A lecture for the CIDI T32 trainees on federated learning when sites have missing data. The slides "
                 "introduce distributed research networks and the COLA-GLM estimator, which assumes complete data, and "
                 "then develop a weighted version for missing covariates, with simulation results on bias, coverage, "
                 "and the variance correction. The example comes from pleural infection data at two sources."),
        "paper": "https://arxiv.org/abs/2605.20125",
        "paper_label": "Paper on arXiv",
    },
    {
        "title": "How to find a postdoc",
        "id": "postdoc",
        "kind": "CIDI T32 Meeting, Johns Hopkins, November 18, 2025",
        "pdf": None,
        "preview": "postdoc-preview.jpg",
        "slides": "postdoc-2025-slides.pdf",
        "text": ("Joint talk with Diana Alvarez Bartolo for the CIDI T32 trainees. The slides cover whether a postdoc "
                 "fits a career plan, what to look for in a position (research alignment, mentorship, funding, "
                 "location), where to search, what to send and how to prepare for interviews, and how to compare "
                 "and decline offers."),
        "paper": None,
    },
    {
        "title": "How we work together: lab values",
        "id": "lab-values",
        "kind": "Stuart Lab Meeting, Johns Hopkins Biostatistics, November 4, 2025",
        "pdf": None,
        "preview": "lab-values-preview.jpg",
        "slides": "lab-values-2025-slides.pdf",
        "text": ("Slides on the values that guide how the lab works together: a mindset of improving the lab, "
                 "engaging in lab meetings and operations, sharing skills through workshops and co-working "
                 "sessions, and building community by supporting each other. The slides close with a prompt "
                 "for each member to propose a team agreement."),
        "paper": None,
    },
]


# Paste the Google Form share link here. While empty, the page shows an email link instead.
FORM_URL = ""

VALUES = [
    ("Curiosity",
     "Curiosity comes first. Broad, general ideas are welcome, especially in a field where publishing moves fast. "
     "Curiosity leads to questions that matter to society, and good questions lead to insightful answers."),
    ("Correctness and truth",
     "Work does not get rushed to publication. Published results shape later research, and decisions may follow from them. "
     "Each project takes the time needed to be correct, and difficult questions deserve answers of the highest quality."),
    ("Learning and compassion",
     "The team keeps a learning mindset. Compassion goes in two directions: toward ourselves during the learning process, "
     "and toward the people we do research with."),
    ("Growth",
     "Every project looks for ways to grow. Feedback, stronger writing, and higher-quality work are part of the routine. "
     "Growth connects to learning, with a sharper focus on feedback and craft."),
    ("Openness about AI",
     "AI tools are here to stay, so the team states how each tool gets used. Together, we decide where the tools help, "
     "which answers can be trusted, and where to move carefully."),
]


TEAM = [
    {"name": "Madhuri Raman", "role": "PhD candidate in biostatistics, UNC Chapel Hill",
     "work": "Working on the multiply-robust IPW estimator and on clinical trial enrichment for Huntington disease", "photo": "madhuri-raman.jpg", "url": "https://www.linkedin.com/in/madhuri-raman/"},
    {"name": "Dewei Lin", "role": "PhD student in statistics, George Washington University",
     "work": "Working on identifiability of regression models with a right-censored covariate; co-author on higher educational attainment in Huntington disease families", "photo": "dewei-lin.jpg", "url": "https://www.linkedin.com/in/dewei-lin-ms-765632200/"},
    {"name": "Alex Reyes Aranda", "role": "Undergraduate in computer science, University of Southern California",
     "work": "Mentoring on graduate school applications through Cientifico Latino", "photo": "alex-reyes-aranda.jpg",
     "url": "https://www.linkedin.com/in/alex-reyes-aranda/"},
    {"name": "Lidio Jaimes Jr", "role": "ScM candidate in biostatistics, Johns Hopkins University",
     "work": "Working on the sex of the affected parent and parental age at symptom onset in Enroll-HD",
     "photo": "lidio-jaimes.jpg", "url": "https://www.linkedin.com/in/lidiojaimes/"},
]


RESOURCES = [
    ("Alex Lang's NSF GRFP application guide", "https://www.alexhunterlang.com/nsf-fellowship",
     "A guide by a past awardee that collects advice, past winners' essays, and links in one place. Most of the advice carries over to personal and research statements for graduate school."),
    ("Official NSF GRFP tips", "https://www.nsfgrfp.org/applicants/tips/",
     "Guidance from the program, including the review criteria. Check the official site for current rules and deadlines."),
]


def page_work():
    team_cards = "".join(
        '<div class="person">'
        f'<img src="/assets/team/{p["photo"]}" alt="Portrait of {html.escape(p["name"])}" width="400" height="400" loading="lazy">'
        '<div><div class="person-name">'
        + (f'<a href="{html.escape(p["url"])}" target="_blank" rel="noopener">{html.escape(p["name"])}</a>' if p["url"] else html.escape(p["name"]))
        + f'</div><div class="person-role">{html.escape(p["role"])}</div>'
        f'<div class="person-work">{html.escape(p["work"])}</div></div></div>'
        for p in TEAM)
    team = (f'<section class="wrap section team"><h2>Students I work with</h2><div class="people">{team_cards}</div></section>'
            if TEAM else "")
    secs = "".join(
        f'<section class="area-block"><div class="area-head"><span class="num">{i:02d}</span><h2>{html.escape(t)}</h2></div>'
        f'<p class="area-desc">{html.escape(x)}</p></section>'
        for i, (t, x) in enumerate(VALUES, 1))
    if FORM_URL:
        action = (f'<p><a class="btn" href="{html.escape(FORM_URL)}" target="_blank" rel="noopener">Fill out the interest form</a></p>')
    else:
        action = ('<p>Please email me at '
                  '<a class="mail" data-u="jvazqu18" data-d="jh.edu" href="#">jvazqu18 [at] jh.edu</a> '
                  'with your CV/resume, a short note on your background, and the project or paper from the Research page that interests you most.</p>')
    body = f"""
<section class="wrap page-head pano-bg">
  <p class="overline">Research group</p>
  <h1>The PANO Lab</h1>
  <p class="lead">The PANO Lab (<b>P</b>artially observed data, <b>A</b>nalysis under <b>N</b>on-random <b>O</b>bservation) develops statistical methods for incomplete and distributed data.</p>
  <p class="lead">I welcome Johns Hopkins undergraduates, master's students, and PhD students who want to work on statistical methods for incomplete data and health applications. Because of the number of requests, I am currently mentoring only students based at Johns Hopkins. Researchers interested in collaborating are welcome to write. The <a href="/research/">Research</a> page lists current projects.</p>
  <p class="lead">The values below describe how the team works.</p>
</section>
<div class="wrap values">{secs}</div>
{team}
<section class="wrap section resources-link">
  <h2>Student resources</h2>
  <p>Workshops, paid summer research programs, and graduate school and fellowship advice, including NSF GRFP guides, for undergraduates and graduate students.</p>
  <p><a class="more" href="/mentoring/resources/">Browse student resources &rarr;</a> &nbsp; <a class="more" href="/opportunities/">See research opportunities, updated weekly &rarr;</a></p>
</section>
<section class="wrap section">
  <div class="callout">
    <h3>Interested in working together?</h3>
    <p>I am currently mentoring only students based at Johns Hopkins, so I cannot respond to requests from students at other institutions. I do not currently have funding for student positions, so projects are unpaid and built around learning and, when contributions warrant, co-authorship. Please read the <a href="/research/">Research</a> page first, then tell me which project or paper interests you and why. Messages that name a specific project are the ones I can answer best.</p>
    {action}
  </div>
</section>
"""
    write("mentoring/index.html", shell("PANO Lab, Biostatistics at Johns Hopkins", "/mentoring/", body,
          "The PANO Lab (Partially observed data, Analysis under Non-random Observation): statistical methods for incomplete and distributed data. Values, students, and how to get involved."))


# ---- Resources for undergraduates (check every fall: dates, deadlines, SIBS status)
UG_CHECKED = "October 2026"
UG_SECTIONS = [
    ("Learn about the field", "", [
        ("STATtr@k", "https://stattrak.amstat.org/",
         "From the American Statistical Association: articles on statistics careers, scholarships, and early-career advice."),
    ]),
    ("Attend a workshop", "", [
        ("ENAR Fostering Excellence in Biostatistics Workshop", "https://sites.google.com/view/enar-febw",
         "A free one-day workshop on March 14, 2027 in Boston. Students meet biostatisticians from academia, government, "
         "and industry. Lunch is included, travel awards are available, and a graduate program expo runs the same evening."),
    ]),
    ("Spend a summer in biostatistics", "All of the programs below cover housing and pay a stipend.", [
        ("Weill Cornell Biostatistics Summer Internship",
         "https://phs.weill.cornell.edu/research-collaboration/divisions-institutes/biostatistics/biostatistics-summer-internship",
         "June 7 to July 23, 2027, in New York. The program pays a $5,000 stipend and provides housing. "
         "The deadline is February 19, 2027."),
        ("Harvard Summer Program in Biostatistics and Computational Biology",
         "https://hsph.harvard.edu/fellowship-special-program/biostatistics-computational-biology-summer-program/",
         "Returns in 2027 after a pause in 2026. The program covers travel and living costs. "
         "Deadlines are expected in October 2026."),
        ("NIH Summer Institutes in Biostatistics and Data Science",
         "https://www.nhlbi.nih.gov/grants-and-training/summer-institute-biostatistics",
         "A group of funded programs at universities including Boston University, Columbia, Iowa, UTMB, and Yale. "
         "Most sites post dates in winter, with deadlines in March."),
        ("Michigan Big Data Summer Institute", "https://sph.umich.edu/bdsi/",
         "A six-week research program with housing, a stipend, and travel support. Check the site for 2027 dates."),
    ]),
    ("Try research in any field", "A first research experience does not have to be in biostatistics. Mine was not. "
     "The programs below pay a stipend and cover housing.", [
        ("University of Minnesota Life Sciences Summer Undergraduate Research Program (LSSURP)",
         "https://med.umn.edu/gps/undergraduate-research/life-sciences-summer",
         "Ten weeks of research in the life sciences for students headed to graduate school. "
         "The program covers travel, housing, and meals and pays a stipend. The deadline is usually in early February. "
         "LSSURP was my first summer research program."),
        ("Michigan State Advanced Computational Research Experience (ACRES)", "https://icer-acres.msu.edu/about/index.aspx",
         "A ten-week NSF-funded program in computational and data science research. "
         "The program pays a $7,000 stipend and covers housing, meals, and travel. I took part in ACRES as an undergraduate."),
        ("Big Ten Summer Research Opportunities Program (SROP)", "https://www.btaa.org/resources-for/students/srop",
         "Summer research at Big Ten universities for undergraduates preparing for graduate school."),
        ("Leadership Alliance Summer Research Early Identification Program", "https://theleadershipalliance.org/summer-research-early-identification-program/",
         "Eight to ten weeks of research at about 20 partner universities for students headed to a PhD. "
         "One application covers several schools. The deadline is usually in early February."),
        ("NSF Research Experiences for Undergraduates (REU)", "https://www.nsf.gov/funding/initiatives/reu/students",
         "A searchable list of funded summer research sites across every field of science, including statistics and mathematics."),
        ("Pathways to Science", "https://www.pathwaystoscience.org/",
         "A large database of summer programs and fellowships, searchable by field and student level."),
    ]),
    ("Apply to graduate school", "", [
        ("Graduate school application tracker (Excel)", "/assets/files/grad-school-application-tracker.xlsx",
         "A spreadsheet I made for tracking programs, deadlines, application fees, faculty of interest, and letters of recommendation. "
         "Deadlines and letter counts update by themselves, and a month-by-month timeline is included. "
         "I built the spreadsheet with help from Claude, an AI assistant. Please modify it to fit your needs."),
        ("Científico Latino Graduate School Mentorship Initiative", "https://www.cientificolatino.com/gsmi",
         "Free one-on-one mentoring for students applying to STEM master's and PhD programs. "
         "The program also offers application fee waivers. I mentor students through the program."),
    ] + RESOURCES),
]
UG_TIPS = [
    ("MS or PhD.",
     "An MS takes about two years and leads to analyst jobs in industry, government, and academia. "
     "A PhD takes about five years, usually comes with a stipend, and trains students to develop new methods. "
     "Many PhD programs admit students directly from college."),
    ("Coursework.",
     "Most programs expect calculus through multivariable calculus, plus linear algebra. "
     "Real analysis helps for PhD programs. Programming in R or Python helps for every program."),
    ("Letters.",
     "Letters from research mentors carry the most weight. A summer program is a good way to get one."),
]


def page_undergrads():
    def res_li(name, url, text):
        gc = ' data-goatcounter-click="download-application-tracker" data-goatcounter-title="Downloaded application tracker"' if url.endswith(".xlsx") else ""
        return (f'<li><a class="res-name" href="{html.escape(url)}" target="_blank" rel="noopener"{gc}>{html.escape(name)}</a>'
                f'<span class="res-text">{html.escape(text)}</span></li>')
    blocks = []
    for i, (title, intro, items) in enumerate(UG_SECTIONS, 1):
        extra = ""
        if title == "Apply to graduate school":
            tips = "".join(f'<li><strong>{html.escape(a)}</strong> {html.escape(b)}</li>' for a, b in UG_TIPS)
            extra = f'<p class="area-desc res-sub">A few notes from me:</p><ul class="res-tips">{tips}</ul>'
        blocks.append(
            f'<section class="area-block"><div class="area-head"><span class="num">{i:02d}</span><h2>{html.escape(title)}</h2></div>'
            + (f'<p class="area-desc">{html.escape(intro)}</p>' if intro else "")
            + f'<ul class="res-list">{"".join(res_li(*it) for it in items)}</ul>{extra}</section>')
    body = f"""
<section class="wrap page-head">
  <p class="overline">Resources</p>
  <h1>Student resources</h1>
  <p class="lead">Biostatisticians design studies and analyze data in medicine and public health. Many students first hear about biostatistics late in college. I collected the programs and resources below for undergraduates who want to learn more and for graduate students applying for fellowships. For a full list of current programs with deadlines, see <a href="/opportunities/">Research opportunities</a>, which I update every week.</p>
</section>
<section class="wrap ug-intro">
  <div class="prose">
    <p><strong>My path.</strong> I grew up in Santa Fe, New Mexico, and went to Capital High School. I graduated from the University of New Mexico in 2019. I then earned my MS and PhD in biostatistics at UNC Chapel Hill. I am now a postdoctoral fellow in biostatistics at Johns Hopkins.</p>
    <p><strong>What a biostatistician does.</strong> Biostatisticians build and apply statistical methods for health data. The daily work includes designing clinical trials, writing code to analyze data, and working with doctors and scientists on their questions. When standard tools fail, biostatisticians develop new methods. My own research focuses on data with missing or censored values, such as the age at disease onset in Huntington disease.</p>
  </div>
</section>
<div class="wrap">{"".join(blocks)}</div>
<section class="wrap section">
  <div class="callout">
    <h3>Get in touch</h3>
    <p>If you are a student thinking about biostatistics or graduate school, please email me at <a class="mail" data-u="{EMAIL_USER}" data-d="{EMAIL_DOMAIN}" href="#">{EMAIL_USER} [at] {EMAIL_DOMAIN}</a>. I am happy to talk about programs, applications, or graduate school life.</p>
    <p class="note">Every entry was checked in {UG_CHECKED}.</p>
  </div>
</section>
"""
    write("mentoring/resources/index.html", shell("Student resources", "/mentoring/", body,
          "Resources for students interested in biostatistics: workshops, summer programs, graduate school and fellowship advice."))


TALK_GROUPS = [
    ("research", "Research talks", "Methods for incomplete data and causal inference.", ["anchored-time-scale", "censored-covariates", "retreat", "compstat", "ibc", "t32"]),
    ("teaching", "Teaching and mentoring", "Class demonstrations and career talks for trainees.", ["binomial", "postdoc", "lab-values"]),
]


def page_presentations():
    (OUT / "talks").mkdir(parents=True, exist_ok=True)
    cards_by_id = {}
    for d in PRESENTATIONS:
        for f in filter(None, (d["pdf"], d["preview"], d["slides"], d.get("extra"))):
            shutil.copy(PRES_SRC / f, OUT / "talks" / f)
        ext = ' target="_blank" rel="noopener"' if (d["paper"] or "").startswith("http") else ""
        open_btn = (f'<a class="btn" href="/talks/{d["pdf"]}" target="_blank" rel="noopener">Open PDF</a>\n    ' if d["pdf"] else "")
        extra_btn = (f'<a class="btn ghost" href="/talks/{d["extra"]}" target="_blank" rel="noopener">{d["extra_label"]}</a>' if d.get("extra") else "")
        video_btn = (f'<a class="btn ghost" href="{d["video"]}" target="_blank" rel="noopener">Watch video</a>' if d.get("video") else "")
        paper_btn = f'<a class="btn ghost" href="{d["paper"]}"{ext}>{d.get("paper_label","Related paper")}</a>' if d["paper"] else ""
        cta = f'<p class="cta">{open_btn}{extra_btn}{video_btn}{paper_btn}</p>' if (open_btn or extra_btn or video_btn or paper_btn) else ""
        cards_by_id[d["id"]] = f'''
<article class="deck" id="{d["id"]}">
  <div class="deck-side">
    <a class="deck-thumb" href="/talks/{d["pdf"] or d["slides"]}" target="_blank" rel="noopener">
      <img src="/talks/{d["preview"]}" alt="Preview of the presentation: {html.escape(d["title"])}" loading="lazy">
    </a>
  </div>
  <div class="deck-text">
    <p class="overline">{html.escape(d["kind"])}</p>
    <h2>{html.escape(d["title"])}</h2>
    <p>{html.escape(d["text"])}</p>
    {cta}
  </div>
</article>'''
    assert set(cards_by_id) == {i for g in TALK_GROUPS for i in g[3]}, "every talk needs a group"
    teach = teaching_sections()
    nav = ("".join(f'<a href="#{gid}">{title}</a>' for gid, title, _, _ in TALK_GROUPS)
           + "".join(f'<a href="#{gid}">{title}</a>' for gid, title, _ in teach))
    sections = "".join(
        f'''
<section class="wrap talk-group" id="{gid}">
  <h2>{title}</h2>
  <p class="group-sub">{sub}</p>
  <div class="decks-grid">{"".join(cards_by_id[i] for i in ids)}</div>
</section>''' for gid, title, sub, ids in TALK_GROUPS) + "".join(h for _, _, h in teach)
    body = f"""
<section class="wrap page-head">
  <p class="overline">Talks and teaching</p>
  <h1>Talks, slides, and teaching materials</h1>
  <p class="lead">Presentations with files to view or download; most are tied to my papers. Teaching materials include an online book. Conference talks are listed on the <a href="/cv/#presentations">CV</a>.</p>
  <nav class="jump" aria-label="Talk sections">{nav}</nav>
</section>{sections}
"""
    write("talks/index.html", shell("Talks and teaching", "/talks/", body,
          "Talks and teaching materials by Jesus E. Vazquez: slides linked to papers on incomplete data and causal inference, and the online book Hand-Made Simulations."))


def page_publications(papers, abstracts):
    pubs = [p for p in papers if p["status"] in ("published", "review", "abstract")]
    counts = {k: sum(1 for p in pubs if p["status"] == k) for k in ("published", "review", "abstract")}
    groups = []
    rev = [p for p in pubs if p["status"] == "review"]
    if rev:
        groups.append(("Under review", rev))
    done = [p for p in pubs if p["status"] != "review"]
    done.sort(key=lambda p: p["date"], reverse=True)
    done.sort(key=lambda p: p["status"] != "published")  # journal articles first, then abstracts
    if done:
        groups.append(("Published", done))
    key = {"published": "journal", "review": "preprint", "abstract": "abstract"}
    html_groups = ""
    for label, items in groups:
        lis = ""
        for p in items:
            text = html.escape(plain(" ".join([p["title"], " ".join(conv(a) for a in p["authors"]), p["venue"]])).lower(), quote=True)
            ab = abstracts.get(p["slug"], "")
            li = paper_li(p, abstracts)
            li = li.replace('<li class="paper">', f'<li class="paper" data-type="{key[p["status"]]}" data-text="{text}">', 1)
            lis += li
        html_groups += f'<section class="pub-group"><h2 class="year">{label}</h2><ul class="papers">{lis}</ul></section>'
    body = f"""
<section class="wrap page-head">
  <p class="overline">Publications</p>
  <h1>Papers and abstracts</h1>
  <p class="lead">Journal articles, preprints and papers under review, and conference abstracts. Papers still in preparation are listed on the <a href="/research/">research page</a>. A current list is also on <a href="{LINKS[0][1]}" target="_blank" rel="noopener">Google Scholar</a>.</p>
  <div class="filters" role="group" aria-label="Filter publications">
    <button class="pill active" data-filter="all">All <span>{len(pubs)}</span></button>
    <button class="pill" data-filter="journal">Journal articles <span>{counts["published"]}</span></button>
    <button class="pill" data-filter="preprint">Preprints <span>{counts["review"]}</span></button>
    <button class="pill" data-filter="abstract">Conference abstracts <span>{counts["abstract"]}</span></button>
    <input class="search" type="search" placeholder="Search title, author, journal" aria-label="Search publications">
  </div>
  <p class="empty" hidden>No matching publications.</p>
</section>
<div class="wrap pubs">{html_groups}</div>
"""
    write("publications/index.html", shell("Publications", "/publications/", body,
          "Journal articles, preprints, and conference abstracts by Jesus E. Vazquez."))


def page_cv(sections):
    toc = "".join(f'<a href="#{slug(s["title"])}">{s["title"]}</a>' for s in sections)
    secs = "".join(
        f'<section class="cv-section" id="{slug(s["title"])}"><h2>{s["title"]}</h2>{render_blocks(s["blocks"], s["file"] == "education")}</section>'
        for s in sections)
    body = f"""
<section class="wrap page-head">
  <p class="overline">Curriculum vitae</p>
  <h1>{NAME}</h1>
  <p class="lead">The page below is generated from the same LaTeX files as the PDF, so the two stay in step.</p>
  <p class="cta"><a class="btn" href="/cv/VAZQUEZ-CV.pdf">Download PDF</a></p>
</section>
<div class="wrap cv-layout">
  <nav class="cv-toc" aria-label="CV sections">{toc}</nav>
  <div class="cv-main">{secs}</div>
</div>
"""
    write("cv/index.html", shell("CV", "/cv/", body, "Curriculum vitae of Jesus E. Vazquez."))
    if PDF_SRC.exists():
        shutil.copy(PDF_SRC, OUT / "cv" / "VAZQUEZ-CV.pdf")


# ---- Research opportunities board (data: tools/opportunities.json; updated weekly)
OPPS = ROOT / "tools" / "opportunities.json"
OPP_STATUS = {"open": "Accepting applications now", "upcoming": "Opens soon", "uncertain": "Funding uncertain", "varies": "Varies by campus", "closed": "Closed"}
CIT = {"all": ("\u2713", "Open to all, including DACA"), "some": ("<i class=\"half\"></i>", "Some non-citizens eligible"), "notstated": ("?", "Citizenship not stated"), "citizens": ("\u25cf", "US citizens and permanent residents only")}
SUGGEST_URL = "https://github.com/jesusepfvazquez/jesusepfvazquez/issues/new?template=suggest-opportunity.yml"


STATE_NAMES = {"AL":"Alabama","AK":"Alaska","AZ":"Arizona","AR":"Arkansas","CA":"California","CO":"Colorado","CT":"Connecticut","DE":"Delaware","DC":"District of Columbia","FL":"Florida","GA":"Georgia","HI":"Hawaii","ID":"Idaho","IL":"Illinois","IN":"Indiana","IA":"Iowa","KS":"Kansas","KY":"Kentucky","LA":"Louisiana","ME":"Maine","MD":"Maryland","MA":"Massachusetts","MI":"Michigan","MN":"Minnesota","MS":"Mississippi","MO":"Missouri","MT":"Montana","NE":"Nebraska","NV":"Nevada","NH":"New Hampshire","NJ":"New Jersey","NM":"New Mexico","NY":"New York","NC":"North Carolina","ND":"North Dakota","OH":"Ohio","OK":"Oklahoma","OR":"Oregon","PA":"Pennsylvania","PR":"Puerto Rico","RI":"Rhode Island","SC":"South Carolina","SD":"South Dakota","TN":"Tennessee","TX":"Texas","UT":"Utah","VT":"Vermont","VA":"Virginia","WA":"Washington","WV":"West Virginia","WI":"Wisconsin","WY":"Wyoming"}
REGIONS = {"Northeast": "CT ME MA NH RI VT NJ NY PA", "Midwest": "IL IN MI OH WI IA KS MN MO NE ND SD",
           "South": "DE DC FL GA MD NC SC VA WV AL KY MS TN AR LA OK TX PR", "West": "AZ CO ID MT NV NM UT WY AK CA HI OR WA"}


def opp_states(loc):
    return [st for st in re.findall(r"\b([A-Z]{2})\b", loc or "") if st in STATE_NAMES]


def opp_group(o):
    t = o.get("type", "")
    if t in ("Workshop", "Mentoring"):
        return "events"
    if t == "Campus program" or "semester" in (o.get("dates") or "").lower():
        return "school"
    return "summer"


def page_opportunities():
    opps = json.loads(OPPS.read_text(encoding="utf-8")) if OPPS.exists() else []
    opps = [o for o in opps if o.get("status") != "closed"]
    opps.sort(key=lambda o: (o.get("deadline") or "9999", o["title"]))
    types = sorted({o["type"] for o in opps})
    latest = max((o.get("verified", "") for o in opps), default="")
    def fmt(d):
        try:
            return datetime.date.fromisoformat(d).strftime("%B %d, %Y").replace(" 0", " ")
        except Exception:
            return d
    cards = []
    for o in opps:
        e = lambda k: html.escape(str(o.get(k, "") or ""))
        tags = "".join(f'<span class="opp-tag">{html.escape(t)}</span>' for t in o.get("tags", []))
        dl = (f'<span class="opp-deadline" data-deadline="{e("deadline")}">Deadline {fmt(o["deadline"])}</span>'
              if o.get("deadline") else '<span class="opp-deadline muted">Deadline not posted yet</span>')
        rows = "".join(f'<div><dt>{lab}</dt><dd>{e(k)}</dd></div>' for lab, k in
                       [("Dates", "dates"), ("Pay", "pay"), ("Eligibility", "eligibility"), ("Who can apply", "citizenship_note"), ("Deadline note", "deadline_note")] if o.get(k))
        search_text = " ".join(str(o.get(k, "")) for k in ("title", "org", "location", "summary", "eligibility")) + " " + " ".join(o.get("tags", []))
        cards.append(f"""<article class="opp" data-group="{opp_group(o)}" data-states="{' '.join(opp_states(o.get('location')))}" data-cit="{e('citizenship')}" data-type="{e('type')}" data-status="{e('status')}" data-deadline="{e('deadline')}" data-verified="{e('verified')}" data-org="{e('org')}" data-text="{html.escape(search_text.lower())}">
  <div class="opp-top"><span class="chip">{e('type')}</span><span class="opp-cit {e('citizenship')}" title="{e('citizenship_note')}"><span aria-hidden="true">{CIT.get(o.get('citizenship','notstated'),CIT['notstated'])[0]}</span> {CIT.get(o.get('citizenship','notstated'),CIT['notstated'])[1]}</span><span class="opp-status {e('status')}">{OPP_STATUS.get(o.get('status'), '')}</span>{dl}</div>
  <h3><a href="{e('url')}" target="_blank" rel="noopener" data-goatcounter-click="program-{e('id')}" data-goatcounter-title="Opened program: {e('title')}">{e('title')}</a></h3>
  <div class="opp-org">{e('org')} &middot; {e('location')}</div>
  <p class="opp-sum">{e('summary')}</p>
  <details><summary>Details</summary><dl>{rows}</dl></details>
  <div class="opp-foot"><span class="opp-tags">{tags}</span><span class="muted">Verified {fmt(o.get('verified', ''))}</span></div>
</article>""")
    groups = [("summer", "Summer research"), ("school", "School-year programs"), ("events", "Workshops and mentoring")]
    present_groups = {opp_group(o) for o in opps}
    pills = '<button class="pill active" data-f="all">All</button>' + "".join(
        f'<button class="pill" data-f="{g}">{lab}</button>' for g, lab in groups if g in present_groups)
    n_open = sum(o.get("status") == "open" for o in opps)
    present = sorted({st for o in opps for st in opp_states(o.get("location"))}, key=lambda c: STATE_NAMES[c])
    reg_opts = "".join(f'<option value="r:{r}">{r}</option>' for r, sts in REGIONS.items() if any(st in sts.split() for st in present))
    st_opts = "".join(f'<option value="s:{c}">{STATE_NAMES[c]}</option>' for c in present)
    loc_opts = ('<option value="any">Location: anywhere</option>'
                f'<optgroup label="Region">{reg_opts}</optgroup><optgroup label="State">{st_opts}</optgroup>'
                '<option value="multi">Multiple sites, virtual, or any campus</option>')
    regions_js = json.dumps({r: sts.split() for r, sts in REGIONS.items()})
    body = f"""
<section class="wrap page-head">
  <p class="overline">Student resources</p>
  <h1>Research opportunities</h1>
  <p class="lead">Paid summer research programs, internships, and workshops for undergraduates interested in biostatistics, statistics, data science, and public health.</p>
  <p class="opp-warn"><strong>Please double-check before you apply.</strong> Listings are verified with AI and can contain mistakes. Always confirm deadlines, pay, and eligibility on the program's official page.</p>
  <p class="opp-stats"><strong>{len(opps)}</strong> listings &middot; <strong>{n_open}</strong> accepting applications now &middot; <strong id="soon">0</strong> deadlines in the next 30 days &middot; last checked {fmt(latest)}</p>
</section>
<section class="wrap">
  <div class="filters opp-filters">{pills}
    <label class="opp-check"><input type="checkbox" id="openonly"> Accepting applications now</label>
    <select id="loc" class="search opp-sort" aria-label="Location">{loc_opts}</select>
    <select id="cit" class="search opp-sort" aria-label="Who can apply"><option value="any">Who can apply: everyone listed</option><option value="noncit">Open to non-citizens or not stated</option><option value="all">Open to all, including DACA</option></select>
    <select id="sort" class="search opp-sort" aria-label="Sort"><option value="deadline">Deadline (soonest)</option><option value="verified">Recently verified</option><option value="org">Organization (A to Z)</option></select>
    <input id="q" class="search" type="search" placeholder="Search programs" aria-label="Search programs">
  </div>
  <p class="opp-legend"><span class="opp-cit all">\u2713 Open to all, including DACA</span><span class="opp-cit some"><i class="half"></i> Some non-citizens eligible</span><span class="opp-cit notstated">? Not stated</span><span class="opp-cit citizens">\u25cf US citizens and permanent residents only</span></p>
  <p class="note">Filtering by location also shows programs with multiple sites, virtual programs, and campus programs such as McNair.</p>
  <p class="note opp-daca">If you have DACA or are undocumented, programs marked "Some non-citizens eligible" or "Not stated" may still accept you, so email the program to ask. Programs paid for by federal training grants, such as many NIH programs, often require US citizenship or permanent residency. Eligibility rules can change, so please check each program's official rules before you apply.</p>
  <p class="muted opp-count"><span id="shown">{len(opps)}</span> shown</p>
  <div class="opps" id="opps">{''.join(cards)}</div>
  <p class="empty" id="none" hidden>No listings match.</p>
  <p class="note">Most summer programs open between November and January and close between January and March. Programs marked "Funding uncertain" ran in 2026, but their 2027 funding has not been announced. </p>
  <p class="note">More places to look: the <a href="https://www.amstat.org/education/statistics-students/internships-and-fellowships" target="_blank" rel="noopener">American Statistical Association's internships and fellowships page</a>, the <a href="https://www.nsf.gov/funding/initiatives/reu/students" target="_blank" rel="noopener">NSF REU site list</a>, <a href="https://www.pathwaystoscience.org/" target="_blank" rel="noopener">Pathways to Science</a>, and <a href="https://www.cientificolatino.com/" target="_blank" rel="noopener">Científico Latino's summer research and fellowship databases</a>.</p>
  <div class="callout opp-suggest"><h3>Know a program that belongs here?</h3><p>Suggest it through a short form on GitHub. Each week new suggestions are added to the website.</p><p><a class="btn" href="{SUGGEST_URL}" target="_blank" rel="noopener" data-goatcounter-click="suggest-program-form" data-goatcounter-title="Opened suggestion form">Suggest a program</a></p><p class="note">No GitHub account? Email me the program's link at <a class="mail" data-u="{EMAIL_USER}" data-d="{EMAIL_DOMAIN}" href="#">{EMAIL_USER} [at] {EMAIL_DOMAIN}</a>.</p></div>
</section>
<script>
(function(){{
  var REG={regions_js};
  var box=document.getElementById('opps'), cards=[].slice.call(box.children), f='all';
  var today=new Date(); today.setHours(0,0,0,0); var soon=0;
  cards.forEach(function(c){{
    var d=c.dataset.deadline; if(!d) return;
    var days=Math.round((new Date(d+'T00:00:00')-today)/864e5), el=c.querySelector('.opp-deadline');
    if(days<0){{ el.textContent='Deadline passed'; el.classList.add('muted'); c.dataset.past='1'; }}
    else {{ el.textContent+=' · '+days+' day'+(days===1?'':'s')+' left'; if(days<=30){{ el.classList.add('soon'); soon++; }} }}
  }});
  document.getElementById('soon').textContent=soon;
  function apply(){{
    var q=document.getElementById('q').value.toLowerCase(), op=document.getElementById('openonly').checked, k=document.getElementById('sort').value, n=0;
    cards.sort(function(a,b){{
      if(k==='verified') return (b.dataset.verified||'').localeCompare(a.dataset.verified||'');
      if(k==='org') return a.dataset.org.localeCompare(b.dataset.org);
      var x=(a.dataset.past?'z':'')+(a.dataset.deadline||'9999'), y=(b.dataset.past?'z':'')+(b.dataset.deadline||'9999'); return x.localeCompare(y);
    }}).forEach(function(c){{
      var lv=document.getElementById('loc').value, cs=(c.dataset.states||'').split(' ').filter(Boolean); var lok=lv==='any'||cs.length===0||(lv.indexOf('s:')===0&&cs.indexOf(lv.slice(2))>-1)||(lv.indexOf('r:')===0&&cs.some(function(x){{return REG[lv.slice(2)].indexOf(x)>-1;}})); if(lv==='multi') lok=cs.length===0; var cv=document.getElementById('cit').value, cc=c.dataset.cit; var show=lok&&(cv==='any'||(cv==='all'&&cc==='all')||(cv==='noncit'&&cc!=='citizens'))&&(f==='all'||c.dataset.group===f)&&(!op||c.dataset.status==='open')&&(!q||c.dataset.text.indexOf(q)>-1);
      c.hidden=!show; if(show) n++; box.appendChild(c);
    }});
    document.getElementById('shown').textContent=n; document.getElementById('none').hidden=n>0;
  }}
  [].forEach.call(document.querySelectorAll('.opp-filters .pill'),function(b){{ b.addEventListener('click',function(){{
    [].forEach.call(document.querySelectorAll('.opp-filters .pill'),function(x){{x.classList.remove('active');}}); b.classList.add('active'); f=b.dataset.f; apply(); }}); }});
  ['q','openonly','sort','cit','loc'].forEach(function(id){{ document.getElementById(id).addEventListener('input',apply); document.getElementById(id).addEventListener('change',apply); }});
  apply();
}})();
</script>
"""
    write("opportunities/index.html", shell("Research opportunities", "/opportunities/", body,
          "Paid research opportunities for undergraduates in biostatistics, statistics, data science, and public health, checked weekly."))


# ================================================================== teaching
# Teaching materials appear on the Talks and Teaching page (/talks/), after the talk groups.
# Each group is (id, heading, subheading, items). To add courses later, append another group tuple.
# The book itself is static HTML copied into site/teaching/handmade-simulations/
# (bookdown::render_book output); build_site.py does not touch that folder.
TEACHING_GROUPS = [
    ("materials", "Teaching materials", "Activities, code, and data for instructors and students.", [
        {"id": "handmade-simulations", "kind": "Online book", "title": "Hand-Made Simulations",
         "text": "Teaching statistical concepts with jars, tables, and a computer.",
         "url": "/teaching/handmade-simulations/", "label": "Read the book",
         "preview": "/teaching/handmade-simulations/images/jar.jpg",
         "alt": "A jar of pebbles used in the capture-recapture activity"},
    ]),
]


def teaching_sections():
    """Return [(id, title, section_html)] for the teaching groups."""
    out = []
    for gid, title, sub, items in TEACHING_GROUPS:
        cards = "".join(f'''
<article class="deck" id="{d["id"]}">
  <div class="deck-side">
    <a class="deck-thumb" href="{d["url"]}">
      <img src="{d["preview"]}" alt="{html.escape(d["alt"], quote=True)}" style="object-position: center 45%" loading="lazy">
    </a>
  </div>
  <div class="deck-text">
    <p class="overline">{html.escape(d["kind"])}</p>
    <h2>{html.escape(d["title"])}</h2>
    <p>{html.escape(d["text"])}</p>
    <p class="cta"><a class="btn" href="{d["url"]}">{html.escape(d["label"])}</a></p>
  </div>
</article>''' for d in items)
        out.append((gid, title, f'''
<section class="wrap talk-group" id="{gid}">
  <h2>{title}</h2>
  <p class="group-sub">{sub}</p>
  <div class="decks-grid">{cards}</div>
</section>'''))
    return out


def main():
    abstracts = json.loads(ABSTRACTS.read_text(encoding="utf-8")) if ABSTRACTS.exists() else {}
    papers = parse_papers()
    sections = parse_cv()
    page_home(papers, abstracts)
    page_research(papers, abstracts)
    page_publications(papers, abstracts)
    page_presentations()
    page_work()
    page_undergrads()
    page_opportunities()
    page_cv(sections)
    print(f"{len(papers)} papers, {len(sections)} CV sections written to {OUT}")
    if _unknown:
        print("Unhandled LaTeX commands (ignored):", ", ".join(sorted(_unknown)), file=sys.stderr)


if __name__ == "__main__":
    main()
