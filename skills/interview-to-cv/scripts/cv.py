#!/usr/bin/env python3
"""interview-to-cv: check a CV against the approved achievement bank and print it to PDF.

  cv.py doctor                           is this computer ready?
  cv.py init [folder]                    create a private workspace (default ./career-workspace)
  cv.py bank  <workspace>                check the achievement bank and the profile
  cv.py check <application> [--format]   check a CV's content, without printing
  cv.py build <application> --format achievement|portfolio

Standard library only. pypdf is optional and adds the text and link checks.
Exit code: 0 all good, 1 something to fix, 2 wrong usage.
"""
from __future__ import annotations

import argparse
import base64
import html
import json
import mimetypes
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
FORMATS = {
    "achievement": {"label": "Achievement CV", "pages": 1, "projects": 2, "summary": 40},
    "portfolio": {"label": "Portfolio CV", "pages": 2, "projects": 3, "summary": 90},
}
USABLE = {"documented", "candidate-confirmed", "approximate", "derived"}
BLOCKED = {"uncertain", "confidential", "independent"}
BULLET_MAX_WORDS = 45
PLACEHOLDER = re.compile(r"\b(?:TODO|TBD|XX+)\b|\[[^\]]*\]|<[^>]*>")
HEDGE = re.compile(r"\b(?:approximately|about|around|roughly|nearly|almost|maybe|perhaps|over|under|more than|"
                   r"less than|up to|at least|estimated)\b|[~≈+]|\d\s?[–-]\s?\d", re.I)


class CVError(Exception):
    """A problem to show the user as a plain sentence."""


# ------------------------------------------------------------------ figures --
_MAG = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "b": 1e9, "bn": 1e9, "billion": 1e9}
_N = r"\d[\d,]*(?:\.\d+)?"
_M = r"(?:\s?(?:thousand|million|billion|bn|k|m|b)\b)?"
_U = r"(?:\s?(?:%|percentage[ -]points?\b|percent\b|pp\b)|-percentage-point\b|\+?[\s-](?:minute|min|hour|day|week|month|year)s?\b)?"
_NUM = re.compile(rf"(?<![A-Za-z0-9.,])(?P<n>{_N})(?P<m>{_M})(?P<u>{_U})", re.I)
_DASH = re.compile(rf"(?<![A-Za-z0-9.,])({_N})\s?([–—-])\s?({_N})({_M})({_U})", re.I)
_TO = re.compile(rf"(?<![A-Za-z0-9.,])({_N})(\s(?:to|and)\s)({_N})(\s?(?:%|percent\b))", re.I)
_WORDS = {w: float(i) for i, w in enumerate(
    "two three four five six seven eight nine ten eleven twelve thirteen fourteen fifteen sixteen "
    "seventeen eighteen nineteen twenty".split(), 2)}
_BIG = {"hundred": 100.0, "thousand": 1e3, "million": 1e6, "billion": 1e9}
_WORD = re.compile(rf"\b({'|'.join(_WORDS)})\b(?!\s(?:{'|'.join(_BIG)})\b)({_U})", re.I)
_WORD_BIG = re.compile(rf"\b(?:(a|one|{'|'.join(_WORDS)})\s)({'|'.join(_BIG)})\b({_U})", re.I)
# A number the record itself calls approximate must stay approximate on the CV.
_ROUGH = re.compile(r"(?:\b(?:approximately|about|around|roughly|nearly|almost|maybe|perhaps|estimated)\s|[~≈]\s?)"
                    r"([^\s]+(?:\s(?:%|percent(?:age points?)?|thousand|million|billion|minutes?|hours?|days?|weeks?|months?|years?)\b)?)", re.I)
_MULTI = re.compile(r"\b(doubl|halv|tripl|quadrupl)(?:ed|ing)\b", re.I)


def _value(num: str) -> float:
    num = num.rstrip(",")
    if "," in num and not re.fullmatch(r"\d{1,3}(?:,\d{3})+(?:\.\d+)?", num):
        num = num.replace(",", ".", 1)                  # 0,75 is a decimal comma
    return float(re.sub(r"[^\d.]", "", num))


def _unit(u: str) -> str:
    u = (u or "").strip(" -+").lower()
    if m := re.match(r"min|hour|day|week|month|year", u):
        return {"min": "minutes"}.get(m[0], m[0] + "s")
    return "" if not u else "%" if u in ("%", "percent") else "pp"


def figures(text: str) -> set[tuple[object, str]]:
    """The numbers a text prints as (value, unit). 78% and 78 percentage points differ;
    8K, 8,000 and "8 thousand" are the same; "300–400K" is 300K and 400K."""
    text = _DASH.sub(lambda m: f"{m[1]}{m[4]}{m[5]} – {m[3]}{m[4]}{m[5]}", text or "")
    text = _TO.sub(lambda m: f"{m[1]}{m[4]}{m[2]}{m[3]}{m[4]}", text)
    found = [(_value(m["n"]) * _MAG.get(m["m"].strip().lower(), 1), _unit(m["u"])) for m in _NUM.finditer(text)]
    found += [(_WORDS[m[1].lower()], _unit(m[2])) for m in _WORD.finditer(text)]
    found += [(_WORDS.get(m[1].lower(), 1.0) * _BIG[m[2].lower()], _unit(m[3])) for m in _WORD_BIG.finditer(text)]
    # hours are held as minutes, so "45 minutes" and "0.75 hours" are the same claim
    out: set[tuple[object, str]] = {(round(v * 60, 6), "minutes") if u == "hours" else (round(v, 6), u)
                                    for v, u in found}
    out |= {(m[1].lower() + "ed", "") for m in _MULTI.finditer(text)}
    return out


