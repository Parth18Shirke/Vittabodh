"""Put a finished result into plain words.

The language model is optional and never decides anything. It is given the model's own numbers and asked to
describe them. If it is slow, fails, or mentions a number it was not given, a fixed template is used instead.

LLM_PROVIDER in .env picks who writes the text: template, ollama or hosted. Ollama and the hosted
providers share the same chat format, so one function talks to all of them.
"""
import logging
import os
import re
import threading
from urllib.parse import urlsplit

import requests

log = logging.getLogger(__name__)

OLLAMA_URL = "http://localhost:11434/v1"
TIMEOUT = {"ollama": (3, 60), "hosted": (3, 15)}  # seconds to connect, then to answer
MAX_WAITING = 2  # requests that may wait for the model at once. More would block the server for everyone else.
PLACES = threading.BoundedSemaphore(MAX_WAITING)

RULES = """You explain the result of a loan-risk model to the person who applied.
Write 90 to 140 words in plain, kind English, in two short paragraphs, speaking to them as "you".
First say the result and the main reasons. Then say what counted in their favour and what weighed against them.
Use only the facts below. Do not add numbers, causes, promises, or advice about their finances.
Do not question or change the decision. No headings, lists or markdown."""


def facts(result):
    """The only information that ever reaches a language model. No names, emails or account details."""
    lines = [
        f"Decision: {result['decision']}",
        f"Estimated risk of default: {result['risk']:.1%} (declined from {result['threshold']:.1%})",
        f"ELRS score: {result['elrs']['total']} out of 100 (above 50 is an approval, higher is safer)",
    ]
    for title, reasons in (("Helped", result["reasons_for"]), ("Hurt", result["reasons_against"])):
        lines += [f"{title}: {r['label']}, {r['value']}, {r['points']:+} points" for r in reasons[:3]]
    return "\n".join(lines + [f"Caution: {warning}" for warning in result["warnings"]])


def build_prompt(result):
    return f"{RULES}\n\nFacts:\n{facts(result)}"


def invented_numbers(text, given):
    numbers = lambda s: {float(n.replace(",", "")) for n in re.findall(r"\d[\d,]*(?:\.\d+)?", s)}
    known = numbers(given)
    allowed = known | {round(n) for n in known}  # saying "24%" for 24.1% is fine
    return [f"{n:g}" for n in sorted(numbers(text) - allowed)]


def template(result):
    name = lambda r: f"{r['label'][0].lower()}{r['label'][1:]} ({r['value']})"
    helped, hurt = [name(r) for r in result["reasons_for"][:2]], [name(r) for r in result["reasons_against"][:2]]
    approve = result["decision"] == "approve"
    text = (
        f"The model's result is to {result['decision']} this application. It estimates a {result['risk']:.1%} risk of default, "
        f"which is {'below' if approve else 'at or above'} the {result['threshold']:.1%} cut-off, and gives an ELRS score of "
        f"{result['elrs']['total']} out of 100."
    )
    for_text = f"What helped most: {' and '.join(helped)}." if helped else "Nothing in the application lowered the risk."
    against = f"What weighed against it most: {' and '.join(hurt)}." if hurt else "Nothing in the application raised the risk."
    parts = [text, " ".join([for_text, against] if approve else [against, for_text])]
    return "\n\n".join(parts + result["warnings"])


def receiver():
    """For the privacy page: the computer that is sent the numbers, or None if no language model is used."""
    provider, base = os.environ.get("LLM_PROVIDER"), os.environ.get("LLM_BASE_URL")
    if provider not in TIMEOUT:
        return None
    return urlsplit(base or OLLAMA_URL).hostname if base or provider == "ollama" else "address not set"


def ask_llm(provider, prompt):
    base = os.environ.get("LLM_BASE_URL") or (OLLAMA_URL if provider == "ollama" else "")
    model, key = os.environ.get("LLM_MODEL"), os.environ.get("LLM_API_KEY")
    if not base or not model or (provider == "hosted" and not key):
        raise ValueError(f"LLM settings for '{provider}' are incomplete")
    reply = requests.post(
        f"{base.rstrip('/')}/chat/completions",
        headers={"Authorization": f"Bearer {key}"} if key else {},
        json={"model": model, "messages": [{"role": "user", "content": prompt}], "temperature": 0.3},
        timeout=TIMEOUT[provider],
    )
    reply.raise_for_status()
    return reply.json()["choices"][0]["message"]["content"].strip()


def explain(result):
    provider = os.environ.get("LLM_PROVIDER") or "template"
    if provider in TIMEOUT and not PLACES.acquire(blocking=False):
        log.warning("LLM is busy, using the template")
    elif provider in TIMEOUT:
        try:
            text = ask_llm(provider, build_prompt(result))
            invented = invented_numbers(text, facts(result))
            if text and not invented:
                return {"text": text, "source": provider}
            log.warning("LLM text rejected: %s", f"invented numbers {invented}" if invented else "empty")
        except (requests.RequestException, ValueError, KeyError, IndexError, TypeError, AttributeError) as error:
            log.warning("LLM failed, using the template: %s", type(error).__name__)
        finally:
            PLACES.release()
    return {"text": template(result), "source": "template"}
