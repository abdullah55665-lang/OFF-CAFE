"""Who is acting, from where. Passed to every service call."""
from dataclasses import dataclass, field

from .models import AuthSession, Device, User


@dataclass
class Ctx:
    user: User | None
    session: AuthSession | None = None
    device: Device | None = None
    ip: str | None = None
    user_agent: str | None = None
    correlation_id: str | None = None
    extra: dict = field(default_factory=dict)

    @property
    def user_id(self) -> int | None:
        return self.user.id if self.user else None

    @property
    def device_id(self) -> int | None:
        return self.device.id if self.device else None

    @property
    def session_id(self) -> str | None:
        return self.session.id if self.session else None


SYSTEM = Ctx(user=None)