def show(figs) -> str:
    def one(f):
        v, u = f
        v = f"{v:,.6f}".rstrip("0").rstrip(".") if isinstance(v, float) else v
        return v + {"": "", "%": "%", "pp": " percentage points"}.get(u, f" {u}")
    return ", ".join(sorted(map(one, figs))) or "none"


# --------------------------------------------------------------------- bank --
_HEAD = re.compile(r"^###\s+([A-Z]{1,4}-?\d{2,3}[A-Z]?)\s+[—–-]\s+(.+?)\s*$")
_FIELD = re.compile(r"^\s*(?:[-*]\s+)?\*\*(.+?)(?::\*\*|\*\*:)\s*(.*)$")
# Only these fields may supply numbers. Context, limitations and "claims to avoid" may not.
FIGURE_FIELDS = ("scope", "results", "metrics", "cv bullet")
REQUIRED_FIELDS = ("role key", "evidence status", "approved", "results", "source")


class Record:
    def __init__(self, aid: str, title: str):
        self.aid, self.title, self.fields, self.lines = aid, title, {}, []

    def get(self, name: str) -> str:
        return self.fields.get(name, "").strip()

    @property
    def status(self) -> str:
        s = self.get("evidence status").lower().strip(" .`")
        return re.split(r"[\s/(]", s.replace("candidate confirmed", "candidate-confirmed"))[0] if s else ""

    @property
    def approved(self) -> bool:
        return bool(re.fullmatch(r"yes(?:[\s,]+\d{4}-\d{2}-\d{2})?\.?", self.get("approved"), re.I))

    @property
    def text(self) -> str:
        return "\n".join(self.lines)

    @property
    def figures(self) -> set:
        out: set = set()
        for name in FIGURE_FIELDS:
            for clause in re.split(r"(?<=[.;])\s+|\n", self.get(name)):
                if not re.search(r"\b(?:omit|do not use|don't use)\b", clause, re.I):
                    out |= figures(clause)
        return out

    @property
    def rough_figures(self) -> set:
        text = "\n".join(self.get(name) for name in FIGURE_FIELDS)
        return set().union(*(figures(m[1]) for m in _ROUGH.finditer(text)), set()) & self.figures


def _field_name(label: str) -> str:
    label = label.strip().lower()
    for key, start in (("role key", "role key"), ("evidence status", "evidence status"),
                       ("approved", "approved"), ("results", "result"), ("source", "source"),
                       ("scope", "scope"), ("metrics", "metric"),
                       ("cv bullet", "candidate-approved cv bullet")):
        if label.startswith(start):
            return key
    return label


def parse_bank(text: str) -> tuple[dict[str, Record], list[str]]:
    bank: dict[str, Record] = {}
    problems, rec, field, fenced = [], None, None, False
    for line in text.splitlines():
        if line.lstrip().startswith("```"):
            fenced = not fenced
            continue
        if fenced:
            continue
        if m := _HEAD.match(line):
            rec, field = Record(m[1], m[2]), None
            if rec.aid in bank:
                problems.append(f"{rec.aid} is used by two achievements. Give each its own ID.")
            bank[rec.aid] = rec
        elif re.match(r"^#{1,3}\s", line):
            rec = field = None
        elif rec:
            rec.lines.append(line)
            if m := _FIELD.match(line):
                field = _field_name(m[1])
                rec.fields[field] = m[2]
            elif field:
                rec.fields[field] += "\n" + line
    return bank, problems


# --------------------------------------------------------------- workspace --
def read_json(path: Path) -> dict:
    try:
        data = json.loads(path.read_text(encoding="utf-8-sig"))
    except FileNotFoundError:
        raise CVError(f"{path} does not exist yet.") from None
    except json.JSONDecodeError as e:
        raise CVError(f"{path.name} is not valid JSON: line {e.lineno}, {e.msg}.") from None
    if not isinstance(data, dict):
        raise CVError(f"{path.name} must hold one JSON object.")
    return data


def workspace_of(path: Path) -> Path:
    path = path.resolve()
    for p in (path, *path.parents):
        if (p / "profile.json").is_file():
            return p
    raise CVError(f"No profile.json in {path} or above it. Run `cv.py init` first.")


def load_workspace(ws: Path) -> tuple[dict, dict[str, Record], list[str]]:
    profile = read_json(ws / "profile.json")
    path = ws / "achievement_bank.md"
    if not path.is_file():
        raise CVError(f"{path} does not exist yet. The interview writes it.")
    bank, problems = parse_bank(path.read_text(encoding="utf-8-sig"))
    return profile, bank, problems


def web_link(url) -> bool:
    return isinstance(url, str) and bool(re.match(r"https?://[^\s/]+\.[^\s]+$", url))


