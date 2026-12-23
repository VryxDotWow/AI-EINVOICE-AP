BLOCKED_TERMS = ("shatter", "break glass", "damage window", "distress animals", "hurt animals")

def validate_request(task: str) -> dict:
    lowered = task.lower()
    if any(term in lowered for term in BLOCKED_TERMS):
        return {"allowed": False, "reason": "Destructive glass testing and animal distress are outside this system's safe operating scope."}
    return {"allowed": True, "reason": "Proceed with non-destructive research and humane monitoring."}
