from datetime import datetime, timezone
import json
from pathlib import Path

from config import Settings, normalize_tag

ROLE_UA = {
    "leader": "Лідер",
    "coLeader": "Співлідер",
    "elder": "Старійшина",
    "member": "Учасник",
}

PERIOD_UA = {
    "training": "Дні тренувань",
    "warDay": "Бойові дні",
    "colosseum": "Колізей",
}


def load_twinks_config(path: str | Path | None) -> tuple[dict[str, str], set[str]]:
    if not path:
        return {}, set()
    p = Path(path)
    if not p.exists():
        return {}, set()
    raw = json.loads(p.read_text(encoding="utf-8"))
    twinks = {normalize_tag(k): str(v) for k, v in raw.get("twinks", {}).items()}
    ignored = {normalize_tag(t) for t in raw.get("ignore_tags", [])}
    return twinks, ignored


def _parse_iso(ts: str | None) -> datetime:
    if not ts:
        return datetime.now(timezone.utc)
    for fmt in ("%Y-%m-%dT%H:%M:%SZ", "%Y-%m-%dT%H:%M:%S.%fZ", "%Y%m%dT%H%M%S.%fZ"):
        try:
            return datetime.strptime(ts, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return datetime.now(timezone.utc)


def _parse_last_seen(raw: str | None) -> datetime | None:
    if not raw:
        return None
    for fmt in ("%Y%m%dT%H%M%S.%fZ", "%Y%m%dT%H%M%SZ", "%Y-%m-%dT%H:%M:%SZ"):
        try:
            return datetime.strptime(raw, fmt).replace(tzinfo=timezone.utc)
        except ValueError:
            continue
    return None


def compute_facts(
    snapshot: dict,
    settings: Settings,
    twinks: dict[str, str] | None = None,
    ignore_tags: set[str] | None = None,
) -> dict:
    twinks = twinks or {}
    ignore_tags = ignore_tags or set()

    snap_dt = _parse_iso(snapshot.get("snapshot_time"))
    clan = snapshot.get("clan", {})
    clan_tag = normalize_tag(clan.get("tag") or settings.cr_clan_tag)
    clan_name = clan.get("name", "Клан")

    members_items = snapshot.get("members", {}).get("items", [])
    roster_by_tag: dict[str, dict] = {}
    for m in members_items:
        tag = normalize_tag(m.get("tag", ""))
        if not tag:
            continue
        ls_dt = _parse_last_seen(m.get("lastSeen"))
        days_offline = round(max(0.0, (snap_dt - ls_dt).total_seconds() / 86400), 1) if ls_dt else None
        roster_by_tag[tag] = {
            "tag": tag,
            "name": m.get("name", tag),
            "role": m.get("role", "member"),
            "role_ua": ROLE_UA.get(m.get("role", "member"), m.get("role", "")),
            "trophies": int(m.get("trophies", 0) or 0),
            "donations": int(m.get("donations", 0) or 0),
            "donations_received": int(m.get("donationsReceived", 0) or 0),
            "days_offline": days_offline,
            "twink_of": twinks.get(tag),
            "ignored": tag in ignore_tags,
        }

    race = snapshot.get("current_race", {}) or {}
    period_type = race.get("periodType", "unknown")
    period_ua = PERIOD_UA.get(period_type, period_type)
    our_race_clan = race.get("clan", {}) or {}
    our_fame = int(our_race_clan.get("fame", 0) or 0)
    our_repair = int(our_race_clan.get("repairPoints", 0) or 0)
    our_period_points = int(our_race_clan.get("periodPoints", 0) or 0)

    competing = race.get("clans") or []
    standings_raw = []
    for c in competing:
        ctag = normalize_tag(c.get("tag", ""))
        standings_raw.append({
            "tag": ctag,
            "name": c.get("name", ctag),
            "fame": int(c.get("fame", 0) or 0),
            "period_points": int(c.get("periodPoints", 0) or 0),
            "is_ours": ctag == clan_tag,
        })
    standings_raw.sort(key=lambda x: (x["period_points"], x["fame"]), reverse=True)
    for idx, row in enumerate(standings_raw, start=1):
        row["rank"] = idx

    our_entry = next((r for r in standings_raw if r["is_ours"]), None)
    our_rank = our_entry["rank"] if our_entry else None
    gap_to_leader = (standings_raw[0]["fame"] - our_fame) if (standings_raw and our_entry) else None
    gap_to_above = None
    gap_to_below = None
    if our_rank is not None:
        if our_rank > 1:
            gap_to_above = standings_raw[our_rank - 2]["fame"] - our_fame
        if our_rank < len(standings_raw):
            gap_to_below = our_fame - standings_raw[our_rank]["fame"]

    participants_by_tag: dict[str, dict] = {}
    for p in our_race_clan.get("participants", []) or []:
        tag = normalize_tag(p.get("tag", ""))
        if tag:
            participants_by_tag[tag] = p

    member_stats = []
    decks_4_today = decks_partial_today = decks_0_today = total_decks_today = 0
    for tag, info in roster_by_tag.items():
        p = participants_by_tag.get(tag, {})
        fame = int(p.get("fame", 0) or 0)
        decks_used = int(p.get("decksUsed", 0) or 0)
        decks_today = int(p.get("decksUsedToday", 0) or 0)
        boat_attacks = int(p.get("boatAttacks", 0) or 0)

        total_decks_today += decks_today
        if decks_today >= 4:
            decks_4_today += 1
        elif decks_today > 0:
            decks_partial_today += 1
        else:
            decks_0_today += 1

        member_stats.append({
            **info,
            "fame": fame,
            "decks_used": decks_used,
            "decks_today": decks_today,
            "boat_attacks": boat_attacks,
        })

    total_members = len(member_stats)
    avg_fame_active = (
        round(sum(m["fame"] for m in member_stats if m["fame"] > 0) / max(1, sum(1 for m in member_stats if m["fame"] > 0)), 1)
        if any(m["fame"] > 0 for m in member_stats)
        else 0.0
    )
    avg_donations = round(sum(m["donations"] for m in member_stats) / max(1, total_members), 1)

    top_mvp = sorted(
        [m for m in member_stats if m["fame"] > 0],
        key=lambda m: (m["fame"], m["decks_used"], m["donations"]),
        reverse=True,
    )[:5]

    top_donors = sorted(
        [m for m in member_stats if m["donations"] > 0],
        key=lambda m: m["donations"],
        reverse=True,
    )[:5]

    zero_deck_today = sorted(
        [m for m in member_stats if m["decks_today"] == 0 and not m["ignored"]],
        key=lambda m: (m["fame"], -(m["days_offline"] or 0)),
    )

    promotion_candidates = [
        {
            "name": m["name"],
            "tag": m["tag"],
            "role_ua": m["role_ua"],
            "fame": m["fame"],
            "donations": m["donations"],
            "twink_of": m["twink_of"],
        }
        for m in sorted(member_stats, key=lambda x: (x["fame"], x["donations"]), reverse=True)
        if m["role"] == "member"
        and not m["ignored"]
        and m["fame"] >= settings.min_fame_promote
        and m["donations"] >= settings.min_donations_promote
    ][:5]

    is_battle_phase = period_type in ("warDay", "colosseum")
    warning_candidates = []
    for m in member_stats:
        if m["ignored"] or m["role"] in ("leader", "coLeader"):
            continue
        reasons = []
        if is_battle_phase and m["fame"] <= settings.min_fame_warn and m["decks_used"] == 0:
            reasons.append(f"0 боїв і {m['fame']} слави у поточній війні")
        if m["days_offline"] is not None and m["days_offline"] >= settings.inactive_days:
            reasons.append(f"офлайн {m['days_offline']} дн.")
        if reasons:
            warning_candidates.append({
                "name": m["name"],
                "tag": m["tag"],
                "role_ua": m["role_ua"],
                "fame": m["fame"],
                "decks_used": m["decks_used"],
                "decks_today": m["decks_today"],
                "donations": m["donations"],
                "days_offline": m["days_offline"],
                "twink_of": m["twink_of"],
                "reasons": reasons,
            })
    warning_candidates.sort(key=lambda x: (x["fame"], -(x["days_offline"] or 0)))

    war_history = []
    for item in (snapshot.get("war_log", {}) or {}).get("items", []) or []:
        found = None
        for st in item.get("standings", []) or []:
            c = st.get("clan", {}) or {}
            if normalize_tag(c.get("tag", "")) == clan_tag:
                found = (st, c)
                break
        if not found:
            continue
        st, c = found
        parts = c.get("participants", []) or []
        active_parts = [p for p in parts if int(p.get("fame", 0) or 0) > 0]
        avg_p_fame = (
            round(sum(int(p.get("fame", 0) or 0) for p in active_parts) / len(active_parts), 1)
            if active_parts
            else 0.0
        )
        war_history.append({
            "season_id": item.get("seasonId"),
            "section_index": item.get("sectionIndex"),
            "rank": st.get("rank"),
            "trophy_change": st.get("trophyChange"),
            "fame": int(c.get("fame", 0) or 0),
            "active_participants": len(active_parts),
            "avg_fame_per_active": avg_p_fame,
        })

    avg_fame_delta_vs_prev = None
    if len(war_history) >= 2:
        avg_fame_delta_vs_prev = round(
            war_history[0]["avg_fame_per_active"] - war_history[1]["avg_fame_per_active"], 1
        )

    def _compact_player(m: dict) -> dict:
        return {
            "name": m["name"],
            "tag": m["tag"],
            "role_ua": m["role_ua"],
            "fame": m["fame"],
            "decks_used": m["decks_used"],
            "decks_today": m["decks_today"],
            "donations": m["donations"],
            "days_offline": m["days_offline"],
            "twink_of": m["twink_of"],
        }

    known_tags = sorted(
        set(roster_by_tag.keys())
        | {r["tag"] for r in standings_raw if r["tag"]}
        | {clan_tag}
    )

    return {
        "snapshot_time": snap_dt.strftime("%Y-%m-%d %H:%M UTC"),
        "source": snapshot.get("source", "unknown"),
        "clan": {
            "name": clan_name,
            "tag": clan_tag,
            "members_count": int(clan.get("members", total_members) or total_members),
            "max_members": 50,
            "clan_score": int(clan.get("clanScore", 0) or 0),
            "clan_war_trophies": int(clan.get("clanWarTrophies", 0) or 0),
            "donations_per_week": int(clan.get("donationsPerWeek", 0) or 0),
            "avg_donations_per_member": avg_donations,
        },
        "river_race": {
            "state": race.get("state", "unknown"),
            "section_index": race.get("sectionIndex"),
            "period_type": period_type,
            "period_ua": period_ua,
            "our_rank": our_rank,
            "total_clans": len(standings_raw),
            "our_fame": our_fame,
            "our_repair_points": our_repair,
            "our_period_points": our_period_points,
            "gap_to_leader": gap_to_leader,
            "gap_to_above": gap_to_above,
            "gap_to_below": gap_to_below,
            "avg_fame_active": avg_fame_active,
            "standings": standings_raw,
            "decks_summary": {
                "players_total": total_members,
                "decks_4_used_today": decks_4_today,
                "decks_partial_today": decks_partial_today,
                "decks_0_used_today": decks_0_today,
                "total_decks_used_today": total_decks_today,
                "max_decks_possible_today": total_members * 4,
            },
        },
        "top_mvp": [_compact_player(m) for m in top_mvp],
        "top_donors": [_compact_player(m) for m in top_donors],
        "zero_deck_today_count": len(zero_deck_today),
        "zero_deck_today_sample": [_compact_player(m) for m in zero_deck_today[:15]],
        "promotion_candidates": promotion_candidates,
        "warning_candidates": warning_candidates[:15],
        "war_history": war_history,
        "avg_fame_delta_vs_prev_war": avg_fame_delta_vs_prev,
        "thresholds": {
            "inactive_days": settings.inactive_days,
            "min_donations_promote": settings.min_donations_promote,
            "min_fame_promote": settings.min_fame_promote,
        },
        "known_tags": known_tags,
    }
