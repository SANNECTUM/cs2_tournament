"""Streamlit web panel for CS2 Friendly LAN Tournament."""

from __future__ import annotations

import hmac
import os
from collections import defaultdict

import pandas as pd
import streamlit as st

from balancer import balance_teams
from database import VALID_STATUSES, TournamentDB

st.set_page_config(
    page_title="CS2 LAN Tournament",
    page_icon="🎯",
    layout="wide",
)


def get_db() -> TournamentDB:
    """Return a TournamentDB instance (cached per session)."""
    if "db" not in st.session_state:
        st.session_state["db"] = TournamentDB()
    return st.session_state["db"]


def get_admin_password() -> str:
    """Read ADMIN_PASSWORD from st.secrets or environment."""
    try:
        if "ADMIN_PASSWORD" in st.secrets:
            return str(st.secrets["ADMIN_PASSWORD"])
    except Exception:
        pass
    return os.getenv("ADMIN_PASSWORD", "")


def format_readiness_hint(ready_count: int) -> str:
    """Return a human-friendly format hint based on confirmed player count."""
    if ready_count >= 10:
        teams_5 = ready_count // 5
        rem_5 = ready_count % 5
        if rem_5 == 0:
            return f"Готово: {ready_count} чел. — хватает на {teams_5} ком. 5х5"
        return f"Готово: {ready_count} чел. — хватает на {teams_5} ком. 5х5 (запас: {rem_5})"
    if ready_count >= 8:
        return f"Готово: {ready_count} чел. — оптимально для 4х4 (2 команды)"
    if ready_count >= 6:
        return f"Готово: {ready_count} чел. — хватает на формат 3х3"
    needed = max(0, 6 - ready_count)
    return f"Готово: {ready_count} чел. — нужно еще минимум {needed} для 3х3"


def render_header(info: dict[str, str]) -> None:
    """Render tournament title, key info cards, and pre-departure checklist."""
    st.title(f"🎯 {info['title']}")

    col1, col2, col3 = st.columns(3)
    with col1:
        st.markdown(f"**🕒 Дата и время:**\n{info['date_time']}")
        st.markdown(f"**📍 Клуб и адрес:**\n{info['location']}")
    with col2:
        st.markdown(f"**💰 Бюджет и оплата:**\n{info['budget']}")
        st.markdown(f"**🏆 Формат матчей:**\n{info['format_rules']}")
    with col3:
        st.markdown("**🔌 Подключение к серверу / лобби:**")
        st.code(info["server_connect"], language="text")

    with st.expander("📋 Чек-лист перед выходом в клуб"):
        st.markdown(info["checklist"].replace("\n", "  \n"))


@st.fragment(run_every="5s")
def render_live_status_and_teams() -> None:
    """Auto-refreshing section for check-in counter and generated teams."""
    db = get_db()
    players = db.get_players()
    teams_rows = db.get_teams()

    ready_count = sum(1 for p in players if p.get("status") == "Идет")
    maybe_count = sum(1 for p in players if p.get("status") == "Думает")

    m_col1, m_col2, m_col3 = st.columns([2, 1, 1])
    with m_col1:
        st.metric(
            label="Подтвердили участие (статус «Идет»)",
            value=f"{ready_count} чел.",
            delta=format_readiness_hint(ready_count),
            delta_color="off",
        )
    with m_col2:
        st.metric(label="Думают", value=f"{maybe_count} чел.")
    with m_col3:
        st.metric(label="Всего в списке", value=f"{len(players)} чел.")

    if teams_rows:
        st.subheader("⚔️ Сформированные команды")
        grouped: dict[str, list[dict]] = defaultdict(list)
        for row in teams_rows:
            grouped[row["team_name"]].append(row)

        cols = st.columns(len(grouped))
        for col, (team_name, members) in zip(cols, grouped.items()):
            avg_rating = sum(int(m["rating"]) for m in members) / len(members)
            with col:
                st.markdown(f"### {team_name}")
                st.caption(f"Средний рейтинг: **{avg_rating:.2f}**")
                for idx, member in enumerate(members, start=1):
                    st.write(f"{idx}. **{member['player_name']}** — `{member['rating']}`")
    else:
        st.info("Составы команд еще не сформированы. Организатор запустит автобаланс после чекина.")


