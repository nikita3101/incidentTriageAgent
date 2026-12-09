"""Generic ReAct loop on LangGraph, shared by B, C's lead and C's workers.

    agent --(tool calls)--> tools --> agent ... --(final tool)--> END

The loop traces every LLM call (tokens, cost, latency). Tool execution is delegated to
`handle_tool`, so each architecture keeps its own allowlists and tracing via `ToolBox`.
The model must always call a tool (`tool_choice="required"`). The run ends when it calls the
final tool; on the last allowed step it is forced to call it.
"""

from __future__ import annotations

import json
from collections.abc import Callable
from typing import Annotated, Any, TypedDict

from langchain_core.messages import AIMessage, HumanMessage, SystemMessage, ToolMessage
from langgraph.graph import END, StateGraph
from langgraph.graph.message import add_messages

from ..config import cost_usd
from ..schemas import EventType, TriageReport
from ..tracing import TraceRecorder

SUBMIT = "submit_report"
SUBMIT_SPEC = {
    "type": "function",
    "function": {
        "name": SUBMIT,
        "description": "Submit the final triage report. Call this once, when you are done.",
        "parameters": TriageReport.model_json_schema(),
    },
}


class State(TypedDict):
    messages: Annotated[list, add_messages]
    final: dict | None
    llm_calls: int


def run_loop(
    llm: Any,
    *,
    model: str,
    agent: str,
    system: str,
    user: str,
    specs: list[dict],
    final_spec: dict,
    handle_tool: Callable[[str, dict], str],
    recorder: TraceRecorder,
    max_steps: int,
    nudge_at: tuple[int, ...] = (),
) -> dict:
    """Returns the arguments of the final tool call. Raises if the run ends without one."""
    final_name = final_spec["function"]["name"]
    free = llm.bind_tools(specs + [final_spec], tool_choice="required")
    forced = llm.bind_tools([final_spec], tool_choice=final_name)

    def agent_node(state: State) -> dict:
        n = state["llm_calls"]
        bound = forced if n >= max_steps - 1 else free
        msgs = state["messages"]
        if n in nudge_at:  # ephemeral, not stored in the history
            msgs = msgs + [
                HumanMessage(
                    f"{max_steps - n} steps left. Submit as soon as you can cite evidence."
                )
            ]
        with recorder.timed() as t:
            msg: AIMessage = bound.invoke(msgs)
        usage = getattr(msg, "usage_metadata", None) or {}
        tin, tout = usage.get("input_tokens", 0), usage.get("output_tokens", 0)
        recorder.emit(
            agent,
            EventType.LLM_CALL,
            model=model,
            tokens_in=tin,
            tokens_out=tout,
            cost_usd=cost_usd(model, tin, tout),
            latency_ms=t["ms"],
            result_preview=json.dumps([c["name"] for c in msg.tool_calls]) or msg.content,
        )
        return {"messages": [msg], "llm_calls": n + 1}

    def tools_node(state: State) -> dict:
        out: list = []
        for call in state["messages"][-1].tool_calls:
            if call["name"] == final_name:
                return {"final": call["args"]}  # ends the run; other calls are dropped
            out.append(
                ToolMessage(
                    content=handle_tool(call["name"], call["args"]), tool_call_id=call["id"]
                )
            )
        return {"messages": out}

    def route(state: State) -> str:
        return "tools" if state["messages"][-1].tool_calls else END

    def after_tools(state: State) -> str:
        return END if state.get("final") is not None else "agent"

    g = StateGraph(State)
    g.add_node("agent", agent_node)
    g.add_node("tools", tools_node)
    g.set_entry_point("agent")
    g.add_conditional_edges("agent", route, {"tools": "tools", END: END})
    g.add_conditional_edges("tools", after_tools, {"agent": "agent", END: END})
    final = g.compile().invoke(
        {
            "messages": [SystemMessage(system), HumanMessage(user)],
            "final": None,
            "llm_calls": 0,
        },
        {"recursion_limit": 2 * max_steps + 5},
    )
    if final.get("final") is None:
        raise RuntimeError(f"{agent} ended without calling {final_name}")
    return final["final"]
