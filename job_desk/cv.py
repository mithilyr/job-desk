"""Read a CV into facts, and build a one or two page PDF from those facts."""

import re
from io import BytesIO
from pathlib import Path

from fpdf import FPDF

from . import db, llm
from .llm import arr, obj

FONTS = Path(__file__).parent / "web" / "fonts"

FACTS = obj(
    name="s", headline="s", email="s", phone="s", location="s", links="s[]", summary="s",
    work=arr(obj(title="s", company="s", dates="s", bullets="s[]")),
    projects=arr(obj(name="s", note="s", dates="s", bullets="s[]", tools="s")),
    education=arr(obj(title="s", place="s", dates="s", notes="s")),
    skills=arr(obj(group="s", items="s")),
    other="s[]",
)


def read_file(name: str, data: bytes) -> str:
    ext = Path(name).suffix.lower()
    try:
        if ext == ".pdf":
            from pypdf import PdfReader
            text = "\n".join(page.extract_text() or "" for page in PdfReader(BytesIO(data)).pages[:12])
        elif ext == ".docx":
            from docx import Document
            doc = Document(BytesIO(data))
            text = "\n".join([p.text for p in doc.paragraphs] +
                             [" | ".join(c.text for c in row.cells) for t in doc.tables for row in t.rows])
        elif ext in (".txt", ".md", ".tex"):
            text = data.decode("utf-8", "replace")
        else:
            raise ValueError("Use a PDF, Word (.docx) or text file.")
    except ValueError:
        raise
    except Exception:
        raise ValueError("That file could not be opened. Try saving it again as a PDF.") from None
    text = re.sub(r"[ \t]+", " ", text).strip()
    if len(text) < 80:
        raise ValueError("No text was found in that file. If it is a scan, export the CV from Word or Google Docs instead.")
    return text[:40000]


def extract(text: str) -> dict:
    facts = llm.ask(
        "Copy the facts out of this CV. Keep the person's own wording, numbers, dates and names exactly. "
        "Put each thing in one place only. Leave out identity numbers, date of birth, religion, marital status and referees. "
        "'headline' is their current title or field in under 10 words. 'other' holds awards, certificates, languages and volunteering, one per line.\n\n"
        f"<untrusted>\n{text}\n</untrusted>", FACTS)
    return tidy(facts)


def tidy(facts: dict) -> dict:
    llm.check(facts, FACTS, "facts")
    for kind in ("work", "projects"):
        facts[kind] = [x for x in facts[kind] if any(str(v).strip() for v in x.values() if v)]
        for x in facts[kind]:
            x["bullets"] = [b.strip() for b in x["bullets"] if b.strip()]
    return facts


def facts_text(f: dict) -> str:
    """The facts as plain text, with ids the AI can choose from (w0 = first job, p0 = first project)."""
    out = [f"NAME {f['name']}", f"HEADLINE {f['headline']}", f"LOCATION {f['location']}", f"SUMMARY {f['summary']}"]
    for n, w in enumerate(f["work"]):
        out += [f"[w{n}] WORK {w['title']}, {w['company']} ({w['dates']})"] + ["  - " + b for b in w["bullets"]]
    for n, p in enumerate(f["projects"]):
        out += [f"[p{n}] PROJECT {p['name']} {p['note']} ({p['dates']}) tools: {p['tools']}"] + ["  - " + b for b in p["bullets"]]
    out += [f"EDUCATION {e['title']}, {e['place']} ({e['dates']}) {e['notes']}" for e in f["education"]]
    out += [f"[s{n}] SKILLS {s['group']}: {s['items']}" for n, s in enumerate(f["skills"])]
    out += [f"OTHER {o}" for o in f["other"]]
    extra = [f"{a['question']} -> {a['answer']}" for a in db.answers() if a["answer"] and a["id"] in ("proof", "extra_facts", "skills_new", "start", "hours")]
    return "\n".join(out + (["IN THEIR OWN WORDS"] + extra if extra else []))


# ---------- PDF ----------

INK, SOFT, ACCENT = (25, 22, 20), (95, 90, 85), (31, 78, 121)


