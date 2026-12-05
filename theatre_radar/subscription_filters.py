"""Optional subscription filter editing; no provider-specific mappings."""
from dataclasses import replace
from datetime import datetime, timedelta
import re

from theatre_radar.sales_calendar import MSK

DAYS = ("Пн", "Вт", "Ср", "Чт", "Пт", "Сб", "Вс")
DATE = r"[0-9]{2}\.[0-9]{2}\.[0-9]{4}"
WINDOW = re.compile(r"(" + DATE + r")(?: - (" + DATE + r"))?\Z")


def date_window(text):
    """Inclusive Moscow calendar dates, stored as half-open instant bounds."""
    match = WINDOW.fullmatch(text)
    if match is None:
        raise ValueError("invalid date window")
    start = datetime.strptime(match[1], "%d.%m.%Y").replace(tzinfo=MSK)
    end = datetime.strptime(match[2] or match[1], "%d.%m.%Y").replace(tzinfo=MSK)
    if end < start or end.year > 9998:
        raise ValueError("invalid date window")
    return [start.isoformat(), (end+timedelta(days=1)).isoformat()]


def identifier(text):
    if (not isinstance(text, str) or not 1 <= len(text) <= 128
            or text != text.strip() or not all(c.isprintable() for c in text)):
        raise ValueError("invalid catalog identifier")
    return text


def sectors(text):
    values = [identifier(part.strip()) for part in text.split(";")]
    if len(values) > 8 or len(set(values)) != len(values):
        raise ValueError("invalid sector list")
    return sorted(values)


def weekdays(text):
    values = text.split()
    if not values or any(v not in "1234567" or len(v) != 1 for v in values):
        raise ValueError("invalid weekday selection")
    if len(set(values)) != len(values):
        raise ValueError("duplicate weekday")
    result = sorted(int(v)-1 for v in values)
    return None if len(result) == 7 else result


def snapshot(selector, tickets=None):
    return {"city": selector.city,
            "dates": [x.isoformat() if x is not None else None
                      for x in (selector.from_at, selector.until_at)],
            "days": sorted(selector.weekdays) if selector.weekdays is not None else None,
            "sectors": sorted(tickets.sectors) if tickets and tickets.sectors is not None else None}


def city_locked(selector):
    return selector.city is not None and not any(
        getattr(selector, key) is not None
        for key in ("production_id", "theatre_id", "work_id", "person_id", "genre"))


def apply(selector, tickets, values):
    city = values["city"]
    if city_locked(selector) and city != selector.city:
        raise ValueError("cannot remove primary city selector")
    start, end = (datetime.fromisoformat(x) if x is not None else None for x in values["dates"])
    days, areas = values["days"], values["sectors"]
    return (replace(selector, city=city, from_at=start, until_at=end,
                    weekdays=frozenset(days) if days is not None else None),
            replace(tickets, sectors=frozenset(areas) if areas is not None else None))


def describe(values):
    start, end = (datetime.fromisoformat(x).astimezone(MSK) if x else None for x in values["dates"])
    date_text = "любые"
    if start or end:
        # Existing external callers may have non-midnight bounds. Do not
        # misrepresent those as whole inclusive days.
        if start and end and all(x.hour == x.minute == x.second == x.microsecond == 0
                                 for x in (start, end)):
            date_text = f"{start:%d.%m.%Y} — {end-timedelta(days=1):%d.%m.%Y} (МСК)"
        else:
            date_text = (f"с {start:%d.%m.%Y %H:%M} МСК" if start else "без начала")
            date_text += (f", до {end:%d.%m.%Y %H:%M} МСК (не включая)" if end else ", без конца")
    days = values["days"]
    day_text = "любые" if days is None else ", ".join(DAYS[d] for d in days) or "нет"
    areas = values["sectors"]
    area_text = "любые" if areas is None else "; ".join(areas) or "нет"
    if len(area_text) > 1100:
        area_text = area_text[:1100]+"… (сокращено)"
    return (f"Даты: {date_text}\nДни недели: {day_text}\n"
            f"Город: {values['city'] or 'любой'}\nСекторы: {area_text}")
