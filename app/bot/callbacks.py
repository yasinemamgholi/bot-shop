"""Structured, compact callback payloads (Telegram limit: 64 bytes).

Every field is an int or a short enum value; handlers never parse strings by hand.
Customer-facing data is public, so these carry no authorization-sensitive state; ownership
checks happen server side for cart/orders in later phases.
"""
from typing import Annotated

from aiogram.filters.callback_data import CallbackData
from pydantic import Field

# Ids are PostgreSQL INTEGER; anything outside this range is forged and must fail to parse
# (the callback then falls through to the stale-button fallback) instead of reaching the DB.
Id = Annotated[int, Field(ge=0, le=2_147_483_647)]
PageNo = Annotated[int, Field(ge=0, le=100_000)]


class Nav(CallbackData, prefix="nv"):
    """Top-level shop navigation: 'home' (root categories), 'noop' (inert label button)."""

    to: str


class CatCb(CallbackData, prefix="ct"):
    """Open a category: its sub-categories if any, otherwise its products."""

    id: Id
    page: PageNo = 1


class ListCb(CallbackData, prefix="ls"):
    """A paginated product list. `s` is a Scope value, `sid` a category id (0 otherwise)."""

    s: str
    sid: Id = 0
    page: PageNo = 1


class ProdCb(CallbackData, prefix="pr"):
    """Open a product. Origin (`s`, `sid`, `page`) lets Back return to the exact list."""

    id: Id
    s: str = "c"
    sid: Id = 0
    page: PageNo = 1
    v: Id = 0  # selected variant id, 0 = none yet
    img: Annotated[int, Field(ge=0, le=1000)] = 0  # gallery index
    buy: Annotated[int, Field(ge=0, le=1)] = 0  # 1 = add the (selected) variant to the cart first


class SearchCb(CallbackData, prefix="se"):
    """Paginate search results; the query itself lives in FSM (it can exceed 64 bytes)."""

    page: PageNo = 1


class CartCb(CallbackData, prefix="ca"):
    """Cart actions. They carry only a variant id and a TARGET quantity, never "+1", so a
    repeated or stale tap cannot change the result twice. The cart owner is always the caller.

    a: v view | set (v, q) | rm (v) | clr ask | clry confirm | ok accept prices | fx fix | go checkout
    """

    a: str
    v: Id = 0
    q: Annotated[int, Field(ge=0, le=1000)] = 0
    r: Id = 0  # cart revision the customer was looking at (ok / go); 0 = not bound


# ----------------------------------------------------------------------------- admin
# Admin callbacks carry no authority: every handler re-checks permissions server side.


class AdmNav(CallbackData, prefix="an"):
    """home | prod | cat | low | plist (back to the last product list) | noop | cancel"""

    to: str


class AdmList(CallbackData, prefix="al"):
    """Admin product list. c = category filter (0 = all), ar = archived view, q = search results."""

    c: Id = 0
    ar: Annotated[int, Field(ge=0, le=1)] = 0
    q: Annotated[int, Field(ge=0, le=1)] = 0
    p: PageNo = 1


class AdmProd(CallbackData, prefix="ap"):
    """An action on a product (a = action code), optionally on one variant / image (x)."""

    a: str
    id: Id = 0
    x: Id = 0


class AdmPick(CallbackData, prefix="pk"):
    """Category picker. p = purpose: w (new product wizard), f (list filter), m (move product).
    a = o (open category) | s (select category). pid = product id for 'm'."""

    p: str
    a: str
    id: Id = 0
    pid: Id = 0


class AdmCat(CallbackData, prefix="ac"):
    """Category management. a: o open, new, rn rename, tg toggle active, dl ask delete, dly confirm."""

    a: str
    id: Id = 0


class AdmWiz(CallbackData, prefix="aw"):
    """Product-creation wizard controls: back, cancel, skip, yes, no, more, done, pub, draft, fe, bs."""

    a: str


class CoCb(CallbackData, prefix="co"):
    """Checkout steps. Only ids and the cart revision travel in callbacks; the selected method and
    address are kept in FSM and re-validated (ownership, active) on every step.

    a: sm pick shipping (id) | ad pick address (id) | an new address | ar remove address (id)
       ary confirm remove | bk back | ca cancel address entry | pay confirm
       cp ask coupon | cc cancel coupon entry | cx remove coupon
    """

    a: str
    id: Id = 0
    r: Id = 0


