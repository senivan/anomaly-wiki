import json
from unittest.mock import AsyncMock, MagicMock
import pytest
import publisher as publisher_module
from publisher import EventPublisher, NoopPublisher, connect_publisher


async def test_event_publisher_publishes_json_message():
    mock_exchange = AsyncMock()
    publisher = EventPublisher(mock_exchange)

    await publisher.publish("page.created", {"page_id": "abc-123", "slug": "test"})

    mock_exchange.publish.assert_called_once()
    call_args = mock_exchange.publish.call_args
    message = call_args.args[0]
    body = json.loads(message.body)
    assert body["page_id"] == "abc-123"
    routing_key = call_args.kwargs["routing_key"]
    assert routing_key == "page.created"


async def test_noop_publisher_does_not_raise():
    publisher = NoopPublisher()
    await publisher.publish("page.created", {"page_id": "abc-123"})


async def test_connect_publisher_retries_until_rabbitmq_is_available(monkeypatch):
    attempts = 0
    mock_exchange = MagicMock()
    mock_channel = AsyncMock()
    mock_channel.declare_exchange.return_value = mock_exchange
    mock_connection = AsyncMock()
    mock_connection.channel.return_value = mock_channel

    async def fake_connect_robust(_url: str):
        nonlocal attempts
        attempts += 1
        if attempts < 3:
            raise ConnectionRefusedError("not ready")
        return mock_connection

    async def fake_sleep(_seconds: int):
        return None

    monkeypatch.setattr(publisher_module.aio_pika, "connect_robust", fake_connect_robust)
    monkeypatch.setattr(publisher_module.asyncio, "sleep", fake_sleep)

    connection, publisher = await connect_publisher("amqp://guest:guest@rabbitmq/")

    assert attempts == 3
    assert connection is mock_connection
    assert isinstance(publisher, EventPublisher)
