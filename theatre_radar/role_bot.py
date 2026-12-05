"""Offline role-separated UI for exactly one admin and one recipient.

The identities must be configured by a trusted caller. This is not a
multi-recipient Telegram runner or enrollment mechanism.
"""
from theatre_radar import activity, reminder_history, subscription_filters as extra
from theatre_radar.bot_commands import _line
from theatre_radar.button_bot import ButtonBot, PAGE
from theatre_radar.storage import Conflict

ADMIN_ACTIONS = frozenset({
    "menu", "sales", "sale_targets", "sale_pick", "sale_date", "sale_period",
    "sale_url", "sale_save", "sale_view", "sale_edit", "sale_delete", "sale_remove",
    "status", "ticket_demo", "inspect", "inspect_sub", "activity", "reminder_status",
})
RECIPIENT_ACTIONS = frozenset({
    "menu", "targets", "list", "pick", "qty", "budget", "adj", "save", "sub",
    "edit", "edit_filters", "toggle", "delete", "confirm_delete", "filters",
    "confirm", "filter_dates", "filter_days", "filter_city", "filter_sectors",
    "set_dates", "set_days", "set_city", "set_sectors", "sales", "sale_view",
    "sale_remind", "found", "ticket_demo",
})
LABELS = {
    "interaction": "Взаимодействие с ботом",
    "subscription_created": "Создана подписка",
    "subscription_edited": "Изменена подписка",
    "subscription_toggled": "Изменена активность подписки",
    "subscription_deleted": "Удалена подписка",
    "calendar_view": "Просмотр календаря",
    "reminder_toggled": "Изменены напоминания",
    "demo_view": "Запуск демонстрации",
}


class RoleBot(ButtonBot):
    def __init__(self, store, targets, *, admin, recipient, actor):
        if (any(type(x) is not int or not 1 <= x < 2**63 for x in (admin,actor))
                or (recipient is not None and (type(recipient) is not int or not 1 <= recipient < 2**63))
                or admin == recipient or actor not in (admin,recipient)):
            raise ValueError("invalid role identities")
        super().__init__(store, targets, actor)
        self.admin_id = admin
        self.admin = actor == admin
        self.recipient = str(recipient) if recipient is not None else None
        # One recipient in this private demo. Calendar and reminder rows
        # share that namespace; only the admin can mutate announcements.
        self.calendar_owner = self.recipient
        self.calendar_write = self.admin
        self.calendar_remind = not self.admin

    def _menu(self, now):
        if self.admin:
            return self._render(now, "Theatre Radar · Администратор\nМониторинг билетов отключён.",
                                [("📅 Управление календарём", ["sales", 0]),
                                 ("📋 Подписки пользователя", ["inspect", 0]),
                                 ("📜 Журнал действий", ["activity"]),
                                 ("🔔 Состояние напоминаний", ["reminder_status"]),
                                 ("📊 Состояние сервиса", ["status"]),
                                 ("🧪 Демонстрация", ["ticket_demo"])])
        return self._render(now, "Theatre Radar · тестовый режим\n"
                            "Администратор видит ваши подписки, действия в сервисе и статусы напоминаний. "
                            "Произвольные сообщения в журнал действий не записываются.\n"
                            "Реальный мониторинг отключён.",
                            [("🎭 Добавить подписку", ["targets", 0]),
                             ("📋 Мои подписки", ["list", 0]),
                             ("📅 Календарь продаж", ["sales", 0]),
                             ("🎟 Найденные билеты", ["found"]),
                             ("🧪 Демонстрация", ["ticket_demo"])])

    def _action(self, now, action, draft):
        cmd, *args = action
        if cmd not in (ADMIN_ACTIONS if self.admin else RECIPIENT_ACTIONS):
            raise ValueError("role denied")
        if cmd == "inspect":
            page = args[0]
            values = self.store.list(self.recipient)
            choices = [(_line(s, self.targets.values()).splitlines()[0],
                        ["inspect_sub", s.selector.id, s.revision])
                       for s in values[page*PAGE:(page+1)*PAGE]]
            if page:
                choices.append(("⬅ Назад", ["inspect", page-1]))
            if (page+1)*PAGE < len(values):
                choices.append(("Далее ➡", ["inspect", page+1]))
            return self._render(now, "Подписки пользователя · только просмотр"
                                + ("\nСписок пуст." if not values else ""),
                                choices+[("Главное меню", ["menu"])])
        if cmd == "inspect_sub":
            saved = next((s for s in self.store.list(self.recipient)
                          if (s.selector.id,s.revision) == tuple(args)), None)
            if saved is None:
                raise Conflict("stale inspection")
            return self._render(now, _line(saved, self.targets.values())+"\n"
                                +extra.describe(extra.snapshot(saved.selector,saved.tickets)),
                                [("Назад", ["inspect", 0]), ("Главное меню", ["menu"])])
        if cmd == "activity":
            rows = activity.recent(self.store, self.recipient)
            text = "\n".join(f"{stamp[:16].replace('T',' ')} UTC · {LABELS[action]}"
                             for stamp,action in rows)
            return self._render(now, "Последние действия · до 10 записей\n"+(text or "Нет действий."),
                                [("Главное меню", ["menu"])])
        if cmd == "reminder_status":
            rows = self.store.db.execute(
                "SELECT phase,count(*) FROM sale_reminders WHERE owner=? GROUP BY phase",
                (self.recipient,)).fetchall()
            names = {"pending":"Ожидают", "sending":"Отправляются", "sent":"Приняты транспортом",
                     "uncertain":"Неизвестный результат", "held":"Приостановлены",
                     "expired":"Истекли", "disabled":"Отключены"}
            return self._render(now, "Текущие напоминания пользователя\n"
                                +("\n".join(f"{names[k]}: {v}" for k,v in rows) or "Нет записей."),
                                [("Главное меню", ["menu"])])
        panel = super()._action(now, action, draft)
        if not self.admin:
            kind = {"save": "subscription_edited" if "id" in draft else "subscription_created",
                    "toggle":"subscription_toggled", "confirm_delete":"subscription_deleted",
                    "sales":"calendar_view", "sale_view":"calendar_view",
                    "sale_remind":"reminder_toggled", "ticket_demo":"demo_view"}.get(cmd)
            if kind is not None:
                activity.record(self.store, self.recipient, now, kind)
        return panel

    def handle(self, update, now):
        with self.store.transaction():
            panel = super().handle(update, now)
            if panel is not None and not self.admin:
                activity.record(self.store, self.recipient, now, "interaction")
            return panel

