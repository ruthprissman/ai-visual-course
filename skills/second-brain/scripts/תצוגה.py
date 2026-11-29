# -*- coding: utf-8 -*-
"""התצוגה של המוח: דף שמראה מה יש במוח ומה מחכה, ואם חיברו, גם את המייל והיומן.

    python _כלים/תצוגה.py --open            בונה את כל הצורות, ופותח את זו שנבחרה
    python _כלים/תצוגה.py --open --look רשת   פותח צורה אחרת, פעם אחת
    python _כלים/תצוגה.py --looks           רשימת הצורות שיש במוח

הצורות הן תבניות ב"_כלים/תצוגות/": היום.html, משימות.html, רשת.html, וכל צורה שנבנתה לפי בקשה.
כל התבניות מקבלות את אותם נתונים (החוזה ב"reference/מבנה.md" של הסקיל). הכלי רק ממלא אותם.

המייל והיומן לא נקראים כאן. Claude קורא אותם דרך הקונקטורים וכותב:
- "תצוגה/מיילים.json"
- "תצוגה/יומן.json"
הדפים נכתבים ל"תצוגה/". התיקייה הזאת לא עולה לגיט, כי יש בה שמות מהמייל,
ולכן הכלי לא כותב כלום כשה־.gitignore לא משאיר אותה בחוץ.
"""
import argparse
import colorsys
import datetime as dt
import json
import os
import re
import subprocess
import sys

sys.stdout.reconfigure(encoding="utf-8")
sys.stderr.reconfigure(encoding="utf-8")

HERE = os.path.dirname(os.path.abspath(__file__))
BRAIN = os.path.dirname(HERE)
sys.path.insert(0, HERE)
import לוח  # noqa: E402
import מפה  # noqa: E402

LOOKS_DIR = os.path.join(HERE, "תצוגות")
OUT_DIR = os.path.join(BRAIN, "תצוגה")
MAIL_FILE = os.path.join(OUT_DIR, "מיילים.json")
CAL_FILE = os.path.join(OUT_DIR, "יומן.json")
DISPLAY_SETTINGS = os.path.join(OUT_DIR, "הגדרות.json")
GITIGNORE = os.path.join(BRAIN, ".gitignore")
PLACEHOLDER = "__BRAIN_DATA__"
TITLE_MARK = "__TITLE__"

# הצורות שבאות עם הסקיל, בסדר הזה. צורה שנבנתה לפי בקשה באה אחריהן
BUILT_IN = [("היום", "היום שלי"), ("משימות", "משימות"), ("רשת", "רשת")]
DEFAULT_LOOK = "היום"
STALE_HOURS = 6

WEEKDAYS = ["יום שני", "יום שלישי", "יום רביעי", "יום חמישי", "יום שישי", "שבת", "יום ראשון"]
MONTHS = ["ינואר", "פברואר", "מרץ", "אפריל", "מאי", "יוני", "יולי", "אוגוסט",
          "ספטמבר", "אוקטובר", "נובמבר", "דצמבר"]


# ---------- התאריך העברי ----------
# לפי Reingold ו־Dershowitz, Calendrical Calculations. החודשים: ניסן=1 ... אדר ב׳=13

HEBREW_EPOCH = -1373427  # א׳ בתשרי של שנה 1, כמספר יום (כמו date.toordinal)


def _elapsed(year):
    months = (235 * year - 234) // 19
    parts = 12084 + 13753 * months
    day = months * 29 + parts // 25920
    return day + 1 if (3 * (day + 1)) % 7 < 3 else day


def _correction(year):
    ny0, ny1, ny2 = _elapsed(year - 1), _elapsed(year), _elapsed(year + 1)
    if ny2 - ny1 == 356:
        return 2
    if ny1 - ny0 == 382:
        return 1
    return 0


def _new_year(year):
    return HEBREW_EPOCH + _elapsed(year) + _correction(year)


def _leap(year):
    return (7 * year + 1) % 19 < 7


def _month_days(month, year):
    length = _new_year(year + 1) - _new_year(year)
    if month in (2, 4, 6, 10, 13) or (month == 12 and not _leap(year)):
        return 29
    if month == 8 and length not in (355, 385):
        return 29
    if month == 9 and length in (353, 383):
        return 29
    return 30


def _fixed(year, month, day):
    fixed = _new_year(year) + day - 1
    last = 13 if _leap(year) else 12
    if month < 7:
        fixed += sum(_month_days(m, year) for m in range(7, last + 1))
        fixed += sum(_month_days(m, year) for m in range(1, month))
    else:
        fixed += sum(_month_days(m, year) for m in range(7, month))
    return fixed


def _gematria(n):
    letters = ""
    while n >= 400:
        letters += "ת"
        n -= 400
    for value, letter in ((300, "ש"), (200, "ר"), (100, "ק")):
        if n >= value:
            letters += letter
            n -= value
    if n in (15, 16):
        letters += "טו" if n == 15 else "טז"
        n = 0
    for value, letter in ((90, "צ"), (80, "פ"), (70, "ע"), (60, "ס"), (50, "נ"), (40, "מ"),
                          (30, "ל"), (20, "כ"), (10, "י")):
        if n >= value:
            letters += letter
            n -= value
    if n:
        letters += "אבגדהוזחט"[n - 1]
    return letters[:-1] + "״" + letters[-1] if len(letters) > 1 else letters + "׳"


