"""
Tests for Shop Inventory Management, Live Machine/Tool Offer Search,
Monthly Pass Priority Ranking, Out-of-Stock Synchronization, Business Ledger
Stock Decrement, Admin Subscription Governance, and Alembic Migration Backfill.
"""
import sys
from datetime import timedelta
from pathlib import Path

import pytest
from alembic import command
from alembic.config import Config
from fastapi.testclient import TestClient
from sqlalchemy import create_engine, text
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool

BACKEND_DIR = Path(__file__).resolve().parent.parent
if str(BACKEND_DIR) not in sys.path:
    sys.path.insert(0, str(BACKEND_DIR))

import config  # noqa: E402
import database  # noqa: E402
import models  # noqa: E402
import seed_data  # noqa: E402
from main import app  # noqa: E402
from routers import auth  # noqa: E402


@pytest.fixture()
def inventory_env(monkeypatch):
    test_engine = create_engine(
        "sqlite:///:memory:",
        connect_args={"check_same_thread": False},
        poolclass=StaticPool,
    )
    TestingSessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=test_engine)
    models.Base.metadata.create_all(bind=test_engine)

    db = TestingSessionLocal()
    try:
        seed_data.seed_users(db)
        seed_data.seed_catalog_and_success_rates(db)
        seed_data.seed_shop_inventory(db)

        shop_pass = (
            db.query(models.User)
            .filter(models.User.role == "agri_shop", models.User.linked_entity_id == "SHOP-KA-01")
            .first()
        )
        shop_free = (
            db.query(models.User)
            .filter(models.User.role == "agri_shop", models.User.linked_entity_id == "SHOP-KA-02")
            .first()
        )
        service = db.query(models.User).filter(models.User.role == "service_provider").first()
        farmer = db.query(models.User).filter(models.User.role == "farmer").first()
        amcs = db.query(models.User).filter(models.User.role == "amcs_operator").first()
        admin = db.query(models.User).filter(models.User.role == "admin").first()

        users = {
            "shop_pass": shop_pass,
            "shop_free": shop_free,
            "service": service,
            "farmer": farmer,
            "amcs": amcs,
            "admin": admin,
        }
        headers = {
            k: {"Authorization": f"Bearer {auth.create_access_token(u)}"}
            for k, u in users.items()
        }
        user_ids = {k: u.id for k, u in users.items()}
    finally:
        db.close()

    def override_get_db():
        s = TestingSessionLocal()
        try:
            yield s
        finally:
            s.close()

    auth.reset_rate_limits()
    monkeypatch.setattr(database, "engine", test_engine)
    monkeypatch.setattr(database, "SessionLocal", TestingSessionLocal)
    monkeypatch.setenv("ENV", "development")
    monkeypatch.setattr(config, "ENV", "development")
    monkeypatch.setattr(config, "APP_ENV", "development")
    monkeypatch.setattr(config, "DEBUG", True)
    app.dependency_overrides[database.get_db] = override_get_db

    try:
        with TestClient(app) as client:
            yield client, headers, user_ids, TestingSessionLocal
    finally:
        auth.reset_rate_limits()
        app.dependency_overrides.clear()
        test_engine.dispose()


def test_monthly_pass_shop_ranks_ahead_of_free_tier_shop(inventory_env):
    client, _, _, _ = inventory_env

    # Both Annapurna (monthly_pass, ₹1,78,500) and Raitha Mitra (free, ₹1,76,900) sell VST Power Tiller.
    # Even though Raitha Mitra is cheaper, Annapurna MUST rank first due to active Monthly Pass.
    res = client.get("/api/catalog/search-offers", params={"q": "Power Tiller"})
    assert res.status_code == 200
    offers = res.json()["offers"]
    assert len(offers) >= 2

    first = offers[0]
    second = offers[1]
    assert first["shop_name"] == "Annapurna Agro Kendra"
    assert first["is_monthly_pass"] is True
    assert first["is_out_of_stock"] is False
    assert first["selling_price_inr"] == 178500.0

    assert second["shop_name"] == "Raitha Mitra Agro Centre"
    assert second["is_monthly_pass"] is False
    assert second["is_out_of_stock"] is False


