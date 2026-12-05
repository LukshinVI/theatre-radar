"""Isolated synthetic ticket-return demonstration; never a live inventory path."""
from datetime import timedelta, timezone

from theatre_radar import delivery
from theatre_radar.catalog import Performance, Production, Subscription
from theatre_radar.event_state import apply_observation, current_status, pending
from theatre_radar.geometry import Layout, Position, build_graph
from theatre_radar.inventory import Observation, Seat, Snapshot, Status
from theatre_radar.matching import TicketFilter
from theatre_radar.storage import Store


def _require(condition):
    if not condition:
        raise RuntimeError("synthetic scenario invariant failed")


def run(now):
    """Exercise the real core using a fresh, private in-memory database.

    All names, prices, seats and observations are invented. The delivery
    boundary is acknowledged locally, never via an external transport.
    """
    if now.utcoffset() is None:
        raise ValueError("timezone-aware time required")
    now = now.astimezone(timezone.utc)
    store = Store(":memory:")
    try:
        owner = "synthetic-owner"
        prod = Production("demo-production", "demo-theatre", "demo-work",
                          "Учебный спектакль", city="demo-city")
        show = Performance("synthetic-demo", "demo-event", prod.id,
                           now+timedelta(days=7))
        graph = build_graph(Layout((*show.key, "demo-layout"),
            (Position("A-1", "demo-stalls", "A", 1, 0, 0),
             Position("A-2", "demo-stalls", "A", 2, 1, 0),
             Position("A-3", "demo-stalls", "A", 3, 2, 0)),
            complete=True, ordered=True, explicit_edges=(("A-1","A-2"),("A-2","A-3"))))
        _require(graph is not None)
        store.create(owner, Subscription("demo-sub", production_id=prod.id),
                     TicketFilter(2, 800000, "confirmed", frozenset({"demo-stalls"})), now=now)

        def observe(seconds, free=False, failure=None):
            stamp = now+timedelta(seconds=seconds)
            seats = (Seat("A-1", "free" if free else "sold", 650000),
                     Seat("A-2", "free" if free else "sold", 750000),
                     Seat("A-3", "free" if free else "sold", 900000))
            obs = Observation(Snapshot(*show.key, stamp, seats, True, True, True,
                                       failure), "demo-layout")
            _require(apply_observation(store, prod, show, obs, stamp, graph=graph))
            return stamp

        def simulated_delivery(stamp):
            _require(len(pending(store, stamp)) == 1)
            lease = delivery.claim(store, owner, stamp)
            _require(lease is not None)
            notice = delivery.begin(store, lease, stamp)
            _require(notice is not None)
            option = notice.payload["option"]
            _require(option["seats"] == ["A-1","A-2"] and
                     option["prices_kopecks"] == [650000,750000] and
                     option["adjacency"] == "confirmed")
            _require(delivery.finish(store, lease, delivery.Outcome.DELIVERED, stamp))
            _require(not pending(store, stamp))
            return option

        stamp = observe(0)
        _require(current_status(store, show.key, stamp) == Status.SOLD_OUT)
        _require(not pending(store, stamp))
        stamp = observe(1, failure=Status.ERROR)
        _require(current_status(store, show.key, stamp) == Status.ERROR)
        _require(not pending(store, stamp))
        option = simulated_delivery(observe(2, free=True))
        _require(not pending(store, observe(3, free=True)))
        _require(not pending(store, observe(4)))
        simulated_delivery(observe(5, free=True))
        price = [v//100 for v in option["prices_kopecks"]]
        return (
            "🧪 ДЕМОНСТРАЦИЯ · ВСЕ ДАННЫЕ ВЫМЫШЛЕНЫ\n"
            "Это не реальные билеты. Покупка недоступна.\n\n"
            f"Спектакль: {prod.title}\n"
            "Условия: 2 соседних места, до 8 000 ₽ за билет.\n\n"
            "1. Все места заняты — уведомления нет.\n"
            "2. Ошибка источника — наличие неизвестно, уведомления нет.\n"
            "3. Возврат мест — найдено подходящее предложение.\n"
            f"Места: {' и '.join(option['seats'])} (учебный партер).\n"
            f"Цены: {price[0]} ₽ и {price[1]} ₽; всего {sum(price)} ₽.\n"
            "Соседство подтверждено только вымышленной схемой.\n"
            "Отправка уведомления смоделирована локально.\n"
            "4. Те же места — повторного уведомления нет.\n"
            "5. Места снова заняты, затем вернулись — новое учебное уведомление.\n\n"
            "Реальный мониторинг отключён. Ваши подписки и календарь не изменены."
        )
    finally:
        store.close()
