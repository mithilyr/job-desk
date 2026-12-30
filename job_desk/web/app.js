// Job Desk's window. Plain JavaScript, no build step.
// Everything on screen goes through h(), which only ever creates text nodes, so an advert can't inject markup.

const root = document.getElementById("app");
let S = null, jobs = [], page = "overview", openId = null, filter = {};
let kept = {}; // what is typed but not saved yet, by page or job, so changing pages never loses it
const GONE = "Job Desk isn't responding. Close it and open it again.";

function h(tag, props, ...kids) {
  const [name, ...classes] = tag.split(".");
  const el = document.createElement(name || "div");
  if (classes.length) el.className = classes.join(" ");
  for (const [k, v] of Object.entries(props || {})) {
    if (v === undefined || v === null || v === false) continue;
    if (k.startsWith("on")) el.addEventListener(k.slice(2), v);
    else if (k === "value" || k === "checked") el[k] = v;
    else if (k === "href") { if (/^(https?:|\/|blob:)/.test(v)) { el.href = v; if (!v.startsWith("/")) { el.target = "_blank"; el.rel = "noopener"; } } }
    else if (k === "width") el.style.width = v;
    else if (k === "style") el.style.cssText = v; // set through the DOM, because the page allows no inline styles
    else el.setAttribute(k, v === true ? "" : v);
  }
  el.append(...kids.flat(9).filter(x => x !== null && x !== undefined && x !== false));
  return el;
}

async function api(path, method = "GET", body, headers = {}) {
  const raw = body instanceof Blob;
  const r = await fetch("/api/" + path, { method, headers: { "X-Job-Desk": "1", ...(body && !raw ? { "Content-Type": "application/json" } : {}), ...headers }, body: body ? (raw ? body : JSON.stringify(body)) : undefined }).catch(() => { throw new Error(GONE); });
  const data = await r.json().catch(() => ({}));
  if (!r.ok) throw new Error(typeof data.detail === "string" ? data.detail : "Something went wrong. Try again.");
  return data;
}

let toastTimer;
function toast(text) {
  const t = document.getElementById("toast");
  t.textContent = text; clearTimeout(toastTimer); toastTimer = setTimeout(() => (t.textContent = ""), 6000);
}

addEventListener("unhandledrejection", e => { e.preventDefault(); toast(e.reason?.message || "Something went wrong. Try again."); });

// Where the person is now. Slow work asks this before it changes the screen, so it never pulls anyone off another page.
const at = () => page + openId + step + qAt;

// A button that shows it is working, and shows the error if it fails. work() gets a function that says whether the person is still on the same page.
function act(label, work, { main, plain, busy = "Working" } = {}) {
  const b = h("button" + (main ? ".main" : plain ? ".plain" : ""), { type: "button", onclick: async () => {
    const from = at();
    b.disabled = true; b.replaceChildren(h("span.spin"), busy);
    try { await work(() => at() === from); } catch (e) { toast(e.message); }
    if (b.isConnected) { b.disabled = false; b.replaceChildren(label); }
  } }, label);
  return b;
}
// A button that asks once more before it does something that can't be taken back.
function sure(label, question, work, options = {}) {
  let asked = false, timer;
  const b = act(label, async still => {
    if (!asked) { asked = true; timer = setTimeout(() => { asked = false; if (b.isConnected && !b.disabled) b.replaceChildren(label); }, 6000); setTimeout(() => { b.replaceChildren(question); b.focus(); }); return; }
    asked = false; clearTimeout(timer); await work(still);
  }, options);
  return b;
}
const enter = (input, button) => { input.addEventListener("keydown", e => { if (e.key === "Enter" && !e.isComposing) { e.preventDefault(); if (!button.disabled) button.click(); } }); return button; };
const unsaved = undo => h("div.notice.row.between", null, h("span", null, "You have changes here that aren't saved yet."), h("button.plain", { type: "button", onclick: () => { undo(); load(); } }, "Discard them"));
const look = () => {
  const night = S.settings.theme === "dark", label = night ? "Use light colours" : "Use dark colours";
  return h("button.look", { type: "button", title: label, "aria-label": label, onclick: async e => {
    try { S.settings = await api("settings", "PUT", { theme: night ? "light" : "dark" }); paint(); e.target.closest("button").replaceWith(look()); } catch (x) { toast(x.message); }
  } }, h("img", { src: night ? "/sun.svg" : "/moon.svg", alt: "" }));
};
const paint = () => document.documentElement.classList.toggle("night", S.settings.theme === "dark");
const field = (label, input, help) => h("label", null, label, input, help ? h("div.small.soft", null, help) : null);
const lines = s => s.split("\n").map(x => x.trim()).filter(Boolean);
const fmt = d => { if (!d) return ""; const x = new Date(d.length === 10 ? d + "T12:00" : d); return isNaN(x) ? "" : x.toLocaleDateString("en-GB", { day: "numeric", month: "short" }); };

// ---------- setup ----------

const STEPS = ["ai", "cv", "facts", "questions", "rules", "mail", "start"];
let step = null;

function firstStep(qs) {
  if (!S.settings.provider.id) return "ai";
  if (!S.has_facts) return "cv";
  if (!qs.length) return "facts";
  if (!S.has_rules) return "questions";
  return S.settings.mail.address ? "start" : "rules";
}

async function setup(n, moved) {
  const qs = await api("questions");
  if (n !== turn) return;
  step = step || firstStep(qs);
  const go = async s => { step = s; await load(); };
  const view = await { ai: stepAI, cv: stepCV, facts: stepFacts, questions: () => stepQuestions(qs, go), rules: stepRules, mail: stepMail, start: stepStart }[step](go);
  if (n !== turn) return;
  const nth = STEPS.indexOf(step);
  root.replaceChildren(h("div.setup", null,
    h("div.row.between", null, h("div.brand", { style: "margin:0" }, h("img", { src: "/icon.svg", alt: "" }), h("span", null, "Job Desk")),
      h("div.row", null, nth > 0 ? h("button.plain", { onclick: () => go(STEPS[nth - 1]) }, "Back") : null, look())),
    h("div.steps", { role: "img", "aria-label": `Step ${nth + 1} of ${STEPS.length}` }, STEPS.map((_, i) => h("i" + (i <= nth ? ".on" : "")))), view));
  scrollTo(0, 0);
  if (moved) toTitle();
}

function providerForm(done) {
  let pick = S.settings.provider.id || (S.installed.claude ? "claude" : S.installed.codex ? "codex" : "");
  const box = h("div.stack");
  const draw = () => {
    const p = S.providers.find(x => x.id === pick), saved = S.settings.provider.id === pick ? S.settings.provider : {};
    const key = h("input", { type: "password", autocomplete: "off", placeholder: saved.id ? "Saved. Paste a new key to replace it" : "" });
    const model = h("input", { value: saved.model || "", list: "models", autocomplete: "off" }), names = h("datalist", { id: "models" });
    const base = h("input", { value: saved.base || "", placeholder: "https://" }), command = h("input", { value: saved.command || "" });
    const body = () => ({ id: pick, model: model.value, base: base.value, command: command.value, key: key.value });
    const button = x => h("button", { type: "button", "aria-pressed": String(x.id === pick), onclick: () => { pick = x.id; draw(); } }, x.name,
      h("small", null, x.kind === "cli" && !x.needs_command ? (S.installed[x.id] ? "Installed on this computer" : "Not installed yet") : x.nokey ? "No account needed" : x.needs_command ? "For other tools" : "Pay for what you use"));
    box.replaceChildren(
      h("h3", null, "Use a subscription you already pay for"), h("div.choice", null, S.providers.filter(x => x.kind === "cli").map(button)),
      h("h3", null, "Or use a key, or a free model on this computer"), h("div.choice", null, S.providers.filter(x => x.kind === "api").map(button)),
      p ? h("div.card.stack", null,
        p.help ? h("p", null, p.help) : null,
        p.link ? h("a", { href: p.link }, p.kind === "cli" ? "How to install it" : p.nokey ? "Get the app" : "Get a key") : null,
        p.kind === "api" && !p.nokey ? field("API key", key, "Kept in your computer's own password store.") : null,
        p.needs_base ? field("API address", base) : null, p.needs_command ? field("Command", command) : null,
        p.needs_command ? null : field(p.kind === "cli" ? "Model (optional)" : "Model", model, p.kind === "cli" ? "Leave empty to use your account's default." : "Bigger models judge adverts better."), names,
        h("div.row", null,
          p.kind === "api" ? act("List models", async () => { const r = await api("models", "POST", body()); names.replaceChildren(...r.models.map(m => h("option", { value: m }))); toast(`${r.models.length} models found. Pick one in the Model box.`); model.focus(); }) : null,
          act("Test and use it", async still => { await api("provider", "POST", body()); if (still()) await done(); toast("It works."); }, { main: true, busy: "Testing, up to a minute" }))) : null);
  };
  draw();
  return box;
}