def profile_problems(profile: dict, bank: dict[str, Record], ws: Path, approval: bool = True) -> list[str]:
    out = [f'profile.json has no "{k}".' for k in ("name", "email", "location", "education")
           if not profile.get(k)]
    if not profile.get("roles") and not profile.get("projects"):
        out.append("profile.json has no roles and no projects. A CV needs at least one of them.")
    if approval and not profile.get("approved"):
        out.append("The candidate has not approved the profile yet (profile.json, \"approved\").")
    for link in profile.get("links") or []:
        if not web_link(link.get("url")):
            out.append(f"The header link {link.get('label') or '(no label)'} is not a full web address.")
    keys = []
    for r in profile.get("roles") or []:
        keys.append(r.get("key"))
        out += [f"Role {r.get('key') or r.get('title') or '(unnamed)'} has no \"{k}\"."
                for k in ("key", "title", "employer", "dates") if not r.get(k)]
    out += [f'Two roles share the key "{k}".' for k in sorted({k for k in keys if k and keys.count(k) > 1})]
    for ed in profile.get("education") or []:
        out += [f"An education entry has no \"{k}\"." for k in ("degree", "school") if not ed.get(k)]
        details = ed.get("details") or []
        if not isinstance(details, list) or not all(isinstance(d, str) for d in details):
            out.append('The "details" of an education entry must be a list of short lines.')
        elif PLACEHOLDER.search(" ".join(details)):
            out.append("An education entry still has a placeholder.")
    for lang in profile.get("languages") or []:
        if not isinstance(lang, dict) or not lang.get("name") or not lang.get("level"):
            out.append('Each entry in "languages" needs a "name" and a "level", such as English and C1.')
    ids = []
    for p in profile.get("projects") or []:
        pid = p.get("id") or "(no id)"
        ids.append(pid)
        out += [f'Project {pid} has no "{k}".' for k in ("title", "label", "bullets") if not p.get(k)]
        if p.get("link") and not web_link(p["link"].get("url")):
            out.append(f"The link of project {pid} is not a full web address.")
        if p.get("image"):
            image = (ws / p["image"]).resolve()
            if ws.resolve() not in image.parents:
                out.append(f"The preview of project {pid} must be inside the workspace folder.")
            elif not image.is_file():
                out.append(f"The preview of project {pid} is missing: {p['image']}.")
            elif image.suffix.lower() not in (".png", ".jpg", ".jpeg", ".webp"):
                out.append(f"The preview of project {pid} must be a PNG, JPG or WebP picture.")
    known = set(bank) | set(ids)
    for skill, evidence in (profile.get("skills") or {}).items():
        evidence = evidence if isinstance(evidence, list) else [evidence]
        if not evidence or not all(isinstance(x, str) and x for x in evidence):
            out.append(f"Skill {skill} has no evidence. Name an achievement, a project or \"education\".")
            continue
        lost = [x for x in evidence if x not in known and not x.lower().startswith("education")]
        if lost:
            out.append(f"Skill {skill} points to {', '.join(lost)}, which does not exist.")
            continue
        projects = {p.get("id"): json.dumps(p, ensure_ascii=False) for p in profile.get("projects") or []}
        silent = [x for x in evidence if x in known and
                  not mentions(skill, f"{bank[x].title}\n{bank[x].text}" if x in bank else projects[x], False)]
        if silent:
            out.append(f"Skill {skill} is not mentioned in {', '.join(silent)}. Name the tool or method there "
                       "if the candidate used it, or remove the link.")
    return out


def bank_problems(profile: dict, bank: dict[str, Record]) -> list[str]:
    keys = {r.get("key") for r in profile.get("roles") or []}
    # A first-time job seeker may have projects only.
    out = [] if bank or profile.get("projects") else ["The achievement bank has no achievements yet."]
    for aid, r in bank.items():
        out += [f'{aid} has no "{f}" line.' for f in REQUIRED_FIELDS if not r.get(f)]
        if r.status and r.status not in USABLE | BLOCKED:
            out.append(f'{aid} has the unknown evidence status "{r.status}". '
                       f"Use one of: {', '.join(sorted(USABLE | BLOCKED))}.")
        if r.get("role key") and r.get("role key") not in keys:
            out.append(f'{aid} belongs to the role "{r.get("role key")}", which is not in profile.json.')
    return out


# ------------------------------------------------------------------- checks --
def plain(text) -> str:
    return str(text or "").replace("**", "").strip()


def words(text: str) -> int:
    return len(plain(text).split())


def items_for(cv: dict, key: str, fmt: str | None) -> list[dict]:
    items = (cv.get("roles") or {}).get(key) or []
    return [i for i in items if isinstance(i, dict) and not (fmt == "achievement" and i.get("portfolio_only"))]


# Skill names that are also ordinary words are matched with their capital letter only.
EVERYDAY = {"excel", "r", "c", "go", "word", "access", "teams", "outlook", "swift", "rust", "spark", "looker"}


def mentions(skill: str, text: str, exact_case: bool) -> bool:
    return bool(re.search(rf"(?<!\w){re.escape(skill)}(?!\w)", text, 0 if exact_case else re.I))