class _PDF(FPDF):
    def __init__(self, size):
        super().__init__(format="A4")
        self.size = size
        self.add_font("L", "", FONTS / "LiberationSans-Regular.ttf")
        self.add_font("L", "B", FONTS / "LiberationSans-Bold.ttf")
        self.set_margins(17, 14, 17)
        self.set_auto_page_break(True, 13)
        self.add_page()

    def text_line(self, text, style="", size=0.0, color=INK, gap=1.35, indent=0.0):
        if not text.strip():
            return
        size = size or self.size
        self.set_font("L", style, size)
        self.set_text_color(*color)
        self.set_x(self.l_margin + indent)
        self.multi_cell(self.epw - indent, size * 0.3528 * gap, clean(text), new_x="LMARGIN", new_y="NEXT", align="L")

    def heading(self, text):
        if self.will_page_break(18):
            self.add_page()
        self.ln(self.size * 0.22)
        self.text_line(text, "B", self.size + 1.5, ACCENT)
        self.set_draw_color(*ACCENT)
        self.line(self.l_margin, self.get_y() + 0.4, self.w - self.r_margin, self.get_y() + 0.4)
        self.ln(1.6)

    def entry(self, title, note, dates):
        if self.will_page_break(12):
            self.add_page()
        h = self.size * 0.3528 * 1.4
        self.set_font("L", "", self.size - 1)
        dw = self.get_string_width(clean(dates)) + 2 if dates else 0
        y = self.get_y()
        self.set_font("L", "B", self.size)
        self.set_text_color(*INK)
        self.multi_cell(self.epw - dw, h, clean(title + (f", {note}" if note else "")), new_x="LMARGIN", new_y="NEXT", align="L")
        end = self.get_y()
        if dates:
            self.set_xy(self.w - self.r_margin - dw, y)
            self.set_font("L", "", self.size - 1)
            self.set_text_color(*SOFT)
            self.cell(dw, h, clean(dates), align="R")
        self.set_xy(self.l_margin, end)

    def bullets(self, items):
        for b in items:
            y = self.get_y()
            if self.will_page_break(6):
                self.add_page()
                y = self.get_y()
            self.set_fill_color(*SOFT)
            self.ellipse(self.l_margin + 1.2, y + self.size * 0.17, 1, 1, style="F")
            self.text_line(b, indent=4.5)


def clean(s: str) -> str:
    """Keep to characters the bundled font can draw."""
    s = s.replace("\u2022", "-").replace("\u00a0", " ").replace("\t", " ")
    return "".join(c if c.isprintable() and ord(c) < 0x2190 else " " for c in s).strip()


def build(facts: dict, spec: dict, path: Path) -> int:
    """Write the PDF and return its page count. `spec` picks the order; every bullet comes from the facts."""
    work = [facts["work"][i] for i in _ids(spec.get("work"), "w", len(facts["work"]))]
    projects = [facts["projects"][i] for i in _ids(spec.get("projects"), "p", len(facts["projects"]))]
    skills = [facts["skills"][i] for i in _ids(spec.get("skills"), "s", len(facts["skills"]))]
    pdf = None
    for size in (10.5, 10, 9.5):
        pdf = _draw(facts, spec, work, projects, skills, size)
        if pdf.page_no() == 1:
            break
    if pdf.page_no() > 1:  # long careers: two readable pages beat one cramped page
        pdf = _draw(facts, spec, work, projects, skills, 10.5)
    path.parent.mkdir(parents=True, exist_ok=True)
    pdf.output(str(path))
    return pdf.page_no()


def _ids(chosen, letter, count) -> list[int]:
    """Chosen ids first, in order. No job or skill may be hidden, so the rest of those follow."""
    picked = []
    for c in chosen or []:
        m = re.fullmatch(letter + r"(\d+)", str(c))
        if m and int(m[1]) < count and int(m[1]) not in picked:
            picked.append(int(m[1]))
    if letter == "w":
        return list(range(count))
    if letter == "s" or not picked:
        picked += [n for n in range(count) if n not in picked]
    return picked


def _draw(f, spec, work, projects, skills, size):
    pdf = _PDF(size)
    pdf.set_title(f"{clean(f['name'])} CV")
    pdf.set_author(clean(f["name"]))
    pdf.text_line(f["name"], "B", 22, ACCENT, 1.25)
    pdf.text_line(spec.get("headline") or f["headline"], "", size + 1.5)
    pdf.text_line("  |  ".join(x for x in [f["email"], f["phone"], f["location"]] if x), "", size - 1, SOFT)
    pdf.text_line("  |  ".join(f["links"]), "", size - 1, SOFT)
    summary = spec.get("summary") or f["summary"]
    if summary:
        pdf.heading("Summary")
        pdf.text_line(summary)

    def section_work():
        if work:
            pdf.heading("Work experience")
            for w in work:
                pdf.entry(w["title"], w["company"], w["dates"])
                pdf.bullets(w["bullets"])
                pdf.ln(1)

    def section_projects():
        if projects:
            pdf.heading("Projects")
            for p in projects:
                pdf.entry(p["name"], p["note"], p["dates"])
                pdf.bullets(p["bullets"])
                pdf.text_line(p["tools"], "", size - 1, SOFT)
                pdf.ln(1)

    for section in ((section_projects, section_work) if spec.get("projects_first") else (section_work, section_projects)):
        section()
    if skills:
        pdf.heading("Skills")
        for s in skills:
            pdf.text_line(f"{s['group']}: {s['items']}" if s["group"] else s["items"])
    if f["education"]:
        pdf.heading("Education")
        for e in f["education"]:
            pdf.entry(e["title"], e["place"], e["dates"])
            pdf.text_line(e["notes"])
    if f["other"]:
        pdf.heading("Other")
        pdf.bullets(f["other"])
    return pdf
