import json
import re
import time

import requests

from config import Settings

MAX_CLASH_CHAT_CHARS = 256

SYSTEM_PROMPT = (
    "Ти — лаконічний український аналітик клану Clash Royale. "
    "Тобі передано JSON із уже порахованими фактами. "
    "СУВОРІ ПРАВИЛА:\n"
    "1. Не вигадуй і не перераховуй жодних чисел, ніків, тегів чи місць — бери лише точні значення з JSON.\n"
    "2. Якщо поле порожнє або null, так і напиши («немає» / «недостатньо даних»).\n"
    "3. Відповідай ВИКЛЮЧНО валідним JSON-об'єктом без Markdown-обгорток із трьома ключами:\n"
    '   {"digest_md": "структурований Markdown-звіт для лідера", '
    '"clan_chat_messages": ["коротке повідомлення 1 до 240 символів", "повідомлення 2 до 240 символів"], '
    '"leader_actions": ["конкретна дія 1", "конкретна дія 2"]}.\n'
    "4. Пиши живою, дружньою українською без зайвої води. Враховуй примітки twink_of (твінки гравців), якщо вони є."
)


def build_messages(facts: dict) -> list[dict]:
    # Не передаємо службовий список known_tags у промпт, щоб економити токени
    payload = {k: v for k, v in facts.items() if k != "known_tags"}
    return [
        {"role": "system", "content": SYSTEM_PROMPT},
        {
            "role": "user",
            "content": (
                "Підготуй щотижневий дайджест клану та чернетку повідомлень у чат гри за цими фактами:\n"
                + json.dumps(payload, ensure_ascii=False)
            ),
        },
    ]


def _strip_code_fence(text: str) -> str:
    t = text.strip()
    match = re.search(r"```(?:json)?\s*(.*?)```", t, flags=re.DOTALL | re.IGNORECASE)
    return match.group(1).strip() if match else t


def _chat_endpoint(base_url: str) -> str:
    b = base_url.rstrip("/")
    if b.endswith("/chat/completions"):
        return b
    return f"{b}/chat/completions"


def call_llm(facts: dict, settings: Settings) -> tuple[dict, dict]:
    if not settings.llm_base_url or not settings.llm_model:
        raise RuntimeError("Не задано LLM_BASE_URL або LLM_MODEL у .env.")

    endpoint = _chat_endpoint(settings.llm_base_url)
    headers = {"Content-Type": "application/json"}
    if settings.llm_api_key:
        headers["Authorization"] = f"Bearer {settings.llm_api_key}"

    body = {
        "model": settings.llm_model,
        "messages": build_messages(facts),
        "temperature": 0.2,
    }

    t0 = time.perf_counter()
    try:
        resp = requests.post(endpoint, headers=headers, json=body, timeout=settings.llm_timeout)
    except requests.RequestException as exc:
        raise RuntimeError(f"Помилка з'єднання з LLM API: {exc}") from exc
    elapsed = time.perf_counter() - t0

    if not resp.ok:
        raise RuntimeError(f"LLM API HTTP {resp.status_code}: {resp.text[:300]}")

    raw = resp.json()
    content = raw["choices"][0]["message"]["content"]
    usage = raw.get("usage", {}) or {}
    prompt_tokens = int(usage.get("prompt_tokens", 0) or 0)
    completion_tokens = int(usage.get("completion_tokens", 0) or 0)
    total_tokens = int(usage.get("total_tokens", prompt_tokens + completion_tokens) or 0)
    est_cost = (
        (prompt_tokens / 1_000_000) * settings.llm_price_input_per_1m
        + (completion_tokens / 1_000_000) * settings.llm_price_output_per_1m
    )

    cleaned = _strip_code_fence(content)
    try:
        parsed = json.loads(cleaned)
    except ValueError as exc:
        raise RuntimeError(f"LLM повернув невалідний JSON: {exc}. Початок відповіді: {content[:220]}") from exc

    for key in ("digest_md", "clan_chat_messages", "leader_actions"):
        if key not in parsed:
            raise RuntimeError(f"У JSON-відповіді LLM бракує ключа '{key}'.")

    meta = {
        "llm_sec": round(elapsed, 2),
        "prompt_tokens": prompt_tokens,
        "completion_tokens": completion_tokens,
        "total_tokens": total_tokens,
        "estimated_cost_usd": round(est_cost, 6),
    }
    return parsed, meta


