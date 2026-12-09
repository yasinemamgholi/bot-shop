p="tests/test_order_admin.py"
s=open(p,encoding="utf-8").read()
s=s.replace('''    await asyncio.gather(receipt(), sweep_once(session_factory))
    async with session_factory() as s:''','''    await asyncio.gather(receipt(), sweep_once(session_factory))
    await sweep_once(session_factory)  # a row skipped because it was locked is taken by the next sweep
    async with session_factory() as s:''')
open(p,"w",encoding="utf-8").write(s)
