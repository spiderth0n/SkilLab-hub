"""SkilLab-hub: convert, catalogue, version and lint AI agent skills."""

__version__ = "0.1.0"

from .model import Skill, SkillError  # noqa: E402

__all__ = ["Skill", "SkillError", "__version__"]
