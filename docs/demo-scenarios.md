# Демонстрационные сценарии ЛР4

Стенд: **5 сервисов + API Gateway + in-memory брокер**.
Данные: SQLite, по файлу на сервис в `./data/`.
Запуск: `python run.py` → `http://localhost:8080`.

## Что реально, а что замокано

| Компонент | Реализация | Почему |
|---|---|---|
| `catalog-service` | Реальный FastAPI-сервис, SQLite | Каталог, меню, стоп-лист |
| `order-service` | Реальный FastAPI-сервис, SQLite | Заказы, промокоды, сага |
| `payment-service` | Реальный FastAPI-сервис, SQLite | Платежи, возвраты, webhook |
| `delivery-service` | Реальный FastAPI-сервис, SQLite | Назначение курьера, трекинг |
| `notification-service` | Реальный FastAPI-сервис, SQLite | Журнал уведомлений |
| API Gateway | Минимальный FastAPI-прокси | Маршрутизация `/api/v1/**`, как Kong в проекте |
| Kafka | `EventBus` в памяти процесса | Лаборатория разрешает in-memory брокер |
| ЮKassa | Webhook-эндпоинт + подпись `demo-secret` | Внешний платёжный шлюз не нужен |
| FCM / SMS.ru | Запись в журнал `notifications` | Внешняя доставка сообщений не проверяется |
| Keycloak | Не включён в демо | Авторизация описана в ЛР3; в демо роли не проверяются |

Синхронные вызовы между сервисами идут через `httpx.ASGITransport`, то есть по тому же HTTP-контракту, но без сетевых портов. Поэтому вся система поднимается одной командой; при необходимости каждый сервис можно вынести в отдельный контейнер.

## Подготовка

```bash
python -m pip install -r requirements.txt
python run.py
```

Проверка:

```bash
curl http://localhost:8080/health
curl "http://localhost:8080/api/v1/restaurants?city=Москва"
```

Данные можно пересоздать: остановить сервис, удалить `./data`, запустить снова. Или запустить автоматическую демонстрацию:

```bash
python -m services.demo
```

Скрипт сам проходит все три сценария и печатает статусы.

---

## Сценарий 1. Happy path: заказ → оплата → курьер → доставка

**Участники:** order, catalog, payment, delivery, notification.
**Что проверяем:** синхронные вызовы, события, сагу, смену статусов.

### 1. Создать заказ

```bash
curl -X POST http://localhost:8080/api/v1/orders \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: 11111111-1111-4111-8111-111111111111" \
  -H "X-Customer-Id: 00000000-0000-0000-0000-000000000001" \
  -d '{
    "restaurantId": "8f14e45f-ea1d-4c1a-9f0b-2b7f1c3d4e5a",
    "items": [{"menuItemId": 101, "quantity": 2}],
    "deliveryAddress": {"city": "Москва", "street": "Тверская", "house": "12", "lat": 55.7558, "lon": 37.6173},
    "customerPhone": "+79990001122",
    "promoCode": "WELCOME300",
    "paymentMethod": "CARD"
  }'
```

Ожидается `201`, статус `PENDING_PAYMENT`, заполнены `paymentId` и `paymentUrl`, скидка 300 ₽.
Order-service при этом синхронно вызвал catalog (`menu/validate`) и payment (`POST /internal/v1/payments`).

### 2. Подтвердить оплату webhook-ом провайдера

Подставьте `paymentId` из ответа:

```bash
curl -X POST http://localhost:8080/api/v1/payments/provider/webhook \
  -H "Content-Type: application/json" \
  -H "X-Provider-Signature: demo-secret" \
  -d '{
    "providerEventId": "22222222-2222-4222-8222-222222222222",
    "event": "payment.succeeded",
    "payment": {"providerPaymentId": "<paymentId>", "status": "SUCCEEDED"}
  }'
```

Payment публикует `payment.completed`; order по событию переходит в `PAID`.

### 3. Ресторан принимает заказ и отмечает готовность

```bash
curl -X POST http://localhost:8080/api/v1/orders/<orderId>/accept \
  -H "Idempotency-Key: <uuid>"

curl -X POST http://localhost:8080/api/v1/orders/<orderId>/ready \
  -H "Idempotency-Key: <uuid>"
```

Order публикует `order.ready`. Delivery получает событие, синхронно забирает данные выдачи (`GET /internal/v1/orders/{id}/pickup`), назначает курьера и публикует `delivery.courier_assigned`. Заказ переходит в `COURIER_ASSIGNED`.

### 4. Курьер выполняет доставку

