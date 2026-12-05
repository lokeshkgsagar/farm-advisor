"""Database configuration and session management."""
import hashlib
import logging
import os
import secrets
from sqlalchemy import String, Text, create_engine, text
from sqlalchemy.ext.declarative import declarative_base
from sqlalchemy.orm import sessionmaker

try:
    from dotenv import load_dotenv
    load_dotenv()
except ImportError:
    pass

logger = logging.getLogger("database")

DEFAULT_DATABASE_URL = "sqlite:///./farm_advisor.db"


def normalize_database_url(raw_url: str | None) -> str:
    """Normalize DATABASE_URL, defaulting to SQLite and upgrading postgres:// to postgresql://."""
    url = (raw_url or "").strip() or DEFAULT_DATABASE_URL
    if url.startswith("postgres://"):
        url = url.replace("postgres://", "postgresql://", 1)
    return url


def build_engine_kwargs(database_url: str) -> dict:
    """Return SQLAlchemy create_engine kwargs tailored to SQLite or PostgreSQL."""
    if database_url.startswith("sqlite"):
        return {"connect_args": {"check_same_thread": False}}
    if database_url.startswith("postgresql"):
        return {
            "pool_pre_ping": True,
            "pool_recycle": 280,
            "pool_size": 5,
            "max_overflow": 10,
        }
    return {}


DATABASE_URL = normalize_database_url(os.getenv("DATABASE_URL"))
SQLALCHEMY_DATABASE_URL = DATABASE_URL

engine = create_engine(DATABASE_URL, **build_engine_kwargs(DATABASE_URL))

SessionLocal = sessionmaker(autocommit=False, autoflush=False, bind=engine)
Base = declarative_base()


def hash_pin_salted(pin: str, salt: str | None = None) -> str:
    """Hash a 4-digit PIN using salted SHA-256."""
    actual_salt = salt or secrets.token_hex(16)
    digest = hashlib.sha256(f"{actual_salt}:{pin}".encode("utf-8")).hexdigest()
    return f"{actual_salt}${digest}"


def get_db():
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()


def _dialect_column_type(col_type: str, is_postgres: bool) -> str:
    """Normalize SQLite-oriented column DDL snippets for PostgreSQL."""
    if not is_postgres:
        return col_type
    return (
        col_type
        .replace("BOOLEAN DEFAULT 0", "BOOLEAN DEFAULT FALSE")
        .replace("BOOLEAN DEFAULT 1", "BOOLEAN DEFAULT TRUE")
    )


