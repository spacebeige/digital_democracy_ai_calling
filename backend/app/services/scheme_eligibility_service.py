"""Scheme Eligibility Assessment & Progressive Citizen Profile Extraction."""

from __future__ import annotations

import re
from typing import Any, Optional

from pydantic import BaseModel, Field


class CitizenProfileState(BaseModel):
    state: Optional[str] = None
    district: Optional[str] = None
    age: Optional[int] = None
    occupation: Optional[str] = None
    education: Optional[str] = None
    annual_income: Optional[int] = None
    income_range: Optional[str] = None
    employment_status: Optional[str] = None
    is_farmer: Optional[bool] = None
    residence_type: Optional[str] = None  # rural / urban
    owns_pucca_house: Optional[bool] = None
    beneficiary_category: Optional[str] = None
    gender: Optional[str] = None


def extract_profile_from_text(text: str, profile: CitizenProfileState) -> CitizenProfileState:
    """Progressively extract non-sensitive eligibility attributes from citizen utterances."""
    low = (text or "").lower()

    if any(w in low for w in ("maharashtra", "pune", "mumbai", "nagpur", "nashik", "thane", "महाराष्ट्र", "पुणे", "मुंबई")):
        profile.state = "Maharashtra"
        for dist in ("pune", "mumbai", "nagpur", "nashik", "thane"):
            if dist in low:
                profile.district = dist.title()
                break

    if any(w in low for w in ("rural", "village", "gram", "गाव", "ग्रामीण", "गाँव")):
        profile.residence_type = "rural"
    elif any(w in low for w in ("urban", "city", "municipal", "शहर", "नगर")):
        profile.residence_type = "urban"

    age_m = re.search(r"(?:age|aged|years old|वर्ष|वय|साल)\s*[:\-]?\s*(\d{1,3})|(\d{1,3})\s*(?:years old|yrs|वर्ष|वर्षांची|साल)", low)
    if age_m:
        val = int(age_m.group(1) or age_m.group(2))
        if 1 <= val <= 110:
            profile.age = val

    # Income in rupees or lakhs
    lakh_m = re.search(r"(\d+(?:\.\d+)?)\s*(?:lakh|lac|लाख)", low)
    if lakh_m:
        profile.annual_income = int(float(lakh_m.group(1)) * 100000)
        profile.income_range = f"up to Rs. {profile.annual_income:,}"
    else:
        inc_m = re.search(r"(?:income|salary|earn|उत्पन्न|आय)\D{0,15}(\d{4,7})", low)
        if inc_m:
            profile.annual_income = int(inc_m.group(1))
            profile.income_range = f"Rs. {profile.annual_income:,}/year"

    if any(w in low for w in ("farmer", "farming", "agriculture", "शेतकरी", "किसान", "शेती", "खेती")):
        profile.is_farmer = True
        profile.occupation = "farmer"
    elif any(w in low for w in ("student", "college", "diploma", "degree", "studying", "शिक्षण", "विद्यार्थी", "मुलीच्या")):
        profile.occupation = "student"

    if any(w in low for w in ("daughter", "girl", "mother", "female", "woman", "widow", "मुली", "आई", "माँ", "महिला")):
        profile.gender = "female"

    if any(w in low for w in ("kutcha", "no house", "houseless", "rented", "कच्चा घर", "घर नाही")):
        profile.owns_pucca_house = False
    elif any(w in low for w in ("already own a pucca house", "own pucca house")):
        profile.owns_pucca_house = True

    return profile