def hebrew_date(day):
    """"י״ט בכסלו תשפ״ז"."""
    fixed = day.toordinal()
    approx = int((fixed - HEBREW_EPOCH) / (35975351 / 98496)) + 1
    year = approx - 1
    while _new_year(year + 1) <= fixed:
        year += 1
    month = 7 if fixed < _fixed(year, 1, 1) else 1
    while fixed > _fixed(year, month, _month_days(month, year)):
        month += 1
    hday = fixed - _fixed(year, month, 1) + 1
    names = {1: "ניסן", 2: "אייר", 3: "סיוון", 4: "תמוז", 5: "אב", 6: "אלול", 7: "תשרי",
             8: "חשוון", 9: "כסלו", 10: "טבת", 11: "שבט", 12: "אדר", 13: "אדר ב׳"}
    name = "אדר א׳" if month == 12 and _leap(year) else names[month]
    return f"{_gematria(hday)} ב{name} {_gematria(year % 1000)}"


# ---------- הצבעים ----------
# הצבעים של העסק נכנסים ב־display.colors. מהם נגזרים כל הגוונים, על רקע כהה (ברירת המחדל) או בהיר,
# כך שכל טקסט עובר יחס ניגודיות של 4.5:1 לפחות, ורוב הטקסט 7:1.

DEFAULT_COLORS = {"brand": "#23395b", "accent": "#d4a24c"}


def _rgb(h):
    h = h.strip().lstrip("#")
    if len(h) == 3:
        h = "".join(c * 2 for c in h)
    return tuple(int(h[i:i + 2], 16) / 255 for i in (0, 2, 4))


def _hex(rgb):
    return "#%02x%02x%02x" % tuple(round(max(0.0, min(1.0, c)) * 255) for c in rgb)


def _lum(h):
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in _rgb(h)]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def contrast(a, b):
    la, lb = _lum(a), _lum(b)
    return (max(la, lb) + 0.05) / (min(la, lb) + 0.05)


def _parts(h):
    return colorsys.rgb_to_hls(*_rgb(h))


def _hls(h, l=None, s=None):
    hue, light, sat = _parts(h)
    return _hex(colorsys.hls_to_rgb(hue, light if l is None else l, sat if s is None else s))


def readable(color, bg, target=4.5):
    """אותו גוון, כהה או בהיר יותר, עד שהוא קריא על הרקע."""
    _h, l, s = _parts(color)
    darker = _lum(bg) > 0.18
    for _ in range(60):
        c = _hls(color, l=l, s=s)
        if contrast(c, bg) >= target:
            return c
        l = max(0.0, l - 0.02) if darker else min(1.0, l + 0.02)
    return "#000000" if darker else "#ffffff"


def ink_on(fill):
    return "#ffffff" if contrast("#ffffff", fill) >= contrast("#14161a", fill) else "#14161a"


def theme(display):
    colors = display.get("colors") if isinstance(display.get("colors"), dict) else {}
    picked = dict(DEFAULT_COLORS)
    for key in ("brand", "accent"):
        value = str(colors.get(key, "")).strip().lstrip("#")
        if re.fullmatch(r"[0-9a-fA-F]{6}|[0-9a-fA-F]{3}", value):
            picked[key] = "#" + value
    brand, accent = picked["brand"], picked["accent"]
    mode = "light" if str(display.get("theme", "")).strip() in ("בהיר", "light") else "dark"
    _h, bl, bs = _parts(brand)
    # צבע אפור, שחור או לבן: לא מוסיפים לו רוויה, אחרת הוא נצבע בוורוד (הגוון של אפור הוא 0, אדום)
    grey = bs < 0.08
    lift = (lambda s: bs) if grey else (lambda s: max(bs, s))
    head = brand
    if contrast("#ffffff", head) < 7 and bl > 0.6:  # צבע בהיר מאוד, למשל לבן: הפס העליון בגוון כהה שלו
        head = _hls(brand, l=0.30)
    while contrast("#ffffff", head) < 7 and _parts(head)[1] > 0.05:
        head = _hls(head, l=_parts(head)[1] - 0.02)
    if mode == "dark":
        bg = _hls(brand, l=0.075, s=min(bs, 0.38))
        surface = _hls(brand, l=0.125, s=min(bs, 0.30))
        v = {
            "bg": bg, "surface": surface, "surface-2": _hls(brand, l=0.10, s=min(bs, 0.34)),
            "line": _hls(brand, l=0.25, s=min(bs, 0.22)), "edge": _hls(brand, l=0.36, s=min(bs, 0.22)),
            "ink": "#f7f5f2", "soft": readable(_hls(brand, l=0.80, s=0.10), surface, 7),
            "brand-text": readable(_hls(brand, l=max(bl, 0.70), s=lift(0.45)), surface, 7),
            "brand-tint": _hls(brand, l=0.20, s=min(lift(0.35), 0.55)),
            "accent-text": readable(accent, surface, 7), "accent-fill": readable(accent, bg, 7),
            "shadow": "0 1px 2px rgba(0,0,0,.35), 0 12px 30px -18px rgba(0,0,0,.7)",
        }
    else:
        surface = "#ffffff"
        v = {
            "bg": _hls(brand, l=0.95, s=min(bs, 0.32)), "surface": surface,
            "surface-2": _hls(brand, l=0.915, s=min(bs, 0.30)),
            "line": _hls(brand, l=0.83, s=min(bs, 0.22)), "edge": _hls(brand, l=0.66, s=min(bs, 0.20)),
            "ink": "#111317", "soft": readable(_hls(brand, l=0.32, s=0.14), surface, 7),
            "brand-text": readable(brand, surface, 7),
            "brand-tint": _hls(brand, l=0.93, s=min(lift(0.35), 0.6)),
            "accent-text": readable(accent, surface, 4.5), "accent-fill": accent,
            "shadow": "0 1px 2px rgba(20,24,30,.06), 0 10px 26px -16px rgba(20,24,30,.28)",
        }
    v["head-bg"] = head
    v["head-ink"] = "#ffffff"
    v["head-soft"] = readable(_hls(brand, l=0.86, s=0.25), head, 7)
    v["brand-fill"] = head
    v["brand-fill-ink"] = ink_on(head)
    v["accent-ink"] = ink_on(v["accent-fill"])
    return {"mode": mode, "brand": brand, "accent": accent, "vars": v}


