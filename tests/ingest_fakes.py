"""In-memory stores for ingestion tests. No AWS calls."""

from dataclasses import dataclass, field


@dataclass
class MemoryTenants:
    hashes: dict[str, str]

    def key_hash_for(self, tenant_id: str) -> str | None:
        return self.hashes.get(tenant_id)


@dataclass
class MemoryIdempotency:
    status: dict[str, str] = field(default_factory=dict)

    def reserve(self, tenant_id: str, event_id: str) -> str:
        key = f"{tenant_id}#{event_id}"
        current = self.status.get(key)
        if current is None:
            self.status[key] = "pending"
            return "new"
        return current

    def mark_accepted(self, tenant_id: str, event_id: str) -> None:
        self.status[f"{tenant_id}#{event_id}"] = "accepted"


@dataclass
class MemoryObjects:
    objects: dict[str, bytes] = field(default_factory=dict)

    def put_bytes(self, key: str, body: bytes) -> None:
        self.objects[key] = body


@dataclass
class MemoryQueue:
    messages: list[str] = field(default_factory=list)

    def send(self, body: str) -> None:
        self.messages.append(body)
