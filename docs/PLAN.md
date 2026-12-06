# AIDA HandsOff - AIDA X build plan

**One line:** AIDA HandsOff is an AI operations assistant. Files and e-mails come in, AI reads and checks them,
a person approves in one click, and the result lands in LogixEN / LogixNS, an e-mail or a Teams channel.

**Deadline:** build and test 3-7 Dec 2026 | Prompt Challenge 7 Dec 2:00 pm | Judging 8 Dec 2:00 pm (5 min + 2 min Q&A)
| Top 5 showcase 10 Dec.

---

## 1. What judges score, and how we answer each point

| Weight | Criterion | Our answer |
|---|---|---|
| 30% | Business impact | Three back-office jobs (Finance, Ship Management, Freight) on one platform. Money recovered from COSCO, faster crew jobs, earlier customer delay notices |
| 20% | ROI and efficiency | Live "hours saved / USD recovered / AI cost" counters on the home screen, computed from measured baselines |
| 15% | Build quality and responsible use | Working demo, human approval before anything is written or sent, staging tables, personal-data masking, audit log, AI cost log |
| 10% | Scalability | Each task is a pluggable "skill" (input -> AI read -> checks -> approval -> destination). A new task is configuration, not a new app. Usable by every Advantis BU that gets documents by e-mail |
| 5% | Presentation and evidence | 3 slides, one live workflow, a recorded backup video, baseline vs result numbers |
| +15% | Prompt Challenge (7 Dec) | Separate prep: a prompt template (context, task, constraints, output format) practised on our own extraction prompts |

---

## 2. The three tasks

### Task 1 - Commission compare (hero of the demo)
**Today:** Finance downloads the LogixEN commission report and the COSCO principal-system statement, and compares
them line by line in Excel. Slow, and underpaid commission is missed.

**AIDA:**
1. User uploads the **LogixEN report** and the **COSCO statement** (PDF or Excel) on one screen.
2. Claude reads both into the same structure (BL, vessel, voyage, TEU, freight, rate, commission). Excel files with
   known columns are read without AI.
3. AIDA matches by BL and voyage, and lists the differences:
   BL missing on the COSCO statement, wrong rate, wrong volume (TEU), underpaid, overpaid, BL not in LogixEN.
4. **Out of the box:**
   - AI explains *patterns*, not only lines, e.g. "all 14 BLs on voyage 045E paid at 2.0% instead of 2.5% - likely a
     rate-card setup issue at COSCO, not 14 separate errors".
   - Drafted claim e-mail to COSCO with the BL list attached (CSV/Excel). A person edits and approves it.
   - Claim tracker: claimed -> acknowledged -> recovered, so recovered USD is a real, growing number.
