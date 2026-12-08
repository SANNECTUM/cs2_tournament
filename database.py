"""Database abstraction layer supporting Google Sheets and local JSON."""

from __future__ import annotations

import json
import os
import threading
from pathlib import Path
from typing import Any

VALID_STATUSES = ("Идет", "Пас", "Думает")

PLAYERS_COLUMNS = ["id", "name", "base_rating", "player_rating", "status"]
INFO_COLUMNS = [
    "title",
    "date_time",
    "location",
    "budget",
    "format_rules",
    "checklist",
    "server_connect",
]
TEAMS_COLUMNS = ["team_name", "player_name", "rating"]

DEFAULT_TOURNAMENT_INFO: dict[str, str] = {
    "title": "CS2 Friendly LAN Cup",
    "date_time": "Суббота, 19:00 (сбор в 18:30)",
    "location": "Компьютерный клуб Colizeum, ул. Примерная, д. 10 (м. Технопарк)",
    "budget": "1500 руб. с человека за пакет 5 часов",
    "format_rules": "5х5 или 4х4 по явке, сетка Double Elimination, BO1, финал BO3",
    "checklist": (
        "1. Свои девайсы (мышь, коврик, наушники по желанию)\n"
        "2. Телефон с активным Steam Guard (для быстрого входа по QR)\n"
        "3. Прийти за 20 минут до старта брони для настройки ПК и разминки"
    ),
    "server_connect": "connect 127.0.0.1:27015; password cs2lan (или ссылка на FACEIT-хаб)",
}

DEFAULT_PLAYERS: list[dict[str, Any]] = [
    {"id": 1, "name": "s1mple_fan", "base_rating": 9, "player_rating": 9, "status": "Идет"},
    {"id": 2, "name": "m0NESY_jr", "base_rating": 8, "player_rating": 8, "status": "Идет"},
    {"id": 3, "name": "B1t_Headshot", "base_rating": 7, "player_rating": 7, "status": "Идет"},
    {"id": 4, "name": "electroNic_ru", "base_rating": 7, "player_rating": 7, "status": "Идет"},
    {"id": 5, "name": "Perfecto_clutch", "base_rating": 6, "player_rating": 6, "status": "Идет"},
    {"id": 6, "name": "chopper_igl", "base_rating": 6, "player_rating": 6, "status": "Идет"},
    {"id": 7, "name": "donk_style", "base_rating": 8, "player_rating": 8, "status": "Идет"},
    {"id": 8, "name": "sh1ro_awp", "base_rating": 5, "player_rating": 5, "status": "Идет"},
    {"id": 9, "name": "magixx_support", "base_rating": 4, "player_rating": 4, "status": "Думает"},
    {"id": 10, "name": "zont1x_anchor", "base_rating": 5, "player_rating": 5, "status": "Думает"},
]

_JSON_LOCK = threading.Lock()


def _clamp_rating(value: Any, default: int = 5) -> int:
    try:
        num = int(round(float(value)))
    except (TypeError, ValueError):
        return default
    return max(1, min(10, num))


def _normalize_status(value: Any) -> str:
    text = str(value or "").strip()
    return text if text in VALID_STATUSES else "Думает"


def _normalize_player(row: dict[str, Any], fallback_id: int = 1) -> dict[str, Any]:
    try:
        pid = int(row.get("id", fallback_id))
    except (TypeError, ValueError):
        pid = fallback_id
    base = _clamp_rating(row.get("base_rating", 5), default=5)
    player_r = _clamp_rating(row.get("player_rating", base), default=base)
    return {
        "id": pid,
        "name": str(row.get("name", "")).strip(),
        "base_rating": base,
        "player_rating": player_r,
        "status": _normalize_status(row.get("status", "Думает")),
    }


def _normalize_info(raw: dict[str, Any] | None) -> dict[str, str]:
    result = dict(DEFAULT_TOURNAMENT_INFO)
    if not raw:
        return result
    for key in INFO_COLUMNS:
        if key in raw and raw[key] is not None:
            result[key] = str(raw[key])
    return result


def _normalize_team_row(row: dict[str, Any]) -> dict[str, Any]:
    return {
        "team_name": str(row.get("team_name", "")).strip(),
        "player_name": str(row.get("player_name", "")).strip(),
        "rating": _clamp_rating(row.get("rating", 5), default=5),
    }


def _read_streamlit_secrets() -> dict[str, Any]:
    """Safely read Streamlit secrets if running inside Streamlit with secrets configured."""
    try:
        import streamlit as st

        if hasattr(st, "secrets"):
            return dict(st.secrets)
    except Exception:
        pass
    return {}


