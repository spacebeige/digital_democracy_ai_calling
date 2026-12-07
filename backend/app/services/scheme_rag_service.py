"""Government Scheme Source Registry, Ingestion, Chunking, Embedding, and Hybrid Retrieval."""

from __future__ import annotations

from datetime import datetime
import hashlib
import html as html_lib
import json
import logging
import math
import re
from typing import Any, Optional
from urllib.parse import urljoin

import httpx
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.models import SchemeDocument, SchemeRegistry, SchemeSourceRegistry

logger = logging.getLogger(__name__)


_DEFAULT_OFFICIAL_SOURCES: list[dict[str, str]] = [
    {
        "source_name": "myScheme National Portal",
        "source_url": "https://www.myscheme.gov.in/",
        "source_type": "myscheme",
        "government_level": "central",
        "state": "ALL",
    },
    {
        "source_name": "National Portal of India — Schemes",
        "source_url": "https://www.india.gov.in/my-government/schemes",
        "source_type": "india_gov",
        "government_level": "central",
        "state": "ALL",
    },
    {
        "source_name": "myScheme Maharashtra State Portal",
        "source_url": "https://www.myscheme.gov.in/search/state/Maharashtra",
        "source_type": "myscheme",
        "government_level": "state",
        "state": "Maharashtra",
    },
    {
        "source_name": "MahaDBT Maharashtra Portal",
        "source_url": "https://mahadbt.maharashtra.gov.in/",
        "source_type": "mahadbt",
        "government_level": "state",
        "state": "Maharashtra",
    },
]


