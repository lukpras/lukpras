"""Draw the README graphics: a transit map header, link signs, the tech stack as stations, certificates as tickets
and a departure board of activity. Each has a light and a dark version; GitHub picks the one that matches the visitor.

    pip install -r tools/requirements.txt
    python tools/build.py            # everything, README included
    python tools/build.py activity   # activity only; GitHub Actions runs this every day

Activity needs GH_TOKEN. The workflow's own token is enough, because private
contribution counts are already public on the profile.

GitHub shows SVG files as images, where web fonts do not load, so all text is
converted to outlines. Font: Overpass (SIL Open Font License, see tools/fonts).
"""
import io
import json
import os
import random
import re
import sys
import urllib.request
from datetime import date
from pathlib import Path

import uharfbuzz as hb
from fontTools.pens.svgPathPen import SVGPathPen
from fontTools.pens.transformPen import TransformPen
from fontTools.ttLib import TTFont

USER = "lukpras"
WEEKS = 26
TOOLS = Path(__file__).resolve().parent
OUT = TOOLS.parent / "assets"

THEMES = {
    "dark": dict(ground="#0d1117", card="#161b22", edge="#30363d", ink="#f1f1ef", ink2="#a9aeb3", rule="#33373b",
                 board="#0d1117", flap="#242a32", char="#f1f1ef", lit="#ffc94d", bar="#f25c12", on="#0f1113", onl="#0f1113",
                 s="#ff6a1f", a="#22a85d", l="#f5b800", d="#9ba0a6", m="#b07ad0", h="#4a9be6"),
    "light": dict(ground="#ffffff", card="#f6f8fa", edge="#d1d9e0", ink="#1a1a1a", ink2="#51565b", rule="#d8dadc",
                  board="#17191c", flap="#2a2d32", char="#f1f1ef", lit="#ffc94d", bar="#c2410c", on="#ffffff", onl="#1a1a1a",
                  s="#c2410c", a="#00843d", l="#f2a900", d="#6f7378", m="#7a3e9d", h="#0062a8"),
}

# line name, badge letter, line colour, stations
STACK = [
    ("Databases and warehouse", "W", "a", [
        ("bigquery", "BigQuery"), ("dbt", "dbt"), ("postgresql", "PostgreSQL"), ("sqlserver", "SQL Server"),
        ("mysql", "MySQL"), ("oracle", "Oracle")]),
    ("ETL and big data", "E", "m", [
        ("knime", "KNIME"), ("pentaho", "Pentaho"), ("ssis", "SSIS"), ("odi", "Oracle ODI"), ("spark", "Spark"),
        ("hadoop", "Hadoop")]),
    ("BI and spreadsheets", "B", "l", [
        ("powerbi", "Power BI"), ("tableau", "Tableau"), ("cognos", "IBM Cognos"), ("metabase", "Metabase"),
        ("lookerstudio", "Looker Studio"), ("ssrs", "SSRS"), ("excel", "Excel"), ("googlesheets", "Google Sheets")]),
    ("Code and ML", "C", "s", [
        ("python", "Python"), ("pandas", "pandas"), ("scikitlearn", "scikit-learn"), ("tensorflow", "TensorFlow"),
        ("typescript", "TypeScript"), ("javascript", "JavaScript"), ("react", "React"), ("nestjs", "NestJS"),
        ("nodejs", "Node.js")]),
    ("Platform and automation", "P", "h", [
        ("googlecloud", "Google Cloud"), ("cloudrun", "Cloud Run"), ("cloudflare", "Cloudflare"), ("docker", "Docker"),
        ("githubactions", "GitHub Actions"), ("git", "Git"), ("appsscript", "Apps Script"),
        ("playwright", "Playwright"), ("n8n", "n8n")]),
]
# Tools that wear their maker's logo, or initials where there is no free logo.
MARKS = {"cognos": "ibm", "ssis": "microsoft", "ssrs": "microsoft", "odi": "oracle", "pentaho": "PDI"}
LINKS = [("portfolio", "Portfolio", "https://lukpras.dpdns.org"),
         ("linkedin", "LinkedIn", "https://linkedin.com/in/luki-prasetyo"),
         ("tableau", "Tableau", "https://public.tableau.com/app/profile/lukiprasetyo"),
         ("email", "Email", "mailto:lukiprasetyo3@gmail.com")]