def ensure_sqlite_columns():
    """Idempotently add missing columns and tables on both SQLite and PostgreSQL."""
    is_postgres = engine.dialect.name == "postgresql"
    pk_col = "SERIAL PRIMARY KEY" if is_postgres else "INTEGER PRIMARY KEY AUTOINCREMENT"
    bool_false = "FALSE" if is_postgres else "0"
    bool_true = "TRUE" if is_postgres else "1"

    table_column_specs = {
        "user_locations": {
            "language_code": "VARCHAR(50)",
            "awaiting_language_choice": "BOOLEAN DEFAULT 0",
            "rtc_ownership_type": "VARCHAR(150) DEFAULT 'landless'",
            "land_acres": "FLOAT DEFAULT 0.0",
            "land_guntas": "FLOAT DEFAULT 0.0",
            "land_hectares": "FLOAT DEFAULT 0.0",
            "farmer_category": "VARCHAR(150) DEFAULT 'landless'",
            "has_fruits_id": "BOOLEAN DEFAULT 0",
            "social_category": "VARCHAR(150) DEFAULT 'general'",
            "whatsapp_onboarding_step": "VARCHAR(150)",
        },
        "notifications": {
            "scheme_code": "VARCHAR(150)",
            "state": "VARCHAR(150) DEFAULT 'Karnataka'",
            "min_hectares": "FLOAT DEFAULT 0.0",
            "max_hectares": "FLOAT",
            "requires_rtc_ownership": "BOOLEAN DEFAULT 0",
            "eligible_ownership_types": "JSON",
            "benefit_per_hectare": "FLOAT",
            "max_subsidy_hectares": "FLOAT DEFAULT 2.0",
            "subsidy_slabs": "JSON",
            "application_start_date": "VARCHAR(50)",
            "application_end_date": "VARCHAR(50)",
            "required_documents": "JSON",
            "apply_url": "VARCHAR(255)",
        },
        "commodities": {
            "by_products": "JSON",
        },
        "mandi_price_cache": {
            "commodity_id": "INTEGER",
            "category": "VARCHAR(150)",
            "unit": "VARCHAR(150) DEFAULT 'quintal'",
            "previous_price": "FLOAT",
            "by_products": "JSON",
        },
        "two_week_history": {
            "state": "VARCHAR(150) DEFAULT 'Karnataka'",
        },
        "seasonal_historical_prices": {
            "state": "VARCHAR(150) DEFAULT 'Karnataka'",
        },
        "farm_ledger_entries": {
            "user_id": "INTEGER",
            "entity_id": "INTEGER",
            "product_or_provider_name": "VARCHAR(200)",
        },
        "user_loans": {
            "user_id": "INTEGER",
        },
        "wealth_plan_profiles": {
            "user_id": "INTEGER",
        },
        "notification_checklist_progress": {
            "user_id": "INTEGER",
        },
        "dairy_collection_logs": {
            "farmer_id": "VARCHAR(100)",
            "society_code": "VARCHAR(150)",
            "operator_name": "VARCHAR(150)",
            "is_corrected": "BOOLEAN DEFAULT 0",
            "last_correction_reason": "VARCHAR(300)",
            "is_locked": "BOOLEAN DEFAULT 1",
            "source_device": "VARCHAR(150) DEFAULT 'AMCS-IOT-SCALE'",
            "integrity_hash": "VARCHAR(64)",
        },
        "dairy_members": {
            "user_id": "VARCHAR(150)",
            "bank_name": "VARCHAR(150)",
            "bank_account_last3": "VARCHAR(10)",
        },
        "whatsapp_user_sessions": {
            "last_scheme_alert_date": "DATE",
        },
    }
    try:
        with engine.begin() as conn:
            # Create dairy_cache table if it doesn't exist
            conn.execute(text("""
                CREATE TABLE IF NOT EXISTS dairy_cache (
                    cache_key VARCHAR(150) PRIMARY KEY,
                    endpoint VARCHAR(150),
                    state VARCHAR(150),
                    language VARCHAR(50),
                    data_json TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    expires_at TIMESTAMP
                )
            """))
            conn.execute(text("""
                CREATE TABLE IF NOT EXISTS news_cache (
                    state VARCHAR(150) NOT NULL,
                    lang VARCHAR(50) NOT NULL,
                    articles_json TEXT NOT NULL,
                    source VARCHAR(150) DEFAULT 'fallback',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    expires_at TIMESTAMP,
                    PRIMARY KEY (state, lang)
                )
            """))
            conn.execute(text(f"""
                CREATE TABLE IF NOT EXISTS farmer_scheme_checklists (
                    id {pk_col},
                    farmer_id VARCHAR(150) NOT NULL,
                    scheme_id INTEGER NOT NULL,
                    checked_documents JSON NOT NULL DEFAULT '[]',
                    updated_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(scheme_id) REFERENCES notifications(id)
                )
            """))
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_farmer_scheme_checklists_farmer_scheme "
                "ON farmer_scheme_checklists (farmer_id, scheme_id)"
            ))
            conn.execute(text(f"""
                CREATE TABLE IF NOT EXISTS catalog_entities (
                    id {pk_col},
                    entity_type VARCHAR(150) NOT NULL,
                    name VARCHAR(200) NOT NULL,
                    category VARCHAR(150) NOT NULL,
                    brand_or_specialty VARCHAR(200),
                    district VARCHAR(150),
                    state VARCHAR(150) DEFAULT 'Karnataka',
                    contact_phone VARCHAR(100),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """))
            conn.execute(text(f"""
                CREATE TABLE IF NOT EXISTS verified_reviews (
                    id {pk_col},
                    entity_id INTEGER NOT NULL,
                    reviewer_role VARCHAR(150) NOT NULL DEFAULT 'farmer',
                    farmer_name VARCHAR(150) NOT NULL,
                    district VARCHAR(150),
                    linked_expense_id INTEGER,
                    outcome_status VARCHAR(150) NOT NULL DEFAULT 'success',
                    rating_score INTEGER NOT NULL DEFAULT 5,
                    tags JSON NOT NULL DEFAULT '[]',
                    comment_text TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(entity_id) REFERENCES catalog_entities(id)
                )
            """))
            conn.execute(text(f"""
                CREATE TABLE IF NOT EXISTS business_ledger_entries (
                    id {pk_col},
                    business_role VARCHAR(150) NOT NULL,
                    business_name VARCHAR(200) NOT NULL,
                    district VARCHAR(150),
                    entry_date VARCHAR(50) NOT NULL,
                    item_or_service_name VARCHAR(200) NOT NULL,
                    entity_id INTEGER,
                    quantity_or_units FLOAT NOT NULL DEFAULT 1.0,
                    revenue_amount FLOAT NOT NULL DEFAULT 0.0,
                    expense_cost FLOAT NOT NULL DEFAULT 0.0,
                    credit_pending FLOAT NOT NULL DEFAULT 0.0,
                    customer_impression VARCHAR(150) NOT NULL DEFAULT 'positive',
                    notes TEXT,
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(entity_id) REFERENCES catalog_entities(id)
                )
            """))
            conn.execute(text(f"""
                CREATE TABLE IF NOT EXISTS dairy_members (
                    id {pk_col},
                    farmer_id VARCHAR(100) NOT NULL UNIQUE,
                    user_id VARCHAR(150),
                    name VARCHAR(150) NOT NULL,
                    phone_number VARCHAR(100) NOT NULL,
                    village VARCHAR(150),
                    cattle_count INTEGER NOT NULL DEFAULT 1,
                    bank_name VARCHAR(150),
                    bank_account_last3 VARCHAR(10),
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """))
            conn.execute(text(f"""
                CREATE TABLE IF NOT EXISTS dairy_pour_audits (
                    id {pk_col},
                    pour_id INTEGER NOT NULL,
                    farmer_id VARCHAR(100),
                    old_litres FLOAT NOT NULL,
                    new_litres FLOAT NOT NULL,
                    old_fat FLOAT NOT NULL,
                    new_fat FLOAT NOT NULL,
                    old_snf FLOAT NOT NULL,
                    new_snf FLOAT NOT NULL,
                    old_amount FLOAT NOT NULL,
                    new_amount FLOAT NOT NULL,
                    reason VARCHAR(300) NOT NULL,
                    edited_by VARCHAR(150) NOT NULL DEFAULT 'Secretary',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    FOREIGN KEY(pour_id) REFERENCES dairy_collection_logs(id)
                )
            """))
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_dairy_pour_audits_pour_id "
                "ON dairy_pour_audits (pour_id)"
            ))
            conn.execute(text(f"""
                CREATE TABLE IF NOT EXISTS dairy_security_alerts (
                    id {pk_col},
                    alert_type VARCHAR(150) NOT NULL,
                    farmer_id VARCHAR(100),
                    pour_id INTEGER,
                    details TEXT NOT NULL,
                    operator_name VARCHAR(150),
                    sms_dispatched BOOLEAN NOT NULL DEFAULT {bool_false},
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """))
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_dairy_security_alerts_alert_type "
                "ON dairy_security_alerts (alert_type)"
            ))
            conn.execute(text(f"""
                CREATE TABLE IF NOT EXISTS milk_yield_certificates (
                    id {pk_col},
                    cert_number VARCHAR(150) NOT NULL UNIQUE,
                    farmer_id VARCHAR(100) NOT NULL,
                    member_name VARCHAR(150) NOT NULL,
                    village VARCHAR(150),
                    society_code VARCHAR(150),
                    pashu_aadhaar_tag VARCHAR(60),
                    cattle_breed VARCHAR(150) NOT NULL,
                    lactation_info VARCHAR(150) NOT NULL,
                    period_days INTEGER NOT NULL,
                    start_date VARCHAR(50) NOT NULL,
                    end_date VARCHAR(50) NOT NULL,
                    total_pours INTEGER NOT NULL DEFAULT 0,
                    total_litres FLOAT NOT NULL DEFAULT 0.0,
                    avg_daily_litres FLOAT NOT NULL DEFAULT 0.0,
                    peak_day_litres FLOAT NOT NULL DEFAULT 0.0,
                    avg_fat FLOAT NOT NULL DEFAULT 0.0,
                    avg_snf FLOAT NOT NULL DEFAULT 0.0,
                    authorized_by VARCHAR(150) NOT NULL,
                    ledger_digest_hash VARCHAR(64) NOT NULL,
                    status VARCHAR(150) NOT NULL DEFAULT 'AUTHORIZED',
                    issued_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """))
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_milk_yield_certificates_farmer_id "
                "ON milk_yield_certificates (farmer_id)"
            ))
            conn.execute(text(f"""
                CREATE TABLE IF NOT EXISTS users (
                    id {pk_col},
                    role VARCHAR(150) NOT NULL,
                    full_name VARCHAR(150) NOT NULL,
                    phone_number VARCHAR(100) NOT NULL,
                    pin_hash VARCHAR(128) NOT NULL,
                    village_or_city VARCHAR(150),
                    linked_entity_id VARCHAR(150),
                    business_or_license_info VARCHAR(200),
                    is_verified BOOLEAN NOT NULL DEFAULT {bool_true},
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE(phone_number, role)
                )
            """))
            conn.execute(text(
                "CREATE UNIQUE INDEX IF NOT EXISTS uq_users_phone_role "
                "ON users (phone_number, role)"
            ))
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_users_role_entity "
                "ON users (role, linked_entity_id)"
            ))
            conn.execute(text(f"""
                CREATE TABLE IF NOT EXISTS auth_otps (
                    id {pk_col},
                    phone_number VARCHAR(100) NOT NULL,
                    role VARCHAR(150) NOT NULL,
                    otp_code VARCHAR(30) NOT NULL,
                    expires_at TIMESTAMP NOT NULL,
                    verified BOOLEAN NOT NULL DEFAULT {bool_false},
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP
                )
            """))
            conn.execute(text(
                "CREATE INDEX IF NOT EXISTS ix_auth_otps_phone_role "
                "ON auth_otps (phone_number, role)"
            ))
            conn.execute(text("""
                CREATE TABLE IF NOT EXISTS daily_alert_dispatch_logs (
                    id """ + pk_col + """,
                    phone_number VARCHAR(32) NOT NULL,
                    alert_type VARCHAR(32) NOT NULL,
                    alert_date_ist DATE NOT NULL,
                    scheme_code VARCHAR(150),
                    delivery_status VARCHAR(50) NOT NULL DEFAULT 'dispatched',
                    created_at TIMESTAMP DEFAULT CURRENT_TIMESTAMP,
                    UNIQUE (phone_number, alert_type, alert_date_ist)
                )
            """))

            # Seed initial commercial accounts idempotently
            seeded_users = [
                {
                    "role": "farmer",
                    "full_name": "Ramesh Gowda",
                    "phone_number": "+919845011223",
                    "pin_hash": hash_pin_salted("1234", "seed_farmer_salt_101"),
                    "village_or_city": "Honnali, Davanagere",
                    "linked_entity_id": "DCS-101",
                    "business_or_license_info": None,
                },
                {
                    "role": "amcs_operator",
                    "full_name": "Suresh Naik",
                    "phone_number": "+919845099887",
                    "pin_hash": hash_pin_salted("1234", "seed_amcs_salt_101"),
                    "village_or_city": "Honnali MPCS",
                    "linked_entity_id": "DCS-KA-101",
                    "business_or_license_info": "AMCS Secretary & Quality Officer",
                },
                {
                    "role": "agri_shop",
                    "full_name": "Annapurna Agro Kendra",
                    "phone_number": "+919845077665",
                    "pin_hash": hash_pin_salted("1234", "seed_shop_salt_01"),
                    "village_or_city": "Hassan, Karnataka",
                    "linked_entity_id": "SHOP-KA-01",
                    "business_or_license_info": "LIC-KAR-88421",
                },
                {
                    "role": "service_provider",
                    "full_name": "Manjunath Borewells & Pumps",
                    "phone_number": "+919845055443",
                    "pin_hash": hash_pin_salted("1234", "seed_service_salt_01"),
                    "village_or_city": "Tumakuru, Karnataka",
                    "linked_entity_id": "SRV-KA-01",
                    "business_or_license_info": "Borewell & Motor Specialist",
                },
            ]
            insert_user_sql = (
                f"""
                    INSERT INTO users (
                        role, full_name, phone_number, pin_hash,
                        village_or_city, linked_entity_id, business_or_license_info, is_verified
                    ) VALUES (
                        :role, :full_name, :phone_number, :pin_hash,
                        :village_or_city, :linked_entity_id, :business_or_license_info, {bool_true}
                    )
                    ON CONFLICT (phone_number, role) DO NOTHING
                """
                if is_postgres
                else f"""
                    INSERT OR IGNORE INTO users (
                        role, full_name, phone_number, pin_hash,
                        village_or_city, linked_entity_id, business_or_license_info, is_verified
                    ) VALUES (
                        :role, :full_name, :phone_number, :pin_hash,
                        :village_or_city, :linked_entity_id, :business_or_license_info, {bool_true}
                    )
                """
            )
            for su in seeded_users:
                conn.execute(text(insert_user_sql), su)

            for table_name, col_dict in table_column_specs.items():
                if is_postgres:
                    rows = conn.execute(
                        text(
                            "SELECT column_name FROM information_schema.columns "
                            "WHERE table_schema = current_schema() AND table_name = :table_name"
                        ),
                        {"table_name": table_name},
                    ).fetchall()
                    existing_cols = {row[0] for row in rows}
                else:
                    rows = conn.execute(text(f"PRAGMA table_info({table_name})")).fetchall()
                    existing_cols = {row[1] for row in rows}

                if not existing_cols:
                    continue
                for col_name, col_type in col_dict.items():
                    if col_name not in existing_cols:
                        ddl_type = _dialect_column_type(col_type, is_postgres)
                        conn.execute(text(f"ALTER TABLE {table_name} ADD COLUMN {col_name} {ddl_type}"))
                        logger.info("[DB Migration] Added column %s.%s (%s)", table_name, col_name, ddl_type)

            # Widen existing PostgreSQL VARCHAR columns that are narrower than ORM models
            if is_postgres and Base.metadata.tables:
                pg_col_rows = conn.execute(
                    text(
                        "SELECT table_name, column_name, data_type, character_maximum_length "
                        "FROM information_schema.columns "
                        "WHERE table_schema = current_schema()"
                    )
                ).fetchall()
                pg_cols = {(row[0], row[1]): (row[2], row[3]) for row in pg_col_rows}
                for tbl_name, table in Base.metadata.tables.items():
                    for col in table.columns:
                        existing_meta = pg_cols.get((tbl_name, col.name))
                        if not existing_meta:
                            continue
                        data_type, max_len = existing_meta
                        if data_type != "character varying":
                            continue
                        if isinstance(col.type, Text):
                            conn.execute(text(
                                f'ALTER TABLE "{tbl_name}" ALTER COLUMN "{col.name}" TYPE TEXT'
                            ))
                            logger.info("[DB Migration] Widened %s.%s to TEXT", tbl_name, col.name)
                        elif isinstance(col.type, String) and col.type.length:
                            if max_len is not None and max_len < col.type.length:
                                conn.execute(text(
                                    f'ALTER TABLE "{tbl_name}" ALTER COLUMN "{col.name}" TYPE VARCHAR({col.type.length})'
                                ))
                                logger.info(
                                    "[DB Migration] Widened %s.%s from VARCHAR(%s) to VARCHAR(%s)",
                                    tbl_name, col.name, max_len, col.type.length,
                                )

            # Backfill bank details for seeded/existing dairy_members missing bank metadata
            seeded_banks = [
                ("DCS-101", "Karnataka Gramin Bank", "482"),
                ("DCS-102", "State Bank of India", "915"),
                ("DCS-103", "Canara Bank", "307"),
                ("DCS-104", "Karnataka Bank", "641"),
                ("DCS-105", "Union Bank of India", "758"),
            ]
            for fid, b_name, last3 in seeded_banks:
                conn.execute(
                    text("""
                        UPDATE dairy_members
                        SET bank_name = COALESCE(NULLIF(TRIM(bank_name), ''), :b_name),
                            bank_account_last3 = COALESCE(NULLIF(TRIM(bank_account_last3), ''), :last3)
                        WHERE UPPER(farmer_id) = :fid
                    """),
                    {"fid": fid, "b_name": b_name, "last3": last3},
                )
            conn.execute(text("""
                UPDATE dairy_members
                SET bank_name = COALESCE(NULLIF(TRIM(bank_name), ''), 'Karnataka Gramin Bank'),
                    bank_account_last3 = COALESCE(NULLIF(TRIM(bank_account_last3), ''), '482')
                WHERE UPPER(farmer_id) IN ('DCS-101', 'DCS-102', 'DCS-103', 'DCS-104', 'DCS-105')
                  AND (
                      bank_name IS NULL OR TRIM(bank_name) = ''
                      OR bank_account_last3 IS NULL OR TRIM(bank_account_last3) = ''
                  )
            """))

            # Backfill dairy_collection_logs rows missing a valid farmer_id
            active_row = conn.execute(text("""
                SELECT farmer_id FROM dairy_members
                WHERE user_id = 'default_farmer'
                ORDER BY id ASC LIMIT 1
            """)).fetchone()
            if not active_row:
                active_row = conn.execute(text("""
                    SELECT farmer_id FROM dairy_members
                    ORDER BY id ASC LIMIT 1
                """)).fetchone()
            active_farmer_id = active_row[0] if active_row and active_row[0] else "DCS-101"
            conn.execute(
                text("""
                    UPDATE dairy_collection_logs
                    SET farmer_id = :active_fid
                    WHERE farmer_id IS NULL
                       OR TRIM(farmer_id) = ''
                       OR TRIM(farmer_id) = '-'
                """),
                {"active_fid": active_farmer_id},
            )

            # Backfill legacy unowned seeded rows to the primary seeded farmer (DCS-101)
            seeded_farmer_row = conn.execute(text("""
                SELECT id FROM users
                WHERE role = 'farmer' AND UPPER(linked_entity_id) = 'DCS-101'
                ORDER BY id ASC LIMIT 1
            """)).fetchone()
            if seeded_farmer_row and seeded_farmer_row[0]:
                seeded_farmer_uid = int(seeded_farmer_row[0])
                for scoped_table in (
                    "farm_ledger_entries",
                    "user_loans",
                    "wealth_plan_profiles",
                    "notification_checklist_progress",
                ):
                    conn.execute(
                        text(f"UPDATE {scoped_table} SET user_id = :uid WHERE user_id IS NULL"),
                        {"uid": seeded_farmer_uid},
                    )
    except Exception as exc:
        logger.error("[DB Migration] Failed ensuring schema columns: %s", exc, exc_info=True)
