import os
from pathlib import Path
from sqlalchemy import (
    Column,
    Date,
    DateTime,
    Float,
    Integer,
    String,
    Text,
    create_engine,
)
from sqlalchemy.orm import declarative_base, sessionmaker

Base = declarative_base()


class OrderItem(Base):
    __tablename__ = "orders"

    order_item_id = Column(String(64), primary_key=True)
    order_number = Column(String(64), index=True)
    seller_sku = Column(String(128), index=True)
    lazada_sku = Column(String(128))
    item_name = Column(Text)
    status = Column(String(64), index=True)
    pay_method = Column(String(64))
    shipping_city = Column(String(128))
    unit_price = Column(Float, default=0.0)
    paid_price = Column(Float, default=0.0)
    shipping_fee = Column(Float, default=0.0)
    create_time = Column(DateTime, index=True)
    update_time = Column(DateTime)


class FinanceTransaction(Base):
    __tablename__ = "finance_transactions"

    tx_hash = Column(String(64), primary_key=True)
    statement_period = Column(String(64), index=True)
    statement_number = Column(String(64))
    transaction_date = Column(Date, index=True)
    fee_name = Column(String(128), index=True)
    amount_incl_tax = Column(Float, default=0.0)
    vat_amount = Column(Float, default=0.0)
    release_status = Column(String(64))
    order_number = Column(String(64), index=True)
    order_line_id = Column(String(64))
    seller_sku = Column(String(128), index=True)
    order_status = Column(String(64))
    product_name = Column(Text)


class AdDailyStat(Base):
    __tablename__ = "ad_daily_stats"

    stat_date = Column(Date, primary_key=True)
    spend = Column(Float, default=0.0)
    revenue = Column(Float, default=0.0)
    orders = Column(Integer, default=0)
    roas = Column(Float, default=0.0)
    impressions = Column(Integer, default=0)
    clicks = Column(Integer, default=0)
    units_sold = Column(Integer, default=0)
    add_to_cart = Column(Integer, default=0)
    ctr = Column(Float, default=0.0)
    cpc = Column(Float, default=0.0)
    cvr = Column(Float, default=0.0)


class ProductCatalog(Base):
    __tablename__ = "products"

    product_key = Column(String(128), primary_key=True)
    product_id = Column(String(64), index=True)
    seller_sku = Column(String(128), index=True)
    category_id = Column(String(64))
    product_name = Column(Text)
    nepali_name = Column(Text)
    image_count = Column(Integer, default=0)
    has_white_bg = Column(Integer, default=0)
    has_description = Column(Integer, default=0)
    has_highlights = Column(Integer, default=0)
    price = Column(Float, default=0.0)
    stock = Column(Integer, default=0)


class SkuCost(Base):
    __tablename__ = "sku_costs"

    seller_sku = Column(String(128), primary_key=True)
    cogs = Column(Float, default=0.0)
    packaging_cost = Column(Float, default=0.0)
    notes = Column(String(255), default="")


def get_database_url() -> str:
    """Use DARAZ_DB_URL (PostgreSQL for cloud) or fallback to local SQLite."""
    db_url = os.getenv("DARAZ_DB_URL", "").strip()
    if not db_url:
        try:
            import streamlit as st
            db_url = str(st.secrets.get("DARAZ_DB_URL", "")).strip()
        except Exception:
            db_url = ""

    if db_url:
        if db_url.startswith("postgres://"):
            db_url = db_url.replace("postgres://", "postgresql://", 1)
        return db_url

    data_dir = Path(__file__).resolve().parent.parent / "data"
    data_dir.mkdir(parents=True, exist_ok=True)
    return f"sqlite:///{data_dir / 'daraz_growth.db'}"


_ENGINE = None
_SESSION_LOCAL = None


def get_engine():
    global _ENGINE
    if _ENGINE is None:
        url = get_database_url()
        connect_args = {"check_same_thread": False} if url.startswith("sqlite") else {}
        _ENGINE = create_engine(url, connect_args=connect_args, pool_pre_ping=True)
        Base.metadata.create_all(_ENGINE)
    return _ENGINE


def get_session():
    global _SESSION_LOCAL
    if _SESSION_LOCAL is None:
        _SESSION_LOCAL = sessionmaker(bind=get_engine(), autoflush=False, autocommit=False)
    return _SESSION_LOCAL()
