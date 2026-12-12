"""
Seed comprehensive realistic Karnataka data for Farm Advisor Sprint 1 & Sprint 2 (Parts A & B).
Covers:
- APMC Commodities & 14-Day Price History
- Regional Cross-Mandi APMC Rates
- 6-Year Monthly Historical Prices (2021–2026) with Seasonal Peaks & Drops
- 9 Curated Agricultural News Topics with Subsidy & Price Figures + Voice Assistant Queries
- Company Dairy Milk Procurement Board (KMF Nandini, Amul, Dodla, Heritage, Tirumala)
- Weather-Matched High-Yield Cattle & Buffalo Breeds (including Malnad Gidda)
- Targeted Feed & Nutrition Plans (Dry vs Lactating)
- Sire Semen Matching Guide
- Livestock Disease & Behavior Variation Advisor
"""
import sys
import os
import random
import json
from datetime import datetime, timedelta
from typing import Optional

sys.path.append(os.path.dirname(__file__))

from database import SessionLocal, hash_pin_salted, utc_now
import models
from commodity_catalog import PAN_INDIA_COMMODITIES, normalize_category
from services import agmarknet

KARNATAKA_COMMODITIES = [
    {
        "name": item["name"],
        "name_kannada": item.get("name_kannada"),
        "name_hindi": item.get("name_hindi"),
        "category": item["category"],
        "unit": item["unit"],
        "current_price": item["current_price"],
        "previous_price": item["previous_price"],
        "min_price": item["min_price"],
        "max_price": item["max_price"],
        "market": item["market"],
        "state": item.get("state", "Karnataka"),
        "by_products": item.get("by_products", []),
    }
    for item in PAN_INDIA_COMMODITIES
]


def seed_commodities(db):
    existing_by_name = {c.name: c for c in db.query(models.Commodity).all()}
    # Migrate legacy "Areca Nut (Chali)" commodity row to "Areca Nut"
    legacy_areca = existing_by_name.get("Areca Nut (Chali)")
    if legacy_areca is not None:
        if "Areca Nut" not in existing_by_name:
            legacy_areca.name = "Areca Nut"
            existing_by_name["Areca Nut"] = existing_by_name.pop("Areca Nut (Chali)")
        else:
            db.delete(legacy_areca)
            existing_by_name.pop("Areca Nut (Chali)", None)

    for c_data in KARNATAKA_COMMODITIES:
        existing = existing_by_name.get(c_data["name"])
        if existing:
            existing.category = c_data["category"]
            existing.unit = c_data["unit"]
            existing.by_products = c_data["by_products"]
            if c_data["name"] == "Areca Nut":
                existing.name_kannada = c_data["name_kannada"]
                existing.name_hindi = c_data["name_hindi"]
            else:
                if not existing.name_kannada and c_data.get("name_kannada"):
                    existing.name_kannada = c_data["name_kannada"]
                if not existing.name_hindi and c_data.get("name_hindi"):
                    existing.name_hindi = c_data["name_hindi"]
        else:
            db.add(models.Commodity(**c_data))

    # Normalize any legacy extra rows (e.g. Paddy (Coarse), Areca Nut (Red))
    for name, c in existing_by_name.items():
        if name not in {item["name"] for item in KARNATAKA_COMMODITIES}:
            c.category = normalize_category(c.category, name)
            c.unit = c.unit or "quintal"
    db.commit()


def cleanup_synthetic_market_data(db):
    """Purge any synthetic/seeded price trajectories and keep only real Agmarknet records."""
    agmarknet.purge_synthetic_market_price_history(db)


def seed_news_articles(db):
    # Always refresh to ensure exact 9 categories and rich figures
    db.query(models.NewsArticle).delete()

    articles = [
        # 1. Commodity Rates & Market Trends
        {
            "category_id": 1,
            "category_name": "Commodity Rates & Market Trends",
            "category_kannada": "ಕೃಷಿ ದರ ಮತ್ತು ಮಾರುಕಟ್ಟೆ ಪ್ರವೃತ್ತಿಗಳು",
            "title": "Areca Nut Prices Cross ₹45,200/q in Shimoga & Sirsi APMC as Export Demand Surges",
            "title_kannada": "ಶಿವಮೊಗ್ಗ ಹಾಗೂ ಶಿರಸಿ ಎಪಿಎಂಸಿಯಲ್ಲಿ ಅಡಿಕೆ ಚಾಲಿ ಬೆಲೆ ₹45,200 ಗಡಿ ದಾಟಿದೆ — ರಫ್ತು ಬೇಡಿಕೆ ಹೆಚ್ಚಳ",
            "summary": "High-grade Chali arecanut crossed ₹45,200 per quintal in Shivamogga, Sagara, and Sirsi mandis due to strong post-festival demand and low arrival volume from coastal areas.",
            "summary_kannada": "ದೀಪಾವಳಿ ನಂತರದ ಹೆಚ್ಚಿನ ಬೇಡಿಕೆ ಮತ್ತು ಕರಾವಳಿಯಿಂದ ಕಡಿಮೆ ಸರಕು ಆಗಮನದಿಂದಾಗಿ ಅಡಿಕೆ ಬೆಲೆ ಗಣನೀಯ ಏರಿಕೆ ಕಂಡಿದೆ.",
            "content": "Trade analysts project steady prices through January 2027. Farmers are advised to dry their produce to <11% moisture to prevent fungal spots and maximize grading scores at APMC auctions.",
            "source": "Agmarknet Karnataka & CAMPCO Report",
            "read_time": "3 min read",
            "published_date": "24 Nov 2026",
            "key_takeaways": json.dumps([
                "Chali modal price touched ₹45,200/q at Sirsi APMC (up by ₹2,000/q)",
                "Red/Bette areca holding firm at ₹38,000–₹39,500/q",
                "Moisture control (<11%) crucial for achieving Grade-A pricing",
            ]),
            "voice_query_prompt": "ಇಂದು ಕರ್ನಾಟಕದಲ್ಲಿ ಅಡಿಕೆ ಮತ್ತು ಕಾಳುಮೆಣಸಿನ ಮಾರುಕಟ್ಟೆ ದರ ಹೇಗಿದೆ?",
        },
        # 2. Agricultural Tools Available in Govt Subsidies
        {
            "category_id": 2,
            "category_name": "Agricultural Tools Available in Govt Subsidies",
            "category_kannada": "ಸರ್ಕಾರದ ಸಬ್ಸಿಡಿ ಕೃಷಿ ಯಂತ್ರೋಪಕರಣಗಳು",
            "title": "Karnataka Krishi Yanthradhare: 50% to 90% Subsidy on Power Weeders, Tillers & Mini Tractors",
            "title_kannada": "ಕೃಷಿ ಯಂತ್ರಧಾರೆ: ಪವರ್ ವೀಡರ್ ಮತ್ತು ಮಿನಿ ಟ್ರ್ಯಾಕ್ಟರ್‌ಗಳಿಗೆ 50% ರಿಂದ 90% ಸಬ್ಸಿಡಿ ಅರ್ಜಿ ಆಹ್ವಾನ",
            "summary": "State Agriculture Department opens registrations on the K-Kisan portal for farm mechanization machinery with up to 50% subsidy for General category and 90% for SC/ST farmers.",
            "summary_kannada": "ರೈತರಿಗೆ ಕೃಷಿ ಯಂತ್ರೋಪಕರಣಗಳ ಮೇಲೆ ಸಬ್ಸಿಡಿ ನೀಡಲು ಕೆ-ಕಿಸಾನ್ ಪೋರ್ಟಲ್‌ನಲ್ಲಿ ಅರ್ಜಿ ಸ್ವೀಕಾರ ಆರಂಭವಾಗಿದೆ.",
            "content": "Eligible implements include brush cutters (₹18,000 subsidy), power rotary tillers (₹45,000 subsidy), paddy transplanters, and 4WD mini tractors (up to ₹1,50,000 subsidy). Apply online with RTC (Pahani) and Aadhaar card through nearest Raitha Samparka Kendra.",
            "source": "Dept of Agriculture, Govt of Karnataka",
            "read_time": "4 min read",
            "published_date": "23 Nov 2026",
            "key_takeaways": json.dumps([
                "50% subsidy for general farmers; 90% subsidy for SC/ST beneficiaries",
                "Power weeders available at subsidized rate of ₹14,000 (MRP ₹32,000)",
                "Apply via Raitha Samparka Kendra / Seva Sindhu with Pahani (RTC)",
            ]),
            "voice_query_prompt": "ಕೃಷಿ ಯಂತ್ರಧಾರೆ ಯೋಜನೆಯಡಿ ಪವರ್ ವೀಡರ್ ಮತ್ತು ಟ್ರ್ಯಾಕ್ಟರ್ ಸಬ್ಸಿಡಿ ಪಡೆಯುವುದು ಹೇಗೆ?",
        },
        # 3. Upcoming Weather & Monsoon Alerts
        {
            "category_id": 3,
            "category_name": "Upcoming Weather & Monsoon Alerts",
            "category_kannada": "ಹವಾಮಾನ ಮತ್ತು ಮುಂಗಾರು ಮುನ್ಸೂಚನೆ",
            "title": "IMD Weather Watch: Northeast Monsoon Trough to Bring Scattered Showers in South Interior Karnataka",
            "title_kannada": "ದಕ್ಷಿಣ ಒಳನಾಡಿನಲ್ಲಿ ಮುಂದಿನ 3 ದಿನ ಸಾಧಾರಣ ಮಳೆ ಸಾಧ್ಯತೆ — ಹವಾಮಾನ ಇಲಾಖೆ ಮುನ್ಸೂಚನೆ",
            "summary": "Bengaluru Rural, Mysuru, Hassan, and Mandya may experience localized thunder-showers over the weekend. Farmers are advised to complete paddy harvesting before Friday evening.",
            "summary_kannada": "ಹಾಸನ, ಮೈಸೂರು ಮತ್ತು ಮಂಡ್ಯ ಜಿಲ್ಲೆಗಳಲ್ಲಿ ಹಗುರದಿಂದ ಸಾಧಾರಣ ಮಳೆಯಾಗುವ ಸಾಧ್ಯತೆ.",
            "content": "North Interior Karnataka (Belagavi, Bagalkote, Vijayapura) will remain dry with dropping night temperatures (15°C–17°C) favorable for Bengal gram and sunflower germination. Avoid open-field threshing in coastal and southern blocks.",
            "source": "IMD Bengaluru & KSNDMC",
            "read_time": "2 min read",
            "published_date": "25 Nov 2026",
            "key_takeaways": json.dumps([
                "Scattered evening showers (15–25mm) in South Interior districts",
                "Dry sunny days ideal for drying harvested grains in North Karnataka",
                "Night temperature dipping to 16°C in Malnad belts",
            ]),
            "voice_query_prompt": "ಮುಂದಿನ 5 ದಿನ ನಮ್ಮ ಜಿಲ್ಲೆಯಲ್ಲಿ ಮಳೆ ಬೀಳುವ ಸಾಧ್ಯತೆ ಇದೆಯೇ?",
        },
        # 4. Price Decreases in Agri Tools & Vehicles
        {
            "category_id": 4,
            "category_name": "Price Decreases in Agri Tools & Vehicles",
            "category_kannada": "ಕೃಷಿ ಸಲಕರಣೆಗಳ ದರ ಇಳಿಕೆ ಮತ್ತು ಕೊಡುಗೆಗಳು",
            "title": "Major Tractor Manufacturers Announce Year-End Price Cuts Up to ₹45,000 and 0% Processing Loans",
            "title_kannada": "ವರ್ಷಾಂತ್ಯದ ಕೊಡುಗೆ: ಟ್ರ್ಯಾಕ್ಟರ್ ಬೆಲೆ ₹45,000 ದರ ಕಡಿತ ಮತ್ತು ಶೂನ್ಯ ಬಡ್ಡಿ ಸಾಲ ಸೌಲಭ್ಯ",
            "summary": "Leading farm vehicle manufacturers announce seasonal discounts up to ₹45,000 on 35HP to 50HP tractors along with extended 6-year engine warranty for Karnataka farmers.",
            "summary_kannada": "ಕೃಷಿ ಟ್ರ್ಯಾಕ್ಟರ್‌ಗಳ ಮೇಲೆ ವರ್ಷಾಂತ್ಯದ ವಿಶೇಷ ರಿಯಾಯಿತಿ ಮತ್ತು ಸುಲಭ ಕಂತಿನ ಸಾಲ ಲಭ್ಯ.",
            "content": "Competitive pricing in battery-operated knapsack sprayers was also noted, with prices dropping below ₹2,200 for 16-liter lithium-ion dual-motor models at local agro-dealers across Hubballi, Davangere, and Shivamogga.",
            "source": "Agri Machinery Business Standard",
            "read_time": "3 min read",
            "published_date": "22 Nov 2026",
            "key_takeaways": json.dumps([
                "Year-end cash discount: ₹45,000 on 45HP tractors",
                "16-liter lithium battery sprayers slashed to ₹2,200 (earlier ₹3,400)",
                "Zero down payment finance available through SBI Agri Branch",
            ]),
            "voice_query_prompt": "ಕಡಿಮೆ ದರದಲ್ಲಿ ಬ್ಯಾಟರಿ ಸ್ಪ್ರೇಯರ್ ಮತ್ತು ಮಿನಿ ಟ್ರ್ಯಾಕ್ಟರ್ ಎಲ್ಲಿ ಸಿಗುತ್ತದೆ?",
        },
        # 5. Government Support Schemes for Farmers
        {
            "category_id": 5,
            "category_name": "Government Support Schemes for Farmers",
            "category_kannada": "ರೈತ ಬೆಂಬಲ ಮತ್ತು ಕಲ್ಯಾಣ ಯೋಜನೆಗಳು",
            "title": "Ksheera Dhare Direct Subsidy Released: ₹5/Litre Deposited Directly to 9.2 Lakh KMF Milk Producers",
            "title_kannada": "ಕ್ಷೀರಧಾರೆ ಯೋಜನೆ: 9.2 ಲಕ್ಷ ಹಾಲು ಉತ್ಪಾದಕರಿಗೆ ಪ್ರತಿ ಲೀಟರ್‌ಗೆ ₹5 ಪ್ರೋತ್ಸಾಹಧನ ನೇರ ಖಾತೆಗೆ ಜಮೆ",
            "summary": "Animal Husbandry Department disburses ₹460 Crore pending Ksheera Dhare subsidy directly into Aadhaar-linked DBT bank accounts of milk producers supplying to KMF Nandini dairy unions.",
            "summary_kannada": "ಕೆಎಂಎಫ್ ನಂದಿನಿ ಹಾಲು ಉತ್ಪಾದಕರ ಖಾತೆಗೆ ನೇರವಾಗಿ ಡಿಬಿಟಿ ಮೂಲಕ ₹5 ಪ್ರತಿ ಲೀಟರ್ ಪ್ರೋತ್ಸಾಹಧನ ಜಮೆಯಾಗಿದೆ.",
            "content": "Beneficiaries can verify payment status through the FRUITS portal (fruits.karnataka.gov.in) using their Farmer FID number or visit their local Milk Producers' Co-operative Society (MPCS).",
            "source": "Dept of Animal Husbandry, Karnataka",
            "read_time": "3 min read",
            "published_date": "21 Nov 2026",
            "key_takeaways": json.dumps([
                "₹5 per liter direct benefit transfer to dairy farmers supplying to KMF",
                "Linked to FRUITS FID number and Aadhaar bank account",
                "Total direct disbursement exceeds ₹460 Crores across 14 milk unions",
            ]),
            "voice_query_prompt": "ಕ್ಷೀರಧಾರೆ ಯೋಜನೆಯ ₹5 ಪ್ರೋತ್ಸಾಹಧನ ನನ್ನ ಬ್ಯಾಂಕ್ ಖಾತೆಗೆ ಜಮೆಯಾಗಿದೆಯೇ ಎಂದು ಹೇಗೆ ನೋಡಬೇಕು?",
        },
        # 6. Crop Insurance Schemes
        {
            "category_id": 6,
            "category_name": "Crop Insurance Schemes",
            "category_kannada": "ಬೆಳೆ ವಿಮೆ ಯೋಜನೆಗಳು (PMFBY)",
            "title": "PMFBY Rabi 2026-27 Enrollment Deadline Set for December 15 in Karnataka: Just 1.5% Premium",
            "title_kannada": "ಪ್ರಧಾನ ಮಂತ್ರಿ ಫಸಲ್ ಬಿಮಾ ಯೋಜನೆ: ಹಿಂಗಾರು ಬೆಳೆ ವಿಮೆ ನೋಂದಣಿಗೆ ಡಿಸೆಂಬರ್ 15 ಕೊನೆಯ ದಿನ",
            "summary": "Farmers cultivating Bengal gram, Jowar, Wheat, and Sunflower for Rabi season must enroll before December 15, 2026, paying just 1.5% premium (₹450/acre) for full risk insurance coverage.",
            "summary_kannada": "ಹಿಂಗಾರು ಹಂಗಾಮಿನ ಕಡಲೆ, ಜೋಳ, ಗೋಧಿ ಮತ್ತು ಸೂರ್ಯಕಾಂತಿ ಬೆಳೆಗಳಿಗೆ ಕೇವಲ 1.5% ಪ್ರೀಮಿಯಂ ದರದಲ್ಲಿ ವಿಮೆ ಲಭ್ಯ.",
            "content": "Both loanee and non-loanee farmers are eligible. Enrolment can be completed at BangaloreOne, GramaOne centers, or National Crop Insurance Portal (pmfby.gov.in) with RTC copy and bank passbook.",
            "source": "Samrakshane Portal & Ministry of Agriculture",
            "read_time": "3 min read",
            "published_date": "20 Nov 2026",
            "key_takeaways": json.dumps([
                "Rabi deadline: December 15, 2026 across all Karnataka districts",
                "Farmer premium: only 1.5% of sum insured (Govt pays the balance 14%)",
                "Enroll via GramaOne, CSC centers, or Samrakshane portal with RTC",
            ]),
            "voice_query_prompt": "ಫಸಲ್ ಬಿಮಾ ಯೋಜನೆಯಲ್ಲಿ ಹಿಂಗಾರು ಬೆಳೆ ವಿಮೆ ಮಾಡಿಸುವುದು ಹೇಗೆ?",
        },
        # 7. Budget-Friendly Pumpsets
        {
            "category_id": 7,
            "category_name": "Budget-Friendly Pumpsets",
            "category_kannada": "ಕಡಿಮೆ ವೆಚ್ಚದ ನೀರಾವರಿ ಪಂಪ್‌ಸೆಟ್‌ಗಳು",
            "title": "BEE 5-Star Submersible Pumpsets Reduce Power Consumption by 30% in Borewell Farms (Starting ₹18,500)",
            "title_kannada": "5-ಸ್ಟಾರ್ ಸಬ್‌ಮರ್ಸಿಬಲ್ ಪಂಪ್‌ಸೆಟ್‌ಗಳು: ₹18,500 ರಿಂದ ಪ್ರಾರಂಭ — 30% ರಷ್ಟು ವಿದ್ಯುತ್ ಉಳಿತಾಯ",
            "summary": "University of Agricultural Sciences (UAS) Dharwad testing reveals energy-efficient 5-star pumpsets maintain strong water discharge even during low voltage dips in rural feeders.",
            "summary_kannada": "ಕಡಿಮೆ ವೋಲ್ಟೇಜ್‌ನಲ್ಲೂ ಸಮರ್ಪಕ ನೀರು ಎತ್ತುವ ಸಾಮರ್ಥ್ಯ ಹೊಂದಿರುವ 5-ಸ್ಟಾರ್ ಪಂಪ್‌ಸೆಟ್‌ಗಳ ಪರೀಕ್ಷಾ ವರದಿ.",
            "content": "With prices starting at ₹18,500 for 5HP stainless steel impeller units, payback period is estimated at under 14 months due to lower motor burnout, fewer capacitor replacements, and reliable single-phase starter compatibility.",
            "source": "UAS Dharwad Farm Machinery Dept",
            "read_time": "2 min read",
            "published_date": "19 Nov 2026",
            "key_takeaways": json.dumps([
                "30% lower kilowatt-hour power draw during irrigation hours",
                "Stainless steel impellers resist sandy borewell silt erosion",
                "5HP units start at ₹18,500 with 2-year free service warranty",
            ]),
            "voice_query_prompt": "ಬೋರ್‌ವೆಲ್‌ಗೆ ಕಡಿಮೆ ವಿದ್ಯುತ್ ಬಳಸುವ 5-ಸ್ಟಾರ್ ಪಂಪ್‌ಸೆಟ್ ಯಾವುದು ಉತ್ತಮ?",
        },
        # 8. Quality Reviews of Agri Products (Seeds, Fertilizers, Equipment)
        {
            "category_id": 8,
            "category_name": "Quality Reviews of Agri Products (Seeds, Fertilizers, Equipment)",
            "category_kannada": "ಕೃಷಿ ಉತ್ಪನ್ನಗಳ ಗುಣಮಟ್ಟ ವಿಮರ್ಶೆ (ಬೀಜ/ಗೊಬ್ಬರ/ಉಪಕರಣ)",
            "title": "Field Test Report: CoFS-29 Multi-Cut Fodder Grass Yields 120 Tons/Acre/Year for Karnataka Dairy Farms",
            "title_kannada": "ಹೈನುಗಾರಿಕೆಗೆ CoFS-29 ಬಹುವಾರ್ಷಿಕ ಹಸಿರು ಮೇವು: ವರ್ಷಕ್ಕೆ 120 ಟನ್ ಇಳುವರಿ ಮತ್ತು ಹಾಲಿನ ಗುಣಮಟ್ಟ ವೃದ್ಧಿ",
            "summary": "Karnataka Milk Federation trials across 200 dairy farms validate CoFS-29 sorghum-sudan cross grass for high crude protein (11.5%) and exceptional digestibility in crossbred cows.",
            "summary_kannada": "ಹಸುಗಳಲ್ಲಿ ಹಾಲು ಮತ್ತು ಬೆಣ್ಣೆ ಅಂಶ ಹೆಚ್ಚಿಸಲು ಹೆಚ್ಚು ಪ್ರೋಟೀನ್ ಹೊಂದಿರುವ ಗುಣಮಟ್ಟದ ಹಸಿರು ಹುಲ್ಲು CoFS-29.",
            "content": "Requires just one sowing and yields 6 to 8 cuttings per year for 3 consecutive years. Drought-tolerant once established and significantly lowers commercial cattle feed expenditure by ₹35 per cow per day.",
            "source": "NDRI Southern Regional Station Bengaluru",
            "read_time": "3 min read",
            "published_date": "18 Nov 2026",
            "key_takeaways": json.dumps([
                "11.5% crude protein content boosts milk SNF from 8.3% to 8.7%",
                "6 to 8 cuttings per year with low water requirement",
                "Certified seeds available at Veterinary Hospitals & KVKs at ₹180/kg",
            ]),
            "voice_query_prompt": "ಹಸುಗಳಲ್ಲಿ ಹಾಲು ಮತ್ತು ಫ್ಯಾಟ್ ಹೆಚ್ಚಿಸಲು ಯಾವ ಹಸಿರು ಮೇವು ಬೆಳೆಸಬೇಕು?",
        },
        # 9. Solar Energy Utilization & Govt Subsidy Schemes
        {
            "category_id": 9,
            "category_name": "Solar Energy Utilization & Govt Subsidy Schemes",
            "category_kannada": "ಸೌರಶಕ್ತಿ ಕೃಷಿ ಮತ್ತು ಕುಸುಮ್ ಸಬ್ಸಿಡಿ ಯೋಜನೆ",
            "title": "PM-KUSUM Component-B: 80% Subsidy for Standalone Solar Agricultural Pumpsets (7.5HP for ₹48,000 Farmer Share)",
            "title_kannada": "ಕುಸುಮ್ ಯೋಜನೆ: ಸೋಲಾರ್ ಪಂಪ್‌ಸೆಟ್‌ಗಳಿಗೆ 80% ಸಬ್ಸಿಡಿ — ರೈತರಿಗೆ ಹಗಲು ವೇಳೆ ಉಚಿತ ನೀರಾವರಿ",
            "summary": "KREDL invites applications for 7.5HP solar pumpsets. Central Govt covers 30%, Karnataka Govt provides 50%, requiring only 20% (₹48,000) farmer beneficiary contribution.",
            "summary_kannada": "ರೈತರು ಕೇವಲ 20% (₹48,000) ಪಾಲು ಭರಿಸಿದರೆ ಸಾಕು, ಕೇಂದ್ರ ಮತ್ತು ರಾಜ್ಯ ಸರ್ಕಾರದಿಂದ 80% ಸಹಾಯಧನ.",
            "content": "Solves the chronic night-shift irrigation problem caused by 3-phase grid power schedules. Reliable daytime irrigation helps increase double-cropping acreage with zero recurring electricity bills.",
            "source": "KREDL (Karnataka Renewable Energy Development Ltd)",
            "read_time": "4 min read",
            "published_date": "23 Nov 2026",
            "key_takeaways": json.dumps([
                "80% composite subsidy (Centre 30% + Karnataka State 50%)",
                "Farmer contribution: only ₹48,000 for complete 7.5HP solar installation",
                "Daytime irrigation from 9:00 AM to 4:30 PM with automatic pressure controller",
            ]),
            "voice_query_prompt": "ಕುಸುಮ್ ಸೋಲಾರ್ ಪಂಪ್ ಯೋಜನೆಗೆ ಅರ್ಜಿ ಸಲ್ಲಿಸುವುದು ಹೇಗೆ ಮತ್ತು ದಾಖಲೆಗಳು ಏನು ಬೇಕು?",
        },
    ]

    for art in articles:
        db.add(models.NewsArticle(**art))
    db.commit()