# file, logo or initials, two lines of name, issuer, years valid, proof; current ones first (checked 24 Dec 2026)
CERTS = [
    ("tableau", "tableau", ("Tableau Desktop", "Specialist"), "Tableau, 2023",
     "https://www.credly.com/badges/ade0867e-ac74-4e2a-bc12-fae2fdf9a0cb/public_url"),
    ("cdmp", "CDMP", ("Data Management", "Fundamentals"), "DAMA, 2024–2027",
     "https://badgr.com/public/assertions/ZpRNTpARQqWa0tSWU443Eg"),
    ("cognos", "ibm", ("Cognos Analytics", "v12 Analyst"), "IBM, 2025",
     "https://www.credly.com/badges/e0a39caf-2bea-42cc-a7f1-6f5068748feb/public_url"),
    ("ibm", "ibm", ("IBM Data", "Science"), "Coursera, 2024",
     "https://www.coursera.org/account/accomplishments/specialization/CECFL98DZ763"),
    ("google", "google", ("Google Data", "Analytics"), "Coursera, 2022",
     "https://www.coursera.org/account/accomplishments/specialization/NCLZVLNVDGFR"),
    ("powerbi", "microsoft", ("Power BI Data", "Analyst Associate"), "Microsoft, 2023–2024",
     "https://www.credly.com/badges/a6b3afc4-4c64-444a-be81-0d4c8b33293f/public_url"),
    ("tensorflow", "tensorflow", ("TensorFlow", "Developer"), "TensorFlow, 2023–2026",
     "https://www.credential.net/4c5a5706-a967-4270-a172-b19a38f4de5c"),
    ("ml", "ML", ("Machine Learning", "Developer"), "Dicoding, 2022–2025",
     "https://www.dicoding.com/certificates/QLZ924D0DX5D"),
]
# Logo colours that would disappear on that theme's ground.
SWAPS = {"dark": {"pandas": {"#130754": "#ffffff"}, "mysql": {"#00546b": "#5fb8d4"}, "ibm": {"#4589ff": "#8ab8ff"}},
         "light": {"knime": {"#fdd800": "#d9a400"}, "ibm": {"#4589ff": "#1f70c1"}}}


def logo(theme, slug, x, y, size):
    svg = (TOOLS / f"logos/{slug}.svg").read_text(encoding="utf-8")
    for old, new in SWAPS[theme].get(slug, {}).items():
        assert old in svg, f"{slug}: {old} not found"
        svg = svg.replace(old, new)
    svg, n = re.subn(r'<svg([^>]*?) width="[^"]*" height="[^"]*"',
                     rf'<svg\1 x="{x}" y="{y}" width="{size}" height="{size}"', svg, count=1)
    assert n == 1, slug
    return svg


class Type:
    """Shapes text with HarfBuzz and returns outlines; each glyph is stored once in <defs>."""
    face = None

    def __init__(self, grid=0.25):
        if Type.face is None:
            font = TTFont(TOOLS / "fonts/overpass-400-900-latin.woff2")
            font.flavor = None
            buf = io.BytesIO()
            font.save(buf)
            Type.face = hb.Face(buf.getvalue())
        self.upem, self.grid = Type.face.upem, grid
        self.fonts, self.glyphs = {}, {}

    def shape(self, s, weight):
        if weight not in self.fonts:
            self.fonts[weight] = hb.Font(Type.face)
            self.fonts[weight].set_variations({"wght": weight})
        buf = hb.Buffer()
        buf.add_str(s)
        buf.guess_segment_properties()
        hb.shape(self.fonts[weight], buf, {"kern": True, "liga": False})
        return list(zip(buf.glyph_infos, buf.glyph_positions))

    def width(self, s, size, weight=600):
        return sum(p.x_advance for _, p in self.shape(s, weight)) * size / self.upem

    def text(self, s, x, y, size, weight=600, anchor="start", fill="ink", track=0.0):
        g, uses, pen_x = self.grid, [], 0.0
        for info, pos in self.shape(s, weight):
            key = f"g{weight}-{info.codepoint}"
            if key not in self.glyphs:
                pen = SVGPathPen(None, ntos=lambda v: str(round(v)))
                self.fonts[weight].draw_glyph_with_pen(info.codepoint, TransformPen(pen, (g, 0, 0, -g, 0, 0)))
                self.glyphs[key] = pen.getCommands()
            if self.glyphs[key]:
                uses.append(f'<use href="#{key}" x="{(pen_x + pos.x_offset) * g:.0f}"/>')
            pen_x += pos.x_advance + track * self.upem
        k = size / self.upem
        width = (pen_x - track * self.upem) * k
        x -= {"start": 0, "middle": width / 2, "end": width}[anchor]
        return (f'<g fill="var(--{fill})" transform="translate({x:.2f} {y:.2f}) scale({k / g:.5f})">'
                f'{"".join(uses)}</g>')

    def defs(self):
        return "<defs>" + "".join(f'<path id="{k}" d="{v}"/>' for k, v in self.glyphs.items() if v) + "</defs>"


