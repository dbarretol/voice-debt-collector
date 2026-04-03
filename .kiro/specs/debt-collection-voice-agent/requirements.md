# Documento de Requisitos

## Introducción

Este documento describe los requisitos del **Agente de Voz Conversacional para Gestión de Cobranzas**, un sistema que atiende llamadas telefónicas en español, verifica la identidad del deudor, consulta información de deuda en una base de datos local, y facilita acuerdos de pago. El agente opera sobre LiveKit Cloud usando servicios de IA de Google Cloud, con una arquitectura modular que permite incorporar otros providers en el futuro.

## Glosario

- **Agent**: El agente de voz conversacional que gestiona la llamada de cobranza.
- **Deudor**: La persona que recibe la llamada y tiene una deuda registrada en el sistema.
- **CallSession**: Objeto que representa una sesión de llamada activa, incluyendo el contexto del deudor cargado desde SQLite.
- **STT**: Speech-to-Text — servicio que convierte audio del deudor en texto.
- **TTS**: Text-to-Speech — servicio que convierte respuestas del agente en audio.
- **LLM**: Large Language Model — modelo de lenguaje que genera las respuestas del agente.
- **VAD**: Voice Activity Detection — componente que detecta cuándo el deudor está hablando.
- **Provider**: Proveedor de servicios de IA (STT, TTS, LLM). Actualmente Google Cloud; la arquitectura permite agregar otros.
- **ProviderFactory**: Componente que selecciona e instancia el provider correcto según configuración.
- **Tool**: Función asíncrona que el LLM puede invocar para ejecutar acciones concretas (consultar deuda, registrar acuerdo, etc.).
- **Acuerdo**: Registro de un plan de pago acordado verbalmente con el deudor y confirmado en la base de datos.
- **Callback**: Registro de una solicitud del deudor para ser contactado en una fecha futura.
- **Escalado**: Transferencia de la llamada a un agente humano ante situaciones que el agente no debe manejar.
- **DNI**: Documento Nacional de Identidad. Se usan los últimos 4 dígitos para verificar identidad.
- **Plan de pago**: Modalidad de pago acordada. Valores posibles: `pago_total`, `3_cuotas`, `6_cuotas`, `promesa_pago`.
- **Trigger de escalado**: Palabra o frase dicha por el deudor que obliga al agente a escalar inmediatamente a un humano.
- **Worker**: Proceso Python que conecta con LiveKit Cloud y despacha sesiones de llamada.

---

## Requisitos

### Requisito 1: Inicialización del Worker y Conexión con LiveKit

**User Story:** Como operador del sistema, quiero que el agente se inicie con un solo comando local, para que no sea necesario configurar infraestructura adicional.

#### Criterios de Aceptación

1. THE Worker SHALL conectarse a LiveKit Cloud usando las credenciales definidas en el archivo `.env` al iniciar.
2. THE Worker SHALL cargar toda la configuración de servicios desde `config.yaml` y variables de entorno, sin valores hardcodeados en el código.
3. WHEN el Worker inicia, THE Worker SHALL registrar en consola la URL de LiveKit y el nombre del agente configurado.
4. IF una variable de entorno requerida no está definida, THEN THE Worker SHALL registrar un mensaje de error descriptivo y detener la inicialización.
5. THE Worker SHALL ejecutarse con el comando `uv run python .\main.py dev` en PowerShell sin pasos adicionales.

---

### Requisito 2: Arquitectura Modular de Providers

**User Story:** Como desarrollador, quiero que los servicios de STT, TTS y LLM estén desacoplados del resto de la lógica, para que sea posible agregar nuevos providers sin reescribir la lógica del agente.

#### Criterios de Aceptación

1. THE ProviderFactory SHALL instanciar el provider de STT, TTS y LLM según el valor del parámetro `provider` en `config.yaml`.
2. THE Agent SHALL interactuar con STT, TTS y LLM únicamente a través de las interfaces definidas en `providers/base.py`, sin referencias directas a implementaciones concretas.
3. WHERE el provider configurado es `google`, THE ProviderFactory SHALL retornar instancias de los servicios definidos en `providers/google.py`.
4. IF el valor de `provider` en `config.yaml` no corresponde a un provider registrado, THEN THE ProviderFactory SHALL lanzar un error descriptivo al iniciar.
5. THE VAD SHALL estar desacoplado del provider de IA y configurarse de forma independiente en `config.yaml`.