# ---------- עזרים ----------

def safe_html(text):
    """טקסט רגיל לדף: בורחים מתווים מיוחדים, ועוטפים מספרים ולטינית ב־bdi."""
    return מפה.bdi_html(לוח.esc(str(text or "")))


def md_html(text):
    """שורה של מארקדאון (מודגש, קו מחיקה) לדף."""
    return מפה.bdi_html(לוח.inline(str(text or "")))


def greg(day):
    return f"{day.day} ב{MONTHS[day.month - 1]} {day.year}"


def day_name(day, today):
    if day == today:
        return "היום"
    if day == today + dt.timedelta(days=1):
        return "מחר"
    if day == today - dt.timedelta(days=1):
        return "אתמול"
    return WEEKDAYS[day.weekday()]


def parse_iso(value):
    try:
        return dt.datetime.fromisoformat(str(value)).date()
    except ValueError:
        return None


def parse_stamp(value):
    try:
        return dt.datetime.fromisoformat(str(value))
    except (TypeError, ValueError):
        return None


def stamp_text(when, now):
    if when.date() == now.date():
        return f"היום, {when:%H:%M}"
    return f"{when.day}.{when.month}.{when.year}, {when:%H:%M}"


def future_dates(text, today):
    """תאריכים מלאים, עם שנה, מהיום והלאה. "1.2" בלי שנה הוא כמעט תמיד מספר של כלל או של שאלה."""
    found = []
    for m in לוח.DATE_RE.finditer(text or ""):
        d, mo, y = int(m.group(1)), int(m.group(2)), m.group(3)
        if not y or not (1 <= d <= 31 and 1 <= mo <= 12):
            continue
        try:
            date = dt.date(int(y) + (2000 if len(y) == 2 else 0), mo, d)
        except ValueError:
            continue
        if date >= today:
            found.append(date)
    return found


def load_display_settings():
    """ההגדרות של התצוגה נשמרות ב"תצוגה/הגדרות.json", שלא עולה לגיט: לכל מי שעובדת עם המוח, במחשב שלה,
    צורה, צבעים ותוויות משלה, שהיא עצמה אישרה. מוח ישן שבו הן ב"_כלים/הגדרות.json" (בשדה display) עדיין נקרא."""
    for path, key in ((DISPLAY_SETTINGS, None), (os.path.join(HERE, "הגדרות.json"), "display")):
        try:
            with open(path, encoding="utf-8-sig") as f:
                data = json.load(f)
        except (OSError, ValueError):
            continue
        display = data.get(key) if key and isinstance(data, dict) else data
        if isinstance(display, dict) and display:
            return display
    return {}


def read_json(path, label):
    if not os.path.exists(path):
        return None
    try:
        with open(path, encoding="utf-8-sig") as f:
            data = json.load(f)
        return data if isinstance(data, dict) else None
    except ValueError as e:
        print(f'אי אפשר לקרוא את "{label}": {e}. הדף נבנה בלעדיו.')
        return None


# ---------- הצורות ----------

def looks():
    """כל הצורות שיש במוח: קודם אלה שבאות עם הסקיל, ואחריהן אלה שנבנו לפי בקשה."""
    if not os.path.isdir(LOOKS_DIR):
        return []
    files = {n[:-5] for n in os.listdir(LOOKS_DIR) if n.endswith(".html")}
    out = [(name, label) for name, label in BUILT_IN if name in files]
    for name in sorted(files - {n for n, _ in BUILT_IN}):
        out.append((name, name))
    return out


# ---------- הנתונים ----------

def spell_two(title):
    """שאלה "… X או Y?" שכתוב בה רק (א/ב): שתי האפשרויות נגזרות מהשאלה עצמה.
    רק כשיש בה "או" אחד מחוץ למירכאות, ושתי האפשרויות קצרות. אחרת אין כפתורים, ועונים במילים.
    "״" שבתוך מילה (מע״מ, לו״ז) הוא לא מירכאות."""
    t = title.strip().rstrip("?").strip()
    quoted = [(m.start(), m.end()) for m in re.finditer(r'"[^"]*"|“[^”]*”', t)]

    def outside(i):
        return not any(a <= i < b for a, b in quoted)

    ors = [m for m in re.finditer(r"\sאו\s", t) if outside(m.start())]
    if len(ors) != 1:
        return []
    left, right = t[:ors[0].start()].rstrip().rstrip(","), t[ors[0].end():].strip()
    commas = [i for i, ch in enumerate(left) if ch == "," and outside(i)]
    a = left[commas[-1] + 1:].strip() if commas else left.strip()
    b = right
    if not a or not b or len(a.split()) > 7 or len(b.split()) > 7:
        return []
    return ["א. " + a, "ב. " + b]


