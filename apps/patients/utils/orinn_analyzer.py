"""
Orinn AI Analyzer.
Single responsibility: calls Orinn API and returns parsed JSON result.

WHAT CHANGED:
  Fix 1 — max_tokens raised from 2048 → 4096:
    Orinn-1.6 was hitting the 2048 limit every time (finish_reason=length),
    truncating the JSON mid-string. The model also leaks chain-of-thought
    reasoning before the JSON, consuming extra tokens before the payload
    even starts. 4096 gives enough headroom for both.

  Fix 2 — Robust JSON extraction replacing the naive startswith("```") check:
    Orinn-1.6 sometimes leaks chain-of-thought reasoning text before the JSON
    block (e.g. "one more check: ..."). The old stripper only handled the case
    where the response STARTS with ```. Now we use _extract_json_from_response()
    which tries 3 strategies in order:
      1. Find a ```json ... ``` fence anywhere in the response (most reliable)
      2. Find the first { and last } and extract that substring (fallback)
      3. Try the raw text as-is (last resort)
    This makes the parser robust against any amount of preamble text.
"""
import json
import logging
import re
from typing import Dict, Any

from django.conf import settings

logger = logging.getLogger(__name__)


def _extract_json_from_response(raw_text: str) -> str:
    """
    Robustly extract the JSON payload from Orinn's raw response.

    Orinn-1.6 sometimes leaks chain-of-thought reasoning before or around
    the JSON block. This function tries 3 strategies in order:

    Strategy 1 — ```json ... ``` fence (most reliable when present):
      The model was instructed to output raw JSON but sometimes wraps it
      in a markdown code fence anyway. Extract just the content inside.

    Strategy 2 — First { to last } brace matching (best fallback):
      Finds the outermost JSON object in the response, even if surrounded
      by arbitrary preamble/postamble text. Works as long as the JSON
      object itself is not truncated.

    Strategy 3 — Raw text as-is (last resort):
      If neither strategy finds a valid JSON substring, return the raw
      text unchanged so the caller gets the original parse error.
    """
    # Strategy 1: extract from ```json ... ``` or ``` ... ``` fence
    fence_match = re.search(r"```(?:json)?\s*([\s\S]*?)```", raw_text)
    if fence_match:
        candidate = fence_match.group(1).strip()
        logger.warning(f"[Orinn DEBUG] Strategy 1 (fence match) extracted {len(candidate)} chars")
        return candidate

    # Strategy 2: find first { and last } — extract the outermost JSON object
    first_brace = raw_text.find("{")
    last_brace  = raw_text.rfind("}")
    if first_brace != -1 and last_brace != -1 and last_brace > first_brace:
        candidate = raw_text[first_brace:last_brace + 1].strip()
        logger.warning(
            f"[Orinn DEBUG] Strategy 2 (brace extraction) | "
            f"first_brace={first_brace} last_brace={last_brace} | "
            f"extracted {len(candidate)} chars"
        )
        return candidate

    # Strategy 3: return raw text unchanged — let json.loads produce the error
    logger.warning("[Orinn DEBUG] Strategy 3 (raw fallback) — no fence or braces found")
    return raw_text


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

        # ─── DEBUG: Log the prompt being sent ────────────────────────────────
        logger.debug(
            f"[Orinn DEBUG] Sending prompt | "
            f"prompt_length={len(clinical_prompt)} chars"
        )
        logger.debug(f"[Orinn DEBUG] Full prompt:\n{clinical_prompt}")
        # ─────────────────────────────────────────────────────────────────────

        response = client.chat.completions.create(
            model=settings.ORINN_MODEL,
            max_tokens=4096,  # Raised from 2048 — model leaks reasoning text
                              # before JSON, consuming tokens before payload starts.
                              # 4096 gives headroom for both thinking + JSON output.
            messages=[
                {
                    "role": "system",
                    "content": (
                        "You are Orinn, a clinical decision-support AI for cardiologists. "
                        "Output ONLY valid JSON with no preamble, no explanation, no reasoning, "
                        "no markdown, and no code fences. "
                        "Your entire response must be a single JSON object starting with { "
                        "and ending with }. "
                        "Do NOT invent data. Base analysis strictly on the provided clinical scenario."
                    ),
                },
                {
                    "role": "user",
                    "content": clinical_prompt,
                },
            ],
        )

        # ─── DEBUG: Log raw response metadata ────────────────────────────────
        finish_reason = response.choices[0].finish_reason
        usage         = response.usage

        logger.warning(
            f"[Orinn DEBUG] Response received | "
            f"finish_reason={finish_reason} | "
            f"model={response.model} | "
            f"prompt_tokens={usage.prompt_tokens} | "
            f"completion_tokens={usage.completion_tokens} | "
            f"total_tokens={usage.total_tokens}"
        )

        if finish_reason == "length":
            logger.error(
                f"[Orinn DEBUG] *** RESPONSE STILL TRUNCATED (finish_reason=length) *** | "
                f"completion_tokens={usage.completion_tokens} | "
                f"max_tokens is 4096 — contact Orinn support if this persists."
            )
        elif finish_reason == "stop":
            logger.warning("[Orinn DEBUG] Response completed normally (finish_reason=stop)")
        else:
            logger.warning(f"[Orinn DEBUG] Unexpected finish_reason={finish_reason}")
        # ─────────────────────────────────────────────────────────────────────

        raw_text = response.choices[0].message.content.strip()

        # ─── DEBUG: Log the raw response ─────────────────────────────────────
        logger.warning(f"[Orinn DEBUG] Raw response length={len(raw_text)} chars")
        logger.warning(f"[Orinn DEBUG] Raw response:\n{raw_text}")
        # ─────────────────────────────────────────────────────────────────────

        # Extract JSON robustly — handles preamble text and markdown fences
        json_text = _extract_json_from_response(raw_text)

        # ─── DEBUG: Log what we're about to parse ────────────────────────────
        logger.warning(f"[Orinn DEBUG] Attempting json.loads on {len(json_text)} chars:\n{json_text}")
        # ─────────────────────────────────────────────────────────────────────

        result = json.loads(json_text)

        # ─── DEBUG: Log successful parse ─────────────────────────────────────
        logger.warning(
            f"[Orinn DEBUG] JSON parse SUCCESS | "
            f"keys={list(result.keys())} | "
            f"risk_level={result.get('risk_level')} | "
            f"risk_score={result.get('risk_score')}"
        )
        # ─────────────────────────────────────────────────────────────────────

        return result

    except json.JSONDecodeError as e:
        # ─── DEBUG: Log full details on parse failure ─────────────────────────
        logger.error(
            f"[Orinn DEBUG] *** JSON PARSE FAILED *** | "
            f"error={e} | "
            f"error_pos=line {e.lineno} col {e.colno} (char {e.pos})"
        )
        try:
            logger.error(
                f"[Orinn DEBUG] Text around error position (char {e.pos}):\n"
                f"...{json_text[max(0, e.pos - 100): e.pos + 50]}..."
            )
        except Exception:
            pass
        # ─────────────────────────────────────────────────────────────────────
        logger.error(f"Orinn response JSON parse error: {e}")
        return {"error": f"Could not parse Orinn response: {str(e)}"}

    except Exception as e:
        logger.error(
            f"[Orinn DEBUG] *** UNEXPECTED ERROR *** | "
            f"type={type(e).__name__} | error={e}"
        )
        logger.error(f"Orinn API call failed: {e}")
        return {"error": f"Orinn API error: {str(e)}"}