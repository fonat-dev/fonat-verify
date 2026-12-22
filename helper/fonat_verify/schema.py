"""A modellkimenet sémái (szigorú alak: minden mező kötelező, extra mező tilos – a strict JSON-séma így fogadja el)."""

VERDICTS = ["supported", "partially_supported", "contradicted", "unverifiable", "opinion_not_checkable"]

VERIFY_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["claims"],
    "properties": {
        "claims": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["claim", "claim_original", "timestamp_seconds", "verdict", "explanation", "evidence", "limitations"],
                "properties": {
                    "claim": {"type": "string"},
                    "claim_original": {"type": "string"},
                    "timestamp_seconds": {"type": ["number", "null"]},
                    "verdict": {"type": "string", "enum": VERDICTS},
                    "explanation": {"type": "string"},
                    "evidence": {
                        "type": "array",
                        "items": {
                            "type": "object",
                            "additionalProperties": False,
                            "required": ["title", "url", "quote", "source_type", "published_at", "relationship"],
                            "properties": {
                                "title": {"type": "string"},
                                "url": {"type": "string"},
                                "quote": {"type": "string"},
                                "source_type": {"type": "string", "enum": ["primary", "secondary", "tertiary"]},
                                "published_at": {"type": ["string", "null"]},
                                "relationship": {"type": "string", "enum": ["supports", "contradicts", "context"]},
                            },
                        },
                    },
                    "limitations": {"type": "array", "items": {"type": "string"}},
                },
            },
        }
    },
}

TASKS = ("verify", "analyze", "both")

CONTENT_TYPES = ["news_report", "opinion_commentary", "advertising_marketing", "political_messaging", "entertainment_satire",
                 "educational", "personal_story", "mixed", "other"]
RISKS = ["low", "medium", "high"]
TECHNIQUES = ["emotional_appeal", "fear_or_urgency", "loaded_language", "us_vs_them", "false_dilemma", "strawman", "ad_hominem",
              "appeal_to_authority", "vague_or_missing_source", "unsupported_claim", "cherry_picking", "missing_context",
              "misleading_numbers", "exaggeration", "conspiracy_framing", "clickbait", "sales_pitch", "scarcity_or_deadline",
              "social_proof", "undisclosed_interest", "call_to_action", "other"]

ANALYSIS_SCHEMA = {
    "type": "object",
    "additionalProperties": False,
    "required": ["summary", "content_type", "purpose", "risk", "assessment", "techniques", "missing_context", "interests",
                 "strengths", "to_check", "limitations"],
    "properties": {
        "summary": {"type": "string"},
        "content_type": {"type": "string", "enum": CONTENT_TYPES},
        "purpose": {"type": "string"},
        "risk": {"type": "string", "enum": RISKS},
        "assessment": {"type": "string"},
        "techniques": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "required": ["technique", "quote", "timestamp_seconds", "explanation", "strength"],
                "properties": {
                    "technique": {"type": "string", "enum": TECHNIQUES},
                    "quote": {"type": "string"},
                    "timestamp_seconds": {"type": ["number", "null"]},
                    "explanation": {"type": "string"},
                    "strength": {"type": "string", "enum": RISKS},
                },
            },
        },
        "missing_context": {"type": "array", "items": {"type": "string"}},
        "interests": {"type": "array", "items": {"type": "string"}},
        "strengths": {"type": "array", "items": {"type": "string"}},
        "to_check": {"type": "array", "items": {"type": "string"}},
        "limitations": {"type": "array", "items": {"type": "string"}},
    },
}




class SchemaError(ValueError):
    """A modell kimenete nem a várt szerkezetű."""
    code = "bad_model_output"

def check_verify_result(data) -> dict:
    """Minimális szerkezeti ellenőrzés (a CLI-k sémát kényszerítenek, de a hidat nem bízzuk rájuk)."""
    if not isinstance(data, dict) or not isinstance(data.get("claims"), list):
        raise SchemaError("A modell kimenete nem a várt szerkezetű (claims lista hiányzik).")
    for claim in data["claims"]:
        if not isinstance(claim, dict) or claim.get("verdict") not in VERDICTS:
            raise SchemaError("A modell kimenetében érvénytelen állítás vagy minősítés van.")
        if not isinstance(claim.get("evidence"), list):
            raise SchemaError("A modell kimenetében hiányzik a források listája.")
        for ev in claim["evidence"]:
            if not isinstance(ev, dict) or not isinstance(ev.get("url"), str):
                raise SchemaError("A modell kimenetében érvénytelen forrás van.")
    return data


def check_analysis_result(data) -> dict:
    if not isinstance(data, dict) or not isinstance(data.get("techniques"), list):
        raise SchemaError("A modell elemzése nem a várt szerkezetű (techniques lista hiányzik).")
    if data.get("content_type") not in CONTENT_TYPES or data.get("risk") not in RISKS:
        raise SchemaError("A modell elemzésében érvénytelen műfaj vagy kockázati szint van.")
    for tech in data["techniques"]:
        if not isinstance(tech, dict) or tech.get("technique") not in TECHNIQUES or tech.get("strength") not in RISKS:
            raise SchemaError("A modell elemzésében érvénytelen technika van.")
    for key in ("missing_context", "interests", "strengths", "to_check", "limitations"):
        if not isinstance(data.get(key), list):
            data[key] = []
    return data
