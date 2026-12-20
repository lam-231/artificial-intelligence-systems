import argparse
from datetime import datetime, timezone
import json
from pathlib import Path
import sys
import time

from config import load_settings
from cr_client import ClashRoyaleAPIError, fetch_live_snapshot, load_snapshot_from_json
from llm_client import call_llm, render_offline_fallback, validate_output
from metrics import compute_facts, load_twinks_config


def build_markdown_document(facts: dict, result: dict, validation: dict, meta: dict) -> str:
    lines = [
        f"# Аналітичний дайджест клану {facts['clan']['name']} ({facts['clan']['tag']})",
        "",
        f"- **Час знімка:** {facts['snapshot_time']}",
        f"- **Джерело даних:** `{facts['source']}`",
        f"- **Режим формування:** `{meta['llm_mode']}`"
        + (f" (`{meta['model']}`)" if meta.get("model") else ""),
        f"- **Час виконання:** {meta['duration_sec']:.2f} с "
        f"(API: {meta['cr_fetch_sec']:.2f} с, LLM: {meta['llm_sec']:.2f} с)",
        f"- **Токени / вартість:** {meta['total_tokens']} токенів "
        f"(вхід: {meta['prompt_tokens']}, вихід: {meta['completion_tokens']}), "
        f"орієнтовна вартість: `${meta['estimated_cost_usd']:.6f}`",
        f"- **Перевірка фактів (валідатор):** {'OK' if validation['ok'] else 'Є попередження'}",
        "",
        "---",
        "",
        result["digest_md"].strip(),
        "",
        "---",
        "",
        "## Чернетка повідомлень для чату клану",
        "",
    ]
    for idx, msg in enumerate(result["clan_chat_messages"], start=1):
        lines.append(f"**Повідомлення {idx}** ({len(str(msg))} симв.):")
        lines.append(f"> {str(msg).strip()}")
        lines.append("")

    lines += ["## Рекомендовані дії лідера", ""]
    for action in result["leader_actions"]:
        lines.append(f"- [ ] {str(action).strip()}")

    if validation["warnings"]:
        lines += ["", "## Попередження валідатора", ""]
        for w in validation["warnings"]:
            lines.append(f"- {w}")

    return "\n".join(lines).strip() + "\n"


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Аналітичний дайджест клану Clash Royale «Гонджа» (Рівень 2: API/Tools + LLM)."
    )
    parser.add_argument("--tag", help="Перевизначити тег клану (за замовчуванням із .env або #G9JUGR9U).")
    parser.add_argument("--input-json", help="Прочитати дані з локального JSON-знімка замість живого API.")
    parser.add_argument(
        "--demo",
        action="store_true",
        help="Запустити на синтетичному тестовому знімку sample_data/demo_snapshot.json.",
    )
    parser.add_argument(
        "--offline",
        action="store_true",
        help="Не викликати LLM API, згенерувати звіт детермінованим шаблоном.",
    )
    parser.add_argument(
        "--twinks",
        default=str(Path(__file__).resolve().parent / "twinks.json"),
        help="Шлях до необов'язкового twinks.json (карта твінків і тегів-винятків).",
    )
    parser.add_argument("--out-dir", help="Папка для збереження дайджесту та run_history.jsonl.")
    parser.add_argument("--save-snapshot", action="store_true", help="Зберегти сирий JSON-знімок із API.")
    parser.add_argument("--save-evidence", action="store_true", help="Примусово записати навіть demo-запуск у evidence.")
    parser.add_argument("--no-evidence", action="store_true", help="Не записувати запуск у run_history.jsonl.")
    parser.add_argument("--show-facts", action="store_true", help="Вивести сирий JSON порахованих фактів.")
    return parser.parse_args()