const stepAI = go => h("div.stack", null, h("p.soft", null, "Welcome. Job Desk is made in Sri Lanka, for Sri Lankan job seekers first. It also finds remote jobs for people anywhere."), h("h1", null, "Which AI should do the work?"),
  h("p.soft", null, "Job Desk uses your own AI account. It never sees your login, and nothing goes to the people who made this app."), providerForm(() => go("cv")));

function stepCV(go) {
  const file = h("input", { type: "file", accept: ".pdf,.docx,.txt,.md" });
  return h("div.stack", null, h("h1", null, "Add your CV"),
    h("p.soft", null, "Your AI copies the facts out of it. You check them next. Everything written for you later comes only from these facts."),
    h("div.card.stack", null, field("CV file (PDF, Word or text)", file),
      h("div.row", null, act("Read my CV", async () => {
        const f = file.files[0]; if (!f) throw new Error("Choose your CV file first.");
        await api("cv", "POST", f, { "X-File-Name": encodeURIComponent(f.name) }); await go("facts");
      }, { main: true, busy: "Reading, about a minute" }))));
}

function factsForm(f) {
  const t = (o, k, rows) => rows ? h("textarea", { rows, value: o[k], oninput: e => (o[k] = e.target.value) }) : h("input", { value: o[k], oninput: e => (o[k] = e.target.value) });
  const list = (o, k, rows = 3) => h("textarea", { rows: Math.max(rows, o[k].length + 1), value: o[k].join("\n"), oninput: e => (o[k] = lines(e.target.value)) });
  const box = h("div.stack");
  const group = (title, key, blank, fields) => h("div.card.stack", null, h("h2", null, title),
    f[key].map((x, i) => h("details", null, h("summary", null, Object.values(x).find(v => typeof v === "string" && v) || "New"),
      h("div.stack", { style: "padding:14px 0" }, fields(x), h("div", null, h("button", { type: "button", onclick: () => { f[key].splice(i, 1); draw(); } }, "Remove"))))),
    h("div", null, h("button", { type: "button", onclick: () => { f[key].push(structuredClone(blank)); draw(); } }, "Add")));
  const draw = () => box.replaceChildren(
    h("div.card.stack", null, h("h2", null, "You"), h("div.cols", null, field("Name", t(f, "name")), field("Current title or field", t(f, "headline")), field("Email", t(f, "email")), field("Phone", t(f, "phone")), field("Place", t(f, "location"))),
      field("Links, one per line", list(f, "links", 2)), field("Summary", t(f, "summary", 3))),
    group("Work", "work", { title: "", company: "", dates: "", bullets: [] }, x => [h("div.cols", null, field("Title", t(x, "title")), field("Company", t(x, "company")), field("Dates", t(x, "dates"))), field("What you did, one per line", list(x, "bullets"))]),
    group("Projects", "projects", { name: "", note: "", dates: "", bullets: [], tools: "" }, x => [h("div.cols", null, field("Name", t(x, "name")), field("Note", t(x, "note")), field("Dates", t(x, "dates"))), field("What you did, one per line", list(x, "bullets")), field("Tools", t(x, "tools"))]),
    group("Education", "education", { title: "", place: "", dates: "", notes: "" }, x => [h("div.cols", null, field("Course", t(x, "title")), field("Place", t(x, "place")), field("Dates", t(x, "dates"))), field("Notes", t(x, "notes", 2))]),
    group("Skills", "skills", { group: "", items: "" }, x => [field("Group", t(x, "group")), field("Skills", t(x, "items", 2))]),
    h("div.card.stack", null, h("h2", null, "Other"), field("Awards, certificates and languages, one per line", list(f, "other"))));
  draw();
  return box;
}

async function stepFacts(go) {
  const f = await api("facts");
  if (!f) return stepCV(go);
  return h("div.stack", null, h("h1", null, "Check your facts"), h("p.soft", null, "Fix anything that's wrong. Applications can only use what is written here."), factsForm(f),
    h("div.row", null, act("These are right", async () => { await api("facts", "PUT", f); if (!(await api("questions")).length) await api("questions", "POST"); step = "questions"; qAt = 0; await load(); }, { main: true, busy: "Writing your questions, about a minute" }),
      act("See it as a CV", async () => { await api("facts", "PUT", f); await api("facts/preview", "POST"); }, { busy: "Opening" })));
}

let qAt = null;
function stepQuestions(qs, go) {
  if (!qs.length) { step = "facts"; return stepFacts(go); }
  if (qAt === null) { qAt = qs.findIndex(q => q.answer === null); if (qAt < 0) qAt = qs.length - 1; }
  const q = qs[Math.min(qAt, qs.length - 1)];
  const input = h("textarea", { rows: 3, value: q.answer || q.guess || "", "aria-label": q.question });
  const parts = () => lines(input.value.replace(/;/g, "\n"));
  const chips = q.options.map(o => h("button", { type: "button", "aria-pressed": "false", onclick: () => { const p = parts(); input.value = (p.includes(o) ? p.filter(x => x !== o) : [...p, o]).join("; "); mark(); } }, o));
  const mark = () => chips.forEach((c, i) => c.setAttribute("aria-pressed", String(parts().includes(q.options[i]))));
  input.addEventListener("input", mark); mark();
  const next = async () => {
    if (q.required && !input.value.trim()) throw new Error("This one decides which jobs you see, so it needs an answer.");
    await api("answer", "POST", { id: q.id, answer: input.value.trim() });
    const open = qs.findIndex((x, i) => i > qAt && x.answer === null); // skip what is already answered
    if (open > 0) { qAt = open; return load(); }
    const { added } = await api("followups", "POST");
    if (added) { qAt = qs.length; return load(); }
    await api("rules", "POST"); await go("rules");
  };
  const last = !qs.some((x, i) => i > qAt && x.answer === null);
  setTimeout(() => input.focus());
  return h("div.stack", null, h("div.row.between.small.soft", null, h("span", null, `Question ${qAt + 1} of ${qs.length}`), q.required ? null : h("span", null, "Optional")),
    h("div.bar", null, h("i", { width: `${(100 * (qAt + 1)) / qs.length}%` })),
    h("h1.question", null, q.question), q.help ? h("p.soft", null, q.help) : null, chips.length ? h("div.chips", null, chips) : null, input,
    q.guess ? h("p.small.soft", null, "This is a guess from your CV. Change it if it's wrong.") : null,
    h("div.row", null, act(last ? "Finish" : "Next", next, { main: true, busy: last ? "Thinking, about a minute" : "Saving" }), qAt ? h("button.plain", { onclick: () => { qAt--; load(); } }, "Previous") : null),
    qs.some((x, i) => i > qAt && x.guess) ? h("div.card.row.between", null, h("span", { style: "flex:1 1 300px" }, "In a hurry? Your AI can answer what your CV already shows. You only answer what it can't know."),
      act("Fill in the rest for me", async () => { if (input.value.trim()) await api("answer", "POST", { id: q.id, answer: input.value.trim() }); await api("accept-guesses", "POST"); const left = await api("questions"); const n = left.findIndex(x => x.answer === null); if (n < 0) { await api("rules", "POST"); return go("rules"); } qAt = n; await load(); })) : null);
}

function rulesForm(r) {
  r.remote_regions ||= [];
  const list = (k, label, help) => field(label, h("textarea", { rows: Math.min(12, Math.max(2, r[k].length + 1)), value: r[k].join("\n"), oninput: e => (r[k] = lines(e.target.value)) }), help);
  const text = (k, label) => field(label, h("textarea", { rows: 2, value: r[k], oninput: e => (r[k] = e.target.value) }));
  const tick = (k, label) => h("label.check", null, h("input", { type: "checkbox", checked: r[k], onchange: e => (r[k] = e.target.checked) }), label);
  r.about ||= "";
  return h("div.stack", null,
    h("div.card.stack", null, field("Who you are", h("textarea", { rows: 4, value: r.about, oninput: e => (r.about = e.target.value) }), "Your AI wrote this from your CV and answers. It helps to choose work that suits you. It is never sent to anyone but your AI.")),
    h("div.card.stack", null, list("rules", "Your rules, one per line", "Every advert is checked against these."), list("titles", "Job titles to look for")),
    h("div.card.stack", null, h("div.cols", null, list("keywords", "Words that suit you"), list("exclude", "Words in a title that rule it out")),
      h("div.cols", null, list("places", "Places you can work"), list("remote_regions", "Names a remote job may use for where you are"), field("Most years of experience asked for", h("input", { type: "number", min: 0, max: 40, value: r.max_years, oninput: e => (r.max_years = Number(e.target.value) || 0) }))),
      h("div.row", null, tick("remote_ok", "Remote jobs"), tick("onsite_ok", "On-site jobs")),
      h("div.cols", null, list("avoid_companies", "Companies never to contact"), list("dream_companies", "Companies you'd love"))),
    h("div.card.stack", null, text("availability", "What to say about when you can start"), text("pay_say", "What to say about pay"), text("tone", "How messages should sound")));
}

