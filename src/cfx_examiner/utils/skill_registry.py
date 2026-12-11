from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any

import yaml


@dataclass
class Skill:
    name: str
    description: str
    path: Path
    directory: Path
    metadata: dict[str, Any]


class SkillRegistry:
    def __init__(self, skills_root: str | Path):
        self.skills_root = Path(skills_root).resolve()
        self.skills: dict[str, Skill] = {}
        self.reload()

    def reload(self) -> None:
        self.skills.clear()

        if not self.skills_root.exists():
            return

        for skill_md in self.skills_root.glob("*/SKILL.md"):
            skill = self._load_skill(skill_md)
            if skill is not None:
                self.skills[skill.name] = skill

    def _load_skill(self, skill_md: Path) -> Skill | None:
        text = skill_md.read_text(encoding="utf-8")

        if not text.startswith("---"):
            return None

        parts = text.split("---", 2)
        if len(parts) < 3:
            return None

        metadata = yaml.safe_load(parts[1]) or {}

        name = metadata.get("name") or skill_md.parent.name
        description = metadata.get("description") or ""

        if not isinstance(name, str) or not isinstance(description, str):
            return None

        return Skill(
            name=name.strip(),
            description=description.strip()[:1024],
            path=skill_md,
            directory=skill_md.parent,
            metadata=metadata,
        )

    def build_system_prompt_section(self) -> str:
        if not self.skills:
            return ""

        lines = [
            "## Skills System",
            "You have access to project skills.",
            "A skill is a reusable instruction document.",
            "Use a skill when the user's task matches its description.",
            "Do not guess the full skill instructions from the description.",
            "When a skill is relevant, call read_skill(name) first, then follow the full SKILL.md.",
            "",
            "Available skills:",
        ]

        for skill in self.skills.values():
            lines.append(f"- {skill.name}: {skill.description}")
            lines.append(f"  Read with: read_skill(name='{skill.name}')")

        return "\n".join(lines)

    def read_skill(self, name: str) -> str:
        skill = self.skills.get(name)

        if skill is None:
            available = ", ".join(self.skills.keys())
            raise ValueError(f"Unknown skill: {name}. Available skills: {available}")

        return skill.path.read_text(encoding="utf-8")

    def read_skill_file(self, name: str, relative_path: str) -> str:
        skill = self.skills.get(name)

        if skill is None:
            available = ", ".join(self.skills.keys())
            raise ValueError(f"Unknown skill: {name}. Available skills: {available}")

        target = (skill.directory / relative_path).resolve()

        if not str(target).startswith(str(skill.directory.resolve())):
            raise ValueError("Invalid skill file path")

        if not target.exists() or not target.is_file():
            raise FileNotFoundError(str(target))

        return target.read_text(encoding="utf-8")