def cv_problems(profile: dict, bank: dict[str, Record], cv: dict, fmt: str | None) -> tuple[list[str], list[str]]:
    """(problems, notes). A problem stops the build."""
    out: list[str] = []
    notes: list[str] = []
    roles = {r.get("key"): r for r in profile.get("roles") or []}
    allowed_top = set().union(*(figures(f) for f in profile.get("summary_facts") or []), set())
    total = 0
    for key, items in (cv.get("roles") or {}).items():
        if key not in roles:
            out.append(f'"{key}" is not a role in profile.json.')
            continue
        if not isinstance(items, list) or not all(isinstance(i, dict) for i in items):
            out.append(f'The bullets of "{key}" could not be read.')
            continue
        for item in items_for(cv, key, fmt):
            total += 1
            aid, text = str(item.get("aid") or ""), plain(item.get("text"))
            where = f"Bullet {aid or '(no ID)'} of {roles[key].get('employer')}"
            rec = bank.get(aid)
            if rec is None:
                out.append(f"{where}: this ID is not in the achievement bank.")
                continue
            if rec.get("role key") != key:
                out.append(f'{where}: {aid} belongs to the role "{rec.get("role key")}".')
            if rec.status not in USABLE:
                out.append(f'{where}: {aid} is marked "{rec.status or "no status"}", so it cannot be used '
                           "as employer experience.")
            if not rec.approved:
                out.append(f"{where}: the candidate has not approved {aid} yet.")
            if not text:
                out.append(f"{where} is empty.")
                continue
            if fmt != "achievement" and not plain(item.get("title")):
                out.append(f"{where} has no short title, which the Portfolio CV prints in bold.")
            whole = f"{plain(item.get('title'))}. {text}"
            allowed_top |= rec.figures
            if bad := figures(whole) - rec.figures:
                out.append(f"{where} prints {show(bad)}, which {aid} does not support. "
                           f"Supported: {show(rec.figures)}.")
            if PLACEHOLDER.search(whole):
                out.append(f"{where} still has a placeholder.")
            if words(text) > BULLET_MAX_WORDS:
                out.append(f"{where} has {words(text)} words. The limit is {BULLET_MAX_WORDS}.")
            for skill in profile.get("skills") or {}:
                if mentions(skill, whole, skill.lower() in EVERYDAY) and not mentions(skill, f"{rec.title}\n{rec.text}", False):
                    out.append(f"{where} mentions {skill}, which {aid} does not.")
            rough = figures(text) & rec.rough_figures
            if rough and not HEDGE.search(text):
                out.append(f"{where} prints {show(rough)} as exact, but {aid} says approximately.")
            elif rec.status == "approximate" and figures(text) and not HEDGE.search(text):
                notes.append(f'{where}: {aid} is approximate. Say "approximately" unless this figure is exact.')
    if not total and not cv.get("projects"):
        out.append("The CV has no experience bullets and no projects. It needs at least one of them.")
    for p in profile.get("projects") or []:
        if p.get("id") in (cv.get("projects") or []):
            allowed_top |= figures(" ".join(map(plain, p.get("bullets") or [])))
    for ed in profile.get("education") or []:
        allowed_top |= figures(" ".join(map(plain, ed.get("details") or [])))

    for name, limit in (("headline", 12), ("summary", 90)):
        text = plain(cv.get(name))
        if not text:
            out.append(f"The {name} is empty.")
            continue
        if bad := figures(text) - allowed_top:
            out.append(f"The {name} prints {show(bad)}. Use figures from this CV's achievements, "
                       "projects or education, or from summary_facts in profile.json.")
        if PLACEHOLDER.search(text):
            out.append(f"The {name} still has a placeholder.")
        if words(text) > limit:
            out.append(f"The {name} has {words(text)} words. The limit is {limit}.")
    if fmt and words(cv.get("summary")) > FORMATS[fmt]["summary"]:
        notes.append(f"The summary has {words(cv.get('summary'))} words. "
                     f"{FORMATS[fmt]['summary']} or fewer suits the {FORMATS[fmt]['label']}.")

    known = {p.get("id"): p for p in profile.get("projects") or []}
    picked = cv.get("projects") or []
    for pid in picked:
        if pid not in known:
            out.append(f'Project "{pid}" is not in profile.json.')
        elif PLACEHOLDER.search(" ".join(map(plain, known[pid].get("bullets") or []))):
            out.append(f"Project {pid} still has a placeholder.")
    if fmt == "portfolio" and not picked:
        out.append("The Portfolio CV needs at least one project. Without projects, use the Achievement CV.")
    if fmt and len(picked) > project_limit(cv, fmt):
        notes.append(f"The {FORMATS[fmt]['label']} prints the first {project_limit(cv, fmt)} projects "
                     f"of {len(picked)}.")
    if fmt == "portfolio" and picked and not any((known.get(p) or {}).get("image") for p in picked[:3]):
        notes.append("No chosen project has a preview picture, so the Portfolio section prints text only.")

    if not cv.get("skills"):
        out.append("The CV lists no skills.")
    for label, names in (cv.get("skills") or {}).items():
        for name in names:
            if name not in (profile.get("skills") or {}):
                out.append(f"Skill {name} is not in profile.json, so nothing supports it.")
    hidden = cv.get("hide_roles") or []
    out += [f'hide_roles names "{k}", which is not a role in profile.json.' for k in hidden if k not in roles]
    if gone := [k for k in hidden if k in roles]:
        notes.append(f"Left off this CV: {', '.join(roles[k]['employer'] for k in gone)}. "
                     "Tell the candidate, in case it opens a gap in the dates.")
    return out, notes


# ------------------------------------------------------------------- layout --
def e(text) -> str:
    return html.escape(plain(text).replace(" -- ", " – "), quote=True)


