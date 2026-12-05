"""Fixed two-identity transport; no caller-supplied destinations."""
from theatre_radar.telegram import _integer
from theatre_radar.telegram_http import TelegramHTTPS


class RoleTransport:
    def __init__(self, token, admin, recipient):
        if not _integer(admin, 1) or not _integer(recipient, 1) or admin == recipient:
            raise ValueError("invalid role identities")
        self._admin = TelegramHTTPS(token, admin)
        self._recipients = {admin: self._admin, recipient: TelegramHTTPS(token, recipient)}

    def __call__(self, method, params):
        if method in ("getUpdates", "answerCallbackQuery"):
            return self._admin(method, params)
        if method == "sendMessage" and isinstance(params, dict):
            owner = params.get("chat_id")
            if _integer(owner, 1) and owner in self._recipients:
                return self._recipients[owner](method, params)
        raise ValueError("role transport denied")
