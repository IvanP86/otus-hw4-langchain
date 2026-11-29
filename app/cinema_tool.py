import json
import re
from typing import Literal

import httpx
from langchain_core.tools import StructuredTool
from pydantic import BaseModel, ConfigDict, Field

from app.settings import CINEMA_API_URL


Operation = Literal[
    "list_movies",
    "get_movie",
    "create_movie",
    "update_movie",
    "list_halls",
    "get_hall",
    "create_hall",
    "update_hall",
    "list_screenings",
    "get_screening",
    "create_screening",
    "update_screening",
    "list_screening_seats",
    "create_booking",
    "list_bookings",
    "get_booking",
    "update_booking",
    "monthly_movie_stats",
    "cancel_booking",
    "delete_movie",
    "delete_hall",
    "delete_screening",
]

GenericOperation = Literal[
    "list_movies",
    "get_movie",
    "create_movie",
    "update_movie",
    "list_halls",
    "get_hall",
    "create_hall",
    "update_hall",
    "list_screenings",
    "get_screening",
    "create_screening",
    "update_screening",
    "list_screening_seats",
    "list_bookings",
    "get_booking",
    "update_booking",
    "cancel_booking",
    "delete_movie",
    "delete_hall",
    "delete_screening",
]


class CinemaToolInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    operation: GenericOperation = Field(
        description="Разрешённая операция общего Cinema API."
    )
    movie_id: int | None = Field(default=None, description="ID фильма.")
    hall_id: int | None = Field(default=None, description="ID кинозала.")
    screening_id: int | None = Field(
        default=None,
        description="ID сеанса из API. В фразе «сеанс 1» используй screening_id=1.",
    )
    booking_id: int | None = Field(default=None, description="ID брони.")
    title: str | None = Field(default=None, description="Название фильма.")
    duration_min: int | None = Field(default=None, description="Длительность фильма в минутах.")
    genre: str | None = Field(default=None, description="Жанр фильма.")
    age_rating: str | None = Field(default=None, description="Возрастной рейтинг.")
    hall_name: str | None = Field(default=None, description="Название кинозала.")
    seat_count: int | None = Field(default=None, description="Количество мест в новом зале.")
    starts_at: str | None = Field(
        default=None, description="Локальные дата и время сеанса в ISO-формате."
    )
    price: int | None = Field(default=None, description="Цена билета.")
    seat_id: int | None = Field(
        default=None,
        description="Внутренний ID места из API; не подставляй сюда номер места зрителя.",
    )
    seat_number: int | None = Field(
        default=None,
        ge=1,
        description="Номер места, названный зрителем. Используй его при создании брони.",
    )
    customer_name: str | None = Field(default=None, description="Имя зрителя.")
    screening_date: str | None = Field(
        default=None,
        description="Календарная дата для поиска сеансов, формат YYYY-MM-DD; не для статистики.",
    )
    month: str | None = Field(
        default=None,
        description="Обязателен для monthly_movie_stats; месяц статистики в формате YYYY-MM.",
    )
    booking_status: Literal["confirmed", "cancelled"] | None = Field(
        default=None, description="Фильтр по статусу брони."
    )
    limit: int | None = Field(default=None, ge=1, le=500, description="Лимит записей.")
    offset: int | None = Field(default=None, ge=0, description="Смещение списка броней.")


class BookTicketInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    screening_id: int = Field(
        gt=0,
        description="ID сеанса. Если пользователь сказал «сеанс 1», передай 1.",
    )
    seat_number: int = Field(
        ge=1,
        description="Номер места, который назвал пользователь, не внутренний seat_id.",
    )
    customer_name: str = Field(
        min_length=1,
        description="Имя покупателя, указанное пользователем.",
    )


class MonthlyStatsInput(BaseModel):
    model_config = ConfigDict(extra="forbid")

    movie_id: int = Field(gt=0, description="ID фильма.")
    month: str = Field(
        pattern=r"^\d{4}-(0[1-9]|1[0-2])$",
        description="Месяц статистики в формате YYYY-MM, например 2026-12.",
    )


