# Interview to CV

Turn an interview about your work into a tailored CV or resume. A skill for **Claude Code** and **Codex**: it interviews you about your work, saves the facts you approve, tailors a CV to a job posting and prints it in the format you choose.

| Achievement CV | Portfolio CV |
|---|---|
| ![Achievement CV sample](skills/interview-to-cv/assets/sample-achievement.png) | ![Portfolio CV sample](skills/interview-to-cv/assets/sample-portfolio.png) |
| One page, led by results at work | Up to two pages, with project previews near the top |

The person, employers and figures in the samples are fictional.

## Install

You need Claude Code or Codex, Python 3.10 or newer, and Chrome or Edge.

1. Download this repository (**Code → Download ZIP**, then unzip) or clone it.
2. Open a terminal in the folder and run:

   ```
   python install.py
   ```

   On macOS and Linux the command may be `python3 install.py`. Add `--target claude` or `--target codex` to install for one tool only.
3. Optional: `python -m pip install pypdf` adds a check that application systems can read the PDF text and links.

Run the installer again to update the skill. It never touches your career files.

## Use

Open Claude Code or Codex in a folder where you want to keep your CV files, then type:

- Claude Code: `/interview-to-cv`
- Codex: `$interview-to-cv`

You can also just ask: "Interview me about my work and build my CV."

1. **Interview.** One question at a time. Stop whenever you like and continue later from the same folder.
2. **Approve.** You check every achievement. No CV is written before you approve.
3. **Tailor.** Paste a job posting. You see what matches and what is missing.
4. **Choose a format.** Achievement CV, Portfolio CV or both.
5. **Receive** a PDF, plus the text in Markdown for editing and job forms.

**No work experience yet?** It works for students and graduates too. The interview covers course projects, a thesis, volunteering and part-time jobs, and the CV puts projects and education first.

## What it checks

- Every experience bullet points to an achievement you approved.
- Every number in a bullet appears in that achievement's record, and percentages and time units match.
- Skills need evidence. Uncertain and confidential achievements are blocked.
- The CV stays within its page limit.

The checks compare numbers and listed skills in work experience. Project and education text is checked only by you. They do not notice a number moved to a different thing, such as 20 reports becoming 20 teams, and cannot judge whether a sentence is fair. You confirm the wording before printing, so read your CV before you send it.

## Privacy

Your files are saved in `career-workspace/` in the folder you work in, with a setting that tells Git to skip them. Anyone who can open that folder can read them, so avoid shared folders. What you type is processed by the AI service you use, under that service's terms. Leave out customer data and confidential employer details.

## Limits

- Printing uses your browser in the background. If the browser cannot start inside Codex's sandbox, the tool retries with the browser's own inner sandbox off, for this one local page.
- CV headings are in English.
- Write numbers the English way, such as 1,000.50. The European style 1.000,50 is not read correctly yet.
- Tested on Windows. macOS and Linux should work but have not been tested.
- The Achievement CV uses Calibri or Carlito where installed. Other fonts can change where lines break.

## Develop

`python -m unittest discover -s tests` runs the tests. `examples/sample-workspace` holds the fictional candidate.

MIT licence.