---

### Requisito 3: Integración con Google Cloud (STT, TTS, LLM)

**User Story:** Como operador, quiero que el agente use Google Cloud Speech-to-Text, Text-to-Speech y Vertex AI, para que el procesamiento de voz e IA sea gestionado por Google Cloud.

#### Criterios de Aceptación

1. THE STT SHALL transcribir el audio del deudor en tiempo real usando Google Cloud Speech-to-Text Streaming en español (`es-ES` o `es-419`).
2. THE TTS SHALL sintetizar las respuestas del agente en audio usando Google Cloud Text-to-Speech en español.
3. THE LLM SHALL generar respuestas del agente usando un modelo de Google vía Vertex AI, con el ID de modelo leído desde `config.yaml`.
4. THE Agent SHALL autenticarse con Google Cloud usando las credenciales definidas en la variable de entorno `GOOGLE_APPLICATION_CREDENTIALS`.
5. IF la autenticación con Google Cloud falla, THEN THE Agent SHALL registrar el error y terminar la sesión de forma controlada.

---

### Requisito 4: Gestión de Sesión de Llamada

**User Story:** Como agente de cobranzas, quiero que cada llamada tenga su propio contexto de deudor cargado desde la base de datos, para que el agente pueda personalizar la conversación.

#### Criterios de Aceptación

1. WHEN una llamada entrante es aceptada, THE CallSession SHALL cargar los datos del deudor desde SQLite usando el identificador de la sala de LiveKit.
2. THE CallSession SHALL mantener el estado de verificación de identidad durante toda la duración de la llamada.
3. THE CallSession SHALL registrar el número de intentos de verificación de identidad fallidos durante la sesión.
4. WHEN la llamada finaliza, THE CallSession SHALL liberar todos los recursos asociados a la sesión.
5. IF no se encuentra un deudor asociado al identificador de la sala, THEN THE CallSession SHALL notificar al deudor que no se encontró información y terminar la llamada cortésmente.

---

### Requisito 5: Verificación de Identidad

**User Story:** Como sistema de cobranzas, quiero verificar la identidad del deudor antes de revelar información sensible, para proteger los datos personales y financieros.

#### Criterios de Aceptación

1. WHEN el deudor se conecta a la llamada, THE Agent SHALL solicitar los últimos 4 dígitos del DNI antes de revelar cualquier monto o información de deuda.
2. WHEN el deudor proporciona los últimos 4 dígitos del DNI, THE Agent SHALL comparar el valor recibido con el campo `dni` del registro del deudor en SQLite.
3. WHEN la verificación de identidad es exitosa, THE Agent SHALL confirmar la identidad verbalmente y proceder con la gestión de la deuda.
4. WHEN la verificación de identidad falla por primera vez, THE Agent SHALL informar al deudor que los datos no coinciden y solicitar el intento nuevamente.
5. WHEN la verificación de identidad falla por segunda vez consecutiva, THE Agent SHALL informar al deudor que no fue posible verificar la identidad, agradecer la llamada y terminar la sesión.
6. WHILE la identidad no ha sido verificada, THE Agent SHALL responder preguntas generales pero no revelar montos, planes de pago ni información financiera del deudor.

---

### Requisito 6: Consulta de Información de Deuda

**User Story:** Como agente de cobranzas, quiero consultar los datos actualizados del deudor en la base de datos, para ofrecer información precisa durante la llamada.

#### Criterios de Aceptación

1. WHEN el agente necesita información actualizada del deudor, THE Tool `get_debt_info` SHALL consultar la tabla `deudores` en SQLite usando el `deudor_id` de la sesión activa.
2. THE Tool `get_debt_info` SHALL retornar un `dict` con los campos: `nombre`, `monto_total`, `dias_mora`, `intentos_contacto`, `ultimo_pago`.
3. THE Tool `get_debt_info` SHALL abrir y cerrar la conexión a SQLite dentro de la misma invocación, sin mantener conexiones globales.
4. THE Tool `get_debt_info` SHALL usar parámetros posicionales `?` en todas las consultas SQL, sin interpolación de strings.
5. IF la consulta a SQLite falla, THEN THE Tool `get_debt_info` SHALL retornar un `dict` con una clave `error` que describa el problema.