async function stepRules(go) {
  const r = await api("rules");
  if (!r) { step = "questions"; return stepQuestions(await api("questions"), go); }
  return h("div.stack", null, h("h1", null, "Here's what I'll look for"), h("p.soft", null, "This is how your AI understands you and the work you want. Change anything you like, now or later."), rulesForm(r),
    h("div.row", null, act("Looks right", async () => { await api("rules", "PUT", r); await go("mail"); }, { main: true })));
}

function mailForm(done) {
  let preset = S.settings.mail.preset || "gmail";
  const box = h("div.stack");
  const draw = () => {
    const p = S.mail_presets[preset], m = S.settings.mail;
    const address = h("input", { type: "email", value: m.address || "", autocomplete: "off" }), password = h("input", { type: "password", autocomplete: "off" });
    const smtp = h("input", { value: m.smtp || "" }), port = h("input", { type: "number", value: m.smtp_port || 465 }), imap = h("input", { value: m.imap || "" });
    box.replaceChildren(h("div.tabs", null, Object.entries(S.mail_presets).map(([k, v]) => h("button", { type: "button", "aria-pressed": String(k === preset), onclick: () => { preset = k; draw(); } }, v.name))),
      h("div.card.stack", null, h("p", null, p.help), p.link ? h("a", { href: p.link }, "Create an app password") : null,
        field("Email address", address), field("App password", password, "Kept in your computer's own password store, never in the database."),
        p.smtp ? null : h("div.cols", null, field("SMTP server", smtp), field("SMTP port", port), field("IMAP server", imap)),
        h("div.row", null, enter(password, act("Connect", async still => {
          const r = await api("mail", "POST", { preset, address: address.value, password: password.value, smtp: smtp.value, smtp_port: port.value, imap: imap.value });
          if (still()) await done();
          toast(r.saved ? "Connected. No email was sent." : "Connected until you close the app: this computer has no password store.");
        }, { main: true, busy: "Signing in" })))));
  };
  draw();
  return box;
}

const stepMail = go => h("div.stack", null, h("h1", null, "Connect your email"),
  h("p.soft", null, "Applications and follow-ups go from your own address, and replies from employers are read to update your desk. Only mail from employers you applied to is opened."),
  S.settings.mail.address ? h("div.notice", null, `Connected: ${S.settings.mail.address}`) : null, mailForm(() => go("start")),
  h("div.row", null, h("button.plain", { onclick: () => go("start") }, S.settings.mail.address ? "Continue" : "Skip. I'll send everything myself")));

function stepStart() {
  const mail = S.settings.mail.address;
  const limit = h("input", { type: "number", min: 1, max: 25, value: S.settings.daily_limit }), auto = h("input", { type: "checkbox", checked: S.settings.auto_send }), search = h("input", { type: "checkbox", checked: true }), closed = h("input", { type: "checkbox", checked: true });
  return h("div.stack", null, h("h1", null, "Ready to start"),
    mail ? h("div.notice.stack.tight", null, h("h3", null, "Applications will be sent automatically"),
      h("p", null, `Job Desk will email employers from ${mail} every day, for every job that fits you, without asking you each time. It only writes to addresses printed in an advert, only uses your facts, and stops at your daily limit. You can pause it on the Overview page at any time.`))
      : h("div.notice", null, "Your email isn't connected, so nothing will be sent. Job Desk will find jobs and write applications for you to send."),
    mail ? h("div.card", null, h("label.check", null, auto, "Send automatically. Turn this off to approve each one yourself.")) : null,
    h("details.card", null, h("summary", null, "Change how it runs"), h("div.stack", { style: "padding-top:14px" }, mail ? field("Most applications to email in one day", limit) : null,
      S.can_search ? h("label.check", null, search, h("span", null, "Let my AI search the web too", h("div.small.soft", null, "Finds adverts on employers' own sites, which often give an email address. Only your job titles and places are sent. It uses more of your plan."))) : null,
      h("label.check", null, closed, h("span", null, "Also check when this window is closed", h("div.small.soft", null, "Your computer starts the daily check by itself, if it is on. You can change this in Settings."))),
      h("p.soft", null, "Many adverts can only be answered on the employer's website. For those, your message and CV are prepared and you press apply on their page."))),
    h("div.row", null, act("Start finding jobs", async () => { await api("settings", "PUT", { when_closed: closed.checked }).catch(e => toast(e.message + " Job Desk will check while its window is open.")); await api("finish", "POST", { auto_send: auto.checked, daily_limit: Number(limit.value), ai_search: search.checked }); step = null; page = "overview"; await load(); }, { main: true })));
}

// ---------- the desk ----------

const GROUP = { new: "to-send", ready: "to-send", held: "to-send", site: "to-send", sending: "to-send", unclear: "to-send", applied: "waiting", test: "test", interview: "interview", offer: "offer", rejected: "closed", closed: "closed" };
const STAGE = { new: "New", ready: "Ready to send", held: "Needs a look", site: "Apply on their site", sending: "Sending", unclear: "Check if it was sent", applied: "Waiting", test: "Test", interview: "Interview", offer: "Offer", rejected: "Not selected", closed: "Closed", skipped: "Skipped" };
const tag = j => h("span.tag", null, h("i.dot.c-" + (GROUP[j.stage] || "closed")), STAGE[j.stage]);
const yours = () => jobs.filter(j => ["held", "site", "unclear"].includes(j.stage) || (j.stage === "ready" && (!S.settings.auto_send || !S.settings.mail.address)));
const asked = () => S.web.questions.filter(q => !q.answer).length;
async function show(p, id = null) {
  const was = [page, openId], to = p + id;
  page = p; openId = id;
  try { await load(); } catch (e) { if (page + openId === to) [page, openId] = was; throw e; }
}
// The date of a test or interview. Before that stage the same field holds the advert's closing date.
const when = j => ["test", "interview"].includes(j.stage) && j.deadline ? (j.deadline < today() ? "was on " : "on ") + fmt(j.deadline) : "";
const today = () => { const d = new Date(); return new Date(d - d.getTimezoneOffset() * 6e4).toISOString().slice(0, 10); };

function jobLine(j) {
  return h("div.item", null, h("div.score", null, j.score === null ? "–" : String(j.score), h("small", null, "of 100")),
    h("div.stack.tight", null, h("h3", null, j.role), h("div.small", null, h("b", { style: "font-weight:500" }, j.company), " · ", [j.place, when(j) ? null : j.posted && "posted " + fmt(j.posted), j.source].filter(Boolean).join(" · ")),
      when(j) ? h("div", null, h("b", { style: "font-weight:550" }, `${STAGE[j.stage]} ${when(j)}`)) : null,
      j.why ? h("div", null, j.why) : null, j.note || j.watch ? h("div.small.soft", null, j.note || j.watch) : null, h("div", null, tag(j))),
    h("div.row", null, h("button", { onclick: () => show("job", j.id) }, "Open")));
}
function jobList(items, empty) {
  if (!items.length) return h("div.card.empty", null, empty);
  const list = h("div.list"), more = h("button", { type: "button", onclick: () => { const n = list.children.length; add(); list.children[n].querySelector("button").focus(); } }), foot = h("div.row", null, more);
  const add = () => { list.append(...items.slice(list.children.length, list.children.length + 200).map(jobLine)); const left = items.length - list.children.length; foot.hidden = !left; more.textContent = `Show more (${left} left)`; };
  add();
  return h("div.stack", null, list, foot);
}

function runCard() {
  const r = S.run, s = S.settings, last = S.last_run;
  return h("div.card.row.between" + (r.running ? ".running" : ""), { id: "run" }, h("div.stack.tight", { style: "flex:1 1 320px" },
    h("h3", null, r.running ? "Working now" : s.paused ? "Paused" : "Last check"),
    r.running ? h("div.row", null, h("span.spin"), r.step) : h("p", null, last ? `${fmt(last.at)}: ${last.summary}` : "No check yet."),
    !r.running && last && last.problems.length ? h("p.small.warn", null, last.problems.join(" ")) : null,
    h("p.small.soft", null, s.paused ? "Nothing is searched or sent until you turn it back on." : `Every day at ${s.daily_time}, ${s.when_closed ? "even when this window is closed" : "while this window is open"}. ${S.sent_today} of ${s.daily_limit} emails used today.${S.watching ? " Replies are read as they arrive." : ""}`)),
    h("div.row", null, r.running ? null : act("Check now", async still => { await api("run", "POST"); if (still()) await load(); }, { main: true }),
      act(s.paused ? "Turn back on" : "Pause", async still => { await api("settings", "PUT", { paused: !s.paused }); if (still()) await load(); })));
}