def check_scheme_eligibility(scheme: dict[str, Any], profile: CitizenProfileState) -> dict[str, Any]:
    """Compare citizen profile against retrieved official scheme criteria."""
    if scheme.get("source_status") != "ACTIVE":
        return {
            "scheme_id": scheme["scheme_id"],
            "official_name": scheme["official_name"],
            "status": "Eligibility cannot be verified",
            "reasons": ["Scheme source record is outdated or unverified; please verify on the official portal."],
            "missing_attributes": [],
            "official_source_url": scheme.get("official_source_url"),
        }

    rules: dict[str, Any] = scheme.get("eligibility_criteria") or {}
    reasons: list[str] = []
    missing: list[str] = []
    ineligible_reasons: list[str] = []

    if "state" in rules and rules["state"] != "ALL":
        if not profile.state:
            missing.append("state")
        elif profile.state.lower() != str(rules["state"]).lower():
            ineligible_reasons.append(f"Scheme is restricted to {rules['state']} residents (citizen state: {profile.state}).")
        else:
            reasons.append(f"State matches ({profile.state}).")

    if "min_age" in rules:
        if profile.age is None:
            missing.append("age")
        elif profile.age < int(rules["min_age"]):
            ineligible_reasons.append(f"Minimum age requirement is {rules['min_age']} years (citizen age: {profile.age}).")
        else:
            reasons.append(f"Age {profile.age} meets minimum {rules['min_age']} years.")

    if "max_income" in rules:
        if profile.annual_income is None:
            missing.append("annual_income")
        elif profile.annual_income > int(rules["max_income"]):
            ineligible_reasons.append(
                f"Annual income Rs. {profile.annual_income:,} exceeds limit Rs. {int(rules['max_income']):,}."
            )
        else:
            reasons.append(f"Annual income Rs. {profile.annual_income:,} is within limit Rs. {int(rules['max_income']):,}.")

    if rules.get("is_farmer") is True:
        if profile.is_farmer is None:
            missing.append("farmer_status")
        elif not profile.is_farmer:
            ineligible_reasons.append("Scheme is restricted to farmers / agricultural landholders.")
        else:
            reasons.append("Farmer status confirmed.")

    if rules.get("owns_pucca_house") is False:
        if profile.owns_pucca_house is None:
            missing.append("existing_housing_status")
        elif profile.owns_pucca_house:
            ineligible_reasons.append("Applicant already owns a pucca house.")
        else:
            reasons.append("Does not own a pucca house.")

    if "gender" in rules:
        if not profile.gender:
            missing.append("gender")
        elif profile.gender.lower() != str(rules["gender"]).lower():
            ineligible_reasons.append(f"Scheme is restricted to {rules['gender']} beneficiaries.")
        else:
            reasons.append(f"Beneficiary gender ({profile.gender}) matches.")

    if ineligible_reasons:
        label = "Appears ineligible based on available criteria"
        all_reasons = ineligible_reasons
    elif missing:
        label = "More information required"
        all_reasons = reasons + [f"Need: {', '.join(missing)}"]
    else:
        label = "Potentially eligible"
        all_reasons = reasons or ["Matches available scheme criteria; final verification rests with the administering authority."]

    return {
        "scheme_id": scheme["scheme_id"],
        "official_name": scheme["official_name"],
        "status": label,
        "reasons": all_reasons,
        "missing_attributes": missing,
        "official_source_url": scheme.get("official_source_url"),
        "application_url": scheme.get("application_url"),
        "last_verified_at": scheme.get("last_verified_at"),
    }


def next_eligibility_question(lang: str, missing_attr: str, scheme_names: list[str]) -> str:
    """Return a concise, natural, spoken follow-up question for a single missing eligibility attribute."""
    joined = ", ".join(scheme_names[:2]) if scheme_names else "relevant schemes"
    questions = {
        "en": {
            "state": f"To check {joined}, which state do you reside in?",
            "age": f"To check eligibility for {joined}, what is the applicant's age?",
            "annual_income": f"What is the approximate annual family income to check {joined}?",
            "existing_housing_status": f"Do you currently own a pucca house, or live in a kutcha/rented house?",
            "farmer_status": "Do you own or cultivate agricultural land?",
            "gender": "Is the applicant male or female?",
        },
        "hi": {
            "state": f"{joined} की पात्रता जांचने के लिए, आप किस राज्य में रहते हैं?",
            "age": f"{joined} के लिए आवेदक की उम्र कितनी है?",
            "annual_income": f"{joined} के लिए परिवार की वार्षिक आय लगभग कितनी है?",
            "existing_housing_status": "क्या आपके पास पहले से पक्का मकान है, या कच्चा/किराए का घर है?",
            "farmer_status": "क्या आपके पास खेती की जमीन है?",
            "gender": "आवेदक महिला हैं या पुरुष?",
        },
        "mr": {
            "state": f"{joined} साठी पात्रता तपासण्यासाठी तुम्ही कोणत्या राज्यात राहता?",
            "age": f"{joined} साठी अर्जदाराचे वय किती आहे?",
            "annual_income": f"{joined} साठी कुटुंबाचे वार्षिक उत्पन्न अंदाजे किती आहे?",
            "existing_housing_status": "तुमच्याकडे आधीपासून पक्के घर आहे का, की कच्चे किंवा भाड्याचे घर आहे?",
            "farmer_status": "तुमच्याकडे शेतीची जमीन आहे का?",
            "gender": "अर्जदार महिला आहेत की पुरुष?",
        },
        "hinglish": {
            "state": f"{joined} check karne ke liye aap kis state mein rehte hain?",
            "age": f"{joined} ke liye applicant ki age kitni hai?",
            "annual_income": f"{joined} ke liye family ki annual income kitni hai?",
            "existing_housing_status": "Kya aapke paas pehle se pucca ghar hai, ya kutcha/rented ghar hai?",
            "farmer_status": "Kya aapke paas kheti ki zameen hai?",
            "gender": "Applicant male hain ya female?",
        },
    }
    lang_map = questions.get(lang, questions["en"])
    return lang_map.get(missing_attr, questions["en"].get(missing_attr, f"Could you share your {missing_attr}?"))