# Curated, source-attributed official Central & Maharashtra scheme records
# Never overwrite source facts with LLM-generated assumptions.
_VERIFIED_OFFICIAL_SCHEMES: list[dict[str, Any]] = [
    {
        "scheme_id": "pmay-gramin",
        "official_name": "Pradhan Mantri Awaas Yojana - Gramin (PMAY-G)",
        "alternate_names": ["PMAY-G", "Indira Awaas", "Rural Housing Scheme", "Gharkul Yojana"],
        "description": "Financial assistance for houseless rural families and those living in kutcha/dilapidated houses to construct a pucca house with basic amenities.",
        "administering_ministry": "Ministry of Rural Development, Government of India",
        "department": "Rural Development & Panchayati Raj",
        "government_level": "central",
        "state": "ALL",
        "district_scope": "rural",
        "beneficiary_categories": ["rural_houseless", "kutcha_house_resident", "EWS", "BPL"],
        "eligibility_criteria": {
            "summary": "Houseless rural households or families living in 0, 1, or 2 room kutcha houses as per SECC 2011 / Awaas+ list; must not own a pucca house.",
            "residence_type": "rural",
            "owns_pucca_house": False,
        },
        "income_requirements": "BPL / SECC 2011 / Awaas+ deprivation criteria",
        "age_requirements": "18+ years (head of household)",
        "gender_requirements": "All (priority to female-headed households)",
        "education_requirements": None,
        "occupation_requirements": None,
        "benefits": "Financial assistance for pucca house construction plus 90-95 person-days of unskilled wage support under MGNREGA and toilet construction support.",
        "benefit_amount": "Rs. 1,20,000 (plain areas) / Rs. 1,30,000 (hilly/IAP areas)",
        "application_procedure": "Verification through Gram Sabha based on SECC 2011 / Awaas+ survey; registration via Gram Panchayat / Block Development Office on pmayg.nic.in.",
        "required_documents": ["Aadhaar Card", "Job Card (MGNREGA)", "Bank Account Details", "Consent/Affidavit of no pucca house", "SECC/Awaas+ verification"],
        "application_url": "https://pmayg.nic.in/",
        "official_source_url": "https://www.myscheme.gov.in/schemes/pmay-g",
        "source_type": "myscheme",
    },
    {
        "scheme_id": "pmay-urban",
        "official_name": "Pradhan Mantri Awaas Yojana - Urban (PMAY-U)",
        "alternate_names": ["PMAY-U", "Urban Housing Assistance", "House Construction Subsidy"],
        "description": "Housing assistance and interest subsidy for Economically Weaker Section (EWS), Low Income Group (LIG), and Middle Income Group urban families.",
        "administering_ministry": "Ministry of Housing and Urban Affairs, Government of India",
        "department": "Urban Housing & Municipal Administration",
        "government_level": "central",
        "state": "ALL",
        "district_scope": "urban",
        "beneficiary_categories": ["EWS", "LIG", "urban_houseless"],
        "eligibility_criteria": {
            "summary": "Urban family must not own a pucca house anywhere in India; annual household income up to Rs. 3,00,000 for EWS or Rs. 6,00,000 for LIG.",
            "residence_type": "urban",
            "owns_pucca_house": False,
            "max_income": 600000,
        },
        "income_requirements": "EWS: up to Rs. 3 lakh/year; LIG: Rs. 3-6 lakh/year",
        "age_requirements": "18+ years",
        "gender_requirements": "All (female ownership/co-ownership encouraged)",
        "education_requirements": None,
        "occupation_requirements": None,
        "benefits": "Central assistance for Beneficiary-Led Construction (BLC), Affordable Housing in Partnership (AHP), or Credit Linked Subsidy.",
        "benefit_amount": "Up to Rs. 1,50,000 to Rs. 2,50,000 central/state assistance (varies by vertical)",
        "application_procedure": "Apply online at pmaymis.gov.in or via Urban Local Body / Common Service Centre (CSC).",
        "required_documents": ["Aadhaar Card", "Income Certificate", "Address Proof", "Land/Property Document (for BLC)", "Bank Account Passbook"],
        "application_url": "https://pmaymis.gov.in/",
        "official_source_url": "https://www.myscheme.gov.in/schemes/pmay-u",
        "source_type": "myscheme",
    },
    {
        "scheme_id": "maharashtra-ramai-awas",
        "official_name": "Ramai Awas (Gharkul) Yojana — Maharashtra",
        "alternate_names": ["Ramai Awas", "Maharashtra Gharkul Yojana", "घरकुल योजना"],
        "description": "Maharashtra State housing assistance scheme for Scheduled Caste and Neo-Buddhist families in rural and urban areas to build pucca houses.",
        "administering_ministry": "Social Justice and Special Assistance Department, Government of Maharashtra",
        "department": "Social Justice and Special Assistance Department",
        "government_level": "state",
        "state": "Maharashtra",
        "district_scope": "all_districts",
        "beneficiary_categories": ["SC", "Neo-Buddhist", "Maharashtra_resident"],
        "eligibility_criteria": {
            "summary": "Domicile of Maharashtra, belonging to SC or Neo-Buddhist category, houseless or living in kutcha house, within prescribed income limit.",
            "state": "Maharashtra",
            "owns_pucca_house": False,
            "max_income": 300000,
        },
        "income_requirements": "Annual income within prescribed rural/urban BPL/EWS limit",
        "age_requirements": "18+ years",
        "gender_requirements": "All",
        "education_requirements": None,
        "occupation_requirements": None,
        "benefits": "Direct financial grant for construction of a pucca house in Maharashtra.",
        "benefit_amount": "Rs. 1,20,000 to Rs. 2,50,000 (rural/urban norms)",
        "application_procedure": "Apply through Gram Panchayat (rural) or Municipal Corporation/Council (urban) and Social Welfare Office.",
        "required_documents": ["Domicile Certificate", "Caste Certificate", "Income Certificate", "Aadhaar Card", "7/12 extract or house ownership proof"],
        "application_url": "https://sjsa.maharashtra.gov.in/",
        "official_source_url": "https://www.myscheme.gov.in/search/state/Maharashtra",
        "source_type": "state_portal",
    },
    {
        "scheme_id": "mahadbt-post-matric-scholarship",
        "official_name": "MahaDBT Post-Matric Scholarship & Tuition Fee Reimbursement (Maharashtra)",
        "alternate_names": ["MahaDBT Scholarship", "Rajarshi Shahu Maharaj Shikshan Shulkh Shishyavritti", "शिष्यवृत्ती"],
        "description": "State scholarship and tuition/examination fee reimbursement for students in Maharashtra pursuing post-matriculation, diploma, undergraduate, and postgraduate education.",
        "administering_ministry": "Government of Maharashtra (Social Justice / Higher & Technical Education / Tribal / OBC Departments)",
        "department": "Higher and Technical Education & Social Justice",
        "government_level": "state",
        "state": "Maharashtra",
        "district_scope": "all_districts",
        "beneficiary_categories": ["student", "girl_student", "SC", "ST", "OBC", "EBC", "SEBC"],
        "eligibility_criteria": {
            "summary": "Student domiciled in Maharashtra, admitted to recognized post-matric course via CAP/authorized process, family annual income within scheme threshold (typically Rs. 2.5L to Rs. 8L depending on category).",
            "state": "Maharashtra",
            "occupation": "student",
            "max_income": 800000,
        },
        "income_requirements": "Up to Rs. 2,50,000 (SC/ST) or up to Rs. 8,00,000 (EBC/OBC fee reimbursement)",
        "age_requirements": "Post-matric students (typically 15+ years)",
        "gender_requirements": "All (dedicated girl-student tuition fee waivers available)",
        "education_requirements": "10th passed; enrolled in Class 11/12, Diploma, Degree, or PG",
        "occupation_requirements": "student",
        "benefits": "Tuition fee reimbursement, exam fee coverage, and monthly maintenance allowance via DBT.",
        "benefit_amount": "50% to 100% tuition fee reimbursement + maintenance allowance",
        "application_procedure": "Register and apply online at mahadbt.maharashtra.gov.in using Aadhaar-seeded bank account and institute verification.",
        "required_documents": ["Aadhaar Card", "Domicile Certificate", "Income Certificate", "Previous Marksheet", "Bonafide/Fee Receipt", "Caste Certificate (if applicable)"],
        "application_url": "https://mahadbt.maharashtra.gov.in/",
        "official_source_url": "https://mahadbt.maharashtra.gov.in/",
        "source_type": "mahadbt",
    },
    {
        "scheme_id": "nsp-pragati-girl-scholarship",
        "official_name": "Pragati Scholarship Scheme for Girl Students (AICTE / NSP)",
        "alternate_names": ["Pragati Girl Child Scholarship", "AICTE Pragati", "मुलींच्या शिक्षणासाठी शिष्यवृत्ती"],
        "description": "Central scholarship supporting girl students pursuing technical diploma or degree courses in AICTE-approved institutions.",
        "administering_ministry": "Ministry of Education / AICTE, Government of India",
        "department": "Department of Higher Education",
        "government_level": "central",
        "state": "ALL",
        "district_scope": "all",
        "beneficiary_categories": ["girl_student", "technical_education"],
        "eligibility_criteria": {
            "summary": "Girl student admitted to 1st year of AICTE-approved diploma or degree course; max two girls per family; annual family income not exceeding Rs. 8,00,000.",
            "gender": "female",
            "occupation": "student",
            "max_income": 800000,
        },
        "income_requirements": "Annual family income <= Rs. 8,00,000",
        "age_requirements": "Enrolled in 1st year Diploma/Degree",
        "gender_requirements": "Female",
        "education_requirements": "Admitted to AICTE-approved technical Diploma or Degree",
        "occupation_requirements": "student",
        "benefits": "Annual scholarship for tuition, books, and equipment via DBT.",
        "benefit_amount": "Rs. 50,000 per annum",
        "application_procedure": "Apply online through the National Scholarship Portal (scholarships.gov.in) during the annual application window.",
        "required_documents": ["Aadhaar Card", "10th/12th Marksheet", "Family Income Certificate", "Admission Letter", "Bank Passbook"],
        "application_url": "https://scholarships.gov.in/",
        "official_source_url": "https://www.myscheme.gov.in/schemes/psgs",
        "source_type": "myscheme",
    },
    {
        "scheme_id": "ignoaps-old-age-pension",
        "official_name": "Indira Gandhi National Old Age Pension Scheme (IGNOAPS)",
        "alternate_names": ["NSAP Old Age Pension", "Senior Citizen Pension", "वृद्धापकाळ पेन्शन"],
        "description": "Monthly central pension assistance for senior citizens belonging to Below Poverty Line (BPL) households.",
        "administering_ministry": "Ministry of Rural Development, Government of India",
        "department": "Social Welfare / NSAP",
        "government_level": "central",
        "state": "ALL",
        "district_scope": "all",
        "beneficiary_categories": ["senior_citizen", "BPL"],
        "eligibility_criteria": {
            "summary": "Indian citizen aged 60 years or above belonging to a household living Below Poverty Line (BPL).",
            "min_age": 60,
        },
        "income_requirements": "Below Poverty Line (BPL) household",
        "age_requirements": "60 years and above",
        "gender_requirements": "All",
        "education_requirements": None,
        "occupation_requirements": None,
        "benefits": "Monthly pension transferred directly to bank/post office account (often topped up by State schemes).",
        "benefit_amount": "Rs. 200/month (age 60-79), Rs. 500/month (80+), plus state top-up",
        "application_procedure": "Apply through Gram Panchayat / Tehsil / Municipal Social Welfare office or state NSAP portal.",
        "required_documents": ["Aadhaar Card", "Age Proof", "BPL Card / Ration Card", "Bank Passbook"],
        "application_url": "https://nsap.nic.in/",
        "official_source_url": "https://www.myscheme.gov.in/schemes/ignoaps",
        "source_type": "myscheme",
    },
    {
        "scheme_id": "maharashtra-shravanbal-pension",
        "official_name": "Shravanbal Seva State Pension Scheme — Maharashtra",
        "alternate_names": ["Shravanbal Pension", "Sanjay Gandhi Niradhar Yojana", "श्रावणबाळ पेन्शन योजना"],
        "description": "Maharashtra State monthly financial pension for destitute senior citizens (65+) and vulnerable individuals without family support.",
        "administering_ministry": "Social Justice and Special Assistance Department, Government of Maharashtra",
        "department": "Social Justice and Special Assistance Department",
        "government_level": "state",
        "state": "Maharashtra",
        "district_scope": "all_districts",
        "beneficiary_categories": ["senior_citizen", "destitute", "widow", "Maharashtra_resident"],
        "eligibility_criteria": {
            "summary": "Resident of Maharashtra for at least 15 years, age 65+ (Shravanbal) or destitute/widow/disabled (Sanjay Gandhi Niradhar), annual income within prescribed limit.",
            "state": "Maharashtra",
            "min_age": 60,
            "max_income": 21000,
        },
        "income_requirements": "Annual income <= Rs. 21,000 (or BPL list)",
        "age_requirements": "65+ years (Shravanbal); 18-65 (Sanjay Gandhi Niradhar)",
        "gender_requirements": "All",
        "education_requirements": None,
        "occupation_requirements": None,
        "benefits": "Monthly state pension via DBT.",
        "benefit_amount": "Rs. 1,500 per month (with Central/State combined support)",
        "application_procedure": "Submit application at Tehsil Office / Setu Kendra / Aaple Sarkar portal (aaplesarkar.mahaonline.gov.in).",
        "required_documents": ["Aadhaar Card", "Age Certificate", "Income Certificate / BPL Proof", "15-year Residence Proof", "Bank Account"],
        "application_url": "https://aaplesarkar.mahaonline.gov.in/",
        "official_source_url": "https://www.myscheme.gov.in/search/state/Maharashtra",
        "source_type": "state_portal",
    },
    {
        "scheme_id": "pmksy-per-drop-more-crop",
        "official_name": "Pradhan Mantri Krishi Sinchayee Yojana (PMKSY) — Per Drop More Crop",
        "alternate_names": ["PMKSY Micro Irrigation", "Drip Irrigation Subsidy", "शेतकरी सिंचन अनुदान"],
        "description": "Financial subsidy to farmers for installing drip and sprinkler micro-irrigation systems to improve farm water efficiency.",
        "administering_ministry": "Ministry of Agriculture & Farmers Welfare, Government of India",
        "department": "Agriculture Department",
        "government_level": "central",
        "state": "ALL",
        "district_scope": "all",
        "beneficiary_categories": ["farmer", "small_marginal_farmer"],
        "eligibility_criteria": {
            "summary": "Cultivable agricultural landholder / farmer with valid land record (7/12) and water source.",
            "is_farmer": True,
            "occupation": "farmer",
        },
        "income_requirements": "No strict income cap (higher subsidy % for small & marginal farmers)",
        "age_requirements": "18+ years",
        "gender_requirements": "All",
        "education_requirements": None,
        "occupation_requirements": "farmer",
        "benefits": "Subsidy on drip and sprinkler micro-irrigation equipment.",
        "benefit_amount": "45% to 55% central/state subsidy (up to 80% with Maharashtra state top-up for SC/ST/small farmers)",
        "application_procedure": "Apply via State Agriculture portal (mahadbt.maharashtra.gov.in Farmer Schemes in Maharashtra) or District Agriculture Office.",
        "required_documents": ["Aadhaar Card", "7/12 Land Extract & 8A", "Bank Passbook", "Caste Certificate (if SC/ST)", "Quotation from authorized vendor"],
        "application_url": "https://mahadbt.maharashtra.gov.in/Farmer/Login/Login",
        "official_source_url": "https://www.myscheme.gov.in/schemes/pmksy-pdmc",
        "source_type": "myscheme",
    },
    {
        "scheme_id": "pm-kisan",
        "official_name": "Pradhan Mantri Kisan Samman Nidhi (PM-KISAN)",
        "alternate_names": ["PM Kisan", "Kisan Samman Nidhi", "किसान सम्मान निधी"],
        "description": "Direct annual income support to landholding farmer families across India.",
        "administering_ministry": "Ministry of Agriculture & Farmers Welfare, Government of India",
        "department": "Agriculture Department",
        "government_level": "central",
        "state": "ALL",
        "district_scope": "all",
        "beneficiary_categories": ["farmer", "landholding_farmer"],
        "eligibility_criteria": {
            "summary": "Landholding farmer family with cultivable landholding in their name (subject to exclusion criteria such as income tax payers / institutional landholders).",
            "is_farmer": True,
            "occupation": "farmer",
        },
        "income_requirements": "Excludes income-tax payers and high-income institutional holders",
        "age_requirements": "18+ years",
        "gender_requirements": "All",
        "education_requirements": None,
        "occupation_requirements": "farmer",
        "benefits": "Direct income transfer in three equal four-monthly installments.",
        "benefit_amount": "Rs. 6,000 per year (3 installments of Rs. 2,000)",
        "application_procedure": "Register via pmkisan.gov.in, Common Service Centre (CSC), or local Agriculture/Patwari office with e-KYC.",
        "required_documents": ["Aadhaar Card", "Landholding Record (7/12)", "Aadhaar-seeded Bank Account"],
        "application_url": "https://pmkisan.gov.in/",
        "official_source_url": "https://www.myscheme.gov.in/schemes/pm-kisan",
        "source_type": "myscheme",
    },
    {
        "scheme_id": "pmjay-ayushman-bharat",
        "official_name": "Ayushman Bharat - Pradhan Mantri Jan Arogya Yojana (AB-PMJAY) / MJPJAY",
        "alternate_names": ["Ayushman Bharat", "PM-JAY", "MJPJAY Maharashtra", "आरोग्य विमा"],
        "description": "Cashless secondary and tertiary hospitalization health coverage at empanelled public and private hospitals.",
        "administering_ministry": "Ministry of Health & Family Welfare / State Health Assurance Society",
        "department": "Public Health Department",
        "government_level": "central",
        "state": "ALL",
        "district_scope": "all",
        "beneficiary_categories": ["BPL", "SECC_eligible", "ration_card_holder", "senior_citizen_70+"],
        "eligibility_criteria": {
            "summary": "Families listed under SECC 2011 / eligible ration card holders (and all citizens aged 70+ under AB-PMJAY expansion; yellow/orange ration card holders in Maharashtra MJPJAY).",
        },
        "income_requirements": "SECC 2011 / Yellow or Orange Ration Card (Maharashtra)",
        "age_requirements": "All ages (universal for 70+)",
        "gender_requirements": "All",
        "education_requirements": None,
        "occupation_requirements": None,
        "benefits": "Cashless inpatient hospitalization coverage across empanelled hospitals.",
        "benefit_amount": "Up to Rs. 5,00,000 per family per year",
        "application_procedure": "Verify eligibility at beneficiary.nha.gov.in or visit an empanelled hospital Ayushman Mitra / CSC.",
        "required_documents": ["Aadhaar Card", "Ration Card", "PMJAY / MJPJAY E-Card"],
        "application_url": "https://beneficiary.nha.gov.in/",
        "official_source_url": "https://www.myscheme.gov.in/schemes/ab-pmjay",
        "source_type": "myscheme",
    },
]