def render_offline_fallback(facts: dict, reason: str = "offline") -> dict:
    clan = facts["clan"]
    race = facts["river_race"]
    ds = race["decks_summary"]

    mvp_lines = [
        f"- **{p['name']}** (`{p['tag']}`): **{p['fame']}** слави, {p['decks_used']} колод(и)"
        + (f" _(твінк: {p['twink_of']})_" if p.get("twink_of") else "")
        for p in facts["top_mvp"][:3]
    ] or ["- Даних щодо слави поки немає."]

    donor_lines = [
        f"- **{p['name']}** (`{p['tag']}`): **{p['donations']}** донатів"
        for p in facts["top_donors"][:3]
    ] or ["- Даних щодо донатів поки немає."]

    promo_lines = [
        f"- **{p['name']}** (`{p['tag']}`): {p['fame']} слави, {p['donations']} донатів"
        for p in facts["promotion_candidates"]
    ] or ["- Поки що немає кандидатів, які виконали обидва пороги."]

    warn_lines = [
        f"- **{p['name']}** (`{p['tag']}`, {p['role_ua']}): " + "; ".join(p["reasons"])
        + (f" _(твінк: {p['twink_of']})_" if p.get("twink_of") else "")
        for p in facts["warning_candidates"][:10]
    ] or ["- Критичних попереджень за поточними порогами немає."]

    standings_lines = [
        f"| {r['rank']} | {'**' + r['name'] + '**' if r['is_ours'] else r['name']} | {r['fame']} | {r['period_points']} |"
        for r in race["standings"]
    ]

    history_lines = [
        f"| S{w['season_id']} / тиж. {w['section_index']} | #{w['rank']} | {w['trophy_change']:+d} | {w['fame']} | {w['avg_fame_per_active']} |"
        for w in facts["war_history"]
    ]

    rank_str = f"{race['our_rank']}/{race['total_clans']}" if race["our_rank"] else "невідомо"
    gap_str = ""
    if race["gap_to_above"] is not None:
        gap_str = f" (відставання від місця вище: **{race['gap_to_above']}** слави)"
    elif race["gap_to_below"] is not None:
        gap_str = f" (відрив від 2-го місця: **{race['gap_to_below']}** слави)"

    digest_parts = [
        f"_Режим генерації: детермінований шаблон ({reason})._",
        "",
        f"### 1. Стан клану {clan['name']} ({clan['tag']})",
        f"- Учасників: **{clan['members_count']}/{clan['max_members']}** | Трофеї клану: **{clan['clan_score']}** | Військові трофеї: **{clan['clan_war_trophies']}**",
        f"- Донати за тиждень: **{clan['donations_per_week']}** (середнє на гравця: **{clan['avg_donations_per_member']}**)",
        "",
        f"### 2. Поточна річкова гонка ({race['period_ua']})",
        f"- Місце: **{rank_str}** | Слава: **{race['our_fame']}**{gap_str}",
        f"- Сьогоднішні колоди: **4/4** — {ds['decks_4_used_today']} грав., частково — {ds['decks_partial_today']}, **0 колод** — {ds['decks_0_used_today']} (усього зіграно {ds['total_decks_used_today']}/{ds['max_decks_possible_today']}).",
        "",
    ]
    if standings_lines:
        digest_parts += [
            "| Місце | Клан | Слава | Очки періоду |",
            "| :---: | :--- | :---: | :---: |",
            *standings_lines,
            "",
        ]
    digest_parts += [
        "### 3. Топ MVP і донатори",
        "**Лідери за славою:**",
        *mvp_lines,
        "",
        "**Топ донаторів:**",
        *donor_lines,
        "",
        "### 4. Кадрові рекомендації (за правилами)",
        "**Кандидати на підвищення до старійшини:**",
        *promo_lines,
        "",
        "**Потребують уваги / попередження:**",
        *warn_lines,
    ]
    if history_lines:
        delta_txt = ""
        if facts.get("avg_fame_delta_vs_prev_war") is not None:
            delta_txt = f" (зміна середньої слави на активного гравця: **{facts['avg_fame_delta_vs_prev_war']:+.1f}**)"
        digest_parts += [
            "",
            f"### 5. Динаміка останніх війн{delta_txt}",
            "| Сезон / тиждень | Місце | Трофеї | Слава | Сер. слава/акт. |",
            "| :--- | :---: | :---: | :---: | :---: |",
            *history_lines,
        ]

    top_name = facts["top_mvp"][0]["name"] if facts["top_mvp"] else "—"
    top_fame = facts["top_mvp"][0]["fame"] if facts["top_mvp"] else 0
    msg1 = (
        f"Клан {clan['name']}: місце {rank_str} ({race['our_fame']} слави). "
        f"MVP: {top_name} ({top_fame}). "
        f"Ще не грали сьогодні: {facts['zero_deck_today_count']} грав. Добиваємо колоди!"
    )
    warn_names = ", ".join(p["name"] for p in facts["warning_candidates"][:4])
    msg2 = (
        f"Нагадування по активності: прошу відіграти війну ({warn_names})."
        if warn_names
        else "Молодці, критичних пропусків по війні зараз немає!"
    )

    actions = []
    if facts["promotion_candidates"]:
        actions.append(
            "Перевірити та розглянути підвищення: "
            + ", ".join(p["name"] for p in facts["promotion_candidates"][:3])
        )
    if facts["warning_candidates"]:
        actions.append(
            "Написати в чат або перевірити неактивних: "
            + ", ".join(p["name"] for p in facts["warning_candidates"][:5])
        )
    if not actions:
        actions.append("Зберегти поточний темп і зробити контрольний зріз наприкінці бойового дня.")

    return {
        "digest_md": "\n".join(digest_parts),
        "clan_chat_messages": [msg1[:MAX_CLASH_CHAT_CHARS], msg2[:MAX_CLASH_CHAT_CHARS]],
        "leader_actions": actions,
    }


