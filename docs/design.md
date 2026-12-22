# Design

**Goal:** anyone can install one skill in Claude Code or Codex, be interviewed about their work, and receive a tailored CV in the format they choose.

**Flow:** set up → interview → approve the bank → tailor → choose the format → print and check.

**Approaches considered**

| Approach | Trade-off |
|---|---|
| One skill folder with a small Python tool (chosen) | Same in both tools, few things to install |
| Instructions only, the AI lays out each CV | Nothing to install, but the layout and checks vary each time |
| A web app | Easiest to click through, but needs hosting and holds other people's career data |

**Decisions**

- The Portfolio CV puts projects near the top, with previews beside them.
- One `cv.json` serves both formats, so switching needs no new interview.
- The tool, not the AI, checks IDs, approval, numbers, units, skills and page count.
- Career data lives in the user's folder, never in the skill folder.

**Not included:** cover letters, job search, Word export, languages other than English.
