import io
import pytest
from openpyxl import Workbook
from sqlalchemy import select
from app.db.models import Category, Product, ProductVariant
from tests.test_import_export import imp, book, category, OWNER, count

async def run(session, kind, headers, rows):
    try:
        r = await imp(session).preview(OWNER, kind, book(headers, rows))
        return r.errors, r
    except Exception as e:
        return f"EXC {type(e).__name__}: {str(e)[:150]}", None

async def test_icon_nul(session):
    print(await run(session, "categories", ["نام", "آیکون"], [["A", "\x00"]]))   # \x00 written via openpyxl?
async def test_icon_misc(session):
    print(await run(session, "categories", ["نام", "آیکون"], [["A", "<"], ["B","&"],["C","‍"],["D","퟿"]]))
async def test_cat_long(session):
    e,r=await run(session, "categories", ["نام", "مسیر والد"], [["A"*50, "x"*40000]]); print(len(str(e)))
async def test_vprice_single(session):
    c = await category(session)
    e, r = await run(session, "products", ["مسیر دسته","نام محصول","قیمت پایه","SKU","قیمت مدل"], [["کفش","P",1000,"AB-1",500]])
    print(e, r.warnings)
async def test_numbers(session):
    c = await category(session)
    for v in ["۱٬۲۵۰٬۰۰۰","1,250,000 تومان","1250000.0","۱۲۵۰۰۰۰٫۰","1‌250","‏1250","1e6", "١٢٣"]:
        e, r = await run(session, "products", ["مسیر دسته","نام محصول","قیمت پایه","SKU"], [["کفش","P",v,"AB-1"]])
        print(repr(v), e)
async def test_weird(session):
    c = await category(session)
    e, r = await run(session, "products", ["مسیر دسته","نام محصول","قیمت پایه","SKU","توضیحات","عنوان مدل"], [["کفش","P"*300,10,"AB-1","d"*5000,None],["کفش","Q",10,"AB-2","\x00x","t"*300],["کفش","R",10,"AB-3",True,None]])
    print(e)
async def test_stock_big(session):
    e, r = await run(session, "stock", ["SKU","تغییر موجودی"], [["AB-1", 10**15], ["AB-2", "+"+"9"*15]])
    print(e)
async def test_surrogates(session):
    e, r = await run(session, "categories", ["نام"], [["a\ud800b"],["\U0001F600"*5]])
    print(e)
