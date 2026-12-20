import argparse
import json
from pathlib import Path
import sys


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    parser = argparse.ArgumentParser(
        description="Зведена статистика запусків з evidence/run_history.jsonl для report.md."
    )
    parser.add_argument(
        "--log-path",
        default=str(Path(__file__).resolve().parent.parent / "evidence" / "run_history.jsonl"),
        help="Шлях до run_history.jsonl.",
    )
    args = parser.parse_args()
    log_path = Path(args.log_path)

    if not log_path.exists():
        print(f"Файл логів ще не створено: {log_path}")
        print("Спочатку виконайте кілька реальних запусків digest.py (без --demo).")
        return 1

    rows = [
        json.loads(line)
        for line in log_path.read_text(encoding="utf-8").splitlines()
        if line.strip()
    ]
    if not rows:
        print("Лог порожній.")
        return 1

    n = len(rows)
    avg_dur = sum(r["duration_sec"] for r in rows) / n
    min_dur = min(r["duration_sec"] for r in rows)
    max_dur = max(r["duration_sec"] for r in rows)
    avg_tokens = sum(r.get("total_tokens", 0) for r in rows) / n
    total_cost = sum(r.get("estimated_cost_usd", 0.0) for r in rows)
    avg_cost = total_cost / n
    ok_count = sum(1 for r in rows if r.get("validation_ok"))
    api_count = sum(1 for r in rows if r.get("llm_mode") == "api")
    fallback_count = sum(1 for r in rows if r.get("llm_mode") == "fallback")
    offline_count = sum(1 for r in rows if r.get("llm_mode") == "offline")

    print(f"Проаналізовано запусків: {n} (API: {api_count}, fallback: {fallback_count}, offline: {offline_count})\n")
    print("| Показник | Значення |")
    print("| :--- | :---: |")
    print(f"| Усього реальних запусків | {n} |")
    print(f"| Середній час виконання | {avg_dur:.2f} с (мін. {min_dur:.2f} с, макс. {max_dur:.2f} с) |")
    print(f"| Середня кількість токенів / прогін | {avg_tokens:.0f} |")
    print(f"| Успішна валідація фактів (без попереджень) | {ok_count}/{n} ({100 * ok_count / n:.1f}%) |")
    print(f"| Спрацювань fallback | {fallback_count}/{n} |")
    print(f"| Середня вартість 1 прогону (USD) | ${avg_cost:.6f} |")
    print(f"| Сумарна вартість усіх прогонів (USD) | ${total_cost:.6f} |")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