def bare(url: str) -> str:
    return re.sub(r"^(https?://)?(www\.)?|/$", "", url)


def section(title: str, body: str) -> str:
    return f"<section><h2>{title}</h2>{body}</section>" if body else ""


def shown_roles(profile: dict, cv: dict, fmt: str) -> list[tuple[dict, list[dict]]]:
    """Every role in profile order. A role without bullets still prints its heading line."""
    hidden = cv.get("hide_roles") or []
    return [(r, items_for(cv, r["key"], fmt)) for r in profile["roles"] if r["key"] not in hidden]


def project_limit(cv: dict, fmt: str) -> int:
    return 3 if cv.get("early_career") else FORMATS[fmt]["projects"]


def project_bullets(p: dict, cv: dict, fmt: str) -> list[str]:
    return p["bullets"][:2] if fmt == "achievement" and not cv.get("early_career") else p["bullets"]


def details_html(ed: dict) -> str:
    items = "".join(f"<li>{e(d)}</li>" for d in ed.get("details") or [])
    return f"<ul>{items}</ul>" if items else ""


def shown_projects(profile: dict, cv: dict, fmt: str) -> list[dict]:
    lib = {p["id"]: p for p in profile.get("projects") or []}
    return [lib[p] for p in (cv.get("projects") or [])[:project_limit(cv, fmt)]]


def skills_html(cv: dict) -> str:
    return "".join(f'<p class="skill"><b>{e(label)}:</b> {e(", ".join(names))}</p>'
                   for label, names in cv["skills"].items() if names)


def project_link(p: dict) -> str:
    link = p.get("link")
    return f'<a href="{e(link["url"])}">{e(link.get("label") or "View project")} ↗</a>' if link else ""


def languages_line(profile: dict) -> str:
    return ", ".join(f"{x['name']} ({x['level']})" for x in profile.get("languages") or [])


def languages_html(profile: dict) -> str:
    rows = (("Languages", languages_line(profile)), ("Right to work", profile.get("work_rights")))
    body = "".join(f'<p class="skill"><b>{label}:</b> {e(text)}</p>' for label, text in rows if text)
    return section("Languages &amp; Right to Work" if rows[1][1] else "Languages", body)


def achievement_html(profile: dict, cv: dict) -> str:
    contact = [e(profile[k]) for k in ("phone", "location") if profile.get(k)]
    contact.append(f'<a href="mailto:{e(profile["email"])}">{e(profile["email"])}</a>')
    links = [f'<a href="{e(x["url"])}">{e(bare(x["url"]))}</a>' for x in profile.get("links") or []]
    head = (f'<header><div class="contact">{"<br>".join(contact)}</div><div class="name">'
            f'<h1>{e(profile["name"])}</h1><p class="headline">{e(cv["headline"])}</p></div>'
            f'<div class="links">{"<br>".join(links)}</div></header>')
    jobs = []
    for r, items in shown_roles(profile, cv, "achievement"):
        company = " – ".join(e(x) for x in (r["employer"], r.get("about")) if x)
        bullets = "".join(f"<li>{e(i['text'])}</li>" for i in items)
        jobs.append(f'<div class="role"><div class="row"><b>{e(r["title"])}</b><span class="d">{e(r["dates"])}</span></div>'
                    f'<div class="row company"><span>{company}</span><span class="d">{e(r.get("location"))}</span></div>'
                    + (f"<ul>{bullets}</ul>" if bullets else "") + "</div>")
    projects = []
    for p in shown_projects(profile, cv, "achievement"):
        title = " – ".join(e(x) for x in (p["title"], p.get("stack")) if x) + f" | {e(p['label'])}"
        projects.append(f'<div class="proj"><div class="row"><b>{title}</b><span class="d">{project_link(p)}</span></div>'
                        f'<ul>{"".join(f"<li>{e(b)}</li>" for b in project_bullets(p, cv, "achievement"))}</ul></div>')
    edu = "".join(f'<div class="edu row"><span>{e(x["degree"])} – {e(x["school"])}</span>'
                  f'<span class="d">{e(x.get("dates"))}</span></div>{details_html(x)}' for x in profile["education"])
    main = [section("Experience", "".join(jobs)), section("Portfolio", "".join(projects)), section("Education", edu)]
    if cv.get("early_career"):
        main = main[1:] + main[:1]
    return (head + f'<section class="positioning"><p>{e(cv["summary"])}</p></section>'
            + section("Technical Skills", skills_html(cv)) + "".join(main) + languages_html(profile))


def data_uri(path: Path) -> str:
    kind = mimetypes.guess_type(path.name)[0] or "image/png"
    return f"data:{kind};base64," + base64.b64encode(path.read_bytes()).decode()