ACTION_LABELS = {
    "list_movies": "Получить список фильмов",
    "get_movie": "Получить фильм",
    "create_movie": "Создать фильм",
    "update_movie": "Обновить фильм",
    "list_halls": "Получить список кинозалов",
    "get_hall": "Получить кинозал",
    "create_hall": "Создать кинозал",
    "update_hall": "Обновить кинозал",
    "list_screenings": "Найти сеансы",
    "get_screening": "Получить сеанс",
    "create_screening": "Создать сеанс",
    "update_screening": "Обновить сеанс",
    "list_screening_seats": "Посмотреть доступность мест",
    "create_booking": "Забронировать билет",
    "list_bookings": "Получить список броней",
    "get_booking": "Получить бронь",
    "update_booking": "Обновить бронь",
    "monthly_movie_stats": "Получить месячную статистику фильма",
    "cancel_booking": "Отменить бронь",
    "delete_movie": "Удалить фильм",
    "delete_hall": "Удалить кинозал",
    "delete_screening": "Удалить сеанс",
}


class ToolArgumentError(ValueError):
    pass


def _required(value: object, name: str) -> object:
    if value is None:
        raise ToolArgumentError(f"Не указан обязательный параметр: {name}")
    return value


def _result(status: str, action: str, data: object, errors: object) -> str:
    return json.dumps(
        {"status": status, "action": action, "data": data, "errors": errors},
        ensure_ascii=False,
    )


def _perform_request(
    method: str, path: str, params: dict | None = None, body: dict | None = None
) -> tuple[object, object | None]:
    try:
        response = httpx.request(
            method,
            f"{CINEMA_API_URL}{path}",
            params=params,
            json=body,
            timeout=10.0,
        )
    except httpx.RequestError as error:
        return None, f"Не удалось связаться с API: {error}"

    try:
        response_data = response.json() if response.content else None
    except ValueError:
        response_data = None
        if not response.is_error:
            return None, {
                "http_status": response.status_code,
                "detail": "API вернул невалидный JSON",
            }

    if response.is_error:
        detail = (
            response_data.get("detail", response_data)
            if isinstance(response_data, dict)
            else response_data or response.text
        )
        return None, {"http_status": response.status_code, "detail": detail}
    return response_data, None