class AdmShip(CallbackData, prefix="ash"):
    """Owner shipping-method management. a: o open (0 = list) | new | tg toggle | dl ask delete |
    dly confirm | fn name | ff fee | fi icon | fd description | fa free-above | fq requires address"""

    a: str
    id: Id = 0


class OrdCb(CallbackData, prefix="od"):
    """Customer orders. a: v view | rc ask for receipt | x ask cancel | xy confirm cancel | l list.
    n is the public order number; ownership is re-checked in the service on every use."""

    a: str
    n: Annotated[int, Field(ge=0, le=9_223_372_036_854_775_807)] = 0


class AdmPay(CallbackData, prefix="apy"):
    """Owner payment-card management. a: o open list | new | tg toggle | dl ask delete | dly confirm."""

    a: str
    id: Id = 0


class AdmOrd(CallbackData, prefix="aor"):
    """Staff order handling. a: l list | v view | rc receipt | ap approve ask | apy approve |
    rj reject (asks reason) | st advance ask | sty advance | sh shipped (asks tracking) | cx cancel (asks reason).
    s = status filter index (0 = all), p = page."""

    a: str
    n: Annotated[int, Field(ge=0, le=9_223_372_036_854_775_807)] = 0
    s: Annotated[int, Field(ge=0, le=20)] = 0
    p: PageNo = 1
    t: Annotated[int, Field(ge=0, le=20)] = 0  # target status index for st/sty


class AdmUsr(CallbackData, prefix="adu"):
    """Admin management. a: o list | v view | tg activate/deactivate | rm ask remove | rmy remove |
    rl role picker | tr toggle one role | new add (asks the numeric id) | nr toggle role while adding | nd finish adding."""

    a: str
    id: Id = 0
    r: Id = 0  # role id for tr / nr


class AdmRole(CallbackData, prefix="arl"):
    """Role management. a: o list | v view | tp toggle permission (p = index in Permission) | new | nm rename-less create |
    dl ask delete | dly delete."""

    a: str
    id: Id = 0
    p: Annotated[int, Field(ge=0, le=100)] = 0


class AdmCoupon(CallbackData, prefix="acp"):
    """Staff coupons. a: o list | v view | new | tg activate/deactivate | dl ask delete | dly delete |
    k pick kind (id: 0 percent, 1 fixed) | sk skip an optional wizard step."""

    a: str
    id: Id = 0
    p: PageNo = 1


class AdmBc(CallbackData, prefix="abc"):
    """Staff broadcasts. a: o list | v view/progress | new | au pick audience (id 0 all, 1 buyers) | np no photo |
    ts send test to myself | go start | cx ask cancel | cxy cancel | dr discard draft."""

    a: str
    id: Id = 0
    p: PageNo = 1


class AdmRep(CallbackData, prefix="arp"):
    """Dashboard and reports. a: d dashboard | r report | x Excel export. p = index into PERIODS."""

    a: str
    p: Annotated[int, Field(ge=0, le=10)] = 0


class AdmIo(CallbackData, prefix="aio"):
    """Data import/export. a: o menu | x Excel export | i start an import | t template | c confirm the previewed import.
    k = index into the export kinds (x) or the import kinds (i, t, c)."""

    a: str
    k: Annotated[int, Field(ge=0, le=10)] = 0


class AdmLog(CallbackData, prefix="alg"):
    """Audit log browser. a: l list | v record. c = category index, u = actor telegram id filter (0 = all),
    p = page, id = record id."""

    a: str
    c: Annotated[int, Field(ge=0, le=20)] = 0
    u: Annotated[int, Field(ge=0, le=9_223_372_036_854_775_807)] = 0
    p: PageNo = 1
    id: Annotated[int, Field(ge=0, le=9_223_372_036_854_775_807)] = 0


class AdmSet(CallbackData, prefix="ast"):
    """Store settings. a: o list | e edit (k = index into SPEC) | t toggle closed mode | r reset to default."""

    a: str
    k: Annotated[int, Field(ge=0, le=30)] = 0
    v: Annotated[int, Field(ge=0, le=1)] = 0  # toggle: the state to set (1 = closed), so a repeated tap changes nothing