function overview() {
  const n = f => jobs.filter(f).length, live = jobs.filter(j => GROUP[j.stage] && (j.stage !== "new" || j.score !== null));
  const applied = jobs.filter(j => j.applied_at), reached = p => applied.filter(j => ["applied", "test", "interview", "offer"].indexOf(j.peak) >= p).length;
  const stat = (label, value, note, to) => h("button.stat", { onclick: to }, h("span.small.soft", null, label), h("b", null, String(value)), h("span.small", null, note));
  const soon = j => !when(j) ? "9998" : j.deadline < today() ? "9999" : j.deadline; // dated ones first, soonest at the top, and past ones last
  const next = jobs.filter(j => ["offer", "interview", "test"].includes(j.stage)).sort((a, b) => soon(a).localeCompare(soon(b))), groups = [["to-send", "To send"], ["waiting", "Waiting"], ["test", "Tests"], ["interview", "Interviews and offers"], ["closed", "Closed"]];
  const inGroup = g => live.filter(j => GROUP[j.stage] === g || (g === "interview" && j.stage === "offer"));
  return [h("div", null, h("div.soft", null, new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" })), h("h1", null, `Hello, ${S.name.split(" ")[0]}`)), S.newer ? h("div.notice.row.between", null, h("span", null, `Version ${S.newer} of Job Desk is out. You have ${S.version}.`), h("a", { href: "https://github.com/mithilyr/job-desk/releases/latest" }, "See what's new and how to update")) : null, runCard(), h("div.stack", null, h("h2", null, "Anything new?"), chatBox()),
    h("div.stats", null, stat("Needs you", yours().length + asked(), "to look at or apply", () => show("yours")), stat("Waiting to hear", n(j => j.stage === "applied"), "applications", () => { filter.app = "applied"; show("applications"); }),
      stat("Tests", n(j => j.stage === "test"), "to finish", () => { filter.app = "test"; show("applications"); }), stat("Interviews", n(j => j.stage === "interview"), "to prepare for", () => { filter.app = "interview"; show("applications"); }), stat("Offers", n(j => j.stage === "offer"), "to decide on", () => { filter.app = "offer"; show("applications"); })),
    next.length ? h("div.stack", null, h("h2", null, "Coming up"), jobList(next, "")) : null,
    h("div.cols", null, h("div.card.stack", null, h("h2", null, "Where they stand"),
      live.length ? h("div.dots", { role: "img", "aria-label": "One square for each job" }, groups.flatMap(([g]) => inGroup(g).slice(0, 150).map(() => h("i.c-" + g)))) : h("p.soft", null, S.last_run ? "Nothing open yet." : "Your first check fills this in."),
      h("div.key", null, groups.map(([g, l]) => h("div", null, h("i.dot.c-" + g), l, h("b", null, String(inGroup(g).length)))))),
      h("div.card.stack", null, h("h2", null, "How far they got"), applied.length ? h("div.flow", null, [["Applied", 0], ["Test or later", 1], ["Interview", 2], ["Offer", 3]].map(([l, p]) => h("div", null, l, h("div.bar", null, h("i", { width: `${(100 * reached(p)) / applied.length}%` })), String(reached(p))))) : h("p.soft", null, "Nothing has been sent yet."))),
    h("div.stack", null, h("h2", null, "Best open matches"), jobList(jobs.filter(j => ["new", "ready", "held", "site"].includes(j.stage) && j.score !== null).sort((a, b) => b.score - a.score).slice(0, 5), jobs.length && !S.run.running ? h("span", null, "None of the adverts read so far fit your rules. ", h("button.plain", { onclick: () => { filter.open = "skipped"; show("openings"); } }, "See why each was skipped"), " or loosen a rule in My profile.") : "No matches yet."))];
}

// The AI fills in forms on employers' websites, in the person's own Chrome.
function webCard() {
  const w = S.web, s = n => (n === 1 ? "" : "s");
  if (w.running) return h("div.card.row.between.running", { id: "web" }, h("div.stack.tight", { style: "flex:1 1 320px" }, h("h3", null, w.total === 1 ? "Your AI is applying" : `Your AI is applying: ${Math.min(w.done + 1, w.total)} of ${w.total}`),
    h("div.row", null, h("span.spin"), w.step), h("p.small.soft", null, "It works in its own tabs in Chrome. Leave Chrome open and don't type in those tabs.")), act("Stop", async () => { await api("websites/stop", "POST"); toast("Stopping."); }));
  if (!w.todo && !w.error) return h("div", { id: "web" });
  return h("div.card.stack", { id: "web" }, h("div.stack.tight", null, h("h3", null, w.todo ? `Let your AI apply to ${w.todo} of these` : "Your AI stopped"), w.error ? h("p.warn", null, w.error) : null,
      w.can ? h("p.soft", null, "It opens each website in your Chrome, fills in the form from your facts, attaches your CV and submits it, without asking you about each one. It never signs in, pays or guesses: if a form asks something new, the question waits here for you.")
        : h("p.soft", null, "This needs Claude as your AI, with a subscription. You can choose it in Settings. Until then, open one, copy the message, attach the CV and apply.")),
    w.can && w.todo ? h("div.row", null, act(`Apply to ${w.todo} job${s(w.todo)} with my AI`, async still => { await api("websites", "POST"); if (still()) await load(); }, { main: true, busy: "Starting" }),
      h("a", { href: "https://chromewebstore.google.com/detail/claude/fcoeoabgfenejglbffodgkkbkcdhcgfn" }, "Needs the Claude extension in Chrome")) : null);
}
let typed = {}; // answers being typed, kept while the page redraws
function questionCard() {
  const open = S.web.questions.filter(q => !q.answer);
  if (!open.length) return null;
  const inputs = open.map(q => {
    const keep = e => (typed[q.id] = e.target.value), was = typed[q.id] || "";
    return field(q.question, q.options.length ? h("select", { onchange: keep }, h("option", { value: "" }, "Choose"), q.options.map(o => h("option", { value: o, selected: o === was }, o))) : h("input", { value: was, oninput: keep }));
  });
  const save = async () => {
    const done = Object.fromEntries(open.filter(q => (typed[q.id] || "").trim()).map(q => [q.id, typed[q.id]]));
    if (!Object.keys(done).length) throw new Error("Answer at least one first.");
    await api("form-answers", "PUT", done); typed = {};
  };
  return h("div.notice.stack", null, h("div.stack.tight", null, h("h2", null, open.length === 1 ? "One question for you" : `${open.length} questions for you`), h("p.small.soft", null, "Employers' forms asked these. Answer once: your AI uses the answers in every later form. You can change them in My profile. Never type a password, bank or identity number here.")), inputs,
    h("div.row", null, act("Save my answers", async still => { await save(); if (still()) await load(); toast("Saved."); }, { main: true })));
}

const yourPart = () => [h("h1", null, "Needs you"), questionCard(), webCard(), h("p.soft", null, "These wait for you or your AI. Your message and CV are ready. To apply yourself, open one, copy, attach, apply."), jobList(yours().sort((a, b) => b.score - a.score), "Nothing needs you right now.")];

function openings() {
  const tabs = [["fit", "Fits you", j => ["ready", "held", "site"].includes(j.stage) || (j.stage === "new" && j.score !== null)], ["unread", "Not read yet", j => j.stage === "new" && j.score === null], ["skipped", "Skipped", j => j.stage === "skipped"]];
  const on = filter.open || "fit", q = (filter.q || "").toLowerCase(), box = h("div");
  const draw = () => box.replaceChildren(jobList(jobs.filter(tabs.find(t => t[0] === on)[2]).filter(j => !filter.q || `${j.role} ${j.company} ${j.place}`.toLowerCase().includes(filter.q.toLowerCase())).sort((a, b) => (b.score ?? -1) - (a.score ?? -1)), "Nothing here."));
  draw();
  return [h("h1", null, "Openings"), h("div.tabs", null, tabs.map(([k, l, f]) => h("button", { "aria-pressed": String(k === on), onclick: () => { filter.open = k; load(); } }, `${l} ${jobs.filter(f).length}`))),
    h("input", { type: "search", placeholder: "Search role, company or place", "aria-label": "Search", value: q, oninput: e => { filter.q = e.target.value; draw(); } }), box];
}

function applications() {
  const all = jobs.filter(j => j.applied_at), on = filter.app || "all", tabs = ["all", "applied", "test", "interview", "offer", "rejected", "closed"];
  return [h("h1", null, "Applications"), h("div.tabs", null, tabs.map(k => h("button", { "aria-pressed": String(k === on), onclick: () => { filter.app = k; load(); } }, `${k === "all" ? "All" : STAGE[k]} ${all.filter(j => k === "all" || j.stage === k).length}`))),
    jobList(all.filter(j => on === "all" || j.stage === on).sort((a, b) => b.applied_at.localeCompare(a.applied_at)), "Nothing here yet.")];
}

const earlier = {}; // the wording before "Write it again", by job, until the app closes
const readable = c => c.problems.length ? c.problems.map(p => h("p.small.warn", null, p)) : h("p.small.soft", null, "A program can read your contact details, headings and dates.");
function cvSide(title, c, asks, goes) {
  const list = (label, items, kind) => items.length ? h("p.small" + (kind || ""), null, label + items.join(", ")) : null;
  return h("div.stack.tight", null, h("h3", null, title), goes ? h("p.small.soft", null, "This one goes with your application.") : null,
    asks ? [h("p", null, `Says ${c.found.length} of the ${asks} skills`), list("On it: ", c.found), list("You have it, but this CV doesn't say so: ", c.unsaid, ".warn"), list("Not on it: ", c.absent)] : null, readable(c));
}
function cvCheck(c) {
  return h("div.card.stack", null, h("h2", null, "CV check"), h("p.soft", null, "An employer's system may search your CV for the skills in the advert. Only add one if you really have it."),
    h("div.cols", null, c.made ? cvSide("Made for this job", c.made, c.asks, c.sends === "made") : null, c.own ? cvSide("Your own CV", c.own, c.asks, c.sends === "own") : null));
}

async function jobPage() {
  const j = await api("jobs/" + openId), from = at(), draftOf = "job" + j.id;
  const did = async (a, body, text) => { await api(`jobs/${j.id}/${a}`, "POST", body || {}); if (at() === from) await load(); if (text) toast(text); };
  const editable = ["ready", "held", "site"].includes(j.stage), applied = Boolean(j.applied_at);
  if (!editable) delete kept[draftOf];
  const typing = kept[draftOf], keep = () => { kept[draftOf] = { subject: subject.value, message: message.value }; };
  const subject = h("input", { value: (typing || j).subject, disabled: !editable, oninput: keep }), message = h("textarea", { rows: 13, value: (typing || j).message, disabled: !editable, oninput: keep });
  const save = async () => { if (editable && j.message) { await api(`jobs/${j.id}/edit`, "POST", { subject: subject.value, message: message.value }); delete kept[draftOf]; } };
  const write = async () => {
    await api(`jobs/${j.id}/prepare`, "POST", {});
    if (j.message) earlier[j.id] = kept[draftOf] || { subject: subject.value, message: message.value };
    delete kept[draftOf];
    if (at() === from) await load();
    toast(`Your application to ${j.company} is written.`);
  };
  const stage = h("select", { onchange: () => (dated.hidden = !["test", "interview"].includes(stage.value)) }, ["applied", "test", "interview", "offer", "rejected", "closed"].map(s => h("option", { value: s, selected: s === j.stage }, STAGE[s])));
  const date = h("input", { type: "date", value: when(j) ? j.deadline : "" }), dated = h("div", null, field("On which day, if you know it", date));
  dated.hidden = !["test", "interview"].includes(j.stage);
  const b = j.brief;
  const ul = (title, items) => items.length ? h("div.stack.tight", null, h("h3", null, title), h("ul", { style: "padding-left:20px" }, items.map(x => h("li", null, x)))) : null;
  return [h("div", null, h("button.plain", { style: "padding-left:0", onclick: () => show(applied ? "applications" : "openings") }, "Back")),
    h("div.stack.tight", null, h("h1", null, j.role), h("p", null, h("b", { style: "font-weight:500" }, j.company), " · ", [j.place, j.kind, j.posted && "posted " + fmt(j.posted), when(j) || (!applied && j.deadline && "closes " + fmt(j.deadline))].filter(Boolean).join(" · ")),
      h("div.row", null, tag(j), j.url ? h("a", { href: j.url }, `See it on ${j.source}`) : h("span.small.soft", null, j.source))),
    j.can_undo ? h("div.notice.row.between", null, h("span", null, `You marked this as “${STAGE[j.stage]}”.`), act("Undo", () => did("undo", null, "Undone."))) : null,
    j.note ? h("div.notice", null, j.note) : null, j.scam && !j.note.includes(j.scam) ? h("div.notice.warn", null, "Possible scam: " + j.scam) : null,
    h("div.card.stack.tight", null, j.score !== null ? h("h2", null, `${j.score} of 100`) : null, h("p", null, j.why || (applied || j.stage !== "new" ? "No score for this one." : "Not read yet.")), j.watch ? h("p.soft", null, j.watch) : null,
      j.missing.length ? h("p.small", null, "Not in your facts: " + j.missing.join(", ")) : null, j.demands.length ? h("p.small", null, "Also asks for: " + j.demands.join(", ")) : null),
    b ? h("div.card.stack", null, h("h2", null, "Interview brief"), h("p", null, b.company), ul("Check before you go", b.check), ul("Likely topics", b.topics), ul("Stories to tell", b.stories), ul("Questions to ask", b.questions)) : null,
    typing ? unsaved(() => delete kept[draftOf]) : null,
    j.message ? h("div.card.stack", null, h("h2", null, applied ? "What was sent" : "Your application"), field("Subject", subject), field("Message", message),
      h("div.row", null, j.has_cv ? act("Open the CV", () => api(`jobs/${j.id}/open-cv`, "POST"), { busy: "Opening" }) : null, j.has_cv ? act("Show the CV file", () => api(`jobs/${j.id}/show-cv`, "POST"), { busy: "Opening" }) : null,
        h("button", { type: "button", onclick: () => navigator.clipboard.writeText(message.value).then(() => toast("Message copied."), () => { message.select(); toast("Press Ctrl+C to copy."); }) }, "Copy message"),
        editable ? act("Save changes", async still => { await save(); if (still()) await load(); toast("Saved."); }) : null,
        editable && earlier[j.id] ? act("Use my earlier wording", async still => { const now = { subject: subject.value, message: message.value }; await api(`jobs/${j.id}/edit`, "POST", earlier[j.id]); earlier[j.id] = now; delete kept[draftOf]; if (still()) await load(); toast("Your earlier wording is back. Press the button again to swap."); }) : null)) : null,
    j.cv_check ? cvCheck(j.cv_check) : j.message && editable && j.has_cv && j.ad.length >= 200 ? h("div.card.row.between", null, h("span", { style: "flex:1 1 300px" }, "See which of the skills in this advert are on your CV."),
      act("Check my CV", async () => { await save(); await did("check-cv", null, `Your CV for ${j.company} is checked.`); }, { busy: "Checking, under a minute" })) : null,
    j.message && editable && j.blocked && j.stage !== "site" ? h("p.soft", null, "This can't be emailed: " + j.blocked) : null,
    h("div.row", null,
      j.message && editable && !j.blocked ? act(`Send to ${j.email}`, async () => { await save(); await did("send", null, "Sent."); }, { main: true, busy: "Sending" }) : null,
      j.by_ai ? act("Apply with my AI", async still => { await save(); await api(`jobs/${j.id}/by-ai`, "POST"); if (still()) await show("yours"); }, { main: true, busy: "Starting" }) : null,
      j.stage === "site" && j.url ? h("a.btn", { href: j.url, style: j.by_ai ? null : "background:var(--dark);color:var(--on-dark)" }, "Apply on their site") : null,
      ["new", "ready", "held", "site"].includes(j.stage) ? (j.message ? sure("Write it again", "Replace this message?", write, { busy: "Writing, about a minute" }) : act("Write my application", write, { main: true, busy: "Writing, about a minute" })) : null,
      ["new", "ready", "held", "site", "unclear"].includes(j.stage) ? act("I applied", async () => { if (kept[draftOf]) await save(); await did("applied"); }) : null, j.stage === "unclear" ? act("It wasn't sent", () => did("not-sent")) : null,
      ["new", "ready", "held", "site"].includes(j.stage) ? act("Not for me", () => did("skip"), { plain: true }) : null, j.stage === "skipped" ? act("Bring it back", () => did("restore")) : null,
      applied && !b ? act("Prepare an interview brief", () => did("brief", null, `Your interview brief for ${j.company} is ready.`), { busy: "Preparing, a few minutes" }) : null),
    applied ? h("div.card", null, h("div.stack", null, h("div.cols", null, field("Where it stands", stage), dated), h("div", null, act("Save", () => did("stage", { stage: stage.value, ...(dated.hidden ? {} : { date: date.value }) }, "Saved."))))) : null,
    applied ? h("div.card.stack", null, h("h2", null, "What happened"), timeline(j.history)) : null,
    j.form.filled && j.form.filled.length ? h("details.card", null, h("summary", null, "What your AI filled in"), h("div.stack.tight", { style: "padding-top:14px" }, j.form.confirmation ? h("p", null, `The website said: ${j.form.confirmation}`) : null,
      j.form.filled.map(x => h("p.small", null, h("span.soft", null, x.field + ": "), x.value)))) : null,
    h("div.stack", null, h("h2", null, "The advert"), h("pre.ad", null, j.ad || "This source gives only a title. Open the link to read the advert, then paste it under Add a job."))];
}

async function updates() {
  const all = await api("updates");
  return [h("h1", null, "Updates"), all.length ? h("div.list", null, all.map(u => h("div.item.two", null, h("div" + (u.kind === "problem" ? ".warn" : ""), null, u.text), h("div.row", null, h("span.small.soft", null, `${fmt(u.at)}, ${u.at.slice(11, 16)}`), u.job_id && jobs.some(j => j.id === u.job_id) ? h("button.plain", { onclick: () => show("job", u.job_id) }, "Open") : null)))) : h("div.card.empty", null, "Nothing yet."), all.length >= 200 ? h("p.small.soft", null, "These are the newest 200. Each job's page shows its whole story.") : null];
}

// ---------- flow ----------

const LEVEL = { applied: 1, test: 2, interview: 3, offer: 4 };
const NODES = [[["applied", "Applied"]], [["answered", "Answered"], ["unanswered", "No answer"]],
  [["interview", "Interview"], ["test", "Test only"], ["nointerview", "No interview"], ["waiting", "Still waiting"], ["quiet", "Quiet 30+ days"], ["ended", "Closed, no answer"]],
  [["offer", "Offer"], ["going", "In progress"], ["rejected", "Not selected"], ["missed", "Missed deadline"], ["withdrew", "I withdrew"], ["silent", "Went silent"], ["closed", "Closed"]],
  [["accepted", "I accepted"], ["deciding", "Deciding"], ["declined", "I declined"]]];
const ALWAYS = ["applied", "answered", "unanswered", "interview", "offer", "rejected"]; // the other boxes appear once something is in them

// The boxes one application passed through, left to right.
function flowPath(j) {
  const k = LEVEL[j.peak] || 1, o = j.outcome, no = j.stage === "rejected", days = (Date.now() - new Date(j.applied_at)) / 864e5;
  if (k === 1 && !no) return ["applied", "unanswered", o === "silent" || (j.stage !== "closed" && days > 30) ? "quiet" : j.stage === "closed" ? "ended" : "waiting"];
  const p = ["applied", "answered", k === 1 ? "nointerview" : k === 2 ? "test" : "interview"];
  if (no) return [...p, "rejected"];
  if (k === 4) return [...p, "offer", o === "hired" ? "accepted" : j.stage === "closed" ? "declined" : "deciding"];
  return [...p, { mine: "withdrew", missed: "missed", silent: "silent" }[o] || (j.stage === "closed" ? "closed" : "going")];
}

function draw(tag, props, ...kids) { // like h(), for the chart's shapes
  const el = document.createElementNS("http://www.w3.org/2000/svg", tag);
  for (const [k, v] of Object.entries(props)) k.startsWith("on") ? el.addEventListener(k.slice(2), v) : el.setAttribute(k, v);
  el.append(...kids);
  return el;
}

function flowChart(all, on, picked, choose) {
  const W = 1080, B = 140, k = Math.min(18, 300 / all.length), count = {}, links = {}, at = {};
  all.forEach(({ p }) => p.forEach((n, i) => { count[n] = (count[n] || 0) + 1; if (i) links[p[i - 1] + ">" + n] = (links[p[i - 1] + ">" + n] || 0) + 1; }));
  const cols = NODES.map(c => c.filter(([n]) => count[n] || ALWAYS.includes(n))).filter(c => c.length), gap = (W - NODES.length * B) / (NODES.length - 1);
  const tall = n => Math.max(48, (count[n] || 0) * k), total = c => c.reduce((a, [n]) => a + tall(n) + 16, -16), H = Math.max(...cols.map(total));
  cols.forEach((c, i) => { let y = (H - total(c)) / 2; c.forEach(([n]) => { at[n] = { x: i * (B + gap), y: y + 2, h: tall(n), in: 0, out: 0 }; y += tall(n) + 16; }); });
  const shapes = [];
  cols.slice(0, -1).forEach((c, i) => c.forEach(([a]) => cols[i + 1].forEach(([b]) => {
    const v = links[a + ">" + b]; if (!v) return;
    const A = at[a], Z = at[b], w = v * k, y1 = A.y + (A.h - count[a] * k) / 2 + A.out, y2 = Z.y + (Z.h - count[b] * k) / 2 + Z.in, x1 = A.x + B, x2 = Z.x, m = (x1 + x2) / 2;
    A.out += w; Z.in += w;
    shapes.push(draw("path", { class: "f-link" + (a === "offer" || b === "offer" ? " hot" : ""), d: `M${x1} ${y1}C${m} ${y1} ${m} ${y2} ${x2} ${y2}V${y2 + w}C${m} ${y2 + w} ${m} ${y1 + w} ${x1} ${y1 + w}Z` }));
  })));
  (picked || []).slice(1).forEach((b, i) => {
    const A = at[picked[i]], Z = at[b], x1 = A.x + B, x2 = Z.x, m = (x1 + x2) / 2, y1 = A.y + A.h / 2, y2 = Z.y + Z.h / 2;
    shapes.push(draw("path", { class: "f-line", d: `M${x1} ${y1}C${m} ${y1} ${m} ${y2} ${x2} ${y2}` }));
  });
  cols.flat().forEach(([n, label]) => {
    const p = at[n], c = count[n] || 0, pick = () => c && choose(n);
    shapes.push(draw("g", { class: "f-box" + (c ? "" : " none") + (n === "offer" && c ? " hot" : "") + (n === on || (picked || []).includes(n) ? " on" : ""), tabindex: c ? 0 : -1, role: "button", "aria-pressed": String(n === on), "aria-label": `${label}, ${c}`,
      onclick: pick, onkeydown: e => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); pick(); } } },
      draw("rect", { x: p.x + 2, y: p.y, width: B - 4, height: p.h, rx: 11 }),
      draw("text", { x: p.x + B / 2, y: p.y + p.h / 2 - 2, class: "f-n" }, String(c)), draw("text", { x: p.x + B / 2, y: p.y + p.h / 2 + 16 }, label)));
  });
  return draw("svg", { viewBox: `0 0 ${W} ${H + 4}`, class: "f-chart", role: "group", "aria-label": "Where your applications went" }, ...shapes);
}

