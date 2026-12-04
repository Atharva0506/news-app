"""Test doubles shared by several test modules."""
import asyncio

from langchain_core.messages import AIMessage, AIMessageChunk


class FakeLLM:
    """Duck-typed chat model. mode: ok | hang | rate_limit | error | break_mid_stream."""

    def __init__(self, mode="ok", text="hello", usage=(7, 3)):
        self.mode, self.text, self.usage = mode, text, usage
        self.calls = 0
        self.seen = []  # the messages of every call, as sent to the model

    def _capture(self, messages):
        self.seen.append(messages.to_messages() if hasattr(messages, "to_messages") else list(messages))

    def _usage(self):
        return {"input_tokens": self.usage[0], "output_tokens": self.usage[1],
                "total_tokens": sum(self.usage)}

    async def _fail_or_wait(self):
        if self.mode == "hang":
            await asyncio.sleep(3600)
        if self.mode == "rate_limit":
            raise RuntimeError("429 RESOURCE_EXHAUSTED: quota exceeded")
        if self.mode == "error":
            raise RuntimeError("503 Service Unavailable")

    async def ainvoke(self, messages):
        self.calls += 1
        self._capture(messages)
        await self._fail_or_wait()
        return AIMessage(content=self.text, usage_metadata=self._usage())

    async def astream(self, messages):
        self.calls += 1
        self._capture(messages)
        await self._fail_or_wait()
        yield AIMessageChunk(content=self.text[:2])
        if self.mode == "break_mid_stream":
            raise RuntimeError("connection reset")
        yield AIMessageChunk(content=self.text[2:], usage_metadata=self._usage())