def portfolio_html(profile: dict, cv: dict, ws: Path) -> str:
    contact = [e(profile[k]) for k in ("location", "phone") if profile.get(k)]
    contact.append(f'<a href="mailto:{e(profile["email"])}">{e(profile["email"])}</a>')
    links = [f'<a href="{e(x["url"])}">{e(x.get("label") or bare(x["url"]))} ↗</a>'
             for x in profile.get("links") or []]
    head = (f'<header><div class="name"><h1>{e(profile["name"].upper())}</h1><p class="headline">{e(cv["headline"])}</p></div>'
            f'<div class="contact">{"<br>".join(contact)}</div><div class="links">{"<br>".join(links)}</div></header>')
    projects = []
    for p in shown_projects(profile, cv, "portfolio"):
        title = " | ".join(e(x) for x in (p["title"], p.get("subtitle")) if x)
        text = (f'<div class="ptext"><p class="stack"><i>{" · ".join(e(x) for x in (p["label"], p.get("stack")) if x)}</i></p>'
                f'<ul>{"".join(f"<li>{e(b)}</li>" for b in p["bullets"])}</ul></div>')
        if p.get("image"):
            text = (f'<div class="with-img">{text}<figure><img src="{data_uri(ws / p["image"])}" alt="{e(p["title"])} preview">'
                    "<figcaption>Project preview</figcaption></figure></div>")
        projects.append(f'<div class="proj"><div class="row ptitle"><b>{title}</b>'
                        f'<span class="plink">{project_link(p)}</span></div>{text}</div>')
    jobs, last = [], None
    for r, items in shown_roles(profile, cv, "portfolio"):
        sub = [r.get("location"), r.get("about") if r["employer"] != last else ""]
        last = r["employer"]
        bullets = "".join(f'<li><b>{e(i["title"])}:</b> {e(i["text"])}</li>' for i in items)
        jobs.append(f'<div class="role"><div class="row"><span class="t"><b>{e(r["title"])}</b> | {e(r["employer"])}</span>'
                    f'<span class="d">{e(r["dates"])}</span></div><div class="sub">{" · ".join(e(s) for s in sub if s)}</div>'
                    + (f"<ul>{bullets}</ul>" if bullets else "") + "</div>")
    edu = "".join(f'<div class="edu row"><span class="t"><b>{e(x["degree"])}</b> | '
                  f'{", ".join(e(v) for v in (x["school"], x.get("location")) if v)}</span>'
                  f'<span class="d">{e(x.get("dates"))}</span></div>{details_html(x)}' for x in profile["education"])
    work = section("Experience" if cv.get("early_career") else "Professional Experience", "".join(jobs))
    skills, study = section("Technical Skills", skills_html(cv)), section("Education", edu)
    return (head + section("Professional Summary", f'<p>{e(cv["summary"])}</p>')
            + section("Portfolio", "".join(projects))
            + (study + skills + work if cv.get("early_career") else work + skills + study)
            + languages_html(profile))


def render(profile: dict, cv: dict, fmt: str, ws: Path) -> str:
    css = (SKILL / "assets" / f"{fmt}.css").read_text(encoding="utf-8")
    paper = "letter" if str(profile.get("paper", "")).lower() == "letter" else "A4"
    body = achievement_html(profile, cv) if fmt == "achievement" else portfolio_html(profile, cv, ws)
    return (f'<!doctype html><html lang="en"><head><meta charset="utf-8"><title>{e(profile["name"])} - CV</title>'
            f'<style>{css.replace("__PAPER__", paper)}</style></head><body>{body}</body></html>')


def markdown(profile: dict, cv: dict, fmt: str) -> str:
    """What the PDF prints, as plain Markdown to copy into Word or a job form."""
    out = [f"# {profile['name']}", "", plain(cv["headline"]), "",
           " | ".join(str(profile[k]) for k in ("location", "phone", "email") if profile.get(k))]
    out += [f"{x.get('label') or 'Link'}: {x['url']}" for x in profile.get("links") or []]
    out += ["", "## Summary", "", plain(cv["summary"]), "", "## Skills", ""]
    out += [f"- {label}: {', '.join(names)}" for label, names in cv["skills"].items()]
    work, study, folio = [], ["", "## Education", ""], []
    if shown_roles(profile, cv, fmt):
        work += ["", "## Experience"]
    for r, items in shown_roles(profile, cv, fmt):
        work += ["", f"### {r['title']}, {r['employer']} ({r['dates']})", ""]
        work += [("- " if fmt == "achievement" else f"- {plain(i['title'])}: ") + plain(i["text"]) for i in items]
    if projects := shown_projects(profile, cv, fmt):
        folio += ["", "## Portfolio"]
        for p in projects:
            folio += ["", f"### {p['title']} ({p['label']})", ""] + [
                f"- {plain(b)}" for b in project_bullets(p, cv, fmt)]
            if p.get("link"):
                folio.append(f"- {p['link']['url']}")
    for x in profile["education"]:
        study.append(f"- {x['degree']}, {x['school']} {x.get('dates') or ''}".rstrip())
        study += [f"  - {plain(d)}" for d in x.get("details") or []]
    out += folio + study + work if cv.get("early_career") else work + folio + study
    if spoken := languages_line(profile):
        out += ["", "## Languages", "", spoken]
    if profile.get("work_rights"):
        out += ["", f"Right to work: {plain(profile['work_rights'])}"]
    return "\n".join(out) + "\n"


