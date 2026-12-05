import asyncio
import os
from contextlib import asynccontextmanager

from aiogram import Bot, Dispatcher
from aiogram.client.default import DefaultBotProperties
from aiogram.enums import ParseMode
from fastapi import FastAPI, Form, Request
from fastapi.responses import HTMLResponse, RedirectResponse
from fastapi.templating import Jinja2Templates
from pydantic import BaseModel

import database as db
from bot import router as bot_router

BOT_TOKEN = os.getenv("BOT_TOKEN", "ВСТАВЬ_СЮДА_ТОКЕН_ОТ_BOTFATHER")
ADMIN_CHAT_ID = int(os.getenv("ADMIN_CHAT_ID", "501373120"))
RENDER_EXTERNAL_URL = os.getenv("RENDER_EXTERNAL_URL", "").rstrip("/")
WEBHOOK_PATH = "/webhook/telegram"

bot = Bot(token=BOT_TOKEN, default=DefaultBotProperties(parse_mode=ParseMode.HTML))
dp = Dispatcher()
dp.include_router(bot_router)


@asynccontextmanager
async def lifespan(app: FastAPI):
    db.init_db()
    polling_task = None

    has_token = bool(BOT_TOKEN and "ВСТАВЬ_СЮДА" not in BOT_TOKEN)
    if has_token:
        if RENDER_EXTERNAL_URL:
            await bot.set_webhook(f"{RENDER_EXTERNAL_URL}{WEBHOOK_PATH}")
        else:
            await bot.delete_webhook(drop_pending_updates=False)
            polling_task = asyncio.create_task(
                dp.start_polling(bot, admin_chat_id=ADMIN_CHAT_ID)
            )

    yield

    if polling_task:
        polling_task.cancel()
        await bot.session.close()
    elif has_token:
        await bot.session.close()


app = FastAPI(lifespan=lifespan)
templates = Jinja2Templates(directory="templates")


class WebOrderRequest(BaseModel):
    customer_name: str
    contact: str
    items: list[dict]


@app.post(WEBHOOK_PATH)
async def telegram_webhook(request: Request):
    data = await request.json()
    await dp.feed_raw_update(bot, data, admin_chat_id=ADMIN_CHAT_ID)
    return {"ok": True}


@app.get("/", response_class=HTMLResponse)
async def shop_page(request: Request, cat: int | None = None, q: str | None = None):
    return templates.TemplateResponse(
    request,
     "index.html",   
        {
            "request": request,
            "categories": db.get_categories(),
            "products": db.get_products(category_id=cat, search=q),
            "active_cat": cat,
            "search_q": q or "",
        },
    )


@app.get("/admin", response_class=HTMLResponse)
async def admin_page(request: Request):
    return templates.TemplateResponse(
        request,
        "admin.html",
        {
           "request" : request,
            "categories": db.get_categories(),
            "products": db.get_products(),
            "orders": db.get_orders(),
        },
    )


@app.post("/api/orders")
async def create_web_order(payload: WebOrderRequest):
    order = db.create_order("web", payload.customer_name, payload.contact, payload.items)
    if ADMIN_CHAT_ID and "ВСТАВЬ_СЮДА" not in BOT_TOKEN:
        await bot.send_message(
            ADMIN_CHAT_ID,
            f"🌐 <b>Новый заказ №{order['id']} (с Сайта)</b>\n"
            f"Клиент: {order['customer_name']}\n"
            f"Контакт: {order['contact']}\n"
            f"Состав:\n{order['items_text']}\n"
            f"<b>Итого: {order['total']:.2f} грн</b>",
        )
    return {"ok": True, "order_id": order["id"]}


@app.post("/admin/products/add")
async def admin_add_product(
    category_id: int = Form(...),
    code: str = Form(...),
    name: str = Form(...),
    price: float = Form(...),
    stock: int = Form(...),
):
    db.add_product(category_id, code, name, price, stock)
    return RedirectResponse("/admin", status_code=303)


@app.post("/admin/products/{product_id}/update")
async def admin_update_product(
    product_id: int,
    name: str = Form(...),
    price: float = Form(...),
    stock: int = Form(...),
):
    db.update_product(product_id, name, price, stock)
    return RedirectResponse("/admin", status_code=303)


@app.post("/admin/products/{product_id}/delete")
async def admin_delete_product(product_id: int):
    db.delete_product(product_id)
    return RedirectResponse("/admin", status_code=303)


@app.post("/admin/orders/{order_id}/status")
async def admin_order_status(order_id: int, status: str = Form(...)):
    db.update_order_status(order_id, status)
    return RedirectResponse("/admin", status_code=303)
