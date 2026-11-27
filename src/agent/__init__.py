"""BOI Agent package — lazily exports the agent classes.

Imports are lazy so the deep-agent path does not need DLLMForge installed.
"""

__all__ = ["BOIAgent", "DeepBOIAgent"]


def __getattr__(name: str):
    if name == "BOIAgent":
        from .agent import BOIAgent

        return BOIAgent
    if name == "DeepBOIAgent":
        from .deep_agent import DeepBOIAgent

        return DeepBOIAgent
    raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