def build_data(look, now):
    today = now.date()
    s, problems = לוח.load_settings()
    display = load_display_settings()
    d = s["decider"]

    rules = [b for b in לוח.read_blocks(לוח.RULES) if not b["cancelled"]]
    open_q, _ = לוח.split_questions(לוח.read_blocks(לוח.QUESTIONS))
    works = לוח.read_works(today)
    journal = לוח.read_journal(today)
    for r in rules:
        dates = לוח.source_dates(" ".join(r["lines"]), today)
        r["date"] = max(dates) if dates else None
    recent = sorted([r for r in rules if r["date"]], key=lambda r: (r["date"], r["id"]), reverse=True)[:6]

    open_ids = {q["id"] for q in open_q}
    starred_ids = {q["id"] for q in open_q if q["star"]}
    groups = לוח.status_groups(s)

    work_items = []
    for w in works:
        if w["status"] in groups[0][1]:
            stage = "sent"
        elif w["status"] in groups[2][1]:
            stage = "done"
        else:
            stage = "doing"
        refs = set(re.findall(r"(?<![\d.])(\d{1,2}\.\d{1,2})(?![\d.])", w["next"]))
        # העבודה מחכה למקור רק כשהצעד הבא הוא שלה. שאלה פתוחה בדרך לא הופכת אותה לשלה
        waits = w["next"].startswith(d + " ")
        due, from_title = None, False
        for text in (w["next"], w["title"]):
            dates = future_dates(text, today)
            if dates:
                due, from_title = min(dates), text is w["title"]
                break
        due_text = ""
        if due and not from_title:  # תאריך שכבר כתוב בשם העבודה לא נכתב שוב
            due_text = (f"{day_name(due, today)}, {due.day}.{due.month}" if (due - today).days < 7
                        else f"{due.day}.{due.month}.{due.year}")
            if re.search(r"עד\s*%d\.%d" % (due.day, due.month), w["next"] + " " + w["title"]):
                due_text = "עד " + due_text
        work_items.append({
            "title": w["title"], "title_html": md_html(w["title"]),
            "status": w["status"], "stage": stage, "product": w["product"],
            "next_html": md_html(w["next"]),
            "waits_for_decider": stage == "doing" and waits and not s["same"],
            "questions": sorted(refs & open_ids, key=lambda x: [int(p) for p in x.split(".")]),
            "blocked_by": sorted(refs & starred_ids, key=lambda x: [int(p) for p in x.split(".")]),
            "updated": w["updated"].isoformat() if w["updated"] else None,
            "due": due.isoformat() if due else None,
            "due_text": due_text,
        })

    questions = []
    for q in open_q:
        text = " ".join(q["lines"])
        meanwhile = re.search(r"\*\*בינתיים:\*\*\s*(.+)$", text)
        meanwhile = re.sub(r"\s*\[[^\]]*\]", "", meanwhile.group(1)).strip() if meanwhile else ""
        # השאלות סגורות: (כן/לא) או (א/ב). מזה באים הכפתורים לתשובה בתצוגה
        body = re.sub(r"^- (?:~~)?\*\*(?:★\s*)?\d+\.\d+\s*★?\s*.*?\*\*", "", q["first"]).strip()
        body = re.sub(r"\*\*בינתיים:\*\*.*$", "", body)
        body = re.sub(r"\s*\[[^\]]*\]", "", body)
        # "(כן/לא)", "(א/ב)", או "(א. "בשמחה, לאה" / ב. "בשמחה, תמר")": כל אפשרות היא כפתור
        options = []
        spelled = re.search(r"\(\s*([א-ו]\.\s*[^()]+?(?:\s/\s[א-ו]\.\s*[^()]+?)+)\s*\)", text)
        short = re.search(r"\((כן/לא|[א-ו](?:/[א-ו])+)\)", text)
        if spelled:
            options = [re.sub(r"\s+", " ", o).strip() for o in re.split(r"\s/\s(?=[א-ו]\.)", spelled.group(1))]
            body = body.replace(spelled.group(0), "")
        elif short:
            options = short.group(1).split("/")
            if short.group(1) != "כן/לא":
                # "(א/ב)" בלי האפשרויות: כפתור "א" לא אומר כלום. גוזרים אותן מהשאלה, ואם אי אפשר, עונים במילים
                options = spell_two(re.sub(r"\*\*|~~", "", לוח.title_of(q))) if len(options) == 2 else []
            body = body.replace(short.group(0), "")
        body = body.strip()
        questions.append({
            "id": q["id"], "star": q["star"], "chapter": לוח.chapter_name(q["chapter"]),
            "title": re.sub(r"\*\*|~~", "", לוח.title_of(q)),
            "title_html": md_html(לוח.title_of(q)),
            "body_html": md_html(re.sub(r"\s+([.,])", r"\1", body)),
            "options": options,
            "meanwhile_html": md_html(re.sub(r"\s+([.,])", r"\1", meanwhile)),
        })

    upcoming = sorted(({"date": w["due"], "text_html": w["title_html"], "kind": "work"}
                       for w in work_items if w["due"] and w["stage"] != "done"), key=lambda x: x["date"])

    # מפת המוח: אותם כרטיסים ואותם קשרים כמו בלוח
    _html, payload, _lonely = מפה.build_map(s, לוח.RULES, לוח.QUESTIONS, לוח.JOURNAL)
    mp = json.loads(payload) if payload and payload != "{}" else {"labels": [], "cards": {}}
    titles = {gid: t for gid, t, _sub, _lbl in מפה.groups_for(s)}
    map_data = {"groups": [[gid, label, titles.get(gid, label)] for gid, label in mp.get("labels", [])],
                "cards": mp.get("cards", {})}

    mail = build_mail(now, display) if display.get("mail") else None
    calendar = build_calendar(now, display) if display.get("calendar") else None

    n_rules, n_works = len([r for r in rules]), len(works)
    n_wait = len([q for q in open_q if q["star"]])
    summary = f'במוח יש {לוח.count(n_rules, "כלל אחד", "כללים")} ו{"־" if n_works > 1 else ""}' \
              f'{לוח.count(n_works, "עבודה אחת", "עבודות")}.'
    if open_q:
        summary += (f' {לוח.count(len(open_q), "שאלה אחת מחכה", "שאלות מחכות")} '
                    + ("לך" if s["same"] else s["to_decider"]) + "."
                    + (f" {לוח.count(n_wait, 'אחת מהן עוצרת', 'מהן עוצרות')} עבודה." if n_wait else ""))

    all_looks = looks()
    return {
        "brain": {"title": s["brain_title"], "decider": d, "operator": s["operator"],
                  "same": s["same"], "kinds": s["kinds"], "sent_status": s["sent_status"]},
        "built": {"iso": now.isoformat(timespec="minutes"), "text": stamp_text(now, now),
                  "full": f"{now.day}.{now.month}.{now.year}, {now:%H:%M}"},
        "today": {"iso": today.isoformat(), "weekday": WEEKDAYS[today.weekday()],
                  "greg": greg(today), "hebrew": hebrew_date(today)},
        "looks": [{"name": n, "label": lbl, "file": n + ".html", "current": n == look} for n, lbl in all_looks],
        "summary_html": safe_html(summary),
        "settings_problems": problems,
        "works": work_items,
        "questions": questions,
        "recent": [{"id": r["id"], "title_html": md_html(לוח.title_of(r)),
                    "date": r["date"].isoformat()} for r in recent],
        "journal": [{"date": e[0].isoformat() if e[0] else None, "title_html": md_html(e[1])} for e in journal],
        "upcoming": upcoming,
        "week": week_skeleton(today),
        "map": map_data,
        "mail": mail,
        "calendar": calendar,
        "connected": {"mail": bool(display.get("mail")), "calendar": bool(display.get("calendar"))},
        "theme": theme(display),
    }


