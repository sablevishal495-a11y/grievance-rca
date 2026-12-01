"""Bilingual service taxonomy: category -> department, service standard and
root-cause hypotheses with preventive (not reactive) interventions.

Owners are *roles*, never named individuals: the system recommends
service-level fixes and never targets a person.
"""

from __future__ import annotations

import re
from dataclasses import dataclass
from functools import cache


@dataclass(frozen=True)
class RootCause:
    code: str
    label_en: str
    label_hi: str
    terms: tuple[str, ...]
    intervention_en: str
    intervention_hi: str


@dataclass(frozen=True)
class Category:
    code: str
    label_en: str
    label_hi: str
    department: str
    owner_role: str
    sla_days: int
    terms: tuple[str, ...]
    root_causes: tuple[RootCause, ...]


UNCLASSIFIED = RootCause(
    code="unclassified",
    label_en="Unspecified cause - needs officer review",
    label_hi="अस्पष्ट कारण - अधिकारी समीक्षा आवश्यक",
    terms=(),
    intervention_en="Review sample complaints and tag the underlying cause so the model can learn it.",
    intervention_hi="नमूना शिकायतें देखकर मूल कारण टैग करें ताकि मॉडल इसे सीख सके।",
)

CATEGORIES: tuple[Category, ...] = (
    Category(
        "water_supply", "Drinking water supply", "पेयजल आपूर्ति",
        "Public Health Engineering", "Executive Engineer, PHED", 3,
        ("water", "drinking water", "handpump", "hand pump", "tap", "pipeline", "borewell",
         "tanker", "पानी", "पेयजल", "हैंडपंप", "नल", "पाइपलाइन", "बोरवेल", "टैंकर"),
        (
            RootCause("handpump_failure", "Hand-pump / borewell breakdown", "हैंडपंप/बोरवेल खराबी",
                      ("handpump", "hand pump", "borewell", "हैंडपंप", "बोरवेल", "बोरिंग"),
                      "Run a block-level preventive maintenance cycle for hand pumps (spares stocked, monthly mechanic visits) instead of complaint-by-complaint repair.",
                      "हैंडपंपों के लिए ब्लॉक-स्तरीय निवारक रखरखाव चक्र चलाएँ (पुर्जों का भंडार, मासिक मैकेनिक दौरा)।"),
            RootCause("pipeline_leak", "Pipeline leakage / damage", "पाइपलाइन रिसाव/क्षति",
                      ("leak", "leakage", "burst", "broken pipe", "लीकेज", "रिसाव", "टूटी पाइपलाइन", "पाइप फूट"),
                      "Survey the distribution line in the affected area, replace damaged segments and log repairs against the asset.",
                      "प्रभावित क्षेत्र की वितरण लाइन का सर्वे कर क्षतिग्रस्त हिस्से बदलें और मरम्मत को परिसंपत्ति रिकॉर्ड में दर्ज करें।"),
            RootCause("water_quality", "Water quality / contamination", "पानी की गुणवत्ता/प्रदूषण",
                      ("dirty", "contaminated", "muddy", "smell", "गंदा", "दूषित", "मटमैला", "बदबू"),
                      "Test water samples at source and tank, chlorinate, and share results with the panchayat/ward.",
                      "स्रोत और टंकी के पानी के नमूनों की जाँच, क्लोरीनीकरण और परिणाम पंचायत/वार्ड को साझा करें।"),
            RootCause("irregular_supply", "Irregular supply schedule", "अनियमित आपूर्ति",
                      ("irregular", "not coming", "no supply", "schedule", "अनियमित", "नहीं आ रहा", "सप्लाई बंद"),
                      "Publish a fixed supply schedule, keep a tanker fallback and check pump-house power availability.",
                      "निश्चित आपूर्ति समय-सारणी प्रकाशित करें, टैंकर विकल्प रखें और पंप-हाउस की बिजली उपलब्धता जाँचें।"),
        ),
    ),
    Category(
        "electricity", "Electricity supply and billing", "बिजली आपूर्ति एवं बिलिंग",
        "Energy (DISCOM)", "Superintending Engineer, DISCOM", 2,
        ("electricity", "power", "transformer", "meter", "bill", "voltage",
         "बिजली", "ट्रांसफार्मर", "मीटर", "बिल", "वोल्टेज", "कटौती"),
        (
            RootCause("transformer_failure", "Transformer failure / overload", "ट्रांसफार्मर खराबी/ओवरलोड",
                      ("transformer", "burnt", "ट्रांसफार्मर", "जल गया"),
                      "Load-audit the feeder, add transformer capacity and keep a buffer transformer at the sub-division.",
                      "फीडर का लोड ऑडिट करें, ट्रांसफार्मर क्षमता बढ़ाएँ और उपसंभाग पर बफर ट्रांसफार्मर रखें।"),
            RootCause("billing_error", "Billing / meter-reading errors", "बिलिंग/मीटर रीडिंग त्रुटि",
                      ("excess bill", "wrong reading", "meter", "bill", "ज्यादा बिल", "गलत रीडिंग", "मीटर"),
                      "Audit meter-reading routes with the most disputes; move to photo-based readings and correct bills before issue.",
                      "सबसे अधिक विवाद वाले मीटर-रीडिंग मार्गों का ऑडिट करें; फोटो-आधारित रीडिंग अपनाएँ।"),
            RootCause("outage", "Unscheduled outages / low voltage", "अनिर्धारित कटौती/कम वोल्टेज",
                      ("power cut", "outage", "no electricity", "low voltage", "कटौती", "बिजली नहीं", "बिजली गुल", "कम वोल्टेज"),
                      "Publish planned shutdowns in advance, analyse feeder trip logs and fix recurring line faults.",
                      "नियोजित कटौती की सूचना पहले दें, फीडर ट्रिप लॉग का विश्लेषण कर बार-बार की लाइन खराबी ठीक करें।"),
        ),
    ),
    Category(
        "pension", "Social security pension", "सामाजिक सुरक्षा पेंशन",
        "Social Justice & Disability Welfare", "Deputy Director, Social Justice", 15,
        ("pension", "old age", "widow", "पेंशन", "वृद्धावस्था", "विधवा"),
        (
            RootCause("payment_delay", "Payment delay / stoppage", "भुगतान में देरी/रोक",
                      ("not received", "delayed", "stopped", "months", "नहीं मिली", "नहीं आई", "रुकी", "महीने"),
                      "Reconcile the beneficiary list with failed DBT transactions monthly and re-trigger failed payments.",
                      "हर महीने लाभार्थी सूची का विफल DBT लेनदेन से मिलान करें और विफल भुगतान दोबारा भेजें।"),
            RootCause("ekyc_linkage", "e-KYC / bank seeding failure", "ई-केवाईसी/बैंक सीडिंग विफलता",
                      ("kyc", "aadhaar link", "bank account", "seeding", "केवाईसी", "आधार लिंक", "खाता", "सीडिंग"),
                      "Hold doorstep e-KYC and bank-seeding camps in the affected blocks.",
                      "प्रभावित ब्लॉकों में घर-घर ई-केवाईसी और बैंक सीडिंग शिविर लगाएँ।"),
            RootCause("eligibility_rejection", "Eligibility rejection / name removed", "पात्रता निरस्त/नाम कटना",
                      ("rejected", "name removed", "not eligible", "नाम कट", "अपात्र", "निरस्त"),
                      "Review recent removals for data errors and send written reasons with an appeal route.",
                      "हाल में हटाए गए नामों की डेटा त्रुटियों हेतु समीक्षा करें और लिखित कारण व अपील का मार्ग दें।"),
        ),
    ),
    Category(
        "ration_pds", "Ration / Public Distribution System", "राशन / सार्वजनिक वितरण प्रणाली",
        "Food, Civil Supplies & Consumer Protection", "District Supply Officer", 7,
        ("ration", "pds", "fair price shop", "wheat", "rice", "राशन", "गेहूं", "चावल", "कोटा", "उचित मूल्य"),
        (
            RootCause("shop_closed", "Fair price shop not opening", "उचित मूल्य दुकान नहीं खुलना",
                      ("shop closed", "not open", "दुकान बंद", "नहीं खुलती"),
                      "Enforce published shop hours with geo-tagged opening logs; reassign persistently closed shops.",
                      "प्रकाशित समय पर दुकान खोलना अनिवार्य करें, जियो-टैग उपस्थिति रखें; लगातार बंद दुकानें पुनः आवंटित करें।"),
            RootCause("short_supply", "Short / under-weight distribution", "कम या कम तौल वितरण",
                      ("less ration", "short", "underweight", "कम तौल", "कम राशन", "कम दिया"),
                      "Surprise weighing checks with ePOS-linked scales and SMS receipts to beneficiaries.",
                      "ePOS से जुड़े तराजू से औचक जाँच और लाभार्थियों को SMS रसीद।"),
            RootCause("biometric_failure", "Biometric / ePOS authentication failure", "बायोमेट्रिक/ePOS सत्यापन विफलता",
                      ("biometric", "thumb", "epos", "fingerprint", "अंगूठा", "बायोमेट्रिक", "मशीन"),
                      "Provide iris/OTP fallback authentication and fix connectivity at affected shops.",
                      "आइरिस/OTP वैकल्पिक सत्यापन दें और प्रभावित दुकानों पर नेटवर्क सुधारें।"),
        ),
    ),
    Category(
        "roads", "Roads and bridges", "सड़क एवं पुल",
        "Public Works Department", "Executive Engineer, PWD", 30,
        ("road", "pothole", "bridge", "culvert", "सड़क", "गड्ढे", "गड्ढा", "पुलिया", "पुल"),
        (
            RootCause("potholes", "Potholes / surface damage", "गड्ढे/सतह क्षति",
                      ("pothole", "damaged road", "broken road", "गड्ढे", "गड्ढा", "टूटी सड़क"),
                      "Schedule pre-monsoon patch repair on repeat-complaint segments and enforce contractor defect liability.",
                      "बार-बार शिकायत वाले सड़क खंडों की मानसून-पूर्व मरम्मत करें और ठेकेदार की दोष-दायित्व अवधि लागू करें।"),
            RootCause("waterlogging", "Waterlogging from poor drainage", "खराब जल-निकासी से जलभराव",
                      ("waterlogging", "water on road", "जलभराव", "पानी भरा"),
                      "Build side drains/culverts at recurring waterlogging points.",
                      "बार-बार जलभराव वाले स्थानों पर साइड ड्रेन/पुलिया बनाएँ।"),
            RootCause("incomplete_work", "Incomplete / stalled works", "अधूरा/रुका कार्य",
                      ("incomplete", "stalled", "construction stopped", "अधूरा", "निर्माण रुका"),
                      "Publish work status with geo-tagged progress photos and escalate stalled contracts.",
                      "जियो-टैग फोटो सहित कार्य प्रगति सार्वजनिक करें और रुके अनुबंधों को आगे बढ़ाएँ।"),
        ),
    ),
    Category(
        "sanitation", "Urban sanitation and drainage", "शहरी स्वच्छता एवं नाली",
        "Urban Development & Housing", "Commissioner, Urban Local Body", 3,
        ("garbage", "waste", "drain", "sewer", "cleaning", "कचरा", "कूड़ा", "नाली", "सफाई", "सीवर", "गंदगी"),
        (
            RootCause("garbage_collection", "Missed garbage collection", "कचरा संग्रहण छूटना",
                      ("garbage", "waste", "not collected", "कचरा", "कूड़ा", "गाड़ी नहीं"),
                      "Re-route door-to-door collection vehicles with GPS tracking and ward-wise attendance.",
                      "GPS ट्रैकिंग के साथ घर-घर कचरा वाहनों के रूट सुधारें और वार्ड-वार उपस्थिति देखें।"),
            RootCause("drain_blockage", "Drain / sewer blockage", "नाली/सीवर जाम",
                      ("drain", "blocked", "overflow", "sewer", "नाली", "चोक", "सीवर", "ओवरफ्लो"),
                      "Adopt a pre-emptive desilting calendar for repeatedly blocked drain stretches before monsoon.",
                      "मानसून से पहले बार-बार जाम होने वाली नालियों की गाद-सफाई का कैलेंडर अपनाएँ।"),
        ),
    ),
    Category(
        "land_revenue", "Land records and revenue", "भू-अभिलेख एवं राजस्व",
        "Revenue", "SDM / Tehsildar (Revenue)", 30,
        ("land", "mutation", "demarcation", "khasra", "patwari", "जमीन", "भूमि", "नामांतरण",
         "सीमांकन", "खसरा", "पटवारी", "बटवारा"),
        (
            RootCause("mutation_delay", "Mutation / partition delay", "नामांतरण/बटवारा में देरी",
                      ("mutation", "partition", "नामांतरण", "बटवारा", "फौती"),
                      "Clear pending mutations in camp mode and auto-flag cases crossing the Lok Sewa time limit.",
                      "शिविर मोड में लंबित नामांतरण निपटाएँ और लोक सेवा समय-सीमा पार मामलों को स्वतः चिन्हित करें।"),
            RootCause("demarcation", "Demarcation pending", "सीमांकन लंबित",
                      ("demarcation", "boundary", "सीमांकन", "मेड़"),
                      "Schedule rover-based demarcation drives for villages with pending cases.",
                      "लंबित मामलों वाले गाँवों के लिए रोवर आधारित सीमांकन अभियान चलाएँ।"),
            RootCause("record_error", "Land-record errors", "भू-अभिलेख त्रुटि",
                      ("wrong entry", "record error", "error in khasra", "गलत", "त्रुटि", "गलत नाम"),
                      "Run a record-correction campaign and publish corrected khasra entries.",
                      "भू-अभिलेख सुधार अभियान चलाएँ और सुधारे गए खसरे प्रकाशित करें।"),
        ),
    ),
    Category(
        "health", "Public health services", "जन स्वास्थ्य सेवाएँ",
        "Public Health & Family Welfare", "Chief Medical & Health Officer", 7,
        ("hospital", "doctor", "medicine", "ambulance", "health centre", "phc",
         "अस्पताल", "डॉक्टर", "दवा", "दवाई", "एम्बुलेंस", "स्वास्थ्य केंद्र"),
        (
            RootCause("staff_absence", "Staff absence at facility", "स्वास्थ्य केंद्र पर स्टाफ अनुपस्थित",
                      ("doctor absent", "no doctor", "absent", "डॉक्टर नहीं", "अनुपस्थित"),
                      "Display duty rosters at facilities and fill vacancies through rotation/contractual staff.",
                      "केंद्रों पर ड्यूटी रोस्टर प्रदर्शित करें और रिक्त पदों को रोटेशन/संविदा से भरें।"),
            RootCause("medicine_stockout", "Medicine stock-out", "दवाओं की कमी",
                      ("medicine not available", "out of stock", "stock", "दवा नहीं", "दवाई नहीं"),
                      "Set re-order levels in the drug inventory system and alert before stock-out.",
                      "दवा भंडार प्रणाली में री-ऑर्डर स्तर तय करें और कमी से पहले अलर्ट दें।"),
            RootCause("ambulance_delay", "Ambulance delay", "एम्बुलेंस में देरी",
                      ("ambulance", "108", "एम्बुलेंस"),
                      "Re-position ambulances using call heat-maps and response-time data.",
                      "कॉल हीट-मैप और प्रतिक्रिया-समय डेटा के आधार पर एम्बुलेंस की तैनाती बदलें।"),
        ),
    ),
)

