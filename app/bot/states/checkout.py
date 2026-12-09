from aiogram.fsm.state import State, StatesGroup


class AddressWizard(StatesGroup):
    """Adding a delivery address during checkout. Draft answers live in FSM data under `co`."""

    name = State()
    phone = State()
    province = State()
    city = State()
    address = State()
    postal = State()


class CouponEntry(StatesGroup):
    """Customer typing a discount code during checkout (the chosen code is kept in FSM data `co`)."""

    code = State()
