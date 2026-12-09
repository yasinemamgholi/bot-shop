p="app/db/models/order.py"
s=open(p,encoding="utf-8").read()
s=s.replace('''    total: Mapped[int] = mapped_column(BigInteger, nullable=False)

    shipping_method_id''','''    total: Mapped[int] = mapped_column(BigInteger, nullable=False)
    # Coupon snapshot: the discount is fixed at order time (code kept even if the coupon is deleted).
    discount: Mapped[int] = mapped_column(BigInteger, server_default="0", nullable=False)
    coupon_id: Mapped[int | None] = mapped_column(ForeignKey("coupons.id", ondelete="SET NULL"))
    coupon_code: Mapped[str | None] = mapped_column(String(20))

    shipping_method_id''',1)
old='''CheckConstraint("subtotal > 0 AND shipping_fee >= 0 AND total = subtotal + shipping_fee", name="totals_consistent")'''
assert old in s
s=s.replace(old,'''CheckConstraint(
            "subtotal > 0 AND shipping_fee >= 0 AND discount >= 0 AND discount < subtotal "
            "AND total = subtotal + shipping_fee - discount", name="totals_consistent")''')
open(p,"w",encoding="utf-8").write(s)
p="app/db/models/__init__.py"
s=open(p,encoding="utf-8").read()
s=s.replace("from app.db.models.order","from app.db.models.coupon import Coupon, CouponRedemption\nfrom app.db.models.order",1)
open(p,"w",encoding="utf-8").write(s)
p="tests/conftest.py"
s=open(p,encoding="utf-8").read()
s=s.replace("order_items, payments, order_events, payment_accounts","order_items, payments, order_events, payment_accounts, coupons, coupon_redemptions")
open(p,"w",encoding="utf-8").write(s)
