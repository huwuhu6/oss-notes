"""LangGraph-only replay control: two interrupts in one task, no DeerFlow side effects."""

import json
from typing import TypedDict

from langgraph.checkpoint.memory import InMemorySaver
from langgraph.graph import END, START, StateGraph
from langgraph.types import Command, interrupt


class State(TypedDict):
    done: bool


def run():
    seen = []

    def review(state):
        for item in ("A", "B"):
            value = interrupt(item)
            seen.append([item, value])
        return {"done": True}

    builder = StateGraph(State)
    builder.add_node("review", review)
    builder.add_edge(START, "review")
    builder.add_edge("review", END)
    graph = builder.compile(checkpointer=InMemorySaver())
    config = {"configurable": {"thread_id": "fixture"}}
    result = graph.invoke({"done": False}, config)
    steps = []
    for item, answer in (("A", "approve"), ("B", "reject")):
        (pause,) = result["__interrupt__"]
        assert pause.value == item
        seen.clear()
        result = graph.invoke(Command(resume={pause.id: answer}), config)
        steps.append(dict(sent=[item, answer], returned=list(seen)))
    assert result["done"]
    assert steps[0]["returned"] == [["A", "approve"]]
    assert steps[1]["returned"] == [["A", "approve"], ["B", "reject"]]
    return steps


if __name__ == "__main__":
    print(json.dumps(run()))
