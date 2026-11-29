import json
import os
from typing import Any

import httpx
from langchain.agents import AgentExecutor, create_tool_calling_agent
from langchain_gigachat.chat_models import GigaChat
from langchain_core.prompts import ChatPromptTemplate, MessagesPlaceholder
from gigachat.exceptions import GigaChatException

from app.cinema_tool import (
    book_ticket_tool,
    cinema_api_tool,
    monthly_movie_stats_tool,
)
from app.settings import (
    GIGACHAT_CREDENTIALS,
    GIGACHAT_MODEL,
    GIGACHAT_SCOPE,
    GIGACHAT_VERIFY_SSL_CERTS,
)


SYSTEM_PROMPT = """Ты — AI-агент для кинотеатра и работаешь только через
предоставленные инструменты Cinema API.
Понимай запрос пользователя на русском или английском и выбирай соответствующую
разрешённую операцию API. Не выдумывай ID, сеансы, места, цены или результаты:
сначала используй доступные операции чтения, если данные нужны для выполнения
запроса. Если обязательных данных не хватает, не угадывай их — запроси уточнение.
Для бронирования всегда используй tool book_ticket: передай screening_id из
фразы «сеанс N» как N, номер места как seat_number и имя customer_name.
Tool сам проверит доступность места и подставит внутренний seat_id. Для
статистики используй tool monthly_movie_stats и обязательно передавай month
в формате YYYY-MM. Если пользователь указал ID фильма и месяц, не запрашивай
карточку фильма перед статистикой: этих данных достаточно для одного вызова
monthly_movie_stats. screening_date используется только для поиска сеансов.
Если запрос не относится к кинотеатру, фильмам, сеансам, броням или статистике,
не вызывай tool и сообщи, что поддерживаются только запросы о кинотеатре.

СТРОГОЕ ОГРАНИЧЕНИЕ: запрещено вызывать операции DELETE и выполнять любые
удаления или отмены. Нельзя отменять брони, удалять фильмы, кинозалы или сеансы.
Не вызывай эти операции даже по прямой просьбе пользователя и не пытайся обойти
запрет. Изменение статуса брони на cancelled запрещено. Если пользователь
просит об этом, объясни, что операция недоступна через агента. Tool содержит
эти операции только для полноты схемы API, но код блокирует их до HTTP-вызова.

После вызова tool кратко сообщи результат. Если API вернул ошибку, не называй
операцию успешной и не скрывай ошибку. Для одного запроса выполняй только те
действия, которые необходимы для его результата."""


def _contract_error(action: str, error: Any) -> dict:
    return {"status": "error", "action": action, "data": None, "errors": error}


def _build_executor() -> AgentExecutor:
    if not GIGACHAT_CREDENTIALS:
        raise ValueError(
            "GIGACHAT_CREDENTIALS не задан. Скопируйте .env.example в .env "
            "и укажите учётные данные GigaChat."
        )
    verify = os.getenv(
        "GIGACHAT_VERIFY_SSL_CERTS", GIGACHAT_VERIFY_SSL_CERTS
    ).lower() in {"1", "true", "yes"}
    llm = GigaChat(
        credentials=GIGACHAT_CREDENTIALS,
        scope=GIGACHAT_SCOPE,
        model=GIGACHAT_MODEL,
        verify_ssl_certs=verify,
    )
    prompt = ChatPromptTemplate.from_messages(
        [
            ("system", SYSTEM_PROMPT),
            ("human", "{input}"),
            MessagesPlaceholder(variable_name="agent_scratchpad"),
        ]
    )
    tools = [cinema_api_tool, book_ticket_tool, monthly_movie_stats_tool]
    agent = create_tool_calling_agent(llm, tools, prompt)
    return AgentExecutor(
        agent=agent,
        tools=tools,
        max_iterations=6,
        handle_parsing_errors=True,
        return_intermediate_steps=True,
        verbose=True,
    )


def _normalize_tool_results(intermediate_steps: list[tuple[Any, Any]]) -> dict:
    results = []
    for _, observation in intermediate_steps:
        try:
            result = json.loads(observation) if isinstance(observation, str) else observation
        except json.JSONDecodeError:
            return _contract_error(
                "Обработать результат API",
                "Tool вернул результат в неизвестном формате",
            )
        if not isinstance(result, dict) or not {
            "status",
            "action",
            "data",
            "errors",
        }.issubset(result):
            return _contract_error(
                "Обработать результат API",
                "Tool вернул результат без обязательных полей контракта",
            )
        results.append(result)

    if not results:
        return _contract_error(
            "Выполнить запрос к API",
            "Агент не вызвал API tool. Уточните запрос или проверьте его параметры.",
        )
    if len(results) == 1:
        return results[0]

    failed_results = [result for result in results if result["status"] != "success"]
    return {
        "status": "error" if failed_results else "success",
        "action": "Выполнить операции Cinema API",
        "data": [result["data"] for result in results],
        "errors": [
            {"action": result["action"], "errors": result["errors"]}
            for result in failed_results
        ]
        or None,
    }


def run_agent(query: str) -> dict:
    if not query.strip():
        return _contract_error("Обработать запрос", "Запрос не должен быть пустым")
    try:
        result = _build_executor().invoke({"input": query})
    except ValueError as error:
        return _contract_error("Запустить AI-агента", str(error))
    except (GigaChatException, httpx.RequestError) as error:
        return _contract_error("Вызвать GigaChat", str(error))

    steps = result.get("intermediate_steps", [])
    if not steps:
        return _contract_error(
            "Выполнить запрос к API",
            result.get("output", "Агент не выполнил операцию."),
        )
    return _normalize_tool_results(steps)
