"""The same agent loop, with LangGraph deciding which step comes next.

    python -m bankassist.graph_agent      prints the graph as a Mermaid diagram

The steps are the ones in agent_steps.py, unchanged. LangGraph is used for
what it adds to them: the nodes, and the routing between them. Its other
features (saved checkpoints, pausing for a person, parallel branches) are not
used, because this loop does not need them.
"""

from __future__ import annotations

import os
from typing import Any, TypedDict

# LangGraph installs LangSmith, a hosted tracing service. It is off unless these are set; set them
# to "false" here so that an environment variable left over from another project cannot turn it on.
os.environ["LANGSMITH_TRACING"] = "false"
os.environ["LANGCHAIN_TRACING_V2"] = "false"

from langgraph.graph import END, START, StateGraph  # noqa: E402

from bankassist.agent_steps import Llm, Run, ToolCaller, draft_step, model_step, tool_step  # noqa: E402
from bankassist.llm import LlmReply  # noqa: E402


class State(TypedDict):
    run: Run  # one object, changed in place by the steps
    reply: LlmReply | None  # the model's latest reply


def build_graph(llm: Llm, call_tool: ToolCaller, tool_specs: list[dict[str, Any]], max_steps: int):
    async def model(state: State) -> dict[str, Any]:
        run = state["run"]
        if run.result.steps >= max_steps:
            run.refuse("step_limit", shown=f"No answer within {max_steps} model calls.")
            return {"reply": None}
        return {"reply": await model_step(run, llm, tool_specs)}

    async def tools(state: State) -> dict[str, Any]:
        await tool_step(state["run"], state["reply"], call_tool)
        return {}

    def draft(state: State) -> dict[str, Any]:
        draft_step(state["run"], state["reply"])
        return {}

    def after_model(state: State) -> str:
        if state["run"].finished:
            return END
        return "tools" if state["reply"].tool_calls else "draft"

    def after_tools_or_draft(state: State) -> str:
        return END if state["run"].finished else "model"

    graph = StateGraph(State)
    graph.add_node("model", model)
    graph.add_node("tools", tools)
    graph.add_node("draft", draft)
    graph.add_edge(START, "model")
    graph.add_conditional_edges("model", after_model, ["tools", "draft", END])
    graph.add_conditional_edges("tools", after_tools_or_draft, ["model", END])
    graph.add_conditional_edges("draft", after_tools_or_draft, ["model", END])
    return graph.compile()


async def langgraph_loop(run: Run, llm: Llm, call_tool: ToolCaller, tool_specs: list[dict[str, Any]], max_steps: int) -> None:
    graph = build_graph(llm, call_tool, tool_specs, max_steps)
    # LangGraph's own limit counts node runs and raises an error when reached. The model node stops
    # the request with a refusal first; this limit is set above anything that node allows.
    await graph.ainvoke({"run": run, "reply": None}, {"recursion_limit": 2 * max_steps + 5})


if __name__ == "__main__":
    print(build_graph(None, None, [], 6).get_graph().draw_mermaid())
