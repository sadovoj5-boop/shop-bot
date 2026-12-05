import os
import sqlite3
from pathlib import Path

DATABASE_URL = os.getenv("DATABASE_URL", "")
USE_PG = DATABASE_URL.startswith("postgres://") or DATABASE_URL.startswith("postgresql://")

if USE_PG:
    import psycopg
    from psycopg.rows import dict_row

DB_PATH = Path(__file__).parent / "shop.db"


def get_conn():
    if USE_PG:
        url = DATABASE_URL.replace("postgres://", "postgresql://", 1)
        return psycopg.connect(url, row_factory=dict_row)
    conn = sqlite3.connect(DB_PATH)
    conn.row_factory = sqlite3.Row
    return conn


def _ph():
    return "%s" if USE_PG else "?"


def init_db():
    pk = "SERIAL PRIMARY KEY" if USE_PG else "INTEGER PRIMARY KEY AUTOINCREMENT"
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(f"""
        CREATE TABLE IF NOT EXISTS categories (
            id {pk},
            name TEXT NOT NULL
        );
        """)
        cur.execute(f"""
        CREATE TABLE IF NOT EXISTS products (
            id {pk},
            category_id INTEGER NOT NULL REFERENCES categories(id),
            code TEXT NOT NULL,
            name TEXT NOT NULL,
            price REAL NOT NULL,
            stock INTEGER NOT NULL DEFAULT 10
        );
        """)
        cur.execute(f"""
        CREATE TABLE IF NOT EXISTS orders (
            id {pk},
            source TEXT NOT NULL,
            customer_name TEXT NOT NULL,
            contact TEXT NOT NULL,
            items_text TEXT NOT NULL,
            total REAL NOT NULL,
            status TEXT NOT NULL DEFAULT 'Новый',
            created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
        );
        """)

        cur.execute("SELECT COUNT(*) AS cnt FROM categories")
        row = cur.fetchone()
        count = row["cnt"] if isinstance(row, dict) else row[0]

        if count == 0:
            p = _ph()
            for i in range(1, 7):
                cur.execute(f"INSERT INTO categories (name) VALUES ({p})", (f"РАЗДЕЛ {i}",))

            idx = 1
            for cat_id in range(1, 7):
                for _ in range(4):
                    cur.execute(
                        f"INSERT INTO products (category_id, code, name, price, stock) VALUES ({p}, {p}, {p}, {p}, {p})",
                        (cat_id, f"CODE-{idx:03d}", f"Товар {idx}", round(100.0 * idx, 2), 10),
                    )
                    idx += 1
        conn.commit()


def get_categories():
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM categories ORDER BY id")
        return [dict(r) for r in cur.fetchall()]


def get_products(category_id: int | None = None, search: str | None = None):
    p = _ph()
    with get_conn() as conn:
        cur = conn.cursor()
        query = """
            SELECT p.*, c.name AS category_name
            FROM products p
            JOIN categories c ON c.id = p.category_id
            WHERE 1=1
        """
        params = []
        if category_id:
            query += f" AND p.category_id = {p}"
            params.append(category_id)
        if search:
            query += f" AND (LOWER(p.name) LIKE {p} OR LOWER(p.code) LIKE {p})"
            like = f"%{search.strip().lower()}%"
            params.extend([like, like])
        query += " ORDER BY p.id"
        cur.execute(query, params)
        return [dict(r) for r in cur.fetchall()]


def get_product(product_id: int):
    p = _ph()
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            f"SELECT p.*, c.name AS category_name FROM products p JOIN categories c ON c.id = p.category_id WHERE p.id = {p}",
            (product_id,),
        )
        row = cur.fetchone()
        return dict(row) if row else None


def add_product(category_id: int, code: str, name: str, price: float, stock: int):
    p = _ph()
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            f"INSERT INTO products (category_id, code, name, price, stock) VALUES ({p}, {p}, {p}, {p}, {p})",
            (category_id, code, name, price, stock),
        )
        conn.commit()


def update_product(product_id: int, name: str, price: float, stock: int):
    p = _ph()
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(
            f"UPDATE products SET name = {p}, price = {p}, stock = {p} WHERE id = {p}",
            (name, price, stock, product_id),
        )
        conn.commit()


def delete_product(product_id: int):
    p = _ph()
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(f"DELETE FROM products WHERE id = {p}", (product_id,))
        conn.commit()


def create_order(source: str, customer_name: str, contact: str, items: list[dict]) -> dict:
    p = _ph()
    with get_conn() as conn:
        cur = conn.cursor()
        lines = []
        total = 0.0
        for item in items:
            cur.execute(f"SELECT * FROM products WHERE id = {p}", (item["product_id"],))
            prod = cur.fetchone()
            if not prod:
                continue
            prod = dict(prod)
            qty = int(item["qty"])
            subtotal = prod["price"] * qty
            total += subtotal
            lines.append(f"{prod['name']} ({prod['code']}) × {qty} шт. = {subtotal:.2f}")
            cur.execute(
                f"UPDATE products SET stock = GREATEST(0, stock - {p}) WHERE id = {p}"
                if USE_PG
                else f"UPDATE products SET stock = MAX(0, stock - {p}) WHERE id = {p}",
                (qty, prod["id"]),
            )

        items_text = "\n".join(lines) if lines else "Пустой заказ"
        if USE_PG:
            cur.execute(
                f"INSERT INTO orders (source, customer_name, contact, items_text, total) VALUES ({p}, {p}, {p}, {p}, {p}) RETURNING *",
                (source, customer_name, contact, items_text, total),
            )
            row = dict(cur.fetchone())
        else:
            cur.execute(
                f"INSERT INTO orders (source, customer_name, contact, items_text, total) VALUES ({p}, {p}, {p}, {p}, {p})",
                (source, customer_name, contact, items_text, total),
            )
            order_id = cur.lastrowid
            cur.execute(f"SELECT * FROM orders WHERE id = {p}", (order_id,))
            row = dict(cur.fetchone())
        conn.commit()
        return row


def get_orders():
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute("SELECT * FROM orders ORDER BY id DESC")
        return [dict(r) for r in cur.fetchall()]


def update_order_status(order_id: int, status: str):
    p = _ph()
    with get_conn() as conn:
        cur = conn.cursor()
        cur.execute(f"UPDATE orders SET status = {p} WHERE id = {p}", (status, order_id))
        conn.commit()