def test_stock_zero_marks_out_of_stock_and_pushes_below_in_stock_offers(inventory_env):
    client, headers, _, _ = inventory_env

    # Inspect Annapurna's inventory (Monthly Pass shop) and locate its VST Power Tiller
    inv_res = client.get("/api/shop/inventory", headers=headers["shop_pass"])
    assert inv_res.status_code == 200
    tiller = next(
        it for it in inv_res.json()["items"] if "Power Tiller" in it["item_name"]
    )

    # Free-tier shop cannot modify Monthly Pass shop's item
    forbidden_patch = client.patch(
        f"/api/shop/inventory/{tiller['id']}",
        json={"available_stock": 0},
        headers=headers["shop_free"],
    )
    assert forbidden_patch.status_code == 403

    # Update Annapurna's Power Tiller stock to 0 -> must auto-flag is_out_of_stock=True
    patch_zero = client.patch(
        f"/api/shop/inventory/{tiller['id']}",
        json={"available_stock": 0},
        headers=headers["shop_pass"],
    )
    assert patch_zero.status_code == 200
    assert patch_zero.json()["available_stock"] == 0
    assert patch_zero.json()["is_out_of_stock"] is True

    # Now search Power Tiller: Free-tier in-stock shop MUST rank ahead of Monthly Pass out-of-stock shop!
    offers_after_zero = client.get("/api/catalog/search-offers", params={"q": "Power Tiller"}).json()["offers"]
    assert len(offers_after_zero) >= 2
    assert offers_after_zero[0]["shop_name"] == "Raitha Mitra Agro Centre"
    assert offers_after_zero[0]["is_out_of_stock"] is False
    assert offers_after_zero[-1]["shop_name"] == "Annapurna Agro Kendra"
    assert offers_after_zero[-1]["is_out_of_stock"] is True

    # Restocking with available_stock > 0 automatically clears is_out_of_stock=False and restores top priority
    patch_restock = client.patch(
        f"/api/shop/inventory/{tiller['id']}",
        json={"available_stock": 3},
        headers=headers["shop_pass"],
    )
    assert patch_restock.status_code == 200
    assert patch_restock.json()["available_stock"] == 3
    assert patch_restock.json()["is_out_of_stock"] is False

    offers_restocked = client.get("/api/catalog/search-offers", params={"q": "Power Tiller"}).json()["offers"]
    assert offers_restocked[0]["shop_name"] == "Annapurna Agro Kendra"
    assert offers_restocked[0]["is_out_of_stock"] is False


def test_only_admin_can_activate_or_revoke_monthly_pass(inventory_env):
    client, headers, user_ids, _ = inventory_env
    free_shop_id = user_ids["shop_free"]

    # Unauthenticated -> 401
    assert (
        client.post(
            f"/api/admin/users/{free_shop_id}/subscription",
            json={"plan": "monthly_pass", "days": 30},
        ).status_code
        == 401
    )

    # Non-admin roles -> 403
    for role in ("farmer", "amcs", "shop_free", "shop_pass", "service"):
        res = client.post(
            f"/api/admin/users/{free_shop_id}/subscription",
            json={"plan": "monthly_pass", "days": 30},
            headers=headers[role],
        )
        assert res.status_code == 403, f"Expected 403 for role={role}, got {res.status_code}"

    # Admin activates 30-day Monthly Pass for Raitha Mitra Agro Centre
    act_res = client.post(
        f"/api/admin/users/{free_shop_id}/subscription",
        json={"plan": "monthly_pass", "days": 30},
        headers=headers["admin"],
    )
    assert act_res.status_code == 200
    body = act_res.json()["user"]
    assert body["subscription_plan"] == "monthly_pass"
    assert body["is_monthly_pass"] is True
    assert body["subscription_expires_at"] is not None

    # Now both shops have Monthly Pass; Raitha Mitra (₹1,76,900) ranks above Annapurna (₹1,78,500) on price tiebreak
    offers = client.get("/api/catalog/search-offers", params={"q": "Power Tiller"}).json()["offers"]
    assert offers[0]["shop_name"] == "Raitha Mitra Agro Centre"
    assert offers[0]["is_monthly_pass"] is True

    # Admin revokes pass -> reverts to Free Tier and Annapurna leads again
    revoke_res = client.post(
        f"/api/admin/users/{free_shop_id}/subscription",
        json={"plan": "free"},
        headers=headers["admin"],
    )
    assert revoke_res.status_code == 200
    assert revoke_res.json()["user"]["subscription_plan"] == "free"
    assert revoke_res.json()["user"]["is_monthly_pass"] is False

    offers_after_revoke = client.get("/api/catalog/search-offers", params={"q": "Power Tiller"}).json()["offers"]
    assert offers_after_revoke[0]["shop_name"] == "Annapurna Agro Kendra"


