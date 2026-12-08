# 🎯 CS2 Friendly LAN Tournament — Панель управления и Telegram-бот

Система организации и управления дружеским LAN-турниром по CS2:
- **Веб-панель (`app.py`)** на **Streamlit**: инфо-блок, чек-лист перед выходом, интерактивный чекин и корректировка рейтинга игроками, автообновляемый статус явки и сформированных команд (`5s`), а также скрытая панель организатора с автобалансом.
- **Telegram-бот (`bot.py`)** на **aiogram 3.x + Google Gemini API**: ассистент и судья для группового чата (`/info`, `/teams`, `/players`, `/link` + ответы на произвольные вопросы при `@упоминании` или реплае).
- **Единый источник данных (`database.py`)**: поддержка **Google Sheets** (для продакшена и Streamlit Cloud) и локального файла **`data.json`** с потокобезопасной блокировкой `threading.Lock`.

---

## 📁 Структура проекта

```text
cs_tournament/
├── app.py                # Основное приложение Streamlit
├── bot.py                # Telegram-бот на aiogram 3.x
├── database.py           # Абстракция БД (Google Sheets / data.json)
├── balancer.py           # Чистый алгоритм балансировки команд (Snake Draft + swap)
├── requirements.txt      # Зависимости Python
├── .env.example          # Шаблон переменных окружения для бота и локального запуска
├── .streamlit/
│   └── secrets.toml      # Шаблон секретов для Streamlit
└── README.md             # Инструкция по запуску и деплою
```

---

## 🚀 Быстрый локальный запуск (на `data.json`)

1. **Установите зависимости:**
   ```bash
   python -m venv .venv
   # Windows:
   .venv\Scripts\activate
   # Linux/macOS:
   source .venv/bin/activate

   pip install -r requirements.txt
   ```

2. **Настройте секреты:**
   - В файле `.streamlit/secrets.toml` задайте свой `ADMIN_PASSWORD`.
   - Скопируйте `.env.example` в `.env` и заполните `TELEGRAM_BOT_TOKEN`, `GEMINI_API_KEY` (если запускаете бота).

3. **Запустите Streamlit-приложение:**
   ```bash
   streamlit run app.py
   ```
   При первом запуске автоматически создастся файл `data.json` с тестовым списком игроков и настройками турнира.

4. **Запустите Telegram-бота (в отдельном терминале):**
   ```bash
   python bot.py
   ```

---

## 📊 Подключение Google Таблицы (Google Sheets)

Для синхронизации между Streamlit Community Cloud и Telegram-ботом рекомендуется использовать Google Sheets:

1. Создайте новую Google Таблицу (листы `players`, `tournament_info`, `teams` создадутся и заполнятся автоматически при первом запуске, если таблица пустая).
2. Перейдите в [Google Cloud Console](https://console.cloud.google.com/):
   - Создайте проект и включите **Google Sheets API** и **Google Drive API**.
   - В разделе **IAM & Admin → Service Accounts** создайте сервисный аккаунт.
   - Создайте JSON-ключ для сервисного аккаунта и скачайте его (например, `service_account.json`).
3. Откройте вашу Google Таблицу, нажмите **Настройки доступа (Share)** и добавьте email сервисного аккаунта (`client_email` из JSON) с правами **Редактор (Editor)**.
4. Скопируйте ID таблицы из URL (`https://docs.google.com/spreadsheets/d/<SPREADSHEET_ID>/edit`).

---

## ☁️ Деплой `app.py` на Streamlit Community Cloud

1. Загрузите репозиторий на GitHub (**убедитесь, что реальные секреты и `.env` не попали в коммит** — в `.gitignore` они исключены).
2. Зайдите на [share.streamlit.io](https://share.streamlit.io/) и нажмите **New app**, выберите репозиторий, ветку и главный файл `app.py`.
3. В настройках приложения откройте **Settings → Secrets** и вставьте содержимое по шаблону из `.streamlit/secrets.toml`:
   ```toml
   ADMIN_PASSWORD = "ваш_надежный_пароль"

   [connections.gsheets]
   spreadsheet = "https://docs.google.com/spreadsheets/d/YOUR_SPREADSHEET_ID/edit"
   type = "service_account"
   project_id = "..."
   private_key_id = "..."
   private_key = "-----BEGIN PRIVATE KEY-----\n...\n-----END PRIVATE KEY-----\n"
   client_email = "...@...iam.gserviceaccount.com"
   client_id = "..."
   auth_uri = "https://accounts.google.com/o/oauth2/auth"
   token_uri = "https://oauth2.googleapis.com/token"
   auth_provider_x509_cert_url = "https://www.googleapis.com/oauth2/v1/certs"
   client_x509_cert_url = "..."
   ```
4. Сохраните и перезапустите приложение.

---

## 🤖 Настройка и запуск Telegram-бота (`bot.py`)

1. Создайте бота через [@BotFather](https://t.me/BotFather) командой `/newbot` и получите токен.
2. **Обязательно отключите Group Privacy** в `@BotFather`, чтобы бот видел `@упоминания` в групповом чате:
   - `/mybots` → выберите бота → **Bot Settings** → **Group Privacy** → **Turn off**.
3. Добавьте команды через `/setcommands` в `@BotFather`:
   ```text
   info - Вся информация о турнире
   players - Кто уже подтвердил участие
   teams - Актуальные составы команд
   link - Ссылка на веб-панель чекина
   ```
4. Заполните `.env` (на сервере/VPS или локально):
   ```env
   TELEGRAM_BOT_TOKEN=123456:ABC...
   GEMINI_API_KEY=AIza...
   GEMINI_MODEL=gemini-2.5-flash
   STREAMLIT_APP_URL=https://your-app.streamlit.app
   SPREADSHEET_ID=YOUR_SPREADSHEET_ID
   GOOGLE_SHEETS_CREDENTIALS_FILE=service_account.json
   ```
5. Запустите бота:
   ```bash
   python bot.py
   ```
