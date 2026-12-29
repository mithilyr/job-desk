# Job Desk

A job search desk that runs on your own computer. It reads your CV, asks you what you want, looks for jobs every day, writes an honest application for each one that fits, and sends it from your own email. You prepare for the interviews.

It uses the AI you already pay for: a **Claude** or **ChatGPT** subscription, an API key, or a free model on your own computer.

![The Job Desk overview page, with invented example data](docs/overview.png)

*The person and companies in these pictures are invented.*

## What it does

1. **Reads your CV** and copies out the facts. You check them. Everything it writes later comes only from those facts.
2. **Interviews you** with at least 26 questions, worded for you from your CV: the work you want, what you never want, places, pay, start date, companies to avoid, and how your messages should sound.
3. **Finds jobs every day**: worldwide remote jobs and jobs in Sri Lanka. You can also paste any advert from LinkedIn, WhatsApp or anywhere else.
4. **Scores each advert** against your rules and says why it fits, what's missing, and whether it looks like a scam.
5. **Writes a message and arranges your CV** for each job that fits, then checks both for made-up claims, numbers that aren't yours, and overselling.
6. **Emails the application** when the advert gives an address, and follows up at most twice.
7. **Reads employers' replies**, updates your desk, and prepares a brief when you get an interview or test.

> [!IMPORTANT]
> **Once you connect your email, applications are sent automatically.** Setup tells you before anything goes out. You can turn it off there or in Settings to approve each one, and press **Pause** at any time. The limit is 10 emails a day unless you change it (25 at most).

### What it can't do

- **It doesn't fill in website forms.** Most remote job boards only take applications on their own pages. For those, your message and CV are ready under **Needs you**, and you press apply.
- It doesn't log in to LinkedIn, Indeed or any other site for you.
- AI makes mistakes. Read what it sends in your name, above all in the first few days.

## Set it up

You need a computer with Windows, macOS or Linux, and about 15 minutes.

### 1. Install Python

