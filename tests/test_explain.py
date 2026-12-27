import threading
import time

import pytest
import requests

import explain
import scoring
from tests.test_scoring import TYPICAL

WEAK = TYPICAL | {"credit_score": 662, "annual_income": 25000, "debt_to_income": 33, "purpose": "small_business"}


class Reply:
    def __init__(self, text, status=200):
        self.text_, self.status = text, status

    def raise_for_status(self):
        if self.status >= 400:
            raise requests.HTTPError(str(self.status))

    def json(self):
        return {"choices": [{"message": {"content": self.text_}}]}


@pytest.fixture
def hosted(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "hosted")
    monkeypatch.setenv("LLM_BASE_URL", "https://llm.example/v1")
    monkeypatch.setenv("LLM_MODEL", "some-model")
    monkeypatch.setenv("LLM_API_KEY", "secret")


def answer_with(monkeypatch, reply):
    calls = []

    def post(url, **options):
        calls.append((url, options))
        if isinstance(reply, Exception):
            raise reply
        return reply

    monkeypatch.setattr(explain.requests, "post", post)
    return calls


@pytest.mark.parametrize("application, word", [(TYPICAL | {"credit_score": 800}, "approve"), (WEAK, "decline")])
def test_template_states_the_decision_risk_and_top_reason(monkeypatch, application, word):
    monkeypatch.setenv("LLM_PROVIDER", "template")
    result = scoring.score(application)
    out = explain.explain(result)
    assert out["source"] == "template"
    assert word in out["text"]
    assert f"{result['risk']:.1%}" in out["text"]
    top = (result["reasons_for"] if word == "approve" else result["reasons_against"])[0]["label"].lower()
    assert top in out["text"].lower()


def test_llm_text_is_used_when_it_only_repeats_given_numbers(monkeypatch, hosted):
    result = scoring.score(WEAK)
    calls = answer_with(monkeypatch, Reply(f"Your estimated risk is {result['risk']:.1%}."))
    assert explain.explain(result) == {"text": f"Your estimated risk is {result['risk']:.1%}.", "source": "hosted"}
    url, options = calls[0]
    assert url == "https://llm.example/v1/chat/completions"
    assert options["json"]["model"] == "some-model" and options["timeout"]


@pytest.mark.parametrize("reply", [
    requests.Timeout("slow"), requests.ConnectionError("down"), Reply("", 500), Reply(""),
    Reply("You have a 93.7% chance of a loan at 4.25% interest."),
], ids=["timeout", "down", "server error", "empty", "invented numbers"])
def test_any_llm_problem_falls_back_to_the_template(monkeypatch, hosted, reply):
    answer_with(monkeypatch, reply)
    out = explain.explain(scoring.score(WEAK))
    assert out["source"] == "template" and "decline" in out["text"]


def test_missing_settings_fall_back_without_calling_anyone(monkeypatch, hosted):
    monkeypatch.delenv("LLM_MODEL")
    calls = answer_with(monkeypatch, Reply("hi"))
    assert explain.explain(scoring.score(WEAK))["source"] == "template"
    assert calls == []


def test_ollama_uses_the_local_server_and_no_key(monkeypatch):
    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("LLM_MODEL", "small-model")
    for name in ("LLM_BASE_URL", "LLM_API_KEY"):
        monkeypatch.delenv(name, raising=False)
    calls = answer_with(monkeypatch, Reply("Your application was declined."))
    assert explain.explain(scoring.score(WEAK))["source"] == "ollama"
    assert calls[0][0] == "http://localhost:11434/v1/chat/completions"


def test_prompt_holds_only_model_output_even_if_the_result_carries_personal_details():
    prompt = explain.build_prompt(scoring.score(WEAK) | {"email": "a@b.com", "name": "Asha"})
    assert "a@b.com" not in prompt and "Asha" not in prompt
    assert "decline" in prompt


def test_invented_numbers_are_found():
    assert explain.invented_numbers("risk 24.1% and score 41, plus 7.5%", "risk 24.1%, ELRS 41.0") == ["7.5"]


def test_a_slow_language_model_cannot_hold_up_everyone(monkeypatch):
    result = scoring.score(TYPICAL)
    release, calls = threading.Event(), []

    def slow(*args, **kwargs):
        calls.append(1)
        release.wait(10)
        raise requests.Timeout

    monkeypatch.setenv("LLM_PROVIDER", "ollama")
    monkeypatch.setenv("LLM_MODEL", "some-model")
    monkeypatch.setattr(requests, "post", slow)
    waiting = [threading.Thread(target=explain.explain, args=(result,)) for _ in range(explain.MAX_WAITING)]
    for thread in waiting:
        thread.start()
    while len(calls) < explain.MAX_WAITING:
        time.sleep(0.01)
    started = time.monotonic()
    answer = explain.explain(result)
    took = time.monotonic() - started
    release.set()
    for thread in waiting:
        thread.join()
    assert answer["source"] == "template" and took < 1 and len(calls) == explain.MAX_WAITING
    explain.explain(result)  # the places are free again afterwards
    assert len(calls) == explain.MAX_WAITING + 1