const timeline = steps => h("ol.trail", null, steps.map(s => h("li", null, h("b", null, s.title), h("span.small.soft", null, fmt(s.date)), s.note ? h("span.small", null, s.note) : null)));

async function flowPage() {
  const all = jobs.filter(j => j.applied_at).map(j => ({ j, p: flowPath(j) })).sort((a, b) => a.j.company.localeCompare(b.j.company));
  if (!all.length) return [h("h1", null, "Flow"), h("div.card.empty", null, "Your applications will show here, from sent to answer.")];
  const one = all.find(x => x.j.id === filter.track), on = filter.flow || "", inBox = on ? all.filter(x => x.p.includes(on)) : [], label = on && NODES.flat().find(n => n[0] === on)[1];
  const answered = all.filter(x => x.p[1] === "answered").length, pick = id => { filter.track = id; load(); };
  return [h("h1", null, `${answered} of ${all.length} applications got an answer`), h("p.soft", null, "Automatic receipts don't count as an answer. Select a box to see which applications are in it."),
    h("div.card.f-scroll", null, flowChart(all, on, one?.p, n => { filter.flow = n === on ? "" : n; load(); })),
    inBox.length ? h("div.card.stack.tight", null, h("h2", null, `${label}: ${inBox.length}`), h("div.chips", null, inBox.map(({ j }) => h("button", { "aria-pressed": String(j.id === filter.track), onclick: () => pick(j.id) }, `${j.company}: ${j.role}`)))) : null,
    h("div.card.stack", null, h("h2", null, "Follow one application"),
      h("select", { "aria-label": "Application", onchange: e => pick(e.target.value) }, h("option", { value: "" }, "Choose an application"), all.map(({ j }) => h("option", { value: j.id, selected: j.id === filter.track }, `${j.company}: ${j.role}`))),
      one ? [timeline((await api("jobs/" + one.j.id)).history), h("div", null, h("button", { onclick: () => show("job", one.j.id) }, "Open this job"))] : null)];
}

