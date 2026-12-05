# Theatre Radar

**Персональный мониторинг театрального репертуара и доступности билетов.**

![Stage](https://img.shields.io/badge/stage-research-orange)
![Runtime](https://img.shields.io/badge/runtime-zero%20LLM-blue)
![Language](https://img.shields.io/badge/language-Python-3776AB)

Theatre Radar — проект сервиса, который обнаруживает интересные постановки, отслеживает доступность мест и уведомляет пользователя об изменениях. Вместо постоянного ручного просмотра афиш — подписки на спектакли, театры и режиссёров.

> **Статус:** исследовательский прототип. Доступ к реальным билетным остаткам пока не подтверждён. Сервис не развёрнут.

## Целевые возможности

- Подписки на постановки, режиссёров, театры и произведения.
- Фильтры по датам, стоимости, количеству и расположению мест.
- Обнаружение новых сеансов, начала продаж и возвратов билетов.
- Определение соседства кресел по проверяемой геометрии зала.
- Telegram-уведомления без автоматической покупки.

## Архитектура

```mermaid
flowchart TD
    A[Ticket sources] --> B[Source adapters]
    B --> C[Catalog and validation]
    C --> D[Subscription matching]
    D --> E[Inventory monitoring]
    E --> F[Change detection]
    F --> G[Notification outbox]
    G --> H[Telegram]
    C --> I[(SQLite)]
    E --> I
    F --> I
```

Целевая архитектура: модульный Python-монолит, SQLite, HTTP-first интеграции и браузер только при доказанной необходимости. Схема отражает проектное решение, а не текущую реализацию.

## Engineering principles

| Принцип | Решение |
|---|---|
| Deterministic runtime | Без LLM и платных API моделей |
| Data integrity | UNKNOWN никогда не превращается в SOLD_OUT |
| Evidence-based alerts | Уведомления только на основании проверенных данных |
| Efficient polling | Одна проверка сеанса для всех подписчиков |
| Responsible access | Соблюдение ограничений источников, без обхода защит |
| Operational isolation | Независимость от других сервисов на хосте |

## Initial scope

Ленком, Малый театр, Театр Вахтангова, Большой театр. Покрытие расширяется через адаптеры билетных операторов и каталог репертуара.

## Resource targets

Предварительные цели для небольшого HTTP-only развёртывания: менее 50m CPU в среднем, до 256 MiB RAM, до 1 GiB диска. Это проектные бюджеты, не результаты production-бенчмарков.

## Development

- [Roadmap](ROADMAP.md)
- [Engineering guidelines](AGENTS.md)
- [Changelog](CHANGELOG.md)

Переход к production возможен только после проверки реальных остатков, правил доступа, ресурсного потребления и корректности обработки отказов.

---
*Independent research project. Not affiliated with theatres or ticket providers.*