Get Python 3.10 or newer from [python.org](https://www.python.org/downloads/). On Windows, tick **Add python.exe to PATH** in the installer.

### 2. Get an AI ready

Pick one:

| You have | What to do first |
| --- | --- |
| A Claude subscription | [Install Claude Code](https://code.claude.com/docs/en/setup), open a terminal, run `claude` once and sign in |
| A ChatGPT plan | [Install the Codex CLI](https://learn.chatgpt.com/docs/codex/cli), then run `codex login` |
| An API key (OpenAI, Claude, Gemini, Groq, OpenRouter or another) | Nothing. You paste it during setup |
| None of these | [Install Ollama](https://ollama.com/download) and download a model. Free and private, but small models judge adverts less well |

### 3. Install Job Desk

[Download the ZIP](https://github.com/mithilyr/job-desk/archive/refs/heads/main.zip) and unzip it somewhere it can stay, such as your Documents folder. Or run `git clone https://github.com/mithilyr/job-desk`.

- **Windows:** double-click `install.bat`. It adds a **Job Desk** shortcut to your desktop. If Windows shows "Windows protected your PC", that is because the file came from the internet: you can read it in Notepad first, then choose **More info > Run anyway**.
- **macOS and Linux:** open a terminal in the folder and run `sh install.sh`, then `./start.sh`.

### 4. Follow the setup in the app

Choose your AI, add your CV, answer the questions, check the rules it wrote, and connect your email.

**Connecting Gmail:** turn on 2-Step Verification, then create an [app password](https://myaccount.google.com/apppasswords) and paste that. Your normal password won't work. Outlook.com and Hotmail addresses can't be used, because Microsoft no longer accepts app passwords for them. You can skip email, and send everything yourself.

![One of the setup questions](docs/question.png)

### Run it every day

Job Desk checks once a day while it is open, at the time you choose in Settings. To run it when it's closed, open a terminal in its folder:

- **Windows:** `.venv\Scripts\job-desk schedule`
- **macOS and Linux:** `.venv/bin/job-desk schedule` prints a line to add to cron

### Update it

Download the new ZIP over the old folder and run the installer again. Your data is kept elsewhere, so it stays.

## Your data

Everything is in one SQLite database on your computer. There is no Job Desk server, no account and no tracking. The installer creates the same empty database for everyone; its layout is in [`schema.sql`](job_desk/schema.sql).

| System | Folder |
| --- | --- |
| Windows | `%LOCALAPPDATA%\JobDesk` |
| macOS | `~/Library/Application Support/JobDesk` |
| Linux | `~/.local/share/job-desk` |

Passwords and API keys go in your system's own credential store, not in the database. Settings has buttons to save a copy of your data or erase it.

**What leaves your computer:** your CV facts, your answers, the adverts, and replies from employers you applied to go to the AI you chose, under that company's privacy terms. With Ollama or LM Studio they stay on your computer. Applications go to employers from your own mailbox.

## When it refuses to send

The AI suggests. Ordinary code decides. An application is not emailed automatically if:

- the email address isn't printed in the advert itself
- it shows signs of a scam, or the deadline has passed
- it asks for more years of experience than your limit
- it also wants a transcript, test, video or anything else besides a CV and a message
- the message has a number that isn't in your facts, oversells you, or fails the fact check twice
- you already applied for that role, or wrote to that company in the last 14 days
- the daily limit is reached, or the board asks people to apply on its own site

If the connection drops while sending, it asks you to check your Sent folder and never tries again by itself.

## Using a subscription

Job Desk runs the official Claude Code or Codex app that you installed and signed in to, unchanged. It never sees your login, and the work counts toward your plan's limits. A daily check reads up to 40 adverts by default; you can lower that in Settings.

These rules belong to each company and can change, so check them if you're unsure: [Claude Code's legal page](https://code.claude.com/docs/en/legal-and-compliance), [OpenAI's terms](https://openai.com/policies/). Google doesn't allow other apps to use a Gemini subscription, so Gemini needs an API key. Job Desk is an independent project. It isn't made or endorsed by Anthropic, OpenAI, Google or any job board.

## Job sources

| Source | Covers |
| --- | --- |
| [Remotive](https://remotive.com), [Remote OK](https://remoteok.com), [Himalayas](https://himalayas.app), [Arbeitnow](https://www.arbeitnow.com) | Remote jobs |
| [Jobicy](https://jobicy.com), [We Work Remotely](https://weworkremotely.com) | Remote jobs, applied to on their own sites |
| [ITPro.lk](https://itpro.lk) | IT jobs in Sri Lanka |
| [sri-lanka-software-jobs](https://github.com/Senadeera-NK/sri-lanka-software-jobs) | Links to software jobs in Sri Lanka |
| AI web search (needs a Claude or ChatGPT subscription; you choose during setup) | Employers' own careers pages |

The Sri Lankan sources are mostly IT jobs. For other fields, keep AI web search on, or paste adverts in. Want your country added? See [CONTRIBUTING.md](CONTRIBUTING.md): a source is one short function.

## For developers

Python with FastAPI and SQLite, and a plain JavaScript page shown in a desktop window.

| File | Does |
| --- | --- |
| `llm.py` | Runs whichever AI is chosen and checks its JSON |
| `cv.py`, `interview.py` | CV facts, the PDF, the setup questions and the rules |
| `sources.py` | Job boards |
| `pipeline.py` | The daily run. `why_not` holds the sending checks |
| `mailer.py` | Sending, and reading replies |
| `server.py`, `web/` | The local app |

Run the tests with `pip install -e ".[dev]"` and `pytest`.

## Licence

[MIT](LICENSE). The bundled fonts, Outfit and Liberation Sans, are under the [SIL Open Font License](docs/licenses).

Made by [Mithil Rajapakse](https://github.com/mithilyr) in Sri Lanka.
