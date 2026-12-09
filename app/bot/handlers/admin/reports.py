"""Dashboard (DASHBOARD_VIEW), reports (REPORT_VIEW) and the Excel export (REPORT_EXPORT). The service
re-checks every permission; the export is rate limited and audited."""
from aiogram import Bot, F, Router
from aiogram.exceptions import TelegramBadRequest
from aiogram.types import BufferedInputFile, CallbackQuery
from sqlalchemy.ext.asyncio import AsyncSession

from app.bot.callbacks import AdmRep
from app.bot.handlers.admin.common import need_any
from app.bot.views import staff_reports as view
from app.core.exceptions import InvalidInput
from app.core.permissions import Permission as P
from app.core.settings import get_settings
from app.services.rbac import RbacService
from app.services.reports import PERIODS, ReportService
from app.utils.message_manager import show

router = Router(name="admin_reports")


def _svc(session: AsyncSession, rbac: RbacService) -> ReportService:
    return ReportService(session, rbac, get_settings().store_timezone)


def _key(index: int) -> str:
    if index >= len(PERIODS):
        raise InvalidInput(fa="⚠️ بازهٔ گزارش نامعتبر است.")
    return PERIODS[index]


@router.callback_query(AdmRep.filter(F.a == "d"))
async def dashboard(query: CallbackQuery, session: AsyncSession, rbac: RbacService, permissions: frozenset[P]) -> None:
    need_any(permissions, P.DASHBOARD_VIEW)
    data = await _svc(session, rbac).dashboard(query.from_user.id)
    await show(query, view.dashboard(data, P.REPORT_VIEW in permissions))


@router.callback_query(AdmRep.filter(F.a == "r"))
async def report(query: CallbackQuery, callback_data: AdmRep, session: AsyncSession, rbac: RbacService,
                 permissions: frozenset[P]) -> None:
    need_any(permissions, P.REPORT_VIEW)
    period, summary, products, daily = await _svc(session, rbac).report(query.from_user.id, _key(callback_data.p))
    await show(query, view.report(period, summary, products, daily, P.REPORT_EXPORT in permissions,
                                  get_settings().store_timezone))


@router.callback_query(AdmRep.filter(F.a == "x"))
async def export(query: CallbackQuery, callback_data: AdmRep, session: AsyncSession, rbac: RbacService,
                 permissions: frozenset[P], bot: Bot) -> None:
    need_any(permissions, P.REPORT_EXPORT)
    content, name, data = await _svc(session, rbac).export(query.from_user.id, _key(callback_data.p))
    caption = f"📥 گزارش {view.PERIOD_FA[data.period.key]} · {len(data.orders)} سفارش · {len(data.items)} قلم فروش"
    if data.truncated:
        caption += "\n⚠️ داده‌ها به سقف مجاز محدود شد؛ بازهٔ کوتاه‌تری انتخاب کن."
    try:
        await query.answer("در حال ارسال فایل…")
    except TelegramBadRequest:  # an expired callback id must not cost the user the file
        pass
    await bot.send_document(query.from_user.id, BufferedInputFile(content, filename=name), caption=caption)
