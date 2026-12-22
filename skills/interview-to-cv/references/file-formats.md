# File formats

Everything lives in `career-workspace/`. These templates replace the record template in section 8 of the playbook. Examples are fictional.

```
career-workspace/
  profile.json            approved facts: contact, roles, education, projects, skills
  achievement_bank.md     one record per achievement
  interview_notes.md      progress and open questions
  images/                 project previews
  applications/<company-role>/
    posting.md  cv.json   and the finished PDF and Markdown
```

## achievement_bank.md

```markdown
### A01 — Support satisfaction programme

**Role key:** brightdesk_analyst
**Evidence status:** approximate
**Approved:** yes, 2026-01-15
**Business context and baseline:** Customers were unhappy with slow escalations.
**Personal ownership:** Did the analysis and proposed the priorities. Team leads ran the coaching.
**Scope and data sources:** 120-agent operation; tickets and customer surveys.
**Methods and implementation:** SQL and Excel analysis of contact volume and dissatisfaction.
**Validation and limitations:** Before and after comparison, no control group.
**Results / adoption:** Satisfaction rose from approximately 78% to 88% within four months.
**Metrics:** +10 percentage points; survey respondents; monthly average.
**Source:** interview, 2026-01-15
**Confidentiality and claims to avoid:** Do not name the client.
**Candidate-approved CV bullet:** Helped raise customer satisfaction from approximately 78% to 88% within four months by prioritising coaching and process changes across a 120-agent operation.
**Open questions:** none
```

- Heading: `### ID — title`. IDs look like `A01`, stay unique, and never change.
- Required lines: Role key, Evidence status, Approved, Results, Source.
- **Evidence status** is one word. Usable on a CV: `documented`, `candidate-confirmed`, `approximate`, `derived`. Blocked: `uncertain`, `confidential`, `independent`. Portfolio work goes in `projects`, not here.
- **Numbers** on the CV must appear in Scope, Results, Metrics or the approved bullet, with the same unit: `10 percentage points` is not `10%`. A sentence that contains "omit" or "do not use" supplies no numbers.
- **Approximate numbers** stay approximate: if the record says "approximately 78%", the bullet needs "approximately" too.
- **Approved** is `yes, YYYY-MM-DD` or `no`, with nothing after it.
- **Tools** named in a bullet must appear in the record.
- If only part of an achievement is confidential, keep that part out of the four number fields and describe it under "claims to avoid".

## profile.json

```json
{
  "approved": "2026-01-15",
  "name": "Alex Novak",
  "location": "Amsterdam, Netherlands",
  "phone": "+31 6 0000 0000",
  "email": "alex@example.com",
  "paper": "A4",
  "links": [{"label": "LinkedIn", "url": "https://example.com/in/alex"}],
  "summary_facts": ["6+ years of experience"],
  "roles": [
    {"key": "brightdesk_analyst", "title": "Support Data Analyst", "employer": "Brightdesk",
     "about": "Multilingual customer support centre", "location": "Prague, Czechia", "dates": "Mar 2020 – Feb 2023"}
  ],
  "education": [{"degree": "BSc Economics", "school": "Example University", "location": "Prague, Czechia", "dates": "2016 – 2019"}],
  "projects": [
    {"id": "churn", "title": "Customer Churn Explorer", "subtitle": "Who leaves, and when", "stack": "Python, Power BI",
     "label": "Independent project, public data", "bullets": ["Built ..."],
     "link": {"label": "Live report", "url": "https://example.com/churn"}, "image": "images/churn.png"}
  ],
  "skills": {"SQL": ["A01"], "Python": ["churn"], "Statistics": ["education"]},
  "languages": [{"name": "Czech", "level": "native"}, {"name": "English", "level": "C1"}, {"name": "Dutch", "level": "A2"}],
  "work_rights": "EU citizen, no sponsorship needed in the Netherlands"
}
```

- `roles` and `education`: newest first. The CV prints them in this order. `roles` may be empty (`[]`) when there are projects.
- `details` in an education entry is an optional list of short lines, such as a thesis, a grade or relevant courses: `"details": ["Thesis: ...", "Courses: Statistics, Databases"]`. They always print.
- `paper`: `A4` or `Letter`.
- `summary_facts`: approved statements whose numbers the summary may use.
- `projects`: `label` says plainly what kind of work it was. `subtitle`, `stack`, `link` and `image` are optional. The Achievement CV prints the first two bullets, so put the best ones first. Images: PNG, JPG or WebP, landscape.
- `languages` and `work_rights` are optional and print at the end of the CV. Levels are A1 to C2 or native, as the user states them. `work_rights` is one short line; leave it empty if the user prefers.
- `skills`: every skill lists what proves it: an achievement ID, a project id or `"education"`. The record or project must mention the skill by name.

## cv.json

One content file serves both formats.

```json
{
  "headline": "Data Analyst | Customer Operations",
  "summary": "Data analyst with 6+ years of experience in ...",
  "roles": {
    "brightdesk_analyst": [
      {"aid": "A01", "title": "Customer satisfaction", "text": "Helped raise ..."},
      {"aid": "A02", "title": "Forecasting", "text": "Built ...", "portfolio_only": true}
    ]
  },
  "projects": ["churn"],
  "skills": {"Analysis": ["SQL", "Python"]},
  "hide_roles": []
}
```

- `title`: two to four words. The Portfolio CV prints it in bold; the Achievement CV leaves it out.
- `portfolio_only`: keeps a bullet off the one-page format.
- A role without bullets prints as a heading line. `hide_roles` removes a role; use it only when the user agrees.
- `early_career`: `true` prints projects and education before experience, in both formats, and lets the Achievement CV show three projects with all their bullets. See `early-career.md`.
- `projects`: ids, best first. Achievement prints up to two, Portfolio up to three.
