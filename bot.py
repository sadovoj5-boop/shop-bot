import math
from aiogram import Bot, Dispatcher, F, Router
from aiogram.filters import CommandStart
from aiogram.types import (
    CallbackQuery,
    InlineKeyboardButton,
    InlineKeyboardMarkup,
    Message,
)
from aiogram.fsm.context import FSMContext
from aiogram.fsm.state import State, StatesGroup

import database as db

router = Router()
PAGE_SIZE = 3

USER_CARTS: dict[int, dict[int, int]] = {}


class OrderState(StatesGroup):
    waiting_contact = State()


def build_categories_kb(page: int = 1) -> InlineKeyboardMarkup:
    cats = db.get_categories()
    total_pages = max(1, math.ceil(len(cats) / 6))
    page = max(1, min(page, total_pages))
    chunk = cats[(page - 1) * 6 : page * 6]

    rows = [[InlineKeyboardButton(text=c["name"], callback_data=f"cat:{c['id']}:1")] for c in chunk]
    rows.append([
        InlineKeyboardButton(text="⬅️", callback_data=f"cats_page:{max(1, page - 1)}"),
        InlineKeyboardButton(text=f"{page}/{total_pages}", callback_data="noop"),
        InlineKeyboardButton(text="➡️", callback_data=f"cats_page:{min(total_pages, page + 1)}"),
    ])
    rows.append([InlineKeyboardButton(text="🛒 Корзина", callback_data="cart")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


def build_products_kb(cat_id: int, page: int = 1) -> InlineKeyboardMarkup:
    prods = db.get_products(category_id=cat_id)
    total_pages = max(1, math.ceil(len(prods) / PAGE_SIZE))
    page = max(1, min(page, total_pages))
    chunk = prods[(page - 1) * PAGE_SIZE : page * PAGE_SIZE]

    rows = [
        [
            InlineKeyboardButton(
                text=f"{p['name']} — {p['price']:.0f} грн (ост: {p['stock']})",
                callback_data=f"prod:{p['id']}:{cat_id}:{page}",
            )
        ]
        for p in chunk
    ]
    rows.append([
        InlineKeyboardButton(text="⬅️", callback_data=f"cat:{cat_id}:{max(1, page - 1)}"),
        InlineKeyboardButton(text=f"{page}/{total_pages}", callback_data="noop"),
        InlineKeyboardButton(text="➡️", callback_data=f"cat:{cat_id}:{min(total_pages, page + 1)}"),
    ])
    rows.append([InlineKeyboardButton(text="↩️ Назад", callback_data="cats_page:1")])
    return InlineKeyboardMarkup(inline_keyboard=rows)


@router.message(CommandStart())
async def cmd_start(message: Message, state: FSMContext):
    await state.clear()
    await message.answer(
        "Чтобы подобрать позицию, введи код товара (например, <code>CODE-001</code>) "
        "или выбери нужный раздел в каталоге:",
        reply_markup=build_categories_kb(1),
    )


@router.callback_query(F.data == "noop")
async def cb_noop(call: CallbackQuery):
    await call.answer()


@router.callback_query(F.data.startswith("cats_page:"))
async def cb_cats_page(call: CallbackQuery):
    page = int(call.data.split(":")[1])
    await call.message.edit_text("<b>Каталог</b>", reply_markup=build_categories_kb(page))
    await call.answer()


@router.callback_query(F.data.startswith("cat:"))
async def cb_category(call: CallbackQuery):
    _, cat_id, page = call.data.split(":")
    cat_id, page = int(cat_id), int(page)
    cats = {c["id"]: c["name"] for c in db.get_categories()}
    cat_name = cats.get(cat_id, "Раздел")
    await call.message.edit_text(
        f"<b>Выбранный раздел:</b> {cat_name}\nВыберите позицию:",
        reply_markup=build_products_kb(cat_id, page),
    )
    await call.answer()


@router.callback_query(F.data.startswith("prod:"))
async def cb_product(call: CallbackQuery):
    _, prod_id, cat_id, page = call.data.split(":")
    prod = db.get_product(int(prod_id))
    if not prod:
        await call.answer("Товар не найден", show_alert=True)
        return

    text = (
        f"<b>Выбранная позиция:</b>\n"
        f"Раздел: {prod['category_name']}\n"
        f"Код: <code>{prod['code']}</code>\n"
        f"Наименование: {prod['name']}\n"
        f"Цена: <b>{prod['price']:.2f} грн</b>\n"
        f"В наличии: {prod['stock']} шт."
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ В корзину", callback_data=f"add:{prod['id']}")],
        [InlineKeyboardButton(text="🛒 Перейти в корзину", callback_data="cart")],
        [InlineKeyboardButton(text="↩️ Назад", callback_data=f"cat:{cat_id}:{page}")],
    ])
    await call.message.edit_text(text, reply_markup=kb)
    await call.answer()


@router.callback_query(F.data.startswith("add:"))
async def cb_add_to_cart(call: CallbackQuery):
    prod_id = int(call.data.split(":")[1])
    cart = USER_CARTS.setdefault(call.from_user.id, {})
    cart[prod_id] = cart.get(prod_id, 0) + 1
    await call.answer("Добавлено в корзину ✅")


@router.callback_query(F.data == "cart")
async def cb_cart(call: CallbackQuery):
    cart = USER_CARTS.get(call.from_user.id, {})
    if not cart:
        await call.message.edit_text(
            "🛒 Корзина пуста.",
            reply_markup=InlineKeyboardMarkup(inline_keyboard=[
                [InlineKeyboardButton(text="↩️ Назад в каталог", callback_data="cats_page:1")]
            ]),
        )
        await call.answer()
        return

    lines = ["<b>🛒 Ваша корзина:</b>\n"]
    total = 0.0
    for pid, qty in cart.items():
        prod = db.get_product(pid)
        if prod:
            sub = prod["price"] * qty
            total += sub
            lines.append(f"• {prod['name']} ({prod['code']}) × {qty} = {sub:.2f} грн")
    lines.append(f"\n<b>Итого: {total:.2f} грн</b>")

    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="✅ Оформить заказ", callback_data="checkout")],
        [InlineKeyboardButton(text="🗑 Очистить корзину", callback_data="clear_cart")],
        [InlineKeyboardButton(text="↩️ Назад в каталог", callback_data="cats_page:1")],
    ])
    await call.message.edit_text("\n".join(lines), reply_markup=kb)
    await call.answer()


