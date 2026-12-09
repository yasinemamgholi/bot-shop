"""Checkout quote: the last read-only step before an order exists.

`quote()` is meant to be the FIRST call of the order-creation transaction (Phase 7): it takes the
global lock order (cart -> products FOR SHARE -> variants FOR UPDATE -> shipping method FOR SHARE),
re-validates everything and returns the exact figures the order must snapshot.
"""
from dataclasses import dataclass

from sqlalchemy.ext.asyncio import AsyncSession

from app.core.exceptions import InvalidInput
from app.db.models import Coupon, ShippingMethod, UserAddress
from app.services.cart import CartPolicy, CartService, CartView
from app.services.shipping import AddressService, ShippingService, fee_for


@dataclass(frozen=True, slots=True)
class Quote:
    cart: CartView
    method: ShippingMethod
    address: UserAddress | None
    shipping_fee: int
    coupon: Coupon | None = None
    discount: int = 0

    @property
    def subtotal(self) -> int:
        return self.cart.subtotal

    @property
    def total(self) -> int:
        return self.cart.subtotal + self.shipping_fee - self.discount


class CheckoutService:
    def __init__(self, session: AsyncSession, policy: CartPolicy | None = None) -> None:
        self._s = session
        self._carts = CartService(session, policy)
        self._shipping = ShippingService(session)
        self._addresses = AddressService(session)

    async def quote(
        self, user_id: int, *, method_id: int, address_id: int | None, expected_revision: int | None = None,
        lock: bool = True, coupon_code: str | None = None,
    ) -> Quote:
        if lock:
            cart = await self._carts.lock_for_checkout(user_id, expected_revision)
        else:  # read-only preview (summary screen): still validated, just not locked
            cart = await self._carts.view(user_id)
            if cart.is_empty:
                raise InvalidInput(fa="⚠️ سبد خرید خالی است.")
        method = await self._shipping.get_active(method_id, lock_share=lock)
        address = None
        if method.requires_address:
            if address_id is None:
                raise InvalidInput(fa="⚠️ برای این روش ارسال باید آدرس انتخاب کنی.")
            address = await self._addresses.get(user_id, address_id)  # must belong to this user
        coupon, discount = None, 0
        if coupon_code:  # shipping fee is computed on the goods BEFORE the discount (documented rule)
            from app.services.coupons import CouponService
            coupon, discount = await CouponService(self._s).apply(user_id, coupon_code, cart.subtotal, lock=lock)
        return Quote(cart, method, address, fee_for(method, cart.subtotal), coupon, discount)