def _request_spec(
    operation: str,
    movie_id: int | None,
    hall_id: int | None,
    screening_id: int | None,
    booking_id: int | None,
    title: str | None,
    duration_min: int | None,
    genre: str | None,
    age_rating: str | None,
    hall_name: str | None,
    seat_count: int | None,
    starts_at: str | None,
    price: int | None,
    seat_id: int | None,
    customer_name: str | None,
    screening_date: str | None,
    month: str | None,
    booking_status: str | None,
    limit: int | None,
    offset: int | None,
) -> tuple[str, str, dict, dict | None]:
    if operation == "list_movies":
        return "GET", "/movies", {}, None
    if operation == "get_movie":
        return "GET", f"/movies/{_required(movie_id, 'movie_id')}", {}, None
    if operation == "create_movie":
        body = {
            "title": _required(title, "title"),
            "duration_min": _required(duration_min, "duration_min"),
            "genre": _required(genre, "genre"),
            "age_rating": _required(age_rating, "age_rating"),
        }
        return "POST", "/movies", {}, body
    if operation == "update_movie":
        body = {
            key: value
            for key, value in {
                "title": title,
                "duration_min": duration_min,
                "genre": genre,
                "age_rating": age_rating,
            }.items()
            if value is not None
        }
        if not body:
            raise ToolArgumentError("Для обновления фильма укажите хотя бы одно поле")
        return "PATCH", f"/movies/{_required(movie_id, 'movie_id')}", {}, body

    if operation == "list_halls":
        return "GET", "/halls", {}, None
    if operation == "get_hall":
        return "GET", f"/halls/{_required(hall_id, 'hall_id')}", {}, None
    if operation == "create_hall":
        body = {"name": _required(hall_name, "hall_name")}
        if seat_count is not None:
            body["seat_count"] = seat_count
        return "POST", "/halls", {}, body
    if operation == "update_hall":
        return (
            "PATCH",
            f"/halls/{_required(hall_id, 'hall_id')}",
            {},
            {"name": _required(hall_name, "hall_name")},
        )
    if operation == "delete_hall":
        return "DELETE", f"/halls/{_required(hall_id, 'hall_id')}", {}, None

    if operation == "list_screenings":
        params = {
            key: value
            for key, value in {
                "movie_id": movie_id,
                "hall_id": hall_id,
                "date": screening_date,
            }.items()
            if value is not None
        }
        return "GET", "/screenings", params, None
    if operation == "get_screening":
        return "GET", f"/screenings/{_required(screening_id, 'screening_id')}", {}, None
    if operation == "create_screening":
        body = {
            "movie_id": _required(movie_id, "movie_id"),
            "hall_id": _required(hall_id, "hall_id"),
            "starts_at": _required(starts_at, "starts_at"),
            "price": _required(price, "price"),
        }
        return "POST", "/screenings", {}, body
    if operation == "update_screening":
        body = {
            key: value
            for key, value in {
                "movie_id": movie_id,
                "hall_id": hall_id,
                "starts_at": starts_at,
                "price": price,
            }.items()
            if value is not None
        }
        if not body:
            raise ToolArgumentError("Для обновления сеанса укажите хотя бы одно поле")
        return "PATCH", f"/screenings/{_required(screening_id, 'screening_id')}", {}, body
    if operation == "list_screening_seats":
        return (
            "GET",
            f"/screenings/{_required(screening_id, 'screening_id')}/seats",
            {},
            None,
        )
    if operation == "delete_screening":
        return "DELETE", f"/screenings/{_required(screening_id, 'screening_id')}", {}, None

    if operation == "create_booking":
        body = {
            "screening_id": _required(screening_id, "screening_id"),
            "seat_id": _required(seat_id, "seat_id"),
            "customer_name": _required(customer_name, "customer_name"),
        }
        return "POST", "/bookings", {}, body
    if operation == "list_bookings":
        params = {
            key: value
            for key, value in {
                "screening_id": screening_id,
                "status": booking_status,
                "limit": limit,
                "offset": offset,
            }.items()
            if value is not None
        }
        return "GET", "/bookings", params, None
    if operation == "get_booking":
        return "GET", f"/bookings/{_required(booking_id, 'booking_id')}", {}, None
    if operation == "update_booking":
        body = {
            key: value
            for key, value in {
                "seat_id": seat_id,
                "customer_name": customer_name,
            }.items()
            if value is not None
        }
        if not body:
            raise ToolArgumentError("Для обновления брони укажите место или имя зрителя")
        return "PATCH", f"/bookings/{_required(booking_id, 'booking_id')}", {}, body

    if operation == "monthly_movie_stats":
        return (
            "GET",
            f"/stats/movies/{_required(movie_id, 'movie_id')}",
            {"month": _required(month, "month")},
            None,
        )
    if operation == "delete_movie":
        return "DELETE", f"/movies/{_required(movie_id, 'movie_id')}", {}, None
    if operation == "cancel_booking":
        return "DELETE", f"/bookings/{_required(booking_id, 'booking_id')}", {}, None
    raise ToolArgumentError("Эта операция недоступна через агента")


