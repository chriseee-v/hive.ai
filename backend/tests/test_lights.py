import asyncio

from app import lights


def test_disconnect_closes_connected_light_without_reconnecting(monkeypatch):
    class FakeClient:
        is_connected = True

    class FakeLight:
        client = FakeClient()

        async def disconnect(self):
            self.client.is_connected = False

    light = FakeLight()
    monkeypatch.setattr(lights, "_light", light)
    monkeypatch.setattr(lights, "_reactive_proc", None)
    monkeypatch.setattr(lights, "_submit", lambda coro, timeout: asyncio.run(coro))

    result = lights.apply({"op": "disconnect"})

    assert result == {"ok": True, "connected": False, "reactive": False}
    assert light.client.is_connected is False
    assert lights._light is None


def test_disconnect_when_idle_does_not_attempt_a_connection(monkeypatch):
    monkeypatch.setattr(lights, "_light", None)
    monkeypatch.setattr(lights, "_reactive_proc", None)
    monkeypatch.setattr(lights, "_get_light", lambda: (_ for _ in ()).throw(AssertionError("unexpected connect")))

    result = lights.apply({"op": "disconnect"})

    assert result == {"ok": True, "connected": False, "reactive": False}
