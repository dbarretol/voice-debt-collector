import logging
from collections.abc import AsyncIterable
from datetime import datetime

from livekit.agents import Agent, APIError, RunContext, ToolResult, function_tool, llm
from src.prompt import build_system_prompt
from src.session import CallSession
from src.tools_logic import CobranzaToolsLogic, reads_summary

logger = logging.getLogger("agente-cobranzas")

# Frases fijas para cuando falla el LLM: no dependen de él.
CUT_APOLOGY = " Disculpe, se cortó un momento. "
ASK_TO_REPEAT = "Disculpe, tengo un problema técnico. ¿Me lo puede repetir, por favor?"
MAX_RESUMES = 2
# Despedida al derivar. No menciona la deuda: también se usa si no se verificó la identidad.
ESCALATION_FAREWELL = (
    "Voy a derivar su caso a un asesor de AnonyBank, que se comunicará con usted. "
    "Gracias por su tiempo. Hasta luego."
)
# Si se deriva porque se agotaron los intentos de verificar el DNI, se dice por qué.
UNVERIFIED_FAREWELL = "No pude verificar su identidad. " + ESCALATION_FAREWELL
# Despedida al terminar la llamada sin derivar.
CLOSING_FAREWELL = "Gracias por su tiempo. Hasta luego."


def build_greeting(nombre: str | None, now: datetime | None = None) -> str:
    """Saludo fijo: lo escribe el código, no el LLM.

    Sale al instante, no gasta una petición y no depende de que Gemini responda.
    No dice el motivo de la llamada: la deuda se menciona solo tras verificar la identidad.
    """
    hour = (now or datetime.now()).hour
    if hour < 12:
        saludo = "Buenos días"
    elif hour < 19:
        saludo = "Buenas tardes"
    else:
        saludo = "Buenas noches"
    destinatario = f", {nombre}" if nombre else ""
    return (
        f"{saludo}{destinatario}. Le saluda el asistente virtual de AnonyBank. "
        "Para verificar su identidad, ¿me indica los últimos 4 dígitos de su DNI?"
    )