# Multilingual query expansion for semantic + keyword retrieval
_SYNONYM_MAP: dict[str, list[str]] = {
    "house": ["housing", "home", "awaas", "awas", "gharkul", "construction", "build"],
    "ghar": ["housing", "awaas", "gharkul", "house", "home"],
    "घर": ["housing", "awaas", "gharkul", "house"],
    "scholarship": ["education", "student", "tuition", "mahadbt", "pragati", "fee", "school", "college"],
    "शिक्षण": ["education", "scholarship", "student", "girl", "school", "college"],
    "शिक्षणासाठी": ["education", "scholarship", "student", "girl"],
    "मुलीच्या": ["girl", "female", "daughter", "pragati", "education", "scholarship"],
    "beti": ["girl", "female", "daughter", "education", "scholarship"],
    "daughter": ["girl", "female", "education", "scholarship"],
    "girl": ["female", "girl_student", "pragati", "education", "scholarship"],
    "pension": ["old age", "senior", "ignoaps", "shravanbal", "niradhar", "widow", "monthly"],
    "पेन्शन": ["pension", "old age", "senior", "ignoaps", "shravanbal"],
    "आईला": ["mother", "female", "senior", "pension", "widow"],
    "माँ": ["mother", "female", "senior", "pension"],
    "farmer": ["agriculture", "kisan", "irrigation", "crop", "subsidy", "drip"],
    "irrigation": ["sinchayee", "drip", "sprinkler", "pmksy", "water", "farmer", "subsidy"],
    "सिंचन": ["irrigation", "drip", "pmksy", "farmer", "subsidy"],
    "शेतकरी": ["farmer", "agriculture", "kisan", "irrigation", "subsidy"],
    "किसान": ["farmer", "agriculture", "kisan", "pm-kisan", "subsidy"],
    "health": ["hospital", "medical", "ayushman", "pmjay", "mjpjay", "insurance"],
    "आरोग्य": ["health", "hospital", "ayushman", "mjpjay"],
}


