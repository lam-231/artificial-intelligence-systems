from datetime import datetime, timezone
import json
from pathlib import Path
from urllib.parse import quote

import requests

from config import normalize_tag


class ClashRoyaleAPIError(RuntimeError):
    """Помилка звернення до Clash Royale API або читання знімка."""


def _cr_get(url: str, token: str, timeout: int = 20) -> dict:
    headers = {
        "Authorization": f"Bearer {token}",
        "Accept": "application/json",
    }
    try:
        resp = requests.get(url, headers=headers, timeout=timeout)
    except requests.RequestException as exc:
        raise ClashRoyaleAPIError(f"Помилка мережі під час запиту до {url}: {exc}") from exc

    if resp.status_code == 403:
        raise ClashRoyaleAPIError(
            "HTTP 403 (дозволи відхилено). Перевірте CR_API_TOKEN та IP-обмеження токена "
            "(для RoyaleAPI proxy потрібен ключ з дозволеним IP проксі)."
        )
    if resp.status_code == 404:
        raise ClashRoyaleAPIError(f"HTTP 404: ресурс не знайдено ({url}). Перевірте тег клану.")
    if resp.status_code == 429:
        raise ClashRoyaleAPIError("HTTP 429: перевищено ліміт запитів до Clash Royale API. Спробуйте пізніше.")
    if not resp.ok:
        raise ClashRoyaleAPIError(f"HTTP {resp.status_code}: {resp.text[:300]}")

    try:
        return resp.json()
    except ValueError as exc:
        raise ClashRoyaleAPIError(f"Некоректний JSON від API ({url}).") from exc


def fetch_live_snapshot(
    clan_tag: str,
    base_url: str,
    token: str,
    timeout: int = 20,
    war_log_limit: int = 4,
) -> dict:
    if not token:
        raise ClashRoyaleAPIError(
            "Не задано CR_API_TOKEN у файлі .env. Додайте токен або скористайтеся --input-json / --demo."
        )
    normalized = normalize_tag(clan_tag)
    encoded = quote(normalized, safe="")
    base = base_url.rstrip("/")

    clan = _cr_get(f"{base}/clans/{encoded}", token, timeout=timeout)
    members = _cr_get(f"{base}/clans/{encoded}/members", token, timeout=timeout)
    current_race = _cr_get(f"{base}/clans/{encoded}/currentriverrace", token, timeout=timeout)
    war_log = _cr_get(f"{base}/clans/{encoded}/riverracelog?limit={war_log_limit}", token, timeout=timeout)

    return {
        "snapshot_time": datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ"),
        "source": f"api:{base}",
        "clan": clan,
        "members": members,
        "current_race": current_race,
        "war_log": war_log,
    }


def load_snapshot_from_json(path: str | Path) -> dict:
    p = Path(path)
    if not p.exists():
        raise ClashRoyaleAPIError(f"Файл знімка не знайдено: {p}")
    try:
        data = json.loads(p.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise ClashRoyaleAPIError(f"Не вдалося прочитати JSON-знімок {p}: {exc}") from exc
    if "clan" not in data or "members" not in data:
        raise ClashRoyaleAPIError(
            "Некоректна структура JSON-знімка: очікуються ключі 'clan', 'members', 'current_race', 'war_log'."
        )
    return data