class CobranzaAgent(Agent):
    def __init__(self, session: CallSession, config: dict):
        # Instructions directas para compatibilidad con el framework
        super().__init__(instructions=build_system_prompt(session, config["business"]))
        self.call_session = session
        self.config = config
        self.logic = CobranzaToolsLogic(session, config)

    async def on_enter(self) -> None:
        nombre = self.call_session.deudor_data.get("nombre") if self.call_session.deudor_data else None
        # Sin interrupciones: en la prueba con voz, un ruido del micrófono cortó el saludo
        # antes de que pidiera el DNI.
        self.session.say(build_greeting(nombre), allow_interruptions=False)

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
                    yield f" {ASK_TO_REPEAT}"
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
        """Verifica los últimos 4 dígitos del DNI del deudor. Si son correctos, devuelve también la deuda."""
        return await self.logic.verify_identity_logic(dni_digits)

    @function_tool()
    async def get_debt_info(self, context: RunContext):
        """Vuelve a leer la deuda del deudor. Ya viene en la respuesta de verify_identity."""
        return await self.logic.get_debt_info_logic()

    @function_tool()
    async def calculate_discount(self, context: RunContext, porcentaje_descuento: float):
        """Calcula el monto final aplicando un descuento permitido sobre la deuda actual."""
        return await self.logic.calculate_discount_logic(porcentaje_descuento)

    def _user_turns(self) -> int:
        """Mensajes del deudor hasta ahora, incluido el del turno en curso."""
        return sum(1 for message in self.chat_ctx.messages() if message.role == "user")

    @function_tool()
    async def propose_payment_plan(
        self,
        context: RunContext,
        tipo_plan: str,
        monto_cuota: float,
        num_cuotas: int,
        fecha_primer_pago: str,
    ):
        """Propone un acuerdo de pago y devuelve un resumen para leérselo al deudor. No lo registra.

        Úsala solo cuando el deudor eligió una opción y dijo la fecha; no para responder preguntas.

        Args:
            tipo_plan: pago_total, 3_cuotas, 6_cuotas o promesa_pago.
            monto_cuota: Monto de cada cuota en soles; en pago_total y promesa_pago, el monto completo.
            num_cuotas: 1 en pago_total y promesa_pago; 3 o 6 en las cuotas.
            fecha_primer_pago: Fecha que eligió el deudor, en formato YYYY-MM-DD.
        """
        return await self.logic.propose_payment_plan_logic(
            tipo_plan, monto_cuota, num_cuotas, fecha_primer_pago, self._user_turns()
        )

    @function_tool()
    async def confirm_payment_plan(self, context: RunContext):
        """Registra el acuerdo propuesto. Úsala solo cuando el deudor confirmó el resumen."""
        plan = self.call_session.pending_plan
        turn = self._user_turns()
        closed = self.call_session.call_ended or self.call_session.escalated
        if plan and not closed and turn > plan["turn"] and not self._summary_heard(plan):
            logger.warning("El deudor no oyó el resumen completo: se repite antes de registrar")
            # Lo dice el código y sin interrupciones: así se oye entero y se repite solo una vez.
            self.session.say(self.logic.repeat_summary(turn), allow_interruptions=False)
            return ToolResult(
                {
                    "status": "error",
                    "error": "No se registró: el deudor interrumpió el resumen. Ya se le está "
                    "repitiendo. Si confirma, invoca confirm_payment_plan otra vez.",
                },
                reply_required=False,
            )
        return await self.logic.confirm_payment_plan_logic(turn)

    def _summary_heard(self, plan: dict) -> bool:
        """Si el deudor oyó el resumen del acuerdo pendiente hasta la pregunta final."""
        if plan.get("read_in_full"):
            return True
        for item in reversed(self.chat_ctx.items):
            if item.type == "function_call_output" and item.name == "propose_payment_plan":
                return False
            if item.type == "message" and item.role == "assistant":
                if reads_summary(item.text_content or "", plan):
                    return True
        return False

    @function_tool()
    async def cancel_payment_plan(self, context: RunContext):
        """Anula el acuerdo de esta llamada, propuesto o registrado, cuando el deudor cambia de opinión."""
        return await self.logic.cancel_payment_plan_logic()

    @function_tool()
    async def schedule_callback(self, context: RunContext, fecha: str, motivo: str):
        """Programa una llamada para otro día, cuando el deudor la pide para decidir. No sirve para promesas de pago.

        Args:
            fecha: Fecha de la llamada, en formato YYYY-MM-DD.
            motivo: Por qué el deudor pide que lo llamen.
        """
        return await self.logic.schedule_callback_logic(fecha, motivo)

    @function_tool()
    async def escalate_to_human(self, context: RunContext, motivo: str):
        """Deriva la llamada a un asesor humano y la termina.

        Args:
            motivo: Por qué se deriva, en una frase.
        """
        result = await self.logic.escalate_to_human_logic(motivo)
        if result.get("duplicate"):
            return None
        unverified = not self.call_session.identity_verified
        self._hang_up(UNVERIFIED_FAREWELL if unverified else ESCALATION_FAREWELL)
        return None

    @function_tool()
    async def end_call(self, context: RunContext):
        """Se despide y termina la llamada. Úsala cuando el deudor no necesita nada más o se despide."""
        if self.call_session.call_ended or self.call_session.escalated:
            return None
        self.call_session.call_ended = True
        logger.info("Llamada terminada por el agente")
        self._hang_up(CLOSING_FAREWELL)
        return None

    def _hang_up(self, farewell_text: str) -> None:
        """Dice la despedida fija y cierra la sesión. Sin resultado de la herramienta, el LLM no responde."""
        farewell = self.session.say(farewell_text, allow_interruptions=False)
        farewell.add_done_callback(lambda _: self.session.shutdown())
