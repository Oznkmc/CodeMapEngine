from fastapi import FastAPI
from sqlalchemy import text

app = FastAPI()


@app.get("/api/products")
def list_products(db):
    return db.execute(text(
        "SELECT p.id, p.sku, c.name FROM products p JOIN categories c ON c.id = p.category_id"
    )).all()


@app.post("/api/products/{product_id}/stock")
def add_stock(product_id: int, amount: int, cursor):
    cursor.execute("UPDATE products SET stock = stock + %s WHERE id = %s", (amount, product_id))


def audit(cursor):
    cursor.execute("INSERT INTO stock_audit (product_id, amount) VALUES (%s, %s)", (1, 2))


def low_stock(cursor):
    sql = "SELECT sku FROM products WHERE stock < 5"
    cursor.execute(sql)
    return cursor.fetchall()
