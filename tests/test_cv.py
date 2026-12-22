import copy
import json
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

REPO = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(REPO / "skills/interview-to-cv/scripts"))
import cv as tool  # noqa: E402

SAMPLE = REPO / "examples/sample-workspace"
F = tool.figures


class Figures(unittest.TestCase):
    def test_same_number_written_differently(self):
        self.assertEqual(F("8K"), F("8,000"))
        self.assertEqual(F("8 thousand"), F("8,000"))
        self.assertEqual(F("300–400K"), F("300K and 400K"))
        self.assertEqual(F("six hours"), F("6 hours"))
        self.assertEqual(F("from 78 to 88%"), F("78% then 88%"))
        self.assertEqual(F("20 percent"), F("20%"))

    def test_units_differ(self):
        self.assertNotEqual(F("10 percentage points"), F("10%"))
        self.assertNotEqual(F("20 agents"), F("20%"))
        self.assertNotEqual(F("12 years"), F("12 dashboards"))
        self.assertEqual(F("6+ years"), F("six years"))

    def test_names_are_not_figures(self):
        self.assertEqual(F("A01, B2B, GA4 and Q3"), set())

    def test_large_words_and_time(self):
        self.assertEqual(F("one million dollars"), F("1,000,000 dollars"))
        self.assertEqual(F("two hundred"), F("200"))
        self.assertEqual(F("45 minutes"), F("0.75 hours"))
        self.assertNotEqual(F("two hours"), F("two departments"))
        self.assertEqual(F("four-month"), F("four months"))

    def test_doubled_is_a_claim(self):
        self.assertTrue(F("doubled conversion"))


