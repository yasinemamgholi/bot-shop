from tests.conftest import *  # noqa
import pytest
from app.core.permissions import Permission as P
from app.db.models import User
from app.services import audit
from app.services.exports import ExportService
from app.services.audit_view import AuditViewService
from app.bot.views import staff_store as v
from zoneinfo import ZoneInfo
from tests.test_store_audit import rbac, OWNER, settings_svc

async def test_export_with_user(session):
    session.add(User(telegram_id=OWNER, first_name="Ali", full_name="Ali Z"))
    await session.flush()
    await audit.record(session, actor_id=OWNER, action="x.y", new={"v": 1})
    r = await ExportService(session, rbac(session), "Asia/Tehran").export(OWNER, "audit")
    assert r.content

async def test_lengths(session):
    session.add(User(telegram_id=OWNER, first_name="<"*256, full_name="&"*256))
    await session.flush()
    for i in range(8):
        await audit.record(session, actor_id=OWNER, action="order.cancelled"+"x"*40, target_type="t"*30, target_id="<"*60,
                           old={"a": "<"*900}, new={"a": "&"*900}, meta={"a": ">"*900})
    page = await AuditViewService(session, rbac(session)).list(OWNER)
    s = v.audit_list(page, 0, 0, ZoneInfo("Asia/Tehran"), True)
    print("list", len(s.text))
    e = await AuditViewService(session, rbac(session)).get(OWNER, page.items[0].row.id)
    d = v.audit_detail(e, 0, 0, 1, ZoneInfo("Asia/Tehran"))
    print("detail", len(d.text))
    await settings_svc(session).set_value(OWNER, "help_text", "&"*1500)
    rows = await settings_svc(session).rows(OWNER)
    print("edit", len(v.setting_edit(rows[5]).text))
    assert False