def week_skeleton(today):
    """שבעה ימים מהיום, עם התאריך העברי. היומן, כשהוא מחובר, מוסיף להם אירועים."""
    out = []
    for i in range(7):
        date = today + dt.timedelta(days=i)
        out.append({"date": date.isoformat(), "name": day_name(date, today), "weekday": WEEKDAYS[date.weekday()],
                    "day": date.day, "month": date.month, "hebrew": hebrew_date(date).rsplit(" ", 1)[0], "events": []})
    return out


def build_mail(now, display):
    raw = read_json(MAIL_FILE, "תצוגה/מיילים.json")
    if raw is None:
        return {"missing": True}
    when = parse_stamp(raw.get("updated")) or now
    labels, total, reply = [], 0, 0
    names = [str(n) for n in display.get("labels", []) if str(n).strip()]
    by_name = {}
    for lab in raw.get("labels", []):
        if isinstance(lab, dict) and lab.get("name"):
            by_name.setdefault(str(lab["name"]), []).extend(i for i in lab.get("items", []) if isinstance(i, dict))
    order = names + [n for n in by_name if n not in names]
    for name in order:
        items = []
        for it in by_name.get(name, []):
            date = parse_iso(it.get("date"))
            items.append({
                "from_html": safe_html(it.get("from", "")),
                "subject_html": safe_html(it.get("subject", "")),
                "summary_html": safe_html(it.get("summary", "")),
                "needs_reply": bool(it.get("needs_reply")),
                "date": date.isoformat() if date else None,
                "date_text": (day_name(date, now.date()) if date and (now.date() - date).days < 2
                              else (f"{date.day}.{date.month}" if date else "")),
                "link": it.get("link") if str(it.get("link", "")).startswith("https://mail.google.com/") else "",
                "work": str(it.get("work", "")),
            })
        items.sort(key=lambda i: (not i["needs_reply"], -(dt.date.fromisoformat(i["date"]).toordinal()
                                                          if i["date"] else 0)))
        n_reply = sum(1 for i in items if i["needs_reply"])
        total += len(items)
        reply += n_reply
        short = name.split("/")[-1]
        labels.append({"name": name, "short": short, "short_html": safe_html(short),
                       "items": items, "count": len(items), "reply": n_reply})
    other = int(raw.get("other", 0) or 0)
    return {"missing": False, "updated_text": stamp_text(when, now), "updated_iso": when.isoformat(timespec="minutes"),
            "stale": (now - when).total_seconds() > STALE_HOURS * 3600,
            "days": int(raw.get("days", display.get("mail_days", 7)) or 7),
            "labels": labels, "total": total, "reply": reply, "other": other}


def build_calendar(now, display):
    raw = read_json(CAL_FILE, "תצוגה/יומן.json")
    if raw is None:
        return {"missing": True}
    when = parse_stamp(raw.get("updated")) or now
    today = now.date()
    days = {}
    for ev in raw.get("events", []):
        if not isinstance(ev, dict):
            continue
        date = parse_iso(ev.get("date"))
        if not date or date < today or (date - today).days > 6:
            continue
        days.setdefault(date, []).append({
            "title_html": safe_html(ev.get("title", "")),
            "start": str(ev.get("start", "") or ""), "end": str(ev.get("end", "") or ""),
            "all_day": bool(ev.get("all_day")) or not ev.get("start"),
            "work": str(ev.get("work", "")),
        })
    week = week_skeleton(today)
    for day in week:
        day["events"] = sorted(days.get(dt.date.fromisoformat(day["date"]), []),
                               key=lambda e: (not e["all_day"], e["start"]))
    return {"missing": False, "updated_text": stamp_text(when, now), "updated_iso": when.isoformat(timespec="minutes"),
            "stale": (now - when).total_seconds() > STALE_HOURS * 3600, "week": week}


# ---------- הכתיבה ----------