# ---------------------------------------------------------------------- PDF --
def browser() -> str | None:
    if chosen := os.environ.get("CV_BROWSER"):
        if found := (chosen if Path(chosen).is_file() else shutil.which(chosen)):
            return found
        print(f"NOTE  CV_BROWSER points to {chosen}, which was not found. Looking for Chrome or Edge instead.")
    places = []
    for root in ("PROGRAMFILES", "PROGRAMFILES(X86)", "LOCALAPPDATA"):
        if base := os.environ.get(root):
            places += [Path(base) / "Google/Chrome/Application/chrome.exe",
                       Path(base) / "Microsoft/Edge/Application/msedge.exe"]
    for app in ("Google Chrome", "Microsoft Edge", "Chromium"):
        places += [Path(f"/Applications/{app}.app/Contents/MacOS/{app}"),
                   Path.home() / f"Applications/{app}.app/Contents/MacOS/{app}"]
    for p in places:
        if p.is_file():
            return str(p)
    names = ("google-chrome", "google-chrome-stable", "chromium", "chromium-browser", "microsoft-edge")
    return next((found for n in names if (found := shutil.which(n))), None)


def print_pdf(document: str, pdf: Path) -> None:
    exe = browser()
    if not exe:
        raise CVError("Chrome or Edge was not found. Run `cv.py doctor`.")
    try:
        pdf.unlink(missing_ok=True)              # an old file must never pass for a new one
    except PermissionError:
        raise CVError(f"{pdf.name} is open in another program. Close it and build again.") from None
    # Inside Codex's sandbox the browser cannot start its own inner sandbox and quits. Only then, retry
    # without the inner one: the page is this tool's own local file, with escaped text and no scripts.
    log = ""
    for extra in ([], ["--no-sandbox"]):
        with tempfile.TemporaryDirectory(ignore_cleanup_errors=True) as tmp:
            page = Path(tmp) / "cv.html"
            page.write_text(document, encoding="utf-8")
            try:
                run = subprocess.run(
                    [exe, "--headless=new", "--disable-gpu", "--no-first-run", "--no-pdf-header-footer",
                     f"--user-data-dir={Path(tmp) / 'browser'}", f"--print-to-pdf={pdf}", *extra, page.as_uri()],
                    capture_output=True, text=True, errors="replace", timeout=45)
                log = (run.stderr or "")[-600:]
            except (OSError, subprocess.TimeoutExpired) as ex:
                log = type(ex).__name__
        if pdf.is_file() and pdf.stat().st_size:
            return
    raise CVError(f"The browser produced no PDF. In Codex, allow the command to run outside the sandbox.\n{log}")


def pdf_problems(pdf: Path, profile: dict, cv: dict, fmt: str) -> tuple[int, list[str], list[str]]:
    """(pages, problems, notes)"""
    limit, out, notes = FORMATS[fmt]["pages"], [], []
    try:
        from pypdf import PdfReader
    except ImportError:
        pages = len(re.findall(rb"/Type\s*/Page(?![A-Za-z])", pdf.read_bytes()))
        notes.append("Text and link checks were skipped. `python -m pip install pypdf` turns them on.")
    else:
        reader = PdfReader(str(pdf))
        pages = len(reader.pages)
        text = "\n".join(p.extract_text() or "" for p in reader.pages)
        flat = re.sub(r"\s+", "", text).lower()
        if "(cid:" in text or "\ufffd" in text:
            out.append("Some letters in the PDF cannot be read as text by an application system.")
        must = [profile["name"], profile["email"], profile.get("phone")]
        must += [i["text"] for _, items in shown_roles(profile, cv, fmt) for i in items]
        must += [b for p in shown_projects(profile, cv, fmt) for b in project_bullets(p, cv, fmt)]
        must += [languages_line(profile), profile.get("work_rights")]
        must += [d for x in profile["education"] for d in x.get("details") or []]
        for want in filter(None, must):
            if re.sub(r"\s+", "", plain(want)).lower() not in flat:
                out.append(f'The PDF text does not contain "{plain(want)[:60]}".')
        uris = {str(a.get_object().get("/A", {}).get("/URI", "")).rstrip("/")
                for p in reader.pages for a in (p.get("/Annots") or [])}
        urls = [x["url"] for x in profile.get("links") or []]
        urls += [p["link"]["url"] for p in shown_projects(profile, cv, fmt) if p.get("link")]
        out += [f"The link {u} is missing from the PDF." for u in urls if u.rstrip("/") not in uris]
    if pages < 1:
        out.append("The page count could not be read.")
    elif pages > limit:
        out.append(f"The CV runs to {pages} pages. The {FORMATS[fmt]['label']} allows {limit}. "
                   "Shorten or remove the weakest bullets.")
    return pages, out, notes


# ----------------------------------------------------------------- commands --
def report(problems: list[str], notes: list[str]) -> None:
    for p in problems:
        print(f"FIX   {p}")
    for n in notes:
        print(f"NOTE  {n}")


def cmd_doctor(_args) -> int:
    print(f"OK    Python {sys.version.split()[0]}")
    exe = browser()
    if exe:
        print(f"OK    Browser for PDF printing: {exe}")
    else:
        print("FIX   Install Google Chrome or Microsoft Edge, or set CV_BROWSER to the browser's full path.")
    try:
        import pypdf
        print(f"OK    pypdf {pypdf.__version__} (text and link checks)")
    except ImportError:
        print("NOTE  Optional: `python -m pip install pypdf` adds the text and link checks.")
    return 0 if exe else 1


