# Job Desk

**A free job search app, made in Sri Lanka for Sri Lankan job seekers.** It looks for jobs, writes your applications, and sends them from your own email.

It works in other countries too. It runs on your own computer. It uses the AI you already have: a Claude or ChatGPT subscription, an API key, or a free AI on your computer.

[![Tests](https://github.com/mithilyr/job-desk/actions/workflows/test.yml/badge.svg)](https://github.com/mithilyr/job-desk/actions/workflows/test.yml)
[![Latest version](https://img.shields.io/github/v/release/mithilyr/job-desk?label=version)](https://github.com/mithilyr/job-desk/releases/latest)
[![Licence: MIT](https://img.shields.io/badge/licence-MIT-blue)](LICENSE)

### [Download Job Desk](https://github.com/mithilyr/job-desk/archive/refs/heads/main.zip) · [How to install it](#install-it)

<img src="docs/images/overview.png" alt="The Overview page: the last check, what needs you, and the next interview">

*The person, companies and adverts in all these pictures are made up.*

> [!IMPORTANT]
> **After you connect your email, Job Desk sends applications by itself.** The setup tells you this before it starts. You can choose to approve each one, and you can press **Pause** at any time.

## On this page

- [Made for Sri Lankans](#made-for-sri-lankans)
- [What it does](#what-it-does)
- [Install it](#install-it)
- [Set it up](#set-it-up)
- [Use it every day](#use-it-every-day)
- [When it will not send](#when-it-will-not-send)
- [Your data](#your-data)
- [Fix a problem](#fix-a-problem)
- [Questions people ask](#questions-people-ask)
- [For developers](#for-developers)

## Made for Sri Lankans

- **Local jobs:** every day it checks ITPro.lk, the careers pages of employers such as IFS, Dijital Team and Navitas, and a list of software jobs on topjobs and other Sri Lankan sites.
- **Remote jobs you can do from here:** it looks for jobs open to people in Sri Lanka, and checks each advert for limits such as "US only".
- **WhatsApp and Facebook posters:** add the picture, and your AI copies the words.
- **Any field:** the employers' pages also have accounting, marketing, HR and teaching jobs, but the local sites are still mostly IT. For more, let your AI search the web for you, or add the jobs you find.

**Not in Sri Lanka?** Job Desk still works for you. It learns your country from your CV and answers, and looks for remote jobs open to you.

## What it does

1. **It reads your CV** and copies the facts. You check them.
2. **It asks what you want**, with at least 26 questions.
3. **It finds jobs every day:** jobs in Sri Lanka, and remote jobs from around the world.
4. **It checks each advert** against your rules, and tells you why it fits or not.
5. **It writes an application** for each job that fits. It only uses your facts, and checks the message for things that are not true.
6. **It sends the application** from your email. If the job needs a website form, it gets your message and CV ready for you.
7. **It reads the replies**, follows up, and helps you prepare for interviews.

**What it can't do:**

- It does not fill in forms on websites. It writes your message and CV, and you press apply.
- It does not sign in to LinkedIn, Indeed or any other site.
- AI can make mistakes. Read what it sends, most of all in the first few days.

## Install it

You need a computer with Windows, macOS or Linux, and about 15 minutes.

### Step 1. Install Python

1. Go to [python.org/downloads](https://www.python.org/downloads/) and download Python 3.10 or newer.
2. Open the file you downloaded.
3. **On Windows, tick "Add python.exe to PATH"** before you press Install.

### Step 2. Get your AI ready

Choose **one** of these:

| What you have | What to do |
| --- | --- |
| **A paid Claude plan** | [Install Claude Code](https://code.claude.com/docs/en/setup). Then open a terminal, type `claude`, press Enter and sign in. |
| **A ChatGPT plan with Codex** | [Install the Codex CLI](https://learn.chatgpt.com/docs/codex/cli). Then open a terminal, type `codex login`, press Enter and sign in. |
| **An API key** (OpenAI, Claude, Gemini, Groq, OpenRouter) | Nothing now. You paste the key during the setup. |
| **None of these** | [Install Ollama](https://ollama.com/download) and download a model. It is free and private. Small models make more mistakes. |

<details>
<summary>What is a terminal, and how do I open it?</summary>

A terminal is a window where you type commands.

- **Windows:** press the Start button, type `PowerShell`, and press Enter.
- **macOS:** press Command and Space, type `Terminal`, and press Enter.
- **Linux:** press Ctrl, Alt and T.

</details>

### Step 3. Install Job Desk

**Windows**

1. [Download Job Desk](https://github.com/mithilyr/job-desk/archive/refs/heads/main.zip).
2. Right-click the file and choose **Extract All**. Put the folder somewhere it can stay, such as Documents.
3. Open the folder and double-click **`install.bat`**.
4. Wait a few minutes. Job Desk opens, and you get a **Job Desk** icon on your desktop. To keep it on your taskbar, right-click the icon and choose **Pin to taskbar**.

> If Windows says "Windows protected your PC", it is because the file came from the internet. You can open `install.bat` in Notepad to read it first. Then choose **More info** and **Run anyway**.

**macOS and Linux**

1. [Download Job Desk](https://github.com/mithilyr/job-desk/archive/refs/heads/main.zip) and unzip it somewhere it can stay.
2. Open a terminal in that folder.
3. Type `sh install.sh` and press Enter.
4. Type `./start.sh` to open Job Desk. Use this each time.

## Set it up

Job Desk guides you through seven short steps. You can change every answer later.

### 1. Choose your AI

Click the one you have, then press **Test and use it**. Job Desk never sees your Claude or ChatGPT login.

<img src="docs/images/ai.png" width="640" alt="A page with buttons for each AI: Claude, ChatGPT, API keys, and free ones">

### 2. Add your CV

Choose your CV as a PDF, Word or text file. Your AI copies the facts out of it.

<img src="docs/images/cv.png" width="640" alt="A box to choose your CV file, and a button called Read my CV">

### 3. Check your facts

Read everything and fix what is wrong. **This matters most.** Applications can only use what is written here.

<img src="docs/images/facts.png" width="640" alt="Your name, title, email, phone and summary, in boxes you can change">

### 4. Answer the questions

There are at least 26. They ask what work you want, what you never want, places, pay, and when you can start. Click an answer, or type your own.

<img src="docs/images/question.png" width="640" alt="The question: You built reports at Example Stores. Which job titles do you want next?">

### 5. Check your rules

Job Desk turns your answers into rules. Every advert is checked against them.

<img src="docs/images/rules.png" width="640" alt="A list of rules, job titles, and words that suit you">

### 6. Connect your email

This lets Job Desk send applications and read the replies. You can also skip it and send everything yourself.

<img src="docs/images/email.png" width="640" alt="Boxes for your email address and app password">

**How to connect Gmail:**

1. Turn on [2-Step Verification](https://myaccount.google.com/signinoptions/two-step-verification) in your Google account.
2. Open [App passwords](https://myaccount.google.com/apppasswords).
3. Type `Job Desk` as the name and press **Create**.
4. Google shows a password with 16 letters. Copy it.
5. Paste it into Job Desk and press **Connect**.

An app password is a special password for one app. Your normal password will not work here. You can delete the app password at any time, and Job Desk can then no longer use your email.

> Outlook.com and Hotmail addresses do not work, because Microsoft no longer allows app passwords for them.

### 7. Start

Read the last page, choose what you want, and press **Start finding jobs**.

<img src="docs/images/start.png" width="640" alt="The last page. It says that applications will be sent automatically, and lets you turn that off">

- **Send automatically:** turn this off to approve each application yourself.
- **Most applications in one day:** 10 is a good start. The most you can choose is 25.
- **Let my AI search the web too:** finds jobs on companies' own websites. It uses more of your AI plan.
- **Also check when this window is closed:** your computer runs the daily check by itself.

The first check can take a while. You can leave it running.

## Use it every day

The app is light. For dark colours, press the small moon at the top. Press the sun to go back.

### See what needs you

Many jobs can only be answered on a website. They wait under **Needs you**, with your message and CV ready.

![The Needs you page: three jobs, with the reason each one waits](docs/images/needs-you.png)

### Look at an application

Open any job to see why it fits, the message, and the CV. You can change the message before it goes.

![A job page with the score, the message, the CV buttons, and the button to send](docs/images/job.png)

**For a job on a website:** press **Copy message**, then **Show the CV file**, then **Apply on their site**. When you finish, press **I applied**.

### See the CV it makes

For each job, Job Desk puts your most useful work first. It never adds anything that is not in your facts. You can also choose to always send your own PDF.

<img src="docs/images/made-cv.png" width="560" alt="A simple one-page CV with summary, work, projects, skills and education">

### Add a job you found

Did you see a job on WhatsApp, LinkedIn or Facebook? Open **Add a job**.

- **If it is text:** paste the text.
- **If it is a picture:** choose the picture, or paste it with Ctrl+V. Your AI copies the words. Check them, above all the email address, and press **Add it**.

| The picture | What Job Desk reads |
| --- | --- |
| <img src="docs/images/poster.png" width="240" alt="A job poster from a made-up company"> | <img src="docs/images/picture.png" width="560" alt="The words from the poster, ready to check"> |

### See why a job was skipped

Open **Openings**, then **Skipped**. Each job has a reason. If a rule is too strict, change it in **My profile**.

![Skipped jobs with reasons, such as asking for 8 years of experience](docs/images/skipped.png)

### Get ready for an interview

When an employer invites you, Job Desk makes a short guide: about the company, likely topics, true stories to tell, and questions to ask.

![An interview brief with topics, stories and questions](docs/images/brief.png)

### Let it run by itself

Open **Settings** and turn on **Also check when this window is closed**. Your computer must be on, and you must be signed in to it. If it was off at the chosen time, the check runs later that day.

![Settings for sending, the daily time, and running when closed](docs/images/settings.png)

### Update it

Job Desk tells you when there is a new version.

![A message at the top of the Overview page about a new version](docs/images/notice.png)

1. Close Job Desk.
2. [Download it again](https://github.com/mithilyr/job-desk/archive/refs/heads/main.zip) and copy the new files over the old ones.
3. Run `install.bat` again (or `sh install.sh`).

Your data is kept in another folder, so you do not lose anything.

## When it will not send

Your AI gives advice, but simple fixed checks decide. Job Desk will **not** email an application by itself if:

- the email address is not written in the advert
- the advert looks like a scam
- the closing date has passed
- it asks for more years of experience than your limit
- it also asks for a transcript, a test, a video, or anything else besides a CV and a message
- the message has a number that is not in your facts, or makes you sound better than you are
- you already applied for that job, or wrote to that company in the last 14 days
- you reached your limit for the day
- the job board wants people to apply on its own website

If the internet stops while it is sending, Job Desk asks you to look in your Sent folder. It never sends the same one again by itself.

## Your data

**Your data is kept on your computer.** There is no Job Desk account, no Job Desk server, and no tracking.

| Your computer | Where your data is |
| --- | --- |
| Windows | `%LOCALAPPDATA%\JobDesk` |
| macOS | `~/Library/Application Support/JobDesk` |
| Linux | `~/.local/share/job-desk` |

Your passwords and API keys are kept in your computer's own password store, not in the database.

**What leaves your computer:**

- **To your AI:** your CV facts, your answers, the adverts, pictures you add, and replies from employers. With Ollama or LM Studio, these stay on your computer.
- **To employers:** your applications, from your own email.
- **To job boards:** a search with your job titles and country.
- **To GitHub:** once a day, a question: "What is the newest version?" You can turn this off.

**To delete everything:** open **Settings**, go to **Your data**, type `ERASE` and press **Erase**. This also stops the daily check. Then delete the Job Desk folder, the desktop icon, and your app password.

## Fix a problem

| Problem | What to do |
| --- | --- |
| "Job Desk needs Python 3.10 or newer" | Install Python again and tick **Add python.exe to PATH**. |
| "The AI isn't signed in, or the key is wrong" | Open a terminal, type `claude` or `codex login`, and sign in. For a key, paste it again in **Settings**. |
| "Your AI plan's limit has been reached" | Wait. Job Desk carries on at the next check. You can also lower **Adverts to read in one check** in **Settings**. |
| "The address or app password was not accepted" | Use an app password, not your normal password. See [Connect your email](#6-connect-your-email). |
| No jobs fit me | Look at **Openings**, then **Skipped**, to see why. Change your rules in **My profile**. |
| Nothing is sent | Look under **Needs you**. Many adverts have no email address, so you apply on their website. |
| The picture can't be read | Try a sharper picture, or type the words. With Ollama, you need a model that can see pictures. |

Still stuck? [Ask here](https://github.com/mithilyr/job-desk/issues). Do not post passwords, keys or your CV.

## Questions people ask

**Is it free?**
Yes. Job Desk is free and open source. You only pay for your own AI, if you use a paid one.

**Can I use my Claude or ChatGPT subscription?**
Yes. Job Desk runs the official Claude Code or Codex app that you installed. The work counts toward your plan's limits. The companies can change their rules, so check them if you are not sure: [Claude Code](https://code.claude.com/docs/en/legal-and-compliance), [OpenAI](https://openai.com/policies/).

**Can I use my Gemini subscription?**
No. Google does not allow other apps to use it. You can use a Gemini API key.

**Does it only find IT jobs?**
Remote jobs come from many fields. The Sri Lankan sources are mostly IT, with some accounting, marketing, HR and teaching jobs. For more, keep **Let my AI search the web** on, or add jobs yourself.

**Can I use it outside Sri Lanka?**
Yes. Remote jobs and AI web search work for any country. You can also [add a source for your country](CONTRIBUTING.md).

**Where do the jobs come from?**

| Source | Jobs |
| --- | --- |
| [ITPro.lk](https://itpro.lk) | IT jobs in Sri Lanka |
| Careers pages of IFS, Dijital Team, Navitas, INFUSE, FreeBalance, Q4, Bosch, Welo Global and RWS TrainAI | Their jobs in Sri Lanka, IT and other work. You apply on their websites |
| [sri-lanka-software-jobs](https://github.com/Senadeera-NK/sri-lanka-software-jobs) | Links to software jobs in Sri Lanka |
| [Remotive](https://remotive.com), [Remote OK](https://remoteok.com), [Himalayas](https://himalayas.app), [Arbeitnow](https://www.arbeitnow.com) | Remote jobs |
| [Jobicy](https://jobicy.com), [We Work Remotely](https://weworkremotely.com) | Remote jobs. You apply on their websites |
| AI web search | Companies' own websites. Needs a Claude or ChatGPT subscription |

**Who made it?**
[Mithil Rajapakse](https://github.com/mithilyr), in Sri Lanka. It is not made or approved by Anthropic, OpenAI, Google, any job board or any employer. Thanks to [SriLankanJobs Agent](https://github.com/shaqeeqkhan/Sri-Lankan-Job-Agent) (MIT), whose list helped us find these employers' pages.

## For developers

<details>
<summary>How the code is organised, and how to run the tests</summary>

Python with FastAPI and SQLite, and a plain JavaScript page in a desktop window. There is no build step.

| File | What it does |
| --- | --- |
| `llm.py` | Runs the chosen AI and checks its JSON |
| `cv.py`, `interview.py` | CV facts, the PDF, the questions and the rules |
| `sources.py` | Job boards, web pages and pictures |
| `pipeline.py` | The daily check. `why_not` holds the sending checks |
| `mailer.py` | Sends email and reads replies |
| `schedule.py` | Runs the check when the window is closed |
| `updates.py` | Asks GitHub for the newest version |
| `server.py`, `web/` | The app itself |
| `schema.sql` | The database, the same for everyone |

```sh
git clone https://github.com/mithilyr/job-desk
cd job-desk
pip install -e ".[dev]"
pytest
```

Commands without a window: `job-desk run` checks now, `job-desk schedule` turns the daily check on, `job-desk unschedule` turns it off.

</details>

Want to help? Read [CONTRIBUTING.md](CONTRIBUTING.md). Found a security problem? Read [SECURITY.md](SECURITY.md).

If Job Desk helps you, a star on this page helps other people find it.

## Licence

[MIT](LICENSE): you can use it, change it and share it. The fonts, Outfit and Liberation Sans, use the [SIL Open Font License](docs/licenses).