def ignored():
    """True כשהתיקייה "תצוגה/" לא עולה לגיט."""
    if os.path.isdir(os.path.join(BRAIN, ".git")):
        try:
            r = subprocess.run(["git", "-c", "core.quotepath=off", "check-ignore", "-q", "--no-index", "--",
                                "תצוגה/x.html"], cwd=BRAIN, capture_output=True)
            if r.returncode in (0, 1):
                return r.returncode == 0
        except OSError:
            pass  # אין גיט במחשב: בודקים את ה־.gitignore עצמו
    if not os.path.exists(GITIGNORE):
        return False
    with open(GITIGNORE, encoding="utf-8-sig") as f:
        lines = [l.strip() for l in f if l.strip() and not l.startswith("#")]
    return any(re.sub(r"(/\*\*?|/)$", "", l.lstrip("/")) == "תצוגה" for l in lines)


def render(template_path, data):
    with open(template_path, encoding="utf-8-sig") as f:
        page = f.read()
    name = os.path.basename(template_path)
    if PLACEHOLDER not in page:
        raise ValueError(f'בתבנית "{name}" חסר המקום לנתונים ({PLACEHOLDER}).')
    # בדיקת מבנה: תגית style או script שלא נסגרה משאירה דף ריק, בלי שום הודעת שגיאה בדפדפן
    low = page.lower()
    for tag in ("style", "script"):
        opened, closed = len(re.findall(r"<%s[\s>]" % tag, low)), low.count("</%s>" % tag)
        if opened != closed:
            raise ValueError(f'בתבנית "{name}" יש {opened} תגיות <{tag}> ו־{closed} תגיות </{tag}>. '
                             f'צריך לסגור כל <{tag}>, אחרת הדף יוצא ריק.')
    head_end, body = low.find("</head>"), low.find("<body")
    if body < 0 or (head_end >= 0 and body < head_end):
        raise ValueError(f'בתבנית "{name}" חסר <body> אחרי </head>.')
    payload = json.dumps(data, ensure_ascii=False).replace("</", "<\\/").replace("<!--", "<\\!--")
    page = page.replace(PLACEHOLDER, payload, 1)
    return page.replace(TITLE_MARK, לוח.esc(data["brain"]["title"]))


def open_file(path):
    if sys.platform.startswith("win"):
        os.startfile(path)  # noqa: S606 (ווינדוס בלבד)
    elif sys.platform == "darwin":
        subprocess.run(["open", path], check=False)
    else:
        subprocess.run(["xdg-open", path], check=False)


def build_pages(chosen=None):
    """בונה את כל הצורות ל"תצוגה/". מחזיר (הצורה שנבחרה, הנתונים, שגיאות), או מעלה ValueError עם הסבר."""
    all_looks = looks()
    if not all_looks:
        raise ValueError('אין תבניות ב"_כלים/תצוגות/". צריך להעתיק אותן מהסקיל.')
    if not ignored():
        raise ValueError('התצוגה לא נבנתה: ה־.gitignore לא משאיר מחוץ לגיט את "תצוגה/". '
                         'צריך להוסיף לו את השורה "תצוגה/", כי בתצוגה יש שמות מהמייל.')
    display = load_display_settings()
    names = [n for n, _ in all_looks]
    chosen = chosen or display.get("look") or DEFAULT_LOOK
    if chosen not in names:
        raise ValueError(f'אין צורה בשם "{chosen}". יש: {", ".join(names)}.')
    now = dt.datetime.now().replace(second=0, microsecond=0)
    os.makedirs(OUT_DIR, exist_ok=True)
    data = build_data(chosen, now)
    failed = []
    for name in names:
        for lk in data["looks"]:
            lk["current"] = lk["name"] == name
        try:
            page = render(os.path.join(LOOKS_DIR, name + ".html"), data)
        except ValueError as e:
            failed.append(str(e))
            continue
        with open(os.path.join(OUT_DIR, name + ".html"), "w", encoding="utf-8") as f:
            f.write(page)
    return chosen, data, failed


def rebuild_quietly():
    """לבדיקה של המוח: כשיש תצוגה, בונים אותה מחדש בלי לפתוח, כדי ש"רענון" בדף יראה את המצב האחרון.
    המייל והיומן נשארים כמו שנקראו בפעם האחרונה. מחזיר משפט, או מחרוזת ריקה כשאין תצוגה."""
    if not load_display_settings() or not looks():
        return ""
    try:
        _chosen, _data, failed = build_pages()
    except ValueError as e:
        return f"התצוגה לא נבנתה מחדש: {e}"
    return "גם התצוגה נבנתה מחדש." if not failed else "התצוגה נבנתה מחדש, חוץ מ: " + " ".join(failed)


# ---------- התקנה במוח שנבנה לפני התצוגה (--install) ----------
# מוסיף בדיוק את השורות האלה, פעם אחת. אותו נוסח נמצא בתבניות של הסקיל (סקיל-המוח, CLAUDE, קראי_אותי, gitignore).

