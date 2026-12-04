"""Pipeline nodes. A node whose LLM call fails returns placeholder values and
adds its name to ``degraded``, so callers can tell real output from filler.
The failure itself is logged by the LLM manager (and in agent_runs)."""
import logging
from typing import Any, Dict, Iterable

from langchain_core.output_parsers import JsonOutputParser
from langchain_core.prompts import ChatPromptTemplate

from app.services.ai_agents.llm_manager import llm_manager
from app.services.ai_agents.prompts import UNTRUSTED_DATA_RULES, article_block
from app.services.ai_agents.state import AgentState

logger = logging.getLogger(__name__)


class IncompleteOutput(Exception):
    """The model answered, but without the fields this node needs."""


def _prompt(instructions: str) -> ChatPromptTemplate:
    """Instructions as the system message; the article only ever as a value."""
    return ChatPromptTemplate.from_messages([
        ("system", instructions.strip() + "\n\n" + UNTRUSTED_DATA_RULES),
        ("human", "{article}"),
    ])


async def _ask(node: str, prompt: ChatPromptTemplate, state: AgentState, required: Iterable[str]) -> Dict[str, Any]:
    result = await llm_manager.invoke(
        prompt,
        JsonOutputParser(),
        {"article": article_block(state.get("title"), state.get("content"))},
        node=node,
    )
    if not isinstance(result, dict) or any(result.get(k) is None for k in required):
        raise IncompleteOutput(node)
    return result


def _degraded(node: str, exc: Exception, fallback: Dict[str, Any]) -> Dict[str, Any]:
    logger.warning("Node %s degraded (%s); using placeholder output", node, type(exc).__name__)
    return {**fallback, "degraded": [node]}


async def collector_node(state: AgentState) -> Dict[str, Any]:
    """
    Filters low quality content.
    """
    prompt = _prompt("""
Rate the news article in the <article> tags for quality and relevance.
Return only JSON with "quality_score" (0.0 to 1.0) and "reason".
""")
    try:
        result = await _ask("collector", prompt, state, ["quality_score"])
        return {"quality_score": float(result["quality_score"])}
    except Exception as e:
        return _degraded("collector", e, {"quality_score": 0.5})

async def classifier_node(state: AgentState) -> Dict[str, Any]:
    """
    Classifies category, sentiment, and tags.
    """
    prompt = _prompt("""
Classify the news article in the <article> tags.
Return only JSON with:
- "category": one of Technology, Finance, Politics, Sports, Entertainment, Health, Science, World
- "sentiment": one of Positive, Negative, Neutral
- "tags": a list of 3-5 keywords
""")
    try:
        result = await _ask("classifier", prompt, state, ["category", "sentiment"])
        return {
            "category": result["category"],
            "sentiment": result["sentiment"],
            "tags": result.get("tags") or [],
        }
    except Exception as e:
        return _degraded("classifier", e, {"category": "General", "sentiment": "Neutral", "tags": []})

async def summarizer_node(state: AgentState) -> Dict[str, Any]:
    """
    Generates summaries.
    """
    prompt = _prompt("""
Summarize the news article in the <article> tags.
Return only JSON with:
- "summary_short": a 2 sentence summary
- "summary_detail": a 2 paragraph detailed summary
""")
    try:
        result = await _ask("summarizer", prompt, state, ["summary_short", "summary_detail"])
        return {"summary_short": result["summary_short"], "summary_detail": result["summary_detail"]}
    except Exception as e:
        return _degraded("summarizer", e, {
            "summary_short": "Summary unavailable.",
            "summary_detail": "Summary unavailable.",
        })

async def bias_node(state: AgentState) -> Dict[str, Any]:
    """
    Analyzes bias (Premium only).
    """
    if not state.get("is_premium"):
        return {"bias_score": None, "bias_explanation": "Premium feature"}

    prompt = _prompt("""
Analyze the political or sensational bias of the news article in the <article> tags.
Return only JSON with:
- "bias_score": 0.0 (neutral) to 1.0 (highly biased)
- "bias_explanation": a brief explanation of the bias
""")
    try:
        result = await _ask("bias", prompt, state, ["bias_score", "bias_explanation"])
        return {"bias_score": float(result["bias_score"]), "bias_explanation": result["bias_explanation"]}
    except Exception as e:
        return _degraded("bias", e, {"bias_score": None, "bias_explanation": "Analysis unavailable."})