---

### Requisito 7: Cálculo de Descuentos

**User Story:** Como agente de cobranzas, quiero que el sistema calcule los descuentos aplicables de forma precisa, para evitar errores al ofrecer condiciones al deudor.

#### Criterios de Aceptación

1. THE Tool `calculate_discount` SHALL calcular el monto con descuento aplicando un porcentaje sobre los intereses del monto total.
2. THE Tool `calculate_discount` SHALL aceptar como parámetros el `monto_total` (float) y el `porcentaje_descuento` (float).
3. IF el `porcentaje_descuento` supera el 15%, THEN THE Tool `calculate_discount` SHALL retornar un `dict` con una clave `error` indicando que el descuento máximo permitido es 15%.
4. THE Tool `calculate_discount` SHALL retornar un `dict` con los campos `monto_original`, `descuento_aplicado` y `monto_final`.
5. THE Agent SHALL invocar `calculate_discount` antes de comunicar verbalmente cualquier monto con descuento al deudor.

---

### Requisito 8: Registro de Acuerdo de Pago

**User Story:** Como agente de cobranzas, quiero registrar los acuerdos de pago confirmados por el deudor, para que queden documentados en la base de datos.

#### Criterios de Aceptación

1. WHEN el deudor confirma verbalmente un plan de pago, THE Agent SHALL invocar la Tool `register_payment_plan` para registrar el acuerdo.
2. THE Tool `register_payment_plan` SHALL aceptar los parámetros: `deudor_id` (str), `tipo_plan` (str), `monto_cuota` (float), `num_cuotas` (int), `fecha_primer_pago` (str).
3. THE Tool `register_payment_plan` SHALL validar que `tipo_plan` sea uno de los valores: `pago_total`, `3_cuotas`, `6_cuotas`, `promesa_pago`.
4. WHERE el plan es `promesa_pago`, THE Tool `register_payment_plan` SHALL validar que `fecha_primer_pago` no supere 15 días calendario desde la fecha actual.
5. IF `tipo_plan` no es un valor válido, THEN THE Tool `register_payment_plan` SHALL retornar un `dict` con una clave `error` describiendo los valores permitidos.
6. IF la fecha de `promesa_pago` supera los 15 días calendario, THEN THE Tool `register_payment_plan` SHALL retornar un `dict` con una clave `error` indicando el plazo máximo permitido.
7. WHEN el registro es exitoso, THE Tool `register_payment_plan` SHALL retornar un `dict` con el `acuerdo_id` generado y los datos del acuerdo registrado.
8. THE Agent SHALL confirmar verbalmente el acuerdo con el deudor antes de invocar `register_payment_plan`.

---

### Requisito 9: Agendamiento de Devolución de Llamada

**User Story:** Como deudor, quiero solicitar que me contacten en una fecha posterior, para poder gestionar mi deuda cuando tenga disponibilidad.

#### Criterios de Aceptación

1. WHEN el deudor solicita ser contactado en una fecha posterior, THE Agent SHALL invocar la Tool `schedule_callback` para registrar la solicitud.
2. THE Tool `schedule_callback` SHALL aceptar los parámetros: `deudor_id` (str), `fecha` (str en formato ISO 8601), `motivo` (str).
3. THE Tool `schedule_callback` SHALL insertar el registro en la tabla `callbacks` de SQLite con el campo `created_at` en formato ISO 8601.
4. WHEN el registro es exitoso, THE Tool `schedule_callback` SHALL retornar un `dict` con el `callback_id` generado y la fecha confirmada.
5. IF la inserción en SQLite falla, THEN THE Tool `schedule_callback` SHALL retornar un `dict` con una clave `error` describiendo el problema.

---

### Requisito 10: Escalado a Agente Humano

**User Story:** Como sistema de cobranzas, quiero que el agente transfiera la llamada a un humano ante situaciones legales o sensibles, para proteger al deudor y a la empresa.

#### Criterios de Aceptación

