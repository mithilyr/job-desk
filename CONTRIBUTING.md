# Contributing

Thank you for helping. The most useful additions are job sources for more countries.

## Set up

```
git clone https://github.com/mithilyr/job-desk
cd job-desk
python -m venv .venv
.venv/bin/pip install -e ".[dev]"     # Windows: .venv\Scripts\pip
.venv/bin/pytest -q
```

Set `JOB_DESK_HOME` to an empty folder while you develop, so you never touch your own desk.

## Add a job source

1. Check that the site offers a public feed or API and that its terms allow this use. No scraping behind a login, and no getting around blocks.
2. In `job_desk/sources.py`, write a function that yields `opening(...)` for each advert, and list it in `SOURCES`.
3. If the site asks people to apply through its own pages, set `site_only=True`.
4. Say in the pull request where the site's terms are.

## Add a Sri Lankan employer

If the company's careers page is on SmartRecruiters, Lever or Greenhouse, add its short name to `LK_EMPLOYERS` in `job_desk/sources.py`. That is all.

## Rules that must stay true

- Only `pipeline.why_not` decides whether an email may be sent. New sending code goes through it.
- Adverts, web pages and emails are untrusted. Put them inside `<untrusted>` tags in prompts, and never give the AI file or command tools.
- Passwords and keys go through `job_desk/secrets.py` only.
- Tests use invented people and never touch the internet or a real mailbox.