def document(ty, theme, w, h, label, css, body, x=0, y=0):
    used = {k: v for k, v in THEMES[theme].items() if f"var(--{k})" in css + body}
    tokens = "".join(f"--{k}:{v};" for k, v in used.items())
    return (f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="{x} {y} {w} {h}" role="img" aria-label="{label}">'
            f"<style>:root{{{tokens}}}{css}</style>{ty.defs()}{body}</svg>\n")


def header(theme):
    """Name, then six coloured lines that merge into one."""
    ty, o = Type(), ['<rect x="-36" y="-34" width="1024" height="376" rx="14" fill="var(--card)"/>']
    o.append(ty.text("Luki Prasetyo", 0, 58, 76, 800, track=-0.03))
    o.append(ty.text("Data analyst and data systems builder", 2, 100, 25, 600, fill="ink2"))
    top, gap, bundle, pill, mid = 152, 25, 11, 560, 214.5
    trains = []
    for i, ln in enumerate("salhmd"):
        y0, y1 = top + i * gap, mid + (i - 2.5) * bundle
        run = abs(y1 - y0)
        d = "M" + "L".join(f"{x:g} {y:g}" for x, y in [(-36, y0), (470 - run, y0), (470, y1), (pill, y1)])
        o.append(f'<path class="line" stroke="var(--{ln})" d="{d}"/>')
        o.append(f'<circle class="st" cx="{(96, 236, 158, 306, 60, 196)[i]}" cy="{y0}" r="6.5"/>')
        trains.append((d, 5.2 + (i * 37 % 5) * 0.55, i * 0.83))
    one = f"M{pill} {mid}H930"
    o.append(f'<path class="line one" stroke="var(--ink)" d="{one}"/>')
    for d, dur, shift in trains:
        o.append(f'<rect class="train" x="-8" y="-2" width="16" height="4" rx="2"><animateMotion path="{d}" '
                 f'dur="{dur:.2f}s" begin="-{shift:.2f}s" repeatCount="indefinite" rotate="auto"/></rect>')
    o.append(f'<rect class="train" x="-10" y="-2" width="20" height="4" rx="2">'
             f'<animateMotion path="{one}" dur="2.6s" repeatCount="indefinite"/></rect>')
    o.append(f'<rect class="st big" x="{pill - 18}" y="{mid - 47}" width="36" height="94" rx="18"/>')
    o.append(f'<circle class="st big" cx="936" cy="{mid}" r="14"/>')
    o.append(ty.text("Many messy sources", 0, top + 5 * gap + 34, 18, 600, fill="ink2"))
    o.append(ty.text("Numbers that agree", 952, mid + 44, 18, 600, "end", "ink2"))
    css = (".line{fill:none;stroke-width:8;stroke-linejoin:round}.one{stroke-width:10}"
           ".st{fill:var(--card);stroke:var(--ink);stroke-width:3}.big{stroke-width:4}.train{fill:var(--card)}"
           "@media (prefers-reduced-motion:reduce){.train{display:none}}")
    return document(ty, theme, 1024, 376, "Luki Prasetyo, data analyst and data systems builder", css, "".join(o), -36, -34)