def _tokenize(text: str) -> list[str]:
    return re.findall(r"[\w\u0900-\u097F\-]+", (text or "").lower())


def compute_sparse_embedding(text: str) -> dict[str, float]:
    """Compute normalized TF vector with multilingual synonym expansion."""
    tokens = _tokenize(text)
    expanded: list[str] = []
    for tok in tokens:
        expanded.append(tok)
        for syn in _SYNONYM_MAP.get(tok, []):
            expanded.extend(_tokenize(syn))
        # Also match partial stems (e.g., शिक्षणासाठी -> शिक्षण)
        for key, syns in _SYNONYM_MAP.items():
            if len(key) >= 4 and key in tok and key != tok:
                expanded.extend(_tokenize(" ".join(syns)))

    counts: dict[str, float] = {}
    for t in expanded:
        counts[t] = counts.get(t, 0.0) + 1.0
    norm = math.sqrt(sum(v * v for v in counts.values())) or 1.0
    return {k: round(v / norm, 5) for k, v in counts.items()}


def _cosine_similarity(vec_a: dict[str, float], vec_b: dict[str, float]) -> float:
    if not vec_a or not vec_b:
        return 0.0
    if len(vec_a) > len(vec_b):
        vec_a, vec_b = vec_b, vec_a
    return sum(val * vec_b.get(tok, 0.0) for tok, val in vec_a.items())


