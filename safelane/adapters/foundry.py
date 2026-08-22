import os
import asyncio
import logging
from contextlib import contextmanager
from datetime import datetime, timezone

logger = logging.getLogger('safelane.foundry')

# ── LLM enrichment ───────────────────────────────────────────────────────────

_LLM_SYSTEM_PROMPT = """\
You are a senior engineer writing a plain-English deployment risk summary for a \
pull request author. You will receive a structured markdown risk brief produced by \
SafeLane's deterministic analysis pipeline. Your job is to rewrite it so it reads \
naturally and helpfully, while preserving every finding, every recommendation, and \
every status exactly as given. Do NOT add new risk claims, do NOT remove existing \
ones, do NOT change severity levels, and do NOT alter the score or decision. \
Keep the markdown structure (headings, bullet lists, code blocks) intact.\
"""

def _llm_rewrite_sync(brief: str) -> str:
    """Synchronous OpenAI call — wrapped in asyncio.to_thread by the caller."""
    from openai import AzureOpenAI  # optional dependency

    client = AzureOpenAI(
        azure_endpoint=os.environ["AZURE_OPENAI_ENDPOINT"],
        api_key=os.environ["AZURE_OPENAI_API_KEY"],
        api_version="2024-02-01",
    )
    deployment = os.environ.get("AZURE_OPENAI_DEPLOYMENT", "gpt-4o-mini")

    response = client.chat.completions.create(
        model=deployment,
        messages=[
            {"role": "system", "content": _LLM_SYSTEM_PROMPT},
            {"role": "user",   "content": f"Here is the risk brief to rewrite:\n\n{brief}"},
        ],
        temperature=0.3,
        max_tokens=1500,
    )
    content = response.choices[0].message.content
    return content.strip() if content else brief


async def enrich_risk_brief_with_llm(brief: str) -> str:
    """
    Optionally rewrite the risk brief using GPT-4o-mini for readability.

    INVARIANT: This function can only change the *wording* of the brief.
    The score, decision, and severity labels are computed deterministically
    before this function is called and are never altered here.

    Falls back to the original brief silently on any error (missing env vars,
    network failure, content-safety block, etc.).
    """
    required = ("AZURE_OPENAI_ENDPOINT", "AZURE_OPENAI_API_KEY", "AZURE_OPENAI_DEPLOYMENT")
    if not all(os.environ.get(k) for k in required):
        logger.debug("Azure OpenAI not configured — skipping LLM enrichment of risk brief.")
        return brief

    try:
        enriched = await asyncio.to_thread(_llm_rewrite_sync, brief)
        logger.info("LLM enrichment of risk brief succeeded.")

        # Content-safety gate: if Foundry content safety is configured, screen it
        is_safe = await check_content_safety(enriched)
        if not is_safe:
            logger.warning("Content Safety flagged LLM-enriched brief — falling back to deterministic template.")
            return brief

        return enriched
    except Exception as exc:
        logger.warning(f"LLM enrichment failed ({type(exc).__name__}: {exc}) — using deterministic brief.")
        return brief

def get_foundry_client():
    """Get a Foundry project connection. Returns None if not configured."""
    conn_str = os.getenv("AZURE_FOUNDRY_PROJECT_CONNECTION_STRING")
    if not conn_str:
        return None
    try:
        from azure.ai.projects import AIProjectClient
        from azure.identity import DefaultAzureCredential
        return AIProjectClient.from_connection_string(conn_str, credential=DefaultAzureCredential())
    except Exception:
        logger.debug("Foundry client unavailable, continuing without it")
        return None

def setup_tracing():
    """Initialize OpenTelemetry tracing to Application Insights. No-op if not configured."""
    conn_str = os.getenv("APPLICATIONINSIGHTS_CONNECTION_STRING")
    if not conn_str:
        return
    try:
        from azure.monitor.opentelemetry import configure_azure_monitor
        configure_azure_monitor(connection_string=conn_str)
    except Exception:
        logger.debug("Tracing setup skipped")

@contextmanager
def trace_agent_call(agent_name: str):
    """Context manager for tracing an individual agent call. No-op if tracing unavailable."""
    try:
        from opentelemetry import trace
        tracer = trace.get_tracer("safelane")
        with tracer.start_as_current_span(f"safelane.agent.{agent_name}") as span:
            span.set_attribute("safelane.agent.name", agent_name)
            yield span
    except Exception:
        yield None

@contextmanager
def trace_orchestrate(pr_number: int, repo: str):
    """Context manager for tracing the full orchestration. No-op if unavailable."""
    try:
        from opentelemetry import trace
        tracer = trace.get_tracer("safelane")
        with tracer.start_as_current_span("safelane.orchestrate") as span:
            span.set_attribute("safelane.pr_number", pr_number)
            span.set_attribute("safelane.repo", repo)
            yield span
    except Exception:
        yield None

async def check_content_safety(text: str) -> bool:
    """Screen text through Azure Content Safety. Returns True if safe, True (default-safe) if unavailable."""
    endpoint = os.getenv("AZURE_CONTENT_SAFETY_ENDPOINT")
    key = os.getenv("AZURE_CONTENT_SAFETY_KEY")
    if not endpoint or not key:
        return True
    try:
        from azure.ai.contentsafety import ContentSafetyClient
        from azure.ai.contentsafety.models import AnalyzeTextOptions
        from azure.core.credentials import AzureKeyCredential
        import asyncio
        client = ContentSafetyClient(endpoint, AzureKeyCredential(key))
        result = await asyncio.to_thread(
            client.analyze_text, AnalyzeTextOptions(text=text[:5000])
        )
        # Check if any category severity is above threshold
        for cat in [result.hate_result, result.self_harm_result, result.sexual_result, result.violence_result]:
            if cat and cat.severity > 2:
                return False
        return True
    except Exception:
        return True  # default-safe on failure

def apply_policy_guardrails(verdict_report, pr_payload) -> dict | None:
    """Apply policy guardrails: auto-escalation + audit trail. Returns audit entry or None."""
    audit_entry = {
        "score": verdict_report.confidence_score,
        "decision": verdict_report.decision,
        "escalated": verdict_report.confidence_score < 30,
        "timestamp": datetime.now(timezone.utc).isoformat(),
        "pr_number": pr_payload.pr_number if hasattr(pr_payload, 'pr_number') else None,
        "repo": pr_payload.repo if hasattr(pr_payload, 'repo') else None,
    }
    logger.info(f"Audit: score={audit_entry['score']} decision={audit_entry['decision']} escalated={audit_entry['escalated']}")
    # If tracing is available, export as a span
    try:
        from opentelemetry import trace
        tracer = trace.get_tracer("safelane")
        with tracer.start_as_current_span("safelane.audit") as span:
            for k, v in audit_entry.items():
                span.set_attribute(f"safelane.audit.{k}", str(v))
    except Exception:
        pass
    return audit_entry

async def evaluate_quality(text: str, reference: str) -> dict | None:
    """Evaluate groundedness/relevance of LLM text. Returns scores or None if unavailable."""
    # Optional: use Azure AI Evaluation SDK
    return None
