"""Pipeline nodes. A node whose LLM call fails returns placeholder values and
adds its name to ``degraded``, so callers can tell real output from filler.
The failure itself is logged by the LLM manager (and in agent_runs)."""
import logging
from typing import Any, Dict, Iterable

from langchain_core.output_parsers import JsonOutputParser
from langchain_core.prompts import ChatPromptTemplate

from app.services.ai_agents.llm_manager import llm_manager
from app.services.ai_agents.state import AgentState

logger = logging.getLogger(__name__)


class IncompleteOutput(Exception):
    """The model answered, but without the fields this node needs."""


async def _ask(node: str, prompt: ChatPromptTemplate, state: AgentState, required: Iterable[str]) -> Dict[str, Any]:
    result = await llm_manager.invoke(
        prompt,
        JsonOutputParser(),
        {"title": state["title"], "content": state["content"]},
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
    prompt = ChatPromptTemplate.from_template(
        """
        Analyze the following news article content for quality and relevance.
        Return a JSON with "quality_score" (0.0 to 1.0) and "reason".
        
        Title: {title}
        Content: {content}
        """
    )
    try:
        result = await _ask("collector", prompt, state, ["quality_score"])
        return {"quality_score": float(result["quality_score"])}
    except Exception as e:
        return _degraded("collector", e, {"quality_score": 0.5})

async def classifier_node(state: AgentState) -> Dict[str, Any]:
    """
    Classifies category, sentiment, and tags.
    """
    prompt = ChatPromptTemplate.from_template(
        """
        Classify this news article.
        Return JSON with:
        - "category": (Technology, Finance, Politics, Sports, Entertainment, Health, Science, World)
        - "sentiment": (Positive, Negative, Neutral)
        - "tags": [list of 3-5 keywords]
        
        Title: {title}
        Content: {content}
        """
    )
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
    prompt = ChatPromptTemplate.from_template(
        """
        Summarize this article.
        Return JSON with:
        - "summary_short": 2 sentence summary
        - "summary_detail": 2 paragraph detailed summary
        
        Title: {title}
        Content: {content}
        """
    )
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

    prompt = ChatPromptTemplate.from_template(
        """
        Analyze the political or sensational bias of this article.
        Return JSON with:
        - "bias_score": 0.0 (Neutral) to 1.0 (Highly Biased)
        - "bias_explanation": Brief explanation of the bias
        
        Title: {title}
        Content: {content}
        """
    )
    try:
        result = await _ask("bias", prompt, state, ["bias_score", "bias_explanation"])
        return {"bias_score": float(result["bias_score"]), "bias_explanation": result["bias_explanation"]}
    except Exception as e:
        return _degraded("bias", e, {"bias_score": None, "bias_explanation": "Analysis unavailable."})
