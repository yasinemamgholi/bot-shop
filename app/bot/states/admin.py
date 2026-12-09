from aiogram.fsm.state import State, StatesGroup


class ProductWizard(StatesGroup):
    """Creating a product. Draft data lives in FSM data until the final confirmation."""

    category = State()
    name = State()
    description = State()
    price = State()
    variants_choice = State()
    sku = State()
    stock = State()
    v_title = State()
    v_sku = State()
    v_stock = State()
    v_price = State()
    v_more = State()
    photos = State()
    preview = State()


class AdminInput(StatesGroup):
    """One free-text/number answer for an edit action. FSM data: kind + target ids."""

    value = State()
    confirm = State()  # price change confirmation (new value kept in FSM data)
    photo = State()  # waiting for a photo to add to an existing product


class ShippingInput(StatesGroup):
    """One free-text answer for shipping-method create/edit. FSM data: k (field) + sid."""

    value = State()


class ProductSearch(StatesGroup):
    query = State()


class AdminMgmt(StatesGroup):
    """Owner adding an administrator: waits for the numeric Telegram id (FSM data: tid, roles)."""

    tid = State()


class RoleMgmt(StatesGroup):
    """Creating a role: waits for its name."""

    name = State()


class CouponWizard(StatesGroup):
    """Creating a coupon: code -> kind (button) -> value -> cap (percent only) -> minimum -> total limit
    -> per-user limit -> validity days. Draft in FSM data `cw`."""

    code = State()
    value = State()
    cap = State()
    minimum = State()
    limit = State()
    per_user = State()
    days = State()


class BroadcastWizard(StatesGroup):
    """Composing a broadcast. Draft in FSM data `bc` = {au, text, photo}."""

    text = State()
    photo = State()
    preview = State()


class ImportFlow(StatesGroup):
    """Bulk import: `file` waits for the .xlsx (FSM data io_kind); `confirm` holds a validated preview
    (io_kind, io_file = Telegram file id, io_sha = SHA-256 of the previewed bytes)."""

    file = State()
    confirm = State()


class SettingInput(StatesGroup):
    """Waiting for the new value of one store setting (FSM data `set_key`)."""

    value = State()
