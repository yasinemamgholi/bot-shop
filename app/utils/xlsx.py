"""Excel (.xlsx) reading and writing shared by the export and import features. Pure, synchronous code:
callers run it with `asyncio.to_thread`.

Writing: RTL sheets, bold header, `#,##0` money columns, and EVERY string cell is forced to a text cell, so a
value such as `=HYPERLINK(...)` can never become a formula when an admin opens the file.

Reading is hardened because the file comes from a user: size and decompressed-size caps (zip bombs), a hard cap
on scanned rows, defusedxml (installed, so openpyxl parses XML safely), and formula cells are never evaluated or
imported (they are reported as errors).
"""
import io
import zipfile
from collections.abc import Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from app.core.exceptions import InvalidInput
from app.utils.formatters import normalize_text

MAX_FILE_BYTES = 2 * 1024 * 1024  # uploaded file
MAX_UNCOMPRESSED_BYTES = 40 * 1024 * 1024  # sum of everything inside the zip
MAX_SCAN_ROWS = 5000  # raw rows looked at, blank ones included
MAX_ZIP_MEMBERS = 200


@dataclass(frozen=True)
class SheetSpec:
    title: str
    headers: Sequence[str]
    rows: Sequence[Sequence[Any]]
    money: frozenset[int] = frozenset()  # column indexes shown with thousands separators
    widths: dict[int, int] = field(default_factory=dict)


def write_workbook(sheets: Sequence[SheetSpec]) -> bytes:
    from openpyxl import Workbook
    from openpyxl.styles import Font
    from openpyxl.utils import get_column_letter

    wb = Workbook()
    for index, spec in enumerate(sheets):
        ws = wb.active if index == 0 else wb.create_sheet()
        ws.title = spec.title[:31]
        ws.sheet_view.rightToLeft = True
        ws.append(list(spec.headers))
        for cell in ws[1]:
            cell.font = Font(bold=True)
        for row in spec.rows:
            ws.append(list(row))
        for row in ws.iter_rows(min_row=2):
            for idx, cell in enumerate(row):
                if isinstance(cell.value, str):
                    cell.data_type = "s"
                elif idx in spec.money and isinstance(cell.value, int) and not isinstance(cell.value, bool):
                    cell.number_format = "#,##0"
        for i, header in enumerate(spec.headers):
            width = spec.widths.get(i) or max(14, min(40, len(header) + 6))
            ws.column_dimensions[get_column_letter(i + 1)].width = width
        ws.freeze_panes = "A2"
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


# ---------------------------------------------------------------------- reading


def normalize_header(value: Any) -> str:
    """'  SKU ', 'Base_Price', 'کد کالا' -> comparable form (case, digits, Arabic letters, spaces, _ - unified)."""
    text = normalize_text(str(value)) if value is not None else ""
    return text.replace("_", "").replace("-", "").replace(" ", "")


@dataclass(frozen=True)
class Column:
    key: str
    label: str  # Persian label used in templates and exports
    aliases: tuple[str, ...] = ()

    def names(self) -> set[str]:
        return {normalize_header(n) for n in (self.key, self.label, *self.aliases)}


@dataclass
class Table:
    columns: list[str]  # recognised column keys, in file order
    ignored: list[str]  # header texts that matched nothing (shown to the admin, never silently dropped)
    rows: list[tuple[int, dict[str, Any]]]  # (excel row number, key -> value); blank rows already skipped
    errors: list[tuple[int, str]] = field(default_factory=list)  # (row, message): formula cells etc.


def _check_zip(content: bytes) -> None:
    if len(content) > MAX_FILE_BYTES:
        raise InvalidInput(fa="⚠️ فایل بزرگ‌تر از ۲ مگابایت است.")
    if not zipfile.is_zipfile(io.BytesIO(content)):
        raise InvalidInput(fa="⚠️ فایل، یک Excel با فرمت xlsx نیست.")
    try:
        with zipfile.ZipFile(io.BytesIO(content)) as zf:
            infos = zf.infolist()
            if len(infos) > MAX_ZIP_MEMBERS or sum(i.file_size for i in infos) > MAX_UNCOMPRESSED_BYTES:
                raise InvalidInput(fa="⚠️ فایل غیرعادی است و پذیرفته نمی‌شود.")
            names = {i.filename for i in infos}
    except zipfile.BadZipFile as exc:
        raise InvalidInput(fa="⚠️ فایل خراب یا ناقص است.") from exc
    if "xl/workbook.xml" not in names:
        raise InvalidInput(fa="⚠️ فایل، یک Excel با فرمت xlsx نیست.")


