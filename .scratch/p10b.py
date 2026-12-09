import re
# ---- Quote / CheckoutService
p="app/services/checkout.py"
s=open(p,encoding="utf-8").read()
s=s.replace("from app.db.models import ShippingMethod, UserAddress","from app.db.models import Coupon, ShippingMethod, UserAddress")
s=s.replace('''    shipping_fee: int

    @property''','''    shipping_fee: int
    coupon: Coupon | None = None
    discount: int = 0

    @property''')
s=s.replace("return self.cart.subtotal + self.shipping_fee","return self.cart.subtotal + self.shipping_fee - self.discount")
s=s.replace('''        lock: bool = True,
    ) -> Quote:''','''        lock: bool = True, coupon_code: str | None = None,
    ) -> Quote:''')
s=s.replace('''        return Quote(cart, method, address, fee_for(method, cart.subtotal))''','''        coupon, discount = None, 0
        if coupon_code:  # shipping fee is computed on the goods BEFORE the discount (documented rule)
            from app.services.coupons import CouponService
            coupon, discount = await CouponService(self._s).apply(user_id, coupon_code, cart.subtotal, lock=lock)
        return Quote(cart, method, address, fee_for(method, cart.subtotal), coupon, discount)''')
open(p,"w",encoding="utf-8").write(s)

# ---- OrderService
p="app/services/orders.py"
s=open(p,encoding="utf-8").read()
s=s.replace('''    async def create_from_cart(self, user_id: int, *, method_id: int, address_id: int | None,
                               expected_revision: int)''','''    async def create_from_cart(self, user_id: int, *, method_id: int, address_id: int | None,
                               expected_revision: int, coupon_code: str | None = None)''')
s=s.replace('''            expected_revision=expected_revision, lock=True,
        )''','''            expected_revision=expected_revision, lock=True, coupon_code=coupon_code,
        )''')
s=s.replace('''            subtotal=quote.subtotal, shipping_fee=quote.shipping_fee, total=quote.total,''','''            subtotal=quote.subtotal, shipping_fee=quote.shipping_fee, total=quote.total,
            discount=quote.discount, coupon_id=quote.coupon.id if quote.coupon else None,
            coupon_code=quote.coupon.code if quote.coupon else None,''')
s=s.replace('''        self._s.add(payment)
        await self._s.flush()
        await self._s.execute(update(Cart)''','''        self._s.add(payment)
        await self._s.flush()
        if quote.coupon is not None:  # coupon row is locked (quote lock=True): count check and insert are atomic
            await CouponService(self._s).redeem(quote.coupon, user_id, order.id, quote.discount)
        await self._s.execute(update(Cart)''')
s=s.replace("from app.services.checkout import CheckoutService","from app.services.checkout import CheckoutService\nfrom app.services.coupons import CouponService, release_coupon")
# customer cancel releases coupon
s=s.replace('''        await release_reservation(self._s, order.id)
        old = order.status
        order.status = OrderStatus.CANCELLED.value''','''        await release_reservation(self._s, order.id)
        await release_coupon(self._s, order.id)
        old = order.status
        order.status = OrderStatus.CANCELLED.value''')
open(p,"w",encoding="utf-8").write(s)

# ---- staff cancel / expiry release coupon
p="app/services/order_admin.py"
s=open(p,encoding="utf-8").read()
s=s.replace("from app.services.orders import release_reservation","from app.services.coupons import release_coupon\nfrom app.services.orders import release_reservation")
assert s.count("await release_reservation(self._s, order.id)")==2
s=s.replace("await release_reservation(self._s, order.id)","await release_reservation(self._s, order.id)\n        await release_coupon(self._s, order.id)")
open(p,"w",encoding="utf-8").write(s)
