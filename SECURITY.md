# Security

Please report a problem privately through **Security > Report a vulnerability** on this repository, not in a public issue.

How Job Desk protects people:

- The local server listens on `127.0.0.1` only, checks the host name, and needs a random token made at each start.
- Passwords and API keys are kept in the operating system's credential store, not in the database.
- The AI runs without file or command tools, in an empty folder, because adverts and emails can contain hidden instructions. If you choose "Another command line AI", limiting its tools is up to you.
- An application is only emailed to an address printed in the advert itself, within a daily limit, and never twice.
- Your inbox is opened read-only, and only messages from employers you applied to are read in full.
