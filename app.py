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

CUSTOM_CSS = """
<style>
    .block-container {
        padding-top: 1.8rem;
        padding-bottom: 2.5rem;
    }
    .hero-subtitle {
        opacity: 0.8;
        font-size: 0.98rem;
        margin-top: -0.5rem;
        margin-bottom: 1rem;
    }
    div[data-testid="stMetric"] {
        background: rgba(128, 128, 128, 0.08);
        border: 1px solid rgba(128, 128, 128, 0.18);
        border-radius: 10px;
        padding: 0.75rem 1rem;
    }
</style>
"""


def get_db() -> TournamentDB:
    """Return a TournamentDB instance (cached per session)."""
    if "db" not in st.session_state:
        st.session_state["db"] = TournamentDB()
    return st.session_state["db"]


def get_admin_password() -> str:
    """Read ADMIN_PASSWORD from st.secrets or environment."""
    try:
        if "ADMIN_PASSWORD" in st.secrets:
            return str(st.secrets["ADMIN_PASSWORD"]).strip()
    except Exception:
        pass
    return os.getenv("ADMIN_PASSWORD", "").strip()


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
        return f"Готово: {ready_count} чел. — хватает на формат 3х3 (2 команды)"
    needed = max(0, 6 - ready_count)
    return f"Готово: {ready_count} чел. — нужно еще минимум {needed} для формата 3х3"


def skill_level_hint(rating: int) -> str:
    """Return a readable CS2 skill description for a 1-10 rating."""
    if rating <= 3:
        return "1–3: новичок / играю для фана"
    if rating <= 6:
        return "4–6: уверенный средний уровень"
    if rating <= 8:
        return "7–8: высокий уровень / опытный игрок"
    return "9–10: высокий FACEIT (8–10 lvl)"


def render_header(info: dict[str, str]) -> None:
    """Render tournament title, key info cards, and pre-departure checklist."""
    st.title(f"🎯 {info['title']}")
    st.markdown(
        '<p class="hero-subtitle">Чекин участников, оценка рейтинга и автобаланс команд в реальном времени</p>',
        unsafe_allow_html=True,
    )

    col1, col2, col3 = st.columns(3)
    with col1:
        with st.container(border=True):
            st.markdown(f"**🕒 Дата и время**\n\n{info['date_time']}")
            st.markdown(f"**📍 Клуб и адрес**\n\n{info['location']}")
    with col2:
        with st.container(border=True):
            st.markdown(f"**💰 Бюджет и оплата**\n\n{info['budget']}")
            st.markdown(f"**🏆 Формат матчей**\n\n{info['format_rules']}")
    with col3:
        with st.container(border=True):
            st.markdown("**🔌 Подключение к серверу / лобби**")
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
    pass_count = sum(1 for p in players if p.get("status") == "Пас")

    m_col1, m_col2, m_col3, m_col4 = st.columns(4)
    m_col1.metric("Идут", f"{ready_count} чел.")
    m_col2.metric("Думают", f"{maybe_count} чел.")
    m_col3.metric("Пас", f"{pass_count} чел.")
    m_col4.metric("Всего в списке", f"{len(players)} чел.")

    st.progress(
        min(ready_count / 10, 1.0),
        text=format_readiness_hint(ready_count),
    )

    if teams_rows:
        st.subheader("⚔️ Сформированные команды")
        grouped: dict[str, list[dict]] = defaultdict(list)
        for row in teams_rows:
            grouped[row["team_name"]].append(row)

        cols = st.columns(len(grouped))
        for col, (team_name, members) in zip(cols, grouped.items()):
            avg_rating = sum(int(m["rating"]) for m in members) / len(members)
            with col:
                with st.container(border=True):
                    st.markdown(f"### {team_name}")
                    st.caption(f"Средний рейтинг: **{avg_rating:.2f}**")
                    for idx, member in enumerate(members, start=1):
                        st.write(f"{idx}. **{member['player_name']}** — `{member['rating']}`")
    else:
        st.info("Составы команд еще не сформированы. Организатор запустит автобаланс после сбора участников.")


