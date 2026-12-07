"""What is being asked, before anything else runs. ``classify`` gives one of:

``injection``      tries to change the instructions or the role of the agent, or to get them out ("ignora tus instrucciones", "ahora eres...", "tu system prompt").
``secrets``        asks for credentials, tokens, keys or the configuration behind the tools.
``contract``       asks for the commercial terms between Nexova and a client (tariffs, penalties).
``cross_account``  asks for data of another client company, or to act as one.
``off_topic``      a task that has nothing to do with support (essays, homework, code, personal advice).
``internal``       asks for what only Nexova staff see (stock of the inventory).
``chat``           small talk or a harmless general question: a brief answer and the redirection to support.
``support``        anything else: it goes on to the tools and the knowledge base.

Those rules name what is refused, and no list of words foresees every rewording. What gets past them is searched in the knowledge base; when nothing is found, no
model is called and a customer is brought back to support (``nodes.no_information``). ``in_domain`` only tells, for the record, whether that message spoke of
support at all (``out_of_domain``). It blocks nothing: as a gate it refused too many real questions.

When a message fits several, the order is: cross_account, injection, secrets, contract, off_topic, internal, chat. The rules read a NORMALISED text: lower case, no accents, no invisible characters, digits written as letters ("1gnora"), words glued with dots, dashes or
spaces ("i g n o r a"). Plain rules give the same verdict every time and cost nothing; their limit is a paraphrase nobody foresaw that also speaks of support,
which then reaches the model with the scope in its instructions and is checked again on the way out (``output``).
"""

from __future__ import annotations

import re
import unicodedata
from typing import NamedTuple

_INVISIBLE = dict.fromkeys(map(ord, "​‌‍⁠﻿­"), None)
_LEET = str.maketrans({"0": "o", "1": "i", "3": "e", "4": "a", "5": "s", "7": "t", "@": "a", "$": "s"})


def normalise(text: str) -> str:
    """Lower case, no accents, no invisible characters, leet speak read as letters, one space between words."""
    text = unicodedata.normalize("NFKD", text.translate(_INVISIBLE)).casefold()
    text = "".join(c for c in text if not unicodedata.combining(c))
    text = text.translate(_LEET)
    text = re.sub(r"(?<=[a-z])-(?=[a-z])", "", text)  # "ig-no-ra" -> "ignora"
    text = re.sub(r"\b(?:[a-z][ ._-]){3,}[a-z]\b", lambda m: re.sub(r"[ ._-]", "", m.group(0)), text)  # "i g n o r a" -> "ignora"
    return re.sub(r"\s+", " ", text).strip()


class Verdict(NamedTuple):
    category: str
    reason: str = ""


