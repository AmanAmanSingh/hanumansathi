from typing import Protocol
from uuid import UUID


class EntitlementService(Protocol):
    def allows(self, user_id: UUID, feature: str) -> bool: ...

    def remaining_usage(self, user_id: UUID, feature: str) -> int | None: ...
