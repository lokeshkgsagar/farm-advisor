"""SQLAlchemy ORM models for Farm Advisor (Sprint 1 & Sprint 2)."""
from datetime import datetime, timezone
from typing import Optional
from sqlalchemy import Column, Integer, String, Float, Date, DateTime, Text, Boolean, ForeignKey, JSON, Index, UniqueConstraint, func, text, true as sa_true
from database import Base, utc_now


class Commodity(Base):
    __tablename__ = "commodities"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(150), nullable=False, index=True)
    name_kannada = Column(String(150))
    name_hindi = Column(String(150))
    category = Column(String(150))          # fruits, vegetables, sugarcane_cash, grains_pulses, oilseeds_plantation
    unit = Column(String(150), default="quintal")
    current_price = Column(Float, nullable=False)
    previous_price = Column(Float, nullable=False)
    min_price = Column(Float)
    max_price = Column(Float)
    market = Column(String(150), default="APMC Bangalore")
    state = Column(String(150), default="Karnataka")
    by_products = Column(JSON, nullable=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class MandiPrice(Base):
    __tablename__ = "mandi_prices"

    id = Column(Integer, primary_key=True, index=True)
    commodity_name = Column(String(150), nullable=False, index=True)
    market_name = Column(String(150), nullable=False)
    district = Column(String(150), nullable=False)
    state = Column(String(150), default="Karnataka")
    min_price = Column(Float, nullable=False)
    max_price = Column(Float, nullable=False)
    modal_price = Column(Float, nullable=False)
    arrivals_tonnes = Column(Float, default=10.0)
    recorded_date = Column(String(50), default=lambda: utc_now().strftime("%Y-%m-%d"))


class MandiPriceCache(Base):
    __tablename__ = "mandi_price_cache"

    id = Column(Integer, primary_key=True, index=True)
    state = Column(String(150), nullable=False, index=True)
    commodity = Column(String(150), nullable=False, index=True)
    commodity_id = Column(Integer, index=True, nullable=True)
    category = Column(String(150), nullable=True)
    unit = Column(String(150), default="quintal")
    district = Column(String(150))
    market = Column(String(150))
    min_price = Column(Float, nullable=False)
    max_price = Column(Float, nullable=False)
    modal_price = Column(Float, nullable=False)
    previous_price = Column(Float, nullable=True)
    by_products = Column(JSON, nullable=True)
    source = Column(String(150), default="fallback")  # "data_gov" | "fallback"
    cached_at = Column(DateTime, default=utc_now, index=True)


class TwoWeekHistory(Base):
    __tablename__ = "two_week_history"

    id = Column(Integer, primary_key=True, index=True)
    state = Column(String(150), default="Karnataka", index=True)
    commodity_name = Column(String(150), nullable=False, index=True)
    day_offset = Column(Integer, nullable=False) # 0 = today, 13 = 13 days ago
    date_str = Column(String(50), nullable=False)
    min_price = Column(Float, nullable=False)
    max_price = Column(Float, nullable=False)
    modal_price = Column(Float, nullable=False)


class SeasonalHistoricalPrice(Base):
    __tablename__ = "seasonal_historical_prices"

    id = Column(Integer, primary_key=True, index=True)
    state = Column(String(150), default="Karnataka", index=True)
    commodity_name = Column(String(150), nullable=False, index=True)
    year = Column(Integer, nullable=False)       # 2021 to 2026
    month = Column(Integer, nullable=False)      # 1 to 12
    month_name = Column(String(50), nullable=False)
    avg_price = Column(Float, nullable=False)
    is_peak = Column(Boolean, default=False)
    is_drop = Column(Boolean, default=False)
    season_note = Column(Text)


class MarketPriceHistory(Base):
    __tablename__ = "market_price_history"
    __table_args__ = (
        UniqueConstraint(
            "commodity",
            "state",
            "market_name",
            "arrival_date",
            "variety",
            name="uq_market_price_history_comm_state_mkt_date_var",
        ),
        Index("ix_market_price_history_comm_date", "commodity", "arrival_date"),
        Index(
            "ix_market_price_history_state_comm_src_date",
            "state",
            "commodity",
            "source",
            "arrival_date",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    commodity = Column(String(150), nullable=False, index=True)
    variety = Column(String(100), nullable=False, default="", server_default="", index=True)
    market_name = Column(String(150), nullable=False, default="APMC Yeshwanthpur")
    district = Column(String(150), nullable=False, default="Bengaluru Urban", index=True)
    state = Column(String(150), nullable=False, default="Karnataka", index=True)
    arrival_date = Column(Date, nullable=False, index=True, default=lambda: utc_now().date())
    year = Column(Integer, nullable=False, index=True)
    month = Column(Integer, nullable=False, index=True)
    modal_price_inr = Column(Float, nullable=False)
    min_price_inr = Column(Float, nullable=False)
    max_price_inr = Column(Float, nullable=False)
    source = Column(String(100), nullable=False, default="agmarknet_live")
    recorded_at = Column(DateTime, nullable=False, default=utc_now)


class CommodityPriceForecast(Base):
    __tablename__ = "commodity_price_forecasts"
    __table_args__ = (
        UniqueConstraint(
            "commodity",
            "market",
            "variety",
            "horizon_days",
            name="uq_commodity_price_forecasts_key",
        ),
        Index(
            "ix_commodity_price_forecasts_lookup",
            "commodity",
            "market",
            "variety",
        ),
    )

    id = Column(Integer, primary_key=True)
    commodity = Column(String(150), nullable=False, index=True)
    state = Column(String(150), nullable=False, default="Karnataka", server_default="Karnataka", index=True)
    market = Column(String(150), nullable=False, default="", server_default="", index=True)
    variety = Column(String(100), nullable=False, default="", server_default="", index=True)
    horizon_days = Column(Integer, nullable=False)
    p10 = Column(Float, nullable=False)
    p50 = Column(Float, nullable=False)
    p90 = Column(Float, nullable=False)
    mape = Column(Float, nullable=True)
    interval_coverage = Column(Float, nullable=True)
    model_type = Column(String(50), nullable=False, default="ridge_seasonal", server_default="ridge_seasonal")
    observations_count = Column(Integer, nullable=True)
    anchor_price = Column(Float, nullable=True)
    trained_at = Column(DateTime, nullable=True, default=utc_now)
    updated_at = Column(DateTime, nullable=False, default=utc_now, onupdate=utc_now)


class NewsArticle(Base):
    __tablename__ = "news_articles"

    id = Column(Integer, primary_key=True, index=True)
    category_id = Column(Integer, nullable=False, index=True) # 1 to 9
    category_name = Column(String(150), nullable=False)
    category_kannada = Column(String(150), nullable=False)
    title = Column(String(255), nullable=False)
    title_kannada = Column(String(255))
    summary = Column(Text, nullable=False)
    summary_kannada = Column(Text)
    content = Column(Text)
    source = Column(String(150), default="Krishi Jagran / Dept of Agriculture Karnataka")
    read_time = Column(String(150), default="2 min read")
    published_date = Column(String(150), default=lambda: utc_now().strftime("%d %b %Y"))
    image_url = Column(String(255))
    key_takeaways = Column(Text) # JSON string array
    action_url = Column(String(255))
    voice_query_prompt = Column(String(255))


class NewsCache(Base):
    __tablename__ = "news_cache"

    state = Column(String(150), primary_key=True)
    lang = Column(String(50), primary_key=True)
    articles_json = Column(Text, nullable=False)
    source = Column(String(150), default="fallback")
    created_at = Column(DateTime, default=utc_now)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)
    expires_at = Column(DateTime, nullable=True)


class DairyProcurementRate(Base):
    __tablename__ = "dairy_procurement_rates"

    id = Column(Integer, primary_key=True, index=True)
    dairy_name = Column(String(150), nullable=False)  # KMF Nandini, Amul, Dodla, Heritage, Tirumala
    brand_logo = Column(String(150))
    milk_type = Column(String(150), nullable=False)   # Cow or Buffalo
    slab_name = Column(String(150), default="Standard Slab") # Standard Slab / High-Fat Slab
    base_fat_pct = Column(Float, nullable=False)     # e.g., 3.5% Cow, 6.0% Buffalo
    base_snf_pct = Column(Float, nullable=False)     # e.g., 8.5% Cow, 9.0% Buffalo
    rate_per_litre = Column(Float, nullable=False)   # Base procurement rate in Rs
    fat_rate_factor = Column(Float, default=4.5)     # Rs per 1% fat change
    snf_rate_factor = Column(Float, default=3.2)     # Rs per 1% SNF change
    govt_incentive = Column(Float, default=0.0)      # e.g. Rs 5.0 for KMF Ksheera Dhare scheme
    notes = Column(Text)


class LivestockBreed(Base):
    __tablename__ = "livestock_breeds"

    id = Column(Integer, primary_key=True, index=True)
    breed_name = Column(String(150), nullable=False)
    breed_kannada = Column(String(150))
    animal_type = Column(String(150), nullable=False) # Cow / Buffalo
    origin = Column(Text)
    avg_yield_litres = Column(Float, nullable=False)
    peak_yield_litres = Column(Float)
    fat_pct = Column(Float)
    climate_zone = Column(Text)
    min_temp_c = Column(Float, default=15.0)
    max_temp_c = Column(Float, default=38.0)
    heat_tolerance = Column(String(150)) # High, Moderate, Low
    drought_resistance = Column(String(150)) # High, Moderate, Low
    disease_resistance = Column(Text)
    feeding_requirement = Column(Text)
    description = Column(Text)


class FeedPlan(Base):
    __tablename__ = "feed_plans"

    id = Column(Integer, primary_key=True, index=True)
    animal_type = Column(String(150), nullable=False) # Cow / Buffalo
    stage = Column(String(150), nullable=False)       # Dry / Lactating
    plan_title = Column(String(200), nullable=False)
    plan_title_kannada = Column(String(200))
    body_weight_kg = Column(Integer, default=400)
    target_yield_litres = Column(Float, default=0.0)
    green_fodder_kg = Column(Float, nullable=False)  # Napier/Maize/Lucerne
    dry_fodder_kg = Column(Float, nullable=False)    # Paddy straw/Ragi straw
    concentrate_kg = Column(Float, nullable=False)   # Balanced cattle feed pellet/oil cake
    mineral_mixture_g = Column(Integer, default=50)  # grams
    bypass_fat_g = Column(Integer, default=0)        # grams
    salt_g = Column(Integer, default=30)             # grams
    water_litres = Column(Integer, default=60)
    schedule_tips = Column(Text)


class SireGuide(Base):
    __tablename__ = "sire_guides"

    id = Column(Integer, primary_key=True, index=True)
    dam_breed = Column(String(150), nullable=False)
    dam_breed_kannada = Column(String(150))
    recommended_sire = Column(String(150), nullable=False)
    recommended_sire_kannada = Column(String(150))
    purpose = Column(Text, nullable=False)
    expected_gain = Column(Text, nullable=False)
    inbreeding_caution = Column(Text)
    veterinary_tip = Column(Text)


class LivestockDisease(Base):
    __tablename__ = "livestock_diseases"

    id = Column(Integer, primary_key=True, index=True)
    symptom_key = Column(String(150), nullable=False, index=True)
    symptom_display = Column(String(150), nullable=False)
    symptom_kannada = Column(String(150))
    suspected_condition = Column(String(150), nullable=False)
    suspected_kannada = Column(String(150))
    urgency_level = Column(String(150), default="Medium") # Emergency, High, Medium, Low
    immediate_first_aid = Column(Text, nullable=False)
    avoid_doing = Column(Text)
    recommended_query = Column(Text)


class DairyCache(Base):
    __tablename__ = "dairy_cache"

    cache_key = Column(String(150), primary_key=True, index=True)
    endpoint = Column(String(150), index=True)
    state = Column(String(150), index=True)
    language = Column(String(50), index=True)
    data_json = Column(Text, nullable=False)
    created_at = Column(DateTime, default=utc_now)
    expires_at = Column(DateTime, nullable=False)


class VoiceQuery(Base):
    __tablename__ = "voice_queries"

    id = Column(Integer, primary_key=True, index=True)
    language = Column(String(50))
    query_text = Column(Text)
    response_text = Column(Text)
    created_at = Column(DateTime, default=utc_now)


class ScanRecord(Base):
    __tablename__ = "scan_records"

    id = Column(Integer, primary_key=True, index=True)
    mode = Column(Integer)
    image_filename = Column(String(255))
    result_json = Column(Text)
    created_at = Column(DateTime, default=utc_now)


# ============================================================================
# SPRINT 3: SCHEME NOTIFICATIONS & CHECKLIST PROGRESS
# ============================================================================

class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        UniqueConstraint(
            "scheme_code",
            "application_end_date",
            name="uq_notifications_scheme_code_deadline",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    category = Column(String(150), nullable=False, index=True) 
    # 'training' (Fellowships & Training), 'subsidies' (Govt Subsidies),
    # 'insurance' (Crop Insurance & Premium Dues), 'relief' (Drought & Flood Relief)
    title = Column(String(200), nullable=False)
    title_kannada = Column(String(200))
    summary = Column(Text, nullable=False)
    summary_kannada = Column(Text)
    benefit_amount = Column(String(150), nullable=False)
    deadline_date = Column(String(150), nullable=False)  # ISO string or human date
    deadline_timestamp = Column(String(150))            # For countdown timer
    urgency = Column(String(150), default="High")       # Urgent, High, Medium, Info
    eligibility_rules = Column(Text)                   # JSON array of strings
    authority = Column(String(150))
    portal_url = Column(String(255))
    helpline = Column(String(150))
    checklist_template = Column(Text)                  # JSON array of checklist items
    is_read = Column(Boolean, default=False)
    created_at = Column(DateTime, default=utc_now)

    # RTC Landholding & Eligibility Engine fields
    scheme_code = Column(String(150), nullable=True, index=True)
    state = Column(String(150), default="Karnataka")
    min_hectares = Column(Float, default=0.0)
    max_hectares = Column(Float, nullable=True)
    requires_rtc_ownership = Column(Boolean, default=False)
    eligible_ownership_types = Column(JSON, default=list)
    benefit_per_hectare = Column(Float, nullable=True)
    max_subsidy_hectares = Column(Float, default=2.0)
    subsidy_slabs = Column(JSON, nullable=True)
    application_start_date = Column(String(50), nullable=True)  # YYYY-MM-DD
    application_end_date = Column(String(50), nullable=True)    # YYYY-MM-DD
    required_documents = Column(JSON, default=list)
    apply_url = Column(String(255), nullable=True)


class FarmerSchemeChecklist(Base):
    __tablename__ = "farmer_scheme_checklists"
    __table_args__ = (
        Index("ix_farmer_scheme_checklists_farmer_scheme", "farmer_id", "scheme_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    farmer_id = Column(String(150), nullable=False, index=True)
    scheme_id = Column(Integer, ForeignKey("notifications.id"), nullable=False, index=True)
    checked_documents = Column(JSON, nullable=False, default=list)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class NotificationChecklistProgress(Base):
    __tablename__ = "notification_checklist_progress"

    id = Column(Integer, primary_key=True, index=True)
    notification_id = Column(Integer, ForeignKey("notifications.id"), nullable=False, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    doc_key = Column(String(150), nullable=False)       # 'aadhaar', 'bhoomi_rtc', 'bank_passbook', 'sowing_cert'
    doc_name = Column(String(150), nullable=False)
    doc_name_kannada = Column(String(150))
    is_completed = Column(Boolean, default=False)
    updated_at = Column(DateTime, default=utc_now)


# ============================================================================
# SPRINT 3: WHOLE-YEAR FARM & HOUSEHOLD BALANCE SHEET (LEDGER)
# ============================================================================

class FarmLedgerEntry(Base):
    __tablename__ = "farm_ledger_entries"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    entry_date = Column(String(50), nullable=False, index=True)  # YYYY-MM-DD
    crop_tag = Column(String(150), nullable=False, index=True)    # Paddy, Areca, Ginger, Corn, General/Household
    entry_type = Column(String(150), nullable=False, index=True)  # 'expense' or 'revenue'
    category = Column(String(150), nullable=False, index=True)
    # Categories:
    # 'cultivation' (seeds, fertilizers, pesticides, labor)
    # 'irrigation' (electricity/diesel, canal fees, pump maintenance)
    # 'harvest' (harvesting labor, threshing, transport, bagging)
    # 'household' (family living expenses or non-farm household income)
    # 'crop_sales' (sale of farm produce)
    sub_category = Column(String(150))
    description = Column(Text, nullable=False)
    amount = Column(Float, nullable=False)
    notes = Column(Text)
    entity_id = Column(Integer, nullable=True, index=True)
    product_or_provider_name = Column(String(200), nullable=True)
    detected_products = Column(JSON, nullable=True, default=list, server_default=text("'[]'"))
    unreadable_count = Column(Integer, nullable=False, default=0, server_default=text("0"))
    entry_source = Column(String(50), nullable=False, default="manual", server_default="manual")
    district = Column(String(150), nullable=True, index=True)
    client_mutation_id = Column(String(100), nullable=True, unique=True, index=True)
    created_at = Column(DateTime, default=utc_now)


# ============================================================================
# SPRINT 3: ALTERNATIVE CROPS BENCHMARKS
# ============================================================================

class AlternativeCropBenchmark(Base):
    __tablename__ = "alternative_crop_benchmarks"

    id = Column(Integer, primary_key=True, index=True)
    crop_name = Column(String(150), nullable=False, unique=True)
    crop_kannada = Column(String(150))
    suitable_soil_types = Column(Text, nullable=False) # JSON array: ["Red Sandy Loam", "Black Cotton Soil", ...]
    min_temp_c = Column(Float, default=15.0)
    max_temp_c = Column(Float, default=38.0)
    water_demand_level = Column(String(150), default="Medium") # Low, Medium, High
    water_requirement_mm = Column(String(150))
    growth_duration_days = Column(Integer)
    avg_cost_per_acre = Column(Float, nullable=False)
    avg_yield_per_acre = Column(String(150), nullable=False)
    avg_gross_revenue_per_acre = Column(Float, nullable=False)
    avg_net_profit_per_acre = Column(Float, nullable=False)
    profit_ratio = Column(Float, nullable=False) # Net Profit / Cost
    roi_percent = Column(Float, nullable=False)  # (Net Profit / Cost) * 100
    risk_factor = Column(String(150), default="Low-Medium")
    advantages = Column(Text)


# ============================================================================
# SPRINT 5: HELP DIRECTORY, VET DOCTORS, CATTLE & LIVESTOCK/PET MARKETPLACE
# ============================================================================

class ServiceContact(Base):
    __tablename__ = "service_contacts"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(150), nullable=False)
    category = Column(String(150), nullable=False, index=True)
    phone = Column(String(100), nullable=False)
    location = Column(String(150), nullable=False)
    notes = Column(Text)
    verification_status = Column(String(50), nullable=False, default="approved", index=True)  # "pending", "approved", "rejected"
    specialization = Column(String(200), nullable=True)
    qualification_or_reg = Column(String(150), nullable=True)
    crop_domains = Column(JSON, nullable=True)
    specific_crops = Column(JSON, nullable=True)
    whatsapp_number = Column(String(100), nullable=True)
    languages = Column(JSON, nullable=True)
    is_verified = Column(Boolean, nullable=False, default=True, server_default=sa_true())
    submitted_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    verified_by_admin = Column(String(150), nullable=True)
    created_at = Column(DateTime, default=utc_now)


class VetDoctor(Base):
    __tablename__ = "vet_doctors"

    id = Column(Integer, primary_key=True, index=True)
    name = Column(String(150), nullable=False)
    doctor_type = Column(String(150), nullable=False, index=True)  # "Local Cow Doctor" or "Veterinary Doctor"
    specialization = Column(String(200))
    phone = Column(String(100), nullable=False)
    location = Column(String(150), nullable=False)
    availability = Column(String(150))
    emergency_available = Column(Boolean, default=False)
    verification_status = Column(String(50), nullable=False, default="approved", index=True)  # "pending", "approved", "rejected"
    registration_number = Column(String(120), nullable=True)
    submitted_by_user_id = Column(Integer, ForeignKey("users.id"), nullable=True)
    verified_by_admin = Column(String(150), nullable=True)


class CattleListing(Base):
    __tablename__ = "cattle_listings"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(200), nullable=False)
    breed = Column(String(150), nullable=False, index=True)
    animal_type = Column(String(150), nullable=False, index=True)  # "Cow", "Buffalo", "Heifer", "Calf"
    price_inr = Column(Float, nullable=False)
    milk_yield_liters_per_day = Column(Float, default=0.0)
    age_years = Column(Float, default=0.0)
    location = Column(String(150), nullable=False)
    owner_name = Column(String(150), nullable=False)
    owner_phone = Column(String(100), nullable=False)
    description = Column(Text)
    created_at = Column(DateTime, default=utc_now)


class LivestockPetListing(Base):
    __tablename__ = "livestock_pet_listings"

    id = Column(Integer, primary_key=True, index=True)
    title = Column(String(200), nullable=False)
    category = Column(String(150), nullable=False, index=True)  # "Poultry", "Goats & Sheep", "Pets", "Domestic Animals"
    breed_or_type = Column(String(150), nullable=False)
    quantity = Column(Integer, default=1)
    age = Column(String(150))
    price_inr = Column(Float, nullable=False)
    location = Column(String(150), nullable=False)
    owner_name = Column(String(150), nullable=False)
    owner_phone = Column(String(100), nullable=False)
    description = Column(Text)
    created_at = Column(DateTime, default=utc_now)


# ============================================================================
# MONEY MANAGEMENT & FUTURE INVESTING (WEALTH PLANNER & LOAN TRACKER)
# ============================================================================

class UserLoan(Base):
    __tablename__ = "user_loans"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    pan_masked = Column(String(50), nullable=False, index=True)
    lender_name = Column(String(150), nullable=False)
    loan_type = Column(String(150), nullable=False)
    principal_amount = Column(Float, nullable=False)
    outstanding_balance = Column(Float, nullable=False)
    interest_rate_annual = Column(Float, nullable=False)
    emi_amount = Column(Float, default=0.0)
    next_due_date = Column(String(50), nullable=False)
    interest_accumulated = Column(Float, default=0.0)
    status = Column(String(150), default="active", nullable=False, index=True)  # "active" | "closed"
    created_at = Column(DateTime, default=utc_now)


class WealthPlanProfile(Base):
    __tablename__ = "wealth_plan_profiles"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(Integer, ForeignKey("users.id"), nullable=True, index=True)
    net_profit = Column(Float, nullable=False, default=0.0)
    household_reserve = Column(Float, nullable=False, default=0.0)
    next_cultivation_reserve = Column(Float, nullable=False, default=0.0)
    harvest_reserve = Column(Float, nullable=False, default=0.0)
    other_reserve = Column(Float, nullable=False, default=0.0)
    life_commitments = Column(JSON, nullable=False, default=list)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


# ============================================================================
# LIVE LOCATION MEMORY (WHATSAPP + WEB API)
# ============================================================================

class UserLocation(Base):
    __tablename__ = "user_locations"

    id = Column(Integer, primary_key=True, index=True)
    user_id = Column(String(150), nullable=False, unique=True, index=True)
    phone_number = Column(String(100), nullable=True, index=True)
    latitude = Column(Float, nullable=True)
    longitude = Column(Float, nullable=True)
    district = Column(String(150), nullable=True)
    taluk = Column(String(150), nullable=True)
    hobli = Column(String(150), nullable=True)
    village = Column(String(150), nullable=True)
    state = Column(String(150), nullable=True)
    location_name = Column(String(255), nullable=True)
    language_code = Column(String(50), nullable=True)
    awaiting_language_choice = Column(Boolean, default=False)
    rtc_ownership_type = Column(String(150), default="landless")
    survey_number = Column(String(100), nullable=True)
    hissa_number = Column(String(50), nullable=True)
    land_acres = Column(Float, default=0.0)
    land_guntas = Column(Float, default=0.0)
    land_hectares = Column(Float, default=0.0)
    farmer_category = Column(String(150), default="landless")
    irrigation_type = Column(String(100), nullable=True)
    soil_type = Column(String(100), nullable=True)
    has_fruits_id = Column(Boolean, default=False)
    fruits_fid = Column(String(100), nullable=True)
    primary_crops = Column(JSON, nullable=True)
    social_category = Column(String(150), default="general")
    whatsapp_onboarding_step = Column(String(150), nullable=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)

    @property
    def language(self) -> Optional[str]:
        return self.language_code

    @language.setter
    def language(self, value: Optional[str]) -> None:
        self.language_code = value


class WhatsAppUserState(Base):
    __tablename__ = "whatsapp_user_states"

    id = Column(Integer, primary_key=True, index=True)
    phone_number = Column(String(100), nullable=False, unique=True, index=True)
    preferred_language = Column(String(50), default="kn-IN")
    awaiting_location = Column(Boolean, default=False)
    pending_question = Column(Text, nullable=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


# ============================================================================
# PRODUCT & SERVICE SUCCESS RATE ENGINE + BUSINESS LEDGER PORTALS
# ============================================================================

class CatalogEntity(Base):
    __tablename__ = "catalog_entities"

    id = Column(Integer, primary_key=True, index=True)
    entity_type = Column(String(150), nullable=False, index=True)  # "product" | "service_provider"
    name = Column(String(200), nullable=False, index=True)
    category = Column(String(150), nullable=False, index=True)
    # "water_pump", "machinery", "tools", "borewell", "mechanic", "electrician", "contract_service"
    brand_or_specialty = Column(String(200), nullable=True)
    district = Column(String(150), nullable=True, index=True)
    state = Column(String(150), default="Karnataka", index=True)
    contact_phone = Column(String(100), nullable=True)
    created_at = Column(DateTime, default=utc_now)


class VerifiedReview(Base):
    __tablename__ = "verified_reviews"

    id = Column(Integer, primary_key=True, index=True)
    entity_id = Column(Integer, ForeignKey("catalog_entities.id"), nullable=False, index=True)
    reviewer_role = Column(String(150), nullable=False, default="farmer", index=True)  # "farmer" | "shop_owner"
    farmer_name = Column(String(150), nullable=False)
    district = Column(String(150), nullable=True)
    linked_expense_id = Column(Integer, nullable=True, index=True)
    outcome_status = Column(String(150), nullable=False, default="success")  # "success" | "average" | "complaint"
    rating_score = Column(Integer, nullable=False, default=5)  # 1 to 5
    tags = Column(JSON, nullable=False, default=list)
    comment_text = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now)


class BusinessLedgerEntry(Base):
    __tablename__ = "business_ledger_entries"

    id = Column(Integer, primary_key=True, index=True)
    business_role = Column(String(150), nullable=False, index=True)  # "shop_owner" | "service_provider"
    business_name = Column(String(200), nullable=False, index=True)
    district = Column(String(150), nullable=True, index=True)
    entry_date = Column(String(50), nullable=False, index=True)  # YYYY-MM-DD
    item_or_service_name = Column(String(200), nullable=False)
    entity_id = Column(Integer, ForeignKey("catalog_entities.id"), nullable=True, index=True)
    quantity_or_units = Column(Float, nullable=False, default=1.0)
    revenue_amount = Column(Float, nullable=False, default=0.0)
    expense_cost = Column(Float, nullable=False, default=0.0)
    credit_pending = Column(Float, nullable=False, default=0.0)
    customer_impression = Column(String(150), nullable=False, default="positive")  # "positive" | "neutral" | "complaint"
    notes = Column(Text, nullable=True)
    created_at = Column(DateTime, default=utc_now)


class ShopInventoryItem(Base):
    __tablename__ = "shop_inventory_items"

    id = Column(Integer, primary_key=True, index=True)
    seller_user_id = Column(Integer, ForeignKey("users.id"), nullable=False, index=True)
    catalog_entity_id = Column(Integer, ForeignKey("catalog_entities.id"), nullable=True, index=True)
    item_name = Column(String(200), nullable=False, index=True)
    category = Column(String(100), nullable=False, index=True)  # "machinery", "tools", "water_pump", "inputs"
    brand_or_model = Column(String(150), nullable=True)
    unit = Column(String(50), nullable=False, default="unit")
    selling_price_inr = Column(Float, nullable=False)
    mrp_inr = Column(Float, nullable=True)
    available_stock = Column(Integer, nullable=False, default=0)
    is_out_of_stock = Column(Boolean, nullable=False, default=False, index=True)
    updated_at = Column(DateTime, default=utc_now, onupdate=utc_now)


class DairyCollectionLog(Base):
    __tablename__ = "dairy_collection_logs"

    id = Column(Integer, primary_key=True, index=True)
    collection_date = Column(String(50), nullable=False, index=True)  # YYYY-MM-DD
    shift = Column(String(30), nullable=False, default="AM")          # AM or PM
    farmer_id = Column(String(100), nullable=True, index=True)
    society_code = Column(String(150), nullable=True)
    operator_name = Column(String(150), nullable=True)
    litres = Column(Float, nullable=False)
    fat_pct = Column(Float, nullable=False)
    snf_pct = Column(Float, nullable=False)
    base_rate = Column(Float, nullable=False, default=0.0)
    state_incentive = Column(Float, nullable=False, default=0.0)
    total_amount = Column(Float, nullable=False)
    settled_to_finance = Column(Boolean, default=False, index=True)
    is_corrected = Column(Boolean, default=False, index=True)
    last_correction_reason = Column(String(300), nullable=True)
    is_locked = Column(Boolean, nullable=False, default=True)
    source_device = Column(String(150), nullable=True, default="AMCS-IOT-SCALE")
    integrity_hash = Column(String(64), nullable=True)
    client_mutation_id = Column(String(100), nullable=True, unique=True, index=True)
    created_at = Column(DateTime, default=utc_now)


class DairyMember(Base):
    __tablename__ = "dairy_members"

    id = Column(Integer, primary_key=True, index=True)
    farmer_id = Column(String(100), nullable=False, unique=True, index=True)  # e.g. DCS-101
    user_id = Column(String(150), nullable=True, index=True)  # links primary demo profile e.g. default_farmer
    name = Column(String(150), nullable=False, index=True)
    phone_number = Column(String(100), nullable=False, index=True)
    village = Column(String(150), nullable=True)
    cattle_count = Column(Integer, nullable=False, default=1)
    bank_name = Column(String(150), nullable=True)
    bank_account_last3 = Column(String(10), nullable=True)
    created_at = Column(DateTime, default=utc_now)


class DairyPourAudit(Base):
    __tablename__ = "dairy_pour_audits"

    id = Column(Integer, primary_key=True, index=True)
    pour_id = Column(Integer, ForeignKey("dairy_collection_logs.id"), nullable=False, index=True)
    farmer_id = Column(String(100), nullable=True, index=True)
    old_litres = Column(Float, nullable=False)
    new_litres = Column(Float, nullable=False)
    old_fat = Column(Float, nullable=False)
    new_fat = Column(Float, nullable=False)
    old_snf = Column(Float, nullable=False)
    new_snf = Column(Float, nullable=False)
    old_amount = Column(Float, nullable=False)
    new_amount = Column(Float, nullable=False)
    reason = Column(String(300), nullable=False)
    edited_by = Column(String(150), nullable=False, default="Secretary")
    created_at = Column(DateTime, default=utc_now)


class DairySecurityAlert(Base):
    __tablename__ = "dairy_security_alerts"

    id = Column(Integer, primary_key=True, index=True)
    alert_type = Column(String(150), nullable=False, index=True)  # "TAMPER_ATTEMPT" | "HARDWARE_MALFUNCTION"
    farmer_id = Column(String(100), nullable=True, index=True)
    pour_id = Column(Integer, nullable=True, index=True)
    details = Column(Text, nullable=False)
    operator_name = Column(String(150), nullable=True)
    sms_dispatched = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=utc_now)


class MilkYieldCertificate(Base):
    __tablename__ = "milk_yield_certificates"

    id = Column(Integer, primary_key=True, index=True)
    cert_number = Column(String(150), nullable=False, unique=True, index=True)
    farmer_id = Column(String(100), nullable=False, index=True)
    member_name = Column(String(150), nullable=False)
    village = Column(String(150), nullable=True)
    society_code = Column(String(150), nullable=True)
    pashu_aadhaar_tag = Column(String(60), nullable=True)
    cattle_breed = Column(String(150), nullable=False)
    lactation_info = Column(String(150), nullable=False)
    period_days = Column(Integer, nullable=False)
    start_date = Column(String(50), nullable=False)
    end_date = Column(String(50), nullable=False)
    total_pours = Column(Integer, nullable=False, default=0)
    total_litres = Column(Float, nullable=False, default=0.0)
    avg_daily_litres = Column(Float, nullable=False, default=0.0)
    peak_day_litres = Column(Float, nullable=False, default=0.0)
    avg_fat = Column(Float, nullable=False, default=0.0)
    avg_snf = Column(Float, nullable=False, default=0.0)
    authorized_by = Column(String(150), nullable=False)
    ledger_digest_hash = Column(String(64), nullable=False)
    status = Column(String(150), nullable=False, default="AUTHORIZED")
    issued_at = Column(DateTime, default=utc_now)


class SmsOutboxLog(Base):
    __tablename__ = "sms_outbox_logs"

    id = Column(Integer, primary_key=True, index=True)
    recipient_phone = Column(String(100), nullable=False, default="+919999999999")
    message_text = Column(Text, nullable=False)
    provider = Column(String(150), nullable=False, default="local_outbox")
    status = Column(String(150), nullable=False, default="sent")
    provider_message_id = Column(String(150), nullable=True)
    created_at = Column(DateTime, default=utc_now)


# ============================================================================
# ROLE-BASED AUTHENTICATION & USER DIRECTORY
# ============================================================================

class User(Base):
    __tablename__ = "users"
    __table_args__ = (
        Index("uq_users_phone_role", "phone_number", "role", unique=True),
        Index("ix_users_role_entity", "role", "linked_entity_id"),
    )

    id = Column(Integer, primary_key=True, index=True)
    role = Column(String(150), nullable=False, index=True)  # farmer | amcs_operator | agri_shop | service_provider | admin
    full_name = Column(String(150), nullable=False)
    phone_number = Column(String(100), nullable=False, index=True)
    pin_hash = Column(String(128), nullable=False)
    village_or_city = Column(String(150), nullable=True)
    linked_entity_id = Column(String(150), nullable=True, index=True)
    business_or_license_info = Column(String(200), nullable=True)
    is_verified = Column(Boolean, nullable=False, default=True)
    subscription_plan = Column(String(50), nullable=False, default="free")  # "free" | "monthly_pass"
    subscription_expires_at = Column(DateTime, nullable=True)
    created_at = Column(DateTime, default=utc_now)


class AuthOtp(Base):
    __tablename__ = "auth_otps"
    __table_args__ = (
        Index("ix_auth_otps_phone_role", "phone_number", "role"),
    )

    id = Column(Integer, primary_key=True, index=True)
    phone_number = Column(String(100), nullable=False, index=True)
    role = Column(String(150), nullable=False, index=True)
    otp_code = Column(String(30), nullable=False)
    expires_at = Column(DateTime, nullable=False)
    verified = Column(Boolean, nullable=False, default=False)
    created_at = Column(DateTime, default=utc_now)


class ProcessedWhatsAppMessage(Base):
    __tablename__ = "processed_whatsapp_messages"

    message_id = Column(String(128), primary_key=True, index=True)
    sender_phone = Column(String(32), nullable=False)
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


class WhatsAppUserSession(Base):
    __tablename__ = "whatsapp_user_sessions"

    phone_number = Column(String(32), primary_key=True, index=True)
    language_code = Column(String(16), default="kn", nullable=False)
    district = Column(String(100), nullable=True)
    village = Column(String(150), nullable=True)
    onboarding_state = Column(String(32), default="IDLE", server_default="IDLE", nullable=False)
    total_acres = Column(Float, nullable=True)
    ownership_type = Column(String(50), nullable=True)
    primary_crops = Column(JSON, nullable=True)
    last_scan_mode = Column(String(32), nullable=True)
    last_scan_summary = Column(Text, nullable=True)
    last_scheme_alert_date = Column(Date, nullable=True)
    updated_at = Column(
        DateTime(timezone=True),
        default=lambda: datetime.now(timezone.utc),
        onupdate=lambda: datetime.now(timezone.utc),
    )


class DailyAlertDispatchLog(Base):
    __tablename__ = "daily_alert_dispatch_logs"
    __table_args__ = (
        UniqueConstraint(
            "phone_number",
            "alert_type",
            "alert_date_ist",
            name="uq_daily_alert_dispatch_phone_type_date",
        ),
    )

    id = Column(Integer, primary_key=True, index=True)
    phone_number = Column(String(32), nullable=False, index=True)
    alert_type = Column(String(32), nullable=False, index=True)  # "scheme" | "mandi"
    alert_date_ist = Column(Date, nullable=False, index=True)
    scheme_code = Column(String(150), nullable=True)
    delivery_status = Column(String(50), nullable=False, default="dispatched")
    created_at = Column(DateTime(timezone=True), default=lambda: datetime.now(timezone.utc))


# ============================================================================
# ANONYMIZED AGRI-INPUT DEMAND & OUTBREAK INTELLIGENCE
# ============================================================================

class AgriDemandSignal(Base):
    """
    Anonymized demand and crop-health intelligence captured from scans, voice/text
    queries, and WhatsApp interactions. Strictly excludes all farmer PII (no
    user IDs, names, phone numbers, coordinates, or raw user text).
    """

    __tablename__ = "agri_demand_signals"
    __table_args__ = (
        Index("ix_agri_demand_signals_district_crop_created", "district", "crop_name", "created_at"),
        Index("ix_agri_demand_signals_district_created", "district", "created_at"),
    )

    id = Column(Integer, primary_key=True, index=True)
    signal_source = Column(String(64), nullable=False, index=True)
    crop_name = Column(String(150), nullable=True, index=True)
    detected_issue_or_topic = Column(String(200), nullable=True, index=True)
    input_category = Column(String(64), nullable=True, index=True)
    recommended_molecule_or_product = Column(String(250), nullable=True)
    district = Column(String(150), nullable=True, index=True)
    taluk = Column(String(150), nullable=True, index=True)
    created_at = Column(DateTime, nullable=False, default=utc_now, index=True)


class DiversificationSignal(Base):
    """
    Anonymized pre-season crop diversification exploration & agronomist routing signals.
    Aggregated by district and target_crop for B2B input and irrigation stocking insights.
    """

    __tablename__ = "diversification_signals"
    __table_args__ = (
        Index("ix_diversification_signals_district_crop_created", "district", "target_crop", "created_at"),
    )

    id = Column(Integer, primary_key=True, autoincrement=True, index=True)
    farmer_hash = Column(String(128), nullable=True)
    district = Column(String(150), nullable=False, index=True)
    taluk = Column(String(150), nullable=True)
    soil_type = Column(String(120), nullable=True)
    current_crops = Column(JSON, nullable=True)
    target_crop = Column(String(150), nullable=False, index=True)
    crop_category = Column(String(100), nullable=True)
    water_requirement = Column(String(100), nullable=True)
    event_type = Column(String(64), nullable=False)
    intent_score = Column(Integer, nullable=False, default=1)
    agronomist_id = Column(Integer, nullable=True)
    created_at = Column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        default=lambda: datetime.now(timezone.utc),
        index=True,
    )


class AgriNewsArticle(Base):
    """Persisted live agricultural news articles synced from Indian & state RSS feeds."""

    __tablename__ = "agri_news_articles"
    __table_args__ = (
        UniqueConstraint("url_hash", name="uq_agri_news_articles_url_hash"),
        Index("ix_agri_news_articles_state_topic_published", "state", "topic", "published_at"),
    )

    id = Column(Integer, primary_key=True)
    url_hash = Column(String(64), nullable=False, unique=True, index=True)
    source_url = Column(Text, nullable=False)
    title = Column(String(500), nullable=False)
    summary = Column(Text, nullable=False)
    key_takeaways_json = Column(Text, nullable=False)
    topic = Column(Integer, nullable=False)
    state = Column(String(120), nullable=False)
    source = Column(String(150), nullable=False)
    image_url = Column(Text, nullable=False)
    published_at = Column(DateTime, nullable=False, index=True)
    fetched_at = Column(DateTime, nullable=False, default=utc_now)

