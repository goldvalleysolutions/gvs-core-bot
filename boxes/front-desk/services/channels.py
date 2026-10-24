"""Channel adapters. Web chat is live; SMS and voice stay stubs.

No Twilio SDK and no phone credentials. Wire SMS/voice only after Mike's
10/29-30 review. The coordinator and ticket store do not change when a
later adapter is filled in.
"""

from __future__ import annotations

from typing import Any


class NormalizedMessage:
    def __init__(self, channel: str, text: str, sender: str = "") -> None:
        self.channel = channel
        self.text = text
        self.sender = sender


class ChannelAdapter:
    name = "base"

    def inbound(self, raw: dict[str, Any]) -> NormalizedMessage:
        raise NotImplementedError

    def outbound(self, ticket_event: dict[str, Any]) -> str:
        raise NotImplementedError


class WebChatAdapter(ChannelAdapter):
    """Typed web chat. The core UI already delivers the text to the agent."""

    name = "web_chat"

    def inbound(self, raw: dict[str, Any]) -> NormalizedMessage:
        return NormalizedMessage(
            channel=self.name,
            text=str(raw.get("text") or ""),
            sender=str(raw.get("sender") or "resident"),
        )

    def outbound(self, ticket_event: dict[str, Any]) -> str:
        return f"chat:{ticket_event.get('ticket_number') or ''}"


class SmsAdapter(ChannelAdapter):
    """Stub. Do not import Twilio. inbound/outbound record 'not wired'."""

    name = "sms"

    def inbound(self, raw: dict[str, Any]) -> NormalizedMessage:
        return NormalizedMessage(
            channel=self.name,
            text="(sms stub - not wired)",
            sender=str(raw.get("from") or ""),
        )

    def outbound(self, ticket_event: dict[str, Any]) -> str:
        return "sms_stub_not_wired"


class VoiceAdapter(ChannelAdapter):
    """Stub. No dial, gather, or voice provider."""

    name = "voice"

    def inbound(self, raw: dict[str, Any]) -> NormalizedMessage:
        return NormalizedMessage(
            channel=self.name,
            text="(voice stub - not wired)",
            sender=str(raw.get("from") or ""),
        )

    def outbound(self, ticket_event: dict[str, Any]) -> str:
        return "voice_stub_not_wired"