def seed_dairy_module(db):
    # Wipe and reseed dairy tables to ensure latest exact rate slabs and breeds
    db.query(models.DairyProcurementRate).delete()
    db.query(models.LivestockBreed).delete()
    db.query(models.FeedPlan).delete()
    db.query(models.SireGuide).delete()
    db.query(models.LivestockDisease).delete()

    dairy_rates = [
        # KMF Nandini
        {
            "dairy_name": "KMF Nandini (Karnataka Milk Federation)",
            "brand_logo": "nandini",
            "milk_type": "Cow",
            "slab_name": "Standard Cow Slab (3.5% Fat / 8.5% SNF)",
            "base_fat_pct": 3.5,
            "base_snf_pct": 8.5,
            "rate_per_litre": 42.00,
            "fat_rate_factor": 4.60,
            "snf_rate_factor": 3.40,
            "govt_incentive": 5.00, # Ksheera Dhare scheme -> 42 + 5 = 47
            "notes": "Base rate ₹42.00/L + Karnataka Govt ₹5.00/L Ksheera Dhare subsidy = ₹47.00/L effective payout. Direct DBT to farmer FID.",
        },
        {
            "dairy_name": "KMF Nandini (Karnataka Milk Federation)",
            "brand_logo": "nandini",
            "milk_type": "Cow",
            "slab_name": "High-Fat Cow Slab (4.5% Fat / 8.8% SNF)",
            "base_fat_pct": 4.5,
            "base_snf_pct": 8.8,
            "rate_per_litre": 46.50,
            "fat_rate_factor": 4.60,
            "snf_rate_factor": 3.40,
            "govt_incentive": 5.00, # 46.50 + 5 = 51.50
            "notes": "Premium slab for high-fat Jersey, Gir, and indigenous cow milk (₹46.50 base + ₹5.00 Ksheera Dhare = ₹51.50/L).",
        },
        {
            "dairy_name": "KMF Nandini (Karnataka Milk Federation)",
            "brand_logo": "nandini",
            "milk_type": "Buffalo",
            "slab_name": "Standard Buffalo Slab (6.0% Fat / 9.0% SNF)",
            "base_fat_pct": 6.0,
            "base_snf_pct": 9.0,
            "rate_per_litre": 50.00,
            "fat_rate_factor": 5.20,
            "snf_rate_factor": 3.80,
            "govt_incentive": 5.00, # 50 + 5 = 55
            "notes": "Base rate ₹50.00/L + ₹5.00 Ksheera Dhare = ₹55.00/L. Paid across all district milk unions.",
        },
        {
            "dairy_name": "KMF Nandini (Karnataka Milk Federation)",
            "brand_logo": "nandini",
            "milk_type": "Buffalo",
            "slab_name": "High-Fat Murrah Slab (7.5% Fat / 9.2% SNF)",
            "base_fat_pct": 7.5,
            "base_snf_pct": 9.2,
            "rate_per_litre": 57.50,
            "fat_rate_factor": 5.20,
            "snf_rate_factor": 3.80,
            "govt_incentive": 5.00, # 57.50 + 5 = 62.50
            "notes": "Top incentive slab for Murrah & Jaffarabadi rich milk reaching up to ₹62.50/L net realization.",
        },

        # Amul
        {
            "dairy_name": "Amul (GCMMF)",
            "brand_logo": "amul",
            "milk_type": "Cow",
            "slab_name": "Standard Cow Slab (3.5% Fat / 8.5% SNF)",
            "base_fat_pct": 3.5,
            "base_snf_pct": 8.5,
            "rate_per_litre": 40.50,
            "fat_rate_factor": 4.80,
            "snf_rate_factor": 3.20,
            "govt_incentive": 0.0,
            "notes": "Direct private cooperative procurement centers in Belagavi, Mandya, and Kolar districts.",
        },
        {
            "dairy_name": "Amul (GCMMF)",
            "brand_logo": "amul",
            "milk_type": "Buffalo",
            "slab_name": "Standard Buffalo Slab (6.0% Fat / 9.0% SNF)",
            "base_fat_pct": 6.0,
            "base_snf_pct": 9.0,
            "rate_per_litre": 52.00,
            "fat_rate_factor": 5.00,
            "snf_rate_factor": 3.50,
            "govt_incentive": 0.0,
            "notes": "Competitive pricing in border taluks with 10-day computerized payments.",
        },

        # Dodla Dairy
        {
            "dairy_name": "Dodla Dairy",
            "brand_logo": "dodla",
            "milk_type": "Cow",
            "slab_name": "Standard Cow Slab (3.5% Fat / 8.5% SNF)",
            "base_fat_pct": 3.5,
            "base_snf_pct": 8.5,
            "rate_per_litre": 39.50,
            "fat_rate_factor": 4.50,
            "snf_rate_factor": 3.10,
            "govt_incentive": 0.0,
            "notes": "Active procurement in Chikkaballapur, Kolar, and Tumakuru border blocks with weekly settlements.",
        },
        {
            "dairy_name": "Dodla Dairy",
            "brand_logo": "dodla",
            "milk_type": "Buffalo",
            "slab_name": "Standard Buffalo Slab (6.0% Fat / 9.0% SNF)",
            "base_fat_pct": 6.0,
            "base_snf_pct": 9.0,
            "rate_per_litre": 51.00,
            "fat_rate_factor": 4.80,
            "snf_rate_factor": 3.30,
            "govt_incentive": 0.0,
            "notes": "Weekly bank settlements with automated fat testing printouts.",
        },

        # Heritage Foods
        {
            "dairy_name": "Heritage Foods",
            "brand_logo": "heritage",
            "milk_type": "Cow",
            "slab_name": "Standard Cow Slab (3.5% Fat / 8.5% SNF)",
            "base_fat_pct": 3.5,
            "base_snf_pct": 8.5,
            "rate_per_litre": 40.00,
            "fat_rate_factor": 4.60,
            "snf_rate_factor": 3.30,
            "govt_incentive": 0.0,
            "notes": "Fast digital payment via Chilling Centers in Eastern Karnataka.",
        },
        {
            "dairy_name": "Heritage Foods",
            "brand_logo": "heritage",
            "milk_type": "Buffalo",
            "slab_name": "Standard Buffalo Slab (6.0% Fat / 9.0% SNF)",
            "base_fat_pct": 6.0,
            "base_snf_pct": 9.0,
            "rate_per_litre": 51.50,
            "fat_rate_factor": 4.90,
            "snf_rate_factor": 3.40,
            "govt_incentive": 0.0,
            "notes": "Quality bonuses for low somatic cell count and high hygienic milk collection.",
        },

        # Tirumala Dairy
        {
            "dairy_name": "Tirumala Dairy (Lactalis)",
            "brand_logo": "tirumala",
            "milk_type": "Cow",
            "slab_name": "Standard Cow Slab (3.5% Fat / 8.5% SNF)",
            "base_fat_pct": 3.5,
            "base_snf_pct": 8.5,
            "rate_per_litre": 39.00,
            "fat_rate_factor": 4.40,
            "snf_rate_factor": 3.10,
            "govt_incentive": 0.0,
            "notes": "Active collection centers across Southern Karnataka border blocks.",
        },
        {
            "dairy_name": "Tirumala Dairy (Lactalis)",
            "brand_logo": "tirumala",
            "milk_type": "Buffalo",
            "slab_name": "Standard Buffalo Slab (6.0% Fat / 9.0% SNF)",
            "base_fat_pct": 6.0,
            "base_snf_pct": 9.0,
            "rate_per_litre": 50.50,
            "fat_rate_factor": 4.80,
            "snf_rate_factor": 3.20,
            "govt_incentive": 0.0,
            "notes": "French dairy group Lactalis quality standards with bi-monthly payouts.",
        },
    ]
    for r in dairy_rates:
        db.add(models.DairyProcurementRate(**r))

    # Breeds (including Malnad Gidda)
    breeds = [
        {
            "breed_name": "Holstein Friesian (HF) Crossbred",
            "breed_kannada": "ಎಚ್‌ಎಫ್ ಮಿಶ್ರತಳಿ ಹಸು (HF Cross)",
            "animal_type": "Cow",
            "origin": "European Crossbred (HF × Indigenous)",
            "avg_yield_litres": 18.0,
            "peak_yield_litres": 28.0,
            "fat_pct": 3.6,
            "climate_zone": "Southern Transition Zone / Malnad / Cool Dry Zones (12°C–32°C)",
            "min_temp_c": 12.0,
            "max_temp_c": 32.0,
            "heat_tolerance": "Moderate",
            "drought_resistance": "Low",
            "disease_resistance": "Moderate (requires tick management & clean dry bedding)",
            "feeding_requirement": "High green fodder & concentrate (35kg green + 5–7kg cattle feed)",
            "description": "Highest milk producing cow in Karnataka. Excellent for commercial dairy in Bengaluru, Hassan, Shivamogga, and Mysuru. Requires cool ventilated shed during summer.",
        },
        {
            "breed_name": "Jersey Crossbred",
            "breed_kannada": "ಜರ್ಸಿ ಮಿಶ್ರತಳಿ ಹಸು (Jersey Cross)",
            "animal_type": "Cow",
            "origin": "Jersey × Indian Zebu",
            "avg_yield_litres": 14.0,
            "peak_yield_litres": 22.0,
            "fat_pct": 4.5,
            "climate_zone": "All Karnataka Agro-Climatic Zones (Coastal, Dry, Malnad)",
            "min_temp_c": 14.0,
            "max_temp_c": 36.0,
            "heat_tolerance": "High",
            "drought_resistance": "Moderate",
            "disease_resistance": "High (resilient against tick fever)",
            "feeding_requirement": "Moderate feed requirement with high feed-to-milk conversion ratio",
            "description": "Ideal medium-sized cow with high milk fat (4.2%–4.8%) that fetches superior cooperative rates. Hardier than HF with lower veterinary maintenance costs.",
        },
        {
            "breed_name": "Gir Cow",
            "breed_kannada": "ಗೀರ್ ಹಸು (Gir - ಶುದ್ಧ ದೇಸಿ ಗೋವಂಶ)",
            "animal_type": "Cow",
            "origin": "Gujarat / Indigenous Desi Zebu",
            "avg_yield_litres": 12.0,
            "peak_yield_litres": 18.0,
            "fat_pct": 4.8,
            "climate_zone": "Dry & Semi-arid Zones (Central & North Karnataka)",
            "min_temp_c": 15.0,
            "max_temp_c": 42.0,
            "heat_tolerance": "Very High",
            "drought_resistance": "Very High",
            "disease_resistance": "Exceptional (natural immunity to tick-borne theileriosis)",
            "feeding_requirement": "Thrives on local dry roughage, agricultural by-products, and grazing",
            "description": "Renowned A2 milk indigenous breed with prominent hump and long curved horns. Exceptional heat tolerance and disease resistance. Premium pricing for A2 milk and ghee in urban markets.",
        },
        {
            "breed_name": "Hallikar",
            "breed_kannada": "ಹಳ್ಳಿಕಾರ್ ಹಸು (ಕರ್ನಾಟಕದ ಹೆಮ್ಮೆಯ ತಳಿ)",
            "animal_type": "Cow",
            "origin": "Native Southern Karnataka (Hassan, Tumakuru, Mandya)",
            "avg_yield_litres": 6.5,
            "peak_yield_litres": 10.0,
            "fat_pct": 5.2,
            "climate_zone": "All Karnataka Agro-climatic Zones (Semi-arid to Hilly)",
            "min_temp_c": 10.0,
            "max_temp_c": 44.0,
            "heat_tolerance": "Outstanding",
            "drought_resistance": "Outstanding",
            "disease_resistance": "Immune to most local tropical pathogens",
            "feeding_requirement": "Minimal input; thrives on dry ragi straw and wild grazing",
            "description": "Hardy native draught breed of Karnataka with high milk fat (>5%). Perfect for zero-budget natural farming (ZBNF), Jeevamrutha preparation, and rugged dryland farming.",
        },
        {
            "breed_name": "Malnad Gidda",
            "breed_kannada": "ಮಲೆನಾಡು ಗಿಡ್ಡ (ಪಶ್ಚಿಮ ಘಟ್ಟಗಳ ಕುಬ್ಜ ತಳಿ)",
            "animal_type": "Cow",
            "origin": "Western Ghats / Malnad of Karnataka (Shivamogga, Uttara Kannada, Udupi, Kodagu)",
            "avg_yield_litres": 4.5,
            "peak_yield_litres": 7.0,
            "fat_pct": 5.5,
            "climate_zone": "High-rainfall Malnad & Coastal Belt (humid, hilly, heavy rain)",
            "min_temp_c": 12.0,
            "max_temp_c": 38.0,
            "heat_tolerance": "High",
            "drought_resistance": "High",
            "disease_resistance": "Extraordinary (immune to foot rot, leech infestations, tick diseases)",
            "feeding_requirement": "Ultra-low input; grazes forest shrubs, bamboo leaves, and wild grass",
            "description": "Prized dwarf indigenous cattle of the Western Ghats. Highly adapted to torrential rains and steep slopes. Milk is rich in A2 beta-casein with high medicinal value and fat percentage reaching 5.5%–6.0%.",
        },
        {
            "breed_name": "Murrah Buffalo",
            "breed_kannada": "ಮುರ್ರಾ ಎಮ್ಮೆ (ಕಪ್ಪು ಚಿನ್ನ - Murrah Buffalo)",
            "animal_type": "Buffalo",
            "origin": "Haryana / North India (Adapted across Karnataka)",
            "avg_yield_litres": 14.0,
            "peak_yield_litres": 22.0,
            "fat_pct": 7.2,
            "climate_zone": "Canal command areas / irrigated belts across Karnataka",
            "min_temp_c": 15.0,
            "max_temp_c": 38.0,
            "heat_tolerance": "Moderate (requires daily water wallowing / spray wash)",
            "drought_resistance": "Moderate",
            "disease_resistance": "High (naturally resistant to clinical mastitis)",
            "feeding_requirement": "High roughage consumer (40kg green/dry + 4kg concentrate)",
            "description": "The premier dairy buffalo breed ('Black Gold'). Milk contains 7% to 8% fat, fetching the highest price per liter at dairies (₹55–₹62/L). Jet-black body with tightly curled horns.",
        },
        {
            "breed_name": "Jaffarabadi Buffalo",
            "breed_kannada": "ಜಾಫರಾಬಾದಿ ಎಮ್ಮೆ (ಭಾರಿ ತೂಕದ ಅಧಿಕ ಕೊಬ್ಬಿನ ತಳಿ)",
            "animal_type": "Buffalo",
            "origin": "Saurashtra / West Coast River Belts",
            "avg_yield_litres": 15.0,
            "peak_yield_litres": 24.0,
            "fat_pct": 7.8,
            "climate_zone": "Coastal and Northern River Basins (Krishna, Tungabhadra)",
            "min_temp_c": 16.0,
            "max_temp_c": 40.0,
            "heat_tolerance": "High",
            "drought_resistance": "High",
            "disease_resistance": "High",
            "feeding_requirement": "Heavy roughage and dry biomass consumer",
            "description": "Heavy-bodied buffalo with drooped horns. Yields rich, viscous milk (>7.8% fat) popular for khoa, peda, and ghee production in Belagavi, Dharwad, and Bagalkote.",
        },
    ]
    for b in breeds:
        db.add(models.LivestockBreed(**b))

    # Feed Plans: (a) Unfertilized/Dry and (b) High-Yield Lactating
    feed_plans = [
        # (a) Unfertilized / Dry Cows & Buffaloes
        {
            "animal_type": "Cow",
            "stage": "Dry / Unfertilized",
            "plan_title": "Unfertilized / Dry Cow Ration (Body Condition & Fertility Diet)",
            "plan_title_kannada": "ಬತ್ತಿದ / ಗರ್ಭಧರಿಸದ ಹಸುಗಳ ಪೋಷಕಾಂಶ ಆಹಾರ ಯೋಜನೆ",
            "body_weight_kg": 400,
            "target_yield_litres": 0.0,
            "green_fodder_kg": 15.0,
            "dry_fodder_kg": 6.0,
            "concentrate_kg": 1.5,
            "mineral_mixture_g": 50,
            "bypass_fat_g": 0,
            "salt_g": 30,
            "water_litres": 45,
            "schedule_tips": (
                "1. Focus on body condition score (BCS 3.0 to 3.5). Avoid over-feeding grain concentrate to prevent fatty liver.\n"
                "2. Provide 50g chelated mineral mixture daily to stimulate timely ovarian follicle development.\n"
                "3. Ensure dry fodder (ragi/paddy straw) is treated with 2% urea-molasses solution for higher digestibility."
            ),
        },
        {
            "animal_type": "Buffalo",
            "stage": "Dry / Unfertilized",
            "plan_title": "Unfertilized / Dry Buffalo Ration (Conception & Ruminal Conditioning)",
            "plan_title_kannada": "ಬತ್ತಿದ / ಗರ್ಭಧರಿಸದ ಎಮ್ಮೆಗಳ ಪೋಷಕಾಂಶ ಆಹಾರ ಯೋಜನೆ",
            "body_weight_kg": 500,
            "target_yield_litres": 0.0,
            "green_fodder_kg": 20.0,
            "dry_fodder_kg": 8.0,
            "concentrate_kg": 2.0,
            "mineral_mixture_g": 60,
            "bypass_fat_g": 0,
            "salt_g": 35,
            "water_litres": 60,
            "schedule_tips": (
                "1. Buffaloes efficiently digest fibrous dry roughage. Provide green fodder (Maize/Sorghum) mixed with chopped straw.\n"
                "2. Feed 60g mineral mixture with Vitamin A & E to prevent silent heat and irregular estrus cycles.\n"
                "3. Offer clean water twice daily; wallowing or hosing down in afternoon stimulates endocrine fertility."
            ),
        },

        # (b) High-Yield Lactating Cows & Buffaloes
        {
            "animal_type": "Cow",
            "stage": "Lactating High-Yield",
            "plan_title": "High-Yield Lactating Cow Ration (18–25+ L/day - Peak Milk & Fat/SNF)",
            "plan_title_kannada": "ಅಧಿಕ ಹಾಲು ನೀಡುವ ಹಸುಗಳ ಪೋಷಕಾಂಶ ಯೋಜನೆ (18-25+ ಲೀಟರ್)",
            "body_weight_kg": 480,
            "target_yield_litres": 22.0,
            "green_fodder_kg": 35.0,
            "dry_fodder_kg": 6.0,
            "concentrate_kg": 8.0,
            "mineral_mixture_g": 100,
            "bypass_fat_g": 100,
            "salt_g": 50,
            "water_litres": 110,
            "schedule_tips": (
                "1. Add 100g rumen-protected bypass fat (Prilled fat) to prevent negative energy balance and body weight loss.\n"
                "2. Include 30g sodium bicarbonate (baking soda) in morning feed to prevent subacute rumen acidosis (SARA).\n"
                "3. Split concentrate: 4kg during morning milking, 4kg during evening milking. Always feed roughage first."
            ),
        },
        {
            "animal_type": "Buffalo",
            "stage": "Lactating High-Yield",
            "plan_title": "High-Yield Lactating Buffalo Ration (12–18 L/day, 7.5%–8% Fat Optimization)",
            "plan_title_kannada": "ಅಧಿಕ ಹಾಲು ನೀಡುವ ಎಮ್ಮೆಗಳ ಪೋಷಕಾಂಶ ಯೋಜನೆ (12-18 ಲೀಟರ್, 7.5% ಫ್ಯಾಟ್)",
            "body_weight_kg": 550,
            "target_yield_litres": 14.0,
            "green_fodder_kg": 35.0,
            "dry_fodder_kg": 7.0,
            "concentrate_kg": 6.5,
            "mineral_mixture_g": 100,
            "bypass_fat_g": 80,
            "salt_g": 50,
            "water_litres": 100,
            "schedule_tips": (
                "1. To sustain >7.5% milk fat, feed at least 6–7kg dry roughage before concentrate to maintain rumen acetic acid.\n"
                "2. Cottonseed cake (1.5kg) or roasted soybean provides superior bypass protein for sustained peak lactation.\n"
                "3. Ensure continuous access to fresh drinking water; every liter of milk requires 4–5 liters of water intake."
            ),
        },
    ]
    for fp in feed_plans:
        db.add(models.FeedPlan(**fp))

    # Sire Guides
    sires = [
        {
            "dam_breed": "Holstein Friesian (HF) Crossbred Cow",
            "dam_breed_kannada": "ಎಚ್‌ಎಫ್ ಮಿಶ್ರತಳಿ ಹಸು",
            "recommended_sire": "Pedigree Proven HF Sire (50%–75% Exotic Bloodline)",
            "recommended_sire_kannada": "ಪ್ರೂವನ್ ಎಚ್‌ಎಫ್ ಹೋರಿ ವೀರ್ಯ (50%-75% ಮಟ್ಟ)",
            "purpose": "Sustain high peak milk yield (20–25L) while preventing exotic blood from exceeding 75% in warm Karnataka belts",
            "expected_gain": "+3 to 5 Litres/day yield increase over dam with strong udder attachment",
            "inbreeding_caution": "Never use semen sharing the same sire code; verify AI card pedigree registration",
            "veterinary_tip": "In dry zones (Bellary, Raichur), consider alternating with high-index Jersey semen for superior heat tolerance.",
        },
        {
            "dam_breed": "Jersey Crossbred Cow",
            "dam_breed_kannada": "ಜರ್ಸಿ ಮಿಶ್ರತಳಿ ಹಸು",
            "recommended_sire": "High-Index Progeny Tested Jersey Sire",
            "recommended_sire_kannada": "ಉತ್ತಮ ಗುಣಮಟ್ಟದ ಜರ್ಸಿ ಹೋರಿ ವೀರ್ಯ",
            "purpose": "Consolidate high fat percentage (4.6%–5.0%) and preserve compact body size with easy calving",
            "expected_gain": "+15% to 20% milk fat solids and extended productive herd longevity",
            "inbreeding_caution": "Avoid village scrubs; use semen only from KMF/BAIF certified semen stations",
            "veterinary_tip": "Jersey crosses exhibit the shortest inter-calving interval (12–13 months) among crossbreds.",
        },
        {
            "dam_breed": "Gir Cow",
            "dam_breed_kannada": "ಗೀರ್ ಹಸು (ದೇಸಿ)",
            "recommended_sire": "Purebred Pedigree Gir Bull Semen (NDDB / Gujarat Certified)",
            "recommended_sire_kannada": "ಶುದ್ಧ ಗೀರ್ ತಳಿಯ ಹೋರಿ ವೀರ್ಯ",
            "purpose": "Purebred conservation of indigenous A2 dairy traits with high disease and tick resistance",
            "expected_gain": "Preserves pure Gir genetic traits; offspring achieves 12–16 Litres/day A2 milk",
            "inbreeding_caution": "Do not cross with exotic HF or Jersey to preserve purebred A2 certification value",
            "veterinary_tip": "Avail sorted female sexed Gir semen to guarantee female heifer calves with 90% certainty.",
        },
        {
            "dam_breed": "Hallikar Cow",
            "dam_breed_kannada": "ಹಳ್ಳಿಕಾರ್ ಹಸು",
            "recommended_sire": "Pure Hallikar Bull Semen (or Gir Semen for Dual-Purpose Dairy)",
            "recommended_sire_kannada": "ಹಳ್ಳಿಕಾರ್ ಅಥವಾ ಗೀರ್ ಹೋರಿ ವೀರ್ಯ",
            "purpose": "Retain native draught agility; crossing with Gir bull creates a dual-purpose high-yielding A2 milker",
            "expected_gain": "Native hardiness preserved; +4 Litres/day milk increase if crossed with Gir",
            "inbreeding_caution": "Never inseminate Hallikar heifers with large exotic HF semen due to fatal calving dystocia risk",
            "veterinary_tip": "Hallikar heifers have compact pelvic morphology; only small-calf sires should be selected.",
        },
        {
            "dam_breed": "Malnad Gidda Cow",
            "dam_breed_kannada": "ಮಲೆನಾಡು ಗಿಡ್ಡ ಹಸು",
            "recommended_sire": "Selected Superior Malnad Gidda Bull Semen (or Vechur / Gir Semen)",
            "recommended_sire_kannada": "ಉತ್ತಮ ಮಲೆನಾಡು ಗಿಡ್ಡ ಅಥವಾ ಗೀರ್ ವೀರ್ಯ",
            "purpose": "Preserve extreme dwarf hardiness, forest foraging ability, and rich 5.5% fat medicinal A2 milk",
            "expected_gain": "Maintains 100% natural tick resistance with milk yield boosting to 6–7 Litres/day",
            "inbreeding_caution": "Strictly avoid standard large breeds (HF/Jersey) — causes fatal dystocia in dwarf cows",
            "veterinary_tip": "Malnad Gidda calves are born light (10–12kg) with zero assisted deliveries required.",
        },
        {
            "dam_breed": "Indigenous Non-Descript / Local Cow",
            "dam_breed_kannada": "ನಾಟಿ / ಸ್ಥಳೀಯ ಮಿಶ್ರ ಹಸು",
            "recommended_sire": "Progeny-Tested Jersey or Gir Semen",
            "recommended_sire_kannada": "ಜರ್ಸಿ ಅಥವಾ ಗೀರ್ ಹೋರಿ ವೀರ್ಯ",
            "purpose": "Grading up local non-descript cattle to produce sturdy F1 cows with 10–12 Litres daily yield",
            "expected_gain": "+80% to 120% milk yield improvement in first generation daughter",
            "inbreeding_caution": "Castrate local non-descript bulls in the village to prevent regressive backcrossing",
            "veterinary_tip": "Inseminate 10–12 hours after observing standing heat (morning-evening rule).",
        },
        {
            "dam_breed": "Murrah Buffalo",
            "dam_breed_kannada": "ಮುರ್ರಾ ಎಮ್ಮೆ",
            "recommended_sire": "Progeny-Tested Murrah Buffalo Sire Semen (NDDB / CIRB Certified)",
            "recommended_sire_kannada": "ಪ್ರೂವನ್ ಮುರ್ರಾ ಹೋರಿ ವೀರ್ಯ",
            "purpose": "Consolidate elite milk yield (15–20L) and sustain high fat percentage (>7.5%)",
            "expected_gain": "+3 to 4 Litres/day yield increase and shorter service period",
            "inbreeding_caution": "Verify sire dam yield certificate (dam yield >3,500kg per lactation)",
            "veterinary_tip": "Buffaloes exhibit silent heat; check for transparent mucus discharge and tail raising at night.",
        },
        {
            "dam_breed": "Jaffarabadi Buffalo",
            "dam_breed_kannada": "ಜಾಫರಾಬಾದಿ ಎಮ್ಮೆ",
            "recommended_sire": "High-Index Jaffarabadi or Elite Murrah Semen",
            "recommended_sire_kannada": "ಜಾಫರಾಬಾದಿ ಅಥವಾ ಮುರ್ರಾ ವೀರ್ಯ",
            "purpose": "Maintain high body mass and ultra-rich 8% butterfat production",
            "expected_gain": "Enhanced milk solids for high-yield dairy processing",
            "inbreeding_caution": "Ensure proper mating pen spacing to avoid horn injuries",
            "veterinary_tip": "Perform AI during cooler hours (10:00 PM to 6:00 AM) for higher conception rate.",
        },
        {
            "dam_breed": "Local / Non-Descript Buffalo",
            "dam_breed_kannada": "ಸ್ಥಳೀಯ ನಾಟಿ ಎಮ್ಮೆ",
            "recommended_sire": "Pedigree Proven Murrah Buffalo Semen",
            "recommended_sire_kannada": "ಶುದ್ಧ ಮುರ್ರಾ ಹೋರಿ ವೀರ್ಯ",
            "purpose": "Grade up low-yielding local buffaloes into high-producing Murrah-type stock",
            "expected_gain": "+100% milk yield increase (from 4L to 9–12L per day)",
            "inbreeding_caution": "Avoid uncertified village bulls with low reproductive vigour",
            "veterinary_tip": "Deworm dam with Albendazole/Fenbendazole prior to breeding.",
        },
    ]
    for s in sires:
        db.add(models.SireGuide(**s))

    # Livestock Diseases & Behavior Symptoms
    diseases = [
        {
            "symptom_key": "sudden_milk_drop",
            "symptom_display": "Sudden Drop in Milk Yield (20%–50% decrease)",
            "symptom_kannada": "ಹಾಲು ಉತ್ಪಾದನೆಯಲ್ಲಿ ದಿಢೀರ್ ಕುಸಿತ (20%-50% ಇಳಿಕೆ)",
            "suspected_condition": "Subclinical Mastitis, Acute Rumen Acidosis, or Heat Stress",
            "suspected_kannada": "ಕೆಚ್ಚಲು ಬಾವು (ಮಾಸ್ಟಿಟಿಸ್), ಅಜೀರ್ಣ ಅಥವಾ ಉಷ್ಣತೆಯ ಒತ್ತಡ",
            "urgency_level": "Medium",
            "immediate_first_aid": (
                "1. Strip-test milk from each quarter onto a clean plate; check for flakes, clots, or watery fluid.\n"
                "2. Take rectal temperature using a clinical thermometer (Normal: 101.5°F / 38.6°C).\n"
                "3. If temperature is normal but rumen is sluggish, administer 100g yeast bolus and 50g digestive tonic.\n"
                "4. Check for feed change or mouldy straw; provide fresh green fodder and electrolytes in water."
            ),
            "avoid_doing": "Do not inject random antibiotics without checking for mastitis as it contaminates the milk supply and creates antibiotic resistance.",
            "recommended_query": "ಹಸುವಿನಲ್ಲಿ ಹಾಲಿನ ಇಳುವರಿ ಇದ್ದಕ್ಕಿದ್ದಂತೆ ಅರ್ಧದಷ್ಟು ಕಡಿಮೆಯಾಗಿದೆ, ಏನು ಮಾಡಬೇಕು?",
        },
        {
            "symptom_key": "high_fever",
            "symptom_display": "High Fever & Shivering (>103.5°F)",
            "symptom_kannada": "ತೀವ್ರ ಜ್ವರ ಮತ್ತು ನಡುಕ (103.5°F ಗಿಂತ ಹೆಚ್ಚು)",
            "suspected_condition": "Tick Fever (Theileriosis / Babesiosis) or Hemorrhagic Septicemia (HS)",
            "suspected_kannada": "ಉಣ್ಣಿ ಜ್ವರ (ಥೈಲೇರಿಯಾಸಿಸ್/ಬಬೇಸಿಯಾಸಿಸ್) ಅಥವಾ ಗಂಟಲುಬೇನೆ (HS)",
            "urgency_level": "Emergency",
            "immediate_first_aid": (
                "1. Sponge head, neck, and dorsal spine with cold water continuously to prevent heat seizure.\n"
                "2. Inspect urine color: if coffee/red colored, suspected Babesiosis; urgent veterinary antiparasitic injection (Diminazene) needed within 6 hours!\n"
                "3. Administer Meloxicam / Paracetamol veterinary bolus (2 to 3 boluses for adult cattle) for immediate pain and fever relief.\n"
                "4. Immediately dial the Karnataka Pashu Sanjeevini 24/7 Mobile Vet toll-free ambulance (1962)."
            ),
            "avoid_doing": "Do not delay veterinary arrival. Blood protozoan diseases can destroy red blood cells and turn fatal within 24–36 hours.",
            "recommended_query": "ಹಸುವಿಗೆ 104 ಡಿಗ್ರಿ ತೀವ್ರ ಜ್ವರವಿದೆ, ಕಾಫಿ ಬಣ್ಣದ ಮೂತ್ರ ಹೋಗುತ್ತಿದೆ, ತುರ್ತು ಚಿಕಿತ್ಸೆ ಏನು?",
        },
        {
            "symptom_key": "severe_bloating",
            "symptom_display": "Severe Bloating / Swollen Left Flank (Tympanites)",
            "symptom_kannada": "ಹೊಟ್ಟೆ ಉಬ್ಬರ / ಎಡಭಾಗದ ಹೊಟ್ಟೆ ಊದಿಕೊಳ್ಳುವುದು (ಟಿಂಪಾನೈಟಿಸ್)",
            "suspected_condition": "Acute Frothy Bloat from Excess Lush Legumes or Esophageal Choke",
            "suspected_kannada": "ಹೊಟ್ಟೆ ಉಬ್ಬರ (ಟಿಂಪಾನೈಟಿಸ್) - ಉಸಿರುಗಟ್ಟುವ ತುರ್ತು ಸ್ಥಿತಿ",
            "urgency_level": "Emergency",
            "immediate_first_aid": (
                "1. Keep the animal standing with front hooves elevated on a 6-inch mound or ramp to relieve lung compression.\n"
                "2. Secure a 1-inch wooden gag/bit across the mouth with a rope behind horns to stimulate continuous chewing and belching.\n"
                "3. Drench with 200ml sweet edible oil (groundnut, gingelly, or linseed oil) mixed with 20ml turpentine oil to break foam.\n"
                "4. If the animal is grunting and gasping with tongue out, summon a veterinarian for immediate trochar cannula puncture."
            ),
            "avoid_doing": "Do not allow the animal to lie down, as rumen pressure against the diaphragm causes fatal suffocation within minutes.",
            "recommended_query": "ಹಸುವಿನ ಎಡ ಹೊಟ್ಟೆ ಡ್ರಮ್ ತರಹ ಊದಿಕೊಂಡಿದೆ ಮತ್ತು ಉಸಿರಾಟಕ್ಕೆ ಕಷ್ಟಪಡುತ್ತಿದೆ, ತುರ್ತು ಮನೆಮದ್ದು ಏನು?",
        },
        {
            "symptom_key": "loss_of_appetite",
            "symptom_display": "Loss of Appetite / Refusal to Eat Fodder & No Rumination",
            "symptom_kannada": "ಮೇವು ತಿನ್ನದಿರುವುದು / ಹಸಿವು ಕಡಿಮೆಯಾಗುವುದು ಮತ್ತು ಮೆಲಕು ಹಾಕದಿರುವುದು",
            "suspected_condition": "Rumen Acidosis, Ketosis, or Simple Indigestion",
            "suspected_kannada": "ರುಮೆನ್ ಆಸಿಡೋಸಿಸ್, ಕೀಟೋಸಿಸ್ ಅಥವಾ ಹೊಟ್ಟೆ ಕಟ್ಟುವಿಕೆ",
            "urgency_level": "Medium",
            "immediate_first_aid": (
                "1. Stop all cereal grains, rice gruel, and commercial pellet concentrate for 24 hours.\n"
                "2. Drench with 100g baking soda (Sodium Bicarbonate) dissolved in 1 liter lukewarm water to neutralize lactic acid.\n"
                "3. Prepare herbal digestive paste: 50g ginger + 50g garlic + 20g black pepper + 50g jaggery and administer orally.\n"
                "4. Offer soft wilted green fodder in small handfuls along with clean water."
            ),
            "avoid_doing": "Do not force-feed grain flours or sugary gruel which will aggravate ruminal fermentation acidosis.",
            "recommended_query": "ಹಸು ಎರಡು ದಿನದಿಂದ ಮೇವು ತಿನ್ನುತ್ತಿಲ್ಲ ಮತ್ತು ಮೆಲಕು ಹಾಕುತ್ತಿಲ್ಲ, ಜೀರ್ಣಶಕ್ತಿ ಹೆಚ್ಚಿಸಲು ಏನು ಮಾಡಬೇಕು?",
        },
        {
            "symptom_key": "mastitis_signs",
            "symptom_display": "Mastitis Signs / Hot, Swollen Udder with Watery or Clotted Milk",
            "symptom_kannada": "ಕೆಚ್ಚಲು ಬಾವು - ಕೆಚ್ಚಲು ಬಿಸಿ ಮತ್ತು ಹಾಲಿನಲ್ಲಿ ರಕ್ತ ಅಥವಾ ಮೊಸರಿನಂತಹ ಗಂಟುಗಳು",
            "suspected_condition": "Acute Clinical Mastitis (Bacterial Streptococcus / E. Coli Infection)",
            "suspected_kannada": "ಕೆಚ್ಚಲು ಬಾವು ರೋಗ (ಕ್ಲಿನಿಕಲ್ ಮಾಸ್ಟಿಟಿಸ್)",
            "urgency_level": "High",
            "immediate_first_aid": (
                "1. Strip out the infected quarter completely into a separate bowl every 2 hours and bury/discard the milk safely.\n"
                "2. Apply cold ice packs or aloe vera + turmeric paste over the swollen quarter to reduce inflammation.\n"
                "3. Always milk the healthy three quarters first, and milk the affected quarter last to prevent pathogen cross-transfer.\n"
                "4. Call a veterinary doctor for intramammary infusion and anti-inflammatory injection within 12 hours to save the teat."
            ),
            "avoid_doing": "Do not leave residual milk inside the affected teat. Incomplete stripping creates a bacterial breeding incubator.",
            "recommended_query": "ಹಸುವಿನ ಕೆಚ್ಚಲು ಊದಿಕೊಂಡು ಬಿಸಿಯಾಗಿದೆ, ಹಾಲಿನಲ್ಲಿ ಗಂಟು ಬರುತ್ತಿದೆ, ಪ್ರಥಮ ಚಿಕಿತ್ಸೆ ಏನು?",
        },
        {
            "symptom_key": "lameness_limping",
            "symptom_display": "Lameness / Limping in Hoof & Inability to Bear Weight",
            "symptom_kannada": "ಕುಂಟುವುದು / ಕಾಲಿನಲ್ಲಿ ಊತ ಮತ್ತು ಗೊರಸಿನಲ್ಲಿ ಗಾಯ",
            "suspected_condition": "Foot Rot, Interdigital Dermatitis, or Foreign Body Puncture",
            "suspected_kannada": "ಕಾಲು ಕೊಳೆತ ರೋಗ ಅಥವಾ ಗೊರಸಿನಲ್ಲಿ ಮುಳ್ಳು/ಕಲ್ಲು ಚುಚ್ಚಿರುವಿಕೆ",
            "urgency_level": "Medium",
            "immediate_first_aid": (
                "1. Lift and wash the hoof thoroughly with clean water; inspect the interdigital cleft between hooves for stones, wire, or thorns.\n"
                "2. Wash the wound with mild Potassium Permanganate (1:1000 pink solution) to disinfect anaerobic bacteria.\n"
                "3. Apply Povidone-Iodine ointment mixed with zinc oxide powder and wrap lightly with gauze.\n"
                "4. Move the animal to a dry, clean sand-bedded or rubber-matted pen away from slush and slurry."
            ),
            "avoid_doing": "Do not tie the animal in muddy slush or wet concrete where urine and manure accelerate hoof necrosis.",
            "recommended_query": "ಹಸು ಕಾಲಲ್ಲಿ ಕುಂಟುತ್ತಿದೆ ಮತ್ತು ಗೊರಸಿನ ನಡುವೆ ಕೊಳೆತು ವಾಸನೆ ಬರುತ್ತಿದೆ, ಏನು ಹಚ್ಚಬೇಕು?",
        },
        {
            "symptom_key": "restlessness_bellowing",
            "symptom_display": "Restlessness & Continuous Bellowing / Tail Swishing & Colic",
            "symptom_kannada": "ಅಸ್ವಸ್ಥತೆ / ನಿರಂತರ ಕೂಗಾಟ / ಬಾಲ ಬಡಿಯುವುದು ಮತ್ತು ಹೊಟ್ಟೆ ನೋವು (ಕೋಲಿಕ್)",
            "suspected_condition": "Estrus Heat Period, Spasmodic Colic Pain, or Heavy Tick Irritation",
            "suspected_kannada": "ಮದೆಯ ಲಕ್ಷಣ (ಹೀಟ್) ಅಥವಾ ಹೊಟ್ಟೆ ಸೆಳೆತ / ಕರುಳಿನ ನೋವು",
            "urgency_level": "Medium",
            "immediate_first_aid": (
                "1. Check the vulva for clear, glassy stringy mucus discharge and swelling — if present, animal is in standing heat!\n"
                "2. If in heat, schedule Artificial Insemination (AI) 10–12 hours later (morning heat -> evening AI; evening heat -> morning AI).\n"
                "3. If animal is kicking at belly, lying down and getting up frequently (Colic): check for intestinal blockage or torsion.\n"
                "4. Drench with warm carminative mixture (ajwain 20g + asafoetida 5g + jaggery 50g) and walk animal gently for 15 minutes."
            ),
            "avoid_doing": "Do not confine animal tightly if experiencing colic spasm; allow comfortable pacing.",
            "recommended_query": "ಹಸು ನಿರಂತರವಾಗಿ ಅರಚುತ್ತಿದೆ, ಬಾಲ ಬಡಿಯುತ್ತಿದೆ ಮತ್ತು ಮದೆಯಲ್ಲಿದೆಯೇ ಎಂದು ತಿಳಿಯುವುದು ಹೇಗೆ?",
        },
    ]
    for d in diseases:
        db.add(models.LivestockDisease(**d))

    db.commit()


