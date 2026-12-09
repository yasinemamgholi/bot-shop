from aiogram.fsm.state import State, StatesGroup


class ReceiptUpload(StatesGroup):
    """Waiting for the receipt photo/document of one order. FSM data: n (order number)."""

    waiting = State()


class CardInput(StatesGroup):
    """Owner adding a payment card. FSM data: draft dict."""

    value = State()


class StaffOrderInput(StatesGroup):
    """Staff typing a rejection reason, tracking code or cancel reason. FSM data: kind, n, s, p."""

    value = State()
