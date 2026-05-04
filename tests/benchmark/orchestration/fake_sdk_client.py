"""SDKClient test double for orchestration tests."""

from __future__ import annotations

from typing import Any, Callable, Dict, Optional

from src.models.model_interface import SDKClient, SDKSession, SDKSessionPayload, SessionConfiguration


class FakeSDKSession(SDKSession):
    """Minimal SDKSession implementation for unit tests."""

    def __init__(self) -> None:
        self.sent_messages: list[str] = []
        self.sent_payloads: list[SDKSessionPayload] = []
        self.sent_only_payloads: list[SDKSessionPayload] = []
        self.abort_calls = 0

    async def send(self, payload: SDKSessionPayload) -> None:
        self.sent_only_payloads.append(payload)

    def on(self, handler: Callable[[Any], Any]) -> Callable[[], None]:
        del handler

        def _unsubscribe() -> None:
            return None

        return _unsubscribe

    async def send_message(self, message: str) -> None:
        self.sent_messages.append(message)

    async def receive_message(self) -> str:
        return "ok"

    async def abort(self) -> None:
        self.abort_calls += 1

    async def send_and_wait(self, payload: SDKSessionPayload) -> None:
        self.sent_payloads.append(payload)


class FakeSDKClient(SDKClient):
    """SDKClient fake that records session configuration for assertions."""

    def __init__(
        self,
        model_name: str,
        config: Optional[Dict[str, Any]] = None,
        client_id: str = "fake_client",
    ) -> None:
        super().__init__(model_name=model_name, config=config)
        self.client_id = client_id
        self._session: SDKSession | None = None
        self.session_configs: list[SessionConfiguration] = []

    def get_token_usage(self) -> Optional[Dict[str, int]]:
        return {"input_tokens": 0, "output_tokens": 0}

    async def create_session(self, session_cfg: SessionConfiguration) -> SDKSession | None:
        self.session_configs.append(session_cfg)
        self._session = FakeSDKSession()
        return self._session

    async def stop_session(self) -> None:
        if self._session is not None:
            await self._session.abort()
        self._session = None

    def get_session(self) -> SDKSession | None:
        return self._session

    @classmethod
    def list_available_clients(cls) -> list[str]:
        """Return available client identifiers for tests."""
        return ["fake_client"]

    @classmethod
    def build_client_registry(cls) -> dict[str, "FakeSDKClient"]:
        """Return a client registry compatible with ClientLoader.get_clients."""
        return {"fake_client": cls(model_name="fake-model", client_id="fake_client")}
