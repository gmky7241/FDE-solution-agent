"""Shared Milestone 3 retail ingestion constants.

Expected counts come from the verified local Olist profile. Demo customer IDs
are the candidate-selected A-F records.
"""

from __future__ import annotations

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SQL_DIR = ROOT / "sql"
PROCESSED_DIR = ROOT / "data" / "processed" / "olist-brazilian-ecommerce"

DATABASE = "SERVICING_POC_DB"
WAREHOUSE = "COMPUTE_WH"
RAW_SCHEMA = "RAW_RETAIL"
APP_SCHEMA = "RETAIL"
STAGE = "RAW_RETAIL.OLIST_LOAD_STAGE"
FILE_FORMAT = "RAW_RETAIL.OLIST_CSV"

FORBIDDEN_RUNTIME_ROLES = {"SERVICING_APP_ROLE", "SERVICING_MCP_RO"}

LOAD_TABLES = (
    {
        "csv": "olist_customers_dataset.csv",
        "published": "CUSTOMERS",
        "expected_rows": 99441,
    },
    {
        "csv": "olist_orders_dataset.csv",
        "published": "ORDERS",
        "expected_rows": 99441,
    },
    {
        "csv": "olist_order_items_dataset.csv",
        "published": "ORDER_ITEMS",
        "expected_rows": 112650,
    },
    {
        "csv": "olist_order_payments_dataset.csv",
        "published": "ORDER_PAYMENTS",
        "expected_rows": 103886,
    },
    {
        "csv": "olist_order_reviews_dataset.csv",
        "published": "ORDER_REVIEWS",
        "expected_rows": 99224,
    },
    {
        "csv": "olist_products_dataset.csv",
        "published": "PRODUCTS",
        "expected_rows": 32951,
    },
    {
        "csv": "olist_sellers_dataset.csv",
        "published": "SELLERS",
        "expected_rows": 3095,
    },
    {
        "csv": "product_category_name_translation.csv",
        "published": "CATEGORY_TRANSLATIONS",
        "expected_rows": 71,
    },
)

DEMO_CUSTOMERS = {
    "A": "8d50f5eadf50201ccdcedfb9e2ac8455",
    "B": "7c9413ff10fed052fb495b0ad0cec637",
    "C": "6204c4e582a95b6a350adf6988623bfb",
    "D": "33febb33a42a35f5826a22584b127f9d",
    "E": "75a8009b779f5925f34196f17b19962a",
    "F": "13467e882eb3a701826435ee4424f2bd",
}

DEMO_ORDERS = {
    "B": "a3ba21f961c9d61f7502766974371616",
    "C": "005d9a5423d47281ac463a968b3936fb",
    "D": "0016dfedd97fc2950e388d2971d718c7",
    "E": "0ce9a24111d850192a933fcaab6fbad3",
    "F": "2d1e2d5bf4dc7227b3bfebb81328c15f",
}


def split_sql(sql_text: str) -> list[str]:
    statements: list[str] = []
    current: list[str] = []
    for raw_line in sql_text.splitlines():
        line = raw_line.strip()
        if not line or line.startswith("--"):
            continue
        current.append(raw_line)
        if line.endswith(";"):
            statement = "\n".join(current).strip().rstrip(";")
            if statement:
                statements.append(statement)
            current = []
    trailing = "\n".join(current).strip()
    if trailing:
        statements.append(trailing)
    return statements
