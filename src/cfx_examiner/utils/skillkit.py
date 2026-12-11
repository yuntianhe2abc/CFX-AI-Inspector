from pathlib import Path

from langchain_core.tools import tool

from cfx_examiner.utils.skill_registry import SkillRegistry


registry = SkillRegistry(Path("skills"))


@tool
def list_skills() -> str:
    """List all available project skills."""
    return registry.build_system_prompt_section()


@tool
def read_skill(name: str) -> str:
    """Read the full SKILL.md instructions for a skill by name."""
    return registry.read_skill(name)


@tool
def read_skill_file(name: str, relative_path: str) -> str:
    """Read an additional file inside a skill directory."""
    return registry.read_skill_file(name, relative_path)


@tool
def search_skills(query: str) -> str:
    """Search available skills by keyword."""
    q = query.lower()
    matched = []

    for skill in registry.skills.values():
        text = f"{skill.name}\n{skill.description}".lower()
        if any(token in text for token in q.split()):
            matched.append(f"- {skill.name}: {skill.description}")

    if not matched:
        return registry.build_system_prompt_section()

    return "\n".join(matched)
