import logging
from collections.abc import AsyncIterable

from livekit.agents import Agent, APIError, RunContext, function_tool, llm
from src.prompt import build_system_prompt
from src.session import CallSession
from src.tools_logic import CobranzaToolsLogic

logger = logging.getLogger("agente-cobranzas")

# Frases fijas para cuando falla el LLM: no dependen de él.
CUT_APOLOGY = " Disculpe, se cortó un momento. "
ASK_TO_REPEAT = "Disculpe, tengo un problema técnico. ¿Me lo puede repetir, por favor?"
FALLBACK_GREETING = (
    "Hola, le saluda el asistente virtual de AnonyBank. Para verificar su identidad, "
    "¿me indica los últimos 4 dígitos de su DNI?"
)
MAX_RESUMES = 2


class CobranzaAgent(Agent):
    def __init__(self, session: CallSession, config: dict):
        # Instructions directas para compatibilidad con el framework
        super().__init__(instructions=build_system_prompt(session))
        self.call_session = session
        self.config = config
        self.logic = CobranzaToolsLogic(session, config)

    async def on_enter(self) -> None:
        """Saludo inicial generado por el LLM.

        Con generate_reply() el texto llega al TTS a medida que se genera; con
        session.say() y textos largos había silencios a mitad de frase.
        El saludo no dice el motivo de la llamada: la deuda solo se menciona
        después de verificar la identidad.
        """
        nombre = self.call_session.deudor_data.get("nombre", "") if self.call_session.deudor_data else "el cliente"
        self.session.generate_reply(
            instructions=f"Saluda a {nombre} y preséntate como el asistente virtual de AnonyBank. "
            "Pídele los últimos 4 dígitos de su DNI para verificar su identidad. "
            "Todavía no digas por qué llamas: el motivo se explica solo después de "
            "verificar su identidad. "
            "Sé profesional y breve: dos oraciones como máximo."
        )

    async def llm_node(self, chat_ctx, tools, model_settings) -> AsyncIterable:
        """Genera la respuesta y la retoma si el LLM falla a mitad.

        LiveKit reintenta por su cuenta solo mientras no se haya enviado texto.
        Sin esto, un fallo posterior deja la frase cortada y al agente callado.
        """
        context = chat_ctx
        spoken = ""
        for attempt in range(MAX_RESUMES + 1):
            partial = ""
            called_tool = False
            try:
                async for chunk in Agent.default.llm_node(self, context, tools, model_settings):
                    if isinstance(chunk, str):
                        partial += chunk
                    elif isinstance(chunk, llm.ChatChunk) and chunk.delta:
                        partial += chunk.delta.content or ""
                        called_tool = called_tool or bool(chunk.delta.tool_calls)
                    yield chunk
                return
            except APIError:
                if called_tool:
                    # La herramienta ya se ejecuta: repetir podría duplicar el registro.
                    # La conversación sigue con su resultado.
                    return
                if not partial.strip() or attempt == MAX_RESUMES:
                    logger.warning("El LLM no respondió: se usa una frase fija")
                    has_user_turn = any(m.role == "user" for m in chat_ctx.messages())
                    starting = not has_user_turn and not (spoken + partial).strip()
                    yield FALLBACK_GREETING if starting else f" {ASK_TO_REPEAT}"
                    return

                logger.warning("Respuesta del LLM cortada: se retoma la frase")
                yield CUT_APOLOGY
                spoken += partial + CUT_APOLOGY
                context = chat_ctx.copy()
                context.add_message(role="assistant", content=spoken)
                context.add_message(
                    role="system",
                    content="Tu última respuesta se cortó y ya te disculpaste. Repite completa "
                    "solo la frase que quedó a medias y termina la respuesta. No saludes ni te "
                    "disculpes otra vez, y no repitas las frases que sí terminaste.",
                )

    @function_tool()
    async def verify_identity(self, context: RunContext, dni_digits: str):
        """Verifica los últimos 4 dígitos del DNI del deudor."""
        return await self.logic.verify_identity_logic(dni_digits)

    @function_tool()
    async def get_debt_info(self, context: RunContext):
        """Obtiene la información de deuda del deudor actual. Solo usar después de verificar identidad."""
        return await self.logic.get_debt_info_logic()

    @function_tool()
    async def calculate_discount(self, context: RunContext, porcentaje_descuento: float):
        """Calcula el monto final aplicando un descuento permitido sobre la deuda actual."""
        return await self.logic.calculate_discount_logic(porcentaje_descuento)

    @function_tool()
    async def register_payment_plan(
        self,
        context: RunContext,
        tipo_plan: str,
        monto_cuota: float,
        num_cuotas: int,
        fecha_primer_pago: str,
    ):
        """Registra un acuerdo de pago confirmado por el deudor."""
        return await self.logic.register_payment_plan_logic(
            tipo_plan, monto_cuota, num_cuotas, fecha_primer_pago
        )

    @function_tool()
    async def schedule_callback(self, context: RunContext, fecha: str, motivo: str):
        """Programa una devolución de llamada para el deudor actual."""
        return await self.logic.schedule_callback_logic(fecha, motivo)

    @function_tool()
    async def escalate_to_human(self, context: RunContext, motivo: str):
        """Escala la llamada a un agente humano."""
        return await self.logic.escalate_to_human_logic(motivo)