def validate_output(parsed: dict, facts: dict) -> dict:
    warnings = []
    unknown_tags = []
    chat_too_long = []

    known_tags = {t.upper() for t in facts.get("known_tags", [])}
    combined_text = (
        str(parsed.get("digest_md", ""))
        + "\n"
        + "\n".join(str(m) for m in parsed.get("clan_chat_messages", []))
        + "\n"
        + "\n".join(str(a) for a in parsed.get("leader_actions", []))
    )

    # Шукаємо можливі теги Clash Royale (# + щонайменше 4 символи A-Z0-9)
    mentioned_tags = set(re.findall(r"#[0-9A-Za-z]{4,12}", combined_text))
    for tag in sorted(mentioned_tags):
        if tag.upper() not in known_tags:
            unknown_tags.append(tag)
    if unknown_tags:
        warnings.append(f"Виявлено невідомі теги, відсутні у знімку: {', '.join(unknown_tags)}")

    for idx, msg in enumerate(parsed.get("clan_chat_messages", []), start=1):
        length = len(str(msg))
        if length > MAX_CLASH_CHAT_CHARS:
            chat_too_long.append({"index": idx, "length": length})
            warnings.append(
                f"Повідомлення #{idx} для чату гри задовге ({length} симв. > {MAX_CLASH_CHAT_CHARS})."
            )

    our_fame_str = str(facts["river_race"]["our_fame"])
    if our_fame_str not in combined_text.replace(" ", "").replace(",", "").replace("\u00a0", ""):
        warnings.append(
            f"У тексті дайджесту не знайдено точне значення слави клану ({our_fame_str}) — перевірте числа вручну."
        )

    return {
        "ok": len(warnings) == 0,
        "warnings": warnings,
        "unknown_tags": unknown_tags,
        "chat_too_long": chat_too_long,
    }
