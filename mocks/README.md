# Заглушки и моки

В демо-реализации реально работают все 5 бизнес-сервисов и API Gateway.
Замоканными остаются только внешние и инфраструктурные компоненты:

| Компонент | Чем заменён | Где смотреть |
|---|---|---|
| Apache Kafka | `services/common/events.py` — in-memory EventBus (at-least-once, дедупликация по `eventId`) | `services/common/events.py` |
| ЮKassa | `POST /api/v1/payments/provider/webhook`, подпись `X-Provider-Signature: demo-secret` | `services/payment/app.py` |
| FCM / SMS.ru | запись в таблицу `notifications` вместо реальной отправки | `services/notification/app.py` |
| Keycloak | не включён в демо, роли не проверяются | контракты в `api/` |
| Kong | минимальный FastAPI-прокси `/api/v1/**` | `services/gateway/app.py` |
| Яндекс.Карты | фиксированный ETA 30 минут | `services/delivery/app.py` |

WireMock/MockServer не требуются: внешних HTTP-зависимостей, которые нужно
имитировать отдельным процессом, в демо нет. Если понадобится, webhook ЮKassa
уже отделён от кода и может быть направлен на WireMock без изменений сервисов.