def main() -> int:
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8")

    args = parse_args()
    settings = load_settings(tag_override=args.tag)
    script_dir = Path(__file__).resolve().parent
    default_evidence_dir = script_dir.parent / "evidence"

    total_t0 = time.perf_counter()

    cr_t0 = time.perf_counter()
    if args.demo:
        mode = "demo"
        snap_path = script_dir / "sample_data" / "demo_snapshot.json"
        snapshot = load_snapshot_from_json(snap_path)
    elif args.input_json:
        mode = "json"
        snapshot = load_snapshot_from_json(args.input_json)
    else:
        mode = "live"
        try:
            snapshot = fetch_live_snapshot(
                clan_tag=settings.cr_clan_tag,
                base_url=settings.cr_api_base_url,
                token=settings.cr_api_token,
            )
        except ClashRoyaleAPIError as exc:
            print(f"[ПОМИЛКА CR API] {exc}", file=sys.stderr)
            return 1
    cr_fetch_sec = round(time.perf_counter() - cr_t0, 2)

    twinks, ignore_tags = load_twinks_config(args.twinks)
    facts = compute_facts(snapshot, settings, twinks=twinks, ignore_tags=ignore_tags)

    if args.show_facts:
        print(json.dumps({k: v for k, v in facts.items() if k != "known_tags"}, ensure_ascii=False, indent=2))
        print("\n" + "=" * 60 + "\n")

    llm_mode = "offline"
    model_used = None
    llm_meta = {
        "llm_sec": 0.0,
        "prompt_tokens": 0,
        "completion_tokens": 0,
        "total_tokens": 0,
        "estimated_cost_usd": 0.0,
    }

    if args.offline:
        result = render_offline_fallback(facts, reason="ручний режим --offline")
    else:
        try:
            result, llm_meta = call_llm(facts, settings)
            llm_mode = "api"
            model_used = settings.llm_model
        except Exception as exc:
            print(f"[ПОПЕРЕДЖЕННЯ] LLM API недоступний ({exc}). Перемикаюся на детермінований шаблон.", file=sys.stderr)
            result = render_offline_fallback(facts, reason=f"fallback: {str(exc)[:80]}")
            llm_mode = "fallback"

    validation = validate_output(result, facts)
    duration_sec = round(time.perf_counter() - total_t0, 2)

    meta = {
        "mode": mode,
        "llm_mode": llm_mode,
        "model": model_used,
        "duration_sec": duration_sec,
        "cr_fetch_sec": cr_fetch_sec,
        **llm_meta,
    }

    markdown_doc = build_markdown_document(facts, result, validation, meta)
    print(markdown_doc)

    # 5. Збереження результатів і журналу запусків
    out_dir = Path(args.out_dir) if args.out_dir else (
        (script_dir / "demo_output") if (args.demo and not args.save_evidence) else default_evidence_dir
    )
    digests_dir = out_dir / "digests"
    digests_dir.mkdir(parents=True, exist_ok=True)
    stamp = datetime.now(timezone.utc).strftime("%Y%m%d_%H%M%S")
    digest_file = digests_dir / f"digest_{mode}_{stamp}.md"
    digest_file.write_text(markdown_doc, encoding="utf-8")

    if args.save_snapshot and mode == "live":
        snap_dir = out_dir / "snapshots"
        snap_dir.mkdir(parents=True, exist_ok=True)
        snap_out = snap_dir / f"snapshot_{stamp}.json"
        snap_out.write_text(json.dumps(snapshot, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"[Збережено знімок] {snap_out}")

    print(f"[Збережено дайджест] {digest_file}")

    should_log = (not args.no_evidence) and (mode != "demo" or args.save_evidence)
    if should_log:
        log_file = out_dir / "run_history.jsonl"
        log_entry = {
            "timestamp": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "clan_tag": facts["clan"]["tag"],
            "mode": mode,
            "llm_mode": llm_mode,
            "model": model_used,
            "duration_sec": duration_sec,
            "cr_fetch_sec": cr_fetch_sec,
            "llm_sec": llm_meta["llm_sec"],
            "prompt_tokens": llm_meta["prompt_tokens"],
            "completion_tokens": llm_meta["completion_tokens"],
            "total_tokens": llm_meta["total_tokens"],
            "estimated_cost_usd": llm_meta["estimated_cost_usd"],
            "validation_ok": validation["ok"],
            "warnings_count": len(validation["warnings"]),
            "roster_count": facts["clan"]["members_count"],
            "our_rank": facts["river_race"]["our_rank"],
            "our_fame": facts["river_race"]["our_fame"],
            "digest_path": str(digest_file.name),
        }
        with log_file.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(log_entry, ensure_ascii=False) + "\n")
        print(f"[Лог оновлено] {log_file}")

    return 0


if __name__ == "__main__":
    raise SystemExit(main())
