import io, zipfile
from tests.test_import_export import imp, book, category, OWNER
from t_rob import run

async def test_numbers(session):
    await category(session)
    for v in ["۱٬۲۵۰٬۰۰۰","1,250,000 تومان","1‌250","‏1250","١٢٣٤","1 250","1250 "]:
        e, r = await run(session, "products", ["مسیر دسته","نام محصول","قیمت پایه","SKU"], [["کفش","PP",v,"AB-1"]])
        print(repr(v), e)

async def test_nul_icon(session):
    for h,row in [(["نام","آیکون"],["A","_x0000_"]),(["نام","آیکون"],["A‍","_x0001_"])]:
        print("icon", await run(session,"categories",h,[row]))
    await category(session)
    print("desc", await run(session,"products",["مسیر دسته","نام محصول","قیمت پایه","SKU","توضیحات"],[["کفش","PP",10,"AB-1","a_x0000_b"]]))
    print("name", await run(session,"products",["مسیر دسته","نام محصول","قیمت پایه","SKU"],[["کفش","P_x0000_P",10,"AB-1"]]))
    print("path", await run(session,"products",["مسیر دسته","نام محصول","قیمت پایه","SKU"],[["ک_x0000_فش","PP",10,"AB-1"]]))
    print("reason", await run(session,"stock",["SKU","تغییر موجودی","دلیل"],[["AB-1",1,"a_x0000_"]]))

async def test_vprice(session):
    await category(session)
    e, r = await run(session, "products", ["مسیر دسته","نام محصول","قیمت پایه","SKU","قیمت مدل"], [["کفش","PP",1000,"AB-1",500]])
    print("vprice", e, r.warnings)
    await imp(session).apply(OWNER,"products",book(["مسیر دسته","نام محصول","قیمت پایه","SKU","قیمت مدل"], [["کفش","PP",1000,"AB-1",500]]))

async def test_dim(session):
    wb = book(["SKU","قیمت"], [["AB-1", 100]])
    zin = zipfile.ZipFile(io.BytesIO(wb)); out = io.BytesIO()
    with zipfile.ZipFile(out,"w") as z:
        for i in zin.infolist():
            d = zin.read(i.filename)
            if i.filename.startswith("xl/worksheets/sheet"):
                import re; d = re.sub(rb'<dimension ref="[^"]*"/>', b'<dimension ref="A1"/>', d)
            z.writestr(i, d)
    from app.utils.xlsx import read_table
    from app.services.admin.imports import COLUMNS, REQUIRED
    try: print("dim", read_table(out.getvalue(), COLUMNS["prices"], REQUIRED["prices"], 1000))
    except Exception as e: print("dim", type(e).__name__, e)