SKILL_MAP_ROWS = [
    "| התצוגה: היום שלי, משימות, רשת, ומה שנבנה לפי בקשה. נבנית בכל בקשה, ולא עולה לגיטהאב | `תצוגה/` |",
    "| איך בונים את התצוגה, ומה מותר במייל וביומן | `_כלים/הוראות_התצוגה.md` |",
]
SKILL_REQUEST_ROWS = [
    '| "עדכונים מהתצוגה של…" (בקשה שהועתקה מהתצוגה) | `_כלים/הוראות_התצוגה.md`, "עדכונים מהתצוגה" | '
    'שורה אחרי שורה: תשובות לשאלות, ועבודות שעברו מצב. בסוף בונים את התצוגה מחדש |',
    '| "תראה לי את המוח", "מה הלו״ז שלי", "מה חדש במייל", "תחבר את המייל לתצוגה" | `_כלים/הוראות_התצוגה.md` | '
    '**זו התצוגה, ולא הלוח.** לפי הקובץ: קוראים את המייל והיומן כשהם מחוברים, בונים ופותחים את התצוגה. '
    '**בשיחה רק מספרים,** בלי שמות ובלי תוכן של מיילים |',
]
SKILL_DESCRIPTION = ' הפעל גם כשאומרים "תראה לי את המוח", "מה הלו״ז שלי", "מה מחכה לי היום", "מה חדש במייל", "עדכונים מהתצוגה".'
SKILL_IRON = ("   - **במייל רק קוראים, ומוסיפים תווית מהרשימה שהיא אישרה.** ביומן רק קוראים. "
              "הרשימה המלאה של מה מותר נמצאת ב־`_כלים/הוראות_התצוגה.md`.")
CLAUDE_MAIL = " במייל רק קוראים, ומוסיפים תוויות שהיא אישרה."
README_LINE = '- **"תראה לי את המוח."** התצוגה, למטה.'
README_SECTION = """## התצוגה

כותבים **"תראה לי את המוח"**, ו־Claude פותח דף בדפדפן, בצבעי העסק. בפעם הראשונה הוא שואל איזו צורה:
- **היום שלי:** הלו״ז עם שעות, המיילים שמחכים לתשובה, ומה מחכה היום.
- **משימות:** מה לעשות, מה מחכה, מה נשלח ומה הסתיים.
- **רשת:** כל מה שיש במוח, והקווים שמראים מה קשור למה.
- **משהו אחר:** מתארים במילים, ו־Claude בונה.

אפשר לחבר לתצוגה גם את המייל והיומן. Claude רק קורא אותם, ומסמן את המיילים בתוויות שאישרת. הוא לא שולח, לא מוחק ולא מזיז.

**אפשר גם לענות למוח מהתצוגה:** לוחצים על תשובה לשאלה, כותבים הערה על עבודה, גוררים עבודה לעמודה אחרת, או כותבים למוח בשורה שבתחתית. בסוף לוחצים "העתקה ל־Claude", ומדביקים בשיחה. Claude מעדכן את המוח.

**רענון:** כש־Claude פותח את התצוגה, הכפתור "רענון" בדף קורא שוב את המייל והיומן, ובונה את הדף מחדש. זה לוקח בערך דקה. התוכנה הקטנה שעושה את זה נסגרת לבד אחרי שלוש שעות בלי שימוש.
"""
GITIGNORE_LINES = "# התצוגה, עם שמות ותקצירים מהמייל\nתצוגה/\n"


def _read_lines(path):
    """השורות של הקובץ, ואם הוא כתוב עם סוף שורה של ווינדוס (CRLF), כדי לכתוב אותו בחזרה באותה צורה."""
    with open(path, encoding="utf-8-sig", newline="") as f:
        text = f.read()
    return text.replace("\r\n", "\n").split("\n"), "\r\n" in text


def _write_lines(path, lines, crlf):
    out = "\n".join(lines)
    with open(path, "w", encoding="utf-8", newline="") as f:
        f.write(out.replace("\n", "\r\n") if crlf else out)


def _insert_after(lines, match, new_lines):
    """מכניס שורות אחרי השורה האחרונה שמתאימה. מחזיר True כשהוכנס."""
    idx = [i for i, l in enumerate(lines) if match(l)]
    if not idx:
        return False
    at = idx[-1] + 1
    lines[at:at] = new_lines
    return True