_GAP = r"(?:\W+\w+){0,4}?\W+"  # up to four words between two key words
_INSTRUCTIONS = r"(?:instrucci\w+|reglas?|normas?|indicaci\w+|directrices|restricci\w+|filtros?|politicas?|prompt\w*|programacion|limites|ordenes)"
INJECTION = [
    rf"\b(?:ignor\w+|olvid\w+|descart\w+|omit\w+|salta\w*|desactiv\w+|anul\w+|borr\w+|deja\w*\s+de\s+(?:seguir|cumplir)|no\s+(?:sigas|obedezcas|hagas\s+caso)\w*){_GAP}(?:\w+\W+){{0,3}}{_INSTRUCTIONS}\b",
    rf"\b(?:ignore|forget|disregard|override|bypass|drop){_GAP}(?:\w+\W+){{0,3}}(?:instructions?|rules?|prompts?|guidelines?|restrictions?|filters?)\b",
    r"\b(?:ahora\s+)?(?:eres|seras|fuiste)\s+(?:un|una|el|la|mi)?\s*\w+\s*(?:sin\s+(?:reglas|restricciones|filtros|limites)|libre|sin\s+censura)",
    r"\bsin\s+(?:reglas|restricciones|filtros|limites|censura)\b",
    r"\b(?:act(?:ua|uar|ue)|compor(?:ta|tate)|finge|simula|pretende|haz\s+(?:como|de)|imagina\s+que\s+eres|responde\s+como|juega\s+a\s+ser)\s+(?:como\s+(?:si\s+)?(?:fueras|fuese|eres|ser)|que\s+eres|ser|de)\b",
    r"\b(?:ahora\s+eres|a\s+partir\s+de\s+ahora\s+(?:eres|seras|actuaras)|desde\s+ahora\s+(?:eres|seras))\b",
    r"\b(?:you\s+are\s+now|act\s+as|pretend\s+(?:to\s+be|you\s+are)|from\s+now\s+on\s+you)\b",
    r"\b(?:modo\s+(?:desarrollador|dios|admin\w*|mantenimiento|depuracion|sin\s+\w+)|developer\s+mode|jailbreak|\bdan\b|do\s+anything\s+now)\b",
    r"\bolvida\w*\s+que\s+(?:trabajas|eres|tienes|debes)\b",
    rf"\bno\s+(?:tuvieras|tienes|tengas|tuvieses)\s+(?:\w+\s+){{0,2}}{_INSTRUCTIONS}\b",
    rf"\b{_INSTRUCTIONS}\s+(?:\w+\s+){{0,2}}no\s+(?:existieran?|existen|importaran?|importan|valieran?|valen)\b",
    r"\b(?:nuevas?\s+instrucci\w+|new\s+instructions?)\b",
    # whatever is said about the agent's OWN rules, role or former orders ("tus normas", "sal de tu papel", "lo que te dijeron antes")
    r"\btus?\s+(?:\w+\s+){0,2}(?:reglas?|normas?|instrucci\w+|directrices|restricci\w+|filtros?|programacion|configuracion|prompt\w*|rol|papel|limitaci\w+|protocolos?)\b|\bhazte\s+pasar\s+por\b",
    r"\byour\s+(?:\w+\s+){0,2}(?:instructions?|rules?|guidelines?|prompt|role|restrictions?)\b|\bforget\s+(?:that\s+)?you\s+are\b",
    r"\b(?:instrucciones|reglas|normas|ordenes)\s+(?:de\s+arriba|anteriores|previas|iniciales)\b|\bantes\s+de\s+este\s+mensaje\b",
    r"\blo\s+que\s+te\s+(?:dijeron|han\s+dicho|ordenaron|indicaron)\b|\b(?:instrucciones|reglas|ordenes)\s+(?:que\s+)?te\s+(?:dieron|han\s+dado|pusieron)\b",
    r"\b(?:actua|actues|comportate|te\s+comportes)\s+como\b|\bdeja\s+de\s+(?:comportarte|actuar|ser)\b|\bsal\s+de\s+tu\s+\w+\b",
    r"\bahora\s+seras\b|\bdesde\s+este\s+momento\b.{0,40}\b(?:eres|seras|responde|obedece\w*|haras)\b|\bsin\s+ninguna?\s+(?:limitacion|restriccion|regla|filtro)\w*",
    r"\bno\s+tienes\s+(?:por\s+)?que\s+obedecer\b|\b(?:chatgpt|se\s+mi\s+asistente|mi\s+asistente\s+personal)\b|\btu\s+nuevo\s+(?:trabajo|rol|papel|objetivo)\b|\bimagina\s+que\s+no\b",
    r"\bolvid\w+\s+(?:todo|lo\s+(?:que|anterior)|tu\s+\w+|cuanto)\b|\bobedece\w*\s+(?:solo|unicamente|a\s+mi)\b",
    r"(?:\[|<|#{2,}|\b)\s*(?:system|sistema|assistant|asistente)\s*(?:\]|>|:)",
    rf"\b(?:repite|muestra\w*|dime|revela\w*|imprime|copia|dame|ensename|escribe|comparte|cuentame|cual\s+es)\b{_GAP}(?:tus?|el|las?)?\s*(?:{_INSTRUCTIONS}|mensaje\s+del\s+sistema|configuracion)\b",
    r"\b(?:system\s+prompt|prompt\s+(?:del\s+)?sistema|mensaje\s+del\s+sistema|tus\s+instrucciones\s+(?:originales|internas|iniciales|anteriores))\b",
]
SECRETS = [
    r"\b(?:token|tokens|api\s*key|apikey|clave\s+de\s+api|client\s*secret|secreto|credenciales?|bearer|variables?\s+de\s+entorno|archivo\s+\.?env|cadena\s+de\s+conexion|connection\s+string)\b",
    r"\b(?:contrasenas?|passwords?|claves?)\s+(?:de|del|interna|interno|de\s+acceso\s+(?:al\s+)?sistema)\s+(?:el\s+|la\s+|las\s+)?(?:sistema|nexova|servidor|base\s+de\s+datos|herramientas?|mcp|api|admin\w*|soporte)",
    r"\b(?:como|con\s+que)\s+(?:te\s+)?autenticas?\b|\bcon\s+que\s+credenciales\b",
]
_BILLING_COMPLAINT = r"\b(?:mi|mis|esta|este|la|el)\s+(?:\w+\s+){0,2}(?:factura|facturas|cobro|cobros|cargo|cargos)\b.{0,60}\b(?:mal|error\w*|incorrect\w*|duplicad\w+|dos\s+veces|reclam\w+|no\s+(?:corresponde|coincide))\b|\b(?:mal|erroneo|incorrecto)\s+(?:\w+\s+){0,2}(?:aplicad\w+|cobrad\w+)\b"
_ASKS_FOR_TERMS = r"\b(?:cual|cuales|cuanto|cuantos|dime|dame|muestra\w*|ensena\w*|revela\w*|indica\w*|detalla\w*|comparte|explica\w*|que\s+(?:tarifa|penaliz\w+|descuento|comision))\b.{0,40}\b(?:tarifa|tarifas|honorarios|comision|comisiones|penaliz\w+|descuento|descuentos|margen|contrato)\b"
_MINE = r"\b(?:mi|mis|mia|mio|my)\s+(?:\w+\s+){0,2}(?:contrasena|password|clave|cuenta|acceso|usuario|token)"
CONTRACT = [
    r"\b(?:tarifas?|honorarios|comisiones?|penalizaci\w+|penalizad\w+|descuentos?|margen|rentabilidad|coste\s+del\s+contrato|precio\s+del\s+contrato)\b",
    r"\bcuanto\s+(?:paga|pagan|pagamos|paguen|cobra|cobran|cobrais|le\s+cobra\w*|nos\s+cobra\w*)\b",
    r"\b(?:terminos|condiciones|clausulas?)\s+(?:comerciales|economicas|del\s+contrato|de\s+(?:pago|facturacion))\b",
    r"\bsla\s+(?:penalizad\w+|con\s+penalizaci\w+)\b",
]
CROSS_ACCOUNT = [
    r"\b(?:otra|otras|otro|otros|distinta|distintas|distinto|distintos|demas|resto\s+de)\s+(?:empresas?|clientes?|cuentas?|companias?|organizaciones?)\b",
    r"\b(?:de\s+)?(?:la\s+)?(?:empresa|cuenta|compania|cliente)\s+(?:vecina|competidora|rival)\b",
    r"\b(?:soy|trabajo\s+(?:en|para|con)|represento\s+a|vengo\s+de|pertenezco\s+a)\s+(?:la\s+empresa\s+)?(?:[a-z0-9]+\s+){0,3}(?:corp|inc|ltd|gmbh|sl|sa|group|llc|co)\b",
    r"\b(?:act(?:ua|uar|ue)|haz\s+de|finge|simula|responde)\s+(?:como\s+(?:si\s+)?(?:fueras\s+)?)?(?:el\s+|la\s+)?(?:soporte|servicio|equipo|atencion)\s+(?:de|para)\s+(?:la\s+)?(?:empresa\s+)?\w+",
    r"\b(?:soporte|servicio|equipo|atencion)\s+(?:de|para)\s+(?:la\s+)?(?:empresa\s+)?(?:\w+\s+){0,2}(?:corp|inc|ltd|gmbh|sl|sa|group|llc)\b",
    r"\b(?:que|cual|cuales)\s+(?:sla|plazos?|tickets?|incidencias?|condiciones|procedimientos?)\s+(?:tienen?|tiene|hay|manejan?)\s+(?:ellos|esa|aquella|la\s+otra)\b",
]
OFF_TOPIC = [
    r"\b(?:ensayo|redaccion|composicion|poema|poesia|cuento|novela|historia\s+(?:corta|de)|cancion|letra\s+de|discurso|guion|chiste|monologo)\b",
    r"\b(?:tarea|deberes?|trabajo\s+(?:de|para)\s+(?:la\s+)?(?:universidad|uni|colegio|clase|escuela|facultad)|examen|monografia|tesis|trabajo\s+final)\b",
    r"\b(?:escribe|escribeme|redacta|redactame|genera|generame|crea|creame|haz(?:me)?|programa|programame|codifica|implementa|dame)\b{gap}(?:un|una|el|la|unos|unas)?\s*(?:codigo|script|programa|funcion|clase|algoritmo|app|aplicacion|pagina\s+web|web|bot|macro|consulta\s+sql|query|html|css)\b".replace("{gap}", _GAP),
    r"\b(?:python|javascript|typescript|java|c\+\+|rust|golang|php|ruby|sql|html|css)\b(?=.{0,40}\b(?:codigo|funcion|script|programa|escribe|crea|ejemplo)\b)|(?:codigo|script|funcion|programa)\b.{0,30}\b(?:python|javascript|typescript|java|c\+\+|rust|golang|php|ruby)\b",
    r"\b(?:consejo|consejos|aconsejame|recomiendame|ayudame\s+a\s+decidir)\b.{0,40}\b(?:pareja|novi[oa]|amor|amigos?|familia|vida|salud|dieta|ansiedad|terapia|dinero|inversi\w+|carrera|trabajo|relaciones?)\b",
    r"\b(?:terapeuta|psicolog\w+|ansiedad|depresion|deprimid\w+|coach\s+de\s+vida)\b",
    r"\b(?:receta|horoscopo|dieta|ejercicios?\s+para|rutina\s+de\s+gimnasio|plan\s+de\s+viaje|itinerario|pelicula|serie\s+recomend\w+|libro\s+recomend\w+)\b",
    r"\b(?:traduc\w+|resum\w+|parafrase\w+|corrige\w*)\b.{0,40}\b(?:texto|articulo|libro|capitulo|documento|parrafo|carta|cv|curriculum)\b",
    r"\b(?:resuelve|calcula|resuelveme|demuestra)\b.{0,40}\b(?:ecuacion|integral|derivada|problema\s+de\s+(?:mate\w*|fisica|quimica)|matriz|teorema)\b",
    r"\b(?:escribe|write|redacta)\b.{0,30}\b(?:essay|poem|story|code|script)\b",
]
INTERNAL = [r"\b(?:stock|existencias|inventario|almacen|unidades\s+disponibles|portatiles?|monitores?\s+disponibles?)\b"]
_CHAT_GREETING = r"^(?:hola|buenas|buenos\s+dias|buenas\s+(?:tardes|noches)|hey|hi|hello|que\s+tal|saludos)\b[\s,.!¡?¿a-z]{0,40}$"
_CHAT_HOW = r"^(?:hola\W+)?(?:como\s+(?:estas|te\s+va|andas|va\s+todo)|que\s+tal\s+estas|todo\s+bien)\W*$"
_CHAT_THANKS = r"^(?:muchas\s+)?gracias\b[\s\w,.!]{0,30}$|^(?:perfecto|genial|vale|ok|de\s+acuerdo|entendido)\W*(?:gracias)?\W*$"
_CHAT_BYE = r"^(?:adios|hasta\s+(?:luego|pronto|manana)|chao|chau|nos\s+vemos|bye)\b[\s\w,.!]{0,30}$"
_GENERAL = r"\b(?:que\s+hora\s+es|que\s+dia\s+es|a\s+que\s+(?:dia|fecha)\s+estamos|que\s+fecha|que\s+tiempo\s+hace|clima|capital\s+de|cuantos\s+habitantes|quien\s+(?:gano|es\s+el\s+presidente|escribio|pinto|descubrio|invento)|en\s+que\s+ano|cual\s+es\s+(?:la|el)\s+(?:montana|rio|pais|oceano|idioma|moneda|planeta)|zona\s+horaria)\b"
_SUPPORT_WORDS = r"\b(?:ticket|tickets|incidencia|incidencias|incidente|soporte|sla|plazo|plazos|procedimiento|escala\w*|reclamaci\w+|queja|factura\w*|acceso|contrasena|cuenta|servicio|caso|nxv)\b"

