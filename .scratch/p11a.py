p = "app/db/models/user.py"
s = open(p, encoding="utf-8").read()
s = s.replace("    is_banned: Mapped[bool]", "    # Customer pressed 'stop promotional messages'; order/payment notifications are unaffected.\n    broadcast_opt_out: Mapped[bool] = mapped_column(Boolean, server_default=\"false\", nullable=False)\n    is_banned: Mapped[bool]", 1)
open(p, "w", encoding="utf-8").write(s)
p = "app/db/models/__init__.py"
s = open(p, encoding="utf-8").read()
s = s.replace("from app.db.models.cart", "from app.db.models.broadcast import Broadcast, BroadcastRecipient\nfrom app.db.models.cart", 1)
open(p, "w", encoding="utf-8").write(s)
p = "tests/conftest.py"
s = open(p, encoding="utf-8").read()
s = s.replace("coupons, coupon_redemptions", "coupons, coupon_redemptions, broadcasts, broadcast_recipients")
open(p, "w", encoding="utf-8").write(s)
