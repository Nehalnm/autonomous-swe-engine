import os
from typing import Type
from dotenv import load_dotenv
from langchain_core.runnables import Runnable
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import BaseModel

load_dotenv()

GOOGLE_API_KEY = os.getenv("GOOGLE_API_KEY")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN")

if not GOOGLE_API_KEY:
    raise ValueError("Missing GOOGLE_API_KEY in .env file!")

# System Guardrail Settings
MAX_HEAL_ITERATIONS = 3
PYTEST_TIMEOUT_SECONDS = 30
MAX_DELETED_LINES = 120

MODEL_CHAIN = [
    "gemini-3.8-flash",
    "gemini-3.7-flash",
    "gemini-3.6-flash",
    "gemini-3.5-flash-lite",
]



def get_structured_llm(schema: Type[BaseModel], temperature: float = 0.1) -> Runnable:
    """Returns a structured-output LLM with automatic multi-model fallback on 503/429 errors."""
    runnables = [
        ChatGoogleGenerativeAI(
            model=model_name,
            google_api_key=GOOGLE_API_KEY,
            temperature=temperature,
            max_retries=2,
        ).with_structured_output(schema)
        for model_name in MODEL_CHAIN
    ]
    return runnables[0].with_fallbacks(runnables[1:])