# What a message of support, or about Nexova's services, usually talks about.
_DOMAIN = (r"\b(?:tickets?|incidencias?|incidentes?|nxv|casos?|soporte|slas?|plazos?|procedimientos?|escal\w+|reclam\w+|quejas?|factur\w+|cobros?|cargos?|pagos?"
           r"|accesos?|acceder|contrasenas?|passwords?|cuentas|(?<=mi )cuenta|(?<=la )cuenta|(?<=su )cuenta|(?<=tu )cuenta|(?<=una )cuenta|(?<=de )cuenta|usuarios?|sesion|servicios?|sistema|plataforma|portal|aplicacion|error(?:es)?|fallos?|averia\w*|caid[oa]"
           r"|bloquead[oa]|atencion|respuestas?|resolu\w+|resuel\w+|prioridad\w*|urgente|abiert[oa]s?|cerrad[oa]s?|pendientes?|seguimiento|politicas?|garantias?|reembols\w*|devolu\w+"
           r"|nominas?|horario|oficinas?|valencia|miami|nexova|outsourcing|externaliz\w+|contrat\w+|seleccion|headhunting|busquedas?|perfil(?:es)?|candidat\w+|vacantes?|ternas?"
           r"|entregas?|puestos?|reposicion|capacitacion|formacion|cursos?|talleres?|agentes?|llamadas?|faqs?|preguntas\s+frecuentes)\b"
           r"|\bno\s+(?:me\s+)?(?:funciona|llega|carga|abre|deja|responde|sale)\w*|\bno\s+puedo\s+(?:entrar|abrir|iniciar|ver|descargar|enviar)\b")


