"""The agent as a LangGraph state machine.

    route -> retrieve -> answer -> verify --ok--------------------------> END
                ^                    |
                |                    +--no citable answer, 1st try--> rewrite
                +----------------------------------------------------------+
                                     (rewrite says out of scope) --> END

Every path ends after at most three LLM calls (answer, rewrite, answer), which keeps the
free-tier quota and the latency bounded. Routing and verification are plain code.
"""

import logging
import time
from collections.abc import Callable
from typing import Literal, TypedDict, cast

from langgraph.graph import START, StateGraph
from langgraph.graph.state import CompiledStateGraph

from compliance_copilot.agent.rewrite import rewrite_query
from compliance_copilot.agent.routing import detect_regulation, filter_regulation
from compliance_copilot.answer.models import Answer
from compliance_copilot.answer.service import AnswerService, Draft, select_context
from compliance_copilot.llm.client import LLMError
from compliance_copilot.retrieval.chunking import Chunk

logger = logging.getLogger(__name__)

MAX_REWRITES = 1


class AgentState(TypedDict, total=False):
    question: str
    lang: str | None
    regulation: str | None
    query: str
    rewritten_query: str | None
    rewrites: int
    chunks: list[Chunk]  # ranked search results of every attempt, newest first
    context: dict[str, list[Chunk]]
    draft: Draft
    steps: list[str]
    stop: bool  # set by rewrite when a retry would not help


class CopilotAgent:
    """Same interface as AnswerService (``answer(question, lang)``), but it can retry."""

    def __init__(
        self, service: AnswerService, clock: Callable[[], float] = time.perf_counter
    ) -> None:
        self.service = service
        self.llm = service.llm
        self._clock = clock
        self.graph = self._build()

    # --- nodes -------------------------------------------------------------------------
    def _route(self, state: AgentState) -> AgentState:
        question = state["question"]
        return {
            "lang": self.service.language(question, state.get("lang")),
            "regulation": detect_regulation(question),
            "query": question,
            "rewrites": 0,
            "chunks": [],
            "steps": ["route"],
        }

    def _retrieve(self, state: AgentState) -> AgentState:
        lang = state["lang"] or "en"
        found = filter_regulation(self.service.search(state["query"], lang), state["regulation"])
        # On a retry, the new results go first and the old ones fill any space left.
        chunks = found + state["chunks"]
        return {
            "chunks": chunks,
            "context": select_context(chunks),
            "steps": [*state["steps"], "retrieve"],
        }

    def _answer(self, state: AgentState) -> AgentState:
        draft = self.service.draft(state["question"], state["lang"] or "en", state["context"])
        return {"draft": draft, "steps": [*state["steps"], "answer"]}

    def _verify(self, state: AgentState) -> AgentState:
        outcome = "ok" if state["draft"].refusal is None else state["draft"].refusal
        return {"steps": [*state["steps"], f"verify:{outcome}"]}

    def _rewrite(self, state: AgentState) -> AgentState:
        update: AgentState = {"rewrites": state["rewrites"] + 1, "stop": True}
        try:
            result = rewrite_query(self.llm, state["question"])
        except LLMError as exc:  # keep the first (refusal) draft rather than fail the request
            logger.warning("query rewrite failed: %s", exc)
            update["steps"] = [*state["steps"], "rewrite:failed"]
            return update
        if not result.in_scope or not result.query:
            update["steps"] = [*state["steps"], "rewrite:out_of_scope"]
            return update
        update["stop"] = False
        update["query"] = result.query
        update["rewritten_query"] = result.query
        update["steps"] = [*state["steps"], "rewrite"]
        return update

    # --- edges -------------------------------------------------------------------------
    @staticmethod
    def _after_verify(state: AgentState) -> Literal["rewrite", "__end__"]:
        if state["draft"].refusal is not None and state["rewrites"] < MAX_REWRITES:
            return "rewrite"
        return "__end__"

    @staticmethod
    def _after_rewrite(state: AgentState) -> Literal["retrieve", "__end__"]:
        return "__end__" if state["stop"] else "retrieve"

    def _build(self) -> CompiledStateGraph[AgentState, None, AgentState, AgentState]:
        graph = StateGraph(AgentState)
        graph.add_node("route", self._route)
        graph.add_node("retrieve", self._retrieve)
        graph.add_node("answer", self._answer)
        graph.add_node("verify", self._verify)
        graph.add_node("rewrite", self._rewrite)
        graph.add_edge(START, "route")
        graph.add_edge("route", "retrieve")
        graph.add_edge("retrieve", "answer")
        graph.add_edge("answer", "verify")
        graph.add_conditional_edges("verify", self._after_verify)
        graph.add_conditional_edges("rewrite", self._after_rewrite)
        return graph.compile()

    # --- public ------------------------------------------------------------------------
    def answer(self, question: str, lang: str | None = None) -> Answer:
        start = self._clock()
        state = cast(AgentState, self.graph.invoke({"question": question, "lang": lang}))
        return self.service.finish(
            question,
            state["lang"] or "en",
            state["context"],
            state["draft"],
            start,
            steps=state["steps"],
            rewritten_query=state.get("rewritten_query"),
        )

    def mermaid(self) -> str:
        """The graph as a Mermaid diagram (for the README)."""
        return str(self.graph.get_graph().draw_mermaid())