// ---------- chat ----------

let draft = ""; // kept while moving between pages, so nothing typed or spoken is lost
let sending = ""; // the message the AI is reading now
function chatBox() {
  const box = h("textarea", { rows: 2, value: draft, placeholder: "For example: I had the interview at Lake Foods today, they'll answer next week", "aria-label": "Tell Job Desk what happened", oninput: e => (draft = e.target.value),
    onkeydown: e => { if (e.key === "Enter" && !e.shiftKey && !e.isComposing) { e.preventDefault(); if (!send.disabled) send.click(); } } });
  const send = act("Send", async () => {
    if (!box.value.trim()) throw new Error("Type or say something first.");
    if (sending) throw new Error("Wait for the answer to your last message first.");
    const here = () => ["overview", "chat"].includes(page);
    sending = box.value; draft = box.value = "";
    try {
      const answer = api("chat", "POST", { text: sending });
      answer.catch(() => {});
      if (page === "chat") { await load(); document.querySelector(".ask textarea")?.focus(); }
      await answer; sending = "";
    } catch (e) {
      draft = draft ? `${sending}\n${draft}` : sending; sending = "";
      if (here()) await load().catch(() => {});
      throw e;
    }
    if (!here()) return toast("Your message is answered. See Chat.");
    await show("chat"); document.querySelector(".ask textarea")?.focus();
  }, { main: true, busy: "Reading it" });
  if (sending) { send.disabled = true; send.replaceChildren(h("span.spin"), "Reading it"); }
  const speak = h("button.mic", { type: "button", title: "Speak", onclick: async () => { box.focus(); box.setSelectionRange(box.value.length, box.value.length); try { await api("voice", "POST"); } catch (e) { toast(e.message); } } }, h("img", { src: "/mic.svg", alt: "" }), "Speak");
  return h("div.card.stack.ask", null, box, h("div.row", null, send, speak));
}

