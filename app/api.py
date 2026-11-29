from datetime import date, datetime
import sqlite3
from typing import Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Response, status
from pydantic import BaseModel, ConfigDict, Field

from app.db import get_db


app = FastAPI(
    title="Cinema API",
    description="REST API для фильмов, кинозалов, сеансов и бронирования билетов.",
    version="1.0.0",
)


class RequestModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class MovieCreate(RequestModel):
    title: str = Field(min_length=1, max_length=200)
    duration_min: int = Field(gt=0, le=600)
    genre: str = Field(min_length=1, max_length=100)
    age_rating: str = Field(min_length=1, max_length=10)


class MovieUpdate(RequestModel):
    title: str | None = Field(default=None, min_length=1, max_length=200)
    duration_min: int | None = Field(default=None, gt=0, le=600)
    genre: str | None = Field(default=None, min_length=1, max_length=100)
    age_rating: str | None = Field(default=None, min_length=1, max_length=10)


class HallCreate(RequestModel):
    name: str = Field(min_length=1, max_length=100)
    seat_count: int = Field(default=40, ge=1, le=500)


class HallUpdate(RequestModel):
    name: str | None = Field(default=None, min_length=1, max_length=100)


class ScreeningCreate(RequestModel):
    movie_id: int = Field(gt=0)
    hall_id: int = Field(gt=0)
    starts_at: datetime
    price: int = Field(ge=0)


class ScreeningUpdate(RequestModel):
    movie_id: int | None = Field(default=None, gt=0)
    hall_id: int | None = Field(default=None, gt=0)
    starts_at: datetime | None = None
    price: int | None = Field(default=None, ge=0)


class BookingCreate(RequestModel):
    screening_id: int = Field(gt=0)
    seat_id: int = Field(gt=0)
    customer_name: str = Field(min_length=1, max_length=200)


class BookingUpdate(RequestModel):
    seat_id: int | None = Field(default=None, gt=0)
    customer_name: str | None = Field(default=None, min_length=1, max_length=200)


def fetch_one(
    connection: sqlite3.Connection, query: str, parameters: tuple = ()
) -> sqlite3.Row:
    row = connection.execute(query, parameters).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Resource not found")
    return row


def ensure_entity_exists(
    connection: sqlite3.Connection, table: str, entity_id: int
) -> None:
    row = connection.execute(
        f"SELECT id FROM {table} WHERE id = ?", (entity_id,)
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail=f"{table[:-1].capitalize()} not found")


def ensure_datetime_is_naive(value: datetime) -> None:
    if value.tzinfo is not None and value.utcoffset() is not None:
        raise HTTPException(
            status_code=422,
            detail="starts_at must be a local datetime without timezone",
        )


def format_datetime(value: datetime) -> str:
    ensure_datetime_is_naive(value)
    return value.isoformat(timespec="minutes")


def translate_integrity_error(error: sqlite3.IntegrityError) -> None:
    message = str(error)
    if "seat_not_in_screening_hall" in message:
        raise HTTPException(
            status_code=422,
            detail="The seat does not belong to the screening hall",
        ) from error
    if "bookings.screening_id, bookings.seat_id" in message:
        raise HTTPException(status_code=409, detail="Seat is already booked") from error
    if "movies.title" in message:
        raise HTTPException(status_code=409, detail="Movie title already exists") from error
    if "halls.name" in message:
        raise HTTPException(status_code=409, detail="Hall name already exists") from error
    if "screenings.hall_id, screenings.starts_at" in message:
        raise HTTPException(
            status_code=409, detail="Hall already has a screening at this time"
        ) from error
    if "FOREIGN KEY constraint failed" in message:
        raise HTTPException(
            status_code=409, detail="Resource has dependent records"
        ) from error
    raise HTTPException(status_code=409, detail="Database constraint violation") from error


def movie_dict(row: sqlite3.Row) -> dict:
    return dict(row)


def hall_dict(connection: sqlite3.Connection, hall_id: int) -> dict:
    row = fetch_one(
        connection,
        """
        SELECT h.id, h.name, COUNT(s.id) AS seat_count
        FROM halls h
        LEFT JOIN seats s ON s.hall_id = h.id
        WHERE h.id = ?
        GROUP BY h.id, h.name
        """,
        (hall_id,),
    )
    return dict(row)


