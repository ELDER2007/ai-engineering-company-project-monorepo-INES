"use client";

import { useCallback, useEffect, useState } from "react";
import Link from "next/link";
import { useParams } from "next/navigation";
import { ArrowLeft } from "lucide-react";
import TicketStatusBadge from "../components/rfp/TicketStatusBadge";
import { ErrorBanner } from "../components/ui/Field";
import LoadingState from "../components/ui/LoadingState";
import { POLL_MS, describeRfpError, draftTicket, getTicket, isRunning, retryTicket } from "../lib/rfp";
import { useAsyncResource } from "../lib/useAsyncResource";
import type { DepartmentSection, EvaluationResult, Issue, RfpMetadata, SalesRequest, TicketDetail } from "../types/rfp";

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
  const analysed = ticket.handoff !== null && ticket.metadata !== null && ticket.status !== "descartado" && ticket.status !== "analizando";
  const drafting = ticket.status === "generando_borrador" || ticket.status === "en_evaluación";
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

      {isRunning(ticket) && (
        <LoadingState
          label={drafting ? "Redactando y evaluando el borrador. Puede tardar unos minutos." : "Analizando el documento. Puede tardar unos minutos."}
          className="mt-6"
        />
      )}
      {ticket.error && !drafting && ticket.status !== "needs_human_review" && (
        <>
          <ErrorBanner message={`El análisis ha fallado: ${ticket.error}. Puedes volver a intentarlo.`} className="mt-6" />
          <Action label="Volver a analizar" run={() => retryTicket(ticket.ticket_id)} failure="No se pudo volver a analizar." reload={reload} />
        </>
      )}
      {ticket.error && drafting && (
        <>
          <ErrorBanner message={`El borrador ha fallado: ${ticket.error}. Puedes volver a intentarlo.`} className="mt-6" />
          <Action label="Volver a generar el borrador" run={() => draftTicket(ticket.ticket_id)} failure="No se pudo volver a generar el borrador." reload={reload} />
        </>
      )}
      {ticket.status === "descartado" && (
        <>
          <p className="mt-6 rounded-xl border border-slate-700 bg-slate-900 px-4 py-3 text-slate-200">
            No es una solicitud de propuesta. {ticket.discard_reason}
          </p>
          <Action label="Sí es una RFP: analizarla" run={() => retryTicket(ticket.ticket_id)} failure="No se pudo volver a analizar." reload={reload} />
        </>
      )}

      {ticket.status === "analisis_completo" && (
        <Action label="Generar el borrador de la propuesta" run={() => draftTicket(ticket.ticket_id)} failure="No se pudo generar el borrador." reload={reload} />
      )}
      {ticket.status === "needs_human_review" && (
        <>
          {ticket.error && (
            <ErrorBanner message={`El nuevo intento no pudo terminar (${ticket.error}). Se conserva el borrador anterior.`} className="mt-6" />
          )}
          <p className="mt-6 rounded-xl border border-amber-400/30 bg-amber-400/5 px-4 py-3 text-sm text-slate-200">
            Alguna sección no pasó la evaluación tras varios intentos. Se conserva su último borrador y el motivo para que una persona lo revise.
          </p>
          <Action label="Volver a generar el borrador" run={() => draftTicket(ticket.ticket_id)} failure="No se pudo volver a generar el borrador." reload={reload} />
        </>
      )}

      {analysed && ticket.metadata && ticket.handoff && (
        <>
          {ticket.sections.some((section) => section.draft_content) && <Drafts sections={ticket.sections} stopped={ticket.error !== null} />}
          <p className="mt-6 text-slate-200">{ticket.metadata.overview}</p>
          <SalesSummary requests={ticket.handoff.sales_requests} />
          <NotCovered sentences={ticket.handoff.not_covered} />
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

function Action({
  label,
  run,
  failure,
  reload,
}: {
  label: string;
  run: () => Promise<unknown>;
  failure: string;
  reload: () => Promise<unknown>;
}) {
  const [sending, setSending] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const click = async () => {
    setSending(true);
    setError(null);
    try {
      await run();
      await reload();
    } catch (err) {
      setError(describeRfpError(err, failure));
    } finally {
      setSending(false);
    }
  };

  return (
    <div className="mt-3">
      <button
        type="button"
        onClick={() => void click()}
        disabled={sending}
        className="rounded-xl border border-cyan-400/40 px-4 py-2 text-sm font-semibold text-cyan-300 hover:bg-cyan-400/10 disabled:opacity-50"
      >
        {label}
      </button>
      {error && <ErrorBanner message={error} className="mt-3" />}
    </div>
  );
}

function Drafts({ sections, stopped }: { sections: DepartmentSection[]; stopped: boolean }) {
  return (
    <>
      <h2 className="mt-8 text-xl font-semibold text-white">Borrador de la propuesta</h2>
      {sections.map((section) => (
        <Draft key={section.department_id} section={section} stopped={stopped} />
      ))}
    </>
  );
}

/** Where a section is while the ticket is being drafted: each department goes at its own pace. */
function progressOf(evaluation: NonNullable<DepartmentSection["evaluation"]>, stopped: boolean): string {
  if (stopped) return `Sin terminar: el proceso se detuvo en el intento ${evaluation.iteration}.`;
  if (evaluation.overall_pass === true) return `Intento ${evaluation.iteration}: pasó la evaluación. Esperando a que terminen los demás departamentos.`;
  if (evaluation.overall_pass === false) return `Intento ${evaluation.iteration}: no pasó la evaluación.`;
  return `Intento ${evaluation.iteration}: evaluando…`;
}

function Draft({ section, stopped }: { section: DepartmentSection; stopped: boolean }) {
  const evaluation = section.evaluation;
  const inProgress = evaluation?.in_progress === true;
  const review = evaluation?.status === "needs_human_review";
  const last = evaluation?.readability ? (evaluation as EvaluationResult) : undefined;
  return (
    <section
      className={`mt-4 rounded-2xl border p-6 ${review ? "border-amber-400/40 bg-amber-400/5" : "border-slate-800 bg-slate-900"}`}
      aria-label={`Borrador de ${section.department_name}`}
    >
      <h3 className="text-lg font-semibold text-white">{section.department_name}</h3>
      <p className="text-sm font-semibold">
        {evaluation && inProgress && <span className="text-cyan-300">{progressOf(evaluation, stopped)}</span>}
        {!inProgress && review && (
          <span className="text-amber-300">
            Borrador provisional, necesita revisión humana: no pasó la evaluación en {evaluation?.iterations} intento(s)
            {evaluation?.stopped_early ? " (algo que reescribir no puede arreglar)" : ""}
          </span>
        )}
        {!inProgress && evaluation?.status === "passed" && (
          <span className="text-emerald-300">Pasó la evaluación en {evaluation.iterations} intento(s)</span>
        )}
      </p>
      <DraftText markdown={section.draft_content ?? ""} />
      {last && <Evaluation result={last} />}
    </section>
  );
}

/** The draft is Markdown written by a model: headings show as headings and the emphasis marks are dropped. It is only ever
 * rendered as text, never as HTML. */
function DraftText({ markdown }: { markdown: string }) {
  return (
    <div className="mt-3 text-sm text-slate-200">
      {markdown.split("\n").map((line, index) => {
        const heading = /^\s*#{1,6}\s+/.test(line);
        const text = line.replace(/^\s*#{1,6}\s+/, "").replace(/\*\*/g, "");
        if (!text.trim()) return null;
        return (
          <p key={index} className={heading ? "font-semibold text-white" : "mt-1"}>
            {text}
          </p>
        );
      })}
    </div>
  );
}

function Evaluation({ result }: { result: EvaluationResult }) {
  const rows: { name: string; passed: boolean; problems: Issue[]; extra?: string }[] = [
    { name: "Legibilidad", passed: result.readability.passed, problems: result.readability.issues },
    {
      name: "Pertinencia con lo que pide la RFP",
      passed: result.relevance.passed,
      problems: result.relevance.issues,
      extra: result.relevance.missing_aspects.length ? `Falta: ${result.relevance.missing_aspects.join("; ")}` : undefined,
    },
    { name: "Cumplimiento de los lineamientos", passed: result.compliance.passed, problems: result.compliance.violations },
  ];
  return (
    <ul className="mt-4 space-y-2 text-sm" aria-label="Resultado de la evaluación">
      {rows.map((row) => (
        <li key={row.name}>
          <span className={row.passed ? "font-semibold text-emerald-300" : "font-semibold text-amber-300"}>
            {row.passed ? "Pasa" : "No pasa"}
          </span>
          <span className="text-slate-200"> · {row.name}</span>
          {row.extra && <span className="block text-slate-400">{row.extra}</span>}
          {row.problems.length > 0 && (
            <ul className="mt-1 list-disc pl-5 text-slate-300">
              {row.problems.map((issue) => (
                <li key={`${issue.rule}-${issue.problem}`}>
                  {issue.problem} <span className="text-slate-400">{issue.fix}</span>
                </li>
              ))}
            </ul>
          )}
        </li>
      ))}
    </ul>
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