class TournamentDB:
    """Unified repository for players, tournament_info, and teams."""

    def __init__(
        self,
        json_path: str | Path | None = None,
        spreadsheet_id: str | None = None,
        credentials_dict: dict[str, Any] | None = None,
        backend: str | None = None,
    ) -> None:
        self.json_path = Path(
            json_path or os.getenv("DATA_JSON_PATH", "data.json")
        )
        self._gs_client = None
        self._spreadsheet = None
        self._backend = "json"

        secrets = _read_streamlit_secrets()
        gs_secrets = secrets.get("connections", {}).get("gsheets", {})
        if not credentials_dict:
            if "gcp_service_account" in secrets:
                credentials_dict = dict(secrets["gcp_service_account"])
            elif isinstance(gs_secrets, dict) and "private_key" in gs_secrets:
                credentials_dict = {
                    k: v for k, v in gs_secrets.items() if k != "spreadsheet"
                }
            elif os.getenv("GOOGLE_CREDENTIALS_JSON"):
                credentials_dict = json.loads(os.environ["GOOGLE_CREDENTIALS_JSON"])
            elif os.getenv("GOOGLE_SHEETS_CREDENTIALS_FILE"):
                cred_file = Path(os.environ["GOOGLE_SHEETS_CREDENTIALS_FILE"])
                if cred_file.exists():
                    credentials_dict = json.loads(cred_file.read_text(encoding="utf-8"))

        spreadsheet_ref = (
            spreadsheet_id
            or os.getenv("SPREADSHEET_ID")
            or os.getenv("SPREADSHEET_URL")
            or (gs_secrets.get("spreadsheet") if isinstance(gs_secrets, dict) else None)
            or secrets.get("SPREADSHEET_ID")
        )

        requested_backend = (
            backend or os.getenv("STORAGE_BACKEND", "auto")
        ).strip().lower()

        if requested_backend != "json" and credentials_dict and spreadsheet_ref:
            self._init_gsheets(credentials_dict, str(spreadsheet_ref))
            self._backend = "gsheets"
        elif requested_backend == "gsheets":
            raise RuntimeError(
                "STORAGE_BACKEND=gsheets, но не найдены учетные данные Google API "
                "или SPREADSHEET_ID."
            )
        else:
            self._ensure_json_file()
            self._backend = "json"

    @property
    def backend_name(self) -> str:
        return self._backend

    # ------------------------------------------------------------------
    # Google Sheets backend
    # ------------------------------------------------------------------

    def _init_gsheets(self, credentials_dict: dict[str, Any], spreadsheet_ref: str) -> None:
        import gspread
        from google.oauth2.service_account import Credentials

        scopes = [
            "https://www.googleapis.com/auth/spreadsheets",
            "https://www.googleapis.com/auth/drive",
        ]
        creds = Credentials.from_service_account_info(credentials_dict, scopes=scopes)
        self._gs_client = gspread.authorize(creds)

        if spreadsheet_ref.startswith("http://") or spreadsheet_ref.startswith("https://"):
            self._spreadsheet = self._gs_client.open_by_url(spreadsheet_ref)
        else:
            self._spreadsheet = self._gs_client.open_by_key(spreadsheet_ref)

        self._ensure_gsheets_tabs()

    def _get_or_create_worksheet(self, title: str, headers: list[str], seed_rows: list[list[Any]] | None = None):
        import gspread

        try:
            ws = self._spreadsheet.worksheet(title)
        except gspread.WorksheetNotFound:
            ws = self._spreadsheet.add_worksheet(title=title, rows=100, cols=max(10, len(headers)))
            ws.append_row(headers, value_input_option="USER_ENTERED")
            if seed_rows:
                ws.append_rows(seed_rows, value_input_option="USER_ENTERED")
            return ws

        existing = ws.get_all_values()
        if not existing:
            ws.append_row(headers, value_input_option="USER_ENTERED")
            if seed_rows:
                ws.append_rows(seed_rows, value_input_option="USER_ENTERED")
        return ws

    def _ensure_gsheets_tabs(self) -> None:
        player_seeds = [
            [p[col] for col in PLAYERS_COLUMNS] for p in DEFAULT_PLAYERS
        ]
        info_seed = [[DEFAULT_TOURNAMENT_INFO[col] for col in INFO_COLUMNS]]
        self._get_or_create_worksheet("players", PLAYERS_COLUMNS, player_seeds)
        self._get_or_create_worksheet("tournament_info", INFO_COLUMNS, info_seed)
        self._get_or_create_worksheet("teams", TEAMS_COLUMNS, None)

    def _gs_read_records(self, title: str) -> list[dict[str, Any]]:
        ws = self._spreadsheet.worksheet(title)
        return ws.get_all_records()

    def _gs_write_table(self, title: str, headers: list[str], rows: list[dict[str, Any]]) -> None:
        ws = self._spreadsheet.worksheet(title)
        values = [headers] + [[row.get(col, "") for col in headers] for row in rows]
        ws.clear()
        ws.update(values, value_input_option="USER_ENTERED")

    # ------------------------------------------------------------------
    # JSON backend
    # ------------------------------------------------------------------

    def _ensure_json_file(self) -> None:
        with _JSON_LOCK:
            if not self.json_path.exists():
                self.json_path.parent.mkdir(parents=True, exist_ok=True)
                initial = {
                    "players": DEFAULT_PLAYERS,
                    "tournament_info": DEFAULT_TOURNAMENT_INFO,
                    "teams": [],
                }
                self.json_path.write_text(
                    json.dumps(initial, ensure_ascii=False, indent=2),
                    encoding="utf-8",
                )

    def _read_json(self) -> dict[str, Any]:
        self._ensure_json_file()
        with _JSON_LOCK:
            raw = self.json_path.read_text(encoding="utf-8")
            data = json.loads(raw) if raw.strip() else {}
            if not isinstance(data, dict):
                data = {}
            data.setdefault("players", DEFAULT_PLAYERS)
            data.setdefault("tournament_info", DEFAULT_TOURNAMENT_INFO)
            data.setdefault("teams", [])
            return data

    def _write_json(self, data: dict[str, Any]) -> None:
        self.json_path.parent.mkdir(parents=True, exist_ok=True)
        with _JSON_LOCK:
            tmp_path = self.json_path.with_suffix(".tmp")
            tmp_path.write_text(
                json.dumps(data, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            tmp_path.replace(self.json_path)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def get_players(self) -> list[dict[str, Any]]:
        if self._backend == "gsheets":
            records = self._gs_read_records("players")
        else:
            records = self._read_json().get("players", [])

        normalized: list[dict[str, Any]] = []
        for idx, row in enumerate(records, start=1):
            p = _normalize_player(row, fallback_id=idx)
            if p["name"]:
                normalized.append(p)
        return normalized

    def save_players(self, players: list[dict[str, Any]]) -> None:
        normalized = [
            _normalize_player(row, fallback_id=idx)
            for idx, row in enumerate(players, start=1)
            if str(row.get("name", "")).strip()
        ]
        if self._backend == "gsheets":
            self._gs_write_table("players", PLAYERS_COLUMNS, normalized)
        else:
            data = self._read_json()
            data["players"] = normalized
            self._write_json(data)

    def add_player(
        self,
        name: str,
        base_rating: int,
        status: str = "Думает",
    ) -> dict[str, Any]:
        clean_name = name.strip()
        if not clean_name:
            raise ValueError("Имя игрока не может быть пустым.")

        players = self.get_players()
        next_id = max((int(p["id"]) for p in players), default=0) + 1
        clamped = _clamp_rating(base_rating, default=5)
        new_player = {
            "id": next_id,
            "name": clean_name,
            "base_rating": clamped,
            "player_rating": clamped,
            "status": _normalize_status(status),
        }
        players.append(new_player)
        self.save_players(players)
        return new_player

    def remove_duplicate_players(self) -> int:
        players = self.get_players()
        seen: set[str] = set()
        unique: list[dict[str, Any]] = []
        removed = 0
        for p in players:
            key = p["name"].strip().lower()
            if key in seen:
                removed += 1
            else:
                seen.add(key)
                unique.append(p)
        if removed > 0:
            self.save_players(unique)
        return removed

    def get_tournament_info(self) -> dict[str, str]:
        if self._backend == "gsheets":
            records = self._gs_read_records("tournament_info")
            raw = records[0] if records else {}
        else:
            raw = self._read_json().get("tournament_info", {})
        return _normalize_info(raw)

    def save_tournament_info(self, info: dict[str, Any]) -> None:
        normalized = _normalize_info(info)
        if self._backend == "gsheets":
            self._gs_write_table("tournament_info", INFO_COLUMNS, [normalized])
        else:
            data = self._read_json()
            data["tournament_info"] = normalized
            self._write_json(data)

    def get_teams(self) -> list[dict[str, Any]]:
        if self._backend == "gsheets":
            records = self._gs_read_records("teams")
        else:
            records = self._read_json().get("teams", [])
        return [
            _normalize_team_row(row)
            for row in records
            if str(row.get("player_name", "")).strip()
        ]

    def save_teams(self, teams: list[dict[str, Any]]) -> None:
        normalized = [
            _normalize_team_row(row)
            for row in teams
            if str(row.get("player_name", "")).strip()
        ]
        if self._backend == "gsheets":
            self._gs_write_table("teams", TEAMS_COLUMNS, normalized)
        else:
            data = self._read_json()
            data["teams"] = normalized
            self._write_json(data)
