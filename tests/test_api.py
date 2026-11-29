import sqlite3

import pytest
from fastapi.testclient import TestClient

from app import db
from app.api import app
from init_db import ROOT, seed_database


@pytest.fixture
def client(tmp_path, monkeypatch):
    database_path = tmp_path / "test.db"
    monkeypatch.setattr(db, "DATABASE_PATH", database_path)
    schema = (ROOT / "database" / "schema.sql").read_text(encoding="utf-8")
    with sqlite3.connect(database_path) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(schema)
        seed_database(connection)
    with TestClient(app) as test_client:
        yield test_client


def test_booking_can_be_cancelled_and_seat_rebooked(client):
    booking = client.get("/bookings", params={"limit": 1}).json()[0]

    response = client.delete(f"/bookings/{booking['id']}")
    assert response.status_code == 204
    assert client.get(f"/bookings/{booking['id']}").json()["status"] == "cancelled"

    response = client.post(
        "/bookings",
        json={
            "screening_id": booking["screening_id"],
            "seat_id": booking["seat_id"],
            "customer_name": "Новый зритель",
        },
    )
    assert response.status_code == 201
    assert response.json()["status"] == "confirmed"


def test_booking_rejects_occupied_and_wrong_hall_seats(client):
    screening = client.get("/screenings", params={"hall_id": 1, "date": "2026-12-01"}).json()[0]
    screening_id = screening["id"]
    hall_seats = client.get("/halls/1/seats").json()
    available_seat = hall_seats[-1]["id"]

    payload = {
        "screening_id": screening_id,
        "seat_id": available_seat,
        "customer_name": "Тест",
    }
    assert client.post("/bookings", json=payload).status_code == 201
    assert client.post("/bookings", json=payload).status_code == 409

    other_hall_seat = client.get("/halls/2/seats").json()[0]["id"]
    wrong_hall_payload = {**payload, "seat_id": other_hall_seat}
    response = client.post("/bookings", json=wrong_hall_payload)
    assert response.status_code == 422


def test_movie_hall_and_screening_crud(client):
    movie_response = client.post(
        "/movies",
        json={
            "title": "API test movie",
            "duration_min": 100,
            "genre": "drama",
            "age_rating": "12+",
        },
    )
    assert movie_response.status_code == 201
    movie_id = movie_response.json()["id"]
    assert client.patch(f"/movies/{movie_id}", json={"genre": "comedy"}).json()["genre"] == "comedy"

    hall_response = client.post("/halls", json={"name": "API test hall", "seat_count": 2})
    assert hall_response.status_code == 201
    hall = hall_response.json()
    assert hall["seat_count"] == 2

    screening_response = client.post(
        "/screenings",
        json={
            "movie_id": movie_id,
            "hall_id": hall["id"],
            "starts_at": "2026-12-01T10:00:00",
            "price": 1200,
        },
    )
    assert screening_response.status_code == 201
    screening_id = screening_response.json()["id"]
    assert (
        client.patch(f"/screenings/{screening_id}", json={"price": 1500}).json()["price"]
        == 1500
    )
    assert client.delete(f"/screenings/{screening_id}").status_code == 204
    assert client.delete(f"/halls/{hall['id']}").status_code == 204
    assert client.delete(f"/movies/{movie_id}").status_code == 204


def test_deleting_entities_with_history_is_rejected(client):
    booking = client.get("/bookings", params={"limit": 1}).json()[0]
    assert client.delete(f"/screenings/{booking['screening_id']}").status_code == 409
    assert client.delete(f"/movies/{booking['movie_id']}").status_code == 409
    assert client.delete(f"/halls/{booking['hall_id']}").status_code == 409


def test_monthly_movie_statistics(client):
    response = client.get("/stats/movies/1", params={"month": "2026-12"})

    assert response.status_code == 200
    data = response.json()
    assert data["month"] == "2026-12"
    assert data["screenings_count"] > 0
    assert data["tickets_sold"] > 0
    assert data["revenue"] > 0

    assert client.get("/stats/movies/1", params={"month": "2026-13"}).status_code == 422