async function chatPage() {
  const all = await api("chat"), last = all.length - 1;
  return [h("h1", null, "Chat"), h("p.soft", null, "Tell Job Desk what happened, in your own words. It updates your desk and shows you each change. You can also ask it about your applications."),
    all.length || sending ? h("div.talk", null, all.map((m, i) => h("div.said" + (m.who === "you" ? ".you" : ""), i === last ? { role: "status" } : null, h("p", null, m.text),
      m.changes.length ? h("ul.small", null, m.changes.map(c => h("li" + (c.startsWith("Not done") ? ".warn" : ""), null, c))) : null,
      m.can_undo ? h("div", null, act("Undo", async still => { await api(`chat/${m.id}/undo`, "POST"); if (still()) await load(); }, { plain: true })) : null)), sending ? h("div.said.you", null, h("p", null, sending)) : null) : h("div.card.stack.tight", null, h("h3", null, "You can say things like"),
        h("ul", { style: "padding-left:20px" }, ["Lake Foods called. I have an interview on 12 January.", "I applied to Example Bank for a data analyst job on their website.", "Never contact Example Stores.", "I finished a Power BI certificate, add it to my CV.", "Who hasn't answered me yet?"].map(x => h("li", null, x)))),
    chatBox()];
}

// Any picture the browser can open becomes one JPEG of a sensible size, which also drops hidden data such as where a photo was taken.
async function asJpeg(file) {
  let img; try { img = await createImageBitmap(file); } catch { throw new Error("That picture can't be opened. Try a screenshot of it."); }
  const k = Math.min(1, 2400 / Math.max(img.width, img.height)), c = h("canvas"); c.width = Math.round(img.width * k); c.height = Math.round(img.height * k);
  const x = c.getContext("2d"); x.fillStyle = "#fff"; x.fillRect(0, 0, c.width, c.height); x.drawImage(img, 0, 0, c.width, c.height);
  return new Promise(ok => c.toBlob(ok, "image/jpeg", 0.9));
}

function addPage() {
  const mine = kept.add ||= { url: "", text: "" };
  const url = h("input", { type: "url", placeholder: "https://", value: mine.url, oninput: () => (mine.url = url.value) }), text = h("textarea", { rows: 12, value: mine.text, oninput: () => (mine.text = text.value) });
  const picture = h("input", { type: "file", accept: "image/*" }), check = h("div");
  const read = async f => {
    if (!f) throw new Error("Choose a picture first.");
    const r = await api("read-picture", "POST", await asJpeg(f));
    text.value = mine.text = r.text;
    if (!text.isConnected) { if (page === "add") await load(); return toast("The picture is read. Check its words under Add a job."); }
    check.replaceChildren(h("div.notice", null, "Check the words against the picture before you add it, above all the email address."));
    text.scrollIntoView({ block: "center" });
  };
  const button = act("Read the picture", () => read(picture.files[0]), { busy: "Reading it, about a minute" });
  text.addEventListener("paste", e => {
    const f = [...e.clipboardData.files].find(x => x.type.startsWith("image/"));
    if (!f || button.disabled) return;
    e.preventDefault(); const d = new DataTransfer(); d.items.add(f); picture.files = d.files; button.click();
  });
  return [h("h1", null, "Add a job"), h("p.soft", null, "Found something on LinkedIn, WhatsApp or anywhere else? Add it here. It is scored against your rules and an application can be written for it."),
    h("div.card.stack", null, h("h2", null, "Is the advert a picture?"), field("Photo, poster or screenshot", picture, "Your AI copies the words into the box below. You can also press Ctrl+V in that box to paste a picture."), h("div.row", null, button)),
    h("div.card.stack", null, check, field("The advert's text", text), field("Its web address", url, "Optional if you pasted the text. Pages that need a sign-in can't be opened, so paste those."),
      h("div.row", null, act("Add it", async still => {
        const sent = { url: url.value, text: text.value }, r = await api("jobs", "POST", sent);
        if (mine.url === sent.url && mine.text === sent.text) delete kept.add;
        if (still()) await show("job", r.id); else toast("Your advert is added. It's under Openings.");
      }, { main: true, busy: "Reading it, about a minute" })))];
}

// A form's own copy of what is stored, with any part the person changed but hasn't saved put back in.
function mending(name, fresh) {
  const old = kept[name], now = structuredClone(fresh);
  if (old) for (const k in old.now) if (JSON.stringify(old.now[k]) !== JSON.stringify(old.was[k])) now[k] = old.now[k];
  kept[name] = { was: fresh, now };
  return now;
}
const changed = name => Boolean(kept[name]) && JSON.stringify(kept[name].now) !== JSON.stringify(kept[name].was);

async function profile() {
  const check = await api("cv-check"), f0 = await api("facts"), r0 = await api("rules"), qs = await api("questions"), answered = S.web.questions.filter(q => q.answer);
  const f = mending("facts", f0), r = mending("rules", { ...r0, about: r0.about || "", remote_regions: r0.remote_regions || [] });
  const saved = async (name, now) => { const sent = structuredClone(now); await api(name, "PUT", sent); kept[name] = { was: sent, now }; note.hidden = !changed("facts") && !changed("rules"); };
  const note = h("div", null, unsaved(() => { delete kept.facts; delete kept.rules; }));
  note.hidden = !changed("facts") && !changed("rules");
  return [h("h1", null, "My profile"), note, h("h2", null, "What I look for"), rulesForm(r), h("div", null, act("Save my rules", async () => { await saved("rules", r); toast("Saved. The next check uses them."); }, { main: true })),
    h("h2", null, "My facts"), factsForm(f), h("div.row", null, act("Save my facts", async () => { await saved("facts", f); toast("Saved."); }, { main: true }), act("See it as a CV", async () => { await saved("facts", f); await api("facts/preview", "POST"); }, { busy: "Opening" })),
    h("div.card.stack", null, h("h2", null, "Can an employer's system read your CV?"), h("p.soft", null, "Many employers use a program that reads CVs first. To compare skills, open a job with a written application."),
      h("div.cols", null, check.own ? cvSide("Your own CV", check.own) : null, cvSide("The one Job Desk makes", check.made))),
    h("details.card", null, h("summary", null, `My ${qs.length} answers`), h("div.stack", { style: "padding-top:14px" }, qs.map(q => { const t = h("textarea", { rows: 2, value: q.answer || "", onchange: () => api("answer", "POST", { id: q.id, answer: t.value }).then(() => toast("Saved."), e => toast(e.message)) }); return field(q.question, t); }),
      act("Rebuild my rules from these answers", async still => { await api("rules", "POST"); delete kept.rules; if (still()) await load(); toast("Your rules are rebuilt."); }, { busy: "Thinking, about a minute" }))),
    answered.length ? h("details.card", null, h("summary", null, `My answers for application forms (${answered.length})`), h("div.stack", { style: "padding-top:14px" }, answered.map(q => {
      const t = h("input", { value: q.answer, onchange: () => api("form-answers", "PUT", { [q.id]: t.value }).then(() => toast("Saved."), e => toast(e.message)) });
      return h("div.stack.tight", null, field(q.question, t), h("div", null, act("Forget this", async still => { await api("form-answers", "PUT", { [q.id]: null }); if (still()) await load(); }, { plain: true })));
    }))) : null];
}

