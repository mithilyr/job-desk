"""Read a finished CV the way an employer's system would: what a program can read, and which asked-for skills it says."""

import re
import unicodedata
from functools import lru_cache
from pathlib import Path

from . import cv, db, sources

HEADINGS = {
    "work": ("your work experience", r"experience|employment|work history|career history"),
    "education": ("your education", r"education|qualifications?|academic"),
    "skills": ("your skills", r"skills?|competenc(y|ies)|technologies|expertise"),
}


def _words(text) -> list[str]:
    found = re.findall(r"[^\W_]+[+#]*", unicodedata.normalize("NFKC", text).lower())
    return [w[:-1] if len(w) > 3 and w.endswith("s") and not w.endswith("ss") else w for w in found]


def says(skill, words) -> bool:
    """True when the skill stands in the text as whole words. "Power BI" and "PowerBI" count as the same."""
    target = "".join(_words(skill))
    if not target:
        return False
    for n in range(len(words)):
        run = ""
        for w in words[n:n + 8]:
            run += w
            if run == target:
                return True
            if not target.startswith(run):
                break
    return False


def keep_asked(j, asked) -> list[str]:
    """Only skills that really are in the advert, each once."""
    ad, out = _words(f"{j['role']}\n{j['ad']}"), {}
    for a in asked:
        a = " ".join(a.split()).strip(" .,;:-")
        if a and len(a) <= 60 and says(a, ad):
            out.setdefault("".join(_words(a)), a)
    return list(out.values())[:15]


@lru_cache(maxsize=32)
def _file(path, _changed) -> tuple[str, bool]:
    data = Path(path).read_bytes()
    try:
        return cv.read_file(path, data), _two_columns(data)
    except ValueError:
        return "", False


def _two_columns(data) -> bool:
    """True when many lines hold two separate pieces of text side by side. Dates at the right edge don't count."""
    from io import BytesIO

    from pypdf import PdfReader
    try:
        lines = [x for p in PdfReader(BytesIO(data)).pages[:3] for x in p.extract_text(extraction_mode="layout").splitlines() if x.strip()]
    except Exception:
        return False
    split = 0
    for x in lines:
        parts = [p for p in re.split(r"\s{3,}", x.strip()) if sum(c.isalpha() for c in p) >= 10 and not re.search(r"(19|20)\d\d", p)]
        split += len(parts) >= 2
    return split >= 5 and split * 5 >= len(lines)


def problems(text, columns, facts) -> list[str]:
    """What an employer's system would have trouble with, in plain words. Empty when it reads well."""
    if not text:
        return ["No text could be read from this file."]
    out, flat, words = [], " ".join(text.split()).lower(), _words(text)
    digits = re.sub(r"\D", "", text)
    if len(re.findall(r"[\ufffd\ue000-\uf8ff]|\(cid:\d+\)", text)) > 3:
        out.append("Some letters come out as unreadable symbols.")
    if columns:
        out.append("It looks like it has two columns. Some systems read straight across and mix them up.")
    if facts["name"].strip() and not says(facts["name"], words):
        out.append("Your name couldn't be read.")
    if not sources.EMAIL.search(flat):
        out.append("No email address could be read.")
    phone = re.sub(r"\D", "", facts["phone"])[-7:]
    if not (phone and phone in digits) and not any(len(re.sub(r"\D", "", m)) >= 9 for m in re.findall(r"\+?\d[\d ()-]{7,}", flat)):
        out.append("No phone number could be read.")
    short = [x.strip().lower() for x in text.splitlines() if 0 < len(x.split()) <= 5 and len(x.strip()) <= 45]
    lost = [name for key, (name, pattern) in HEADINGS.items() if facts[key] and not any(re.search(rf"\b({pattern})\b", x) for x in short)]
    if lost:
        out.append(f"No clear heading was found for {' or '.join(x for x in (', '.join(lost[:-1]), lost[-1]) if x)}.")
    if facts["work"] and not re.search(r"(19|20)\d\d", text):
        out.append("No years were found, so a system can't tell when you worked.")
    return out


def _look(text, columns, asked=()) -> dict:
    facts = db.get("facts")
    words, known = _words(text), _words(cv.facts_text(facts))
    absent = [a for a in asked if not says(a, words)]
    return {"problems": problems(text, columns, facts), "found": [a for a in asked if a not in absent],
            "unsaid": [a for a in absent if says(a, known)], "absent": [a for a in absent if not says(a, known)]}


def _look_at(path, asked=()) -> dict:
    path = Path(path)
    return _look(*_file(str(path), path.stat().st_mtime_ns), asked)


def own(asked=()) -> dict | None:
    """The person's own CV: the PDF they gave, or the text of their Word or text file."""
    pdf = db.data_dir() / "original_cv.pdf"
    if pdf.exists():
        return _look_at(pdf, asked)
    text = db.get("own_cv_text")
    return _look(text, False, asked) if text else None


def for_job(j) -> dict | None:
    path = Path(j["cv_file"]) if j["cv_file"] else None
    if not j["asks"] or not path or not path.is_file():
        return None
    sends_own = path == db.data_dir() / "original_cv.pdf"
    return {"asks": len(j["asks"]), "sends": "own" if sends_own else "made", "own": own(j["asks"]), "made": None if sends_own else _look_at(path, j["asks"])}


def everyday() -> dict:
    """For the profile page: their own CV, and the one Job Desk makes from their facts."""
    path = db.data_dir() / "cvs" / "check" / "CV.pdf"
    cv.build(db.get("facts"), {}, path)
    return {"own": own(), "made": _look_at(path)}
