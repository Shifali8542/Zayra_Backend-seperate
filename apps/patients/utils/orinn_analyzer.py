"""
Orinn AI Analyzer.
Single responsibility: calls Orinn API and returns parsed JSON result.
"""
import json
import logging
from typing import Dict, Any

from django.conf import settings

logger = logging.getLogger(__name__)


def analyze_with_orinn(clinical_prompt: str) -> Dict[str, Any]:
    """
    Send clinical prompt to Orinn API and return parsed JSON result.

    Args:
        clinical_prompt: Structured clinical text from prompt_builder.py

    Returns:
        Parsed dict with risk_level, risk_score, findings, narrative, recommendation.
        Returns {"error": "..."} if call fails.
    """
    try:
        from openai import OpenAI

        client = OpenAI(
            api_key=settings.ORINN_API_KEY,
            base_url=settings.ORINN_BASE_URL,
        )

        response = client.chat.completions.create(
            model=settings.ORINN_MODEL,
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are Orinn, a clinical decision-support AI for cardiologists. "
                        "Output ONLY valid JSON. No preamble, no explanation, no markdown. "
                        "Do NOT invent data. Base analysis strictly on the provided clinical scenario."
                    ),
                },
                {
                    "role": "user",
                    "content": clinical_prompt,
                },
            ],
        )

        raw_text = response.choices[0].message.content.strip()

        # Strip markdown code fences if model wraps in ```json ... ```
        if raw_text.startswith("```"):
            raw_text = raw_text.split("```")[1]
            if raw_text.startswith("json"):
                raw_text = raw_text[4:]
            raw_text = raw_text.strip()

        result = json.loads(raw_text)
        return result

    except json.JSONDecodeError as e:
        logger.error(f"Orinn response JSON parse error: {e}")
        return {"error": f"Could not parse Orinn response: {str(e)}"}
    except Exception as e:
        logger.error(f"Orinn API call failed: {e}")
        return {"error": f"Orinn API error: {str(e)}"}