def mark(ty, theme, name, cx, cy, size):
    """A centred logo, or initials when tools/logos has no such file. IBM's wide wordmark gets more room."""
    if not (TOOLS / f"logos/{name}.svg").exists():
        small = size * (0.5 if len(name) > 2 else 0.7)
        return ty.text(name, cx, cy + small * 0.35, small, 800, "middle")
    size = size * 1.35 if name == "ibm" else size
    return logo(theme, name, round(cx - size / 2, 1), round(cy - size / 2, 1), round(size, 1))


def station(theme, slug, name, ln, first, last):
    """One logo on its line. Stations sit edge to edge, so the line runs on and can wrap on a phone."""
    ty = Type(grid=0.1)
    size = min(12.5, 12.5 * 82 / ty.width(name, 12.5))
    x0, x1 = 44 if first else -1, 44 if last else 89
    body = (f'<path d="M{x0} 31H{x1}" stroke="var(--{ln})" stroke-width="10"/>'
            f'<circle cx="44" cy="31" r="26" fill="var(--ground)" stroke="var(--ink)" stroke-width="3"/>'
            f'{mark(ty, theme, MARKS.get(slug, slug), 44, 31, 30)}{ty.text(name, 44, 77, size, 600, "middle")}')
    return document(ty, theme, 88, 92, name, "", body)


def badge(theme, letter, ln):
    ty = Type()
    body = (f'<rect width="28" height="28" rx="7.5" fill="var(--{ln})"/>'
            f'{ty.text(letter, 14, 20.8, 19, 800, "middle", "onl" if ln == "l" else "on")}')
    return document(ty, theme, 28, 28, f"Line {letter}", "", body)


def sign(theme, slug, name):
    """A link as a wayfinding sign."""
    ty = Type(grid=0.1)
    icon = {"portfolio": '<path d="M13.5 28H20L28 20H34.5" stroke="var(--s)" stroke-width="3.4" fill="none" stroke-linejoin="round"/>'
                         '<circle cx="20" cy="28" r="3" fill="var(--card)" stroke="var(--ink)" stroke-width="2"/>',
            "email": '<path d="M14.5 17.500h19v13h-19zM14.5 18.500l9.5 7 9.5-7" stroke="var(--s)" stroke-width="2.2" fill="none" '
                     'stroke-linejoin="round"/>'}.get(slug) or logo(theme, slug, 15, 15, 18)
    body = (f'<rect x=".5" y=".5" width="151" height="47" rx="9.5" fill="var(--card)" stroke="var(--edge)"/>{icon}'
            f'{ty.text(name, 43, 28.8, 13.5, 700)}'
            f'<path d="M134 24h8m-3.5-3.5 3.5 3.5-3.5 3.5" stroke="var(--ink2)" stroke-width="1.8" fill="none"/>')
    return document(ty, theme, 158, 54, name, "", body)


def ticket(theme, emblem, name, issuer):
    """A certificate as a train ticket: logo on the stub, perforation, then what it is for."""
    ty = Type(grid=0.1)
    outline = ("M10 .5H46a6 6 0 0 0 12 0H192a9.5 9.5 0 0 1 9.5 9.500V68a9.5 9.5 0 0 1-9.5 9.500H58a6 6 0 0 0-12 0H10"
               "A9.5 9.5 0 0 1 .5 68V10A9.5 9.5 0 0 1 10 .5z")
    stub = mark(ty, theme, emblem, 26, 39, 26)
    body = (f'<path d="{outline}" fill="var(--card)" stroke="var(--edge)"/>'
            f'<path d="M52 13V65" stroke="var(--ink2)" stroke-width="1.6" stroke-dasharray="2.5 4" opacity=".7"/>{stub}'
            + ty.text(name[0], 65, 28, 14, 700) + ty.text(name[1], 65, 45, 14, 700)
            + ty.text(issuer, 65, 63, min(12, 12 * 126 / ty.width(issuer, 12)), 600, fill="ink2"))
    return document(ty, theme, 208, 84, f"{name[0]} {name[1]}, {issuer}", "", body)


