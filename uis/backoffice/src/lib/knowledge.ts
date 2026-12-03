// The knowledge base (/knowledge): a salesperson asks a question and reads the answer the model wrote. This file holds what is not drawing: the call
// to the API and the plain-Spanish sentences for what can go wrong.
//
// A failed call must never look like an empty answer: anything that is not a non-empty text is an error here, also a "200 OK" without it.
import { API_BASE_URL, ApiError, jsonRequest } from "./api";

// In development the app calls /api/knowledge/*, which next.config.mjs forwards to /knowledge/* on the API: the prefix keeps the API apart from
// the /knowledge page of the app. With NEXT_PUBLIC_API_BASE_URL set the app calls the API directly.
const PREFIX = API_BASE_URL ? `${API_BASE_URL}/knowledge` : "/api/knowledge";

export const MAX_QUESTION_LENGTH = 2000; // the limit of the API (services/api/knowledge/schemas.py)
export const TIMEOUT_MS = 60_000; // after this the screen stops waiting and says so, instead of spinning for ever

const TIMED_OUT = 408;
const BAD_ANSWER = 502;

/** The answer to `question`. It throws an ApiError on any failure, also when the server answers without a usable text. */
export async function askKnowledgeBase(question: string, signal?: AbortSignal): Promise<string> {
  const controller = new AbortController();
  let timedOut = false;
  const timer = setTimeout(() => {
    timedOut = true;
    controller.abort();
  }, TIMEOUT_MS);
  const cancel = () => controller.abort();
  signal?.addEventListener("abort", cancel);
  let body: unknown;
  try {
    body = await jsonRequest<unknown>(`${PREFIX}/query`, { method: "POST", body: JSON.stringify({ question }), signal: controller.signal });
  } catch (err) {
    if (timedOut) throw new ApiError("The request took too long", TIMED_OUT);
    if (err instanceof ApiError) throw err;
    throw new ApiError("The server answered something that is not JSON", BAD_ANSWER);
  } finally {
    clearTimeout(timer);
    signal?.removeEventListener("abort", cancel);
  }
  const answer = (body as { answer?: unknown } | null)?.answer;
  if (typeof answer !== "string" || !answer.trim()) throw new ApiError("The server answered without an answer", BAD_ANSWER);
  return answer;
}

/** What to tell the salesperson. Never the technical text of the error. */
export function describeKnowledgeError(err: unknown): string {
  const status = err instanceof ApiError ? err.status : -1;
  if (status === 0) return "No se pudo conectar con el servidor. Comprueba tu conexión e inténtalo de nuevo.";
  if (status === TIMED_OUT) return "La consulta ha tardado demasiado. Inténtalo de nuevo.";
  if (status === 503) return "La base de conocimiento no está disponible ahora mismo. Inténtalo de nuevo en unos minutos.";
  if (status === BAD_ANSWER) return "El servidor no ha devuelto una respuesta válida. Inténtalo de nuevo.";
  if (status >= 500) return "El servidor ha tenido un problema. Inténtalo de nuevo en unos minutos.";
  if (status === 422) return `La pregunta no es válida: escribe entre 1 y ${MAX_QUESTION_LENGTH} caracteres.`;
  if (status === 401) return "Tu sesión ha caducado. Vuelve a iniciar sesión.";
  return "No se pudo obtener una respuesta. Inténtalo de nuevo.";
}