def _chunk_scheme(scheme: SchemeRegistry) -> list[str]:
    parts = [
        f"{scheme.official_name}. Alternate names: {scheme.alternate_names}.",
        f"Description: {scheme.description}. Department: {scheme.department}. Level: {scheme.government_level}. State: {scheme.state}.",
        f"Eligibility: {scheme.eligibility_criteria}. Income: {scheme.income_requirements}. Occupation: {scheme.occupation_requirements}. Gender: {scheme.gender_requirements}.",
        f"Benefits: {scheme.benefits} ({scheme.benefit_amount}). Documents: {scheme.required_documents}. Application: {scheme.application_procedure}",
    ]
    return [p for p in parts if p.strip()]


def seed_official_sources_and_schemes(db: Session) -> dict[str, int]:
    """Idempotently seed official source registry and normalized scheme catalogue."""
    sources_added = 0
    for src in _DEFAULT_OFFICIAL_SOURCES:
        if not db.query(SchemeSourceRegistry).filter(SchemeSourceRegistry.source_url == src["source_url"]).first():
            db.add(SchemeSourceRegistry(**src))
            sources_added += 1

    schemes_added = 0
    now = datetime.utcnow()
    for item in _VERIFIED_OFFICIAL_SCHEMES:
        existing = db.query(SchemeRegistry).filter(SchemeRegistry.scheme_id == item["scheme_id"]).first()
        if existing:
            continue
        row = SchemeRegistry(
            scheme_id=item["scheme_id"],
            official_name=item["official_name"],
            alternate_names=json.dumps(item["alternate_names"], ensure_ascii=False),
            description=item["description"],
            administering_ministry=item["administering_ministry"],
            department=item["department"],
            government_level=item["government_level"],
            state=item["state"],
            district_scope=item["district_scope"],
            beneficiary_categories=json.dumps(item["beneficiary_categories"], ensure_ascii=False),
            eligibility_criteria=json.dumps(item["eligibility_criteria"], ensure_ascii=False),
            income_requirements=item["income_requirements"],
            age_requirements=item["age_requirements"],
            gender_requirements=item["gender_requirements"],
            education_requirements=item["education_requirements"],
            occupation_requirements=item["occupation_requirements"],
            benefits=item["benefits"],
            benefit_amount=item["benefit_amount"],
            application_procedure=item["application_procedure"],
            required_documents=json.dumps(item["required_documents"], ensure_ascii=False),
            application_url=item["application_url"],
            official_source_url=item["official_source_url"],
            source_type=item["source_type"],
            last_verified_at=now,
            source_status="ACTIVE",
            version=1,
        )
        db.add(row)
        db.flush()

        for idx, chunk in enumerate(_chunk_scheme(row)):
            chash = hashlib.sha256(chunk.encode("utf-8")).hexdigest()
            emb = compute_sparse_embedding(chunk)
            db.add(
                SchemeDocument(
                    scheme_id=row.scheme_id,
                    chunk_index=idx,
                    chunk_text=chunk,
                    content_hash=chash,
                    embedding_json=json.dumps(emb, ensure_ascii=False),
                    source_url=row.official_source_url,
                    version=1,
                )
            )
        schemes_added += 1

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
    return {"sources_added": sources_added, "schemes_added": schemes_added}