def fetch():
    query = """query($login:String!){user(login:$login){contributionsCollection{contributionCalendar{
      totalContributions weeks{contributionDays{date contributionCount}}}}}}"""
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        json.dumps({"query": query, "variables": {"login": USER}}).encode(),
        {"Authorization": f"bearer {os.environ['GH_TOKEN']}", "User-Agent": "profile-readme"})
    with urllib.request.urlopen(req, timeout=30) as res:
        data = json.load(res)
    if data.get("errors"):
        raise SystemExit(data["errors"])
    cal = data["data"]["user"]["contributionsCollection"]["contributionCalendar"]
    weeks = [[(date.fromisoformat(d["date"]), d["contributionCount"]) for d in w["contributionDays"]]
             for w in cal["weeks"]]
    return cal["totalContributions"], weeks


def activity(theme, total, weeks):
    """A split-flap departure board with the year's figures, over contributions per week."""
    ty, rnd = Type(), random.Random(7)
    o = ['<rect x="-32" y="-32" width="1024" height="584" rx="14" fill="var(--card)"/>']
    days = [x for w in weeks for x in w]
    streak = best = 0
    for _, n in days:
        streak = streak + 1 if n else 0
        best = max(best, streak)
    busiest, most = max(days, key=lambda x: x[1])
    rows = [("CONTRIBUTIONS", f"{total:,}"), ("ACTIVE DAYS", str(sum(n > 0 for _, n in days))),
            ("LONGEST STREAK", f"{best} DAYS"), ("BUSIEST DAY", f"{busiest.day} {busiest:%b}".upper())]

    cols, pitch, high, pad = 24, 38.6, 56, 18
    o.append('<defs><rect id="cell" width="36" height="50" rx="4" fill="var(--flap)"/></defs>')
    o.append(f'<rect width="960" height="{2 * pad + 4 * high - 6}" rx="10" fill="var(--board)"/>')
    for r, (label, value) in enumerate(rows):
        line = label + value.rjust(cols - len(label))
        for i, ch in enumerate(line):
            x, y = pad - 0.3 + i * pitch, pad + r * high
            tone = "lit" if i >= cols - len(value) else "char"
            cell = f'<use href="#cell" x="{x:.1f}" y="{y}"/>'
            glyph = lambda c: ty.text(c, x + 18, y + 36.5, 32, 700, "middle", tone)
            o.append(cell)
            if ch != " ":
                o.append(glyph(ch))
                pool = "0123456789" if ch.isdigit() else "ABCDEFGHIKLNOPRSTUVY"
                delay = 0.6 + i * 0.045 + r * 0.22
                flips = "".join(f'<g class="f f{f}">{cell}{glyph(rnd.choice(pool))}</g>' for f in range(3))
                o.append(f'<g style="--d:{delay:.2f}s">{flips}</g>')
        o.append(f'<path class="seam" d="M{pad} {pad + r * high + 25}H{960 - pad}"/>')

    recent = weeks[-WEEKS:]
    sums = [sum(n for _, n in w) for w in recent]
    left, right, base, height = 44, 960, 492, 140
    step = next(s for s in (5, 10, 20, 25, 50, 100, 200, 250, 500, 1000) if max(sums) / s <= 3.2)
    peak = max(max(sums), step)
    o.append(ty.text(f"Contributions per week, last {WEEKS} weeks", 0, 304, 18, 600))
    for v in range(0, peak + 1, step):
        y = base - v / peak * height
        o.append(f'<path d="M{left} {y:.1f}H{right}" stroke="var(--{"rule" if v else "ink2"})"/>')
        o.append(ty.text(f"{v:,}", left - 10, y + 5, 15, 600, "end", "ink2"))
    band, wide, top = (right - left) / len(recent), 23, max(range(len(sums)), key=sums.__getitem__)
    for i, (week, n) in enumerate(zip(recent, sums)):
        cx, h = left + band * (i + 0.5), n / peak * height
        if n:
            r = min(4, h)
            o.append(f'<path fill="var(--bar)" d="M{cx - wide / 2:.1f} {base}v{-(h - r):.1f}q0 {-r:.1f} {r:.1f} {-r:.1f}'
                     f'h{wide - 2 * r:.1f}q{r:.1f} 0 {r:.1f} {r:.1f}v{h - r:.1f}z"/>')
        if i == top:
            o.append(ty.text(f"{n:,}", cx, base - h - 8, 18, 800, "middle"))
        if week[0][0].day <= 7:
            o.append(ty.text(week[0][0].strftime("%b"), cx, base + 24, 15, 600, "middle", "ink2"))
    css = (".f{visibility:hidden;animation:a 14s step-end var(--d) infinite}.seam{stroke:var(--board);stroke-width:1.2;opacity:.75}.f1{animation-name:b}.f2{animation-name:c}"
           "@keyframes a{0%{visibility:visible}1%{visibility:hidden}}"
           "@keyframes b{0%{visibility:hidden}1%{visibility:visible}2%{visibility:hidden}}"
           "@keyframes c{0%{visibility:hidden}2%{visibility:visible}3%{visibility:hidden}}"
           "@media (prefers-reduced-motion:reduce){.f{animation:none}}")
    alt = (f"{total:,} contributions in the last year, {rows[1][1]} active days, longest streak {best} days, "
           f"busiest day {busiest.day} {busiest:%B} with {most}. Bar chart of contributions per week.")
    return document(ty, theme, 1024, 584, alt, css, "".join(o), -32, -32)