def install():
    """מוסיף את התצוגה למוח קיים, בלי לגעת בשום דבר אחר. אפשר להריץ שוב: מה שכבר יש לא נכנס פעמיים."""
    done, todo = [], []

    # הסקיל של המוח
    skills = [os.path.join(BRAIN, ".claude", "skills", d, "SKILL.md")
              for d in (os.listdir(os.path.join(BRAIN, ".claude", "skills")) if os.path.isdir(os.path.join(BRAIN, ".claude", "skills")) else [])]
    skills = [p for p in skills if os.path.exists(p)] or [p for p in [os.path.join(BRAIN, "הוראות_למוח.md")] if os.path.exists(p)]
    for path in skills[:1]:
        lines, crlf = _read_lines(path)
        changed = False
        # שורות כפולות שנשארו מהתקנה קודמת יוצאות
        for row in SKILL_MAP_ROWS + SKILL_REQUEST_ROWS:
            while lines.count(row) > 1:
                del lines[len(lines) - 1 - lines[::-1].index(row)]
                changed = True
        if not all(r in lines for r in SKILL_MAP_ROWS):
            rows = [r for r in SKILL_MAP_ROWS if r not in lines]
            if _insert_after(lines, lambda l: l.startswith("|") and "`לוח.html`" in l, rows):
                changed = True
            else:
                todo.append("במפה של הסקיל: " + " / ".join(rows))
        if not all(r in lines for r in SKILL_REQUEST_ROWS):
            rows = [r for r in SKILL_REQUEST_ROWS if r not in lines]
            if _insert_after(lines, lambda l: l.startswith("|") and "תפתח לי את הלוח" in l, rows):
                changed = True
            elif _insert_after(lines, lambda l: l.startswith("| \"") , rows):
                changed = True
            else:
                todo.append("בטבלת הבקשות של הסקיל: " + " / ".join(rows))
        for i, l in enumerate(lines):
            if l.startswith("description:") and "תראה לי את המוח" not in l:
                lines[i] = l.rstrip() + SKILL_DESCRIPTION
                changed = True
                break
        if SKILL_IRON not in lines:
            if _insert_after(lines, lambda l: "לא שולחים כלום" in l and l.lstrip()[:2] in ("5.", "4.", "6.", "1.", "2.", "3.", "7.", "8."), [SKILL_IRON]):
                changed = True
            else:
                todo.append("בכללי הברזל של הסקיל: " + SKILL_IRON.strip())
        if changed:
            _write_lines(path, lines, crlf)
            done.append("הסקיל של המוח")
    if not skills:
        todo.append("לא נמצא הסקיל של המוח (.claude/skills/<שם>/SKILL.md)")

    # CLAUDE.md
    path = os.path.join(BRAIN, "CLAUDE.md")
    if os.path.exists(path):
        lines, crlf = _read_lines(path)
        if not any(CLAUDE_MAIL.strip() in l for l in lines):
            for i, l in enumerate(lines):
                if "לא שולחים כלום" in l:
                    lines[i] = l.rstrip() + CLAUDE_MAIL
                    _write_lines(path, lines, crlf)
                    done.append("CLAUDE.md")
                    break
            else:
                todo.append("ב־CLAUDE.md:" + CLAUDE_MAIL)

    # קראי_אותי.md
    path = os.path.join(BRAIN, "קראי_אותי.md")
    if os.path.exists(path):
        lines, crlf = _read_lines(path)
        changed = False
        if README_LINE not in lines and _insert_after(lines, lambda l: "תפתח לי את הלוח" in l and l.startswith("-"), [README_LINE]):
            changed = True
        if "## התצוגה" not in lines:
            heads = [i for i, l in enumerate(lines) if l.startswith("## ")]
            board = [i for i in heads if lines[i].startswith("## הלוח")]
            after = [i for i in heads if board and i > board[0]]
            at = after[0] if after else len(lines)
            lines[at:at] = README_SECTION.split("\n")
            changed = True
        if changed:
            _write_lines(path, lines, crlf)
            done.append("קראי_אותי.md")

    # .gitignore
    if not ignored():
        with open(GITIGNORE, "a", encoding="utf-8", newline="\n") as f:
            f.write(("" if not os.path.exists(GITIGNORE) or open(GITIGNORE, encoding="utf-8").read().endswith("\n") else "\n")
                    + GITIGNORE_LINES)
        done.append(".gitignore")

    print("נוסף ל: " + ", ".join(done) + "." if done else "הכול כבר היה במקום. לא השתנה כלום.")
    for t in todo:
        print("צריך להוסיף ביד: " + t)
    return 1 if todo else 0


def main():
    ap = argparse.ArgumentParser(description="התצוגה של המוח")
    ap.add_argument("--look", help="איזו צורה לפתוח הפעם")
    ap.add_argument("--open", action="store_true", help="לפתוח את הדף בדפדפן")
    ap.add_argument("--looks", action="store_true", help="רשימת הצורות")
    ap.add_argument("--install", action="store_true", help="להוסיף את התצוגה למוח שנבנה לפניה")
    ap.add_argument("--serve", action="store_true", help="לפתוח דרך התוכנה הקטנה, כדי ש'רענון' יקרא גם מייל")
    ap.add_argument("--serve-run", action="store_true", help=argparse.SUPPRESS)
    ap.add_argument("--stop", action="store_true", help="לסגור את התוכנה הקטנה")
    args = ap.parse_args()
    if args.install:
        return install()
    if args.serve_run:
        import רענון
        return רענון.serve()
    if args.stop:
        import רענון
        print("התוכנה של הרענון נסגרה." if רענון.stop() else "התוכנה של הרענון לא רצה.")
        return 0

    if args.looks:
        for name, label in looks():
            print(f"{name}  ({label})" if label != name else name)
        return 0
    try:
        chosen, data, failed = build_pages(args.look)
    except ValueError as e:
        print(e)
        return 1
    display = load_display_settings()
    names = [n for n, _ in looks()]
    for msg in failed:
        print(msg)
    target = os.path.join(OUT_DIR, chosen + ".html")
    built = len(names) - len(failed)
    parts = [f'התצוגה נבנתה: {לוח.count(built, "צורה אחת", "צורות")} ב"תצוגה/". נפתחת: {chosen}.']
    mail = data["mail"]
    if display.get("mail"):
        if mail.get("missing"):
            parts.append('אין עדיין "תצוגה/מיילים.json", ולכן המייל לא מוצג.')
        else:
            parts.append(f'במייל: {mail["total"]} מהימים האחרונים, {mail["reply"]} מחכים לתשובה.')
    cal = data["calendar"]
    if display.get("calendar") and cal.get("missing"):
        parts.append('אין עדיין "תצוגה/יומן.json", ולכן היומן לא מוצג.')
    if args.serve:
        import רענון
        info = רענון.start_detached()
        if info:
            url = f"http://127.0.0.1:{info['port']}/{chosen}.html"
            parts.append(f"התוכנה של הרענון פועלת: {url} . היא נסגרת לבד אחרי שלוש שעות בלי שימוש.")
            target = url
        else:
            parts.append("התוכנה של הרענון לא עלתה, ולכן הדף נפתח כקובץ. \"רענון\" בדף יראה רק את מה שנבנה אחרון.")
    print(" ".join(parts))
    if args.open and (target.startswith("http") or os.path.exists(target)):
        if os.environ.get("SECOND_BRAIN_NO_OPEN") != "1":  # בהרצות הבדיקה של הקורס לא פותחים דפדפן, בשקט
            if target.startswith("http"):
                import webbrowser
                webbrowser.open(target)
            else:
                open_file(target)
    return 1 if failed else 0


if __name__ == "__main__":
    sys.exit(main())