def _strip_html(raw_html: str) -> str:
    body = re.sub(r"<(script|style)[^>]*>.*?</\1>", " ", raw_html or "", flags=re.I | re.S)
    txt = html_lib.unescape(re.sub(r"<[^>]+>", " ", body))
    return re.sub(r"\s+", " ", txt).strip()


def _extract_mahadbt_section(text: str, start_kw: str, end_kws: tuple[str, ...]) -> str:
    idx = text.rfind(start_kw)
    if idx == -1:
        return ""
    sub = text[idx + len(start_kw):].strip()
    end_pos = len(sub)
    for ek in end_kws:
        p = sub.find(ek)
        if 0 < p < end_pos:
            end_pos = p
    return sub[:end_pos].strip(" •:-")


def _ingest_mahadbt_catalog(db: Session, base_url: str, raw_html: str, *, max_items: int = 8, timeout_s: float = 10.0) -> int:
    """Parse real MahaDBT scheme links and ingest official scheme detail pages."""
    links = re.findall(r'<a[^>]+href=["\'](/SchemeData/SchemeData\?str=[^"\']+)["\'][^>]*>(.*?)</a>', raw_html, re.I | re.S)
    ingested = 0
    seen_urls: set[str] = set()
    now = datetime.utcnow()

    for rel_href, raw_title in links:
        if ingested >= max_items:
            break
        full_url = urljoin(base_url, html_lib.unescape(rel_href))
        if full_url in seen_urls:
            continue
        seen_urls.add(full_url)
        title = re.sub(r"\s+", " ", html_lib.unescape(re.sub(r"<[^>]+>", " ", raw_title))).strip()
        if len(title) < 6:
            continue

        try:
            detail_resp = httpx.get(full_url, timeout=timeout_s, follow_redirects=True)
            if detail_resp.status_code != 200:
                continue
            clean_txt = _strip_html(detail_resp.text)
            overview = _extract_mahadbt_section(clean_txt, "Overview", ("Benefits", "Eligibility", "Documents Required"))
            benefits = _extract_mahadbt_section(clean_txt, "Benefits", ("Eligibility", "Renewal Policy", "Documents Required"))
            eligibility_txt = _extract_mahadbt_section(clean_txt, "Eligibility", ("Renewal Policy", "Documents Required", "Login to apply"))
            docs_txt = _extract_mahadbt_section(clean_txt, "Documents Required", ("Login to apply", "Related Documents"))

            if not (overview or benefits):
                continue

            slug = "mahadbt-" + re.sub(r"[^a-z0-9]+", "-", title.lower()).strip("-")[:60]
            doc_list = [d.strip(" .") for d in docs_txt.split("•") if d.strip(" .")] if docs_txt else ["Aadhaar Card", "Domicile Certificate", "Income Certificate"]

            existing = db.query(SchemeRegistry).filter(SchemeRegistry.scheme_id == slug).first()
            new_hash = hashlib.sha256(f"{title}|{overview}|{benefits}|{eligibility_txt}|{docs_txt}".encode("utf-8")).hexdigest()

            if existing:
                old_doc = db.query(SchemeDocument).filter(SchemeDocument.scheme_id == slug).first()
                if old_doc and old_doc.content_hash == new_hash:
                    existing.last_verified_at = now
                    continue
                existing.version += 1
                existing.description = overview or title
                existing.benefits = benefits or overview
                existing.eligibility_criteria = json.dumps({"summary": eligibility_txt or overview, "state": "Maharashtra"}, ensure_ascii=False)
                existing.required_documents = json.dumps(doc_list, ensure_ascii=False)
                existing.last_verified_at = now
                existing.source_status = "ACTIVE"
                row = existing
            else:
                row = SchemeRegistry(
                    scheme_id=slug,
                    official_name=title,
                    alternate_names=json.dumps([title, "MahaDBT"], ensure_ascii=False),
                    description=overview or title,
                    administering_ministry="Government of Maharashtra",
                    department="MahaDBT Direct Benefit Transfer",
                    government_level="state",
                    state="Maharashtra",
                    district_scope="all_districts",
                    beneficiary_categories=json.dumps(["Maharashtra_resident", "student"], ensure_ascii=False),
                    eligibility_criteria=json.dumps({"summary": eligibility_txt or overview, "state": "Maharashtra"}, ensure_ascii=False),
                    income_requirements="As per Maharashtra MahaDBT scheme guidelines",
                    age_requirements="As per scheme norms",
                    gender_requirements="All",
                    education_requirements="Post-Matric / as specified",
                    occupation_requirements="student",
                    benefits=benefits or overview,
                    benefit_amount=None,
                    application_procedure="Apply online via mahadbt.maharashtra.gov.in with Aadhaar-seeded bank account.",
                    required_documents=json.dumps(doc_list, ensure_ascii=False),
                    application_url="https://mahadbt.maharashtra.gov.in/",
                    official_source_url=full_url,
                    source_type="mahadbt",
                    last_verified_at=now,
                    source_status="ACTIVE",
                    version=1,
                )
                db.add(row)
                db.flush()

            db.query(SchemeDocument).filter(SchemeDocument.scheme_id == slug).delete()
            for idx, chunk in enumerate(_chunk_scheme(row)):
                db.add(
                    SchemeDocument(
                        scheme_id=row.scheme_id,
                        chunk_index=idx,
                        chunk_text=chunk,
                        content_hash=new_hash,
                        embedding_json=json.dumps(compute_sparse_embedding(chunk), ensure_ascii=False),
                        source_url=full_url,
                        version=row.version,
                    )
                )
            ingested += 1
        except Exception as exc:
            logger.warning("Failed to ingest MahaDBT scheme %s: %s", full_url, exc)
    return ingested


