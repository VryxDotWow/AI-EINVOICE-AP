from agent.safety_guard import validate_request

class DecibelsAgent:
    """Orchestrates safe acoustic research tasks; never controls destructive output."""
    def review_task(self, task: str) -> dict:
        return validate_request(task)