class Checks(unittest.TestCase):
    def setUp(self):
        self.profile, self.bank, problems = tool.load_workspace(SAMPLE)
        self.assertEqual(problems, [])
        self.cv = json.loads((SAMPLE / "applications/demo/cv.json").read_text(encoding="utf-8"))

    def problems(self, fmt="achievement"):
        return " ".join(tool.cv_problems(self.profile, self.bank, self.cv, fmt)[0])

    def first(self):
        return self.cv["roles"]["noordhaven_analyst"][0]

    def test_sample_passes(self):
        self.assertEqual(self.problems(), "")
        self.assertEqual(self.problems("portfolio"), "")
        self.assertEqual(tool.bank_problems(self.profile, self.bank), [])
        self.assertEqual(tool.profile_problems(self.profile, self.bank, SAMPLE), [])

    def test_invented_number(self):
        self.first()["text"] += " It saved 70%."
        self.assertIn("70%", self.problems())

    def test_invented_number_in_title_or_summary(self):
        self.first()["title"] = "99% faster"
        self.assertIn("99%", self.problems())
        self.cv["summary"] = "Analyst with 12 years of experience."
        self.assertIn("The summary prints 12", self.problems())

    def test_unapproved_and_blocked(self):
        self.bank["A03"].fields["approved"] = "no"
        self.bank["A05"].fields["evidence status"] = "confidential"
        text = self.problems()
        self.assertIn("not approved A03", text)
        self.assertIn('"confidential"', text)

    def test_wrong_role_unknown_id_and_tool(self):
        self.first()["aid"] = "A02"
        self.assertIn("belongs to the role", self.problems())
        self.first()["aid"] = "A99"
        self.assertIn("not in the achievement bank", self.problems())
        self.first().update(aid="A03", text="Automated reports in Streamlit.")
        self.assertIn("mentions Streamlit", self.problems())

    def test_approximate_stays_approximate(self):
        item = self.cv["roles"]["brightdesk_analyst"][1]
        item["text"] = "Helped raise satisfaction from 78% to 88% within four months."
        self.assertIn("as exact", self.problems())

    def test_maybe_counts_as_approximate(self):
        bank, _ = tool.parse_bank("### A01 — X\n**Results:** Rose to maybe 85%.\n")
        self.assertEqual(bank["A01"].rough_figures, F("85%"))

    def test_withdrawn_approval(self):
        self.bank["A03"].fields["approved"] = "yes but withdrawn"
        self.assertIn("not approved A03", self.problems())

    def test_skill_in_other_case_and_silent_evidence(self):
        self.cv["roles"]["noordhaven_analyst"][1]["text"] = "Used python on dashboards."
        self.assertIn("mentions Python", self.problems())
        self.profile["skills"]["Juggling"] = ["A03"]
        self.assertIn("Juggling is not mentioned", " ".join(tool.profile_problems(self.profile, self.bank, SAMPLE)))

    def test_markdown_matches_pdf_content(self):
        text = "Documented data limits"
        self.assertNotIn(text, tool.markdown(self.profile, self.cv, "achievement"))
        self.assertIn(text, tool.markdown(self.profile, self.cv, "portfolio"))

    def test_skill_needs_evidence(self):
        self.cv["skills"]["Cloud"] = ["Snowflake"]
        self.assertIn("Skill Snowflake", self.problems())

    def test_portfolio_needs_project(self):
        self.cv["projects"] = []
        self.assertIn("at least one project", self.problems("portfolio"))
        self.assertEqual(self.problems(), "")

    def test_portfolio_only_bullet(self):
        self.first()["portfolio_only"] = True
        docs = [tool.render(self.profile, self.cv, f, SAMPLE) for f in ("achievement", "portfolio")]
        self.assertNotIn("six hours", docs[0])
        self.assertIn("six hours", docs[1])

    def test_claims_to_avoid_give_no_numbers(self):
        bank, _ = tool.parse_bank("### A01 — X\n**Results:** Up 5%. Omit the 40% estimate.\n"
                                  "**Claims to avoid:** 77%\n")
        self.assertEqual(bank["A01"].figures, F("5%"))

    def test_languages_and_right_to_work(self):
        for fmt in tool.FORMATS:
            for text in (tool.render(self.profile, self.cv, fmt, SAMPLE), tool.markdown(self.profile, self.cv, fmt)):
                self.assertIn("English (C1)", text)
                self.assertIn("EU citizen", text)
        self.profile["languages"] = [{"name": "Dutch"}]
        self.assertIn('needs a "name" and a "level"', " ".join(tool.profile_problems(self.profile, self.bank, SAMPLE)))
        self.profile["languages"], self.profile["work_rights"] = [], ""
        for fmt in tool.FORMATS:
            self.assertNotIn("Languages", tool.render(self.profile, self.cv, fmt, SAMPLE))

    def test_text_is_escaped(self):
        profile = copy.deepcopy(self.profile)
        profile["name"] = "A & B <script>"
        self.assertNotIn("<script>", tool.render(profile, self.cv, "achievement", SAMPLE))


class EarlyCareer(unittest.TestCase):
    """No job yet: projects and education carry the CV."""

    def setUp(self):
        self.profile, self.bank, _ = tool.load_workspace(SAMPLE)
        self.cv = json.loads((SAMPLE / "applications/demo/cv.json").read_text(encoding="utf-8"))
        self.profile["roles"], self.bank, self.cv["roles"] = [], {}, {}
        self.cv["early_career"] = True
        self.cv["summary"] = "Economics graduate who builds clear reports from public data."
        self.profile["skills"] = {"Python": [self.profile["projects"][0]["id"]]}
        self.cv["skills"] = {"Tools": ["Python"]}
        self.profile["education"][0]["details"] = ["Thesis: survey of 85 students"]

    def problems(self):
        return (tool.bank_problems(self.profile, self.bank) + tool.profile_problems(self.profile, self.bank, SAMPLE)
                + tool.cv_problems(self.profile, self.bank, self.cv, "achievement")[0])

    def test_projects_are_enough(self):
        self.assertEqual(self.problems(), [])

    def test_nothing_at_all_is_refused(self):
        self.profile["projects"], self.cv["projects"], self.profile["skills"] = [], [], {}
        text = " ".join(self.problems())
        self.assertIn("no roles and no projects", text)
        self.assertIn("no experience bullets and no projects", text)

    def test_summary_figures_need_support(self):
        self.cv["summary"] = "Graduate who surveyed 85 students."
        self.assertEqual(self.problems(), [])
        self.cv["summary"] = "Graduate with 3 years of experience."
        self.assertIn("3 years", " ".join(self.problems()))

    def test_projects_and_education_come_first(self):
        self.profile["roles"] = [{"key": "cafe", "title": "Barista", "employer": "Cafe", "dates": "2025"}]
        for fmt in tool.FORMATS:
            for text in (tool.render(self.profile, self.cv, fmt, SAMPLE), tool.markdown(self.profile, self.cv, fmt)):
                self.assertLess(text.index("Thesis: survey"), text.index("Barista"))
                self.assertLess(text.index(self.profile["projects"][0]["title"]), text.index("Thesis: survey"))

    def test_no_empty_experience_heading(self):
        for fmt in tool.FORMATS:
            self.assertNotIn("Experience", tool.markdown(self.profile, self.cv, fmt))