def sync_official_sources(db: Session, *, timeout_s: float = 10.0) -> list[dict[str, Any]]:
    """Perform permitted HTTP GET ingestion against enabled official sources, tracking hash & freshness."""
    seed_official_sources_and_schemes(db)
    sources = db.query(SchemeSourceRegistry).filter(SchemeSourceRegistry.enabled.is_(True)).all()
    results: list[dict[str, Any]] = []
    now = datetime.utcnow()

    for src in sources:
        try:
            resp = httpx.get(src.source_url, timeout=timeout_s, follow_redirects=True)
            body_hash = hashlib.sha256(resp.text.encode("utf-8", errors="ignore")).hexdigest()
            changed = src.content_hash != body_hash
            ingested_count = 0
            if resp.status_code == 200 and src.source_type == "mahadbt":
                ingested_count = _ingest_mahadbt_catalog(db, src.source_url, resp.text, max_items=6, timeout_s=timeout_s)

            src.last_synced_at = now
            src.content_hash = body_hash
            src.last_status = "SYNCED" if resp.status_code == 200 else f"HTTP_{resp.status_code}"
            src.last_error = None if resp.status_code == 200 else f"HTTP {resp.status_code}"
            results.append(
                {
                    "source_name": src.source_name,
                    "source_url": src.source_url,
                    "status": src.last_status,
                    "changed": changed,
                    "ingested_schemes": ingested_count,
                    "synced_at": now.isoformat(),
                }
            )
        except Exception as exc:
            src.last_synced_at = now
            src.last_status = "FAILED"
            src.last_error = f"{type(exc).__name__}: {str(exc)[:200]}"
            results.append(
                {
                    "source_name": src.source_name,
                    "source_url": src.source_url,
                    "status": "FAILED",
                    "error": src.last_error,
                }
            )
    db.commit()
    return results


