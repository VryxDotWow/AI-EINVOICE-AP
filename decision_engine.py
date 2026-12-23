def classify_response(signal_quality: str) -> str:
    if signal_quality.lower() in {"good", "high"}:
        return "Usable acoustic observation; confirm with repeat measurements."
    return "Insufficient signal quality; check sensor placement and background noise."
