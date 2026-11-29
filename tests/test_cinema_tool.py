import json
import builtins
import importlib
from unittest.mock import Mock

import httpx
import pytest

from app import agent
from app.agent import run_agent
from app.cinema_tool import (
    book_ticket_tool,
    cinema_api_tool,
    monthly_movie_stats_tool,
)
from main import format_contract


def test_tool_sends_allowed_operation_and_returns_contract(monkeypatch):
    request_mock = Mock(
        return_value=httpx.Response(
            200,
            json={
                "movie_id": 1,
                "title": "Северный ветер",
                "month": "2026-12",
                "screenings_count": 12,
                "tickets_sold": 50,
                "revenue": 50000,
            },
            request=httpx.Request("GET", "http://test/stats/movies/1"),
        )
    )
    monkeypatch.setattr("app.cinema_tool.httpx.request", request_mock)

    result = json.loads(
        monthly_movie_stats_tool.invoke(
            {
                "movie_id": 1,
                "month": "2026-12",
            }
        )
    )

    assert result["status"] == "success"
    assert result["data"]["tickets_sold"] == 50
    assert request_mock.call_args.args[0] == "GET"
    assert request_mock.call_args.args[1].endswith("/stats/movies/1")
    assert request_mock.call_args.kwargs["params"] == {"month": "2026-12"}


def test_tool_reports_api_errors_instead_of_success(monkeypatch):
    request_mock = Mock(
        side_effect=[
            httpx.Response(
                200,
                json=[{"seat_id": 888, "seat_number": 8, "available": 1}],
                request=httpx.Request("GET", "http://test/screenings/2/seats"),
            ),
            httpx.Response(
                409,
                json={"detail": "Seat is already booked"},
                request=httpx.Request("POST", "http://test/bookings"),
            ),
        ]
    )
    monkeypatch.setattr("app.cinema_tool.httpx.request", request_mock)

    result = json.loads(
        book_ticket_tool.invoke(
            {
                "screening_id": 2,
                "seat_number": 8,
                "customer_name": "Alex",
            }
        )
    )

    assert result["status"] == "error"
    assert result["errors"] == {
        "http_status": 409,
        "detail": "Seat is already booked",
    }
    assert request_mock.call_count == 2
    assert request_mock.call_args.args[0] == "POST"


def test_booking_resolves_user_seat_number_to_api_seat_id(monkeypatch):
    request_mock = Mock(
        side_effect=[
            httpx.Response(
                200,
                json=[{"seat_id": 240, "seat_number": 40, "available": 1}],
                request=httpx.Request("GET", "http://test/screenings/1/seats"),
            ),
            httpx.Response(
                201,
                json={"id": 21, "seat_id": 240, "status": "confirmed"},
                request=httpx.Request("POST", "http://test/bookings"),
            ),
        ]
    )
    monkeypatch.setattr("app.cinema_tool.httpx.request", request_mock)

    result = json.loads(
        book_ticket_tool.invoke(
            {
                "screening_id": 1,
                "seat_number": 40,
                "customer_name": "Alex",
            }
        )
    )

    assert result["status"] == "success"
    assert request_mock.call_args.args[0] == "POST"
    assert request_mock.call_args.kwargs["json"]["seat_id"] == 240


def test_booking_rejects_unavailable_seat_without_posting(monkeypatch):
    request_mock = Mock(
        return_value=httpx.Response(
            200,
            json=[{"seat_id": 1, "seat_number": 1, "available": 0}],
            request=httpx.Request("GET", "http://test/screenings/1/seats"),
        )
    )
    monkeypatch.setattr("app.cinema_tool.httpx.request", request_mock)

    result = json.loads(
        book_ticket_tool.invoke(
            {
                "screening_id": 1,
                "seat_number": 1,
                "customer_name": "Test",
            }
        )
    )

    assert result["status"] == "error"
    assert result["errors"]["http_status"] == 409
    assert request_mock.call_count == 1


@pytest.mark.parametrize(
    ("operation", "identifier"),
    [
        ("cancel_booking", {"booking_id": 1}),
        ("delete_movie", {"movie_id": 1}),
        ("delete_hall", {"hall_id": 1}),
        ("delete_screening", {"screening_id": 1}),
    ],
)
def test_delete_operations_are_blocked_before_http_request(
    monkeypatch, operation, identifier
):
    request_mock = Mock()
    monkeypatch.setattr("app.cinema_tool.httpx.request", request_mock)

    result = json.loads(
        cinema_api_tool.invoke({"operation": operation, **identifier})
    )

    assert result["status"] == "error"
    assert "DELETE запрещён" in result["errors"]
    assert request_mock.call_count == 0


def test_cli_response_uses_fixed_text_contract():
    response = format_contract(
        {
            "status": "success",
            "action": "Получить статистику",
            "data": {"tickets_sold": 12},
            "errors": None,
        }
    )

    assert response == (
        "Status: success\n"
        "Action: Получить статистику\n"
        'Data: {"tickets_sold": 12}\n'
        "Errors: null"
    )


def test_agent_returns_configuration_error_without_gigachat_credentials(monkeypatch):
    monkeypatch.setattr("app.agent.GIGACHAT_CREDENTIALS", "")

    result = run_agent("Покажи фильмы")

    assert result["status"] == "error"
    assert "GIGACHAT_CREDENTIALS" in result["errors"]


def test_agent_formats_gigachat_connection_errors(monkeypatch):
    class FailedExecutor:
        def invoke(self, inputs):
            raise httpx.ConnectError("TLS connection failed")

    monkeypatch.setattr("app.agent.GIGACHAT_CREDENTIALS", "test-credentials")
    monkeypatch.setattr("app.agent._build_executor", FailedExecutor)

    result = run_agent("Покажи фильмы")

    assert result["status"] == "error"
    assert result["action"] == "Вызвать GigaChat"
    assert "TLS connection failed" in result["errors"]


@pytest.mark.parametrize(
    ("value", "expected"),
    [
        ("1", True),
        ("true", True),
        ("yes", True),
        ("false", False),
        ("0", False),
    ],
)
def test_gigachat_ssl_verification_setting(monkeypatch, value, expected):
    gigachat_options = {}
    monkeypatch.setattr(agent, "GIGACHAT_CREDENTIALS", "test-credentials")
    monkeypatch.setenv("GIGACHAT_VERIFY_SSL_CERTS", value)
    monkeypatch.setattr(
        agent,
        "GigaChat",
        lambda **kwargs: gigachat_options.update(kwargs) or object(),
    )
    monkeypatch.setattr(agent, "create_tool_calling_agent", lambda *args: object())
    monkeypatch.setattr(agent, "AgentExecutor", lambda **kwargs: kwargs)

    agent._build_executor()

    assert gigachat_options["verify_ssl_certs"] is expected


def test_importing_main_does_not_import_or_call_agent(monkeypatch):
    import main

    original_import = builtins.__import__

    def reject_agent_import(name, *args, **kwargs):
        if name == "app.agent":
            raise AssertionError("main imported app.agent at module import time")
        return original_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", reject_agent_import)
    importlib.reload(main)