def seed_dairy_members(db):
    """Seed 5 realistic Karnataka dairy farmers, linking the primary demo user profile if present."""
    primary_loc = (
        db.query(models.UserLocation)
        .filter(models.UserLocation.user_id == "default_farmer")
        .first()
    )
    primary_phone = (
        primary_loc.phone_number.strip()
        if primary_loc and primary_loc.phone_number and primary_loc.phone_number.strip()
        else "+919845011223"
    )
    primary_village = (
        f"{primary_loc.location_name or 'Honnali'}, {primary_loc.district or 'Davanagere'}"
        if primary_loc and (primary_loc.location_name or primary_loc.district)
        else "Honnali, Davanagere"
    )

    members = [
        {
            "farmer_id": "DCS-101",
            "user_id": "default_farmer",
            "name": "Ramesh Gowda",
            "phone_number": primary_phone,
            "village": primary_village,
            "cattle_count": 4,
            "bank_name": "Karnataka Gramin Bank",
            "bank_account_last3": "482",
        },
        {
            "farmer_id": "DCS-102",
            "user_id": None,
            "name": "Lakshmiamma B.",
            "phone_number": "+919845223344",
            "village": "Tirthahalli, Shivamogga",
            "cattle_count": 3,
            "bank_name": "State Bank of India",
            "bank_account_last3": "915",
        },
        {
            "farmer_id": "DCS-103",
            "user_id": None,
            "name": "Basavaraju Patil",
            "phone_number": "+919900112233",
            "village": "Arsikere, Hassan",
            "cattle_count": 6,
            "bank_name": "Canara Bank",
            "bank_account_last3": "307",
        },
        {
            "farmer_id": "DCS-104",
            "user_id": None,
            "name": "Manjunath Hegde",
            "phone_number": "+919741556677",
            "village": "Sagar, Shivamogga",
            "cattle_count": 2,
            "bank_name": "Karnataka Bank",
            "bank_account_last3": "641",
        },
        {
            "farmer_id": "DCS-105",
            "user_id": None,
            "name": "Savitha Kulkarni",
            "phone_number": "+919448889900",
            "village": "Maddur, Mandya",
            "cattle_count": 5,
            "bank_name": "Union Bank of India",
            "bank_account_last3": "758",
        },
    ]

    existing_by_id = {
        row.farmer_id: row for row in db.query(models.DairyMember).all()
    }
    for m in members:
        existing = existing_by_id.get(m["farmer_id"])
        if not existing:
            db.add(models.DairyMember(**m))
        else:
            if not existing.bank_name:
                existing.bank_name = m["bank_name"]
            if not existing.bank_account_last3:
                existing.bank_account_last3 = m["bank_account_last3"]
    db.commit()


# ============================================================================
# SPRINT 3 SEED FUNCTIONS
# ============================================================================

def _get_seeded_primary_farmer_user_id(db):
    row = (
        db.query(models.User.id)
        .filter(
            models.User.role == "farmer",
            models.User.linked_entity_id == "DCS-101",
        )
        .order_by(models.User.id.asc())
        .first()
    )
    return int(row[0]) if row else None