class EnrolledBot(RoleBot):
    """A fresh handler bound to current enrollment; no cached membership."""
    def __init__(self, policy, targets, actor):
        self.policy = policy
        super().__init__(policy.store, targets, admin=policy.admin,
                         recipient=policy.state().recipient, actor=actor)
        self.calendar_owner = policy.calendar_owner

    def _menu(self, now):
        if not self.admin:
            return super()._menu(now)
        choices = [("👤 Управление доступом", ["access"]),
                   ("📅 Управление календарём", ["sales", 0])]
        if self.recipient is not None:
            choices += [("📋 Подписки пользователя", ["inspect", 0]),
                        ("📜 Журнал действий", ["activity"]),
                        ("🔔 Состояние напоминаний", ["reminder_status"]),
                        ("🔔 История уведомлений", ["history"])]
        choices += [("📊 Состояние сервиса", ["status"]),
                    ("🧪 Демонстрация", ["ticket_demo"])]
        return self._render(now, "Theatre Radar · Администратор\nМониторинг билетов отключён.", choices)

    def _access(self, now):
        state = self.policy.state()
        back = [("Главное меню", ["menu"])]
        if state.recipient is not None:
            return self._render(now, "Пользователь подключён.",
                                [("Отозвать доступ", ["access_confirm", state.revision])]+back)
        active = state.invitation_expires is not None and state.invitation_expires > now
        choices = [("Создать новое приглашение" if active else "Создать приглашение",
                    ["access_issue", state.revision])]
        if active:
            choices.append(("Отменить приглашение", ["access_revoke", state.revision]))
        return self._render(now, "Пользователь не подключён.", choices+back)

    def _action(self, now, action, draft):
        cmd, *args = action
        state = self.policy.state()
        if not self.admin and state.recipient != self.owner:
            raise ValueError("access revoked")
        if cmd.startswith("access"):
            if not self.admin:
                raise ValueError("role denied")
            if cmd == "access":
                return self._access(now)
            if cmd == "access_issue":
                code = self.policy.issue(self.owner, args[0], now)
                return self._render(now, "Передайте код лично. Действует 30 минут.\n/join "+code,
                                    [("Управление доступом", ["access"]), ("Главное меню", ["menu"])])
            if cmd == "access_confirm" and args[0] == state.revision and state.recipient is not None:
                return self._render(now, "Отозвать доступ и отключить напоминания?",
                                    [("Подтвердить отзыв", ["access_revoke", state.revision]),
                                     ("Отмена", ["access"])])
            if cmd == "access_revoke":
                self.policy.revoke(self.owner, args[0])
                return self._access(now)
            raise ValueError("invalid access action")
        if cmd in ("inspect","inspect_sub","activity","reminder_status","history") and self.admin:
            if state.recipient is None or str(state.recipient) != self.recipient:
                raise ValueError("no current enrolled recipient")
        if cmd == "history":
            if not self.admin:
                raise ValueError("role denied")
            labels = {"delivered":"Принято Telegram", "rate_limited":"Ограничение частоты",
                      "rejected":"Отклонено", "uncertain":"Неизвестный результат"}
            rows = reminder_history.recent(self.store, self.recipient)
            lines = [f"{stamp[:16].replace('T',' ')} UTC · {label}\n"
                     f"Открытие {opens[:16].replace('T',' ')} МСК · за {minutes} мин. · {labels[outcome]}"
                     for stamp,label,opens,minutes,outcome in rows]
            return self._render(now, "История напоминаний · последние 10 попыток\n"
                                "Принято Telegram не означает прочтение.\n"+("\n\n".join(lines) or "Нет записей."),
                                [("Главное меню", ["menu"])])
        return super()._action(now, action, draft)

    def handle(self, update, now):
        with self.store.transaction():
            if not self.admin and self.policy.state().recipient != self.owner:
                return None
            return super().handle(update, now)
