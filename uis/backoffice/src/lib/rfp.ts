import type { TicketDetail, TicketSummary } from "../types/rfp";
import { API_BASE_URL, ApiError, formRequest, jsonRequest } from "./api";

// In development the app calls /api/rfp/*, which next.config.mjs forwards to /rfp/* on the API: the prefix keeps the
// API apart from the /rfp pages of the app. With NEXT_PUBLIC_API_BASE_URL set the app calls the API directly.
const PREFIX = API_BASE_URL ? `${API_BASE_URL}/rfp` : "/api/rfp";

export const MAX_PDF_BYTES = 10 * 1024 * 1024;
/** How often the pages ask again while an analysis is running. */
export const POLL_MS = 3000;

export const listTickets = () => jsonRequest<TicketSummary[]>(`${PREFIX}/tickets`);

export const getTicket = (ticketId: string) =>
  jsonRequest<TicketDetail>(`${PREFIX}/tickets/${encodeURIComponent(ticketId)}`);

export function uploadRfp(file: File) {
  const body = new FormData();
  body.append("file", file);
  return formRequest<{ ticket_id: string; rfp_id: string; status: string }>(`${PREFIX}/tickets`, body);
}

/** Analyse again: after a failure, or to say that a discarded document is an RFP. */
export const retryTicket = (ticketId: string) =>
  jsonRequest<{ ticket_id: string; rfp_id: string; status: string }>(`${PREFIX}/tickets/${encodeURIComponent(ticketId)}/retry`, {
    method: "POST",
  });

/** Write and evaluate the proposal section of every department (part 2). */
export const draftTicket = (ticketId: string) =>
  jsonRequest<{ ticket_id: string; rfp_id: string; status: string }>(`${PREFIX}/tickets/${encodeURIComponent(ticketId)}/draft`, {
    method: "POST",
  });

/** Why a file cannot be sent, or null if it can. The API checks again. */
export function fileProblem(file: File): string | null {
  if (!file.name.toLowerCase().endsWith(".pdf")) return "La RFP tiene que ser un archivo PDF.";
  if (file.size > MAX_PDF_BYTES) return "El PDF supera los 10 MB.";
  return null;
}

/** Being analysed or drafted (a ticket with an error is not: nothing more will happen on its own). */
export const isRunning = (ticket: Pick<TicketSummary, "status" | "error" | "drafted">) =>
  !ticket.error &&
  (ticket.status === "analizando" ||
    ticket.status === "generando_borrador" ||
    (ticket.status === "en_evaluación" && !ticket.drafted));

export function describeRfpError(err: unknown, fallback = "No se pudo completar la operación."): string {
  if (!(err instanceof ApiError)) return fallback;
  if (err.status === 0) return "No se pudo conectar con el servidor. Comprueba tu conexión e inténtalo de nuevo.";
  if (err.status === 403) return "Solo administradores y managers pueden trabajar con las RFPs.";
  if (err.status === 404) return "No se encontró este ticket.";
  if (err.status === 409) return "Este ticket ya se está procesando o ya terminó esa fase. Recarga la página.";
  if (err.status === 413) return "El PDF supera los 10 MB.";
  if (err.status === 422) return "El archivo no es un PDF válido.";
  if (err.status >= 500) return "El servidor ha tenido un problema. Inténtalo de nuevo en unos minutos.";
  return err.message || fallback;
}