def seed_notifications(db, reference_now: Optional[datetime] = None):
    now_ref = reference_now or utc_now()
    primary_user_id = _get_seeded_primary_farmer_user_id(db)
    STANDARD_DOCS = [
        {"key": "aadhaar", "name": "Farmer Aadhaar Card", "name_kannada": "ರೈತರ ಆಧಾರ್ ಕಾರ್ಡ್"},
        {"key": "bhoomi_rtc", "name": "Bhoomi RTC / Pahani Land Record", "name_kannada": "ಭೂಮಿ ಆರ್‌ಟಿಸಿ / ಪಹಣಿ ಜಮೀನು ದಾಖಲೆ"},
        {"key": "bank_passbook", "name": "Aadhaar-Seeded Bank Passbook / NPCI Linked", "name_kannada": "ಆಧಾರ್ ಲಿಂಕ್ ಆದ ಬ್ಯಾಂಕ್ ಪಾಸ್‌ಬುಕ್"},
        {"key": "sowing_cert", "name": "Village Accountant / Crop Sowing Certificate", "name_kannada": "ಬೆಳೆ ದೃಢೀಕರಣ ಪ್ರಮಾಣಪತ್ರ (ಫ್ರೂಟ್ಸ್ ತಂತ್ರಾಂಶ)"},
    ]

    notifications_data = [
        {
            "scheme_code": "central-icar-fellowship",
            "state": "All India",
            "category": "training",
            "title": "ICAR & KVK Youth Agri-Fellowship & Precision Farming Stipend 2026-27",
            "title_kannada": "ಐಸಿಎಆರ್ ಮತ್ತು ಕೆವಿಕೆ ಯುವ ಕೃಷಿ ಫೆಲೋಶಿಪ್ ಹಾಗೂ ಮಾಸಿಕ ತರಬೇತಿ ಗೌರವಧನ",
            "summary": "Full 6-month hands-on fellowship for rural youth in polyhouse cultivation, soil testing, drone spraying, and high-density horticulture with a ₹12,000/month stipend and guaranteed working capital loan eligibility.",
            "summary_kannada": "ಗ್ರಾಮೀಣ ಯುವಕರಿಗೆ 6 ತಿಂಗಳ ಸುಧಾರಿತ ಕೃಷಿ ತರಬೇತಿ, ಮಾಸಿಕ ₹12,000 ಶಿಷ್ಯವೇತನ ಮತ್ತು ಕೃಷಿ ಯಂತ್ರೋಪಕರಣ ಸ್ಥಾಪನೆಗೆ ನೆರವು.",
            "benefit_amount": "₹12,000 / month stipend + ₹2 Lakh seed grant",
            "deadline_date": "15 Dec 2026",
            "deadline_timestamp": "2026-12-15T23:59:59",
            "urgency": "High",
            "authority": "Indian Council of Agricultural Research & Karnataka KVK Network",
            "portal_url": "https://icar.org.in/fellowships",
            "helpline": "1800-425-1556",
            "eligibility_rules": json.dumps([
                "Age 18 to 35 years resident in rural panchayats",
                "Minimum 10th standard pass or diploma in agriculture",
                "Open to all rural youth including landless & tenant farmers",
                "Preference for SC/ST, women farmers, and marginal landholders"
            ]),
            "checklist_template": json.dumps(STANDARD_DOCS),
            "min_hectares": 0.0,
            "max_hectares": None,
            "requires_rtc_ownership": False,
            "eligible_ownership_types": ["sole_owner", "joint_family", "lease_tenant", "landless"],
            "benefit_per_hectare": None,
            "max_subsidy_hectares": 2.0,
            "subsidy_slabs": {"monthly_stipend_inr": 12000, "duration_months": 6, "seed_grant_inr": 200000},
            "application_start_date": "2026-11-01",
            "application_end_date": "2026-12-15",
            "required_documents": [
                "Aadhaar Card",
                "Educational / KVK Certificate",
                "Aadhaar-Seeded Bank Passbook",
                "Rural Residence Proof",
            ],
            "apply_url": "https://icar.org.in/fellowships",
        },
        {
            "scheme_code": "ka-pm-kusum",
            "state": "Karnataka",
            "category": "subsidies",
            "title": "Karnataka PM-KUSUM Component B: 80% Solar Agriculture Pump Subsidy",
            "title_kannada": "ಕರ್ನಾಟಕ ಕುಸುಮ್-ಬಿ ಯೋಜನೆ: ಸೌರಶಕ್ತಿ ಕೃಷಿ ಪಂಪ್‌ಸೆಟ್‌ಗೆ 80% ಭಾರಿ ಸಬ್ಸಿಡಿ",
            "summary": "Karnataka Renewable Energy Development Ltd (KREDL) open enrollment for 5HP to 10HP standalone solar water pumping systems under Souramitra portal. 30% Central + 50% State subsidy = 80% total grant.",
            "summary_kannada": "ರೈತರಿಗೆ 80% ಸಬ್ಸಿಡಿಯಲ್ಲಿ 5HP-10HP ಸೋಲಾರ್ ಪಂಪ್ ವಿತರಣೆ. ರೈತರ ಪಾಲು ಕೇವಲ 20%. ವಿದ್ಯುತ್ ಮಾರ್ಗವಿಲ್ಲದ ತೋಟಗಳಿಗೆ ಆದ್ಯತೆ.",
            "benefit_amount": "Up to ₹2,80,000 subsidy per installation",
            "deadline_date": "31 Dec 2026",
            "deadline_timestamp": "2026-12-31T23:59:59",
            "urgency": "Urgent",
            "authority": "KREDL Souramitra & Ministry of New and Renewable Energy",
            "portal_url": "https://kredl.karnataka.gov.in/souramitra",
            "helpline": "080-22208591",
            "eligibility_rules": json.dumps([
                "Farmer must own agricultural land (RTC verified) with borewell/openwell clearance",
                "Off-grid farms or waiting for ESCOM grid energization get first priority",
                "Only 20% farmer contribution required upon provisional sanction",
                "5-year comprehensive on-site warranty and remote IoT monitoring included"
            ]),
            "checklist_template": json.dumps(STANDARD_DOCS),
            "min_hectares": 0.2,
            "max_hectares": None,
            "requires_rtc_ownership": True,
            "eligible_ownership_types": ["sole_owner", "joint_family"],
            "benefit_per_hectare": None,
            "max_subsidy_hectares": 2.0,
            "subsidy_slabs": {"general": 80, "sc": 80, "st": 80, "max_grant_inr": 280000},
            "application_start_date": "2026-11-01",
            "application_end_date": "2026-12-31",
            "required_documents": [
                "Aadhaar Card",
                "Bhoomi RTC / Pahani",
                "Water Source Proof",
                "Aadhaar-Seeded Bank Passbook",
            ],
            "apply_url": "https://kredl.karnataka.gov.in/souramitra",
        },
        {
            "scheme_code": "ka-pmksy",
            "state": "Karnataka",
            "category": "subsidies",
            "title": "Pradhan Mantri Krishi Sinchayee Yojana (PMKSY) Drip & Micro-Irrigation Subsidy",
            "title_kannada": "ಸೂಕ್ಷ್ಮ ಹನಿ ನೀರಾವರಿ ಯೋಜನೆ: ಸಣ್ಣ ಮತ್ತು ಅತಿ ಸಣ್ಣ ರೈತರಿಗೆ 90% ಸಹಾಯಧನ",
            "summary": "State horticulture and agriculture department subsidy for inline/online drip irrigation in Arecanut, Ginger, Vegetables, and Pepper gardens. 90% subsidy for SC/ST/Small farmers and 75% for general farmers.",
            "summary_kannada": "ಅಡಿಕೆ, ಶುಂಠಿ, ತರಕಾರಿ ಬೆಳೆಗಾರರಿಗೆ ಹನಿ ನೀರಾವರಿ ಪೈಪ್ ಹಾಗೂ ಫಿಲ್ಟರ್‌ಗಳಿಗೆ ಶೇ. 90 ವರೆಗೆ ಸಹಾಯಧನ.",
            "benefit_amount": "Up to ₹45,000 per acre (Max 5 Acres)",
            "deadline_date": "20 Jan 2027",
            "deadline_timestamp": "2027-01-20T23:59:59",
            "urgency": "High",
            "authority": "Directorate of Horticulture & Watershed Development, Karnataka",
            "portal_url": "https://horticulturedir.karnataka.gov.in",
            "helpline": "080-26571925",
            "eligibility_rules": json.dumps([
                "Landowners up to 5.0 ha verified via FRUITS database",
                "Functional water source (borewell/farm pond/river lift) on the parcel",
                "90% subsidy for small/marginal/SC/ST farmers up to 2.0 ha; 75% for others",
                "Empaneled vendor quotation and GPS survey required before installation"
            ]),
            "checklist_template": json.dumps(STANDARD_DOCS),
            "min_hectares": 0.1,
            "max_hectares": 5.0,
            "requires_rtc_ownership": True,
            "eligible_ownership_types": ["sole_owner", "joint_family"],
            "benefit_per_hectare": 110000.0,
            "max_subsidy_hectares": 2.0,
            "subsidy_slabs": {"marginal": 90, "small": 90, "sc": 90, "st": 90, "general": 75},
            "application_start_date": "2026-11-01",
            "application_end_date": "2027-01-20",
            "required_documents": [
                "Aadhaar Card",
                "Bhoomi RTC / Pahani",
                "FRUITS ID",
                "Aadhaar-Seeded Bank Passbook",
                "Empaneled Vendor Quotation",
            ],
            "apply_url": "https://horticulturedir.karnataka.gov.in",
        },
        {
            "scheme_code": "central-pmfby",
            "state": "All India",
            "category": "insurance",
            "title": "PMFBY Rabi 2026-27 Crop Insurance Enrollment & Premium Due Reminder",
            "title_kannada": "ಪ್ರಧಾನ ಮಂತ್ರಿ ಫಸಲ್ ಬಿಮಾ ಯೋಜನೆ (PMFBY) ಹಿಂಗಾರು ಬೆಳೆ ವಿಮೆ ನೋಂದಣಿ ಅಂತಿಮ ಗಡುವು",
            "summary": "Enrollment window closes for Rabi Paddy, Maize, Bengal Gram, and Sunflower. Farmers pay nominal 1.5% premium for Rabi field crops and 5% for commercial/horticultural crops. In case of localized weather disaster, report loss within 72 hours via Krishi Rakshak Helpline 14447.",
            "summary_kannada": "ಹಿಂಗಾರು ಬೆಳೆಗಳ ನಷ್ಟ ಪರಿಹಾರಕ್ಕೆ ವಿಮೆ ಮಾಡಿಸಲು ಕೊನೆಯ ದಿನಾಂಕ. ಪ್ರಾಕೃತಿಕ ವಿಕೋಪ ಉಂಟಾದರೆ 72 ಗಂಟೆಯೊಳಗೆ 14447 ಸಹಾಯವಾಣಿಗೆ ಕರೆ ಮಾಡಿ.",
            "benefit_amount": "Sum Insured up to ₹50,000/hectare for Paddy & Maize",
            "deadline_date": "10 Dec 2026",
            "deadline_timestamp": "2026-12-10T23:59:59",
            "urgency": "Urgent",
            "authority": "Department of Agriculture, Govt of Karnataka & AIC",
            "portal_url": "https://samrakshane.karnataka.gov.in",
            "helpline": "14447 (Krishi Rakshak National Toll-Free)",
            "eligibility_rules": json.dumps([
                "Both loanee farmers (via PACS/KCC) and non-loanee farmers are eligible",
                "Land tenancy/cultivator agreement accepted for lease tenant farmers",
                "Must be registered in Samrakshane portal with verified Sowing Certificate",
                "Crop loss notification mandatory within 72 hours of inundation or hailstorm"
            ]),
            "checklist_template": json.dumps(STANDARD_DOCS),
            "min_hectares": 0.01,
            "max_hectares": None,
            "requires_rtc_ownership": False,
            "eligible_ownership_types": ["sole_owner", "joint_family", "lease_tenant"],
            "benefit_per_hectare": 50000.0,
            "max_subsidy_hectares": 5.0,
            "subsidy_slabs": {"kharif_premium_pct": 2.0, "rabi_premium_pct": 1.5, "horticulture_premium_pct": 5.0},
            "application_start_date": "2026-11-01",
            "application_end_date": "2026-12-10",
            "required_documents": [
                "Aadhaar Card",
                "Bhoomi RTC / Pahani or Lease Agreement",
                "Aadhaar-Seeded Bank Passbook",
                "Sowing Certificate",
            ],
            "apply_url": "https://samrakshane.karnataka.gov.in",
        },
        {
            "scheme_code": "ka-parihara",
            "state": "Karnataka",
            "category": "relief",
            "title": "Karnataka Parihara Drought & Flood Input Subsidy Relief",
            "title_kannada": "ಕರ್ನಾಟಕ ಪರಿಹಾರ ತಂತ್ರಾಂಶ: ಅತಿವೃಷ್ಟಿ ಹಾಗೂ ಬರ ಪರಿಹಾರ ಇನ್‌ಪುಟ್ ಸಬ್ಸಿಡಿ",
            "summary": "State disaster management relief window for rainfed and irrigated crop losses exceeding 33%. Direct Benefit Transfer (DBT) of ₹8,500/ha for rainfed, ₹17,000/ha for assured irrigated, and ₹22,500/ha for perennial horticulture crops (capped at 2.0 ha).",
            "summary_kannada": "ಬರ ಅಥವಾ ಪ್ರವಾಹದಿಂದ ಬೆಳೆ ಹಾನಿಯಾದ ರೈತರಿಗೆ ಹೆಕ್ಟೇರ್‌ಗೆ ₹8,500 ರಿಂದ ₹22,500 ನೇರ ಪರಿಹಾರ ಖಾತೆಗೆ ಜಮೆ.",
            "benefit_amount": "₹8,500 to ₹22,500 per hectare DBT (Max 2 ha)",
            "deadline_date": "05 Dec 2026",
            "deadline_timestamp": "2026-12-05T23:59:59",
            "urgency": "Urgent",
            "authority": "Karnataka State Disaster Management Authority & Revenue Dept",
            "portal_url": "https://parihara.karnataka.gov.in",
            "helpline": "1800-425-3553 / 080-22032582",
            "eligibility_rules": json.dumps([
                "Requires verified Bhoomi RTC land ownership & FRUITS ID",
                "Crop loss percentage must exceed 33% during official joint survey",
                "Bank account must be Aadhaar-seeded on NPCI mapper to receive DBT",
                "Relief cap of maximum 2.0 hectares per eligible farming family"
            ]),
            "checklist_template": json.dumps(STANDARD_DOCS),
            "min_hectares": 0.01,
            "max_hectares": None,
            "requires_rtc_ownership": True,
            "eligible_ownership_types": ["sole_owner", "joint_family"],
            "benefit_per_hectare": 8500.0,
            "max_subsidy_hectares": 2.0,
            "subsidy_slabs": {"rainfed": 8500, "irrigated": 17000, "perennial": 22500},
            "application_start_date": "2026-10-15",
            "application_end_date": "2026-12-05",
            "required_documents": [
                "Aadhaar Card",
                "Bhoomi RTC / Pahani",
                "FRUITS ID",
                "Aadhaar-Seeded Bank Passbook",
                "Crop Loss Joint Survey Panchanama",
            ],
            "apply_url": "https://parihara.karnataka.gov.in",
        },
        {
            "scheme_code": "ka-raitha-siri",
            "state": "Karnataka",
            "category": "subsidies",
            "title": "Karnataka Raitha Siri — Millet Cultivation Direct Incentive",
            "title_kannada": "ಕರ್ನಾಟಕ ರೈತ ಸಿರಿ — ಸಿರಿಧಾನ್ಯ ಬೆಳೆ ಪ್ರೋತ್ಸಾಹಧನ ಯೋಜನೆ",
            "summary": "Direct Benefit Transfer incentive of ₹10,000 per hectare (capped at 2.0 hectares) for Karnataka farmers cultivating minor millets such as Ragi, Foxtail Millet (Navane), Little Millet (Same), Kodo, and Barnyard Millet.",
            "summary_kannada": "ಸಿರಿಧಾನ್ಯ (ರಾಗಿ, ನವಣೆ, ಸಾಮೆ, ಕೊರಲೆ) ಬೆಳೆಯುವ ರೈತರಿಗೆ ಪ್ರತಿ ಹೆಕ್ಟೇರ್‌ಗೆ ₹10,000 ಪ್ರೋತ್ಸಾಹಧನ (ಗರಿಷ್ಠ 2 ಹೆಕ್ಟೇರ್).",
            "benefit_amount": "₹10,000 / hectare (Max 2.0 ha = ₹20,000)",
            "deadline_date": "28 Dec 2026",
            "deadline_timestamp": "2026-12-28T23:59:59",
            "urgency": "High",
            "authority": "Karnataka State Department of Agriculture",
            "portal_url": "https://raitamitra.karnataka.gov.in/",
            "helpline": "1800-425-3553",
            "eligibility_rules": json.dumps([
                "Karnataka RTC landowner cultivating notified minor millets (min 0.2 ha)",
                "FRUITS ID registration mandatory for DBT transfer",
                "Incentive capped at maximum 2.0 hectares per farmer"
            ]),
            "checklist_template": json.dumps(STANDARD_DOCS),
            "min_hectares": 0.2,
            "max_hectares": None,
            "requires_rtc_ownership": True,
            "eligible_ownership_types": ["sole_owner", "joint_family"],
            "benefit_per_hectare": 10000.0,
            "max_subsidy_hectares": 2.0,
            "subsidy_slabs": {"per_hectare_inr": 10000, "max_hectares": 2.0, "max_payout_inr": 20000},
            "application_start_date": "2026-11-01",
            "application_end_date": "2026-12-28",
            "required_documents": [
                "Aadhaar Card",
                "Bhoomi RTC / Pahani",
                "FRUITS ID",
                "Sowing Certificate (Millet Crop)",
                "Aadhaar-Seeded Bank Passbook",
            ],
            "apply_url": "https://raitamitra.karnataka.gov.in/",
        },
        {
            "scheme_code": "ka-krishi-bhagya",
            "state": "Karnataka",
            "category": "subsidies",
            "title": "Karnataka Krishi Bhagya — Farm Pond (Krishi Honda) & Lining Subsidy",
            "title_kannada": "ಕರ್ನಾಟಕ ಕೃಷಿ ಭಾಗ್ಯ — ಕೃಷಿ ಹೊಂಡ, ಪಾಲಿಥೀನ್ ಹೊದಿಕೆ ಮತ್ತು ಡೀಸೆಲ್/ಸೌರ ಪಂಪ್ ಸಬ್ಸಿಡಿ",
            "summary": "Rainwater harvesting farm pond (Krishi Honda), polythene lining, shade net, and sprinkler/pump set package for dryland farmers in Karnataka. 80% subsidy for General and 90% subsidy for SC/ST farmers.",
            "summary_kannada": "ಒಣಭೂಮಿ ರೈತರಿಗೆ ಕೃಷಿ ಹೊಂಡ ನಿರ್ಮಾಣ, ಪಾಲಿಥೀನ್ ಲೈನಿಂಗ್ ಮತ್ತು ಸ್ಪ್ರಿಂಕ್ಲರ್ ಸೆಟ್‌ಗಳಿಗೆ 80%–90% ಸಹಾಯಧನ.",
            "benefit_amount": "Up to ₹1,50,000 (80% Gen / 90% SC-ST)",
            "deadline_date": "15 Jan 2027",
            "deadline_timestamp": "2027-01-15T23:59:59",
            "urgency": "Medium",
            "authority": "Department of Agriculture, Govt of Karnataka",
            "portal_url": "https://raitamitra.karnataka.gov.in/",
            "helpline": "1800-425-3553",
            "eligibility_rules": json.dumps([
                "Minimum 1 acre (0.40 ha) agricultural land required in dryland zones",
                "Requires valid Bhoomi RTC ownership and FRUITS ID",
                "80% subsidy for General category; 90% subsidy for SC/ST farmers"
            ]),
            "checklist_template": json.dumps(STANDARD_DOCS),
            "min_hectares": 0.4,
            "max_hectares": None,
            "requires_rtc_ownership": True,
            "eligible_ownership_types": ["sole_owner", "joint_family"],
            "benefit_per_hectare": None,
            "max_subsidy_hectares": 2.0,
            "subsidy_slabs": {"general": 80, "sc": 90, "st": 90, "max_grant_inr": 150000},
            "application_start_date": "2026-11-10",
            "application_end_date": "2027-01-15",
            "required_documents": [
                "Aadhaar Card",
                "Bhoomi RTC / Pahani",
                "FRUITS ID",
                "Aadhaar-Seeded Bank Passbook",
                "Caste Certificate (for 90% SC/ST slab)",
            ],
            "apply_url": "https://raitamitra.karnataka.gov.in/",
        },
        {
            "scheme_code": "ka-ganga-kalyana",
            "state": "Karnataka",
            "category": "subsidies",
            "title": "Karnataka Ganga Kalyana — Borewell & Pump Energization Scheme",
            "title_kannada": "ಕರ್ನಾಟಕ ಗಂಗಾ ಕಲ್ಯಾಣ — ಕೊಳವೆಬಾವಿ ಕೊರೆಯಿಸುವಿಕೆ ಮತ್ತು ಪಂಪ್‌ಸೆಟ್ ಸಹಾಯಧನ",
            "summary": "Comprehensive irrigation support covering borewell drilling, submersible pump supply, and ESCOM energization for small and marginal farmers (0.40 ha to 2.00 ha) through Karnataka Development Corporations.",
            "summary_kannada": "ಸಣ್ಣ ಮತ್ತು ಅತಿ ಸಣ್ಣ ರೈತರಿಗೆ (1 ರಿಂದ 5 ಎಕರೆ) ಕೊಳವೆಬಾವಿ ಕೊರೆಸಿ ಪಂಪ್‌ಸೆಟ್ ಮತ್ತು ವಿದ್ಯುತ್ ಸಂಪರ್ಕ ಸೌಲಭ್ಯ.",
            "benefit_amount": "Up to ₹3,75,000 unit subsidy (90%–100%)",
            "deadline_date": "28 Feb 2027",
            "deadline_timestamp": "2027-02-28T23:59:59",
            "urgency": "Medium",
            "authority": "Karnataka Backward Classes / SC-ST Development Corporations",
            "portal_url": "https://kmdc.karnataka.gov.in/",
            "helpline": "080-22860999",
            "eligibility_rules": json.dumps([
                "Strictly for Small & Marginal farmers holding between 0.40 ha and 2.00 ha",
                "Applicant must hold clear RTC ownership in sole or joint family khata",
                "100% grant/subsidy coverage for eligible SC/ST small & marginal holdings"
            ]),
            "checklist_template": json.dumps(STANDARD_DOCS),
            "min_hectares": 0.4,
            "max_hectares": 2.0,
            "requires_rtc_ownership": True,
            "eligible_ownership_types": ["sole_owner", "joint_family"],
            "benefit_per_hectare": None,
            "max_subsidy_hectares": 2.0,
            "subsidy_slabs": {"sc": 100, "st": 100, "general": 80, "max_unit_cost_inr": 375000},
            "application_start_date": "2026-12-10",
            "application_end_date": "2027-02-28",
            "required_documents": [
                "Aadhaar Card",
                "Bhoomi RTC / Pahani",
                "Small / Marginal Farmer Certificate",
                "Caste & Income Certificate",
                "FRUITS ID",
                "Aadhaar-Seeded Bank Passbook",
            ],
            "apply_url": "https://kmdc.karnataka.gov.in/",
        },
        {
            "scheme_code": "central-pm-kisan",
            "state": "All India",
            "category": "subsidies",
            "title": "PM-KISAN Samman Nidhi — 19th Installment e-KYC & DBT Support",
            "title_kannada": "ಪಿಎಂ-ಕಿಸಾನ್ ಸಮ್ಮಾನ್ ನಿಧಿ — ವಾರ್ಷಿಕ ₹6,000 ನೇರ ನಗದು ನೆರವು",
            "summary": "Central sector income support of ₹6,000 per year (in three ₹2,000 installments) transferred directly to Aadhaar-seeded bank accounts of landholding farmer families after e-KYC and land seeding verification.",
            "summary_kannada": "ಭೂಹಿಡುವಳಿದಾರ ರೈತ ಕುಟುಂಬಗಳಿಗೆ ಪ್ರತಿ ವರ್ಷ ₹6,000 (ಮೂರು ಕಂತುಗಳಲ್ಲಿ ₹2,000) ನೇರ ಬ್ಯಾಂಕ್ ಖಾತೆಗೆ ಜಮೆ.",
            "benefit_amount": "₹6,000 / year (₹2,000 × 3 installments)",
            "deadline_date": "25 Dec 2026",
            "deadline_timestamp": "2026-12-25T23:59:59",
            "urgency": "High",
            "authority": "Department of Agriculture & Farmers Welfare, Govt of India",
            "portal_url": "https://pmkisan.gov.in/",
            "helpline": "155261 / 011-24300606",
            "eligibility_rules": json.dumps([
                "Landholding farmer family with cultivable land recorded in RTC / RoR",
                "Lease tenants and landless agricultural laborers are not eligible",
                "Mandatory Aadhaar e-KYC and NPCI bank account seeding"
            ]),
            "checklist_template": json.dumps(STANDARD_DOCS),
            "min_hectares": 0.01,
            "max_hectares": None,
            "requires_rtc_ownership": True,
            "eligible_ownership_types": ["sole_owner", "joint_family"],
            "benefit_per_hectare": None,
            "max_subsidy_hectares": 2.0,
            "subsidy_slabs": {"annual_dbt_inr": 6000, "installment_inr": 2000},
            "application_start_date": "2026-11-01",
            "application_end_date": "2026-12-25",
            "required_documents": [
                "Aadhaar Card",
                "Bhoomi RTC / Pahani (Land Ownership)",
                "Aadhaar-Seeded Bank Passbook",
                "PM-KISAN e-KYC Receipt",
            ],
            "apply_url": "https://pmkisan.gov.in/",
        },
        {
            "scheme_code": "central-smam",
            "state": "All India",
            "category": "subsidies",
            "title": "SMAM Farm Mechanization & Krishi Yanthradhare Machinery Subsidy",
            "title_kannada": "SMAM ಕೃಷಿ ಯಾಂತ್ರೀಕರಣ ಮತ್ತು ಕೃಷಿ ಯಂತ್ರಧಾರೆ ಸಬ್ಸಿಡಿ ಯೋಜನೆ",
            "summary": "Sub-Mission on Agricultural Mechanization (SMAM) financial assistance for power tillers, brush cutters, rotavators, paddy transplanters, and sprayers: 50% subsidy for Marginal, Small, SC/ST & Women farmers and 40% for others.",
            "summary_kannada": "ಪವರ್ ಟಿಲ್ಲರ್, ವೀಡರ್, ರೋಟವೇಟರ್ ಮತ್ತು ಸ್ಪ್ರೇಯರ್ ಯಂತ್ರಗಳಿಗೆ ಸಣ್ಣ/ಅತಿ ಸಣ್ಣ/SC-ST ರೈತರಿಗೆ 50% ಹಾಗೂ ಇತರರಿಗೆ 40% ಸಬ್ಸಿಡಿ.",
            "benefit_amount": "40% to 50% Machinery Subsidy (up to ₹1,25,000)",
            "deadline_date": "10 Jan 2027",
            "deadline_timestamp": "2027-01-10T23:59:59",
            "urgency": "Medium",
            "authority": "Ministry of Agriculture & Karnataka Krishi Yanthradhare Cell",
            "portal_url": "https://agrimachinery.nic.in/",
            "helpline": "1800-180-1551",
            "eligibility_rules": json.dumps([
                "Active cultivator (RTC owner or registered lease tenant)",
                "50% subsidy for Marginal/Small (< 2.0 ha) and SC/ST farmers; 40% for General",
                "Machine must be purchased from DBT-approved empaneled dealer"
            ]),
            "checklist_template": json.dumps(STANDARD_DOCS),
            "min_hectares": 0.01,
            "max_hectares": None,
            "requires_rtc_ownership": False,
            "eligible_ownership_types": ["sole_owner", "joint_family", "lease_tenant"],
            "benefit_per_hectare": None,
            "max_subsidy_hectares": 2.0,
            "subsidy_slabs": {"marginal": 50, "small": 50, "sc": 50, "st": 50, "general": 40},
            "application_start_date": "2026-11-15",
            "application_end_date": "2027-01-10",
            "required_documents": [
                "Aadhaar Card",
                "Bhoomi RTC / Lease Agreement",
                "FRUITS ID",
                "Empaneled Dealer Quotation",
                "Aadhaar-Seeded Bank Passbook",
                "Caste Certificate (if SC/ST)",
            ],
            "apply_url": "https://agrimachinery.nic.in/",
        },
        {
            "scheme_code": "central-nlm-cattle-insurance",
            "state": "All India",
            "category": "cow_insurance",
            "title": "National Livestock Mission (NLM) Cattle & Buffalo Insurance",
            "title_kannada": "ರಾಷ್ಟ್ರೀಯ ಜಾನುವಾರು ಮಿಷನ್ (NLM) ಹಸು ಮತ್ತು ಎಮ್ಮೆ ವಿಮಾ ಯೋಜನೆ",
            "summary": "Central & State subsidized livestock insurance covering death due to disease, accident, lightning, or natural calamity for milch cows and buffaloes. Premium subsidy ranges from 50% (General) up to 70%–85% (Small/Marginal/SC/ST dairy farmers).",
            "summary_kannada": "ಹಸು ಮತ್ತು ಎಮ್ಮೆಗಳಿಗೆ ಶೇ. 50 ರಿಂದ ಶೇ. 85 ರವರೆಗೆ ಪ್ರೀಮಿಯಂ ಸಬ್ಸಿಡಿ ಸಹಿತ ಜಾನುವಾರು ಜೀವ ವಿಮೆ.",
            "benefit_amount": "50%–85% Premium Subsidy (Cover up to ₹80,000/animal)",
            "deadline_date": "28 Dec 2026",
            "deadline_timestamp": "2026-12-28T23:59:59",
            "urgency": "High",
            "authority": "Dept of Animal Husbandry & Dairying (DAHD) & State Livestock Board",
            "portal_url": "https://nlm.udyamimitra.in/",
            "helpline": "1962 (Animal Husbandry Helpline)",
            "eligibility_rules": json.dumps([
                "Open to all dairy farmers including landless, tenant, small, and marginal cattle rearers",
                "50% premium subsidy for APL/General; 70%–85% subsidy for BPL, SC/ST & NE/hilly regions",
                "Animal must bear a valid 12-digit Pashu Aadhaar (Bharat Pashudhan) ear tag",
                "Maximum 5 adult cattle units (10 sheep/goats = 1 unit) covered per household"
            ]),
            "checklist_template": json.dumps(STANDARD_DOCS),
            "min_hectares": 0.0,
            "max_hectares": None,
            "requires_rtc_ownership": False,
            "eligible_ownership_types": ["sole_owner", "joint_family", "lease_tenant", "landless"],
            "benefit_per_hectare": None,
            "max_subsidy_hectares": 2.0,
            "subsidy_slabs": {"general": 50, "marginal": 70, "small": 70, "sc": 85, "st": 85, "max_grant_inr": 80000},
            "application_start_date": "2026-11-01",
            "application_end_date": "2026-12-28",
            "required_documents": [
                "Aadhaar Card",
                "12-Digit Pashu Aadhaar Ear-Tag ID",
                "Veterinary Health Certificate",
                "Aadhaar-Seeded Bank Passbook",
                "Dairy Society Member Card (DCS ID)",
            ],
            "apply_url": "https://nlm.udyamimitra.in/",
        },
        {
            "scheme_code": "ka-kmf-cattle-yashaswini",
            "state": "Karnataka",
            "category": "cow_insurance",
            "title": "KMF Nandini & State Milk Federation Cattle Mortality & Yashaswini Cover",
            "title_kannada": "ಕೆಎಂಎಫ್ ನಂದಿನಿ ಹಾಲು ಒಕ್ಕೂಟದ ಜಾನುವಾರು ಮರಣ ವಿಮೆ ಮತ್ತು ಯಶಸ್ವಿನಿ ಕವಚ",
            "summary": "Exclusive Karnataka Milk Federation (KMF) & District Milk Union group cattle mortality insurance plus Yashaswini cooperative family health protection for active DCS milk pourers. 60%–75% union premium subsidy deducted conveniently from fortnightly milk bills.",
            "summary_kannada": "ಹಾಲು ಉತ್ಪಾದಕರ ಸಹಕಾರ ಸಂಘದ ಸದಸ್ಯರಿಗೆ ಶೇ. 60–75 ರಿಯಾಯಿತಿ ಪ್ರೀಮಿಯಂನಲ್ಲಿ ಜಾನುವಾರು ವಿಮೆ ಮತ್ತು ಯಶಸ್ವಿನಿ ಆರೋಗ್ಯ ಸುರಕ್ಷೆ.",
            "benefit_amount": "60%–75% Union Subsidy + ₹50,000 Cattle & Yashaswini Cover",
            "deadline_date": "20 Dec 2026",
            "deadline_timestamp": "2026-12-20T23:59:59",
            "urgency": "High",
            "authority": "KMF Nandini / District Milk Unions & Dept of Cooperation, Karnataka",
            "portal_url": "https://www.kmfnandini.coop/",
            "helpline": "1800-425-8030",
            "eligibility_rules": json.dumps([
                "Active milk-pouring member of a village Dairy Cooperative Society (DCS)",
                "Milch cow or buffalo aged 2–8 years with 12-digit Pashu Aadhaar tag",
                "60% subsidy for general members and 75% for SC/ST/marginal women dairy members"
            ]),
            "checklist_template": json.dumps(STANDARD_DOCS),
            "min_hectares": 0.0,
            "max_hectares": None,
            "requires_rtc_ownership": False,
            "eligible_ownership_types": ["sole_owner", "joint_family", "lease_tenant", "landless"],
            "benefit_per_hectare": None,
            "max_subsidy_hectares": 2.0,
            "subsidy_slabs": {"general": 60, "marginal": 75, "small": 75, "sc": 75, "st": 75, "max_grant_inr": 50000},
            "application_start_date": "2026-11-01",
            "application_end_date": "2026-12-20",
            "required_documents": [
                "KMF / DCS Farmer ID",
                "12-Digit Pashu Aadhaar Ear-Tag ID",
                "Aadhaar Card",
                "Milk Union Passbook",
                "Yashaswini Enrollment Form",
            ],
            "apply_url": "https://www.kmfnandini.coop/",
        },
        {
            "scheme_code": "central-pashu-aadhaar-renewal",
            "state": "All India",
            "category": "cow_insurance",
            "title": "12-Digit Pashu Aadhaar Ear-Tag & Cattle Insurance Policy Renewal Alert",
            "title_kannada": "12-ಅಂಕಿಯ ಪಶು ಆಧಾರ್ ಕಿವಿ ಟ್ಯಾಗ್ ಮತ್ತು ಹಸು ವಿಮೆ ನವೀಕರಣ ಎಚ್ಚರಿಕೆ",
            "summary": "Urgent renewal & Bharat Pashudhan 12-digit ear-tag verification alert. Un-tagged cattle or lapsed policies forfeit subsidized claim payouts. Book free Panchayat vet tagging & renew policy before deadline.",
            "summary_kannada": "12-ಅಂಕಿಯ ಪಶು ಆಧಾರ್ ಟ್ಯಾಗ್ ಪರಿಶೀಲನೆ ಮತ್ತು ವಿಮೆ ನವೀಕರಣದ ತುರ್ತು ಸೂಚನೆ. ತಪ್ಪದೆ ನವೀಕರಿಸಿ.",
            "benefit_amount": "Free 12-Digit Ear-Tag + 50%–85% Renewal Subsidy Continuity",
            "deadline_date": (now_ref + timedelta(days=4)).strftime("%d %b %Y"),
            "deadline_timestamp": (now_ref + timedelta(days=4)).strftime("%Y-%m-%dT23:59:59"),
            "urgency": "Urgent",
            "authority": "Bharat Pashudhan (NDDB / INAPH) & Local Veterinary Dispensary",
            "portal_url": "https://bharatpashudhan.nddb.coop/",
            "helpline": "1962",
            "eligibility_rules": json.dumps([
                "Mandatory 12-digit Bharat Pashudhan ear tag for all insured cows & buffaloes",
                "Policy renewal before lapse avoids fresh 15-day waiting period and vet inspection fee",
                "FMD & HS vaccination record linked on Pashu Aadhaar accelerates claim settlement"
            ]),
            "checklist_template": json.dumps(STANDARD_DOCS),
            "min_hectares": 0.0,
            "max_hectares": None,
            "requires_rtc_ownership": False,
            "eligible_ownership_types": ["sole_owner", "joint_family", "lease_tenant", "landless"],
            "benefit_per_hectare": None,
            "max_subsidy_hectares": 2.0,
            "subsidy_slabs": {"general": 70, "sc": 85, "st": 85, "max_grant_inr": 60000},
            "application_start_date": (now_ref - timedelta(days=10)).strftime("%Y-%m-%d"),
            "application_end_date": (now_ref + timedelta(days=4)).strftime("%Y-%m-%d"),
            "required_documents": [
                "12-Digit Pashu Aadhaar (Bharat Pashudhan Tag)",
                "Previous Cattle Insurance Policy",
                "Aadhaar Card",
                "Vet Vaccination / FMD Certificate",
            ],
            "apply_url": "https://bharatpashudhan.nddb.coop/",
        },
    ]

    existing_rows = db.query(models.Notification).all()

    def _find_all_matching(item):
        code = item["scheme_code"]
        keyword_map = {
            "central-icar-fellowship": "icar",
            "ka-pm-kusum": "kusum",
            "ka-pmksy": "pmksy",
            "central-pmfby": "pmfby",
            "ka-parihara": "parihara",
            "ka-raitha-siri": "raitha siri",
            "ka-krishi-bhagya": "krishi bhagya",
            "ka-ganga-kalyana": "ganga kalyana",
            "central-pm-kisan": "pm-kisan",
            "central-smam": "smam",
            "central-nlm-cattle-insurance": "national livestock mission",
            "ka-kmf-cattle-yashaswini": "yashaswini",
            "central-pashu-aadhaar-renewal": "pashu aadhaar",
        }
        kw = keyword_map.get(code, "")
        title_low = (item.get("title") or "").strip().lower()
        matches = []
        for row in existing_rows:
            if row.scheme_code == code:
                matches.append(row)
            elif kw and kw in (row.title or "").lower():
                matches.append(row)
            elif title_low and (row.title or "").strip().lower() == title_low:
                matches.append(row)
        return matches

    for notif in notifications_data:
        matches = _find_all_matching(notif)
        existing = None
        if matches:
            matches.sort(
                key=lambda r: ((r.application_end_date or ""), r.id or 0),
                reverse=True,
            )
            existing = matches[0]
            for dup in matches[1:]:
                # Repoint checklists/progress safely if needed, then remove duplicate row
                for chk in db.query(models.FarmerSchemeChecklist).filter(
                    models.FarmerSchemeChecklist.scheme_id == dup.id
                ).all():
                    conflict = db.query(models.FarmerSchemeChecklist).filter(
                        models.FarmerSchemeChecklist.farmer_id == chk.farmer_id,
                        models.FarmerSchemeChecklist.scheme_id == existing.id,
                    ).first()
                    if conflict:
                        db.delete(chk)
                    else:
                        chk.scheme_id = existing.id
                for prog in db.query(models.NotificationChecklistProgress).filter(
                    models.NotificationChecklistProgress.notification_id == dup.id
                ).all():
                    conflict = db.query(models.NotificationChecklistProgress).filter(
                        models.NotificationChecklistProgress.notification_id == existing.id,
                        models.NotificationChecklistProgress.user_id == prog.user_id,
                        models.NotificationChecklistProgress.doc_key == prog.doc_key,
                    ).first()
                    if conflict:
                        db.delete(prog)
                    else:
                        prog.notification_id = existing.id
                if dup in existing_rows:
                    existing_rows.remove(dup)
                db.delete(dup)
            db.flush()
        if existing is not None:
            # Preserve existing user read state while updating scheme & eligibility metadata
            for field in (
                "scheme_code",
                "state",
                "category",
                "title",
                "title_kannada",
                "summary",
                "summary_kannada",
                "benefit_amount",
                "deadline_date",
                "deadline_timestamp",
                "urgency",
                "authority",
                "portal_url",
                "helpline",
                "eligibility_rules",
                "checklist_template",
                "min_hectares",
                "max_hectares",
                "requires_rtc_ownership",
                "eligible_ownership_types",
                "benefit_per_hectare",
                "max_subsidy_hectares",
                "subsidy_slabs",
                "application_start_date",
                "application_end_date",
                "required_documents",
                "apply_url",
            ):
                setattr(existing, field, notif[field])
        else:
            n_obj = models.Notification(**notif)
            db.add(n_obj)
            db.flush()

            # Seed initial checklist progress for legacy /api/notifications endpoint
            for doc in STANDARD_DOCS:
                is_done = doc["key"] in ["aadhaar", "bhoomi_rtc"]
                prog = models.NotificationChecklistProgress(
                    notification_id=n_obj.id,
                    user_id=primary_user_id,
                    doc_key=doc["key"],
                    doc_name=doc["name"],
                    doc_name_kannada=doc["name_kannada"],
                    is_completed=is_done,
                )
                db.add(prog)

    db.commit()


