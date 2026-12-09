"""Development seed: demo categories/products so the catalog UI can be tried in Telegram.

Idempotent (keyed by SKU / category name). NOT used in production: real products are
created through the admin wizard (Phase 4).

Usage:  python -m scripts.seed_demo
"""
import asyncio

from sqlalchemy import select

from app.core.settings import get_settings
from app.db.models import Category, Product, ProductVariant
from app.db.session import create_engine, create_session_factory

CATEGORIES = [
    ("👕", "پوشاک", None, 1),
    ("👟", "کفش", "پوشاک", 1),
    ("👜", "کیف و اکسسوری", None, 2),
    ("📚", "کتاب", None, 3),
]

# (category, name, description, base_price, featured, bestseller, [(sku, title, stock, override)])
PRODUCTS = [
    ("کفش", "کفش اسپرت رانینگ", "سبک و راحت با زیره ضد لغزش. مناسب پیاده‌روی و دویدن روزانه.", 1_850_000, True, True,
     [("DEMO-SH-40", "سایز ۴۰", 6, None), ("DEMO-SH-41", "سایز ۴۱", 2, None), ("DEMO-SH-42", "سایز ۴۲", 0, None)]),
    ("کفش", "کفش چرم رسمی", "چرم طبیعی درجه یک، دوخت دست.", 3_200_000, False, False,
     [("DEMO-LS-42", None, 4, None)]),
    ("پوشاک", "هودی نخی", "پارچه نخی ضخیم، مناسب پاییز و زمستان.", 980_000, True, False,
     [("DEMO-HD-M", "مشکی / M", 12, None), ("DEMO-HD-L", "مشکی / L", 9, None), ("DEMO-HD-XL", "طوسی / XL", 1, 1_050_000)]),
    ("کیف و اکسسوری", "کیف دوشی چرم", "فضای مناسب لپ‌تاب ۱۳ اینچ.", 2_450_000, False, True,
     [("DEMO-BG-1", None, 15, None)]),
    ("کتاب", "کتاب «قدرت عادت‌های کوچک»", "راهنمای ساخت عادت‌های ماندگار.", 285_000, False, True,
     [("DEMO-BK-1", None, 40, None)]),
    ("کتاب", "کتاب «مغز چاق، مغز لاغر»", "رمزهای سلامت مغز.", 310_000, False, False,
     [("DEMO-BK-2", None, 0, None)]),
]


async def main() -> None:
    engine = create_engine(get_settings().database_url)
    factory = create_session_factory(engine)
    async with factory() as s:
        ids: dict[str, int] = {}
        for icon, name, parent, order in CATEGORIES:
            cat = await s.scalar(select(Category).where(Category.name == name))
            if cat is None:
                cat = Category(
                    name=name, icon=icon, sort_order=order,
                    parent_id=ids.get(parent) if parent else None,
                )
                s.add(cat)
                await s.flush()
            ids[name] = cat.id
        created = 0
        for cat_name, name, desc, price, feat, best, variants in PRODUCTS:
            if await s.scalar(select(ProductVariant.id).where(ProductVariant.sku == variants[0][0])):
                continue
            p = Product(category_id=ids[cat_name], name=name, description=desc, base_price=price,
                        is_featured=feat, is_bestseller=best)
            s.add(p)
            await s.flush()
            for sku, title, stock, override in variants:
                s.add(ProductVariant(product_id=p.id, sku=sku, title=title, stock=stock, price_override=override))
            created += 1
        await s.commit()
    await engine.dispose()
    print(f"seed done: {created} product(s) created")


if __name__ == "__main__":
    asyncio.run(main())