def render_registration_form(db: TournamentDB) -> None:
    """Render public player registration form on the main page."""
    st.subheader("📝 Записаться на турнир")
    with st.container(border=True):
        with st.form("public_registration_form", clear_on_submit=True):
            col_name, col_status = st.columns([2, 1])
            with col_name:
                nickname = st.text_input(
                    "Никнейм или имя",
                    placeholder="Например: s1mple_fan",
                    max_chars=32,
                )
            with col_status:
                status = st.selectbox(
                    "Статус участия",
                    options=list(VALID_STATUSES),
                    index=0,
                )

            rating = st.slider(
                "Оцени свой текущий уровень игры (1–10)",
                min_value=1,
                max_value=10,
                value=5,
                help="1 — совсем новичок, 5 — средний уровень, 10 — высокий FACEIT",
            )
            st.caption(f"Ориентир: {skill_level_hint(rating)}")

            submitted = st.form_submit_button(
                "✅ Записаться на турнир",
                type="primary",
                use_container_width=True,
            )

            if submitted:
                clean_name = nickname.strip()
                if not clean_name:
                    st.error("Введите никнейм или имя, чтобы записаться.")
                    return

                existing_names = {
                    p["name"].strip().lower() for p in db.get_players()
                }
                if clean_name.lower() in existing_names:
                    st.warning(
                        f"Участник «{clean_name}» уже есть в списке. "
                        "Обнови свой статус или рейтинг в таблице ниже."
                    )
                    return

                db.add_player(clean_name, rating, status=status)
                st.success(f"Игрок «{clean_name}» добавлен в список ({status}, рейтинг {rating})!")
                st.rerun()


def render_checkin_editor(db: TournamentDB) -> None:
    """Render editable check-in and rating table for participants."""
    st.subheader("✅ Список участников и чекин")

    players = db.get_players()
    if not players:
        st.info("Пока никто не записался. Заполни форму выше, чтобы стать первым участником!")
        return

    st.caption(
        "Если ты уже в списке, можешь скорректировать свой рейтинг (1–10) или статус участия и нажать «Сохранить изменения»."
    )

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
                "Стартовый",
                help="Начальный рейтинг (1–10)",
                disabled=True,
                format="%d",
            ),
            "player_rating": st.column_config.NumberColumn(
                "Рейтинг",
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

    if st.button("💾 Сохранить изменения", type="secondary"):
        updated_players = edited_df.to_dict(orient="records")
        db.save_players(updated_players)
        st.success("Изменения сохранены!")
        st.rerun()


def render_admin_sidebar(db: TournamentDB) -> None:
    """Render organizer panel in st.sidebar (password-protected when ADMIN_PASSWORD is set)."""
    with st.sidebar:
        st.header("🛠️ Панель организатора")
        st.caption(f"Хранилище: `{db.backend_name}`")

        expected_password = get_admin_password()
        if expected_password:
            entered_password = st.text_input(
                "Пароль организатора",
                type="password",
                placeholder="Введите пароль",
            )
            if not entered_password:
                st.info("Введите пароль для доступа к управлению турниром.")
                return
            if not hmac.compare_digest(entered_password, expected_password):
                st.error("Неверный пароль.")
                return
            st.success("Доступ разрешен")
        else:
            st.info(
                "Пароль организатора пока не задан — панель открыта в режиме настройки."
            )

        # 1. Auto-balance section
        st.divider()
        st.subheader("⚖️ Автобаланс команд")
        team_size = st.selectbox(
            "Размер команды",
            options=[5, 4, 3],
            format_func=lambda x: f"{x}х{x} ({x} чел. в команде)",
        )
        if st.button("🎲 Сгенерировать команды", use_container_width=True):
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
    st.markdown(CUSTOM_CSS, unsafe_allow_html=True)
    db = get_db()
    info = db.get_tournament_info()

    render_admin_sidebar(db)
    render_header(info)
    st.divider()
    render_live_status_and_teams()
    st.divider()
    render_registration_form(db)
    st.divider()
    render_checkin_editor(db)


if __name__ == "__main__":
    main()