```bash
curl http://localhost:8080/api/v1/courier/assignments

curl -X POST http://localhost:8080/api/v1/courier/assignments/<deliveryId>/accept \
  -H "Idempotency-Key: <uuid>"
curl -X POST http://localhost:8080/api/v1/courier/assignments/<deliveryId>/pickup \
  -H "Idempotency-Key: <uuid>"
curl -X POST http://localhost:8080/api/v1/courier/assignments/<deliveryId>/complete \
  -H "Content-Type: application/json" \
  -H "Idempotency-Key: <uuid>" \
  -d '{"deliveryCode":"4821"}'
```

Delivery публикует `delivery.picked_up` и `delivery.completed`; order становится `DELIVERED` и публикует `order.completed`.

### 5. Проверить результат

```bash
curl http://localhost:8080/api/v1/orders/<orderId>
curl "http://localhost:8080/api/v1/notifications?size=50"
```

Ожидается `DELIVERED` и несколько записей в журнале уведомлений.

---

## Сценарий 2. Отказ оплаты: компенсация

1. Создать заказ (как в сценарии 1, но с `X-Customer-Id` другого клиента).
2. Отправить webhook с `event: payment.canceled`.
3. Payment публикует `payment.failed`.
4. Order переводит заказ в `CANCELLED`, откатывает использование промокода (`promo_usage` + `used_count`) и публикует `order.cancelled`.
5. Notification пишет уведомление клиенту.

Проверка:

```bash
curl http://localhost:8080/api/v1/orders/<orderId>   # CANCELLED
```

В БД `data/order.db` значение `promo_code.used_count` возвращается к прежнему.

---

## Сценарий 3. Нет свободного курьера: возврат денег

Этот сценарий удобнее запускать скриптом, потому что демо-хук управления курьерами не публикуется через Gateway:

```bash
python -m services.demo
```

Что происходит:

1. В delivery через внутренний демо-хук отключаются свободные курьеры.
2. Заказ создаётся и оплачивается успешно.
3. Ресторан принимает заказ и отмечает `READY`.
4. Delivery не находит курьера, создаёт доставку в статусе `FAILED` и публикует `delivery.assignment_failed`.
5. Order переводит заказ в `REFUNDING`, синхронно вызывает возврат в payment, откатывает промокод и публикует `order.cancelled`.
6. Payment публикует `payment.refunded`; order становится `REFUNDED`.
7. Notification отправляет клиенту сообщение о возврате.

Ожидаемые статусы: заказ `REFUNDED`, платёж `REFUNDED`, `used_count` промокода восстановлен.

---

## Сценарий 4. Идемпотентность

Повторный `POST /api/v1/orders` с тем же `Idempotency-Key` и тем же телом возвращает тот же заказ (`201`, тот же `id`).
Тот же ключ с другим телом возвращает `409` и `application/problem+json` с кодом `IDEMPOTENCY_KEY_REUSED`.
Без заголовка — `400 IDEMPOTENCY_KEY_REQUIRED`.

Аналогично работают создание платежа и возврата.

---

## Тесты

```bash
python -m pytest
```

Покрыто:

- unit-тесты расчёта фиксированной и процентной скидки, минимальной суммы и повторного использования промокода;
- happy path через Gateway (5 сервисов, 3 синхронных вызова, 6 групп событий);
- отказ оплаты и откат промокода;
- отсутствие курьера и возврат платежа;
- идемпотентность и единая модель ошибок `Problem`;
- стоп-лист каталога;
- закрытость внутренних эндпоинтов `/internal/**` от Gateway.

Ожидаемый результат: **26 passed** (10 интеграционных + 16 unit по сервисам).

---

## Соответствие требованиям ЛР4

| Требование | Где реализовано |
|---|---|
| ≥ 4 бизнес-сервиса | 5: catalog, order, payment, delivery, notification |
| Своё хранилище у каждого | `data/<service>.db`, отдельные схемы |
| ≥ 3 синхронных взаимодействия | order→catalog, order→payment, delivery→order |
| ≥ 2 асинхронных | 6 групп событий через `EventBus` |
| Сквозной сценарий с 3+ сервисами и сбоем | happy path + отказ оплаты + нет курьера |
| Клиент только через Gateway | все внешние запросы идут на `/api/v1/**` |
| Idempotency-Key | создание заказа, платежа, возврата, действия курьера |
| Единая модель ошибок | `services/common/errors.py`, RFC 9457 |
| Моки и заглушки | ЮKassa webhook, FCM/SMS через журнал, in-memory брокер |