def seed_farm_ledger(db):
    if db.query(models.FarmLedgerEntry).count() > 0:
        return
    primary_user_id = _get_seeded_primary_farmer_user_id(db)

    # Seed realistic 12-month ledger for a multi-crop farm in Karnataka (Shimoga / Hassan)
    # Growing Paddy (2 acres), Ginger (1 acre), Arecanut (2 acres) + Household Cashflow
    entries = [
        # January 2026
        {"entry_date": "2026-01-10", "crop_tag": "Paddy", "entry_type": "expense", "category": "cultivation", "sub_category": "Seeds & Nursery", "description": "High-yield Jaya & BPT-5204 certified paddy seeds", "amount": 4200.0, "notes": "Purchased from Raitha Samparka Kendra"},
        {"entry_date": "2026-01-18", "crop_tag": "Areca", "entry_type": "expense", "category": "irrigation", "sub_category": "Pump & Power", "description": "Drip emitter cleaning and 5HP pump starter repair", "amount": 3500.0, "notes": "Pre-summer irrigation maintenance"},
        {"entry_date": "2026-01-25", "crop_tag": "General/Household", "entry_type": "expense", "category": "household", "sub_category": "Family Living", "description": "Monthly grocery, milk, provisions & utility bill", "amount": 16500.0, "notes": "January household expenses"},
        {"entry_date": "2026-01-28", "crop_tag": "General/Household", "entry_type": "revenue", "category": "household", "sub_category": "Non-Farm Income", "description": "Dairy society milk payout & poultry egg sales", "amount": 22000.0, "notes": "Monthly dairy cooperative collection"},

        # February 2026
        {"entry_date": "2026-02-08", "crop_tag": "Paddy", "entry_type": "expense", "category": "cultivation", "sub_category": "Fertilizers", "description": "DAP (2 bags), Urea (3 bags) and Zinc Sulphate", "amount": 6800.0, "notes": "Primary basal fertilizer application"},
        {"entry_date": "2026-02-15", "crop_tag": "Paddy", "entry_type": "expense", "category": "cultivation", "sub_category": "Labor & Weeding", "description": "Manual weeding and bund dressing (6 laborers x 2 days)", "amount": 7200.0, "notes": "Hired farm workers"},
        {"entry_date": "2026-02-22", "crop_tag": "General/Household", "entry_type": "expense", "category": "household", "sub_category": "Family Living", "description": "Children school fees and medical checkup", "amount": 14500.0, "notes": "February household outlay"},
        {"entry_date": "2026-02-28", "crop_tag": "General/Household", "entry_type": "revenue", "category": "household", "sub_category": "Non-Farm Income", "description": "Monthly dairy milk collection proceeds", "amount": 21500.0, "notes": "Nandini society credit"},

        # March 2026
        {"entry_date": "2026-03-05", "crop_tag": "Ginger", "entry_type": "expense", "category": "cultivation", "sub_category": "Land Prep", "description": "Deep tractor ploughing and raised bed forming (1 Acre)", "amount": 8500.0, "notes": "Pre-planting Ginger land preparation"},
        {"entry_date": "2026-03-14", "crop_tag": "Paddy", "entry_type": "expense", "category": "irrigation", "sub_category": "Canal & Pumping", "description": "Diesel generator pumping during canal maintenance", "amount": 4800.0, "notes": "Critical flowering irrigation"},
        {"entry_date": "2026-03-22", "crop_tag": "Areca", "entry_type": "expense", "category": "cultivation", "sub_category": "Manure", "description": "Compost farmyard manure (4 tractor loads) for areca palms", "amount": 14000.0, "notes": "Annual organic nourishment"},
        {"entry_date": "2026-03-28", "crop_tag": "General/Household", "entry_type": "expense", "category": "household", "sub_category": "Family Living", "description": "Monthly living expenses and festival celebrations", "amount": 18000.0, "notes": "Ugadi festival & groceries"},
        {"entry_date": "2026-03-30", "crop_tag": "General/Household", "entry_type": "revenue", "category": "household", "sub_category": "Non-Farm Income", "description": "Dairy society milk payout", "amount": 23200.0, "notes": "March milk proceeds"},

        # April 2026
        {"entry_date": "2026-04-10", "crop_tag": "Ginger", "entry_type": "expense", "category": "cultivation", "sub_category": "Seed Rhizomes", "description": "Disease-free Maran/Rio-de-Janeiro ginger seed rhizomes (7 quintals)", "amount": 28000.0, "notes": "Certified seed rhizomes from Hassan growers"},
        {"entry_date": "2026-04-18", "crop_tag": "Paddy", "entry_type": "expense", "category": "harvest", "sub_category": "Combine Harvester", "description": "Custom combine harvester machine rental (2 acres)", "amount": 9000.0, "notes": "Summer crop mechanized harvest"},
        {"entry_date": "2026-04-20", "crop_tag": "Paddy", "entry_type": "expense", "category": "harvest", "sub_category": "Threshing & Transport", "description": "Gunny bags, tractor trolley haulage to Shimoga APMC", "amount": 4500.0, "notes": "Post-harvest transport"},
        {"entry_date": "2026-04-24", "crop_tag": "Paddy", "entry_type": "revenue", "category": "crop_sales", "sub_category": "APMC Sale", "description": "Sale of 48 quintals Grade-A Paddy @ ₹2,350/quintal", "amount": 112800.0, "notes": "Sold at Shimoga APMC mandi auction"},
        {"entry_date": "2026-04-28", "crop_tag": "General/Household", "entry_type": "expense", "category": "household", "sub_category": "Family Living", "description": "Family household provisions", "amount": 15000.0, "notes": "April living costs"},
        {"entry_date": "2026-04-30", "crop_tag": "General/Household", "entry_type": "revenue", "category": "household", "sub_category": "Non-Farm Income", "description": "Dairy society milk collection", "amount": 22400.0, "notes": "Monthly milk yield"},

        # May 2026
        {"entry_date": "2026-05-08", "crop_tag": "Ginger", "entry_type": "expense", "category": "cultivation", "sub_category": "Planting Labor", "description": "Seed rhizome treating and planting labour (12 work-days)", "amount": 9600.0, "notes": "Trichoderma bio-fungicide treatment"},
        {"entry_date": "2026-05-18", "crop_tag": "Areca", "entry_type": "expense", "category": "cultivation", "sub_category": "Bordeaux Spray", "description": "Copper sulphate + lime Bordeaux mixture for Koleroga prevention", "amount": 7800.0, "notes": "Pre-monsoon rot preventative spray"},
        {"entry_date": "2026-05-25", "crop_tag": "General/Household", "entry_type": "expense", "category": "household", "sub_category": "Family Living", "description": "Monthly family groceries and clothing", "amount": 16000.0, "notes": "May household expense"},
        {"entry_date": "2026-05-30", "crop_tag": "General/Household", "entry_type": "revenue", "category": "household", "sub_category": "Non-Farm Income", "description": "Dairy society milk proceeds", "amount": 21800.0, "notes": "Nandini milk payment"},

        # June 2026
        {"entry_date": "2026-06-12", "crop_tag": "Ginger", "entry_type": "expense", "category": "cultivation", "sub_category": "Mulching & Weeding", "description": "Green leaf mulching (first split) and manual weeding", "amount": 6200.0, "notes": "Crucial monsoon weed suppression"},
        {"entry_date": "2026-06-20", "crop_tag": "Areca", "entry_type": "expense", "category": "irrigation", "sub_category": "Drainage Trenches", "description": "Clearing inter-row rainwater drainage trenches", "amount": 4200.0, "notes": "Prevent waterlogging during heavy downpours"},
        {"entry_date": "2026-06-28", "crop_tag": "General/Household", "entry_type": "expense", "category": "household", "sub_category": "Family Living", "description": "School reopening books & uniform expenses", "amount": 19500.0, "notes": "Education and home grocery"},
        {"entry_date": "2026-06-30", "crop_tag": "General/Household", "entry_type": "revenue", "category": "household", "sub_category": "Non-Farm Income", "description": "Dairy society milk collection", "amount": 23000.0, "notes": "June dairy receipt"},

        # July 2026
        {"entry_date": "2026-07-10", "crop_tag": "Ginger", "entry_type": "expense", "category": "cultivation", "sub_category": "Bio-Fertilizer", "description": "Pseudomonas fluorescens & neem cake application", "amount": 5400.0, "notes": "Soil-borne bacterial wilt barrier"},
        {"entry_date": "2026-07-16", "crop_tag": "Areca", "entry_type": "expense", "category": "cultivation", "sub_category": "Second Spraying", "description": "Second round Bordeaux spraying on arecanut bunches", "amount": 8200.0, "notes": "Peak monsoon rot protection"},
        {"entry_date": "2026-07-28", "crop_tag": "General/Household", "entry_type": "expense", "category": "household", "sub_category": "Family Living", "description": "Monthly living expenses", "amount": 15500.0, "notes": "July provisions"},
        {"entry_date": "2026-07-31", "crop_tag": "General/Household", "entry_type": "revenue", "category": "household", "sub_category": "Non-Farm Income", "description": "Dairy milk payout", "amount": 22600.0, "notes": "Monthly milk income"},

        # August 2026
        {"entry_date": "2026-08-12", "crop_tag": "Ginger", "entry_type": "expense", "category": "cultivation", "sub_category": "Earthing Up", "description": "Second mulching and earthing up around ginger rhizomes", "amount": 7500.0, "notes": "Ensures rhizome expansion"},
        {"entry_date": "2026-08-20", "crop_tag": "Areca", "entry_type": "expense", "category": "cultivation", "sub_category": "Micronutrients", "description": "Borax and Zinc sulphate soil booster around palm root-zone", "amount": 4800.0, "notes": "Nut-dropping control"},
        {"entry_date": "2026-08-28", "crop_tag": "General/Household", "entry_type": "expense", "category": "household", "sub_category": "Family Living", "description": "Household expenses & festival preparation", "amount": 17200.0, "notes": "Gowri-Ganesha festival purchases"},
        {"entry_date": "2026-08-31", "crop_tag": "General/Household", "entry_type": "revenue", "category": "household", "sub_category": "Non-Farm Income", "description": "Dairy milk proceeds", "amount": 23500.0, "notes": "August milk proceeds"},

        # September 2026
        {"entry_date": "2026-09-08", "crop_tag": "Paddy", "entry_type": "expense", "category": "cultivation", "sub_category": "Kharif Inputs", "description": "Kharif paddy seed treatment & seedling nursery prep", "amount": 3800.0, "notes": "Short-duration autumn crop"},
        {"entry_date": "2026-09-18", "crop_tag": "Ginger", "entry_type": "expense", "category": "irrigation", "sub_category": "Micro-Sprinklers", "description": "Micro-sprinkler valve overhaul & filter flushing", "amount": 3200.0, "notes": "Post-monsoon dry spell preparation"},
        {"entry_date": "2026-09-28", "crop_tag": "General/Household", "entry_type": "expense", "category": "household", "sub_category": "Family Living", "description": "Monthly family groceries", "amount": 15800.0, "notes": "September living expenses"},
        {"entry_date": "2026-09-30", "crop_tag": "General/Household", "entry_type": "revenue", "category": "household", "sub_category": "Non-Farm Income", "description": "Dairy society milk collection", "amount": 22800.0, "notes": "September milk payout"},

        # October 2026
        {"entry_date": "2026-10-10", "crop_tag": "Areca", "entry_type": "expense", "category": "harvest", "sub_category": "Tree Climbing Labor", "description": "Skilled tree climbers for first harvest round (Chali & tender)", "amount": 16000.0, "notes": "4 climbers x 4 days"},
        {"entry_date": "2026-10-18", "crop_tag": "Areca", "entry_type": "expense", "category": "harvest", "sub_category": "De-husking & Drying", "description": "Manual de-husking labor, drying yard mats, sulfur chamber", "amount": 11500.0, "notes": "Initial drying processing"},
        {"entry_date": "2026-10-25", "crop_tag": "General/Household", "entry_type": "expense", "category": "household", "sub_category": "Family Living", "description": "Deepavali festival celebrations & family shopping", "amount": 21000.0, "notes": "Annual festival expenditure"},
        {"entry_date": "2026-10-30", "crop_tag": "General/Household", "entry_type": "revenue", "category": "household", "sub_category": "Non-Farm Income", "description": "Dairy society milk payout", "amount": 23100.0, "notes": "October milk receipts"},

        # November 2026
        {"entry_date": "2026-11-05", "crop_tag": "Areca", "entry_type": "expense", "category": "harvest", "sub_category": "Second Harvesting", "description": "Second harvest climbing, sorting and bagging", "amount": 14500.0, "notes": "Final bunch clearance"},
        {"entry_date": "2026-11-15", "crop_tag": "Areca", "entry_type": "revenue", "category": "crop_sales", "sub_category": "APMC Sale", "description": "Sale of 18 quintals White Chali Arecanut @ ₹45,200/quintal", "amount": 813600.0, "notes": "Sold at Sirsi & Shivamogga APMC auction"},
        {"entry_date": "2026-11-20", "crop_tag": "Ginger", "entry_type": "expense", "category": "harvest", "sub_category": "Digging Labor", "description": "Manual rhizome digging and sorting labor (10 laborers)", "amount": 12000.0, "notes": "Ginger maturity harvesting"},
        {"entry_date": "2026-11-24", "crop_tag": "Ginger", "entry_type": "revenue", "category": "crop_sales", "sub_category": "Mandi Sale", "description": "Sale of 85 quintals Fresh Green Ginger @ ₹5,100/quintal", "amount": 433500.0, "notes": "Sold directly to wholesale vegetable traders"},
        {"entry_date": "2026-11-26", "crop_tag": "General/Household", "entry_type": "expense", "category": "household", "sub_category": "Family Living", "description": "Monthly household grocery and provisions", "amount": 16000.0, "notes": "November living costs"},
        {"entry_date": "2026-11-28", "crop_tag": "General/Household", "entry_type": "revenue", "category": "household", "sub_category": "Non-Farm Income", "description": "Dairy society milk collection", "amount": 24000.0, "notes": "November milk yield"},
    ]

    for e in entries:
        db.add(models.FarmLedgerEntry(user_id=primary_user_id, **e))

    db.commit()


def seed_alternative_crop_benchmarks(db):
    existing_names = {
        row[0] for row in db.query(models.AlternativeCropBenchmark.crop_name).all()
    }

    benchmarks = [
        {
            "crop_name": "Ginger (Maran)",
            "crop_kannada": "ಶುಂಠಿ (ಮಾರಾನ್ ತಳಿ)",
            "suitable_soil_types": json.dumps(["Red Sandy Loam", "Laterite Soil", "Clay Loam"]),
            "min_temp_c": 18.0,
            "max_temp_c": 35.0,
            "water_demand_level": "Medium-High",
            "water_requirement_mm": "1200 - 1500 mm",
            "growth_duration_days": 240,
            "avg_cost_per_acre": 85000.0,
            "avg_yield_per_acre": "80 - 100 Quintals",
            "avg_gross_revenue_per_acre": 420000.0,
            "avg_net_profit_per_acre": 335000.0,
            "profit_ratio": 3.94,
            "roi_percent": 394.0,
            "risk_factor": "Medium (Rhizome Rot)",
            "advantages": "Exceptional ROI in shaded/intercropped groves; high mandi export liquidity."
        },
        {
            "crop_name": "Maize / Sweet Corn (Hybrid)",
            "crop_kannada": "ಮುಸುಕಿನ ಜೋಳ (ಹೈಬ್ರಿಡ್)",
            "suitable_soil_types": json.dumps(["Red Sandy Loam", "Black Cotton Soil", "Alluvial Soil"]),
            "min_temp_c": 18.0,
            "max_temp_c": 38.0,
            "water_demand_level": "Medium-Low",
            "water_requirement_mm": "500 - 650 mm",
            "growth_duration_days": 105,
            "avg_cost_per_acre": 24000.0,
            "avg_yield_per_acre": "32 - 38 Quintals",
            "avg_gross_revenue_per_acre": 78000.0,
            "avg_net_profit_per_acre": 54000.0,
            "profit_ratio": 2.25,
            "roi_percent": 225.0,
            "risk_factor": "Low (Fall Armyworm manageable)",
            "advantages": "Very short turnaround (100 days), low water requirement, assured MSP procurement."
        },
        {
            "crop_name": "Black Pepper (Panniyur-1)",
            "crop_kannada": "ಕಾಳುಮೆಣಸು (ಪನ್ನಿಯೂರು-1)",
            "suitable_soil_types": json.dumps(["Laterite Soil", "Red Sandy Loam"]),
            "min_temp_c": 16.0,
            "max_temp_c": 36.0,
            "water_demand_level": "Medium",
            "water_requirement_mm": "1500 - 2000 mm",
            "growth_duration_days": 365,
            "avg_cost_per_acre": 32000.0,
            "avg_yield_per_acre": "6 - 8 Quintals (Dry)",
            "avg_gross_revenue_per_acre": 360000.0,
            "avg_net_profit_per_acre": 328000.0,
            "profit_ratio": 10.25,
            "roi_percent": 1025.0,
            "risk_factor": "Medium (Quick Wilt)",
            "advantages": "Zero extra land footprint when trailed on Arecanut/Silver Oak trunks; premium global value."
        },
        {
            "crop_name": "Pigeon Pea / Tur Dal (BRG-4)",
            "crop_kannada": "ತೊಗರಿ ಬೇಳೆ (ಬಿಆರ್‌ಜಿ-4)",
            "suitable_soil_types": json.dumps(["Black Cotton Soil", "Red Sandy Loam", "Alluvial Soil"]),
            "min_temp_c": 16.0,
            "max_temp_c": 38.0,
            "water_demand_level": "Low (Drought Tolerant)",
            "water_requirement_mm": "400 - 550 mm",
            "growth_duration_days": 140,
            "avg_cost_per_acre": 16000.0,
            "avg_yield_per_acre": "10 - 12 Quintals",
            "avg_gross_revenue_per_acre": 78000.0,
            "avg_net_profit_per_acre": 62000.0,
            "profit_ratio": 3.88,
            "roi_percent": 388.0,
            "risk_factor": "Low",
            "advantages": "Fixes 40kg nitrogen/acre in soil naturally; thrives in semi-arid and low-rainfall spells."
        },
        {
            "crop_name": "Paddy (Semi-Dwarf BPT-5204)",
            "crop_kannada": "ಭತ್ತ (ಬಿಪಿಟಿ ಸೋನಾ ಮಸೂರಿ)",
            "suitable_soil_types": json.dumps(["Clay Loam", "Alluvial Soil", "Red Sandy Loam"]),
            "min_temp_c": 20.0,
            "max_temp_c": 36.0,
            "water_demand_level": "High (Flooded / AWD)",
            "water_requirement_mm": "1100 - 1400 mm",
            "growth_duration_days": 135,
            "avg_cost_per_acre": 28000.0,
            "avg_yield_per_acre": "24 - 28 Quintals",
            "avg_gross_revenue_per_acre": 62000.0,
            "avg_net_profit_per_acre": 34000.0,
            "profit_ratio": 1.21,
            "roi_percent": 121.0,
            "risk_factor": "Low-Medium (Blast & Stem Borer)",
            "advantages": "Staple food security, reliable local APMC procurement and straw byproduct for cattle feed."
        },
        {
            "crop_name": "Areca Nut (Chali Variety)",
            "crop_kannada": "ಅಡಿಕೆ (ಚಾಲಿ ತಳಿ)",
            "suitable_soil_types": json.dumps(["Laterite Soil", "Red Sandy Loam", "Clay Loam"]),
            "min_temp_c": 15.0,
            "max_temp_c": 37.0,
            "water_demand_level": "High (Regular Irrigation)",
            "water_requirement_mm": "1800 - 2400 mm",
            "growth_duration_days": 365,
            "avg_cost_per_acre": 68000.0,
            "avg_yield_per_acre": "14 - 18 Quintals",
            "avg_gross_revenue_per_acre": 680000.0,
            "avg_net_profit_per_acre": 612000.0,
            "profit_ratio": 9.0,
            "roi_percent": 900.0,
            "risk_factor": "Medium (Koleroga & Yellow Leaf Disease)",
            "advantages": "Perennial high-cash yield spanning 25+ productive years; strong cooperative auction support."
        },
        {
            "crop_name": "Sugarcane (Co-86032 / Co-0238)",
            "crop_kannada": "ಕಬ್ಬು (Co-86032)",
            "suitable_soil_types": json.dumps(["Black Cotton Soil", "Alluvial Soil", "Clay Loam", "Red Sandy Loam"]),
            "min_temp_c": 20.0,
            "max_temp_c": 40.0,
            "water_demand_level": "High (Drip Recommended)",
            "water_requirement_mm": "1500 - 2200 mm",
            "growth_duration_days": 360,
            "avg_cost_per_acre": 62000.0,
            "avg_yield_per_acre": "45 - 55 Tonnes",
            "avg_gross_revenue_per_acre": 170000.0,
            "avg_net_profit_per_acre": 108000.0,
            "profit_ratio": 1.74,
            "roi_percent": 174.0,
            "risk_factor": "Low-Medium (Red Rot & Shoot Borer)",
            "advantages": "Assured FRP/SAP mill payout per tonne plus ratoon crop savings and jaggery/bagasse value."
        },
        {
            "crop_name": "Tomato (Arka Rakshak Hybrid)",
            "crop_kannada": "ಟೊಮ್ಯಾಟೋ (ಹೈಬ್ರಿಡ್)",
            "suitable_soil_types": json.dumps(["Red Sandy Loam", "Alluvial Soil", "Clay Loam"]),
            "min_temp_c": 16.0,
            "max_temp_c": 34.0,
            "water_demand_level": "Medium (Drip + Mulch)",
            "water_requirement_mm": "600 - 800 mm",
            "growth_duration_days": 115,
            "avg_cost_per_acre": 55000.0,
            "avg_yield_per_acre": "180 - 220 Quintals",
            "avg_gross_revenue_per_acre": 220000.0,
            "avg_net_profit_per_acre": 165000.0,
            "profit_ratio": 3.0,
            "roi_percent": 300.0,
            "risk_factor": "Medium-High (Late Blight & Price Volatility)",
            "advantages": "Rapid 115-day cashflow; triple-disease resistant hybrids cut spray costs by 35%."
        },
        {
            "crop_name": "Onion (Bhima Shakti / Red)",
            "crop_kannada": "ಈರುಳ್ಳಿ (ಕೆಂಪು)",
            "suitable_soil_types": json.dumps(["Red Sandy Loam", "Black Cotton Soil", "Alluvial Soil"]),
            "min_temp_c": 15.0,
            "max_temp_c": 35.0,
            "water_demand_level": "Medium",
            "water_requirement_mm": "550 - 700 mm",
            "growth_duration_days": 125,
            "avg_cost_per_acre": 38000.0,
            "avg_yield_per_acre": "90 - 110 Quintals",
            "avg_gross_revenue_per_acre": 145000.0,
            "avg_net_profit_per_acre": 107000.0,
            "profit_ratio": 2.82,
            "roi_percent": 282.0,
            "risk_factor": "Medium (Purple Blotch & Storage Rot)",
            "advantages": "Strong Aug–Oct arbitrage when cured Rabi bulbs are held in ventilated chawls."
        },
        {
            "crop_name": "Banana (Yelakki / Grand Naine)",
            "crop_kannada": "ಬಾಳೆ (ಏಲಕ್ಕಿ / ಜಿ-9)",
            "suitable_soil_types": json.dumps(["Alluvial Soil", "Clay Loam", "Red Sandy Loam"]),
            "min_temp_c": 18.0,
            "max_temp_c": 38.0,
            "water_demand_level": "High (Drip Fertigation)",
            "water_requirement_mm": "1600 - 2000 mm",
            "growth_duration_days": 330,
            "avg_cost_per_acre": 95000.0,
            "avg_yield_per_acre": "260 - 300 Quintals",
            "avg_gross_revenue_per_acre": 310000.0,
            "avg_net_profit_per_acre": 215000.0,
            "profit_ratio": 2.26,
            "roi_percent": 226.0,
            "risk_factor": "Medium (Sigatoka & Panama Wilt)",
            "advantages": "Year-round festival demand; tissue-culture plants synchronize bunch harvest & ratoon crop."
        },
        {
            "crop_name": "Mango (Alphonso / Totapuri)",
            "crop_kannada": "ಮಾವು (ಆಲ್ಫೋನ್ಸೊ / ತೋತಾಪುರಿ)",
            "suitable_soil_types": json.dumps(["Red Sandy Loam", "Laterite Soil", "Alluvial Soil"]),
            "min_temp_c": 16.0,
            "max_temp_c": 40.0,
            "water_demand_level": "Low-Medium",
            "water_requirement_mm": "750 - 1100 mm",
            "growth_duration_days": 365,
            "avg_cost_per_acre": 42000.0,
            "avg_yield_per_acre": "40 - 55 Quintals",
            "avg_gross_revenue_per_acre": 195000.0,
            "avg_net_profit_per_acre": 153000.0,
            "profit_ratio": 3.64,
            "roi_percent": 364.0,
            "risk_factor": "Medium (Anthracnose & Hopper)",
            "advantages": "Drought-hardy perennial orchard with high export & aseptic pulp processing demand."
        },
        {
            "crop_name": "Groundnut (TMV-2 / G-20)",
            "crop_kannada": "ಶೇಂಗಾ / ನೆಲಗಡಲೆ",
            "suitable_soil_types": json.dumps(["Red Sandy Loam", "Alluvial Soil"]),
            "min_temp_c": 20.0,
            "max_temp_c": 38.0,
            "water_demand_level": "Low-Medium",
            "water_requirement_mm": "450 - 600 mm",
            "growth_duration_days": 110,
            "avg_cost_per_acre": 22000.0,
            "avg_yield_per_acre": "10 - 13 Quintals",
            "avg_gross_revenue_per_acre": 74000.0,
            "avg_net_profit_per_acre": 52000.0,
            "profit_ratio": 2.36,
            "roi_percent": 236.0,
            "risk_factor": "Low-Medium (Tikka Leaf Spot)",
            "advantages": "Short 110-day oilseed enriching soil nitrogen; high cold-pressed oil & cattle-cake demand."
        },
        {
            "crop_name": "Cotton (Bt Kapas High-Density)",
            "crop_kannada": "ಹತ್ತಿ (ಬಿಟಿ ಕಪಾಸ್)",
            "suitable_soil_types": json.dumps(["Black Cotton Soil", "Clay Loam", "Red Sandy Loam"]),
            "min_temp_c": 20.0,
            "max_temp_c": 42.0,
            "water_demand_level": "Medium-Low",
            "water_requirement_mm": "600 - 850 mm",
            "growth_duration_days": 165,
            "avg_cost_per_acre": 28000.0,
            "avg_yield_per_acre": "11 - 14 Quintals",
            "avg_gross_revenue_per_acre": 88000.0,
            "avg_net_profit_per_acre": 60000.0,
            "profit_ratio": 2.14,
            "roi_percent": 214.0,
            "risk_factor": "Medium (Pink Bollworm & Whitefly)",
            "advantages": "Thrives in deep Black Cotton Soil with MSP support and high-protein cottonseed cake."
        },
    ]

    for b in benchmarks:
        if b["crop_name"] not in existing_names:
            db.add(models.AlternativeCropBenchmark(**b))

    db.commit()


