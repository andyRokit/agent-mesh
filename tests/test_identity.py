import unittest

from a2a.types import AgentCard

from agent_mesh.identity import ActorIdentity, RequestProvenance


class RequestProvenanceTest(unittest.TestCase):
    def test_agent_identity_comes_from_agent_card_name(self) -> None:
        card = AgentCard(name="Canonical Card Name")

        self.assertEqual(
            ActorIdentity.agent(card).to_metadata(),
            {"type": "agent", "name": "Canonical Card Name"},
        )

    def test_missing_or_malformed_metadata_is_unknown(self) -> None:
        for metadata in (
            None,
            [],
            {},
            {"agent_mesh": None},
            {"agent_mesh": {"originator": "human", "caller": {"type": "agent"}}},
        ):
            with self.subTest(metadata=metadata):
                self.assertEqual(
                    RequestProvenance.from_metadata(metadata),
                    RequestProvenance(),
                )

    def test_valid_parts_are_preserved_when_other_metadata_is_malformed(self) -> None:
        provenance = RequestProvenance.from_metadata(
            {
                "agent_mesh": {
                    "originator": {"type": "human"},
                    "caller": {"type": "agent", "name": ""},
                }
            }
        )

        self.assertEqual(
            provenance,
            RequestProvenance(originator=ActorIdentity.human()),
        )

    def test_nested_agent_call_only_changes_caller(self) -> None:
        director = AgentCard(name="Director")
        architect = AgentCard(name="Story Architect")
        original = RequestProvenance.human_invocation().with_agent_caller(director)

        self.assertEqual(
            original.with_agent_caller(architect),
            RequestProvenance(
                originator=ActorIdentity.human(),
                caller=ActorIdentity.agent(architect),
            ),
        )


if __name__ == "__main__":
    unittest.main()
