import requests
from config import FASTROUTER_API_KEY, FASTROUTER_MODEL

def ask_agent(prompt: str):
    if not FASTROUTER_API_KEY or not FASTROUTER_MODEL:
        return "FastRouter is not configured. Add credentials and model name to .env."
    # Endpoint may differ by provider account; configure only after verifying FastRouter's current API docs.
    return "FastRouter credentials detected, but API endpoint integration must be configured against your account's current API documentation."