def privacy_problems(ws: Path) -> list[str]:
    """Career files Git would share. Ignoring a file does not untrack it."""
    out = []
    ignore = ws / ".gitignore"
    if not ignore.is_file() or "*" not in ignore.read_text(encoding="utf-8").split():
        out.append(f"{ignore} does not ignore everything. Add a line with only * so Git skips this folder.")
    try:
        run = subprocess.run(["git", "-C", str(ws), "ls-files"], capture_output=True, text=True, timeout=20)
        if run.returncode == 0 and run.stdout.strip():
            out.append("Git already tracks files in this folder. Ask before running `git rm --cached` on them. "
                       "Earlier commits still hold them.")
    except (OSError, subprocess.TimeoutExpired):
        pass
    return out


def cmd_init(args) -> int:
    ws = Path(args.folder).resolve()
    if ws == SKILL or SKILL in ws.parents:
        raise CVError("Keep career data outside the skill folder, so it is never shared with it.")
    if not ws.exists():
        # Keep other users of a shared Mac or Linux computer out. On Windows, Python turns 0o700 into an
        # access list that locks out either the user or Codex's sandbox account, whichever did not create it.
        ws.mkdir(parents=True, mode=0o777 if os.name == "nt" else 0o700)
    (ws / "applications").mkdir(parents=True, exist_ok=True)
    (ws / "images").mkdir(exist_ok=True)
    starters = {
        ".gitignore": "# Private career data: never commit this folder.\n*\n",
        "profile.json": json.dumps({"approved": "", "name": "", "location": "", "phone": "", "email": "",
                                    "paper": "A4", "links": [], "summary_facts": [], "roles": [],
                                    "education": [], "projects": [], "skills": {},
                                    "languages": [], "work_rights": ""}, indent=2) + "\n",
        "achievement_bank.md": "# Career Achievement Bank (private)\n",
        "interview_notes.md": "# Interview notes (private)\n\n## Where we are\n\nNot started.\n\n## Open questions\n",
    }
    for name, text in starters.items():
        path = ws / name
        if path.exists():
            print(f"KEPT  {path}")
        else:
            path.write_text(text, encoding="utf-8")
            print(f"NEW   {path}")
    problems = privacy_problems(ws)
    report(problems, [])
    return 1 if problems else 0


def cmd_bank(args) -> int:
    ws = workspace_of(Path(args.workspace))
    profile, bank, problems = load_workspace(ws)
    problems += bank_problems(profile, bank) + profile_problems(profile, bank, ws, approval=False)
    problems += privacy_problems(ws)
    for aid, r in bank.items():
        ready = r.approved and r.status in USABLE
        print(f"{'READY' if ready else 'HOLD '} {aid} {r.title} [{r.status or 'no status'}, "
              f"{'approved' if r.approved else 'not approved'}] figures: {show(r.figures)}")
    report(problems, [])
    if not problems and not profile.get("approved"):
        print("NEXT  Show the candidate the summary and ask for approval. No CV can be built before that.")
    return 1 if problems else 0


def _checked(args):
    folder = Path(args.application).resolve()
    ws = workspace_of(folder)
    profile, bank, problems = load_workspace(ws)
    cv = read_json(folder / "cv.json")
    problems += profile_problems(profile, bank, ws)
    more, notes = cv_problems(profile, bank, cv, args.format)
    return folder, ws, profile, cv, problems + more, notes


def cmd_check(args) -> int:
    *_, problems, notes = _checked(args)
    report(problems, notes)
    print("Content check: " + ("something to fix." if problems else "passed."))
    return 1 if problems else 0


def cmd_build(args) -> int:
    folder, ws, profile, cv, problems, notes = _checked(args)
    if problems:
        report(problems, notes)
        print("Not built. Fix the lines above first.")
        return 1
    label = FORMATS[args.format]["label"]
    stem = re.sub(r'[\\/:*?"<>|]', "", profile["name"]).strip() + f" - {label}"
    pdf = folder / f"{stem}.pdf"
    print_pdf(render(profile, cv, args.format, ws), pdf)
    (folder / f"{stem}.md").write_text(markdown(profile, cv, args.format), encoding="utf-8")
    pages, problems, more = pdf_problems(pdf, profile, cv, args.format)
    report(problems, notes + more)
    print(f"PDF   {pdf} ({pages} page{'s' if pages != 1 else ''})")
    print(f"TEXT  {folder / (stem + '.md')}")
    print("Build: " + ("needs a fix before sending." if problems else "passed."))
    return 1 if problems else 0


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(encoding="utf-8", errors="replace")
    ap = argparse.ArgumentParser(prog="cv.py", description="Check and print an evidence-backed CV.")
    sub = ap.add_subparsers(dest="command", required=True)
    sub.add_parser("doctor").set_defaults(run=cmd_doctor)
    p = sub.add_parser("init")
    p.add_argument("folder", nargs="?", default="career-workspace")
    p.set_defaults(run=cmd_init)
    p = sub.add_parser("bank")
    p.add_argument("workspace", nargs="?", default="career-workspace")
    p.set_defaults(run=cmd_bank)
    for name, run in (("check", cmd_check), ("build", cmd_build)):
        p = sub.add_parser(name)
        p.add_argument("application")
        p.add_argument("--format", choices=list(FORMATS), required=name == "build")
        p.set_defaults(run=run)
    args = ap.parse_args(argv)
    if sys.version_info < (3, 10):
        print(f"FIX   Python 3.10 or newer is needed. This is {sys.version.split()[0]}.")
        return 1
    try:
        return args.run(args)
    except CVError as ex:
        print(f"FIX   {ex}")
        return 1


if __name__ == "__main__":
    sys.exit(main())