def screening_dict(connection: sqlite3.Connection, screening_id: int) -> dict:
    row = fetch_one(
        connection,
        """
        SELECT s.id, s.movie_id, m.title AS movie_title,
               s.hall_id, h.name AS hall_name, s.starts_at, s.price
        FROM screenings s
        JOIN movies m ON m.id = s.movie_id
        JOIN halls h ON h.id = s.hall_id
        WHERE s.id = ?
        """,
        (screening_id,),
    )
    return dict(row)


def booking_dict(connection: sqlite3.Connection, booking_id: int) -> dict:
    row = fetch_one(
        connection,
        """
        SELECT b.id, b.screening_id, s.movie_id, m.title AS movie_title,
               s.starts_at, s.hall_id, h.name AS hall_name,
               b.seat_id, se.seat_number, b.customer_name, b.status, b.created_at
        FROM bookings b
        JOIN screenings s ON s.id = b.screening_id
        JOIN movies m ON m.id = s.movie_id
        JOIN halls h ON h.id = s.hall_id
        JOIN seats se ON se.id = b.seat_id
        WHERE b.id = ?
        """,
        (booking_id,),
    )
    return dict(row)


@app.get("/health")
def health() -> dict:
    return {"status": "ok"}


@app.post("/movies", status_code=status.HTTP_201_CREATED)
def create_movie(
    payload: MovieCreate, connection: sqlite3.Connection = Depends(get_db)
) -> dict:
    try:
        cursor = connection.execute(
            """
            INSERT INTO movies (title, duration_min, genre, age_rating)
            VALUES (?, ?, ?, ?)
            """,
            (payload.title.strip(), payload.duration_min, payload.genre.strip(), payload.age_rating.strip()),
        )
    except sqlite3.IntegrityError as error:
        translate_integrity_error(error)
    return movie_dict(
        fetch_one(connection, "SELECT * FROM movies WHERE id = ?", (cursor.lastrowid,))
    )


@app.get("/movies")
def list_movies(connection: sqlite3.Connection = Depends(get_db)) -> list[dict]:
    rows = connection.execute("SELECT * FROM movies ORDER BY id").fetchall()
    return [movie_dict(row) for row in rows]


@app.get("/movies/{movie_id}")
def get_movie(movie_id: int, connection: sqlite3.Connection = Depends(get_db)) -> dict:
    return movie_dict(
        fetch_one(connection, "SELECT * FROM movies WHERE id = ?", (movie_id,))
    )


@app.patch("/movies/{movie_id}")
def update_movie(
    movie_id: int,
    payload: MovieUpdate,
    connection: sqlite3.Connection = Depends(get_db),
) -> dict:
    fetch_one(connection, "SELECT id FROM movies WHERE id = ?", (movie_id,))
    changes = payload.model_dump(exclude_unset=True)
    if not changes or any(value is None for value in changes.values()):
        raise HTTPException(status_code=422, detail="Provide non-null fields to update")
    if "title" in changes:
        changes["title"] = changes["title"].strip()
    for field in ("genre", "age_rating"):
        if field in changes:
            changes[field] = changes[field].strip()
    assignments = ", ".join(f"{field} = ?" for field in changes)
    try:
        connection.execute(
            f"UPDATE movies SET {assignments} WHERE id = ?",
            (*changes.values(), movie_id),
        )
    except sqlite3.IntegrityError as error:
        translate_integrity_error(error)
    return get_movie(movie_id, connection)


