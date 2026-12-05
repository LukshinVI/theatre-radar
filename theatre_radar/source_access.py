"""Fail-closed source policy. No real provider is currently authorized.

Activation requires a separately reviewed code change and endpoint-specific
permission. There is deliberately no command-line or environment override.
"""
from enum import Enum
from types import MappingProxyType


class Access(str, Enum):
    AWAITING_PERMISSION = "awaiting_permission"
    DISABLED = "disabled"


_STATES = MappingProxyType({
    "maly": Access.AWAITING_PERMISSION,
    "maly-ubs": Access.AWAITING_PERMISSION,
    "lenkom": Access.AWAITING_PERMISSION,
    "mos-widget": Access.AWAITING_PERMISSION,
    "vakhtangov": Access.AWAITING_PERMISSION,
    "bolshoi": Access.AWAITING_PERMISSION,
    "yandex": Access.AWAITING_PERMISSION,
    "ticketland": Access.AWAITING_PERMISSION,
    "afisha": Access.AWAITING_PERMISSION,
    "kassir": Access.DISABLED,
    "pro-culture": Access.DISABLED,
})


def state(source: str) -> Access:
    return _STATES.get(source, Access.DISABLED)


def states():
    return tuple(sorted(_STATES.items()))


def require_live_access(source: str) -> None:
    """Deny before creating a request, opening a connection or resolving DNS."""
    raise PermissionError("provider access not authorized: " + state(source).value)