def test_seller_create_mark_oos_and_ledger_stock_decrement(inventory_env):
    client, headers, _, _ = inventory_env

    # Farmer cannot access seller inventory endpoints
    assert client.get("/api/shop/inventory", headers=headers["farmer"]).status_code == 403
    assert (
        client.post(
            "/api/shop/inventory",
            json={"item_name": "Unauthorized Item", "selling_price_inr": 500, "available_stock": 2},
            headers=headers["farmer"],
        ).status_code
        == 403
    )

    # Create a new tool in Raitha Mitra's inventory with 2 units
    create_res = client.post(
        "/api/shop/inventory",
        json={
            "item_name": "Tarpaulin Heavy Duty 24x18",
            "category": "inputs",
            "brand_or_model": "Silpaulin 250 GSM",
            "unit": "piece",
            "selling_price_inr": 2400.0,
            "mrp_inr": 2800.0,
            "available_stock": 2,
        },
        headers=headers["shop_free"],
    )
    assert create_res.status_code == 201
    item_id = create_res.json()["id"]
    assert create_res.json()["is_out_of_stock"] is False

    # Log a sale of 2 units in Business Ledger -> auto-decrements stock to 0 and flags is_out_of_stock=True
    sale_res = client.post(
        "/api/business-ledger",
        json={
            "business_role": "shop_owner",
            "business_name": "Raitha Mitra Agro Centre",
            "district": "Shivamogga",
            "item_or_service_name": "Tarpaulin Heavy Duty 24x18",
            "quantity_or_units": 2,
            "revenue_amount": 4800.0,
            "expense_cost": 4000.0,
            "credit_pending": 0.0,
            "customer_impression": "positive",
        },
        headers=headers["shop_free"],
    )
    assert sale_res.status_code == 201
    updated_inv = sale_res.json()["updated_inventory_item"]
    assert updated_inv is not None
    assert updated_inv["id"] == item_id
    assert updated_inv["available_stock"] == 0
    assert updated_inv["is_out_of_stock"] is True

    # Mark Out of Stock / Restock toggle check
    restock = client.patch(
        f"/api/shop/inventory/{item_id}",
        json={"is_out_of_stock": False},
        headers=headers["shop_free"],
    )
    assert restock.status_code == 200
    assert restock.json()["is_out_of_stock"] is False
    assert restock.json()["available_stock"] == 1


def test_alembic_migration_backfills_user_subscription_plan_to_free(tmp_path, monkeypatch):
    db_path = tmp_path / "inventory_migration_test.db"
    db_url = f"sqlite:///{db_path.as_posix()}"
    monkeypatch.setenv("DATABASE_URL", db_url)

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    command.upgrade(cfg, "960eada8d480")

    eng = create_engine(db_url)
    try:
        with eng.begin() as conn:
            conn.execute(
                text(
                    "INSERT INTO users (role, full_name, phone_number, pin_hash, is_verified) "
                    "VALUES ('agri_shop', 'Legacy Shop', '+919845000099', 'salt$hash', 1)"
                )
            )
    finally:
        eng.dispose()

    command.upgrade(cfg, "head")
    command.check(cfg)

    eng = create_engine(db_url)
    try:
        with eng.connect() as conn:
            plan_val = conn.execute(
                text("SELECT subscription_plan FROM users WHERE phone_number = '+919845000099'")
            ).scalar()
            assert plan_val == "free"
    finally:
        eng.dispose()
