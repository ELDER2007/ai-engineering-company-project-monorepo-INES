"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import TicketStatusBadge from "../components/rfp/TicketStatusBadge";
import { ErrorBanner } from "../components/ui/Field";
import LoadingState from "../components/ui/LoadingState";
import { POLL_MS, describeRfpError, getTicket, isRunning, retryTicket } from "../lib/rfp";
import { useAsyncResource } from "../lib/useAsyncResource";
import type { DepartmentSection, RfpMetadata, SalesRequest, TicketDetail } from "../types/rfp";

const describe = (err: unknown) => describeRfpError(err, "No se pudo cargar el ticket.");

export default function RfpTicketDetailPage() {
  const { ticketId } = useParams<{ ticketId: string }>();
  const load = useCallback((): Promise<TicketDetail | null> => getTicket(ticketId), [ticketId]);
  const { data: ticket, loading, error, reload } = useAsyncResource<TicketDetail | null>(load, null, describe);
  const running = ticket !== null && isRunning(ticket);

  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => void reload(), POLL_MS);
    return () => clearInterval(timer);
  }, [running, reload]);

  return (
    <div className="mx-auto max-w-4xl">
      <Link href="/rfp" className="inline-flex items-center gap-2 text-sm text-slate-300 hover:text-white">
        <ArrowLeft size={16} />
        Volver a las RFPs
      </Link>
      {error && <ErrorBanner message={error} className="mt-4" />}
      {loading ? <LoadingState className="mt-6" /> : ticket && <Ticket ticket={ticket} reload={reload} />}
    </div>
  );
}

function Ticket({ ticket, reload }: { ticket: TicketDetail; reload: () => Promise<unknown> }) {
  return (
    <>
      <header className="mt-4">
        <h1 className="text-3xl font-bold text-white">{ticket.metadata?.client_name ?? ticket.rfp_id}</h1>
        <p className="mt-1 text-sm text-slate-400">
          {ticket.rfp_id} · {ticket.original_filename}
        </p>
        <div className="mt-3" aria-live="polite">
          <TicketStatusBadge ticket={ticket} />
        </div>
      </header>

      {isRunning(ticket) && <LoadingState label="Analizando el documento. Puede tardar unos minutos." className="mt-6" />}
      {ticket.error && (
        <>
          <ErrorBanner message={`El análisis ha fallado: ${ticket.error}. Puedes volver a intentarlo.`} className="mt-6" />
          <Retry ticketId={ticket.ticket_id} label="Volver a analizar" reload={reload} />
        </>
      )}
      {ticket.status === "descartado" && (
        <>
          <p className="mt-6 rounded-xl border border-slate-700 bg-slate-900 px-4 py-3 text-slate-200">
            No es una solicitud de propuesta. {ticket.discard_reason}
          </p>
          <Retry ticketId={ticket.ticket_id} label="Sí es una RFP: analizarla" reload={reload} />
        </>
      )}

      {ticket.status === "analisis_completo" && ticket.metadata && (
        <>
          <p className="mt-6 text-slate-200">{ticket.metadata.overview}</p>
          {ticket.handoff && <SalesSummary requests={ticket.handoff.sales_requests} />}
          {ticket.handoff && <NotCovered sentences={ticket.handoff.not_covered} />}
          <Facts metadata={ticket.metadata} />
          <h2 className="mt-10 text-xl font-semibold text-white">Qué tiene que hacer cada departamento</h2>
          {ticket.sections.map((section) => (
            <Section key={section.department_id} section={section} />
          ))}
        </>
      )}

      {ticket.metadata && <Cost metadata={ticket.metadata} />}
    </>
  );
}