def execute_cinema_operation(
    operation: Operation,
    movie_id: int | None = None,
    hall_id: int | None = None,
    screening_id: int | None = None,
    booking_id: int | None = None,
    title: str | None = None,
    duration_min: int | None = None,
    genre: str | None = None,
    age_rating: str | None = None,
    hall_name: str | None = None,
    seat_count: int | None = None,
    starts_at: str | None = None,
    price: int | None = None,
    seat_id: int | None = None,
    seat_number: int | None = None,
    customer_name: str | None = None,
    screening_date: str | None = None,
    month: str | None = None,
    booking_status: Literal["confirmed", "cancelled"] | None = None,
    limit: int | None = None,
    offset: int | None = None,
) -> str:
    action = ACTION_LABELS.get(operation, "Вызов API кинотеатра")
    if (
        operation == "monthly_movie_stats"
        and month is None
        and screening_date is not None
        and re.fullmatch(r"\d{4}-(0[1-9]|1[0-2])", screening_date)
    ):
        month = screening_date

    if operation == "create_booking":
        requested_seat_number = (
            seat_number if seat_number is not None else seat_id
        )
        if requested_seat_number is None:
            return _result(
                "error", action, None, "Не указан номер места (seat_number)"
            )
        try:
            requested_screening_id = _required(screening_id, "screening_id")
            _required(customer_name, "customer_name")
        except ToolArgumentError as error:
            return _result("error", action, None, str(error))
        seats, error = _perform_request(
            "GET", f"/screenings/{requested_screening_id}/seats"
        )
        if error is not None:
            return _result("error", action, None, error)
        if not isinstance(seats, list):
            return _result(
                "error", action, None, "API вернул неверный список мест для сеанса"
            )
        selected_seat = next(
            (
                seat
                for seat in seats
                if seat.get("seat_number") == requested_seat_number
            ),
            None,
        )
        if selected_seat is None:
            return _result(
                "error",
                action,
                None,
                {
                    "http_status": 404,
                    "detail": f"Место {requested_seat_number} не найдено",
                },
            )
        if not selected_seat.get("available"):
            return _result(
                "error",
                action,
                None,
                {
                    "http_status": 409,
                    "detail": f"Место {requested_seat_number} уже занято",
                },
            )
        seat_id = selected_seat.get("seat_id")

    try:
        method, path, params, body = _request_spec(
            operation,
            movie_id,
            hall_id,
            screening_id,
            booking_id,
            title,
            duration_min,
            genre,
            age_rating,
            hall_name,
            seat_count,
            starts_at,
            price,
            seat_id,
            customer_name,
            screening_date,
            month,
            booking_status,
            limit,
            offset,
        )
    except ToolArgumentError as error:
        return _result("error", action, None, str(error))

    if method == "DELETE":
        return _result(
            "error",
            action,
            None,
            "DELETE запрещён для агента. Запрос к API не выполнялся.",
        )

    response_data, error = _perform_request(method, path, params, body)
    if error is not None:
        return _result("error", action, None, error)
    return _result("success", action, response_data, None)


def book_ticket(
    screening_id: int, seat_number: int, customer_name: str
) -> str:
    return execute_cinema_operation(
        "create_booking",
        screening_id=screening_id,
        seat_number=seat_number,
        customer_name=customer_name,
    )


def get_monthly_movie_stats(movie_id: int, month: str) -> str:
    return execute_cinema_operation(
        "monthly_movie_stats",
        movie_id=movie_id,
        month=month,
    )


cinema_api_tool = StructuredTool.from_function(
    func=execute_cinema_operation,
    name="cinema_api",
    description=(
        "Выполняет разрешённые операции Cinema API. Операции DELETE перечислены "
        "для полноты схемы, но всегда блокируются до HTTP-запроса."
    ),
    args_schema=CinemaToolInput,
    handle_validation_error=True,
)

book_ticket_tool = StructuredTool.from_function(
    func=book_ticket,
    name="book_ticket",
    description=(
        "Создаёт бронь. Передай номер сеанса, номер места и имя; tool сам "
        "проверит доступность и сопоставит номер места с seat_id."
    ),
    args_schema=BookTicketInput,
    handle_validation_error=True,
)

monthly_movie_stats_tool = StructuredTool.from_function(
    func=get_monthly_movie_stats,
    name="monthly_movie_stats",
    description=(
        "Возвращает статистику по фильму за календарный месяц. Всегда передавай "
        "month в формате YYYY-MM."
    ),
    args_schema=MonthlyStatsInput,
    handle_validation_error=True,
)
