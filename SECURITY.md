# Security

Please report a problem privately through **Security > Report a vulnerability** on this repository, not in a public issue.

How Job Desk protects people:

- The local server listens on `127.0.0.1` only, checks the host name, and needs a random token made at each start.
- Passwords and API keys are kept in the operating system's credential store, not in the database.
- The AI runs without file or command tools, in an empty folder, because adverts and emails can contain hidden instructions. If you choose "Another command line AI", limiting its tools is up to you.
- Applying on websites starts only when the person presses the button. Claude then works in their own Chrome, where they may be signed in to other sites, so it gets only the browser and a folder with one CV: no commands, no other files, and no tool that runs scripts in a page. Before each step, `guard.py` refuses to open any address except the advert's own site, sites named in the advert, and well-known form services. Email, LinkedIn and similar sites are always refused. The guard checks addresses that Claude opens, not where a link on a page leads, so that part rests on Claude's instructions.
- An application is only emailed to an address printed in the advert itself, within a daily limit, and never twice.
- Your inbox is opened read-only, and only messages from employers you applied to are read in full. Your Sent folder is opened the same way, and only messages you wrote to those employers, or to the address in an advert Job Desk found, are read in full.
- Google job search is off until the person adds their own JSearch key, which is kept in the credential store. Only job titles and a country or place are sent. LinkedIn and the other sites are never opened.
- The Claude app can reach your jobs only after you run `job-desk connect`. It is started by the Claude app on your computer and opens no port. It can read jobs, adverts and application texts, and change a job's stage, date or note. It has no tool that sends email or changes settings, rules, CV facts or passwords. Claude is told that adverts and emails are information, not instructions, and every change can be undone in Job Desk.
