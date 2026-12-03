# Factory Optimizer Frontend

Простой статический интерфейс для опубликованного FastAPI на Render.

## Файлы
- `index.html` — структура страницы
- `style.css` — оформление
- `script.js` — загрузка материалов, запрос оптимизации и SVG-чертёж

## Подключение
В начале `script.js` задан адрес:
`https://factory-optimizer-api.onrender.com`

Если адрес Render изменится, поменяйте `API_URL`.

## Требования к API
Frontend ожидает:
- `GET /api/materials` → `{"materials": ["Steel", "..."]}`
- `POST /api/optimize` с JSON `{"target":"Steel","quantity":1,"seed":null}`

Ответ оптимизации должен содержать поля:
- `verified`
- `modules`: объекты с `X`, `Y`, `length`, `width`, `rotation`, `unit`
- `conveyors`: объекты с `path`, где каждая точка — `[x, y]`
- `score`, `bounding_area`, `total_seconds`, `pbc_score`

Каталог `/api/materials` в текущем API, описанном ранее, должен возвращать `{"materials": engine.catalog}`.

## Публикация на Netlify
1. Положите папку `frontend` в GitHub-репозиторий проекта.
2. В Netlify импортируйте этот репозиторий.
3. Publish directory: `frontend`
4. Build command оставьте пустым.
5. В Render задайте `FRONTEND_ORIGIN` равным адресу опубликованного сайта Netlify.

Если Netlify-адрес отличается от указанного в `FRONTEND_ORIGIN`, браузер заблокирует запросы из-за CORS.