def picture(name, alt, width, align="top"):
    return (f'<picture><source media="(prefers-color-scheme: dark)" srcset="assets/{name}-dark.svg">'
            f'<img src="assets/{name}-light.svg" width="{width}" align="{align}" alt="{alt}"></picture>')


def readme():
    head = picture("header", "Luki Prasetyo, data analyst and data systems builder. Six coloured lines, labelled many messy "
                   "sources, merge into one line labelled numbers that agree.", "100%")
    signs = "".join(f'<a href="{url}">{picture("links/" + slug, name, 158)}</a>' for slug, name, url in LINKS)
    lines = "\n\n".join(
        f'### {picture("stack/line-" + letter.lower(), "", 22, "absmiddle")} {name}\n\n<p>'
        + "".join(picture("stack/" + slug, label, 88) for slug, label in stops) + "</p>"
        for name, letter, _, stops in STACK)
    tickets = "".join(f'<a href="{url}">{picture("certificates/" + slug, f"{a} {b}, {issuer}", 208)}</a>'
                      for slug, _, (a, b), issuer, url in CERTS)
    board = picture("activity", "Departure board with my GitHub contributions, active days, longest streak and busiest day of "
                    "the last year, over a bar chart of contributions per week.", "100%")
    return (f"{head}\n\n<p>{signs}</p>\n\n## Tech stack\n\n{lines}\n\n## Certifications\n\n<p>{tickets}</p>\n\n"
            f"## Activity, last 12 months\n\n{board}\n")


def write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")


if __name__ == "__main__":
    total, calendar = fetch()
    everything = "activity" not in sys.argv[1:]
    for t in THEMES:
        write(OUT / f"activity-{t}.svg", activity(t, total, calendar))
        if not everything:
            continue
        write(OUT / f"header-{t}.svg", header(t))
        for slug, name, _ in LINKS:
            write(OUT / f"links/{slug}-{t}.svg", sign(t, slug, name))
        for slug, emblem, name, issuer, _ in CERTS:
            write(OUT / f"certificates/{slug}-{t}.svg", ticket(t, emblem, name, issuer))
        for _, letter, ln, stops in STACK:
            write(OUT / f"stack/line-{letter.lower()}-{t}.svg", badge(t, letter, ln))
            for i, (slug, label) in enumerate(stops):
                write(OUT / f"stack/{slug}-{t}.svg", station(t, slug, label, ln, i == 0, i == len(stops) - 1))
    if everything:
        write(TOOLS.parent / "README.md", readme())
    print(f"{total} contributions, {sum(f.stat().st_size for f in OUT.rglob('*.svg')) // 1024} KB of SVG")
