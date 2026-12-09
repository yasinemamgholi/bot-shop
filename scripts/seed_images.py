"""Development seed: attach demo photos to the demo products.

Telegram can only show a photo that already lives on its servers (a `file_id`), so each image is
downloaded from Wikimedia Commons, uploaded ONCE to the owner's own chat through the bot, and the
returned file_id is stored in `product_images`. Idempotent: products that already have photos are
skipped. NOT for production (real photos are added in the admin panel).

Usage:  python -m scripts.seed_images
Prerequisite: python -m scripts.seed_demo, and the owner has pressed /start in the bot once.

Image credits (Wikimedia Commons): On Clouds running shoes (CC BY-SA 4.0), Hoodie m7agar (CC0),
Tan Leather Woven Shoulder Bag, DPLA (no restrictions), Summer Reading, Unsplash (CC0),
Books in a stack, austinevan (CC BY 2.0).
"""
import asyncio
import logging
import urllib.request

from aiogram import Bot
from aiogram.types import BufferedInputFile
from sqlalchemy import func, select

from app.core.settings import get_settings
from app.db.models import Product, ProductImage
from app.db.session import create_engine, create_session_factory

UA = {"User-Agent": "shop-demo-seed/1.0 (local development)"}
THUMB = "https://commons.wikimedia.org/wiki/Special:FilePath/{name}?width=900"

# product name -> list of Commons file names (the book gets TWO photos, as requested)
PHOTOS: dict[str, list[str]] = {
    "کفش اسپرت رانینگ": ["On Clouds running shoes.jpg"],
    "هودی نخی": ["Hoodie m7agar.jpg"],
    "کیف دوشی چرم": ["Tan Leather Woven Shoulder Bag - DPLA - 061ea92985b779b4b24ba07dcb9213ad (page 12).jpg"],
    "کتاب «قدرت عادت‌های کوچک»": [
        "Summer Reading (Unsplash).jpg",
        "Books in a stack (a stack of books) - Flickr - austinevan.jpg",
    ],
}


def download(name: str) -> bytes:
    url = THUMB.format(name=urllib.request.quote(name.replace(" ", "_")))
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=40) as r:
        return r.read()


async def main() -> None:
    logging.basicConfig(level=logging.WARNING)
    settings = get_settings()
    engine = create_engine(settings.database_url)
    factory = create_session_factory(engine)
    bot = Bot(settings.bot_token.get_secret_value())
    added = 0
    try:
        async with factory() as s:
            for name, files in PHOTOS.items():
                product = await s.scalar(select(Product).where(Product.name == name))
                if product is None:
                    print("skip: product not found", ascii(name))
                    continue
                if await s.scalar(select(func.count()).select_from(ProductImage).where(ProductImage.product_id == product.id)):
                    print("skip: already has photos", ascii(name))
                    continue
                for order, file in enumerate(files):
                    data = await asyncio.to_thread(download, file)
                    sent = await bot.send_photo(
                        settings.owner_id, BufferedInputFile(data, filename="photo.jpg"),
                        caption=f"🖼 seed: {name} ({order + 1}/{len(files)})",
                    )
                    photo = sent.photo[-1]
                    s.add(ProductImage(product_id=product.id, file_id=photo.file_id,
                                       file_unique_id=photo.file_unique_id, sort_order=order))
                    added += 1
                    print("ok", product.id, order + 1)
            await s.commit()
    finally:
        await bot.session.close()
        await engine.dispose()
    print(f"seed done: {added} photo(s) added")


if __name__ == "__main__":
    asyncio.run(main())