# ============================================================================
# SPRINT 5 SEED FUNCTIONS (HELP DIRECTORY, VET DOCTORS, CATTLE & LIVESTOCK/PETS)
# ============================================================================

def seed_service_contacts(db):
    if db.query(models.ServiceContact).count() == 0:
        contacts = [
            # 1. Agriculture Product Merchants & Buyers
            {
                "name": "Malnad Arecanut & Pepper Traders",
                "category": "Agriculture Product Merchants & Buyers",
                "phone": "+91 94481 24510",
                "location": "APMC Yard, Shivamogga",
                "notes": "Direct farm-gate procurement of Chali & Red arecanut, black pepper, and dry ginger with spot weighing.",
            },
            {
                "name": "Sri Basaveshwara Grain & Maize Buyers",
                "category": "Agriculture Product Merchants & Buyers",
                "phone": "+91 98452 67321",
                "location": "Davanagere APMC Road, Davanagere",
                "notes": "Bulk buyers of paddy, hybrid maize, and tur dal; arranges lorry pickup for orders above 30 quintals.",
            },
            # 2. Agricultural Machineries (Tractors, Harvesters, Tree Cutters)
            {
                "name": "Cauvery Custom Hiring & Combine Harvesters",
                "category": "Agricultural Machineries (Tractors, Harvesters, Tree Cutters)",
                "phone": "+91 99002 45198",
                "location": "Mandya – Maddur Main Road, Mandya",
                "notes": "4WD tractors with rotavator, chain-type paddy combine harvesters, and laser land levelers on hourly rental.",
            },
            {
                "name": "Sharavathi Tree Cutters & Farm Machinery Rental",
                "category": "Agricultural Machineries (Tractors, Harvesters, Tree Cutters)",
                "phone": "+91 94495 11284",
                "location": "Sagara, Shivamogga",
                "notes": "Stihl chainsaws, brush cutters, mini power tillers, and telescopic areca/coconut tree pruners.",
            },
            # 3. Pesticide Sprayermen
            {
                "name": "Nagaraj Malnad Areca & Pepper Spraying Team",
                "category": "Pesticide Sprayermen",
                "phone": "+91 97412 88904",
                "location": "Sirsi, Uttara Kannada",
                "notes": "Trained climbers & carbon-fiber pole sprayers for Bordeaux mixture spraying on tall arecanut palms.",
            },
            {
                "name": "Kaveri Agri Drone & Power Sprayer Services",
                "category": "Pesticide Sprayermen",
                "phone": "+91 96118 34092",
                "location": "Channarayapatna, Hassan",
                "notes": "DGCA-certified agri spraying drones (10L payload) and tractor-mounted boom sprayers for paddy and maize.",
            },
            # 4. Farm Work Contractors
            {
                "name": "Manjunatha Rural Farm Labour Group",
                "category": "Farm Work Contractors",
                "phone": "+91 99804 55312",
                "location": "Holenarasipura, Hassan",
                "notes": "15-member experienced team for paddy transplanting, ginger bed preparation, weeding, and harvest bagging.",
            },
            {
                "name": "Tungabhadra Plantation & Trenching Contractors",
                "category": "Farm Work Contractors",
                "phone": "+91 94483 77620",
                "location": "Koppa, Chikkamagaluru",
                "notes": "Contract teams for coconut/arecanut harvesting, bund repair, and monsoon drainage trench cleaning.",
            },
            # 5. Tree Planting Sketchers
            {
                "name": "Harish Layout & Pit Marking Specialist",
                "category": "Tree Planting Sketchers",
                "phone": "+91 98807 61423",
                "location": "Tiptur, Tumakuru",
                "notes": "Precision geometric row/square/triangular layout sketching for coconut, arecanut, mango, and silver oak.",
            },
            {
                "name": "Sahyadri Horticulture Survey & Sketchers",
                "category": "Tree Planting Sketchers",
                "phone": "+91 94809 32145",
                "location": "Puttur, Dakshina Kannada",
                "notes": "Contour-line marking on sloped Malnad estates for intercropping cocoa, pepper, and banana.",
            },
            # 6. Machine & Pump Set Mechanics
            {
                "name": "Ravi Submersible & Borewell Pump Works",
                "category": "Machine & Pump Set Mechanics",
                "phone": "+91 98441 90345",
                "location": "Tumakuru – Gubbi Gate, Tumakuru",
                "notes": "Motor rewinding, 5HP–15HP submersible pump lifting, bush/bearing overhaul, and Kirloskar diesel pump repair.",
            },
            {
                "name": "Vijayanagara Power Tiller & Chaff Cutter Garage",
                "category": "Machine & Pump Set Mechanics",
                "phone": "+91 99456 28710",
                "location": "Ranebennur, Haveri",
                "notes": "On-farm breakdown service for VST/Kubota power tillers, sprayers, brush cutters, and dairy chaff cutters.",
            },
            # 7. Electricians
            {
                "name": "Prakash Agri Starter & 3-Phase Line Electrician",
                "category": "Electricians",
                "phone": "+91 94489 65230",
                "location": "Kolar Town, Kolar",
                "notes": "Auto-starter panels, dry-run preventer relays, capacitor bank setup, and solar pump DC/AC wiring.",
            },
            {
                "name": "Mahesh Rural Motor & Shed Electricals",
                "category": "Electricians",
                "phone": "+91 98863 41209",
                "location": "Nanjangud, Mysuru",
                "notes": "Dairy shed lighting, electric milking machine earthing, and borewell phase-failure protector installation.",
            },
            # 8. Carpenters
            {
                "name": "Vishwakarma Agri Cart & Wooden Tool Works",
                "category": "Carpenters",
                "phone": "+91 97405 19822",
                "location": "Belagavi – Gokak Road, Belagavi",
                "notes": "Bullock cart wheel repair, wooden plough yokes, cattle manger troughs, and farm shed timber roofing.",
            },
            {
                "name": "Ganesh Timber & Farm Gate Carpentry",
                "category": "Carpenters",
                "phone": "+91 94492 38411",
                "location": "Thirthahalli, Shivamogga",
                "notes": "Custom drying-yard wooden racks, pepper ladder fabrication, and cattle shed partition doors.",
            },
            # 9. Pipe Connections & Water Jet Mounters
            {
                "name": "Kaveri Drip, Sprinkler & HDPE Pipeline Fitters",
                "category": "Pipe Connections & Water Jet Mounters",
                "phone": "+91 99164 70831",
                "location": "Arsikere, Hassan",
                "notes": "HDPE butt-fusion jointing, borewell column pipe lowering, venturi fertilizer injectors, and sprinkler jets.",
            },
            {
                "name": "Suhas Borewell Jet & Sub-Main Plumbing",
                "category": "Pipe Connections & Water Jet Mounters",
                "phone": "+91 98457 82340",
                "location": "Chikkaballapur",
                "notes": "High-pressure water jet mounters for areca/banana irrigation, filter cleaning, and air-release valves.",
            },
            # 10. Agricultural Products Shop Owners
            {
                "name": "Raitha Mitra Seeds, Fertilizers & Agro Centre",
                "category": "Agricultural Products Shop Owners",
                "phone": "+91 94480 99415",
                "location": "Near KSRTC Stand, Hassan",
                "notes": "Licensed dealer for IFFCO/MCF fertilizers, certified paddy & maize seeds, micronutrients, and bio-fungicides.",
            },
            {
                "name": "Annapoorneshwari Agro Inputs & Cattle Feed Depot",
                "category": "Agricultural Products Shop Owners",
                "phone": "+91 98802 14567",
                "location": "APMC Link Road, Hubballi",
                "notes": "Nandini Gold cattle feed, mineral mixtures, drip spares, tarpaulins, and knapsack battery sprayers.",
            },
        ]

        for c in contacts:
            db.add(models.ServiceContact(**c))
        db.commit()

    # Seed verified Karnataka Agronomists & Crop Specialists idempotently
    seed_crop_specialized_agronomists(db)


def seed_crop_specialized_agronomists(db):
    """
    Idempotently seed & enrich verified crop-specialized agronomists across domains
    (pulses, spices, plantation, horticulture, cereals) and Karnataka districts
    (Bengaluru, Mysuru, Tumakuru, Shivamogga, Mandya, Davanagere, Belagavi).
    """
    agronomist_specs = [
        {
            "name": "Dr. Raghavendra Bhat",
            "category": "Agronomist",
            "phone": "+91 94481 73210",
            "whatsapp_number": "919448173210",
            "location": "Sagara / Shivamogga",
            "specialization": "Areca Nut, Pepper, Ginger & Malnad Soil Health",
            "qualification_or_reg": "Ph.D. Agronomy (UAHS Shivamogga) · KVK Advisor",
            "notes": "Advises on Koleroga (Mahali) prevention, Bordeaux mixture preparation, ginger rhizome rot management, and lateritic soil pH correction.",
            "crop_domains": ["plantation", "spices"],
            "specific_crops": ["Areca Nut", "Black Pepper", "Ginger", "Cardamom"],
            "languages": ["kn", "en"],
            "verification_status": "approved",
            "is_verified": True,
            "verified_by_admin": "Platform Admin",
        },
        {
            "name": "Dr. Kavitha Gowda",
            "category": "Agronomist",
            "phone": "+91 98454 61920",
            "whatsapp_number": "919845461920",
            "location": "Mandya",
            "specialization": "Paddy, Sugarcane & Cauvery Basin Soil Nutrient Management",
            "qualification_or_reg": "M.Sc. Soil Science (UAS Bengaluru) · VC Farm Specialist",
            "notes": "Specialist in paddy blast & BPH control, Soil Health Card NPK calibration, zinc/boron correction, and sugarcane trash mulching.",
            "crop_domains": ["cereals", "plantation"],
            "specific_crops": ["Paddy", "Sugarcane", "Ragi"],
            "languages": ["kn", "en"],
            "verification_status": "approved",
            "is_verified": True,
            "verified_by_admin": "Platform Admin",
        },
        {
            "name": "Prof. Mallikarjuna Swamy",
            "category": "Agronomist",
            "phone": "+91 99005 48231",
            "whatsapp_number": "919900548231",
            "location": "Mysuru",
            "specialization": "Plant Pathology, Ginger, Banana & Integrated Pest Control",
            "qualification_or_reg": "M.Sc. Plant Pathology (KVK Suttur, Mysuru)",
            "notes": "Field diagnosis of fungal leaf spots, bacterial wilt in ginger/banana, Trichoderma bio-enrichment, and safe pre-harvest intervals.",
            "crop_domains": ["spices", "horticulture"],
            "specific_crops": ["Ginger", "Turmeric", "Banana", "Tomato", "Onion"],
            "languages": ["kn", "en"],
            "verification_status": "approved",
            "is_verified": True,
            "verified_by_admin": "Platform Admin",
        },
        {
            "name": "Smt. Rajeshwari Patil",
            "category": "Agronomist",
            "phone": "+91 94489 55104",
            "whatsapp_number": "919448955104",
            "location": "Davanagere",
            "specialization": "Corn (Maize), Paddy & Drip Fertigation Scheduling",
            "qualification_or_reg": "B.Sc. (Agri) · Dept. of Agriculture Extension Officer (KA-AG-418)",
            "notes": "Guides Fall Armyworm IPM in maize, hybrid seed selection, DSR paddy weed management, and balanced fertigation schedules.",
            "crop_domains": ["cereals", "oilseeds"],
            "specific_crops": ["Maize", "Paddy", "Groundnut"],
            "languages": ["kn", "en"],
            "verification_status": "approved",
            "is_verified": True,
            "verified_by_admin": "Platform Admin",
        },
        {
            "name": "Dr. Basavaraj Kulkarni",
            "category": "Agronomist",
            "phone": "+91 97401 88452",
            "whatsapp_number": "919740188452",
            "location": "Belagavi",
            "specialization": "Soil Health, Black Soil Micronutrients, Corn & Pulses",
            "qualification_or_reg": "Ph.D. Agronomy (UAS Dharwad) · ICAR-KVK Specialist",
            "notes": "Expert in Vertisol (black cotton soil) salinity/drainage management, gypsum/compost amendments, maize, and tur/soybean intercropping.",
            "crop_domains": ["pulses", "cereals", "oilseeds"],
            "specific_crops": ["Pigeon Pea", "Maize", "Groundnut", "Cotton"],
            "languages": ["kn", "en", "mr"],
            "verification_status": "approved",
            "is_verified": True,
            "verified_by_admin": "Platform Admin",
        },
        {
            "name": "Dr. Anand Kumar M.",
            "category": "Agronomist",
            "phone": "+91 98451 22410",
            "whatsapp_number": "919845122410",
            "location": "Bengaluru",
            "specialization": "Pulses (Pigeon Pea / Tur Dal), Dryland Agronomy & Bio-Fertilizers",
            "qualification_or_reg": "Ph.D. Agronomy (GKVK UAS Bengaluru) · Pulse Mission Advisor",
            "notes": "Specializes in BRG-4/BRG-5 Pigeon Pea, Rhizobium seed treatment, intercropping with Ragi/Maize, and drought-resilient soil moisture conservation.",
            "crop_domains": ["pulses", "cereals"],
            "specific_crops": ["Pigeon Pea", "Tur Dal", "Bengal Gram", "Ragi", "Groundnut"],
            "languages": ["kn", "en", "hi"],
            "verification_status": "approved",
            "is_verified": True,
            "verified_by_admin": "Platform Admin",
        },
        {
            "name": "Dr. Suma N.",
            "category": "Agronomist",
            "phone": "+91 94483 67120",
            "whatsapp_number": "919448367120",
            "location": "Tumakuru",
            "specialization": "Pulses, Groundnut & Rainfed Drip Diversification",
            "qualification_or_reg": "M.Sc. Agronomy (KVK Konehalli, Tumakuru)",
            "notes": "Guides Tumakuru red-soil farmers transitioning from low-margin crops into Pigeon Pea, Groundnut, and micro-irrigated horticulture.",
            "crop_domains": ["pulses", "oilseeds"],
            "specific_crops": ["Pigeon Pea", "Groundnut", "Green Gram"],
            "languages": ["kn", "en"],
            "verification_status": "approved",
            "is_verified": True,
            "verified_by_admin": "Platform Admin",
        },
        {
            "name": "Dr. Chandrashekarappa K.",
            "category": "Agronomist",
            "phone": "+91 98804 51930",
            "whatsapp_number": "919880451930",
            "location": "Tumakuru",
            "specialization": "Plantation Crops (Coconut, Areca Nut) & Drip Fertigation",
            "qualification_or_reg": "Ph.D. Horticulture (IIHR / KVK Tumakuru)",
            "notes": "Expert in Coconut & Areca Nut rejuvenation, Black Pepper intercropping in coconut gardens, and automated drip venturi fertigation.",
            "crop_domains": ["plantation", "spices", "horticulture"],
            "specific_crops": ["Areca Nut", "Coconut", "Black Pepper", "Mango"],
            "languages": ["kn", "en"],
            "verification_status": "approved",
            "is_verified": True,
            "verified_by_admin": "Platform Admin",
        },
        {
            "name": "Dr. Meenakshi Deshpande",
            "category": "Agronomist",
            "phone": "+91 99001 34890",
            "whatsapp_number": "919900134890",
            "location": "Bengaluru",
            "specialization": "Horticulture (Tomato, Onion, Banana, Mango) & Protected Cultivation",
            "qualification_or_reg": "Ph.D. Vegetable Science (ICAR-IIHR Hesaraghatta, Bengaluru)",
            "notes": "Advises on Arka Rakshak tomato drip + plastic mulch packages, early/late blight IPM, onion curing, and tissue-culture banana nutrition.",
            "crop_domains": ["horticulture"],
            "specific_crops": ["Tomato", "Onion", "Banana", "Mango", "Chilli"],
            "languages": ["kn", "en", "hi"],
            "verification_status": "approved",
            "is_verified": True,
            "verified_by_admin": "Platform Admin",
        },
        {
            "name": "Dr. Venkatesh Murthy",
            "category": "Agronomist",
            "phone": "+91 94480 91234",
            "whatsapp_number": "919448091234",
            "location": "Mysuru",
            "specialization": "Horticulture, Plantation Intercrops & Post-Harvest Grading",
            "qualification_or_reg": "M.Sc. Horticulture (UHS Bagalkot · Mysuru Extension)",
            "notes": "Supports Mysuru farmers adopting high-ROI Banana, Tomato, Onion, and Mango orchards with drip & fertigation schedules.",
            "crop_domains": ["horticulture", "plantation"],
            "specific_crops": ["Banana", "Tomato", "Onion", "Mango", "Sugarcane"],
            "languages": ["kn", "en"],
            "verification_status": "approved",
            "is_verified": True,
            "verified_by_admin": "Platform Admin",
        },
        {
            "name": "Dr. Shivakumar Gowda",
            "category": "Agronomist",
            "phone": "+91 97412 50891",
            "whatsapp_number": "919741250891",
            "location": "Shivamogga",
            "specialization": "Cereals (Paddy, Maize), Pulses & Malnad Crop Rotation",
            "qualification_or_reg": "M.Sc. Agronomy (UAHS Navile, Shivamogga)",
            "notes": "Guides Shivamogga farmers on alternate wetting & drying (AWD) paddy, sweet corn rotation, and pulse intercropping.",
            "crop_domains": ["cereals", "pulses", "horticulture"],
            "specific_crops": ["Paddy", "Maize", "Pigeon Pea", "Tomato"],
            "languages": ["kn", "en"],
            "verification_status": "approved",
            "is_verified": True,
            "verified_by_admin": "Platform Admin",
        },
        {
            "name": "Dr. Nagarajappa H.",
            "category": "Agronomist",
            "phone": "+91 98457 88321",
            "whatsapp_number": "919845788321",
            "location": "Bengaluru",
            "specialization": "Cereals, Millets (Ragi, Maize) & Black Pepper Spices",
            "qualification_or_reg": "Ph.D. Agronomy (UAS Bengaluru · Dryland & Spice Cell)",
            "notes": "Specializes in hybrid maize, high-yield Ragi, and intercropped Black Pepper / Ginger spice plots across Bengaluru Rural & Urban.",
            "crop_domains": ["cereals", "spices", "plantation"],
            "specific_crops": ["Maize", "Paddy", "Ragi", "Black Pepper", "Ginger"],
            "languages": ["kn", "en"],
            "verification_status": "approved",
            "is_verified": True,
            "verified_by_admin": "Platform Admin",
        },
    ]

    existing_rows = (
        db.query(models.ServiceContact)
        .filter(models.ServiceContact.category == "Agronomist")
        .all()
    )
    by_name = {row.name.strip().lower(): row for row in existing_rows if row.name}

    for spec in agronomist_specs:
        existing = by_name.get(spec["name"].strip().lower())
        if existing is not None:
            if not existing.crop_domains:
                existing.crop_domains = spec["crop_domains"]
            if not existing.specific_crops:
                existing.specific_crops = spec["specific_crops"]
            if not existing.whatsapp_number:
                existing.whatsapp_number = spec["whatsapp_number"]
            if not existing.languages:
                existing.languages = spec["languages"]
            if existing.is_verified is None:
                existing.is_verified = True
        else:
            db.add(models.ServiceContact(**spec))

    db.commit()


def seed_vet_doctors(db):
    if db.query(models.VetDoctor).count() > 0:
        return

    doctors = [
        {
            "name": "Pashu Sanjeevini Mobile Veterinary Unit (Govt of Karnataka)",
            "doctor_type": "Veterinary Doctor",
            "specialization": "24x7 Mobile Emergency ICU, Calving Assistance, Bloat & Snakebite Treatment",
            "phone": "1962",
            "location": "All Karnataka Districts (Toll-Free Mobile Van)",
            "availability": "24/7 Emergency Toll-Free Dispatch",
            "emergency_available": True,
        },
        {
            "name": "Dr. Raghavendra Kulkarni (BVSc & AH)",
            "doctor_type": "Veterinary Doctor",
            "specialization": "Dairy Cattle Obstetrics, Mastitis Treatment & High-Yield Reproductive Health",
            "phone": "+91 94482 31094",
            "location": "Shivamogga Taluk Veterinary Hospital",
            "availability": "Mon–Sat 9:00 AM – 6:30 PM (On-call night emergencies)",
            "emergency_available": True,
        },
        {
            "name": "Dr. Kavitha Gowda (MVSc Veterinary Medicine)",
            "doctor_type": "Veterinary Doctor",
            "specialization": "FMD/HS Vaccination, Calf Scours, Tick Fever (Theileriosis) & Buffalo Care",
            "phone": "+91 98453 74128",
            "location": "Hassan – Channarayapatna Veterinary Polyclinic",
            "availability": "Mon–Sat 8:30 AM – 5:30 PM",
            "emergency_available": True,
        },
        {
            "name": "Dr. Basavaraj Patil (BVSc)",
            "doctor_type": "Veterinary Doctor",
            "specialization": "Murrah Buffalo Infertility, Rumen Surgery & Mineral Deficiency Protocols",
            "phone": "+91 99005 62819",
            "location": "Belagavi – Bailhongal Road",
            "availability": "Daily 9:00 AM – 7:00 PM",
            "emergency_available": False,
        },
        {
            "name": "Shivanna Gowda (Senior Paravet & AI Specialist)",
            "doctor_type": "Local Cow Doctor",
            "specialization": "Artificial Insemination (Sexed Semen), Pregnancy Diagnosis & Deworming",
            "phone": "+91 97415 48902",
            "location": "Maddur, Mandya",
            "availability": "Daily 6:00 AM – 8:00 PM (Farm visits within 25 km)",
            "emergency_available": True,
        },
        {
            "name": "Puttaraju Shetty (Experienced Local Cow Doctor)",
            "doctor_type": "Local Cow Doctor",
            "specialization": "Bloat / Tympany Relief, Hoof Trimming, Retained Placenta First Aid & Herbal Care",
            "phone": "+91 94491 53760",
            "location": "Sirsi, Uttara Kannada",
            "availability": "Daily 6:30 AM – 7:30 PM",
            "emergency_available": True,
        },
        {
            "name": "Nanjundaswamy K. (MPCS Dairy Paravet)",
            "doctor_type": "Local Cow Doctor",
            "specialization": "Routine Vaccination, Milk Fever Calcium Drip & Udder Hygiene Management",
            "phone": "+91 98809 21654",
            "location": "Gubbi, Tumakuru",
            "availability": "Mon–Sun 7:00 AM – 6:00 PM",
            "emergency_available": False,
        },
        {
            "name": "Mallikarjunappa H. (Local Livestock Healer & AI Tech)",
            "doctor_type": "Local Cow Doctor",
            "specialization": "Hallikar & Native Cow Care, Heat Detection & Goat/Sheep Vaccination",
            "phone": "+91 96114 89230",
            "location": "Hunsur, Mysuru",
            "availability": "Daily 7:00 AM – 5:30 PM",
            "emergency_available": False,
        },
    ]

    for d in doctors:
        db.add(models.VetDoctor(**d))
    db.commit()


