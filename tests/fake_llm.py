"""LLM simulado: devuelve respuestas programadas, sin llamar a ningún servicio."""

import json
from dataclasses import dataclass, field

from livekit.agents import llm
from livekit.agents.types import DEFAULT_API_CONNECT_OPTIONS, NOT_GIVEN


@dataclass
class Reply:
    """Una respuesta del modelo: texto o llamada a una herramienta.

    Con `error`, falla después de enviar lo anterior, o de entrada si no hay nada.
    """

    text: str = ""
    tool: str = ""
    args: dict = field(default_factory=dict)
    error: Exception | None = None


class FakeLLM(llm.LLM):
    def __init__(self, *replies: Reply) -> None:
        super().__init__()
        self._replies = list(replies)
        self.requests: list[llm.ChatContext] = []
        self.tool_names: list[set[str]] = []

    def chat(
        self,
        *,
        chat_ctx,
        tools=None,
        conn_options=DEFAULT_API_CONNECT_OPTIONS,
        parallel_tool_calls=NOT_GIVEN,
        tool_choice=NOT_GIVEN,
        extra_kwargs=NOT_GIVEN,
    ) -> llm.LLMStream:
        assert self._replies, "El agente hizo más peticiones al LLM de las programadas"
        self.requests.append(chat_ctx.copy())
        self.tool_names.append({tool.info.name for tool in tools or []})
        return _FakeStream(
            self,
            reply=self._replies.pop(0),
            number=len(self.requests),
            chat_ctx=chat_ctx,
            tools=tools or [],
            conn_options=conn_options,
        )


class _FakeStream(llm.LLMStream):
    def __init__(self, fake: FakeLLM, *, reply: Reply, number: int, **kwargs) -> None:
        super().__init__(fake, **kwargs)
        self._reply = reply
        self._number = number

    async def _run(self) -> None:
        if self._reply.tool:
            delta = llm.ChoiceDelta(
                role="assistant",
                tool_calls=[
                    llm.FunctionToolCall(
                        name=self._reply.tool,
                        arguments=json.dumps(self._reply.args),
                        call_id=f"call-{self._number}",
                    )
                ],
            )
        else:
            delta = llm.ChoiceDelta(role="assistant", content=self._reply.text)
        if self._reply.text or self._reply.tool:
            self._event_ch.send_nowait(llm.ChatChunk(id=f"fake-{self._number}", delta=delta))
        if self._reply.error:
            raise self._reply.error