5. Output after approval: claim e-mail (.eml / sent from the user's mailbox), Excel reconciliation, claim record.

### Task 2 - Crew details from e-mail -> job in LogixNS
**Today:** Crew lists arrive by e-mail (Excel, PDF, scans, or typed in the e-mail body). Staff re-type every crew
member into LogixNS, create the job, then add the charges.

**AIDA:**
1. AIDA reads the mailbox (a shared mailbox such as aida-crew@..., or a forwarded e-mail).
2. Claude extracts the job details (vessel, port, ETA, sign-on/sign-off, principal) and every crew member
   (name, rank, nationality, passport no. and expiry, CDC / seaman's book no., sign on/off).
3. Results go to **AIDA staging (temp) tables**, never straight into LogixNS.
4. Checks: passport expired or expiring before sign-off, missing fields, duplicates, rank and nationality mapped to
   LogixNS master data (CFCrewRank, nationality list), crew already on another open job.
5. **Charges are proposed automatically** from the rate card, based on crew count and movement type
   (e.g. transport per crew, immigration per crew, agency fee per job).
6. User reviews: original e-mail / attachment on the left, extracted crew grid on the right, problems highlighted,
   proposed charges below. User edits and approves.
7. On approval AIDA creates: **job (SMJobHeader) + crew (SMJobPassengerDetails) + charges (SMJobCosting)** -
   preferably through the existing LogixNS API so all business rules still apply.
8. **Out of the box:** AIDA drafts the reply to the sender listing what is missing or wrong
   ("Crew 7 passport expired 12 Nov - please send the renewed passport").

**PDPA:** crew lists hold passport numbers, CDC numbers, dates of birth and nationality. For the competition we use
a synthetic / anonymised crew list only. The full privacy design is in **section 9**.

### Task 3 - Shipment tracking
**Today:** Staff check many carrier and airline websites by hand every day and tell customers late.

**AIDA:**
1. User uploads shipment numbers (container / BL / AWB) in Excel, or types one into Teams or the web page.
2. AIDA detects the carrier from the number (container prefix, AWB airline prefix) and calls **official tracking
   APIs** (a multi-carrier tracking aggregator, or 2-3 carrier APIs). No website scraping, no CAPTCHA bypass.
3. AIDA compares with the last check: ETA moved, status changed, delayed, no update for N days.
4. Output: tracking report (Excel), and a **Teams channel card**: "6 of 42 shipments changed since yesterday,
   2 delayed > 2 days".
5. **Out of the box:**
   - Ask in Teams: "@AIDA where is MSKU1234567?" and get the answer in the channel.
   - AI writes a plain-English customer delay notice per customer, for a person to approve and send.
   - Daily 7:00 am automatic run, so nobody has to start it.

---

## 3. One platform, not three tools

```
 E-mail / upload / Teams  ->  AIDA classifies  ->  skill runs  ->  result + suggested action  ->  person approves  ->  destination
                              (which task?)        (read, check,    (differences, problems,      (one click,           (LogixNS job,
                                                    compare)         drafted e-mail)              edits allowed)        COSCO e-mail,
                                                                                                                        Teams card, Excel)
```

Built on the Revenue Guardian stack: Python + FastAPI, Claude API module (structured outputs, cost log, masking),
SQL Server (AIDA schema for staging, jobs, audit), the same Claude Design look.

**Every job records:** who, when, what the AI proposed, what the person changed, what was written where.

---

## 4. Screens (wireframes)

1. **Home / inbox** - KPI tiles (waiting approval, USD to claim, hours saved, AI cost), list of jobs by task and status.
2. **Commission** - two upload boxes (LogixEN, COSCO), result: matched / differences / claim total, difference table,
   AI pattern notes, editable claim e-mail, Approve.
3. **Crew job review** - source e-mail and attachment (left), extracted job header and crew grid (right) with problem
   highlights, proposed charges, drafted reply, Approve -> job created (job number shown).
4. **Tracking** - upload or search, results table with ETA was / ETA now / change, Teams card preview, Approve to post.
5. **Impact** - ROI dashboard: jobs done, minutes saved (baseline x jobs), USD recovered, AI cost, accuracy
   (fields the user had to correct).

---

## 5. Day-by-day schedule

| Day | Work |
|---|---|
| Wed 3 Dec | Agree plan. Collect sample files. Measure baselines with the teams. Foundation: app, job store, upload, Claude module |
| Thu 4 Dec | Commission compare end to end (read both files, match, differences, AI patterns, claim e-mail, approve) |
| Fri 5 Dec | Crew: e-mail read -> staging tables -> review screen -> charges -> approve -> job created in LogixNS **test** DB |
| Sat 6 Dec | Tracking: API + change detection + Teams card + Excel report. Home and Impact dashboards. Claude Design pass |
| Sun 7 Dec | Morning: test on real/sample files, fix, record backup demo video, 3 slides. 2 pm Prompt Challenge |
| Mon 8 Dec | Rehearse, 2 pm judging |

If time runs short, cut in this order: Teams "ask" bot -> claim tracker -> drafted reply e-mails. Never cut: the
commission demo, approval step, and the ROI numbers.

---

## 6. Baselines to measure (needed for the 20% ROI score)

| Task | Measure | Who to ask |
|---|---|---|
| Commission | minutes per statement, statements per month, USD typically found/claimed per month | Finance |
| Crew | minutes to key one crew list + create job + charges, crew lists per month, typing errors found later | Ship management ops |
| Tracking | shipments checked per day, minutes per day, late customer notices per month | Freight / CS |

ROI = (baseline minutes - AIDA minutes) x volume x staff cost + USD recovered - AI cost.

---

## 7. 5-minute pitch outline

1. **Problem (45 s):** three teams, re-typing and comparing documents every day; baseline numbers.
2. **Live demo (2.5 min):** COSCO statement -> differences -> AI pattern -> approve claim e-mail. Then 30 s of a crew
   e-mail turning into a LogixNS job, and a Teams tracking alert.
3. **Impact (1 min):** hours saved, USD recovered, AI cost per job; human approval and PDPA safeguards.
4. **Scale (45 s):** any e-mail-driven back-office task becomes a new skill; next tasks across Advantis.

---

## 8. Open items

- Sample COSCO statement and matching LogixEN commission report (real or redacted).
- LogixNS test database (or API) where the demo is allowed to create jobs.
- Crew charge rate card: which charges apply per crew / per job.
- Tracking API: which one we can get a trial key for (aggregator vs carrier APIs).
- Teams: a channel where we can add an incoming webhook / workflow for the demo.
- Digital team OK on the AI set-up for crew personal data (synthetic data until then).
- Digital / legal: confirm the Anthropic contract terms (no training on API data, retention, zero-data-retention
  option) and review the one-page impact note (section 9).

---

## 9. Personal data (PDPA) - privacy by design

**Why it matters:** crew lists are personal data (passport no., CDC no., date of birth, nationality). Ops already
handles this data to arrange crew changes, and that has a lawful basis (contract / immigration requirements).
AIDA adds two new things, and the controls below are built around them:
1. **Sending data to an outside AI service.** Claude runs outside Sri Lanka, so this is a cross-border transfer to a
   third-party processor. It needs safeguards and a processor agreement, and the Digital team's OK (guide requirement).
2. **New copies of the data.** Staging tables, logs, screens and exported files are each another place it lives.

| Control | How AIDA does it |
|---|---|
| Read locally where possible | Excel / CSV crew lists are read with column mapping (like the commission files). **No personal data goes to Claude.** |
| Mask before AI | Crew details typed in an e-mail body: passport no., CDC no., date of birth, phone and e-mail are replaced with placeholders (`[PASSPORT_1]`) before Claude sees the text. Claude extracts the structure; AIDA puts the real values back locally |
| PDFs and scans need approval | They cannot be masked first, so they go to Claude only when `AIDA_ALLOW_CREW_TO_AI=1` (default **off**). Until Digital approves, a person keys them in on the review screen |
| Only what is needed | Only the fields the LogixNS job needs are extracted and stored |
| Short retention | Staging rows deleted once the job is created in LogixNS (the system of record). Rejected items deleted after 7 days. Uploaded files deleted with them |
| No personal data in logs | Audit and AI cost logs hold actions, counts and job ids only. Passport numbers shown as `****4521` everywhere except the approver's review screen |
| Access and approval | Only crew ops users can open the crew review screen. Nothing is written to LogixNS until a person approves |
| Paperwork | One-page impact note for Digital: what data, why, where it goes, how long it is kept, who can see it |

Commission and tracking data are business data (BLs, rates, containers), not personal data. Customer names in claim
and delay e-mails can be masked with the Revenue Guardian alias approach if Digital asks.

**For the demo:** synthetic crew lists only, so no approval is needed to present.
**For the pitch:** one slide on this design answers the likely Q&A question and supports the 15% build quality and
responsible use score.

*Not legal advice - the Digital / legal team confirms the final set-up before real crew data is used.*
