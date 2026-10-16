# claude.md — Краткая инструкция по проекту Vondic

## Что за проект
Веб-платформа: **Vondic (Вондик)** — открытая коммуникационная и медиа-социальная сеть (чаты, групповые каналы, сообщества, голосовые/видеозвонки WebRTC, лента постов, видеохостинг, истории, платформа ботов).  
ЦА: Русскоязычные пользователи интернета, сообщества по интересам, геймеры, контент-мейкеры и независимые разработчики ботов.  
Язык: Русский (RU) — основной язык интерфейса, ошибок и документации.  
Формат: Высоконагруженная модульная микросервисная система: Next.js 16 веб-клиент, асинхронный FastAPI бэкенд, высокопроизводительный Golang WebRTC-сигналинг сервер, единый Redis-слой сессий, PostgreSQL и сопутствующие клиенты (Desktop, Mobile Flutter, Bot SDK).

---

## Зафиксированный стек

* **Frontend**: Next.js 16 (App Router, Turbopack), React 19, TypeScript, TailwindCSS v4, Redux Toolkit, TanStack Query, Framer Motion, Zustand, Socket.IO client, Bun / Node.js.
* **WebRTC & Real-time Signaling**: Golang 1.24+ (Chi HTTP router, socket.io-go / engine.io v2, pion/webrtc, crypto: Argon2id + AES-GCM + fast SHA-256 token lookup).
* **Backend API**: Python 3.11+, FastAPI, SQLAlchemy (asyncpg), Pydantic v2, Alembic, пакетный менеджер `uv`.
* **Кэш и сессии**: Redis 7+ (хранение активных сессий пользователей с TTL 30 дней, сверхбыстрая валидация токенов за `<1мс`, Pub/Sub).
* **База данных**: PostgreSQL 16+ (основное реляционное хранилище пользователей, чатов, постов, медиаметаданных).
* **Очереди сообщений**: RabbitMQ (AMQP 0-9-1) для асинхронных событий, пушей и фоновых воркеров.
* **Хранилище медиа**: S3-совместимое объектное хранилище / MinIO (видео, аватары, файлы, голосовые сообщения).
* **Безопасность**: SSRF-фильтрация (RFC 1918 / Cloud Metadata guard), строгий CSP (Content-Security-Policy), CSRF-защита мутирующих запросов, proxy secret guard (`X-Vondic-Proxy-Secret`).
* **Тестирование**: Vitest & React Testing Library (Frontend), Go test suite (WebRTC), pytest / httpx automated test suite (Backend).

---

## Источники истины
1. docs/spec.md — основное ТЗ.  
2. docs/architecture.md — стек, архитектура, модели, потоки.  
3. docs/decisions.md — принятые решения и почему.  
4. docs/TODO.md — этапы, статусы, что сделано.
5. docs/offerta.md — юридические требования к сайту (тексты документов подключаются позже).

Эти файлы не подгружаются автоматически: перед задачей читай нужные разделы.

---

## Команды

### Frontend (`frontend/`)
* Установка зависимостей: `bun install` (или `npm install`)
* Запуск сервера разработки: `bun run dev` (доступен на `http://localhost:3000`)
* Продакшн-сборка: `bun run build`
* Запуск собранного приложения: `bun run start`
* Запуск тестов: `bun run test` (Vitest)

### WebRTC & Signaling Service (`webrtc/`)
* Запуск локально: `go run ./cmd/server` (порт 5000)
* Сборка бинарника: `go build -o webrtc-server ./cmd/server`
* Сборка для Docker (Linux CGO=0): `$env:CGO_ENABLED="0"; $env:GOOS="linux"; go build -o webrtc-server ./cmd/server`
* Запуск тестов: `go test -v ./...`

### Backend (`backend/`)
* Запуск сервера: `uv run python backend/run.py` (или `uv run uvicorn app.main:app --host 0.0.0.0 --port 8000`)
* Запуск тестов безопасности и роутов: `uv run python backend/test_suite.py`
* Применение миграций Alembic: `uv run alembic upgrade head` (из каталога `backend/`)
* Создание новой миграции: `uv run alembic revision --autogenerate -m "описание"`

### Инфраструктура и Docker
* Запуск сервисов окружения: `docker compose up -d`
* Логи конкретного сервиса: `docker compose logs -f webrtc` (или `backend`, `redis`, `rabbitmq`)

---

## Структура кода

