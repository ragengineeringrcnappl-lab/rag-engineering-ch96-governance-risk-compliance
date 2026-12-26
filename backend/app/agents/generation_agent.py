"""Data-plane Agent 4 - Generation. Fits the retrieved passages into the input budget, then asks the answerer
(extractive offline, or an Azure OpenAI chat deployment behind FF_AZURE_CHAT_ENABLED) for a cited answer.
"""

from __future__ import annotations

from app.llm.budget import fit_context

MAX_INPUT_TOKENS = 900
MAX_OUTPUT_TOKENS = 220


async def run(state: dict, deps) -> dict:
    passages = fit_context(state.get("passages", []), MAX_INPUT_TOKENS)
    if not passages:
        return {"answer": None, "model_id": deps.answerer.model_id, "passages": []}
    answer = await deps.answerer.answer(state["question"], passages, MAX_OUTPUT_TOKENS)
    return {"answer": answer or None, "model_id": deps.answerer.model_id, "passages": passages}