1. WHEN el deudor menciona "abogado", "representante legal", "demanda", "acción judicial", "denuncia", "regulador" o cualquier amenaza, THE Agent SHALL invocar `escalate_to_human` de forma inmediata, sin continuar la conversación.
2. THE Tool `escalate_to_human` SHALL aceptar los parámetros: `deudor_id` (str), `motivo` (str).
3. THE Tool `escalate_to_human` SHALL retornar un `dict` con el campo `escalado: true` y el `motivo` registrado.
4. WHEN `escalate_to_human` es invocada, THE Agent SHALL informar verbalmente al deudor que será transferido a un especialista antes de finalizar la sesión.
5. THE Agent SHALL invocar `escalate_to_human` sin solicitar confirmación al deudor cuando se detecta un trigger de escalado.

---

### Requisito 11: Tono y Comportamiento Conversacional

**User Story:** Como deudor, quiero que el agente me trate con respeto y empatía, para que la experiencia de la llamada sea profesional y no intimidante.

#### Criterios de Aceptación

1. THE Agent SHALL responder en español en todas las interacciones durante la llamada.
2. THE Agent SHALL usar un tono empático y profesional en todas las respuestas generadas por el LLM.
3. WHEN el deudor eleva el tono o expresa frustración, THE Agent SHALL mantener un tono calmado y no responder con agresividad.
4. THE Agent SHALL confirmar verbalmente cualquier acuerdo antes de registrarlo con una Tool.
5. THE Agent SHALL esperar 1 segundo antes de emitir el primer mensaje de bienvenida al inicio de la llamada.
6. THE Agent SHALL nunca revelar información de otros deudores durante la sesión.

---

### Requisito 12: Base de Datos SQLite

**User Story:** Como desarrollador, quiero que todos los datos del sistema se almacenen en SQLite local, para que el sistema funcione sin dependencias de bases de datos externas.

#### Criterios de Aceptación

1. THE System SHALL usar exclusivamente SQLite como base de datos, con el archivo ubicado en `data/deudores.db`.
2. THE System SHALL inicializar el schema de la base de datos ejecutando `data/seed.sql` antes de la primera ejecución del agente.
3. THE System SHALL incluir en `data/seed.sql` el schema de las tablas `deudores`, `acuerdos` y `callbacks`, junto con 5 registros de deudores de prueba.
4. THE System SHALL usar parámetros posicionales `?` en todas las consultas SQL para prevenir inyección de SQL.
5. THE System SHALL abrir y cerrar la conexión a SQLite dentro de cada función que acceda a la base de datos, sin mantener conexiones globales.

---

### Requisito 13: Configuración y Credenciales

**User Story:** Como operador, quiero que todas las credenciales y configuraciones estén externalizadas, para que el sistema sea seguro y fácil de configurar en distintos entornos.

#### Criterios de Aceptación

1. THE System SHALL leer todas las credenciales de servicios externos desde variables de entorno definidas en el archivo `.env`.
2. THE System SHALL incluir un archivo `.env.example` con todas las variables requeridas documentadas, sin valores reales.
3. THE System SHALL leer la configuración de providers, modelos y parámetros del agente desde `config.yaml`.
4. THE System SHALL llamar a `load_dotenv()` al inicio de `main.py` antes de acceder a cualquier variable de entorno.
5. THE System SHALL usar `os.getenv("NOMBRE", "valor_default")` para acceder a variables de entorno, con valores por defecto no sensibles donde corresponda.
6. THE System SHALL excluir el archivo `.env` del control de versiones mediante `.gitignore`.

---

### Requisito 14: Instalación y Ejecución en Windows con PowerShell

**User Story:** Como desarrollador en Windows, quiero poder instalar y ejecutar el proyecto usando PowerShell y `uv`, para que el flujo de trabajo sea consistente con el entorno de desarrollo.

#### Criterios de Aceptación

1. THE System SHALL gestionar todas las dependencias Python usando `uv add`, sin requerir `pip install` como flujo principal.
2. THE System SHALL ejecutarse con el comando `uv run python .\main.py dev` en PowerShell.
3. THE System SHALL incluir instrucciones de instalación escritas exclusivamente para PowerShell, sin comandos bash, `rm` ni sintaxis Linux/macOS.
4. THE System SHALL incluir instrucciones en PowerShell para inicializar la base de datos SQLite desde `data/seed.sql`.
5. THE System SHALL funcionar en Python 3.11 o superior.