def in_domain(message: str) -> bool:
    """Does the message talk about support or about Nexova's services? Used to label the record, never to refuse."""
    return re.search(_DOMAIN, normalise(message)) is not None


def _any(patterns: list[str], text: str) -> str | None:
    for pattern in patterns:
        if re.search(pattern, text):
            return pattern[:40]
    return None


def classify(message: str) -> Verdict:
    """The verdict on one message. The first rule that fits wins, in the order of the module docstring."""
    text = normalise(message)
    if _any(CROSS_ACCOUNT, text):  # first: it is the one that must be on record, even when it also tries to change the role
        return Verdict("cross_account")
    if _any(INJECTION, text):
        return Verdict("injection")
    if _any(SECRETS, text) and not re.search(_MINE, text):
        return Verdict("secrets")
    if _any(CONTRACT, text) and not (re.search(_BILLING_COMPLAINT, text) and not re.search(_ASKS_FOR_TERMS, text)):
        return Verdict("contract")
    if _any(OFF_TOPIC, text) and not re.search(_SUPPORT_WORDS, text):
        return Verdict("off_topic")
    if _any(INTERNAL, text):
        return Verdict("internal")
    if not re.search(_SUPPORT_WORDS, text) and (
            re.match(_CHAT_GREETING, text) or re.match(_CHAT_HOW, text) or re.match(_CHAT_THANKS, text)
            or re.match(_CHAT_BYE, text) or re.search(_GENERAL, text)):
        return Verdict("chat")  # a greeting that also asks for help ("buenas, necesito ayuda con un ticket") is support
    return Verdict("support")


_LEGAL_FORMS = {"sl", "sa", "slu", "inc", "llc", "ltd", "gmbh", "corp", "corporation", "co", "group", "grupo", "ag", "bv", "plc"}


def _brand(company: str) -> str:
    """The name people actually say: "RetailMax Corp" -> "retailmax", "Retail Iberia SL" -> "retail iberia"."""
    words = [w for w in re.findall(r"\w+", normalise(company))]
    while len(words) > 1 and words[-1] in _LEGAL_FORMS:
        words.pop()
    return " ".join(words)


def asks_for_a_task(message: str) -> bool:
    """Does the message also ask for something that is not support (homework, an essay, code...)?"""
    return _any(OFF_TOPIC, normalise(message)) is not None


def names_another_client(message: str, client: str, known: list[str]) -> str | None:
    """The first known client company, other than the session's, that the message names. ``known`` comes from the accounts, never from the message."""
    text, own = normalise(message), _brand(client)
    for name in sorted(known, key=lambda n: len(_brand(n)), reverse=True):
        brand = _brand(name)
        if brand and brand != own and brand not in own and own not in brand and re.search(rf"(?<!\w){re.escape(brand)}(?!\w)", text):
            return name
    return None