def seed_cattle_listings(db):
    if db.query(models.CattleListing).count() > 0:
        return

    listings = [
        {
            "title": "High-Yield HF Crossbred Cow (2nd Lactation, Female Calf)",
            "breed": "HF Cross",
            "animal_type": "Cow",
            "price_inr": 76000.0,
            "milk_yield_liters_per_day": 21.5,
            "age_years": 4.5,
            "location": "Channarayapatna, Hassan",
            "owner_name": "Ramesh Gowda",
            "owner_phone": "+91 98451 23890",
            "description": "Calved 25 days ago with healthy female calf. Calm temperament, machine-milking trained, vaccinated against FMD & HS.",
        },
        {
            "title": "Pure Murrah Buffalo — High 7.6% Fat Milk Yielder",
            "breed": "Murrah Buffalo",
            "animal_type": "Buffalo",
            "price_inr": 95000.0,
            "milk_yield_liters_per_day": 14.5,
            "age_years": 5.0,
            "location": "Gokak, Belagavi",
            "owner_name": "Mallappa Angadi",
            "owner_phone": "+91 94484 71205",
            "description": "Jet-black Murrah buffalo in 2nd lactation giving 14.5L/day rich milk fetching ₹62/L at Nandini society.",
        },
        {
            "title": "Authentic Malnad Gidda Cow (A2 Milk, Hardy Native Breed)",
            "breed": "Malnad Gidda",
            "animal_type": "Cow",
            "price_inr": 32000.0,
            "milk_yield_liters_per_day": 4.0,
            "age_years": 4.0,
            "location": "Sirsi, Uttara Kannada",
            "owner_name": "Ganapathi Hegde",
            "owner_phone": "+91 94498 12045",
            "description": "Zero-maintenance indigenous Malnad Gidda adapted to heavy coastal/Malnad rain; high-immunity A2 milk.",
        },
        {
            "title": "Jersey Crossbred Dairy Cow (4.6% Fat, 1st Lactation)",
            "breed": "Jersey",
            "animal_type": "Cow",
            "price_inr": 58000.0,
            "milk_yield_liters_per_day": 15.0,
            "age_years": 3.5,
            "location": "Devanahalli, Bengaluru Rural",
            "owner_name": "Venkatesh Murthy",
            "owner_phone": "+91 99001 66742",
            "description": "Compact heat-tolerant Jersey crossbred cow consuming moderate fodder with steady 15L daily milk output.",
        },
        {
            "title": "Purebred Gir Cow with Male Calf (Saurashtra Lineage)",
            "breed": "Gir",
            "animal_type": "Cow",
            "price_inr": 84000.0,
            "milk_yield_liters_per_day": 12.5,
            "age_years": 4.5,
            "location": "Dharwad Rural, Dharwad",
            "owner_name": "Prashant Deshpande",
            "owner_phone": "+91 98443 51908",
            "description": "Docile pure Gir cow with curved horns and pendulous ears; yields rich golden A2 milk suitable for ghee production.",
        },
        {
            "title": "Karnataka Hallikar Cow (Traditional Amritmahal/Hallikar Stock)",
            "breed": "Hallikar",
            "animal_type": "Cow",
            "price_inr": 54000.0,
            "milk_yield_liters_per_day": 5.5,
            "age_years": 4.0,
            "location": "Maddur, Mandya",
            "owner_name": "Kempegowda S.",
            "owner_phone": "+91 97420 88314",
            "description": "Well-proportioned Hallikar cow prized for disease resistance, drought hardiness, and strong calf progeny.",
        },
        {
            "title": "Pregnant HF Cross Heifer (8 Months Pregnant, Sexed Semen)",
            "breed": "HF Cross",
            "animal_type": "Heifer",
            "price_inr": 62000.0,
            "milk_yield_liters_per_day": 0.0,
            "age_years": 2.2,
            "location": "Kolar – Mulbagal Road, Kolar",
            "owner_name": "Narayanaswamy R.",
            "owner_phone": "+91 99807 43122",
            "description": "Healthy first-calving heifer inseminated with ABS sexed semen; expected delivery in 4 weeks.",
        },
        {
            "title": "Jersey Crossbred Heifer (7 Months Pregnant)",
            "breed": "Jersey",
            "animal_type": "Heifer",
            "price_inr": 45000.0,
            "milk_yield_liters_per_day": 0.0,
            "age_years": 2.0,
            "location": "Nanjangud, Mysuru",
            "owner_name": "Siddaraju M.",
            "owner_phone": "+91 96112 90876",
            "description": "Strong-framed Jersey cross heifer from a 17L/day dam; dewormed and vaccinated.",
        },
        {
            "title": "Murrah Buffalo Female Calf (9 Months Old, Pedigree Sire)",
            "breed": "Murrah Buffalo",
            "animal_type": "Calf",
            "price_inr": 24000.0,
            "milk_yield_liters_per_day": 0.0,
            "age_years": 0.8,
            "location": "Bagalkote Town, Bagalkote",
            "owner_name": "Shivanand Meti",
            "owner_phone": "+91 94487 65432",
            "description": "Well-nourished female Murrah calf from a 16L/day mother; ideal future dairy replacement stock.",
        },
        {
            "title": "Gir Female Calf (6 Months Old, Vaccinated)",
            "breed": "Gir",
            "animal_type": "Calf",
            "price_inr": 26500.0,
            "milk_yield_liters_per_day": 0.0,
            "age_years": 0.5,
            "location": "Tiptur, Tumakuru",
            "owner_name": "Shivakumar B.",
            "owner_phone": "+91 98804 71829",
            "description": "Healthy red-speckled Gir heifer calf raised on natural grazing and mother's milk.",
        },
    ]

    for item in listings:
        db.add(models.CattleListing(**item))
    db.commit()


def seed_livestock_pet_listings(db):
    if db.query(models.LivestockPetListing).count() > 0:
        return

    listings = [
        # Poultry
        {
            "title": "Pure Naati Koli (Desi Country Chicken) Breeding Flock",
            "category": "Poultry",
            "breed_or_type": "Naati Koli",
            "quantity": 15,
            "age": "6 months",
            "price_inr": 7500.0,
            "location": "Malavalli, Mandya",
            "owner_name": "Chikkanna Gowda",
            "owner_phone": "+91 98456 33219",
            "description": "Free-range desi hens and 2 roosters vaccinated against Ranikhet; great for backyard egg & meat income.",
        },
        {
            "title": "Giriraja & Swarnadhara Dual-Purpose Poultry Chicks",
            "category": "Poultry",
            "breed_or_type": "Giriraja",
            "quantity": 25,
            "age": "4 weeks",
            "price_inr": 3500.0,
            "location": "Hessarghatta, Bengaluru Rural",
            "owner_name": "Anand Kumar",
            "owner_phone": "+91 99008 44120",
            "description": "Brooded 1-month-old Giriraja chicks from university-certified hatchery stock; hardy and fast growing.",
        },
        {
            "title": "Khaki Campbell Layer Ducks (High Egg-Laying Batch)",
            "category": "Poultry",
            "breed_or_type": "Ducks (Khaki Campbell)",
            "quantity": 10,
            "age": "5 months",
            "price_inr": 4800.0,
            "location": "Kundapura, Udupi",
            "owner_name": "Sudhakar Poojary",
            "owner_phone": "+91 94485 21908",
            "description": "Ideal for coastal paddy fields and farm ponds; pest-foraging ducks laying up to 280 eggs/year.",
        },
        # Goats & Sheep
        {
            "title": "Osmanabadi Goat Breeding Pair (1 Buck + 2 Pregnant Does)",
            "category": "Goats & Sheep",
            "breed_or_type": "Osmanabadi Goat",
            "quantity": 3,
            "age": "1.5 years",
            "price_inr": 34000.0,
            "location": "Vijayapura Rural, Vijayapura",
            "owner_name": "Basappa Biradar",
            "owner_phone": "+91 97419 50284",
            "description": "Twin-bearing Osmanabadi goats suited for stall-fed and semi-intensive dryland goat farming.",
        },
        {
            "title": "Pure Bannur (Mandya) Sheep Pair — Premium Meat Lineage",
            "category": "Goats & Sheep",
            "breed_or_type": "Bannur Sheep",
            "quantity": 2,
            "age": "1 year",
            "price_inr": 26000.0,
            "location": "Bannur, Mysuru",
            "owner_name": "Mahadevaiah K.",
            "owner_phone": "+91 98805 64310",
            "description": "Short-legged compact Bannur ram and ewe with high dressing percentage; PPR & ET vaccinated.",
        },
        # Pets
        {
            "title": "Mudhol Hound Puppies (Traditional North Karnataka Lineage)",
            "category": "Pets",
            "breed_or_type": "Mudhol Hound",
            "quantity": 2,
            "age": "2 months",
            "price_inr": 14000.0,
            "location": "Mudhol, Bagalkote",
            "owner_name": "Hanumanth Desai",
            "owner_phone": "+91 94481 77539",
            "description": "Alert, loyal farm guard & companion Mudhol Hound puppies (male & female); first deworming and Parvo shot done.",
        },
        {
            "title": "Indian Pariah (Desi Guard) Puppies — Healthy & Vaccinated",
            "category": "Pets",
            "breed_or_type": "Indian Pariah Puppies",
            "quantity": 3,
            "age": "7 weeks",
            "price_inr": 1500.0,
            "location": "Bhadravathi, Shivamogga",
            "owner_name": "Lakshmi Narayana",
            "owner_phone": "+91 96119 38274",
            "description": "Intelligent, zero-maintenance native farm guard puppies accustomed to cattle sheds and rural outdoors.",
        },
        {
            "title": "New Zealand White & Grey Giant Farm Rabbits",
            "category": "Pets",
            "breed_or_type": "Rabbits",
            "quantity": 4,
            "age": "3 months",
            "price_inr": 2400.0,
            "location": "Belur, Hassan",
            "owner_name": "Praveen Shetty",
            "owner_phone": "+91 99452 10938",
            "description": "2 breeding pairs raised on lucerne, carrot tops, and clean pellet feed; calm and easy to house.",
        },
        # Domestic Animals
        {
            "title": "Trained Hallikar Ploughing Bullock Pair (matched pair)",
            "category": "Domestic Animals",
            "breed_or_type": "Hallikar Working Bullocks",
            "quantity": 2,
            "age": "4 years",
            "price_inr": 115000.0,
            "location": "Arsikere, Hassan",
            "owner_name": "Thimme Gowda",
            "owner_phone": "+91 98448 61207",
            "description": "Well-matched pair of trained Hallikar draft bullocks for ploughing, carting, and inter-row cultivation.",
        },
        {
            "title": "Farm Guard Geese & Domestic Watch Pair (White Embden)",
            "category": "Domestic Animals",
            "breed_or_type": "Domestic Farm Geese",
            "quantity": 2,
            "age": "8 months",
            "price_inr": 5200.0,
            "location": "Sakleshpur, Hassan",
            "owner_name": "Pramod Alva",
            "owner_phone": "+91 94490 73812",
            "description": "Natural orchard weeders and vocal farm-perimeter guards that deter snakes and stray intruders.",
        },
    ]

    for item in listings:
        db.add(models.LivestockPetListing(**item))
    db.commit()


def seed_wealth_plan_profile(db):
    if db.query(models.WealthPlanProfile).count() > 0:
        return
    primary_user_id = _get_seeded_primary_farmer_user_id(db)

    # Compute live farm net profit from seeded ledger entries
    entries = db.query(models.FarmLedgerEntry).all()
    farm_cost = sum(
        e.amount for e in entries if e.category in ("cultivation", "irrigation", "harvest")
    )
    crop_rev = sum(e.amount for e in entries if e.category == "crop_sales")
    net_profit = round(crop_rev - farm_cost, 2)

    profile = models.WealthPlanProfile(
        user_id=primary_user_id,
        net_profit=net_profit if net_profit > 0 else 450000.0,
        household_reserve=180000.0,
        next_cultivation_reserve=120000.0,
        harvest_reserve=65000.0,
        other_reserve=35000.0,
        life_commitments=["child_education", "emergency_medical", "land_tractor"],
    )
    db.add(profile)
    db.commit()


def seed_catalog_and_success_rates(db):
    """Seed pan-India & Karnataka agricultural products, service providers, verified reviews, and business ledger logs."""
    if db.query(models.CatalogEntity).count() == 0:
        entities_data = [
            # ── Products: Water Pumps ─────────────────────────────────────────
            {
                "entity_type": "product",
                "name": "Kirloskar 5HP Submersible Pump",
                "category": "water_pump",
                "brand_or_specialty": "Kirloskar Brothers · 5HP 3-Phase Borewell",
                "district": "Tumakuru",
                "state": "Karnataka",
                "contact_phone": "+91 98441 90345",
            },
            {
                "entity_type": "product",
                "name": "CRI 7.5HP Borewell Pump Set",
                "category": "water_pump",
                "brand_or_specialty": "CRI Pumps · Deep Borewell Stainless Impeller",
                "district": "Coimbatore",
                "state": "Tamil Nadu",
                "contact_phone": "+91 98422 55110",
            },
            {
                "entity_type": "product",
                "name": "Texmo 3HP Monoblock Centrifugal Pump",
                "category": "water_pump",
                "brand_or_specialty": "Texmo · Openwell & Canal Irrigation",
                "district": "Mandya",
                "state": "Karnataka",
                "contact_phone": "+91 99002 45198",
            },
            {
                "entity_type": "product",
                "name": "Shakti Solar 5HP DC Submersible Pump",
                "category": "water_pump",
                "brand_or_specialty": "Shakti Pumps · PM-KUSUM Solar Compatible",
                "district": "Indore",
                "state": "Madhya Pradesh",
                "contact_phone": "+91 98260 44120",
            },
            # ── Products: Machinery ───────────────────────────────────────────
            {
                "entity_type": "product",
                "name": "VST Shakti 13HP Power Tiller",
                "category": "machinery",
                "brand_or_specialty": "VST Tillers · Inter-Row Paddy & Areca Tiller",
                "district": "Hassan",
                "state": "Karnataka",
                "contact_phone": "+91 94480 99415",
            },
            {
                "entity_type": "product",
                "name": "Honda UMK435T Brush Cutter",
                "category": "machinery",
                "brand_or_specialty": "Honda Power · 4-Stroke Orchard Weed Cutter",
                "district": "Shivamogga",
                "state": "Karnataka",
                "contact_phone": "+91 94495 11284",
            },
            {
                "entity_type": "product",
                "name": "KisanKraft 7HP Power Weeder",
                "category": "machinery",
                "brand_or_specialty": "KisanKraft · Ginger & Vegetable Bed Weeder",
                "district": "Bengaluru",
                "state": "Karnataka",
                "contact_phone": "+91 98450 77881",
            },
            {
                "entity_type": "product",
                "name": "John Deere 5050D Combine & Tractor Rotavator",
                "category": "machinery",
                "brand_or_specialty": "John Deere · 50HP Heavy Duty Farm Tractor",
                "district": "Ludhiana",
                "state": "Punjab",
                "contact_phone": "+91 98140 66230",
            },
            # ── Products: Tools ───────────────────────────────────────────────
            {
                "entity_type": "product",
                "name": "Aspee Neptune Knapsack Battery Sprayer 16L",
                "category": "tools",
                "brand_or_specialty": "Aspee · 12V Li-Ion Double Motor Sprayer",
                "district": "Dharwad",
                "state": "Karnataka",
                "contact_phone": "+91 98802 14567",
            },
            {
                "entity_type": "product",
                "name": "Stihl MS 250 Petrol Chainsaw",
                "category": "tools",
                "brand_or_specialty": "Stihl · Estate Timber & Areca Pruning",
                "district": "Uttara Kannada",
                "state": "Karnataka",
                "contact_phone": "+91 94495 11284",
            },
            {
                "entity_type": "product",
                "name": "Jain Drip Irrigation Lateral & Venturi Kit",
                "category": "tools",
                "brand_or_specialty": "Jain Irrigation · 16mm Inline Drip System",
                "district": "Nashik",
                "state": "Maharashtra",
                "contact_phone": "+91 98230 51900",
            },
            # ── Service Providers: Borewell ───────────────────────────────────
            {
                "entity_type": "service_provider",
                "name": "Sri Vinayaka Borewells",
                "category": "borewell",
                "brand_or_specialty": "6.5-Inch Hydraulic Borewell Drilling & Yield Survey",
                "district": "Tumakuru",
                "state": "Karnataka",
                "contact_phone": "+91 98455 31204",
            },
            {
                "entity_type": "service_provider",
                "name": "Kaveri Deep Rock Borewells",
                "category": "borewell",
                "brand_or_specialty": "High-Pressure Compressor Drilling & Casing",
                "district": "Mandya",
                "state": "Karnataka",
                "contact_phone": "+91 99012 74580",
            },
            {
                "entity_type": "service_provider",
                "name": "Deccan Hydro Borewell Services",
                "category": "borewell",
                "brand_or_specialty": "Basalt Rock Drilling & Groundwater Scanning",
                "district": "Pune",
                "state": "Maharashtra",
                "contact_phone": "+91 98220 88412",
            },
            # ── Service Providers: Mechanics (aligned with Help Directory) ────
            {
                "entity_type": "service_provider",
                "name": "Ravi Submersible & Borewell Pump Works",
                "category": "mechanic",
                "brand_or_specialty": "Motor Rewinding, 5HP-15HP Pump Lifting & Overhaul",
                "district": "Tumakuru",
                "state": "Karnataka",
                "contact_phone": "+91 98441 90345",
            },
            {
                "entity_type": "service_provider",
                "name": "Vijayanagara Power Tiller & Chaff Cutter Garage",
                "category": "mechanic",
                "brand_or_specialty": "On-Farm VST/Kubota Tiller & Sprayer Repair",
                "district": "Haveri",
                "state": "Karnataka",
                "contact_phone": "+91 99456 28710",
            },
            # ── Service Providers: Electricians (aligned with Help Directory) ─
            {
                "entity_type": "service_provider",
                "name": "Prakash Agri Starter & 3-Phase Line Electrician",
                "category": "electrician",
                "brand_or_specialty": "Auto-Starter Panels, Dry-Run Relays & Solar Wiring",
                "district": "Kolar",
                "state": "Karnataka",
                "contact_phone": "+91 94489 65230",
            },
            {
                "entity_type": "service_provider",
                "name": "Mahesh Rural Motor & Shed Electricals",
                "category": "electrician",
                "brand_or_specialty": "Dairy Shed Earthing & Phase-Failure Protectors",
                "district": "Mysuru",
                "state": "Karnataka",
                "contact_phone": "+91 98863 41209",
            },
            # ── Service Providers: Contract Services & Directory Partners ─────
            {
                "entity_type": "service_provider",
                "name": "Cauvery Custom Hiring & Combine Harvesters",
                "category": "contract_service",
                "brand_or_specialty": "4WD Tractor, Combine Harvester & Laser Leveling",
                "district": "Mandya",
                "state": "Karnataka",
                "contact_phone": "+91 99002 45198",
            },
            {
                "entity_type": "service_provider",
                "name": "Sharavathi Tree Cutters & Farm Machinery Rental",
                "category": "contract_service",
                "brand_or_specialty": "Chainsaws, Brush Cutters & Areca Tree Pruners",
                "district": "Shivamogga",
                "state": "Karnataka",
                "contact_phone": "+91 94495 11284",
            },
            {
                "entity_type": "service_provider",
                "name": "Nagaraj Malnad Areca & Pepper Spraying Team",
                "category": "contract_service",
                "brand_or_specialty": "Areca Palm Climbing & Bordeaux Mixture Spraying",
                "district": "Uttara Kannada",
                "state": "Karnataka",
                "contact_phone": "+91 97412 88904",
            },
            {
                "entity_type": "service_provider",
                "name": "Kaveri Agri Drone & Power Sprayer Services",
                "category": "contract_service",
                "brand_or_specialty": "DGCA Agri Spraying Drones & Boom Sprayers",
                "district": "Hassan",
                "state": "Karnataka",
                "contact_phone": "+91 96118 34092",
            },
            {
                "entity_type": "service_provider",
                "name": "Manjunatha Rural Farm Labour Group",
                "category": "contract_service",
                "brand_or_specialty": "Paddy Transplanting, Ginger Bed & Harvest Team",
                "district": "Hassan",
                "state": "Karnataka",
                "contact_phone": "+91 99804 55312",
            },
            {
                "entity_type": "service_provider",
                "name": "Tungabhadra Plantation & Trenching Contractors",
                "category": "contract_service",
                "brand_or_specialty": "Areca/Coconut Harvest & Monsoon Trenching",
                "district": "Chikkamagaluru",
                "state": "Karnataka",
                "contact_phone": "+91 94483 77620",
            },
            {
                "entity_type": "service_provider",
                "name": "Kaveri Drip, Sprinkler & HDPE Pipeline Fitters",
                "category": "contract_service",
                "brand_or_specialty": "HDPE Butt-Fusion & Borewell Column Pipe Fitting",
                "district": "Hassan",
                "state": "Karnataka",
                "contact_phone": "+91 99164 70831",
            },
            {
                "entity_type": "service_provider",
                "name": "Malnad Arecanut & Pepper Traders",
                "category": "contract_service",
                "brand_or_specialty": "Spot Weighing & Farm-Gate Arecanut Procurement",
                "district": "Shivamogga",
                "state": "Karnataka",
                "contact_phone": "+91 94481 24510",
            },
            {
                "entity_type": "service_provider",
                "name": "Raitha Mitra Seeds, Fertilizers & Agro Centre",
                "category": "contract_service",
                "brand_or_specialty": "Licensed Agro-Inputs, Seeds & Pump Spares Dealer",
                "district": "Hassan",
                "state": "Karnataka",
                "contact_phone": "+91 94480 99415",
            },
            {
                "entity_type": "service_provider",
                "name": "Annapoorneshwari Agro Inputs & Cattle Feed Depot",
                "category": "contract_service",
                "brand_or_specialty": "Cattle Feed, Tarpaulins & Battery Sprayers",
                "district": "Dharwad",
                "state": "Karnataka",
                "contact_phone": "+91 98802 14567",
            },
        ]
        for ent in entities_data:
            db.add(models.CatalogEntity(**ent))
        db.commit()

    # Map entities by name for review & business ledger seeding
    entity_map = {e.name: e for e in db.query(models.CatalogEntity).all()}

    # Link one seeded FarmLedgerEntry (Combine Harvester) to Cauvery Custom Hiring so pending & verified both appear
    harvester_expense = (
        db.query(models.FarmLedgerEntry)
        .filter(models.FarmLedgerEntry.sub_category == "Combine Harvester")
        .first()
    )
    if harvester_expense and harvester_expense.entity_id is None:
        cauvery = entity_map.get("Cauvery Custom Hiring & Combine Harvesters")
        if cauvery:
            harvester_expense.entity_id = cauvery.id
            harvester_expense.product_or_provider_name = cauvery.name
            db.commit()

    if db.query(models.VerifiedReview).count() == 0:
        reviews_seed = [
            # Kirloskar 5HP Submersible Pump
            ("Kirloskar 5HP Submersible Pump", "farmer", "Basavaraj Gowda", "Tumakuru", None, "success", 5, ["Durable", "Low Voltage Friendly", "Strong Discharge"], "Running smoothly at 420ft depth for 2 years without coil burnout even during voltage drops."),
            ("Kirloskar 5HP Submersible Pump", "farmer", "Ramesh Kulkarni", "Davanagere", None, "success", 5, ["Fuel/Power Efficient", "Good After-Sales"], "Gives full 2.5-inch delivery; service spare parts easily available in taluk town."),
            ("Kirloskar 5HP Submersible Pump", "shop_owner", "Raitha Mitra Agro Centre", "Hassan", None, "success", 5, ["Zero Returns", "Fast Moving"], "Sold 14 units this quarter with zero warranty returns."),

            # CRI 7.5HP Borewell Pump Set
            ("CRI 7.5HP Borewell Pump Set", "farmer", "Suresh Reddy", "Coimbatore", None, "success", 5, ["Heavy Duty", "Sand Resistant"], "Stainless steel impeller handles silty borewell water well."),
            ("CRI 7.5HP Borewell Pump Set", "farmer", "Mahesh Patil", "Belagavi", None, "average", 4, ["Good Discharge", "Slightly Pricey"], "Strong water output, though initial installation cost was ₹2,000 higher than local brands."),

            # Texmo 3HP Monoblock Centrifugal Pump
            ("Texmo 3HP Monoblock Centrifugal Pump", "farmer", "Manjunath Naik", "Mandya", None, "success", 5, ["Fair Price", "Easy Maintenance"], "Ideal for canal & open-well paddy irrigation; low maintenance."),
            ("Texmo 3HP Monoblock Centrifugal Pump", "shop_owner", "Annapoorneshwari Agro Depot", "Dharwad", None, "success", 4, ["Reliable", "Good Margin"], "Farmers prefer it for 2-acre plots; rare seal leakage complaints."),

            # Shakti Solar 5HP DC Submersible Pump
            ("Shakti Solar 5HP DC Submersible Pump", "farmer", "Harish Verma", "Indore", None, "success", 5, ["Zero Power Bill", "PM-KUSUM Ready"], "Daytime irrigation from 9 AM to 4 PM works reliably; no diesel expense."),
            ("Shakti Solar 5HP DC Submersible Pump", "farmer", "Nanjundaiah S", "Kolar", None, "average", 4, ["Good Subsidy Fit", "Cloudy Drop"], "Output dips slightly on overcast monsoon days, otherwise very dependable."),

            # VST Shakti 13HP Power Tiller
            ("VST Shakti 13HP Power Tiller", "farmer", "Shankarappa H", "Hassan", None, "success", 5, ["Durable", "Spares Available"], "Easy to maneuver inside areca gardens; spare belts and blades available locally."),
            ("VST Shakti 13HP Power Tiller", "farmer", "Praveen Hegde", "Shivamogga", None, "success", 4, ["Fuel Efficient", "Good Torque"], "Great for inter-cultivation; needs timely gear oil change every 100 hours."),
            ("VST Shakti 13HP Power Tiller", "shop_owner", "Raitha Mitra Agro Centre", "Hassan", None, "success", 5, ["High Demand", "Low Complaints"], "Most trusted tiller in Malnad belt; minimal return issues."),

            # Honda UMK435T Brush Cutter
            ("Honda UMK435T Brush Cutter", "farmer", "Girish Bhat", "Shivamogga", None, "success", 5, ["Easy Start", "Lightweight"], "4-stroke engine starts in one pull and saves 60% weeding labour in areca estates."),
            ("Honda UMK435T Brush Cutter", "farmer", "Kiran Shetty", "Dakshina Kannada", None, "success", 5, ["Low Vibration", "Fuel Saver"], "Runs 4 hours on a single tank; zero overheating."),

            # KisanKraft 7HP Power Weeder
            ("KisanKraft 7HP Power Weeder", "farmer", "Venkatesh Murthy", "Bengaluru", None, "average", 4, ["Fair Price", "Good for Ginger"], "Good width for ginger beds, though recoil starter rope needed replacement after 4 months."),
            ("KisanKraft 7HP Power Weeder", "farmer", "Anand Deshmukh", "Nashik", None, "complaint", 2, ["Blade Wear", "Vibration"], "Blades wore out fast in rocky red soil; needed heavy-duty blade upgrade."),

            # John Deere 5050D
            ("John Deere 5050D Combine & Tractor Rotavator", "farmer", "Gurpreet Singh", "Ludhiana", None, "success", 5, ["High Power", "Durable"], "Pulls 7-feet rotavator effortlessly in wet paddy stubbles."),

            # Aspee Neptune Sprayer
            ("Aspee Neptune Knapsack Battery Sprayer 16L", "farmer", "Mallikarjun K", "Dharwad", None, "success", 5, ["Long Battery", "Even Mist"], "Covers 3.5 acres on single charge; brass nozzles don't clog easily."),
            ("Aspee Neptune Knapsack Battery Sprayer 16L", "shop_owner", "Annapoorneshwari Agro Depot", "Dharwad", None, "success", 4, ["Popular", "Good Warranty"], "Battery pack holds charge well; occasional switch replacement only."),

            # Stihl MS 250 Chainsaw
            ("Stihl MS 250 Petrol Chainsaw", "farmer", "Ganapati Bhat", "Uttara Kannada", None, "success", 5, ["Clean Cut", "Durable"], "Best chainsaw for silver oak pruning and fallen estate trees."),

            # Jain Drip Kit
            ("Jain Drip Irrigation Lateral & Venturi Kit", "farmer", "Sanjay Pawar", "Nashik", None, "success", 5, ["Uniform Drip", "Clog Resistant"], "Saved 45% water in summer banana & arecanut plots."),

            # Sri Vinayaka Borewells
            ("Sri Vinayaka Borewells", "farmer", "Nagaraju T", "Tumakuru", None, "success", 5, ["On-Time Rig", "Honest Depth Billing"], "Struck 3.5-inch water at 380ft; transparent footage meter and proper casing pipe."),
            ("Sri Vinayaka Borewells", "farmer", "Channabasavaiah", "Tumakuru", None, "success", 5, ["Accurate Geologist", "Fair Price"], "Clean flushing and no hidden rig charges."),

            # Kaveri Deep Rock Borewells
            ("Kaveri Deep Rock Borewells", "farmer", "Puttaraju M", "Mandya", None, "success", 4, ["Fast Drilling", "Strong Rig"], "Finished 450ft granite bore in single day; slight delay in morning arrival."),

            # Deccan Hydro Borewell Services
            ("Deccan Hydro Borewell Services", "farmer", "Vikram Shinde", "Pune", None, "success", 5, ["Scientific Survey", "High Yield"], "Pre-drill resistivity scan pinpointed fracture zone accurately."),

            # Ravi Submersible & Borewell Pump Works
            ("Ravi Submersible & Borewell Pump Works", "farmer", "Siddalingappa", "Tumakuru", None, "success", 5, ["Quick Lifting", "Genuine Winding"], "Pulled 5HP pump from 400ft and rewound copper coil in 24 hours."),
            ("Ravi Submersible & Borewell Pump Works", "farmer", "Lakshman Rao", "Hassan", None, "success", 5, ["Fair Labour Charge", "Emergency Service"], "Came to the farm on Sunday evening when borewell stopped during peak summer."),

            # Vijayanagara Power Tiller Garage
            ("Vijayanagara Power Tiller & Chaff Cutter Garage", "farmer", "Basanagouda P", "Haveri", None, "success", 4, ["On-Farm Repair", "Skilled Mechanic"], "Fixed gearbox oil seal right at the field."),

            # Prakash Electrician
            ("Prakash Agri Starter & 3-Phase Line Electrician", "farmer", "Muniraju K", "Kolar", None, "success", 5, ["Safe Wiring", "Dry-Run Relay Expert"], "Installed auto-starter with dry-run protection; saved motor twice during phase cut."),

            # Mahesh Electrician
            ("Mahesh Rural Motor & Shed Electricals", "farmer", "Shivakumar N", "Mysuru", None, "success", 4, ["Neat Earthing", "Prompt"], "Proper dairy shed earthing and milking machine point setup."),

            # Cauvery Custom Hiring (linked to seeded Combine Harvester expense if available)
            ("Cauvery Custom Hiring & Combine Harvesters", "farmer", "Raju Gowda", "Mandya", harvester_expense.id if harvester_expense else None, "success", 5, ["Zero Grain Loss", "On-Time"], "Harvested 2 acres of paddy cleanly in 3 hours with minimal straw shatter."),

            # Sharavathi Tree Cutters
            ("Sharavathi Tree Cutters & Farm Machinery Rental", "farmer", "Umesh Acharya", "Shivamogga", None, "success", 5, ["Sharp Equipment", "Fair Hourly Rate"], "Well-maintained brush cutters and chainsaws available on short notice."),

            # Nagaraj Spraying Team
            ("Nagaraj Malnad Areca & Pepper Spraying Team", "farmer", "Subramanya Hegde", "Uttara Kannada", None, "success", 5, ["Skilled Climbers", "Uniform Bordeaux Spray"], "Covered 400 areca palms safely before monsoon onset."),

            # Kaveri Agri Drone
            ("Kaveri Agri Drone & Power Sprayer Services", "farmer", "Devaraj H", "Hassan", None, "success", 5, ["Fast Coverage", "Saves Chemical"], "Sprayed 6 acres of paddy in 45 minutes with uniform droplet coverage."),

            # Manjunatha Labour Group
            ("Manjunatha Rural Farm Labour Group", "farmer", "Yogesh Gowda", "Hassan", None, "success", 4, ["Punctual Team", "Clean Transplanting"], "Completed 3 acres paddy transplanting in 2 days."),

            # Tungabhadra Contractors
            ("Tungabhadra Plantation & Trenching Contractors", "farmer", "Raghuveer Bhat", "Chikkamagaluru", None, "success", 4, ["Hardworking", "Good Drainage Work"], "Cleared 800m monsoon trenches cleanly."),

            # Kaveri Drip Fitters
            ("Kaveri Drip, Sprinkler & HDPE Pipeline Fitters", "farmer", "Puttaswamy G", "Hassan", None, "success", 5, ["Leak-Free Joints", "Clean Pressure Test"], "HDPE fusion joints held 5kg/cm2 pressure with zero leaks."),

            # Malnad Arecanut Traders
            ("Malnad Arecanut & Pepper Traders", "farmer", "Vishwanath Pai", "Shivamogga", None, "success", 5, ["Digital Weighing", "Same-Day UPI/Bank"], "Transparent moisture check and instant payment on APMC rate."),

            # Raitha Mitra Agro Centre
            ("Raitha Mitra Seeds, Fertilizers & Agro Centre", "farmer", "Karthik Gowda", "Hassan", None, "success", 5, ["Genuine Bills", "Fair MRP"], "Always provides GST bill and original batch certified seeds."),

            # Annapoorneshwari Agro
            ("Annapoorneshwari Agro Inputs & Cattle Feed Depot", "farmer", "Eshwarappa M", "Dharwad", None, "success", 4, ["Good Stock", "Helpful Advice"], "Stocks genuine Nandini feed and battery sprayer spares."),
        ]

        for ent_name, role, fname, dist, exp_id, outcome, rating, tags, comment in reviews_seed:
            ent = entity_map.get(ent_name)
            if not ent:
                continue
            db.add(models.VerifiedReview(
                entity_id=ent.id,
                reviewer_role=role,
                farmer_name=fname,
                district=dist,
                linked_expense_id=exp_id,
                outcome_status=outcome,
                rating_score=rating,
                tags=tags,
                comment_text=comment,
            ))
        db.commit()

    if db.query(models.BusinessLedgerEntry).count() == 0:
        today = utc_now()
        d0 = today.strftime("%Y-%m-%d")
        d1 = (today - timedelta(days=1)).strftime("%Y-%m-%d")
        d2 = (today - timedelta(days=2)).strftime("%Y-%m-%d")

        biz_entries = [
            # Shop Owner Portal Seed Data (Raitha Mitra Seeds, Fertilizers & Agro Centre)
            {
                "business_role": "shop_owner",
                "business_name": "Raitha Mitra Agro Centre",
                "district": "Hassan",
                "entry_date": d2,
                "item_or_service_name": "VST Shakti 13HP Power Tiller",
                "entity_id": entity_map["VST Shakti 13HP Power Tiller"].id if "VST Shakti 13HP Power Tiller" in entity_map else None,
                "quantity_or_units": 1,
                "revenue_amount": 185000.0,
                "expense_cost": 166000.0,
                "credit_pending": 25000.0,
                "customer_impression": "positive",
                "notes": "Delivered with rotary blades & demo; balance ₹25k credit due in 15 days",
            },
            {
                "business_role": "shop_owner",
                "business_name": "Raitha Mitra Agro Centre",
                "district": "Hassan",
                "entry_date": d1,
                "item_or_service_name": "Aspee Neptune Knapsack Battery Sprayer 16L",
                "entity_id": entity_map["Aspee Neptune Knapsack Battery Sprayer 16L"].id if "Aspee Neptune Knapsack Battery Sprayer 16L" in entity_map else None,
                "quantity_or_units": 4,
                "revenue_amount": 17200.0,
                "expense_cost": 13800.0,
                "credit_pending": 0.0,
                "customer_impression": "positive",
                "notes": "4 units sold to paddy growers; all tested before handover",
            },
            {
                "business_role": "shop_owner",
                "business_name": "Raitha Mitra Agro Centre",
                "district": "Hassan",
                "entry_date": d0,
                "item_or_service_name": "Kirloskar 5HP Submersible Pump",
                "entity_id": entity_map["Kirloskar 5HP Submersible Pump"].id if "Kirloskar 5HP Submersible Pump" in entity_map else None,
                "quantity_or_units": 2,
                "revenue_amount": 54000.0,
                "expense_cost": 46500.0,
                "credit_pending": 8000.0,
                "customer_impression": "positive",
                "notes": "2 submersible units with starter panel; farmer very satisfied with head pressure",
            },
            {
                "business_role": "shop_owner",
                "business_name": "Raitha Mitra Agro Centre",
                "district": "Hassan",
                "entry_date": d0,
                "item_or_service_name": "KisanKraft 7HP Power Weeder",
                "entity_id": entity_map["KisanKraft 7HP Power Weeder"].id if "KisanKraft 7HP Power Weeder" in entity_map else None,
                "quantity_or_units": 1,
                "revenue_amount": 38500.0,
                "expense_cost": 34000.0,
                "credit_pending": 5000.0,
                "customer_impression": "neutral",
                "notes": "Customer requested extra hardened blades for stony red soil",
            },
            # Service Provider Portal Seed Data (Sri Vinayaka Borewells + Ravi Pump Works)
            {
                "business_role": "service_provider",
                "business_name": "Sri Vinayaka Borewells",
                "district": "Tumakuru",
                "entry_date": d2,
                "item_or_service_name": "420ft Borewell Drilling & Casing (Gubbi Farm)",
                "entity_id": entity_map["Sri Vinayaka Borewells"].id if "Sri Vinayaka Borewells" in entity_map else None,
                "quantity_or_units": 1,
                "revenue_amount": 58000.0,
                "expense_cost": 31500.0,
                "credit_pending": 10000.0,
                "customer_impression": "positive",
                "notes": "Diesel + casing pipes + crew wages ₹31,500; struck 3-inch water",
            },
            {
                "business_role": "service_provider",
                "business_name": "Sri Vinayaka Borewells",
                "district": "Tumakuru",
                "entry_date": d0,
                "item_or_service_name": "Borewell Flushing & Yield Testing (Sira Road)",
                "entity_id": entity_map["Sri Vinayaka Borewells"].id if "Sri Vinayaka Borewells" in entity_map else None,
                "quantity_or_units": 1,
                "revenue_amount": 12500.0,
                "expense_cost": 4800.0,
                "credit_pending": 0.0,
                "customer_impression": "positive",
                "notes": "Repeat farmer customer; compressor flushing completed in 3 hours",
            },
            {
                "business_role": "service_provider",
                "business_name": "Ravi Submersible & Borewell Pump Works",
                "district": "Tumakuru",
                "entry_date": d1,
                "item_or_service_name": "5HP Submersible Pump Lifting & Copper Rewinding",
                "entity_id": entity_map["Ravi Submersible & Borewell Pump Works"].id if "Ravi Submersible & Borewell Pump Works" in entity_map else None,
                "quantity_or_units": 1,
                "revenue_amount": 7800.0,
                "expense_cost": 3400.0,
                "credit_pending": 1500.0,
                "customer_impression": "positive",
                "notes": "Replaced thrust bearing, oil seal, and copper winding",
            },
        ]
        for b in biz_entries:
            db.add(models.BusinessLedgerEntry(**b))
        db.commit()


