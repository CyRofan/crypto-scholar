"""Check the repository's shared skill entry points without starting a model."""

import os
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


class SkillEntries(unittest.TestCase):
    def test_shared_project_instructions(self):
        entry = (ROOT / "CLAUDE.md").read_text(encoding="utf-8")
        self.assertEqual(entry.strip(), "@AGENTS.md")
        instructions = (ROOT / "AGENTS.md").read_text(encoding="utf-8")
        for name in ("crypto-scholar", "crypto-verify"):
            self.assertIn(f"](.agents/skills/{name}/SKILL.md)", instructions)

    def test_scholar_discovery_metadata(self):
        skill = ROOT / ".agents/skills/crypto-scholar/SKILL.md"
        metadata = skill.read_text(encoding="utf-8").split("---", 2)[1]
        self.assertNotRegex(metadata, r"(?mi)^disable-model-invocation:\s*true")
        description = re.search(r"(?m)^description: (.+)$", metadata)
        self.assertIsNotNone(description)
        for intent in ("启动", "密码学研究", "候选", "继续", "crypto-verify"):
            self.assertIn(intent, description.group(1))

    def test_shared_project_skills(self):
        source = ROOT / ".agents" / "skills"
        names = {p.parent.name for p in source.glob("*/SKILL.md")}
        self.assertTrue({"crypto-scholar", "crypto-verify"} <= names)
        for name in sorted(names):
            with self.subTest(skill=name):
                alias = ROOT / ".claude" / "skills" / name
                self.assertTrue(alias.is_symlink(), f"Missing directory symlink: {alias}")
                self.assertFalse(Path(os.readlink(alias)).is_absolute())
                self.assertEqual(alias.resolve(strict=True), source / name)
                skill = alias / "SKILL.md"
                self.assertTrue(skill.samefile(source / name / "SKILL.md"))
                body = skill.read_text(encoding="utf-8")
                self.assertIn(f"name: {name}", body.split("---", 2)[1].splitlines())
                for link in re.findall(r"\]\((\.\./[^)#]+)", body):
                    target = (alias / link).resolve(strict=True)
                    self.assertTrue(target.is_relative_to(ROOT))
                    self.assertTrue(target.is_file())
