import argparse
import json


def format_contract(result: dict) -> str:
    data = json.dumps(result["data"], ensure_ascii=False)
    errors = json.dumps(result["errors"], ensure_ascii=False)
    return (
        f"Status: {result['status']}\n"
        f"Action: {result['action']}\n"
        f"Data: {data}\n"
        f"Errors: {errors}"
    )


def main() -> int:
    from app.agent import run_agent

    parser = argparse.ArgumentParser(description="Natural-language Cinema API client")
    parser.add_argument("query", nargs="+", help="Запрос к кинотеатру на естественном языке")
    arguments = parser.parse_args()

    result = run_agent(" ".join(arguments.query))
    print(format_contract(result))
    return 0 if result["status"] == "success" else 1


if __name__ == "__main__":
    raise SystemExit(main())
