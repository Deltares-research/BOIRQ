"""LLM factory shared by the classic SimpleAgent and the deep agent.

Kept free of DLLMForge imports (except for the optional ``deltares`` provider) so
the deep-agent path can run without the SimpleAgent stack.
"""
import os

from dotenv import load_dotenv

load_dotenv(".env.local")
load_dotenv()


def get_default_model_name(provider: str) -> str | None:
    """Return the provider-specific model or deployment configured in the environment."""
    if provider.lower() == "azure-openai":
        return os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME")
    if provider.lower() == "openai":
        return os.getenv("OPENAI_MODEL_NAME", "gpt-4o")
    return os.getenv("BOI_MODEL_NAME", "gemma3:latest")


def create_llm(
    model_provider: str | None = None,
    model_name: str | None = None,
    temperature: float = 0.1,
):
    """Instantiate the LangChain chat model for the given provider."""
    provider = (model_provider or os.getenv("BOI_MODEL_PROVIDER", "ollama")).lower()
    name = model_name or get_default_model_name(provider)

    if provider == "deltares":
        from dllmforge.LLMs.Deltares_LLMs import DeltaresOllamaLLM

        return DeltaresOllamaLLM(
            base_url=os.getenv("DELTARES_BASE_URL", ""), model_name=name
        )

    if provider == "ollama":
        from langchain_ollama import ChatOllama

        return ChatOllama(
            model=name or os.getenv("OLLAMA_MODEL", "gemma3:latest"),
            temperature=temperature,
        )

    if provider == "azure-openai":
        from langchain_openai import AzureChatOpenAI

        effort = os.getenv("AZURE_OPENAI_REASONING_EFFORT") or None
        extra = {}
        if effort:
            # Reasoning models reject `temperature` and need the Responses API for tools.
            extra = {
                "reasoning_effort": effort,
                "use_responses_api": True,
            }
        else:
            extra = {"temperature": temperature}
        return AzureChatOpenAI(
            azure_endpoint=os.getenv("AZURE_OPENAI_ENDPOINT"),
            api_key=os.getenv("AZURE_OPENAI_API_KEY"),
            azure_deployment=name or os.getenv("AZURE_OPENAI_DEPLOYMENT_NAME"),
            api_version=os.getenv("AZURE_OPENAI_API_VERSION", "2024-02-01"),
            **extra,
        )

    if provider == "openai":
        from langchain_openai import ChatOpenAI

        return ChatOpenAI(
            api_key=os.getenv("OPENAI_API_KEY"),
            model=name or os.getenv("OPENAI_MODEL_NAME", "gpt-4o"),
            temperature=temperature,
        )

    raise ValueError(
        f"Unknown model_provider '{provider}'. "
        "Choose from: deltares, ollama, azure-openai, openai."
    )
