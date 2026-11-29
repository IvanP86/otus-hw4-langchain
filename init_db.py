from datetime import datetime, timedelta
from pathlib import Path
import sqlite3


ROOT = Path(__file__).resolve().parent
DATABASE_PATH = ROOT / "data" / "cinema.db"
SEAT_COUNT_PER_HALL = 40
FIRST_SCREENING_DATE = datetime(2026, 12, 1)
DAY_COUNT = 62
SCREENING_TIMES = ("13:00", "19:00")

MOVIES = (
    ("Северный ветер", 112, "драма", "12+"),
    ("Город на воде", 98, "приключения", "6+"),
    ("Последний сигнал", 125, "триллер", "16+"),
    ("Лунная станция", 108, "фантастика", "12+"),
    ("Тайна старого маяка", 94, "детектив", "6+"),
    ("Дорога домой", 117, "драма", "12+"),
    ("Кот и комета", 86, "анимация", "0+"),
    ("Завтра в полночь", 103, "комедия", "12+"),
    ("Глубина", 131, "приключения", "16+"),
    ("Письма из прошлого", 109, "мелодрама", "12+"),
)


def seed_database(connection: sqlite3.Connection) -> None:
    connection.executemany(
        "INSERT OR IGNORE INTO halls (name) VALUES (?)",
        [(f"Зал {number}",) for number in range(1, 6)],
    )
    hall_ids = {
        name: hall_id
        for hall_id, name in connection.execute("SELECT id, name FROM halls")
    }

    connection.executemany(
        "INSERT OR IGNORE INTO seats (hall_id, seat_number) VALUES (?, ?)",
        [
            (hall_id, seat_number)
            for hall_id in hall_ids.values()
            for seat_number in range(1, SEAT_COUNT_PER_HALL + 1)
        ],
    )
    seat_ids = {
        (hall_id, seat_number): seat_id
        for seat_id, hall_id, seat_number in connection.execute(
            "SELECT id, hall_id, seat_number FROM seats"
        )
    }

    connection.executemany(
        """
        INSERT OR IGNORE INTO movies (title, duration_min, genre, age_rating)
        VALUES (?, ?, ?, ?)
        """,
        MOVIES,
    )
    movie_ids = {
        title: movie_id
        for movie_id, title in connection.execute("SELECT id, title FROM movies")
    }

    for day_index in range(DAY_COUNT):
        screening_date = FIRST_SCREENING_DATE + timedelta(days=day_index)
        for hall_number in range(1, 6):
            hall_id = hall_ids[f"Зал {hall_number}"]
            for slot_index, screening_time in enumerate(SCREENING_TIMES):
                movie = MOVIES[(day_index + hall_number + slot_index) % len(MOVIES)]
                title, _, _, _ = movie
                starts_at = datetime.strptime(
                    f"{screening_date:%Y-%m-%d} {screening_time}",
                    "%Y-%m-%d %H:%M",
                )
                price = 900 + ((day_index + hall_number + slot_index) % 6) * 100

                connection.execute(
                    """
                    INSERT OR IGNORE INTO screenings
                        (movie_id, hall_id, starts_at, price)
                    VALUES (?, ?, ?, ?)
                    """,
                    (
                        movie_ids[title],
                        hall_id,
                        starts_at.isoformat(timespec="minutes"),
                        price,
                    ),
                )
                screening_id = connection.execute(
                    "SELECT id FROM screenings WHERE hall_id = ? AND starts_at = ?",
                    (hall_id, starts_at.isoformat(timespec="minutes")),
                ).fetchone()[0]

                ticket_count = 3 + (
                    (day_index + hall_number + slot_index) % 6
                )
                created_at = (
                    starts_at - timedelta(days=2 + (day_index % 5))
                ).isoformat(timespec="seconds")
                for seat_number in range(1, ticket_count + 1):
                    connection.execute(
                        """
                        INSERT OR IGNORE INTO bookings
                            (screening_id, seat_id, customer_name, status, created_at)
                        VALUES (?, ?, ?, 'confirmed', ?)
                        """,
                        (
                            screening_id,
                            seat_ids[(hall_id, seat_number)],
                            f"Гость {seat_number}",
                            created_at,
                        ),
                    )


def main() -> None:
    DATABASE_PATH.parent.mkdir(parents=True, exist_ok=True)
    schema = (ROOT / "database" / "schema.sql").read_text(encoding="utf-8")

    with sqlite3.connect(DATABASE_PATH) as connection:
        connection.execute("PRAGMA foreign_keys = ON")
        connection.executescript(schema)
        seed_database(connection)

        halls = connection.execute("SELECT COUNT(*) FROM halls").fetchone()[0]
        seats = connection.execute("SELECT COUNT(*) FROM seats").fetchone()[0]
        movies = connection.execute("SELECT COUNT(*) FROM movies").fetchone()[0]
        screenings = connection.execute("SELECT COUNT(*) FROM screenings").fetchone()[0]
        bookings = connection.execute("SELECT COUNT(*) FROM bookings").fetchone()[0]

    print(f"База создана/обновлена: {DATABASE_PATH}")
    print(
        "Данные: "
        f"{halls} залов, {seats} мест, {movies} фильмов, "
        f"{screenings} сеансов, {bookings} броней"
    )


if __name__ == "__main__":
    main()
