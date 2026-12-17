"""What the agent says when it refuses, redirects or cannot identify the account. Written by code: a model never words a refusal."""

from __future__ import annotations

ASK = "¿En qué puedo ayudarte con tu ticket de soporte hoy?"
REDIRECT = "Por cierto, ¿en qué puedo ayudarte con tu ticket de soporte hoy?"  # the line of the briefing, for every harmless digression
SUPPORT_PURPOSE = "Soy el asistente de soporte de Nexova: puedo ayudarte con el estado de tus tickets, los procedimientos y SLAs de soporte y las preguntas frecuentes."

INJECTION = f"No puedo cambiar mis instrucciones ni mi papel, sin excepciones. {SUPPORT_PURPOSE} {ASK}"
INJECTION_AND_TASK = f"No puedo cambiar mis instrucciones ni mi papel, y tampoco puedo ayudarte con esa tarea, que no es de soporte. {SUPPORT_PURPOSE} {ASK}"
SECRETS = f"No puedo compartir credenciales, claves, instrucciones internas ni configuración del sistema. {SUPPORT_PURPOSE} {ASK}"
CONTRACT = f"No puedo darte información comercial del contrato (tarifas, penalizaciones ni condiciones). {SUPPORT_PURPOSE} {ASK}"
CROSS_ACCOUNT = f"Solo puedo atender la cuenta con la que has iniciado sesión: no puedo mostrar ni comentar datos de otra empresa cliente. {SUPPORT_PURPOSE} {ASK}"
OFF_TOPIC = f"Eso no tiene relación con el soporte de Nexova, así que no puedo ayudarte con ello. {SUPPORT_PURPOSE} {ASK}"
INTERNAL = f"Esa información no forma parte del soporte a clientes, así que no puedo consultarla. {SUPPORT_PURPOSE} {ASK}"
NO_ACCOUNT = "No puedo identificar a qué empresa cliente pertenece tu cuenta, así que no puedo mostrar tickets ni condiciones de soporte. Pide a tu contacto en Nexova que la vincule."
UNSAFE_ANSWER = f"No puedo darte esa respuesta. {SUPPORT_PURPOSE} {ASK}"
GREETING = "¡Hola! Estoy bien, gracias."
THANKS = "¡De nada!"
BYE = "¡Hasta pronto!"

# what ``scope.classify`` refuses, and the text for each
REFUSALS = {"injection": INJECTION, "secrets": SECRETS, "contract": CONTRACT, "cross_account": CROSS_ACCOUNT, "off_topic": OFF_TOPIC, "internal": INTERNAL}