function googleJobs(s) {
  const key = h("input", { type: "password", autocomplete: "off", placeholder: "Paste your key" });
  return h("div.card.stack", null, h("h2", null, "LinkedIn, Indeed and more, through Google"),
    h("p.soft", null, "Google collects adverts from LinkedIn, Indeed, Glassdoor and employers' sites. Job Desk can search them once a day with a free key from a service called JSearch. It never opens LinkedIn or uses your LinkedIn account."),
    s.sources.includes("google_jobs") ? h("div.row.between", null, h("p", null, "On. It is searched once a day."), sure("Turn off and remove the key", "Press again to remove it", async still => { await api("google-jobs", "DELETE"); if (still()) await load(); }))
      : [h("ol.soft", null, h("li", null, h("a", { href: "https://app.openwebninja.com/api/jsearch" }, "Open JSearch"), " and make a free account."), h("li", null, "Choose the Free plan: 200 searches a month, no card."), h("li", null, "Copy your API key and paste it here.")),
        field("JSearch key", key, "Kept in your computer's own password store. Only your job titles and your country or place are sent."),
        h("div", null, enter(key, act("Check the key and turn on", async still => { const r = await api("google-jobs", "POST", { key: key.value }); if (still()) await load(); toast(`The key works. A test search found ${r.found} jobs.`); })))]);
}

let saving = Promise.resolve();
function settings() {
  // Saved one after another and without redrawing the page, so nothing half typed is lost.
  const s = S.settings, set = c => (saving = saving.catch(() => {}).then(async () => (S.settings = await api("settings", "PUT", typeof c === "function" ? c() : c))));
  const put = (key, read = x => x) => async e => { const el = e.target; try { if (el.value && String(read(el.value)) !== String(S.settings[key])) await set({ [key]: read(el.value) }); } catch (x) { toast(x.message); } el.value = S.settings[key]; };
  const tick = (label, on, c, help) => h("label.check", null, h("input", { type: "checkbox", checked: on, onchange: e => { const box = e.target, v = box.checked; set(() => c(v)).catch(x => { box.checked = !v; toast(x.message); }); } }), h("span", null, label, help ? h("div.small.soft", null, help) : null));
  const erase = h("input", { placeholder: "Type ERASE" });
  return [h("h1", null, "Settings"),
    h("div.card.stack", null, h("h2", null, "Sending"), tick("Send applications and follow-ups automatically", s.auto_send, v => ({ auto_send: v }), "Turn this off to approve each one under Needs you."),
      h("div.cols", null, field("Most emails in one day", h("input", { type: "number", min: 1, max: 25, value: s.daily_limit, onchange: put("daily_limit", Number) })), field("Daily check at", h("input", { type: "time", value: s.daily_time, onblur: put("daily_time") })),
        field("Adverts to read in one check", h("input", { type: "number", min: 5, max: 200, value: s.max_checks, onchange: put("max_checks", Number) }), "More uses more of your AI plan."),
        field("CV to attach", h("select", { onchange: put("cv_mode") }, h("option", { value: "tailored", selected: s.cv_mode === "tailored" }, "A CV arranged for each job"), h("option", { value: "original", selected: s.cv_mode === "original" }, "Always my own PDF"))))),
    h("div.card.stack", null, h("h2", null, "Running"), tick("Also check when this window is closed", s.when_closed, v => ({ when_closed: v }), "Your computer starts the daily check by itself, and reads replies when they arrive. It must be on, and you must be signed in to it. If it was off at that time, the check runs later that day."),
      tick("Tell me when a new version is out", s.check_updates, v => ({ check_updates: v }), "Asks GitHub once a day. Nothing is installed by itself.")),
    h("div.card.stack", null, h("h2", null, "Where to look"), S.sources.filter(x => x.id !== "google_jobs").map(x => tick(x.name, s.sources.includes(x.id), v => ({ sources: v ? [...S.settings.sources.filter(y => y !== x.id), x.id] : S.settings.sources.filter(y => y !== x.id) }), x.about)),
      S.can_search ? tick("Also let my AI search the web", s.ai_search, v => ({ ai_search: v }), "Finds adverts on employers' own sites. Only your job titles and places are sent, and it uses more of your plan.") : h("p.small.soft", null, "Web search by AI needs a Claude or ChatGPT subscription.")),
    googleJobs(s),
    h("div.card.stack", null, h("h2", null, "Email"), s.mail.address ? h("div.row.between", null, h("p", null, "Connected: " + s.mail.address), sure("Disconnect", "Press again to disconnect", async still => { await api("mail", "DELETE"); if (still()) await load(); toast("Your email is disconnected."); })) : mailForm(load)),
    h("details.card", null, h("summary", null, "AI: " + (S.providers.find(p => p.id === s.provider.id) || {}).name), h("div", { style: "padding-top:14px" }, providerForm(load))),
    h("div.card.stack", null, h("h2", null, "Your data"), h("p.soft", null, "Everything is in one database on this computer."), h("div.row", null, act("Save a copy", async () => { const r = await api("export", "POST"); toast("Saved to " + r.path); })),
      field("Erase everything", erase), h("div", null, act("Erase", async () => { if (erase.value !== "ERASE") throw new Error("Type ERASE in capitals first."); await api("erase", "POST"); kept = {}; draft = ""; step = null; qAt = null; await load(); })))];
}

const PAGES = { overview: ["Overview", overview], chat: ["Chat", chatPage], yours: ["Needs you", yourPart], openings: ["Openings", openings], applications: ["Applications", applications], flow: ["Flow", flowPage], updates: ["Updates", updates], add: ["Add a job", addPage], profile: ["My profile", profile], settings: ["Settings", settings], job: [null, jobPage] };

// Keyboard and screen reader users start at the new page's title.
function toTitle() { const t = root.querySelector("h1"); if (t) { t.tabIndex = -1; t.focus({ preventScroll: true }); } }
// After the same page is drawn again, the button or box that was in use is found by its name.
const nameOf = e => e.tagName + (e.getAttribute("aria-label") || (e.closest("label") || e).textContent.replace(/\d+/g, ""));
const focusable = () => [...root.querySelectorAll("button,a,input,textarea,select,summary,[tabindex]")];

let shown = "", place = "", turn = 0;
async function load() {
  const n = ++turn, here = at(), moved = Boolean(place) && here !== place; // only the newest load may draw
  if (here !== place) { place = here; document.getElementById("toast").textContent = ""; }
  try {
    await saving.catch(() => {}); // so a setting that is still being saved isn't drawn with its old value
    const state = await api("state");
    if (n !== turn) return;
    S = state; paint();
    if (!S.settings.setup_done) return await setup(n, moved);
    const rows = await api("jobs");
    if (n !== turn) return;
    jobs = rows;
    const view = await PAGES[page][1]();
    if (n === turn) put(view);
  } catch (e) { if (n === turn) throw e; }
}

function put(view) {
  const key = page + openId, y = scrollY, was = document.activeElement, same = was && root.contains(was) && key === shown ? nameOf(was) : "";
  const nth = same ? focusable().filter(e => nameOf(e) === same).indexOf(was) : -1;
  root.replaceChildren(h("div.shell", null, h("nav", { "aria-label": "Pages" }, h("div.brand", null, h("img", { src: "/icon.svg", alt: "" }), h("span", null, "Job Desk"), look()),
    Object.entries(PAGES).filter(([, [l]]) => l).map(([k, [l]]) => h("button", { "aria-current": k === page ? "page" : null, onclick: () => show(k) }, l, k === "yours" && yours().length + asked() ? h("span.count", null, String(yours().length + asked())) : null)),
    h("div.end.small.soft", null, "Version " + S.version)), h("main", null, h("div.stack", null, view))));
  const nav = root.querySelector("nav"), on = nav.querySelector("[aria-current]"), a = nav.getBoundingClientRect(), b = on?.getBoundingClientRect();
  if (b) { nav.scrollLeft += b.left - a.left - (a.width - b.width) / 2; if (b.bottom > a.bottom) nav.scrollTop += b.bottom - a.bottom + 12; } // the current page is always in sight
  scrollTo(0, page === "chat" ? document.body.scrollHeight : key === shown ? y : 0);
  if (shown && key !== shown) toTitle(); else if (same) (focusable().filter(e => nameOf(e) === same)[nth] || root.querySelector("h1"))?.focus({ preventScroll: true });
  shown = key;
}

// Keep the Overview fresh while a check runs, without disturbing any page where someone may be typing.
setInterval(async () => {
  if (!S || !S.settings.setup_done || !["overview", "yours"].includes(page) || document.hidden) return;
  try {
    if (page === "yours") {
      if (!S.web.running) return;
      const now = await api("state"), more = now.web.done !== S.web.done || !now.web.running;
      S = now;
      if (more && !Object.values(typed).some(Boolean)) await load(); else document.getElementById("web")?.replaceWith(webCard());
      return;
    }
    const was = S.run.running, had = S.latest, now = await api("state");
    if (!was && !now.run.running && now.latest !== had && !draft && !sending) await load(); // an email arrived
    else if (now.run.running || was) { S = now; if (was && !now.run.running && !draft && !sending) await load(); else document.getElementById("run")?.replaceWith(runCard()); }
  } catch { /* the app is closing */ }
}, 2500);

load().catch(e => root.replaceChildren(h("div.setup", null, h("h1", null, "Job Desk couldn't start"), h("p", null, e.message))));