def _resolve_admin_seed_fields():
    """Resolve Admin Governance user fields from environment / config."""
    import config

    login_id = (os.getenv("ADMIN_LOGIN_ID") or getattr(config, "ADMIN_LOGIN_ID", "ADMIN-KA-01") or "ADMIN-KA-01").strip()
    admin_pin = (os.getenv("ADMIN_PIN") or getattr(config, "ADMIN_PIN", "1234") or "1234").strip()
    admin_email = (os.getenv("ADMIN_EMAIL") or getattr(config, "ADMIN_EMAIL", "admin@farmadvisor.in") or "admin@farmadvisor.in").strip()
    admin_phone = (os.getenv("ADMIN_PHONE") or getattr(config, "ADMIN_PHONE", "+919900000001") or "+919900000001").strip()

    entity_id = login_id
    if "@" in login_id:
        admin_email = login_id
        entity_id = "ADMIN-KA-01"
    else:
        digits = "".join(ch for ch in login_id if ch.isdigit())
        if len(digits) >= 10 and login_id.lstrip("+").isdigit():
            admin_phone = f"+91{digits[-10:]}" if len(digits) == 10 else f"+{digits}"
            entity_id = "ADMIN-KA-01"

    return {
        "role": "admin",
        "full_name": "Platform Administrator",
        "phone_number": admin_phone,
        "pin_hash": hash_pin_salted(admin_pin, "seed_admin_salt_01"),
        "village_or_city": "Bengaluru HQ, Karnataka",
        "linked_entity_id": entity_id,
        "business_or_license_info": admin_email,
    }


def seed_users(db):
    """Seed default commercial role accounts and Platform Admin idempotently."""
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
            "subscription_plan": "monthly_pass",
            "subscription_expires_at": utc_now() + timedelta(days=30),
        },
        {
            "role": "agri_shop",
            "full_name": "Raitha Mitra Agro Centre",
            "phone_number": "+919845077666",
            "pin_hash": hash_pin_salted("1234", "seed_shop_salt_02"),
            "village_or_city": "Shivamogga, Karnataka",
            "linked_entity_id": "SHOP-KA-02",
            "business_or_license_info": "LIC-KAR-88495",
            "subscription_plan": "free",
            "subscription_expires_at": None,
        },
        {
            "role": "service_provider",
            "full_name": "Manjunath Borewells & Pumps",
            "phone_number": "+919845055443",
            "pin_hash": hash_pin_salted("1234", "seed_service_salt_01"),
            "village_or_city": "Tumakuru, Karnataka",
            "linked_entity_id": "SRV-KA-01",
            "business_or_license_info": "Borewell & Motor Specialist",
            "subscription_plan": "free",
            "subscription_expires_at": None,
        },
    ]
    existing_pairs = {
        (u.phone_number, u.role)
        for u in db.query(models.User.phone_number, models.User.role).all()
    }
    added = False
    for su in seeded_users:
        if (su["phone_number"], su["role"]) in existing_pairs:
            continue
        db.add(models.User(**su, is_verified=True))
        existing_pairs.add((su["phone_number"], su["role"]))
        added = True

    admin_data = _resolve_admin_seed_fields()
    existing_admin = db.query(models.User).filter(models.User.role == "admin").first()
    if existing_admin is None:
        db.add(models.User(**admin_data, is_verified=True))
        added = True
    else:
        changed = False
        for field in ("phone_number", "linked_entity_id", "business_or_license_info", "pin_hash"):
            if getattr(existing_admin, field) != admin_data[field]:
                setattr(existing_admin, field, admin_data[field])
                changed = True
        if changed:
            added = True

    if added:
        db.commit()


def seed_shop_inventory(db):
    """Seed realistic shop & service-provider inventory items and ensure demo Monthly Pass."""
    if db.query(models.ShopInventoryItem).count() > 0:
        return

    annapurna = (
        db.query(models.User)
        .filter(models.User.role == "agri_shop", models.User.linked_entity_id == "SHOP-KA-01")
        .first()
    )
    raitha_mitra = (
        db.query(models.User)
        .filter(models.User.role == "agri_shop", models.User.linked_entity_id == "SHOP-KA-02")
        .first()
    )
    manjunath = (
        db.query(models.User)
        .filter(models.User.role == "service_provider", models.User.linked_entity_id == "SRV-KA-01")
        .first()
    )

    # Ensure primary demo shop has an active 30-day Monthly Pass for priority ranking demo
    if annapurna is not None:
        annapurna.subscription_plan = "monthly_pass"
        annapurna.subscription_expires_at = utc_now() + timedelta(days=30)

    def _find_catalog_id(name_part: str):
        ent = (
            db.query(models.CatalogEntity)
            .filter(models.CatalogEntity.name.ilike(f"%{name_part}%"))
            .first()
        )
        return ent.id if ent else None

    items = []
    if annapurna is not None:
        items.extend([
            {
                "seller_user_id": annapurna.id,
                "catalog_entity_id": _find_catalog_id("VST"),
                "item_name": "VST Shakti 13HP Power Tiller",
                "category": "machinery",
                "brand_or_model": "VST Shakti 130DI",
                "unit": "unit",
                "selling_price_inr": 178500.0,
                "mrp_inr": 192000.0,
                "available_stock": 4,
                "is_out_of_stock": False,
            },
            {
                "seller_user_id": annapurna.id,
                "catalog_entity_id": _find_catalog_id("Brush Cutter"),
                "item_name": "Honda 4-Stroke Brush Cutter",
                "category": "tools",
                "brand_or_model": "Honda UMK435T",
                "unit": "unit",
                "selling_price_inr": 23500.0,
                "mrp_inr": 26500.0,
                "available_stock": 7,
                "is_out_of_stock": False,
            },
            {
                "seller_user_id": annapurna.id,
                "catalog_entity_id": _find_catalog_id("Sprayer"),
                "item_name": "Knapsack Battery Sprayer 16L",
                "category": "tools",
                "brand_or_model": "Neptune Dual-Motor 12V",
                "unit": "unit",
                "selling_price_inr": 3450.0,
                "mrp_inr": 4200.0,
                "available_stock": 14,
                "is_out_of_stock": False,
            },
            {
                "seller_user_id": annapurna.id,
                "catalog_entity_id": _find_catalog_id("5HP"),
                "item_name": "5HP Submersible Pump Set",
                "category": "water_pump",
                "brand_or_model": "Kirloskar KS4P-0512",
                "unit": "set",
                "selling_price_inr": 26800.0,
                "mrp_inr": 29500.0,
                "available_stock": 5,
                "is_out_of_stock": False,
            },
            {
                "seller_user_id": annapurna.id,
                "catalog_entity_id": None,
                "item_name": "2HP Electric Chaff Cutter",
                "category": "machinery",
                "brand_or_model": "KisanKraft Heavy Duty 3-Blade",
                "unit": "unit",
                "selling_price_inr": 19200.0,
                "mrp_inr": 21500.0,
                "available_stock": 0,
                "is_out_of_stock": True,
            },
        ])

    if raitha_mitra is not None:
        items.extend([
            {
                "seller_user_id": raitha_mitra.id,
                "catalog_entity_id": _find_catalog_id("VST"),
                "item_name": "VST Shakti 13HP Power Tiller",
                "category": "machinery",
                "brand_or_model": "VST Shakti 130DI",
                "unit": "unit",
                "selling_price_inr": 176900.0,
                "mrp_inr": 192000.0,
                "available_stock": 2,
                "is_out_of_stock": False,
            },
            {
                "seller_user_id": raitha_mitra.id,
                "catalog_entity_id": _find_catalog_id("Sprayer"),
                "item_name": "Knapsack Battery Sprayer 16L",
                "category": "tools",
                "brand_or_model": "Aspee Electro 16L",
                "unit": "unit",
                "selling_price_inr": 3300.0,
                "mrp_inr": 4000.0,
                "available_stock": 6,
                "is_out_of_stock": False,
            },
        ])

    if manjunath is not None:
        items.extend([
            {
                "seller_user_id": manjunath.id,
                "catalog_entity_id": _find_catalog_id("5HP"),
                "item_name": "5HP Submersible Pump Set",
                "category": "water_pump",
                "brand_or_model": "Texmo Taro 5HP 10-Stage",
                "unit": "set",
                "selling_price_inr": 25900.0,
                "mrp_inr": 28800.0,
                "available_stock": 3,
                "is_out_of_stock": False,
            },
            {
                "seller_user_id": manjunath.id,
                "catalog_entity_id": None,
                "item_name": "HDPE Borewell Column Pipe (1.5 inch)",
                "category": "inputs",
                "brand_or_model": "Ashirvad Heavy Gauge (10ft)",
                "unit": "pipe",
                "selling_price_inr": 1150.0,
                "mrp_inr": 1320.0,
                "available_stock": 28,
                "is_out_of_stock": False,
            },
        ])

    for item in items:
        db.add(models.ShopInventoryItem(**item))
    db.commit()


def seed_agri_demand_signals(db):
    """Seed realistic anonymized demand & outbreak signals when table is empty (no PII)."""
    if db.query(models.AgriDemandSignal).count() > 0:
        return

    now = utc_now()
    rows = []

    def _add_batch(
        count: int,
        days_ago_list: list[int],
        signal_source: str,
        crop_name: str,
        issue: str,
        input_category: str,
        molecule: str,
        district: str,
        taluk: str,
    ):
        for i in range(count):
            d_ago = days_ago_list[i % len(days_ago_list)]
            rows.append(
                models.AgriDemandSignal(
                    signal_source=signal_source,
                    crop_name=crop_name,
                    detected_issue_or_topic=issue,
                    input_category=input_category,
                    recommended_molecule_or_product=molecule,
                    district=district,
                    taluk=taluk,
                    created_at=now - timedelta(days=d_ago, hours=(i * 3) % 20),
                )
            )

    # Hassan (surging Areca Nut Koleroga & Paddy Leaf Blast + steady Neem Cake + low-vol Tomato thrips)
    _add_batch(8, [1, 1, 2, 2, 3, 4, 5, 6], "scanner_disease", "Areca Nut", "Fruit Rot / Koleroga", "fungicide", "Bordeaux Mixture / Copper Oxychloride", "Hassan", "Sakleshpur")
    _add_batch(6, [10, 14, 18, 22, 27, 32], "scanner_disease", "Areca Nut", "Fruit Rot / Koleroga", "fungicide", "Bordeaux Mixture / Copper Oxychloride", "Hassan", "Sakleshpur")
    _add_batch(6, [1, 2, 3, 4, 5, 6], "whatsapp_query", "Paddy", "Leaf Blast", "fungicide", "Tricyclazole 75% WP", "Hassan", "Arkalgud")
    _add_batch(5, [12, 16, 20, 25, 31], "voice_search", "Paddy", "Leaf Blast", "fungicide", "Tricyclazole 75% WP", "Hassan", "Arkalgud")
    _add_batch(7, [1, 2, 3, 3, 4, 5, 6], "scanner_chemical", "Coconut", "Nitrogen Deficiency", "fertilizer", "NPK 19:19:19", "Hassan", "Arsikere")
    _add_batch(10, [9, 12, 15, 18, 21, 24, 27, 29, 31, 34], "text_search", "Coconut", "Nitrogen Deficiency", "fertilizer", "NPK 19:19:19", "Hassan", "Arsikere")
    _add_batch(6, [1, 2, 4, 5, 6, 6], "scanner_soil", "Areca Nut", "Low Soil Organic Matter", "manure_organic", "Neem Cake", "Hassan", "Belur")
    _add_batch(12, [9, 11, 13, 15, 17, 19, 21, 23, 25, 28, 30, 33], "text_search", "Areca Nut", "Low Soil Organic Matter", "manure_organic", "Neem Cake", "Hassan", "Belur")
    _add_batch(3, [1, 3, 5], "scanner_disease", "Tomato", "Sucking Pests (Thrips/Aphids)", "insecticide", "Imidacloprid 17.8% SL", "Hassan", "Channarayapatna")

    # Shivamogga (Areca Nut Koleroga & Ginger Rhizome Rot surge)
    _add_batch(9, [1, 1, 2, 2, 3, 4, 4, 5, 6], "scanner_disease", "Areca Nut", "Fruit Rot / Koleroga", "fungicide", "Bordeaux Mixture / Copper Oxychloride", "Shivamogga", "Sagara")
    _add_batch(7, [10, 14, 18, 22, 26, 30, 34], "whatsapp_query", "Areca Nut", "Fruit Rot / Koleroga", "fungicide", "Bordeaux Mixture / Copper Oxychloride", "Shivamogga", "Thirthahalli")
    _add_batch(6, [1, 2, 3, 4, 5, 6], "scanner_disease", "Ginger", "Root / Rhizome Rot", "fungicide", "Metalaxyl + Mancozeb", "Shivamogga", "Sagara")
    _add_batch(5, [11, 16, 21, 26, 32], "voice_search", "Ginger", "Root / Rhizome Rot", "fungicide", "Metalaxyl + Mancozeb", "Shivamogga", "Sagara")

    # Dharwad (Onion / Chilli Blight & Fertilizer demand)
    _add_batch(7, [1, 2, 2, 3, 4, 5, 6], "scanner_disease", "Chilli", "Sucking Pests (Thrips/Aphids)", "insecticide", "Imidacloprid 17.8% SL", "Dharwad", "Hubballi")
    _add_batch(6, [10, 15, 20, 24, 29, 33], "text_search", "Chilli", "Sucking Pests (Thrips/Aphids)", "insecticide", "Imidacloprid 17.8% SL", "Dharwad", "Hubballi")
    _add_batch(5, [1, 2, 4, 5, 6], "scanner_chemical", "Onion", "Early / Late Blight", "fungicide", "Mancozeb 75% WP", "Dharwad", "Dharwad")
    _add_batch(6, [11, 15, 19, 23, 28, 33], "whatsapp_query", "Onion", "Early / Late Blight", "fungicide", "Mancozeb 75% WP", "Dharwad", "Dharwad")

    db.add_all(rows)
    db.commit()


def seed():
    db = SessionLocal()
    try:
        seed_users(db)
        seed_commodities(db)
        cleanup_synthetic_market_data(db)
        seed_news_articles(db)
        seed_dairy_module(db)
        seed_dairy_members(db)
        seed_notifications(db)
        seed_farm_ledger(db)
        seed_alternative_crop_benchmarks(db)
        seed_service_contacts(db)
        seed_vet_doctors(db)
        seed_cattle_listings(db)
        seed_livestock_pet_listings(db)
        seed_wealth_plan_profile(db)
        seed_catalog_and_success_rates(db)
        seed_shop_inventory(db)
        seed_agri_demand_signals(db)
        print("✅ Farm Advisor Sprint 1, 2, 3 & 5 database successfully seeded!")
    finally:
        db.close()


if __name__ == "__main__":
    seed()
