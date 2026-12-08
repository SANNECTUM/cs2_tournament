"""Unit tests for balancer.py and database.py."""

from __future__ import annotations

from pathlib import Path

from balancer import balance_teams
from database import TournamentDB


def test_balance_teams_5v5_exact() -> None:
    players = [
        {"id": i, "name": f"p{i}", "base_rating": i, "player_rating": i, "status": "Идет"}
        for i in range(1, 11)
    ]
    # Add non-active players that must be ignored
    players.append({"id": 11, "name": "passer", "base_rating": 10, "player_rating": 10, "status": "Пас"})
    players.append({"id": 12, "name": "thinker", "base_rating": 10, "player_rating": 10, "status": "Думает"})

    result = balance_teams(players, team_size=5)
    assert result.error is None
    assert result.warning is None
    assert len(result.teams) == 2
    assert len(result.reserves) == 0
    assert len(result.team_rows) == 10

    avg1 = result.teams[0].average_rating
    avg2 = result.teams[1].average_rating
    # 1..10 sum = 55; best split is 27 vs 28 -> avg diff = 0.2
    assert abs(avg1 - avg2) <= 0.21


def test_balance_teams_with_reserves_and_suggestion() -> None:
    players = [
        {"id": i, "name": f"player_{i}", "base_rating": 6, "player_rating": 6, "status": "Идет"}
        for i in range(1, 13)  # 12 active -> 2x5 + 2 reserves, divisible by 4 or 3!
    ]
    result = balance_teams(players, team_size=5)
    assert result.error is None
    assert len(result.teams) == 2
    assert len(result.reserves) == 2
    assert result.warning is not None
    assert "4х4" in result.warning


def test_balance_teams_not_enough_players() -> None:
    players = [
        {"id": i, "name": f"p{i}", "base_rating": 5, "player_rating": 5, "status": "Идет"}
        for i in range(1, 8)
    ]
    result = balance_teams(players, team_size=5)
    assert result.error is not None
    assert len(result.teams) == 0


def test_database_json_crud_and_dedup(tmp_path: Path) -> None:
    db_file = tmp_path / "test_data.json"
    db = TournamentDB(json_path=db_file, backend="json")

    assert db.backend_name == "json"
    assert len(db.get_players()) == 0

    # Add duplicate (case-insensitive) and unique players
    db.add_player("s1mple_fan", 8, status="Идет")
    db.add_player("S1MPLE_FAN", 10, status="Идет")
    db.add_player("new_pro", 9, status="Идет")
    assert len(db.get_players()) == 3

    removed = db.remove_duplicate_players()
    assert removed == 1
    assert len(db.get_players()) == 2

    # Save and read tournament info
    info = db.get_tournament_info()
    info["title"] = "Updated LAN Cup"
    db.save_tournament_info(info)
    assert db.get_tournament_info()["title"] == "Updated LAN Cup"

    # Save and read teams
    db.save_teams([{"team_name": "Команда 1", "player_name": "new_pro", "rating": 9}])
    teams = db.get_teams()
    assert len(teams) == 1
    assert teams[0]["player_name"] == "new_pro"
