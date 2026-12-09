p = "app/services/broadcast.py"
s = open(p, encoding="utf-8").read()
old = "        return await self._s.scalar(select(func.count()).select_from(self._audience_query(audience).subquery())) or 0"
assert old in s
s = s.replace(old, "        # the creator gets the preview/test message, so they are not counted (matches create())\n        q = self._audience_query(audience).where(User.telegram_id != actor_id)\n        return await self._s.scalar(select(func.count()).select_from(q.subquery())) or 0")
open(p, "w", encoding="utf-8").write(s)

p = "tests/test_broadcast.py"
s = open(p, encoding="utf-8").read()
old = "        assert await s.scalar(select(func.count()).select_from(BroadcastRecipient)) == 5 - 1 + 0 or True\n"
assert old in s
s = s.replace(old, "        assert await s.scalar(select(func.count()).select_from(BroadcastRecipient)) == 4  # preview count == recipients\n")
open(p, "w", encoding="utf-8").write(s)