OTHER = Category(
    "other", "Other / needs routing", "अन्य / रूटिंग आवश्यक",
    "Public Service Management (routing)", "CM Helpline routing desk", 30, (), (),
)

CATEGORY_BY_CODE: dict[str, Category] = {c.code: c for c in (*CATEGORIES, OTHER)}


def root_cause(category_code: str, code: str) -> RootCause:
    """Look up a root cause within a category (falls back to UNCLASSIFIED)."""
    category = CATEGORY_BY_CODE.get(category_code, OTHER)
    for rc in category.root_causes:
        if rc.code == code:
            return rc
    return UNCLASSIFIED


@cache
def term_matcher(term: str) -> re.Pattern[str]:
    """Compile a matcher for one taxonomy term.

    Latin-script terms use word boundaries (so "bill" does not match
    "billion") but accept a plural suffix ("pothole" -> "potholes");
    Devanagari terms use substring matching because Hindi inflects by
    suffix (e.g. "गड्ढा" / "गड्ढे").
    """
    term = term.lower()
    if term.isascii():
        return re.compile(r"(?<![a-z0-9])" + re.escape(term) + r"(?:s|es)?(?![a-z0-9])")
    return re.compile(re.escape(term))


@cache
def any_term_matcher(terms: tuple[str, ...]) -> re.Pattern[str] | None:
    """One combined pattern per term list: a fast gate before per-term checks."""
    if not terms:
        return None
    return re.compile("|".join(term_matcher(t).pattern for t in terms))


def matched_terms(normalized_text: str, terms: tuple[str, ...]) -> list[str]:
    """Return taxonomy terms present in already-normalised text.

    Most term lists do not match a given complaint, so a single combined
    search rejects them before the per-term loop (identical results).
    """
    gate = any_term_matcher(terms)
    if gate is None or not gate.search(normalized_text):
        return []
    return [t for t in terms if term_matcher(t).search(normalized_text)]


def as_dict(category: Category) -> dict[str, object]:
    """JSON-friendly view of a category for the UI."""
    return {
        "code": category.code,
        "label_en": category.label_en,
        "label_hi": category.label_hi,
        "department": category.department,
        "owner_role": category.owner_role,
        "sla_days": category.sla_days,
        "root_causes": [
            {"code": rc.code, "label_en": rc.label_en, "label_hi": rc.label_hi}
            for rc in (*category.root_causes, UNCLASSIFIED)
        ],
    }
