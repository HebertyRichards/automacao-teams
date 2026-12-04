"""POST to Teams through Power Automate flows.

Each flow uses the trigger "When a Teams webhook request is received":
- channel: posts an Adaptive Card in the channel.
- DM: sends an Adaptive Card to one person, addressed by Teams email.
- deploy: posts the deploy card; falls back to the channel when not set.

Best-effort (BR-012): no method raises. A failure is logged and returned to
the caller. Logs never carry the webhook URL nor the recipient email.
"""

import enum

import requests


class Delivery(enum.Enum):
    """Outcome of a DM. SKIPPED is not an error: nothing was attempted."""
    SENT = "sent"
    SKIPPED = "skipped"
    FAILED = "failed"


class TeamsClient:
    def __init__(self, channel_webhook: str, dm_webhook: str = "",
                 deploy_webhook: str = ""):
        self.channel_webhook = channel_webhook
        self.dm_webhook = dm_webhook
        self.deploy_webhook = deploy_webhook

    @staticmethod
    def _post(url: str, payload: dict) -> bool:
        # str() of a requests exception holds the URL, so only the class is logged.
        try:
            resp = requests.post(url, json=payload, timeout=20)
        except requests.RequestException as exc:
            print(f"Teams POST failed: {type(exc).__name__}")
            return False
        if resp.status_code >= 400:
            print(f"Teams POST failed: HTTP {resp.status_code}")
            return False
        return True

    def post_channel(self, card: dict) -> bool:
        if not self.channel_webhook:
            print("TEAMS_CHANNEL_WEBHOOK is not set; channel card not posted.")
            return False
        return self._post(self.channel_webhook, {"card": card})

    def post_dm(self, recipient_email: str, card: dict) -> Delivery:
        if not self.dm_webhook:
            print("TEAMS_DM_WEBHOOK is not set; DM skipped.")
            return Delivery.SKIPPED
        if not recipient_email:
            print("No recipient email; DM skipped.")
            return Delivery.SKIPPED
        ok = self._post(self.dm_webhook, {"recipient": recipient_email, "card": card})
        return Delivery.SENT if ok else Delivery.FAILED

    def post_deploy(self, card: dict) -> bool:
        url = self.deploy_webhook or self.channel_webhook
        if not url:
            print("Neither TEAMS_DEPLOY_WEBHOOK nor TEAMS_CHANNEL_WEBHOOK is set; "
                  "deploy card not posted.")
            return False
        return self._post(url, {"card": card})