def _cell(value: Any) -> Any:
    """Normalise one cell: strings stripped (empty -> None); numbers/bools kept; anything else is returned as a
    `datetime` for the caller to reject."""
    if isinstance(value, str):
        value = value.strip()
        return value or None
    return value


def read_table(content: bytes, columns: Sequence[Column], required: Sequence[str], max_rows: int,
               any_of: Sequence[str] = ()) -> Table:
    """Find the first sheet whose header row has every `required` column (and at least one of `any_of`), and read it.

    Raises InvalidInput for structural problems (not an xlsx, no matching sheet, too many rows). Per-row problems
    that are about the FILE (formula cells) go to `Table.errors`; value validation is the caller's job.
    """
    _check_zip(content)
    from openpyxl import load_workbook

    try:
        wb = load_workbook(io.BytesIO(content), read_only=True, data_only=False)
    except Exception as exc:  # openpyxl raises many types for corrupt packages
        raise InvalidInput(fa="⚠️ فایل Excel قابل خواندن نیست.") from exc
    try:
        lookup = {}
        for col in columns:
            for name in col.names():
                lookup[name] = col.key
        for ws in wb.worksheets:
            table = _read_sheet(ws, lookup, required, any_of, max_rows)
            if table is not None:
                return table
    except InvalidInput:
        raise
    except Exception as exc:  # truncated/corrupt sheet XML surfaces lazily while iterating
        raise InvalidInput(fa="⚠️ فایل Excel قابل خواندن نیست.") from exc
    finally:
        wb.close()
    need = "، ".join(c.label for c in columns if c.key in required)
    extra = ""
    if any_of:
        extra = " و حداقل یکی از: " + "، ".join(c.label for c in columns if c.key in any_of)
    raise InvalidInput(fa=f"⚠️ ستون‌های لازم پیدا نشد. ردیف اول فایل باید این ستون‌ها را داشته باشد: {need}{extra}.\nبهتر است «دریافت قالب» را بزنی.")


def _read_sheet(ws, lookup: dict[str, str], required: Sequence[str], any_of: Sequence[str], max_rows: int) -> Table | None:
    iterator = ws.iter_rows(values_only=True)
    header = None
    header_row = 0
    for n, row in enumerate(iterator, start=1):
        if n > 50:
            return None
        if any(_cell(v) is not None for v in row):
            header, header_row = row, n
            break
    if header is None:
        return None
    keys: list[str | None] = []
    ignored: list[str] = []
    seen: set[str] = set()
    for value in header:
        text = _cell(value)
        if text is None:
            keys.append(None)
            continue
        key = lookup.get(normalize_header(text))
        if key is None:
            ignored.append(str(text)[:40])
            keys.append(None)
        elif key in seen:
            raise InvalidInput(fa=f"⚠️ ستون «{str(text)[:40]}» در فایل تکراری است.")
        else:
            seen.add(key)
            keys.append(key)
    if not set(required) <= seen or (any_of and not seen & set(any_of)):
        return None
    rows: list[tuple[int, dict[str, Any]]] = []
    errors: list[tuple[int, str]] = []
    scanned = 0
    for offset, raw in enumerate(iterator, start=header_row + 1):
        scanned += 1
        if scanned > MAX_SCAN_ROWS:
            raise InvalidInput(fa="⚠️ فایل ردیف‌های بیش از حد دارد.")
        values: dict[str, Any] = {}
        bad = False
        for key, value in zip(keys, raw):
            if key is None:
                continue
            value = _cell(value)
            if isinstance(value, str) and value.startswith("="):
                errors.append((offset, "سلول فرمول‌دار پذیرفته نمی‌شود؛ فقط مقدار ساده بنویس."))
                bad = True
                break
            if isinstance(value, datetime) or (value is not None and not isinstance(value, (str, int, float, bool))):
                errors.append((offset, "نوع سلول پشتیبانی نمی‌شود؛ فقط متن یا عدد بنویس."))
                bad = True
                break
            values[key] = value
        if bad or all(v is None for v in values.values()):
            continue
        rows.append((offset, values))
        if len(rows) > max_rows:
            raise InvalidInput(fa=f"⚠️ فایل بیش از {max_rows} ردیف دارد؛ آن را به چند فایل تقسیم کن.")
    if not rows and not errors:
        raise InvalidInput(fa="⚠️ فایل ردیف داده ندارد (فقط ردیف عنوان‌ها).")
    return Table([k for k in keys if k], ignored, rows, errors)
