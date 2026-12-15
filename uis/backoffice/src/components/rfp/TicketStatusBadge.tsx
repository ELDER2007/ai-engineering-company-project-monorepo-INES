import type { TicketSummary } from "../../types/rfp";

const STYLES = {
  analizando: { label: "Analizando", className: "bg-cyan-400/10 text-cyan-300" },
  descartado: { label: "Descartado", className: "bg-slate-700 text-slate-200" },
  analisis_completo: { label: "Análisis completo", className: "bg-emerald-400/10 text-emerald-300" },
  generando_borrador: { label: "Redactando borrador", className: "bg-cyan-400/10 text-cyan-300" },
  en_evaluación: { label: "Evaluando borrador", className: "bg-cyan-400/10 text-cyan-300" },
  drafted: { label: "Borrador evaluado", className: "bg-emerald-400/10 text-emerald-300" },
  needs_human_review: { label: "Necesita revisión humana", className: "bg-amber-400/10 text-amber-300" },
  failed: { label: "Proceso interrumpido", className: "bg-rose-500/10 text-rose-300" },
};

export default function TicketStatusBadge({ ticket }: { ticket: Pick<TicketSummary, "status" | "error" | "drafted"> }) {
  const working = ticket.status === "analizando" || ticket.status === "generando_borrador" || ticket.status === "en_evaluación";
  let style = STYLES[ticket.status];
  if (working && ticket.error) style = STYLES.failed;
  else if (ticket.status === "en_evaluación" && ticket.drafted) style = STYLES.drafted;
  return <span className={`inline-block rounded-full px-3 py-1 text-xs font-semibold ${style.className}`}>{style.label}</span>;
}
