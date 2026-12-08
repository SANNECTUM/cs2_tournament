"""Pure team balancing logic for CS2 LAN tournament."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

VALID_ACTIVE_STATUS = "Идет"


@dataclass
class TeamStats:
    """Summary statistics for a single balanced team."""

    team_name: str
    players: list[dict[str, Any]]
    total_rating: int
    average_rating: float


@dataclass
class BalanceResult:
    """Result of the team balancing algorithm."""

    teams: list[TeamStats] = field(default_factory=list)
    team_rows: list[dict[str, Any]] = field(default_factory=list)
    reserves: list[dict[str, Any]] = field(default_factory=list)
    warning: str | None = None
    error: str | None = None


def _get_effective_rating(player: dict[str, Any]) -> int:
    """Return clamped player_rating (1-10), falling back to base_rating."""
    raw = player.get("player_rating", player.get("base_rating", 5))
    try:
        val = int(round(float(raw)))
    except (TypeError, ValueError):
        val = 5
    return max(1, min(10, val))


def _balance_score(team_buckets: list[list[dict[str, Any]]]) -> tuple[float, float]:
    """Compute (max_avg - min_avg, sum_squared_dev) to minimize rating spread."""
    avgs = [
        sum(_get_effective_rating(p) for p in team) / len(team)
        for team in team_buckets
    ]
    spread = max(avgs) - min(avgs)
    mean_avg = sum(avgs) / len(avgs)
    variance = sum((a - mean_avg) ** 2 for a in avgs)
    return (round(spread, 6), round(variance, 6))


def balance_teams(
    players: list[dict[str, Any]],
    team_size: int = 5,
    min_teams: int = 2,
) -> BalanceResult:
    """Filter active players and distribute them into balanced teams.

    Steps:
    1. Filter players with status == "Идет".
    2. Sort descending by player_rating (tie-break by name).
    3. Compute num_teams = len(active) // team_size (must be >= min_teams).
    4. Draft num_teams * team_size players using Snake Draft (0..N-1, N-1..0).
    5. Run pairwise swap optimization to minimize average rating spread.
    """
    if team_size < 1:
        return BalanceResult(error="Размер команды должен быть не менее 1.")

    active_players = [
        dict(p, _rating=_get_effective_rating(p))
        for p in players
        if str(p.get("status", "")).strip() == VALID_ACTIVE_STATUS
    ]

    # Sort descending by rating, then alphabetically by name for determinism
    active_players.sort(
        key=lambda p: (-p["_rating"], str(p.get("name", "")).lower())
    )

    total_active = len(active_players)
    num_teams = total_active // team_size

    if num_teams < min_teams:
        needed = team_size * min_teams
        return BalanceResult(
            reserves=active_players,
            error=(
                f"Недостаточно игроков со статусом «{VALID_ACTIVE_STATUS}» для "
                f"минимум {min_teams} команд {team_size}х{team_size}: "
                f"сейчас {total_active}, нужно минимум {needed}."
            ),
        )

    draft_count = num_teams * team_size
    drafted = active_players[:draft_count]
    reserves = [
        {k: v for k, v in p.items() if k != "_rating"}
        for p in active_players[draft_count:]
    ]

    # Snake Draft
    team_buckets: list[list[dict[str, Any]]] = [[] for _ in range(num_teams)]
    for round_idx in range(team_size):
        order = (
            range(num_teams)
            if round_idx % 2 == 0
            else range(num_teams - 1, -1, -1)
        )
        for step, team_idx in enumerate(order):
            player_idx = round_idx * num_teams + step
            team_buckets[team_idx].append(drafted[player_idx])

    # Pairwise swap refinement to minimize average rating difference
    improved = True
    iterations = 0
    max_iterations = 500
    while improved and iterations < max_iterations:
        improved = False
        iterations += 1
        current_score = _balance_score(team_buckets)

        for t1 in range(num_teams):
            for t2 in range(t1 + 1, num_teams):
                for i in range(team_size):
                    for j in range(team_size):
                        # Try swapping team_buckets[t1][i] and team_buckets[t2][j]
                        team_buckets[t1][i], team_buckets[t2][j] = (
                            team_buckets[t2][j],
                            team_buckets[t1][i],
                        )
                        new_score = _balance_score(team_buckets)
                        if new_score < current_score:
                            current_score = new_score
                            improved = True
                        else:
                            # Revert swap
                            team_buckets[t1][i], team_buckets[t2][j] = (
                                team_buckets[t2][j],
                                team_buckets[t1][i],
                            )

    # Build structured output
    teams_stats: list[TeamStats] = []
    team_rows: list[dict[str, Any]] = []

    for idx, bucket in enumerate(team_buckets, start=1):
        team_name = f"Команда {idx}"
        # Sort each team's roster descending by rating for clean display
        bucket_sorted = sorted(
            bucket,
            key=lambda p: (-p["_rating"], str(p.get("name", "")).lower()),
        )
        clean_players = [
            {k: v for k, v in p.items() if k != "_rating"}
            for p in bucket_sorted
        ]
        total_rating = sum(p["_rating"] for p in bucket_sorted)
        avg_rating = round(total_rating / len(bucket_sorted), 2)

        teams_stats.append(
            TeamStats(
                team_name=team_name,
                players=clean_players,
                total_rating=total_rating,
                average_rating=avg_rating,
            )
        )

        for p in bucket_sorted:
            team_rows.append(
                {
                    "team_name": team_name,
                    "player_name": str(p.get("name", "")),
                    "rating": p["_rating"],
                }
            )

    warning: str | None = None
    if reserves:
        reserve_names = ", ".join(str(p.get("name", "")) for p in reserves)
        alt_formats = [
            f"{s}х{s}"
            for s in (4, 3)
            if s != team_size and total_active >= s * 2 and total_active % s == 0
        ]
        suggestion = (
            f" Можно сменить формат на {' или '.join(alt_formats)}."
            if alt_formats
            else " Лишние игроки отправлены в пул запасных."
        )
        warning = (
            f"Остались лишние игроки ({len(reserves)} чел.): {reserve_names}."
            f"{suggestion}"
        )

    return BalanceResult(
        teams=teams_stats,
        team_rows=team_rows,
        reserves=reserves,
        warning=warning,
    )
