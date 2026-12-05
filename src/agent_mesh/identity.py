from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal

from a2a.types import AgentCard


@dataclass(frozen=True)
class ActorIdentity:
    type: Literal["human", "agent"]
    name: str | None = None

    @classmethod
    def human(cls) -> "ActorIdentity":
        return cls(type="human")

    @classmethod
    def agent(cls, agent_card: AgentCard) -> "ActorIdentity":
        return cls(type="agent", name=agent_card.name)

    @classmethod
    def from_metadata(cls, value: object) -> "ActorIdentity | None":
        if not isinstance(value, Mapping):
            return None

        actor_type = value.get("type")
        if actor_type == "human":
            return cls.human()
        if actor_type == "agent":
            name = value.get("name")
            if isinstance(name, str) and name.strip():
                return cls(type="agent", name=name)
        return None

    def to_metadata(self) -> dict[str, str]:
        if self.type == "human":
            return {"type": "human"}
        if self.name is None:
            raise ValueError("An agent identity requires a name.")
        return {"type": "agent", "name": self.name}


@dataclass(frozen=True)
class RequestProvenance:
    originator: ActorIdentity | None = None
    caller: ActorIdentity | None = None

    @classmethod
    def human_invocation(cls) -> "RequestProvenance":
        human = ActorIdentity.human()
        return cls(originator=human, caller=human)

    @classmethod
    def from_metadata(cls, metadata: object) -> "RequestProvenance":
        if not isinstance(metadata, Mapping):
            return cls()
        agent_mesh = metadata.get("agent_mesh")
        if not isinstance(agent_mesh, Mapping):
            return cls()
        return cls(
            originator=ActorIdentity.from_metadata(agent_mesh.get("originator")),
            caller=ActorIdentity.from_metadata(agent_mesh.get("caller")),
        )

    def with_agent_caller(self, agent_card: AgentCard) -> "RequestProvenance":
        return RequestProvenance(
            originator=self.originator,
            caller=ActorIdentity.agent(agent_card),
        )

    def to_metadata(self) -> dict[str, dict[str, dict[str, str]]]:
        agent_mesh: dict[str, dict[str, str]] = {}
        if self.originator is not None:
            agent_mesh["originator"] = self.originator.to_metadata()
        if self.caller is not None:
            agent_mesh["caller"] = self.caller.to_metadata()
        return {"agent_mesh": agent_mesh} if agent_mesh else {}


@dataclass(frozen=True)
class AgentExecutionDeps:
    provenance: RequestProvenance
