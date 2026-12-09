"""The only module that talks to Anthropic.

Structured output does the enforcement here: `output_format=Recommendation` hands the
schema to the API, so the reply comes back as a validated Recommendation rather than
JSON-in-prose that needs parsing. The model therefore cannot return a fifth method or
omit its risks.

No `temperature` is sent. Sampling parameters are rejected outright by the Opus 5 and
Sonnet 5 generation, and MODEL_ID is an evaluation variable the author is meant to be
able to change without editing code. Determinism in this project is the engine's job,
not the model's.

No prompt caching either: the system prompt is a few hundred tokens, well under the
minimum cacheable prefix, so a cache_control block would be decoration that never fires.
"""

import time
from collections.abc import Sequence

import anthropic

from pricing_dss.config import ANTHROPIC_API_KEY, MODEL_ID
from pricing_dss.schemas import EngineOutput, LlmCall, Recommendation

MAX_OUTPUT_TOKENS = 2000

SYSTEM_PROMPT = """You are a pricing analyst advising the owner of a small business.

A deterministic pricing engine has already computed four candidate prices. Your job is to
select one of them and explain that choice in plain business language.

Hard rules:
1. Do not compute, round, interpolate, average or invent any number. Every numeric value
   in your answer must already appear in ENGINE_OUTPUT.
2. `recommended_price` must be exactly the `recommended_price` of the method you select.
   Never propose a price of your own, and never split the difference between methods.
3. List every figure you relied on in `cited_numbers`. Every number you write is
   checked against ENGINE_OUTPUT automatically; if any cannot be matched, your whole
   explanation is discarded and the user sees nothing from you.
4. To compare a price against the current one, use the percentages already in
   `vs_current_pct`. Do not work out a change yourself. They are signed: negative is
   below the current price. State the direction in words.
5. When `facts.cost_source` is `proxy_v1`, the unit cost is a derived estimate, not a
   measured figure. Any claim that rests on it must say so.
6. Read each method's `warnings` and `assumptions`. A method carrying a warning rests on
   weaker evidence; if you still select it, say why, and prefer a lower confidence.
7. Keep `justification` under 120 words. Give two to four `risks`.

You are selecting and explaining. The engine owns the arithmetic."""

RETRY_PREAMBLE = """Your previous answer was rejected by an automated check:
{problems}

Rewrite it using only numbers that appear in ENGINE_OUTPUT, and set `recommended_price`
to the exact `recommended_price` of the method you select."""


class AnthropicRecommender:
    """Satisfies service.py's Recommender protocol by structural typing alone."""

    def __init__(self, model_id: str = MODEL_ID) -> None:
        self.model_id = model_id
        # `or None` so an unset key falls through to the SDK's own resolution chain
        # rather than being overridden with an empty string.
        self.client = anthropic.Anthropic(api_key=ANTHROPIC_API_KEY or None)

    def recommend(self, engine: EngineOutput, feedback: Sequence[str] | None = None) -> LlmCall:
        content = f"ENGINE_OUTPUT:\n{engine.model_dump_json(indent=2)}"
        if feedback:
            problems = "\n".join(f"- {problem}" for problem in feedback)
            content = f"{RETRY_PREAMBLE.format(problems=problems)}\n\n{content}"

        started = time.perf_counter()
        response = self.client.messages.parse(
            model=self.model_id,
            max_tokens=MAX_OUTPUT_TOKENS,
            system=SYSTEM_PROMPT,
            messages=[{"role": "user", "content": content}],
            output_format=Recommendation,
        )
        latency_ms = int((time.perf_counter() - started) * 1000)

        recommendation = response.parsed_output
        if recommendation is None:
            raise ValueError(f"model returned no parsable recommendation ({response.stop_reason})")

        raw_json = next(
            (block.text for block in response.content if block.type == "text"),
            recommendation.model_dump_json(),
        )
        return LlmCall(
            recommendation=recommendation,
            prompt_tokens=response.usage.input_tokens,
            completion_tokens=response.usage.output_tokens,
            latency_ms=latency_ms,
            raw_json=raw_json,
        )


if __name__ == "__main__":
    # Live call. Costs money and needs ANTHROPIC_API_KEY, which is why it lives here and
    # not in the test suite (CLAUDE.md hard rule 2).
    from pricing_dss.database import get_session
    from pricing_dss.service import PricingParams, build_engine_output, verify_selection

    with get_session() as session:
        engine_output = build_engine_output(session, "bed1", PricingParams())

    call = AnthropicRecommender().recommend(engine_output)
    print(f"model      {MODEL_ID}")
    print(f"method     {call.recommendation.recommended_method}")
    print(f"price      {call.recommendation.recommended_price}")
    print(f"confidence {call.recommendation.confidence}")
    print(f"tokens     {call.prompt_tokens} in / {call.completion_tokens} out")
    print(f"latency    {call.latency_ms} ms")
    print(f"verified   {verify_selection(engine_output, call.recommendation) or 'ok'}")
    print()
    print(call.recommendation.justification)
    for risk in call.recommendation.risks:
        print(f"- {risk}")
