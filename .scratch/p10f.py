p="app/services/coupons.py"
s=open(p,encoding="utf-8").read()
old='''        self._s.add(coupon)
        try:
            await self._s.flush()
        except IntegrityError as exc:
            raise Conflict("duplicate coupon code", fa="⚠️ این کد قبلاً ثبت شده است.") from exc'''
new='''        try:
            async with self._s.begin_nested():  # a duplicate must not poison the caller's transaction
                self._s.add(coupon)
                await self._s.flush()
        except IntegrityError as exc:
            raise Conflict("duplicate coupon code", fa="⚠️ این کد قبلاً ثبت شده است.") from exc'''
assert old in s
s=s.replace(old,new)
open(p,"w",encoding="utf-8").write(s)