def render_checkin_editor(db: TournamentDB) -> None:
    """Render editable check-in and rating table for participants."""
    st.subheader("✅ Чекин и корректировка рейтинга")
    st.caption(
        "Отметь свой статус участия и при необходимости скорректируй свой рейтинг (1–10), "
        "затем нажми «Сохранить изменения»."
    )

    players = db.get_players()
    if not players:
        st.warning("Список участников пуст. Организатор может добавить игроков в боковой панели.")
        return

    df = pd.DataFrame(players)
    display_cols = ["id", "name", "base_rating", "player_rating", "status"]
    df = df[display_cols]

    edited_df = st.data_editor(
        df,
        key="players_editor",
        hide_index=True,
        use_container_width=True,
        column_config={
            "id": None,
            "name": st.column_config.TextColumn(
                "Игрок",
                disabled=True,
            ),
            "base_rating": st.column_config.NumberColumn(
                "Оценка орг.",
                help="Стартовый рейтинг от организатора (1–10)",
                disabled=True,
                format="%d",
            ),
            "player_rating": st.column_config.NumberColumn(
                "Твой рейтинг",
                help="Скорректируй свой текущий уровень (1–10)",
                min_value=1,
                max_value=10,
                step=1,
                required=True,
                format="%d",
            ),
            "status": st.column_config.SelectboxColumn(
                "Статус",
                options=list(VALID_STATUSES),
                required=True,
            ),
        },
    )

    if st.button("💾 Сохранить изменения", type="primary"):
        updated_players = edited_df.to_dict(orient="records")
        db.save_players(updated_players)
        st.success("Изменения сохранены!")
        st.rerun()


def render_admin_sidebar(db: TournamentDB) -> None:
    """Render password-protected organizer panel in st.sidebar."""
    with st.sidebar:
        st.header("🛠️ Панель организатора")
        st.caption(f"Хранилище: `{db.backend_name}`")

        expected_password = get_admin_password()
        entered_password = st.text_input(
            "Пароль организатора",
            type="password",
            placeholder="Введите ADMIN_PASSWORD",
        )

        if not expected_password:
            st.warning(
                "ADMIN_PASSWORD не задан в `st.secrets` или переменных окружения."
            )
            return

        if not entered_password:
            st.info("Введите пароль для доступа к управлению турниром.")
            return

        if not hmac.compare_digest(entered_password, expected_password):
            st.error("Неверный пароль.")
            return

        st.success("Доступ разрешен")

        # 1. Auto-balance section
        st.divider()
        st.subheader("⚖️ Автобаланс команд")
        team_size = st.selectbox(
            "Размер команды",
            options=[5, 4, 3],
            format_func=lambda x: f"{x}х{x} ({x} чел. в команде)",
        )
        if st.button("🎲 Сгенерировать команды (Автобаланс)", use_container_width=True):
            players = db.get_players()
            result = balance_teams(players, team_size=team_size)
            if result.error:
                st.error(result.error)
            else:
                db.save_teams(result.team_rows)
                st.success(f"Сформировано команд: {len(result.teams)}")
                if result.warning:
                    st.warning(result.warning)
                st.rerun()

        if st.button("🗑️ Сбросить команды", use_container_width=True):
            db.save_teams([])
            st.info("Составы очищены.")
            st.rerun()

        # 2. Player management section
        st.divider()
        st.subheader("👥 База игроков")
        with st.form("add_player_form", clear_on_submit=True):
            new_name = st.text_input("Никнейм игрока")
            new_rating = st.slider("Базовый рейтинг", min_value=1, max_value=10, value=5)
            new_status = st.selectbox("Начальный статус", options=list(VALID_STATUSES), index=2)
            submitted_player = st.form_submit_button("➕ Добавить игрока", use_container_width=True)
            if submitted_player:
                if not new_name.strip():
                    st.error("Укажите никнейм игрока.")
                else:
                    db.add_player(new_name.strip(), new_rating, status=new_status)
                    st.success(f"Игрок {new_name.strip()} добавлен!")
                    st.rerun()

        if st.button("🧹 Удалить дубликаты игроков", use_container_width=True):
            removed = db.remove_duplicate_players()
            if removed:
                st.success(f"Удалено дубликатов: {removed}")
                st.rerun()
            else:
                st.info("Дубликатов не найдено.")

        # 3. Tournament info editor
        st.divider()
        st.subheader("📝 Настройки турнира")
        info = db.get_tournament_info()
        with st.form("edit_info_form"):
            title = st.text_input("Название турнира", value=info["title"])
            date_time = st.text_input("Дата и время", value=info["date_time"])
            location = st.text_area("Клуб и адрес", value=info["location"], height=68)
            budget = st.text_input("Бюджет / оплата", value=info["budget"])
            format_rules = st.text_area("Формат и правила", value=info["format_rules"], height=68)
            server_connect = st.text_input("Подключение / хаб", value=info["server_connect"])
            checklist = st.text_area("Чек-лист перед выходом", value=info["checklist"], height=90)

            if st.form_submit_button("💾 Обновить инфо", use_container_width=True):
                db.save_tournament_info(
                    {
                        "title": title,
                        "date_time": date_time,
                        "location": location,
                        "budget": budget,
                        "format_rules": format_rules,
                        "server_connect": server_connect,
                        "checklist": checklist,
                    }
                )
                st.success("Информация о турнире обновлена!")
                st.rerun()


def main() -> None:
    db = get_db()
    info = db.get_tournament_info()

    render_admin_sidebar(db)
    render_header(info)
    st.divider()
    render_live_status_and_teams()
    st.divider()
    render_checkin_editor(db)


if __name__ == "__main__":
    main()
