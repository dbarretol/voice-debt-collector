from livekit.agents import Agent, RunContext, function_tool
from src.prompt import build_system_prompt
from src.session import CallSession
from src.tools_logic import CobranzaToolsLogic

class CobranzaAgent(Agent):
    def __init__(self, session: CallSession, config: dict):
        # Instructions directas para compatibilidad con el framework
        super().__init__(instructions=build_system_prompt(session))
        self.call_session = session
        self.config = config
        self.logic = CobranzaToolsLogic(session, config)

    async def on_enter(self) -> None:
        """Saludo inicial cuando el agente entra a la sesión."""
        nombre = self.call_session.deudor_data.get("nombre", "") if self.call_session.deudor_data else ""
        
        if nombre:
            greeting = (
                f"Buenos días Sr. {nombre}, le saludamos desde el banco AnonyBank con respecto a la gestión "
                "de una deuda que mantiene con nuestra entidad. Para continuar, por favor indíqueme los últimos "
                "4 dígitos de su DNI para verificar su identidad."
            )
        else:
            greeting = (
                "Buenos días, le saludamos desde el banco AnonyBank con respecto a la gestión de una deuda "
                "que mantiene con nuestra entidad. Para continuar, por favor indíqueme los últimos 4 dígitos "
                "de su DNI para verificar su identidad."
            )
        
        # allow_interruptions=False asegura que el saludo se escuche completo
        await self.session.say(greeting, allow_interruptions=False)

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
