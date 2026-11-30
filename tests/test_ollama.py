import traceback

from pydantic_ai import Agent
from pydantic_ai.models.ollama import OllamaModel
from pydantic_ai.providers.ollama import OllamaProvider


try:
    provider = OllamaProvider(base_url="http://localhost:11434/v1")
    model = OllamaModel("qwen3.5-9b-8k:latest", provider=provider)
    agent = Agent(model, instructions="Answer questions concisely.")

    result = agent.run_sync(
        "What is 17 multiplied by 23? Reply with just the answer."
    )
    print(result.output)
except Exception as exc:
    traceback.print_exception(exc)