@router.callback_query(F.data == "clear_cart")
async def cb_clear_cart(call: CallbackQuery):
    USER_CARTS[call.from_user.id] = {}
    await cb_cart(call)


@router.callback_query(F.data == "checkout")
async def cb_checkout(call: CallbackQuery, state: FSMContext):
    await state.set_state(OrderState.waiting_contact)
    await call.message.answer("Введите номер телефона (или комментарий) для оформления заказа:")
    await call.answer()


@router.message(OrderState.waiting_contact)
async def process_contact(message: Message, state: FSMContext, bot: Bot, admin_chat_id: int):
    cart = USER_CARTS.get(message.from_user.id, {})
    if not cart:
        await state.clear()
        await message.answer("Корзина пуста.")
        return

    items = [{"product_id": pid, "qty": qty} for pid, qty in cart.items()]
    customer_name = message.from_user.full_name or f"TG:{message.from_user.id}"
    order = db.create_order("telegram", customer_name, message.text.strip(), items)

    USER_CARTS[message.from_user.id] = {}
    await state.clear()

    await message.answer(
        f"✅ <b>Заказ №{order['id']} оформлен!</b>\n"
        f"Сумма: {order['total']:.2f} грн\n"
        f"Он уже отображается в общей базе магазина.",
        reply_markup=build_categories_kb(1),
    )

    if admin_chat_id:
        await bot.send_message(
            admin_chat_id,
            f"🆕 <b>Новый заказ №{order['id']} (из Telegram)</b>\n"
            f"Клиент: {order['customer_name']}\n"
            f"Контакт: {order['contact']}\n"
            f"Состав:\n{order['items_text']}\n"
            f"<b>Итого: {order['total']:.2f} грн</b>",
        )


@router.message(F.text)
async def search_by_code(message: Message):
    found = db.get_products(search=message.text)
    if not found:
        await message.answer(
            "По этому коду ничего не найдено. Выберите раздел из каталога:",
            reply_markup=build_categories_kb(1),
        )
        return

    prod = found[0]
    text = (
        f"<b>Найденная позиция:</b>\n"
        f"Раздел: {prod['category_name']}\n"
        f"Код: <code>{prod['code']}</code>\n"
        f"Наименование: {prod['name']}\n"
        f"Цена: <b>{prod['price']:.2f} грн</b>\n"
        f"В наличии: {prod['stock']} шт."
    )
    kb = InlineKeyboardMarkup(inline_keyboard=[
        [InlineKeyboardButton(text="➕ В корзину", callback_data=f"add:{prod['id']}")],
        [InlineKeyboardButton(text="🛒 Корзина", callback_data="cart")],
        [InlineKeyboardButton(text="↩️ Каталог", callback_data="cats_page:1")],
    ])
    await message.answer(text, reply_markup=kb)