function Retry({ ticketId, label, reload }: { ticketId: string; label: string; reload: () => Promise<unknown> }) {
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const retry = async () => {
    setSending(true);
    setError(null);
    try {
      await retryTicket(ticketId);
      await reload();
    } catch (err) {
      setError(describeRfpError(err, "No se pudo volver a analizar."));
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="mt-3">
      <button
        type="button"
        onClick={() => void retry()}
        disabled={sending}
        className="rounded-xl border border-cyan-400/40 px-4 py-2 text-sm font-semibold text-cyan-300 hover:bg-cyan-400/10 disabled:opacity-50"
      >
        {label}
      </button>
      {error && <ErrorBanner message={error} className="mt-3" />}
    </div>
  );
}

function NotCovered({ sentences }: { sentences: string[] }) {
  if (sentences.length === 0) return null;
  return (
    <section
      className="mt-4 rounded-2xl border border-amber-400/30 bg-amber-400/5 p-6 text-sm text-slate-200"
      aria-label="Lo que ningún departamento cubre"
    >
      <h2 className="font-semibold text-amber-300">El cliente pide algo que ningún departamento cubre</h2>
      <p className="mt-1 text-slate-400">Decide qué contestarle sobre esto antes de enviar la propuesta.</p>
      <ul className="mt-2 list-disc space-y-1 pl-5">
        {sentences.map((sentence) => (
          <li key={sentence}>«{sentence}»</li>
        ))}
      </ul>
    </section>
  );
}

function SalesSummary({ requests }: { requests: SalesRequest[] }) {
  return (
    <section className="mt-6 rounded-2xl border border-cyan-400/30 bg-cyan-400/5 p-6" aria-label="Qué pedir a quién">
      <h2 className="text-xl font-semibold text-white">Qué pedir a quién</h2>
      <ul className="mt-3 space-y-3">
        {requests.map((request) => (
          <li key={request.department_id} className="text-sm text-slate-200">
            <span className="font-semibold text-cyan-300">{request.owner}</span>
            <span className="text-slate-400"> · {request.department_name}</span>
            <span className="block">
              <span className="text-slate-400">Pídele: </span>
              {request.ask_for.join("; ")}
            </span>
            <span className="block text-slate-400">Para esta RFP: </span>
            <ul className="list-disc pl-5">
              {request.tasks.map((task) => (
                <li key={task}>{task}</li>
              ))}
            </ul>
          </li>
        ))}
      </ul>
    </section>
  );
}

function Facts({ metadata }: { metadata: RfpMetadata }) {
  const facts: [string, string | null][] = [
    ["Contacto del cliente", metadata.client_contact],
    ["Sede", metadata.client_hq],
    ["Moneda", metadata.currency],
    ["Fecha límite", metadata.deadline],
    ["Presupuesto de referencia", metadata.budget_range],
    ["Servicios pedidos", metadata.services_requested.join(", ") || null],
    ["Alcance", metadata.scope],
  ];
  return (
    <dl className="mt-6 grid gap-4 rounded-2xl border border-slate-800 bg-slate-900 p-6 sm:grid-cols-2">
      {facts.map(([label, value]) => (
        <div key={label}>
          <dt className="text-xs uppercase tracking-wide text-slate-400">{label}</dt>
          <dd className="mt-1 text-slate-100">{value ?? "No lo dice el documento"}</dd>
        </div>
      ))}
    </dl>
  );
}

function Section({ section }: { section: DepartmentSection }) {
  const { summary, tasks, figures, open_questions: questions } = section.key_aspects;
  return (
    <section className="mt-4 rounded-2xl border border-slate-800 bg-slate-900 p-6" aria-label={section.department_name}>
      <h3 className="text-lg font-semibold text-white">{section.department_name}</h3>
      <p className="text-sm text-cyan-300">Preguntar a {section.ask}</p>
      <p className="mt-3 text-slate-200">{summary}</p>
      <List title="Qué hay que hacer" items={tasks} />
      {figures.length > 0 && (
        <>
          <h4 className="mt-4 text-sm font-semibold text-white">Cifras del documento</h4>
          <ul className="mt-2 space-y-2 text-sm text-slate-300">
            {figures.map((figure) => (
              <li key={`${figure.what}-${figure.value}`}>
                <span className="font-semibold text-slate-100">
                  {figure.what}: {figure.value}
                </span>
                <span className="block text-xs text-slate-400">«{figure.quote}»</span>
              </li>
            ))}
          </ul>
        </>
      )}
      <List title="Preguntas abiertas para el cliente" items={questions} />
    </section>
  );
}

function List({ title, items }: { title: string; items: string[] }) {
  if (items.length === 0) return null;
  return (
    <>
      <h4 className="mt-4 text-sm font-semibold text-white">{title}</h4>
      <ul className="mt-2 list-disc space-y-1 pl-5 text-sm text-slate-300">
        {items.map((item) => (
          <li key={item}>{item}</li>
        ))}
      </ul>
    </>
  );
}

function Cost({ metadata }: { metadata: RfpMetadata }) {
  const { readability } = metadata;
  const score = (value: number | null) => (value === null ? "—" : String(value));
  return (
    <section className="mt-10 border-t border-slate-800 pt-4 text-sm text-slate-400" aria-label="Coste de procesamiento">
      <h2 className="font-semibold text-slate-200">Coste de procesamiento estimado</h2>
      <p className="mt-1">
        {readability.word_count} palabras · unos {readability.estimated_tokens} tokens · Flesch-Kincaid{" "}
        {score(readability.flesch_kincaid)} · Gunning Fog {score(readability.gunning_fog)}
      </p>
      <p className="mt-1 text-xs">{readability.note}</p>
    </section>
  );
}
