from dataclasses import dataclass
from pathlib import Path
import re
from typing import Any

import yaml
from a2a.types import AgentSkill


_ROUTE_SLUG_PATTERN = re.compile(r"[a-z0-9]+(?:-[a-z0-9]+)*\Z")
_AGENT_FIELDS = {"name", "description", "instructions", "skills"}
_REQUIRED_AGENT_FIELDS = {"name", "description", "instructions", "skills"}
_REQUIRED_SKILL_FIELDS = {"id", "name", "description", "tags"}


class _UniqueKeySafeLoader(yaml.SafeLoader):
    def construct_mapping(
        self,
        node: yaml.MappingNode,
        deep: bool = False,
    ) -> dict[Any, Any]:
        self.flatten_mapping(node)
        mapping: dict[Any, Any] = {}
        for key_node, value_node in node.value:
            key = self.construct_object(key_node, deep=deep)
            try:
                is_duplicate = key in mapping
            except TypeError as exc:
                raise yaml.constructor.ConstructorError(
                    "while constructing a mapping",
                    node.start_mark,
                    "found an unhashable key",
                    key_node.start_mark,
                ) from exc
            if is_duplicate:
                raise yaml.constructor.ConstructorError(
                    "while constructing a mapping",
                    node.start_mark,
                    f"found duplicate key {key!r}",
                    key_node.start_mark,
                )
            mapping[key] = self.construct_object(value_node, deep=deep)
        return mapping


class AgentConfigError(ValueError):
    """Raised when an agent YAML file is invalid."""


@dataclass(frozen=True)
class AgentConfig:
    slug: str
    name: str
    description: str
    instructions: str
    skills: tuple[AgentSkill, ...]


def load_agent_configs(agents_directory: Path) -> list[AgentConfig]:
    """Load and validate every YAML agent definition in a directory."""
    if not agents_directory.is_dir():
        raise AgentConfigError(
            f"Agent configuration directory does not exist: {agents_directory}"
        )

    config_paths = sorted(agents_directory.glob("*.yaml"))
    if not config_paths:
        raise AgentConfigError(
            f"No agent YAML files found in configuration directory: "
            f"{agents_directory}"
        )

    configs: list[AgentConfig] = []
    seen_names: dict[str, Path] = {}
    seen_slugs: dict[str, Path] = {}
    for path in config_paths:
        config = _load_agent_config(path)
        normalized_name = config.name.casefold()
        if normalized_name in seen_names:
            raise AgentConfigError(
                f"{path}: duplicate agent name {config.name!r}; already defined "
                f"in {seen_names[normalized_name]}"
            )
        seen_names[normalized_name] = path

        normalized_slug = config.slug.casefold()
        if normalized_slug in seen_slugs:
            raise AgentConfigError(
                f"{path}: duplicate agent route slug {config.slug!r}; already "
                f"defined in {seen_slugs[normalized_slug]}"
            )
        seen_slugs[normalized_slug] = path
        configs.append(config)

    return configs


def _load_agent_config(path: Path) -> AgentConfig:
    try:
        with path.open(encoding="utf-8") as config_file:
            raw_config = yaml.load(config_file, Loader=_UniqueKeySafeLoader)
    except (OSError, yaml.YAMLError) as exc:
        raise AgentConfigError(f"{path}: could not read agent YAML: {exc}") from exc

    if not isinstance(raw_config, dict):
        raise AgentConfigError(f"{path}: agent YAML must contain a mapping")
    if any(not isinstance(key, str) for key in raw_config):
        raise AgentConfigError(f"{path}: agent YAML keys must be strings")

    missing_fields = _REQUIRED_AGENT_FIELDS - raw_config.keys()
    if missing_fields:
        fields = ", ".join(sorted(missing_fields))
        raise AgentConfigError(f"{path}: missing required field(s): {fields}")

    unknown_fields = raw_config.keys() - _AGENT_FIELDS
    if unknown_fields:
        fields = ", ".join(sorted(unknown_fields))
        raise AgentConfigError(f"{path}: unknown field(s): {fields}")

    name = _required_string(raw_config, "name", path)
    description = _required_string(raw_config, "description", path)
    instructions = _required_string(raw_config, "instructions", path)
    skills = _load_skills(raw_config.get("skills", []), path)
    slug = path.stem
    if not _ROUTE_SLUG_PATTERN.fullmatch(slug):
        raise AgentConfigError(
            f"{path}: filename must be a lowercase URL slug "
            "(letters, digits, and single hyphens)"
        )

    return AgentConfig(
        slug=slug,
        name=name,
        description=description,
        instructions=instructions,
        skills=skills,
    )


def _load_skills(raw_skills: Any, path: Path) -> tuple[AgentSkill, ...]:
    if not isinstance(raw_skills, list):
        raise AgentConfigError(f"{path}: field 'skills' must be a list")
    if not raw_skills:
        raise AgentConfigError(f"{path}: field 'skills' must be a non-empty list")

    skills: list[AgentSkill] = []
    for index, raw_skill in enumerate(raw_skills):
        skill_location = f"{path}: skill at index {index}"
        if not isinstance(raw_skill, dict):
            raise AgentConfigError(f"{skill_location} must be a mapping")
        if any(not isinstance(key, str) for key in raw_skill):
            raise AgentConfigError(f"{skill_location} keys must be strings")

        missing_fields = _REQUIRED_SKILL_FIELDS - raw_skill.keys()
        if missing_fields:
            fields = ", ".join(sorted(missing_fields))
            raise AgentConfigError(
                f"{skill_location} is missing required field(s): {fields}"
            )

        for field in ("id", "name", "description"):
            value = raw_skill[field]
            if not isinstance(value, str) or not value.strip():
                raise AgentConfigError(
                    f"{skill_location}: required field {field!r} "
                    "must be a non-empty string"
                )

        skill_fields = AgentSkill.DESCRIPTOR.fields_by_name
        for field_name, field_value in raw_skill.items():
            field = skill_fields.get(field_name)
            if field is not None and field.is_repeated and not isinstance(
                field_value, list
            ):
                raise AgentConfigError(
                    f"{skill_location}: field {field_name!r} must be a list"
                )

        try:
            skills.append(AgentSkill(**raw_skill))
        except (TypeError, ValueError) as exc:
            raise AgentConfigError(
                f"{skill_location} is not a valid A2A AgentSkill: {exc}"
            ) from exc

    return tuple(skills)


def _required_string(config: dict[str, Any], field: str, path: Path) -> str:
    value = config[field]
    if not isinstance(value, str) or not value.strip():
        raise AgentConfigError(
            f"{path}: required field {field!r} must be a non-empty string"
        )
    return value.strip()