class Files(unittest.TestCase):
    def test_init_keeps_existing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "w"
            self.assertEqual(tool.main(["init", str(ws)]), 0)
            (ws / "achievement_bank.md").write_text("mine", encoding="utf-8")
            tool.main(["init", str(ws)])
            (ws / ".gitignore").write_text("", encoding="utf-8")
            self.assertEqual(tool.main(["init", str(ws)]), 1)
            (ws / ".gitignore").write_text("*", encoding="utf-8")
            self.assertEqual((ws / "achievement_bank.md").read_text(encoding="utf-8"), "mine")
            self.assertIn("*", (ws / ".gitignore").read_text(encoding="utf-8"))

    @unittest.skipUnless(sys.platform == "win32", "Windows access lists")
    def test_init_leaves_windows_access_inherited(self):
        with tempfile.TemporaryDirectory(dir=REPO) as tmp:
            plain = Path(tmp) / "plain"
            plain.mkdir()
            tool.main(["init", str(Path(tmp) / "w")])
            rights = [subprocess.run(["icacls", str(p)], capture_output=True, text=True).stdout.replace(str(p), "")
                      .split("Successfully")[0].split() for p in (plain, Path(tmp) / "w")]
            self.assertEqual(rights[0], rights[1])

    def test_init_refuses_skill_folder(self):
        self.assertEqual(tool.main(["init", str(tool.SKILL / "data")]), 1)

    def test_installer(self):
        with tempfile.TemporaryDirectory() as tmp:
            run = [sys.executable, str(REPO / "install.py"), "--home", tmp]
            for _ in range(2):
                subprocess.run(run, capture_output=True)
            for folder in (".claude", ".agents"):
                self.assertTrue((Path(tmp) / folder / "skills/interview-to-cv/SKILL.md").is_file())
                python = (Path(tmp) / folder / "skills/interview-to-cv/python.txt").read_text(encoding="utf-8").strip()
                self.assertTrue(Path(python).is_file())
            other = Path(tmp) / ".agents/skills/interview-to-cv"
            shutil.rmtree(other)
            other.mkdir()
            (other / "mine.txt").write_text("x")
            subprocess.run(run, capture_output=True)
            self.assertTrue((other / "mine.txt").is_file())


@unittest.skipUnless(tool.browser(), "needs Chrome or Edge")
class Pdf(unittest.TestCase):
    def test_builds_both_formats(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "w"
            shutil.copytree(SAMPLE, ws)
            for fmt in tool.FORMATS:
                self.assertEqual(tool.main(["build", str(ws / "applications/demo"), "--format", fmt]), 0)

    def test_too_long_fails(self):
        with tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "w"
            shutil.copytree(SAMPLE, ws)
            path = ws / "applications/demo/cv.json"
            cv = json.loads(path.read_text(encoding="utf-8"))
            cv["roles"]["noordhaven_analyst"] *= 6
            path.write_text(json.dumps(cv), encoding="utf-8")
            self.assertEqual(tool.main(["build", str(path.parent), "--format", "achievement"]), 1)


if __name__ == "__main__":
    unittest.main()
