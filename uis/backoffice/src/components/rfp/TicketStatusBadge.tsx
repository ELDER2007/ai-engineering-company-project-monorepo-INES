import type { TicketSummary } from "../../types/rfp";

const STYLES = {
  analizando: { label: "Analizando", className: "bg-cyan-400/10 text-cyan-300" },
  descartado: { label: "Descartado", className: "bg-slate-700 text-slate-200" },
  analisis_completo: { label: "Análisis completo", className: "bg-emerald-400/10 text-emerald-300" },
  failed: { label: "Análisis interrumpido", className: "bg-rose-500/10 text-rose-300" },
};

export default function TicketStatusBadge({ ticket }: { ticket: Pick<TicketSummary, "status" | "error"> }) {
  const style = ticket.status === "analizando" && ticket.error ? STYLES.failed : STYLES[ticket.status];
  return <span className={`inline-block rounded-full px-3 py-1 text-xs font-semibold ${style.className}`}>{style.label}</span>;
}