```text
vondic/
├── frontend/                     # Next.js 16 веб-клиент
│   ├── src/
│   │   ├── app/                  # App Router: страницы (170+) и API-прокси роуты (/api/v1, /api/webrtc)
│   │   ├── components/           # UI-компоненты (звонки, мессенджер, плеер, настройки)
│   │   ├── lib/
│   │   │   ├── api/              # Модульные типизированные API-клиенты (auth, chat, channels, users)
│   │   │   ├── hooks/            # Кастомные React-хуки (useChat, useChannels, useAuth)
│   │   │   ├── ssrf.ts           # Клиентская валидация URL против SSRF
│   │   │   └── proxy-headers.ts  # Инъекция межсервисных заголовков секретов
│   │   └── proxy.ts              # Next.js 16 middleware/proxy (CSP, guards, сессии)
│   ├── next.config.ts            # Конфигурация Next.js и security headers
│   └── package.json
│
├── backend/                      # FastAPI бэкенд
│   ├── app/
│   │   ├── api/                  # Маршруты API (v1, v2, webhooks, auth, admin)
│   │   ├── core/                 # Конфиг, токены, ssrf.py (SSRF-фильтр подсетей)
│   │   ├── models/               # SQLAlchemy/Pydantic модели (user_session.py с TTL 30 дней)
│   │   ├── services/             # Бизнес-логика (auth_service.py с кэшированием в Redis)
│   │   └── main.py               # Точка входа, CORS, CSP и CSRF Origin guards
│   ├── alembic/                  # Миграции базы данных PostgreSQL
│   └── test_suite.py             # Тестовый набор для валидации эндпоинтов и защиты от 500
│
├── webrtc/                       # Высокопроизводительный WebRTC/сигналинг на Go
│   ├── cmd/server/main.go        # Точка входа сервера
│   ├── internal/
│   │   ├── api/                  # HTTP Chi Router, healthcheck, secret guard
│   │   ├── socket/               # Socket.IO engine (сигналинг звонков, P2P/SFU, чаты)
│   │   ├── db/                   # PostgreSQL и Redis (чтение 30-дневных сессий без задержки)
│   │   ├── crypto/               # AES-GCM шифрование payload, Argon2id, SHA-256 хеши токенов
│   │   └── notify/               # Публикация событий в RabbitMQ
│   ├── Dockerfile.webrtc         # Оптимизированный Alpine multi-stage Dockerfile
│   └── go.mod
│
├── bot/                          # Сервис и логика ботов
├── botiksdk/                     # Публичный Python SDK для внешних разработчиков ботов
├── desktop/                      # Десктоп-клиент приложения
├── mobile_flutter/               # Мобильный Flutter-клиент
└── scripts/                      # Скрипты оптимизации и тюнинга сети (TURN/STUN)
```

---

## Критичные правила

1. **Безопасность (SSRF, CSP, CSRF, CORS)**:
   * **SSRF**: Любые сетевые запросы бэкенда по внешним адресам (регистрация вебхуков, парсинг ссылок) ОБЯЗАНЫ валидироваться через `validate_url_ssrf` в [backend/app/core/ssrf.py](file:///e:/Projects/vondic/backend/app/core/ssrf.py). Доступ к `127.0.0.0/8`, `10.0.0.0/8`, `172.16.0.0/12`, `192.168.0.0/16`, `169.254.169.254` и именам контейнеров строго заблокирован.
   * **CORS**: Запрещено использовать wildcard `*` в продакшн-конфигурациях. Разрешён только доверенный домен `vondic.ru` (и локальные порты при разработке).
   * **CSRF**: Все мутирующие запросы (POST, PUT, DELETE, PATCH) проверяются на соответствие доверенному Origin. Недоверенные источники блокируются с кодом `403 Forbidden`.
   * **Изоляция WebRTC**: WebRTC-сервер закрыт от прямого публичного обращения извне. Доступ разрешён только при запросе с `vondic.ru`, либо через Next.js proxy route с заголовком `X-Vondic-Proxy-Secret`, либо при наличии Bearer-токена.

2. **Единая авторизация и сессии в Redis (30 дней)**:
   * Сессия создаётся один раз при авторизации и кэшируется в Redis по ключам `session:{token}` со сроком жизни 30 дней (`SESSION_TTL_SECONDS = 2592000`).
   * И FastAPI, и Go WebRTC читают сессию из Redis за `<1мс`. Запрещено выполнять повторный дорогостоящий Argon2id хеш или нагружать PostgreSQL при каждом запросе/сокете.
   * При выходе из аккаунта (logout) сессия немедленно удаляется из Redis.

3. **Отсутствие 500-х ошибок**:
   * Ошибки валидации пользовательского ввода должны возвращать `400 Bad Request` или `422 Unprocessable Entity` с понятным описанием на русском языке.
   * Ошибки авторизации и прав доступа должны возвращать `401 Unauthorized` или `403 Forbidden`.
   * Несуществующие ресурсы отдают чистый JSON `404 Not Found`.
   * Любые исключения в Go перехватываются `middleware.Recoverer` и логируются; падения процесса недопустимы.

4. **Next.js 16: Proxy вместо Middleware**:
   * В Next.js 16 используется файл [frontend/src/proxy.ts](file:///e:/Projects/vondic/frontend/src/proxy.ts). Создавать `src/middleware.ts` нельзя — одновременное наличие обоих файлов вызывает ошибку сборки Turbopack.
   * CSP-заголовки прописываются централизованно в `src/proxy.ts` и `next.config.ts`.

5. **Модульность фронтенда**:
   * Не писать прямые инлайн `fetch('/api/...')` внутри UI-компонентов. Все запросы выносятся в типизированные модули в [frontend/src/lib/api/](file:///e:/Projects/vondic/frontend/src/lib/api/) (`auth.service.ts`, `chat.service.ts`, `channels.service.ts` и т.д.) через `apiClient`, автоматически инжектирующий заголовки и обрабатывающий ошибки.

6. **Чистота репозитория**:
   * Запрещено коммитить каталоги `.venv`, `node_modules`, `.next`, `__pycache__`, `.pytest_cache`, `*.tsbuildinfo`, временные патч-скрипты, файлы баз данных (`*.db`, `*.rdb`) и секреты (`.env`, `*.key`, `*.crt`).