def retrieve_schemes(
    db: Session,
    *,
    query: str,
    state: Optional[str] = "Maharashtra",
    limit: int = 5,
    include_outdated: bool = False,
) -> list[dict[str, Any]]:
    """Hybrid semantic + keyword + metadata retrieval over SchemeDocument & SchemeRegistry."""
    seed_official_sources_and_schemes(db)
    query_vec = compute_sparse_embedding(query)
    query_tokens = set(query_vec.keys())

    scheme_query = db.query(SchemeRegistry)
    now = datetime.utcnow()
    if not include_outdated:
        scheme_query = scheme_query.filter(
            SchemeRegistry.source_status == "ACTIVE",
            (SchemeRegistry.effective_until.is_(None)) | (SchemeRegistry.effective_until > now),
        )
    schemes = {s.scheme_id: s for s in scheme_query.all()}

    docs = db.query(SchemeDocument).filter(SchemeDocument.scheme_id.in_(list(schemes.keys()))).all() if schemes else []

    best_scores: dict[str, float] = {}
    for doc in docs:
        doc_vec = json.loads(doc.embedding_json or "{}")
        sim = _cosine_similarity(query_vec, doc_vec)
        # Keyword overlap boost
        doc_tokens = set(doc_vec.keys())
        overlap = len(query_tokens & doc_tokens)
        score = sim + (0.08 * overlap)
        if doc.scheme_id not in best_scores or score > best_scores[doc.scheme_id]:
            best_scores[doc.scheme_id] = score

    ranked: list[tuple[float, SchemeRegistry]] = []
    for sid, scheme in schemes.items():
        score = best_scores.get(sid, 0.0)
        if score <= 0.05:
            continue
        if state and scheme.state and scheme.state.lower() == state.lower():
            score += 0.12
        elif scheme.government_level == "central":
            score += 0.05
        if score > 0.08:
            ranked.append((score, scheme))

    ranked.sort(key=lambda pair: pair[0], reverse=True)
    out: list[dict[str, Any]] = []
    for score, s in ranked[:limit]:
        out.append(_serialize_scheme(s, relevance_score=round(score, 4)))
    return out


def _serialize_scheme(s: SchemeRegistry, relevance_score: Optional[float] = None) -> dict[str, Any]:
    return {
        "scheme_id": s.scheme_id,
        "official_name": s.official_name,
        "alternate_names": json.loads(s.alternate_names or "[]"),
        "description": s.description,
        "administering_ministry": s.administering_ministry,
        "department": s.department,
        "government_level": s.government_level,
        "state": s.state,
        "district_scope": s.district_scope,
        "beneficiary_categories": json.loads(s.beneficiary_categories or "[]"),
        "eligibility_criteria": json.loads(s.eligibility_criteria or "{}"),
        "income_requirements": s.income_requirements,
        "age_requirements": s.age_requirements,
        "gender_requirements": s.gender_requirements,
        "education_requirements": s.education_requirements,
        "occupation_requirements": s.occupation_requirements,
        "benefits": s.benefits,
        "benefit_amount": s.benefit_amount,
        "application_procedure": s.application_procedure,
        "required_documents": json.loads(s.required_documents or "[]"),
        "application_url": s.application_url,
        "official_source_url": s.official_source_url,
        "source_type": s.source_type,
        "last_verified_at": s.last_verified_at.isoformat() if s.last_verified_at else None,
        "source_status": s.source_status,
        "version": s.version,
        **({"relevance_score": relevance_score} if relevance_score is not None else {}),
    }
