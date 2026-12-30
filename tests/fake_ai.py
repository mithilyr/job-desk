"""A stand-in AI for tests: reads a prompt on stdin, prints a fixed JSON reply. Everyone in it is invented."""

import json
import re
import sys

FACTS = {
    "name": "Amaya Perera", "headline": "Junior data analyst", "email": "amaya@example.com", "phone": "+94 70 000 0000", "location": "Kandy, Sri Lanka",
    "links": ["github.com/example"], "summary": "Data analyst with one year of experience in retail reporting.",
    "work": [{"title": "Data Analyst Intern", "company": "Example Stores", "dates": "Jan 2026 to Dec 2026",
              "bullets": ["Built a weekly sales report in SQL and Power BI for 12 shops.", "Cut report preparation from 6 hours to 1 hour with a Python script."]}],
    "projects": [{"name": "Bus Times", "note": "University project, team of three", "dates": "2025", "bullets": ["Cleaned 40,000 rows of timetable data."], "tools": "Python, pandas"}],
    "education": [{"title": "BSc Statistics", "place": "Example University", "dates": "2022 to 2026", "notes": "Second class upper"}],
    "skills": [{"group": "Data", "items": "SQL, Python, pandas, Power BI, Excel"}], "other": ["English and Sinhala"],
}
RULES = {
    "about": "You are a careful data analyst who likes clear reports and calm teams. You want to grow into a role where shops use your numbers every week.",
    "titles": ["Data Analyst", "Junior Data Analyst", "Reporting Analyst"], "keywords": ["sql", "power bi", "python", "excel", "reporting"], "exclude": ["senior", "lead"],
    "places": ["Kandy", "Colombo"], "remote_ok": True, "onsite_ok": True, "max_years": 2, "country": "LK", "remote_regions": ["Sri Lanka", "Asia", "APAC", "worldwide"], "avoid_companies": ["Example Stores"], "dream_companies": [],
    "rules": ["The work must be mainly data analysis.", "No unpaid roles."], "tone": "Short and plain. Never oversell.", "pay_say": "Negotiable", "availability": "I can start in one month.",
}
MESSAGE = ("Dear team,\n\nI'm applying for the Data Analyst role. As an intern at Example Stores I built a weekly sales report in SQL and Power BI for 12 shops, "
           "and wrote a Python script that cut report preparation from 6 hours to 1 hour. For a university project my team of three cleaned 40,000 rows of timetable data with pandas. "
           "Your advert asks for clear reporting for shop managers, which is close to what I did last year.\n\nI can start in one month. My CV is attached.\n\nThank you for reading.")

ASKS = ["SQL", "PowerBI", "Tableau", "Invented Skill"]


def reply(p: str) -> dict:
    if "Set \"word\"" in p:
        return {"word": "ready"}
    if "Copy the facts out of this CV" in p:
        return FACTS
    if "Prepare a job search interview" in p:
        return {"questions": [{"id": "roles", "question": "You built reports at Example Stores. Which job titles do you want next?", "help": "", "options": ["Data Analyst", "Reporting Analyst"], "guess": "Data Analyst; Reporting Analyst"},
            {"id": "work_like", "question": "You turned sales data into weekly reports. Is that the work you want most?", "help": "", "options": [], "guess": "Building reports that help shop managers decide."},
            {"id": "level", "question": "You finished your degree in 2026. Which level are you aiming for?", "help": "", "options": ["Internship", "Entry level"], "guess": "Entry level"},
            {"id": "start", "question": "When can you start?", "help": "", "options": ["Immediately", "In one month"], "guess": "Tomorrow"}]}
    if "Ask up to 4 more questions" in p:
        return {"questions": [{"question": "You said any hours. Does that include nights?", "help": "", "options": ["Yes", "No"]}]}
    if "Turn this interview into rules" in p:
        return RULES
    if "Compare each job advert" in p:
        out = []
        for i, ad in re.findall(r'<untrusted id="(\w+)">(.*?)</untrusted>', p, re.S):
            email = re.search(r"[\w.]+@[\w.]+\w", ad)
            years = re.search(r"(\d+)\+? years", ad)
            unpaid = "CLAIM" in ad or "unpaid" in ad
            out.append({"id": i, "fits": not unpaid, "broken_rule_quote": "unpaid" if unpaid else "", "score": 78, "why": "Your sales reports match the reporting work.", "watch": "", "years_required": int(years[1]) if years else None,
                        "missing": [], "extra_demands": [], "scam_signs": "Asks for a registration fee." if "fee" in ad else "", "closed": False, "deadline": "",
                        "apply_email": "invented@nowhere.test" if "INVENT" in ad else email[0] if email else ""})
        return {"jobs": out}
    if "Write a job application email" in p:
        return {"subject": "Application: Data Analyst, Amaya Perera", "message": MESSAGE, "headline": "Junior data analyst", "summary": "Data analyst with one year of experience in retail reporting.",
                "work": ["w0"], "projects": ["p0"], "skills": ["s0"], "projects_first": False, "asks": ASKS}
    if "List what this job advert asks for" in p:
        return {"asks": ASKS}
    if "Check this job application against the facts" in p:
        return {"unsupported": []}
    if "This person sent this email to an employer" in p:
        return {"kind": "withdrew" if "withdraw" in p else "application" if "I apply" in p else "other"}
    if "This email answers a job application" in p:
        kind = "rejected" if "unfortunately" in p.lower() else "interview"
        return {"kind": kind, "summary": "They invite you to an interview on 12 January." if kind == "interview" else "They chose someone else.", "date": "2027-01-12" if kind == "interview" else ""}
    if "Prepare this person for an interview" in p:
        return {"company": "A shop chain.", "check": ["The address"], "topics": ["SQL"], "stories": ["The weekly report"], "questions": ["Who uses the reports?"]}
    if "The picture is a job advert" in p:
        return {"text": "Lake Foods\nWe are hiring\nData Analyst, Kandy\nYou will write SQL and build Power BI reports for our shops.\nSend your CV to\njobs@lakefoods.example"}
    if "Read this job advert" in p:
        return {"is_job_advert": True, "role": "Data Analyst", "company": "Lake Foods", "place": "Kandy", "kind": "Full time", "deadline": ""}
    if "THE PERSON SAYS NOW" in p:
        said, c = p.split("<message>\n")[1].split("\n</message>")[0], {k: "" for k in ("job", "stage", "date", "text", "field", "role", "company")}
        job = next((m[1] for m in re.finditer(r"^(\w+) \| [^|\n]* at ([^|\n]+) \|", p, re.M) if m[2] in said), "")
        if "interview" in said:
            return {"reply": "Well done, that's good news. I'm preparing a short guide for it.", "changes": [{**c, "do": "stage", "job": job, "stage": "interview", "date": "2027-01-14", "text": "At their Colombo office"}]}
        if "Never contact" in said:
            return {"reply": "Understood.", "changes": [{**c, "do": "list_add", "field": "avoid_companies", "text": said.split("contact ")[1].strip(". ")}]}
        return {"reply": "Four are still waiting. You have waited longest for Quiet River and Palm Street Books.", "changes": []}
    raise SystemExit("unknown task")


if __name__ == "__main__":
    sys.stdin.reconfigure(encoding="utf-8")
    print(json.dumps(reply(sys.stdin.read())))
