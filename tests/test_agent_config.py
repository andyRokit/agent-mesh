import tempfile
import unittest
from pathlib import Path

from a2a.types import AgentSkill
import yaml

from agent_mesh.agent_config import AgentConfigError, load_agent_configs
from agent_mesh import server


AGENTS_DIRECTORY = (
    Path(__file__).resolve().parents[1] / "src" / "agent_mesh" / "agents"
)
VALID_SKILLS_YAML = (
    "skills:\n"
    "  - id: test-skill\n"
    "    name: Test Skill\n"
    "    description: A test skill.\n"
    "    tags: [test]\n"
)


class AgentConfigTest(unittest.TestCase):
    def test_loads_all_three_agent_configurations_and_builds_agents(self) -> None:
        configs = load_agent_configs(AGENTS_DIRECTORY)

        self.assertEqual(
            [config.slug for config in configs],
            ["director", "narrator", "story-architect"],
        )
        self.assertEqual(
            {config.name for config in configs},
            {"Director", "Story Architect", "Narrator"},
        )
        self.assertTrue(all(config.instructions.strip() for config in configs))
        self.assertEqual(
            {
                config.slug: [
                    (skill.id, skill.name, skill.description, list(skill.tags))
                    for skill in config.skills
                ]
                for config in configs
            },
            {
                "director": [
                    (
                        "story-direction",
                        "Story Direction",
                        "Oversees creative direction, evaluates story concepts "
                        "and guides the storytelling process.",
                        ["storytelling", "creative-direction", "story-evaluation"],
                    )
                ],
                "narrator": [
                    (
                        "narrative-writing",
                        "Narrative Writing",
                        "Transforms story concepts into engaging, immersive "
                        "narrative prose.",
                        ["storytelling", "prose", "scenes", "chapters"],
                    )
                ],
                "story-architect": [
                    (
                        "story-architecture",
                        "Story Architecture",
                        "Develops story concepts, characters, settings and plot "
                        "foundations.",
                        [
                            "storytelling",
                            "story-concepts",
                            "characters",
                            "worldbuilding",
                        ],
                    )
                ],
            },
        )

        hosted_agents = server.build_hosted_agents(configs, server.model)
        self.assertEqual(len(hosted_agents), 3)
        self.assertEqual(
            {hosted.agent.name for hosted in hosted_agents},
            {"Director", "Story Architect", "Narrator"},
        )
        self.assertEqual(
            {hosted.agent.description for hosted in hosted_agents},
            {config.description for config in configs},
        )
        self.assertTrue(
            all(
                isinstance(skill, AgentSkill)
                for hosted in hosted_agents
                for skill in hosted.agent_card.skills
            )
        )
        self.assertEqual(
            {
                hosted.config.slug: [
                    skill.id for skill in hosted.agent_card.skills
                ]
                for hosted in hosted_agents
            },
            {
                "director": ["story-direction"],
                "narrator": ["narrative-writing"],
                "story-architect": ["story-architecture"],
            },
        )

    def test_missing_required_fields_are_reported(self) -> None:
        cases = {
            "name": "description: A test agent.\ninstructions: Test prompt.\n",
            "description": "name: Test\ninstructions: Test prompt.\n",
            "instructions": "name: Test\ndescription: A test agent.\n",
        }
        for field, contents in cases.items():
            contents += VALID_SKILLS_YAML
            with self.subTest(field=field), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "incomplete.yaml"
                path.write_text(contents, encoding="utf-8")

                with self.assertRaisesRegex(
                    AgentConfigError,
                    f"missing required field\\(s\\): {field}",
                ):
                    load_agent_configs(Path(directory))

    def test_skills_are_required_and_non_empty(self) -> None:
        cases = {
            "missing": "name: Test\ndescription: Test agent.\ninstructions: Test prompt.\n",
            "empty": (
                "name: Test\ndescription: Test agent.\ninstructions: Test prompt.\n"
                "skills: []\n"
            ),
        }
        for case, contents in cases.items():
            with self.subTest(case=case), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "agent.yaml"
                path.write_text(contents, encoding="utf-8")
                message = (
                    "missing required field\\(s\\): skills"
                    if case == "missing"
                    else "field 'skills' must be a non-empty list"
                )
                with self.assertRaisesRegex(AgentConfigError, message):
                    load_agent_configs(Path(directory))

    def test_skill_required_fields_are_validated(self) -> None:
        for field in ("id", "name", "description", "tags"):
            skill = {
                "id": "test-skill",
                "name": "Test Skill",
                "description": "A test skill.",
                "tags": ["test"],
            }
            del skill[field]
            with self.subTest(field=field), tempfile.TemporaryDirectory() as directory:
                path = Path(directory) / "agent-with-skills.yaml"
                path.write_text(
                    yaml.safe_dump(
                        {
                            "name": "Test",
                            "description": "Test agent.",
                            "instructions": "Test prompt.",
                            "skills": [skill],
                        }
                    ),
                    encoding="utf-8",
                )

                with self.assertRaisesRegex(
                    AgentConfigError,
                    f"missing required field\\(s\\): {field}",
                ):
                    load_agent_configs(Path(directory))

    def test_skills_and_sdk_collection_fields_must_be_lists(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "agent-with-skills.yaml"
            path.write_text(
                "name: Test\ndescription: Test agent.\ninstructions: Test prompt.\n"
                "skills: {}\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(AgentConfigError, "field 'skills' must be a list"):
                load_agent_configs(Path(directory))

        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "agent-with-skills.yaml"
            path.write_text(
                "name: Test\ndescription: Test agent.\ninstructions: Test prompt.\n"
                "skills:\n  - id: test\n    name: Test\n    description: Test.\n"
                "    tags: test\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(AgentConfigError, "field 'tags' must be a list"):
                load_agent_configs(Path(directory))

    def test_invalid_yaml_is_reported_with_its_file(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "invalid.yaml"
            path.write_text("name: [not valid\n", encoding="utf-8")

            with self.assertRaisesRegex(AgentConfigError, "invalid.yaml"):
                load_agent_configs(Path(directory))

    def test_duplicate_yaml_fields_are_rejected(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "duplicate.yaml"
            path.write_text(
                "name: First\nname: Second\ndescription: Test.\n"
                "instructions: Test prompt.\n",
                encoding="utf-8",
            )

            with self.assertRaisesRegex(
                AgentConfigError,
                "found duplicate key 'name'",
            ):
                load_agent_configs(Path(directory))

    def test_duplicate_logical_names_are_rejected_case_insensitively(self) -> None:
        with tempfile.TemporaryDirectory() as directory:
            Path(directory, "first.yaml").write_text(
                "name: Example\ndescription: First.\ninstructions: First prompt.\n"
                + VALID_SKILLS_YAML,
                encoding="utf-8",
            )
            Path(directory, "second.yaml").write_text(
                "name: example\ndescription: Second.\ninstructions: Second prompt.\n"
                + VALID_SKILLS_YAML,
                encoding="utf-8",
            )

            with self.assertRaisesRegex(AgentConfigError, "duplicate agent name"):
                load_agent_configs(Path(directory))


if __name__ == "__main__":
    unittest.main()
