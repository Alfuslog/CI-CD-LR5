# CI/CD (ЛР5)

Репозиторий: <https://github.com/Alfuslog/CI-CD-LR5>
Пайплайн: <https://github.com/Alfuslog/CI-CD-LR5/actions/workflows/ci.yml>

[![CI/CD](https://github.com/Alfuslog/CI-CD-LR5/actions/workflows/ci.yml/badge.svg)](https://github.com/Alfuslog/CI-CD-LR5/actions/workflows/ci.yml)

## 1. Выбор платформы

**GitHub Actions**, потому что:

- репозиторий уже на GitHub — не нужна отдельная CI-система и вебхуки;
- для публичного репозитория раннеры бесплатны, Docker доступен на `ubuntu-latest`;
- встроенный `GITHUB_TOKEN` даёт публикацию в **GHCR** без хранения паролей в коде;
- матрицы (`strategy.matrix`) позволяют одним шаблоном покрыть все сервисы;
- есть кэш pip и кэш слоёв Docker (`type=gha`), статус-бейджи и логи прогонов.

## 2. Структура пайплайна

Файл: [`.github/workflows/ci.yml`](../.github/workflows/ci.yml).

| Этап | Job | Что делает |
|---|---|---|
| Сборка/проверки | `lint` | Redocly lint всех OpenAPI (`api/*.yaml`), `compileall` кода сервисов |
| Тестирование | `unit` (матрица 6) | unit-тесты каждого сервиса: `tests/unit/test_<service>.py` (catalog, order, payment, delivery, notification, gateway) |
| Тестирование | `integration` | полный прогон `pytest` (26 тестов: сага, компенсации, идемпотентность, Gateway) |
| Упаковка + публикация | `package` (матрица 6) | сборка Docker-образа каждого сервиса и общего `app`; на `main` — push в GHCR |
| Деплой | `deploy-staging` | только на `main`: `docker compose -f docker-compose.staging.yml up` из образа реестра, ожидание `/health`, smoke-тест `scripts/smoke.py`, затем `down -v` |

Зависимости: `package` ждёт `lint + unit + integration`; `deploy-staging` ждёт `package`.
Если тест падает — образы не собираются и не публикуются, деплой не выполняется.

**Триггеры:** `push` в `main` и любой `pull_request`.
**Concurrency:** повторный пуш в ту же ветку отменяет предыдущий прогон.

## 3. CD-часть

- Образы: `ghcr.io/alfuslog/foodflow-<service>:<commit-sha>` и `:latest`
  (`catalog`, `order`, `payment`, `delivery`, `notification`, `app`).
- Per-service образы собираются из `docker/Dockerfile.service` (build-arg `SERVICE`),
  общий стенд — из корневого `Dockerfile`.
- Staging-окружение: `docker-compose.staging.yml` на раннере, образ берётся **из реестра**
  по тегу коммита (`IMAGE_TAG`), том именованный — окружение чистое каждый прогон.
- Проверка деплоя: `GET /health` + сквозной smoke-сценарий (заказ → оплата → курьер → `DELIVERED`).

## 4. Секреты

- В репозитории **нет секретов**. Публикация в GHCR и деплой используют встроенный
  `secrets.GITHUB_TOKEN` с правом `packages: write` (выдаётся раннеру на время job).
- `demo-secret` в webhook — учебная подпись заглушки ЮKassa, не production-секрет.
- Реальные секреты (если появятся) добавляются в Settings → Secrets and variables → Actions
  и подставляются как `${{ secrets.NAME }}`; в код и логи не попадают.

## 5. Кэширование

- `actions/setup-python` с `cache: pip` — зависимости не качаются заново.
- `docker/build-push-action` с `cache-from/cache-to: type=gha,scope=<service>` —
  кэш слоёв образа отдельно на каждый сервис.

## 6. Как проверить locally

```bash
python -m pip install -r requirements.txt
python -m pytest                         # 26 тестов
npx @redocly/cli lint "api/*.yaml"       # линт контрактов
docker build -t foodflow-order --build-arg SERVICE=order -f docker/Dockerfile.service .
docker compose up --build                # локальный стенд
python scripts/smoke.py                  # smoke против localhost:8080
```

Пайплайн повторяет эти же шаги на раннере; локальный прогон эквивалентен CI без публикации.

## 7. Прогоны

- **Успешный** (push в main, все 15 job зелёные, включая staging):
  <https://github.com/Alfuslog/CI-CD-LR5/actions/runs/48947717050>
- **Неуспешный** (PR #1 с падающим тестом):
  <https://github.com/Alfuslog/CI-CD-LR5/actions/runs/48947759167>
- Первый прогон <https://github.com/Alfuslog/CI-CD-LR5/actions/runs/48946749633> упал на
  `package`: GHCR требует lowercase в имени репозитория образа (`Alfuslog` → `alfuslog`).
  Исправлено шагом lowercasing в `ci.yml` — пример реальной ошибки конфигурации и её починки.

Логи сохранены в [`cicd-runs/`](cicd-runs/):

- `success-summary.log` — `26 passed`, Redocly `Woohoo`, `SMOKE OK`, `health ok`;
- `staging-deploy.log` — полный лог CD-этапа (compose из GHCR + smoke);
- `failure-48947759167.log` — AssertionError падающего unit-теста.

## 8. Демонстрация неуспешного прогона

PR: <https://github.com/Alfuslog/CI-CD-LR5/pull/1> (ветка `demo/failing-test`).
В ней намеренно сломан unit-тест order (`assert discount == 99999` вместо `30000`).

Что показывает пайплайн:

1. `Unit / order` падает с `AssertionError: assert 30000 == 99999`;
2. `Integration` тоже красный (полный прогон включает unit-тесты);
3. `fail-fast: false` — остальные матричные job дорабатывают, видно область поломки;
4. `package` и `deploy-staging` **skipped** (зависят от тестов) — битый артефакт не публикуется и не деплоится;
5. PR получает красный check; после исправления теста прогон зеленеет — цикл CI замкнулся.