@app.delete("/movies/{movie_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_movie(movie_id: int, connection: sqlite3.Connection = Depends(get_db)) -> Response:
    fetch_one(connection, "SELECT id FROM movies WHERE id = ?", (movie_id,))
    try:
        connection.execute("DELETE FROM movies WHERE id = ?", (movie_id,))
    except sqlite3.IntegrityError as error:
        translate_integrity_error(error)
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post("/halls", status_code=status.HTTP_201_CREATED)
def create_hall(
    payload: HallCreate, connection: sqlite3.Connection = Depends(get_db)
) -> dict:
    try:
        cursor = connection.execute(
            "INSERT INTO halls (name) VALUES (?)", (payload.name.strip(),)
        )
    except sqlite3.IntegrityError as error:
        translate_integrity_error(error)
    hall_id = cursor.lastrowid
    connection.executemany(
        "INSERT INTO seats (hall_id, seat_number) VALUES (?, ?)",
        [(hall_id, number) for number in range(1, payload.seat_count + 1)],
    )
    return hall_dict(connection, hall_id)


@app.get("/halls")
def list_halls(connection: sqlite3.Connection = Depends(get_db)) -> list[dict]:
    rows = connection.execute(
        """
        SELECT h.id, h.name, COUNT(s.id) AS seat_count
        FROM halls h LEFT JOIN seats s ON s.hall_id = h.id
        GROUP BY h.id, h.name ORDER BY h.id
        """
    ).fetchall()
    return [dict(row) for row in rows]


@app.get("/halls/{hall_id}")
def get_hall(hall_id: int, connection: sqlite3.Connection = Depends(get_db)) -> dict:
    return hall_dict(connection, hall_id)


@app.get("/halls/{hall_id}/seats")
def list_hall_seats(
    hall_id: int, connection: sqlite3.Connection = Depends(get_db)
) -> list[dict]:
    fetch_one(connection, "SELECT id FROM halls WHERE id = ?", (hall_id,))
    rows = connection.execute(
        "SELECT id, hall_id, seat_number FROM seats WHERE hall_id = ? ORDER BY seat_number",
        (hall_id,),
    ).fetchall()
    return [dict(row) for row in rows]


@app.patch("/halls/{hall_id}")
def update_hall(
    hall_id: int,
    payload: HallUpdate,
    connection: sqlite3.Connection = Depends(get_db),
) -> dict:
    fetch_one(connection, "SELECT id FROM halls WHERE id = ?", (hall_id,))
    changes = payload.model_dump(exclude_unset=True)
    if not changes or any(value is None for value in changes.values()):
        raise HTTPException(status_code=422, detail="Provide non-null fields to update")
    try:
        connection.execute(
            "UPDATE halls SET name = ? WHERE id = ?",
            (changes["name"].strip(), hall_id),
        )
    except sqlite3.IntegrityError as error:
        translate_integrity_error(error)
    return hall_dict(connection, hall_id)


@app.delete("/halls/{hall_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_hall(hall_id: int, connection: sqlite3.Connection = Depends(get_db)) -> Response:
    fetch_one(connection, "SELECT id FROM halls WHERE id = ?", (hall_id,))
    has_screenings = connection.execute(
        "SELECT 1 FROM screenings WHERE hall_id = ? LIMIT 1", (hall_id,)
    ).fetchone()
    if has_screenings:
        raise HTTPException(
            status_code=409, detail="Hall has screenings and cannot be deleted"
        )
    connection.execute("DELETE FROM seats WHERE hall_id = ?", (hall_id,))
    connection.execute("DELETE FROM halls WHERE id = ?", (hall_id,))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post("/screenings", status_code=status.HTTP_201_CREATED)
def create_screening(
    payload: ScreeningCreate, connection: sqlite3.Connection = Depends(get_db)
) -> dict:
    ensure_entity_exists(connection, "movies", payload.movie_id)
    ensure_entity_exists(connection, "halls", payload.hall_id)
    starts_at = format_datetime(payload.starts_at)
    try:
        cursor = connection.execute(
            """
            INSERT INTO screenings (movie_id, hall_id, starts_at, price)
            VALUES (?, ?, ?, ?)
            """,
            (payload.movie_id, payload.hall_id, starts_at, payload.price),
        )
    except sqlite3.IntegrityError as error:
        translate_integrity_error(error)
    return screening_dict(connection, cursor.lastrowid)


@app.get("/screenings")
def list_screenings(
    movie_id: int | None = None,
    hall_id: int | None = None,
    screening_date: date | None = Query(default=None, alias="date"),
    connection: sqlite3.Connection = Depends(get_db),
) -> list[dict]:
    conditions = []
    parameters: list = []
    if movie_id is not None:
        conditions.append("s.movie_id = ?")
        parameters.append(movie_id)
    if hall_id is not None:
        conditions.append("s.hall_id = ?")
        parameters.append(hall_id)
    if screening_date is not None:
        conditions.append("substr(s.starts_at, 1, 10) = ?")
        parameters.append(screening_date.isoformat())
    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    rows = connection.execute(
        f"""
        SELECT s.id, s.movie_id, m.title AS movie_title,
               s.hall_id, h.name AS hall_name, s.starts_at, s.price
        FROM screenings s
        JOIN movies m ON m.id = s.movie_id
        JOIN halls h ON h.id = s.hall_id
        {where_clause}
        ORDER BY s.starts_at, s.hall_id
        """,
        parameters,
    ).fetchall()
    return [dict(row) for row in rows]


@app.get("/screenings/{screening_id}")
def get_screening(
    screening_id: int, connection: sqlite3.Connection = Depends(get_db)
) -> dict:
    return screening_dict(connection, screening_id)


@app.get("/screenings/{screening_id}/seats")
def list_screening_seats(
    screening_id: int, connection: sqlite3.Connection = Depends(get_db)
) -> list[dict]:
    screening = fetch_one(
        connection, "SELECT hall_id FROM screenings WHERE id = ?", (screening_id,)
    )
    rows = connection.execute(
        """
        SELECT se.id AS seat_id, se.seat_number,
               CASE WHEN b.id IS NULL THEN 1 ELSE 0 END AS available
        FROM seats se
        LEFT JOIN bookings b
          ON b.seat_id = se.id
         AND b.screening_id = ?
         AND b.status = 'confirmed'
        WHERE se.hall_id = ?
        ORDER BY se.seat_number
        """,
        (screening_id, screening["hall_id"]),
    ).fetchall()
    return [dict(row) for row in rows]


@app.patch("/screenings/{screening_id}")
def update_screening(
    screening_id: int,
    payload: ScreeningUpdate,
    connection: sqlite3.Connection = Depends(get_db),
) -> dict:
    fetch_one(connection, "SELECT id FROM screenings WHERE id = ?", (screening_id,))
    has_bookings = connection.execute(
        "SELECT 1 FROM bookings WHERE screening_id = ? LIMIT 1", (screening_id,)
    ).fetchone()
    if has_bookings:
        raise HTTPException(
            status_code=409,
            detail="Screening with booking history cannot be changed",
        )
    changes = payload.model_dump(exclude_unset=True)
    if not changes or any(value is None for value in changes.values()):
        raise HTTPException(status_code=422, detail="Provide non-null fields to update")
    for foreign_key in ("movie_id", "hall_id"):
        if foreign_key in changes:
            table = "movies" if foreign_key == "movie_id" else "halls"
            ensure_entity_exists(connection, table, changes[foreign_key])
    if "starts_at" in changes:
        changes["starts_at"] = format_datetime(changes["starts_at"])
    assignments = ", ".join(f"{field} = ?" for field in changes)
    try:
        connection.execute(
            f"UPDATE screenings SET {assignments} WHERE id = ?",
            (*changes.values(), screening_id),
        )
    except sqlite3.IntegrityError as error:
        translate_integrity_error(error)
    return screening_dict(connection, screening_id)


@app.delete("/screenings/{screening_id}", status_code=status.HTTP_204_NO_CONTENT)
def delete_screening(
    screening_id: int, connection: sqlite3.Connection = Depends(get_db)
) -> Response:
    fetch_one(connection, "SELECT id FROM screenings WHERE id = ?", (screening_id,))
    has_bookings = connection.execute(
        "SELECT 1 FROM bookings WHERE screening_id = ? LIMIT 1", (screening_id,)
    ).fetchone()
    if has_bookings:
        raise HTTPException(
            status_code=409, detail="Screening has booking history and cannot be deleted"
        )
    connection.execute("DELETE FROM screenings WHERE id = ?", (screening_id,))
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.post("/bookings", status_code=status.HTTP_201_CREATED)
def create_booking(
    payload: BookingCreate, connection: sqlite3.Connection = Depends(get_db)
) -> dict:
    fetch_one(
        connection, "SELECT id FROM screenings WHERE id = ?", (payload.screening_id,)
    )
    fetch_one(connection, "SELECT id FROM seats WHERE id = ?", (payload.seat_id,))
    try:
        cursor = connection.execute(
            """
            INSERT INTO bookings
                (screening_id, seat_id, customer_name, status, created_at)
            VALUES (?, ?, ?, 'confirmed', ?)
            """,
            (
                payload.screening_id,
                payload.seat_id,
                payload.customer_name.strip(),
                datetime.now().isoformat(timespec="seconds"),
            ),
        )
    except sqlite3.IntegrityError as error:
        translate_integrity_error(error)
    return booking_dict(connection, cursor.lastrowid)


@app.get("/bookings")
def list_bookings(
    screening_id: int | None = None,
    booking_status: Literal["confirmed", "cancelled"] | None = Query(
        default=None, alias="status"
    ),
    limit: int = Query(default=100, ge=1, le=500),
    offset: int = Query(default=0, ge=0),
    connection: sqlite3.Connection = Depends(get_db),
) -> list[dict]:
    conditions = []
    parameters: list = []
    if screening_id is not None:
        conditions.append("b.screening_id = ?")
        parameters.append(screening_id)
    if booking_status is not None:
        conditions.append("b.status = ?")
        parameters.append(booking_status)
    where_clause = f"WHERE {' AND '.join(conditions)}" if conditions else ""
    rows = connection.execute(
        f"""
        SELECT b.id, b.screening_id, s.movie_id, m.title AS movie_title,
               s.starts_at, s.hall_id, h.name AS hall_name,
               b.seat_id, se.seat_number, b.customer_name, b.status, b.created_at
        FROM bookings b
        JOIN screenings s ON s.id = b.screening_id
        JOIN movies m ON m.id = s.movie_id
        JOIN halls h ON h.id = s.hall_id
        JOIN seats se ON se.id = b.seat_id
        {where_clause}
        ORDER BY b.id LIMIT ? OFFSET ?
        """,
        (*parameters, limit, offset),
    ).fetchall()
    return [dict(row) for row in rows]


@app.get("/bookings/{booking_id}")
def get_booking(
    booking_id: int, connection: sqlite3.Connection = Depends(get_db)
) -> dict:
    return booking_dict(connection, booking_id)


@app.patch("/bookings/{booking_id}")
def update_booking(
    booking_id: int,
    payload: BookingUpdate,
    connection: sqlite3.Connection = Depends(get_db),
) -> dict:
    booking = fetch_one(
        connection, "SELECT status FROM bookings WHERE id = ?", (booking_id,)
    )
    if booking["status"] != "confirmed":
        raise HTTPException(status_code=409, detail="Cancelled booking cannot be updated")
    changes = payload.model_dump(exclude_unset=True)
    if not changes or any(value is None for value in changes.values()):
        raise HTTPException(status_code=422, detail="Provide non-null fields to update")
    if "customer_name" in changes:
        changes["customer_name"] = changes["customer_name"].strip()
    if "seat_id" in changes:
        seat = connection.execute(
            "SELECT hall_id FROM seats WHERE id = ?", (changes["seat_id"],)
        ).fetchone()
        if seat is None:
            raise HTTPException(status_code=404, detail="Seat not found")
        screening_hall = connection.execute(
            """
            SELECT s.hall_id
            FROM bookings b JOIN screenings s ON s.id = b.screening_id
            WHERE b.id = ?
            """,
            (booking_id,),
        ).fetchone()["hall_id"]
        if seat["hall_id"] != screening_hall:
            raise HTTPException(
                status_code=422,
                detail="The seat does not belong to the screening hall",
            )
    assignments = ", ".join(f"{field} = ?" for field in changes)
    try:
        connection.execute(
            f"UPDATE bookings SET {assignments} WHERE id = ?",
            (*changes.values(), booking_id),
        )
    except sqlite3.IntegrityError as error:
        translate_integrity_error(error)
    return booking_dict(connection, booking_id)


@app.delete("/bookings/{booking_id}", status_code=status.HTTP_204_NO_CONTENT)
def cancel_booking(
    booking_id: int, connection: sqlite3.Connection = Depends(get_db)
) -> Response:
    booking = fetch_one(
        connection, "SELECT id, status FROM bookings WHERE id = ?", (booking_id,)
    )
    if booking["status"] == "confirmed":
        connection.execute(
            "UPDATE bookings SET status = 'cancelled' WHERE id = ?", (booking_id,)
        )
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@app.get("/stats/movies/{movie_id}")
def get_monthly_movie_stats(
    movie_id: int,
    month: str = Query(pattern=r"^\d{4}-(0[1-9]|1[0-2])$"),
    connection: sqlite3.Connection = Depends(get_db),
) -> dict:
    try:
        month_start = datetime.strptime(month, "%Y-%m").date().replace(day=1)
    except ValueError as error:
        raise HTTPException(status_code=422, detail="month must use YYYY-MM format") from error
    next_month = (
        date(month_start.year + 1, 1, 1)
        if month_start.month == 12
        else date(month_start.year, month_start.month + 1, 1)
    )
    row = connection.execute(
        """
        SELECT m.id AS movie_id, m.title, ? AS month,
               COUNT(DISTINCT s.id) AS screenings_count,
               COUNT(b.id) AS tickets_sold,
               COALESCE(SUM(CASE WHEN b.id IS NULL THEN 0 ELSE s.price END), 0)
                   AS revenue
        FROM movies m
        LEFT JOIN screenings s
          ON s.movie_id = m.id
         AND s.starts_at >= ?
         AND s.starts_at < ?
        LEFT JOIN bookings b
          ON b.screening_id = s.id
         AND b.status = 'confirmed'
        WHERE m.id = ?
        GROUP BY m.id, m.title
        """,
        (month, month_start.isoformat(), next_month.isoformat(), movie_id),
    ).fetchone()
    if row is None:
        raise HTTPException(status_code=404, detail="Movie not found")
    return dict(row)
