PRAGMA foreign_keys = ON;

CREATE TABLE IF NOT EXISTS halls (
    id INTEGER PRIMARY KEY,
    name TEXT NOT NULL UNIQUE
);

CREATE TABLE IF NOT EXISTS seats (
    id INTEGER PRIMARY KEY,
    hall_id INTEGER NOT NULL REFERENCES halls(id) ON DELETE RESTRICT,
    seat_number INTEGER NOT NULL CHECK (seat_number > 0),
    UNIQUE (hall_id, seat_number)
);

CREATE TABLE IF NOT EXISTS movies (
    id INTEGER PRIMARY KEY,
    title TEXT NOT NULL UNIQUE,
    duration_min INTEGER NOT NULL CHECK (duration_min > 0),
    genre TEXT NOT NULL,
    age_rating TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS screenings (
    id INTEGER PRIMARY KEY,
    movie_id INTEGER NOT NULL REFERENCES movies(id) ON DELETE RESTRICT,
    hall_id INTEGER NOT NULL REFERENCES halls(id) ON DELETE RESTRICT,
    starts_at TEXT NOT NULL,
    price INTEGER NOT NULL CHECK (price >= 0),
    UNIQUE (hall_id, starts_at)
);

CREATE TABLE IF NOT EXISTS bookings (
    id INTEGER PRIMARY KEY,
    screening_id INTEGER NOT NULL REFERENCES screenings(id) ON DELETE RESTRICT,
    seat_id INTEGER NOT NULL REFERENCES seats(id) ON DELETE RESTRICT,
    customer_name TEXT NOT NULL,
    status TEXT NOT NULL DEFAULT 'confirmed'
        CHECK (status IN ('confirmed', 'cancelled')),
    created_at TEXT NOT NULL
);

CREATE UNIQUE INDEX IF NOT EXISTS one_confirmed_booking_per_seat
    ON bookings (screening_id, seat_id)
    WHERE status = 'confirmed';

CREATE INDEX IF NOT EXISTS screenings_movie_start
    ON screenings (movie_id, starts_at);

CREATE INDEX IF NOT EXISTS bookings_screening_status
    ON bookings (screening_id, status);

CREATE TRIGGER IF NOT EXISTS booking_seat_matches_screening_insert
BEFORE INSERT ON bookings
WHEN (SELECT hall_id FROM seats WHERE id = NEW.seat_id)
     != (SELECT hall_id FROM screenings WHERE id = NEW.screening_id)
BEGIN
    SELECT RAISE(ABORT, 'seat_not_in_screening_hall');
END;

CREATE TRIGGER IF NOT EXISTS booking_seat_matches_screening_update
BEFORE UPDATE OF screening_id, seat_id ON bookings
WHEN (SELECT hall_id FROM seats WHERE id = NEW.seat_id)
     != (SELECT hall_id FROM screenings WHERE id = NEW.screening_id)
BEGIN
    SELECT RAISE(ABORT, 'seat_not_in_screening_hall');
END;
