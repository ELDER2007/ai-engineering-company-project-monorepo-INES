"use client";

import { ChangeEvent, useEffect, useState } from "react";
import Link from "next/link";
import { useAuth } from "../auth/AuthContext";
import TicketStatusBadge from "../components/rfp/TicketStatusBadge";
import { ErrorBanner } from "../components/ui/Field";
import LoadingState from "../components/ui/LoadingState";
import { formatDateTime } from "../lib/format";
import { POLL_MS, describeRfpError, fileProblem, isRunning, listTickets, uploadRfp } from "../lib/rfp";
import { useAsyncResource } from "../lib/useAsyncResource";
import type { TicketSummary } from "../types/rfp";

const NO_TICKETS: TicketSummary[] = [];
const describe = (err: unknown) => describeRfpError(err, "No se pudieron cargar los tickets.");

export default function RfpTicketsPage() {
  const { user } = useAuth();
  const isStaff = user?.role === "admin" || user?.role === "manager";
  if (!isStaff) {
    return <ErrorBanner message="Solo administradores y managers pueden trabajar con las RFPs." />;
  }
  return <Tickets />;
}

function Tickets() {
  const { data: tickets, loading, error, reload, retry } = useAsyncResource(listTickets, NO_TICKETS, describe);
  const [uploading, setUploading] = useState(false);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const running = tickets.some(isRunning);

  // Real-time status: ask again every few seconds, only while something is being analysed.
  useEffect(() => {
    if (!running) return;
    const timer = setInterval(() => void reload(), POLL_MS);
    return () => clearInterval(timer);
  }, [running, reload]);

  const handleFile = async (event: ChangeEvent<HTMLInputElement>) => {
    const input = event.target;
    const file = input.files?.[0];
    if (!file) return;
    input.value = "";
    const problem = fileProblem(file);
    setUploadError(problem);
    if (problem) return;
    setUploading(true);
    try {
      await uploadRfp(file);
      await reload();
    } catch (err) {
      setUploadError(describeRfpError(err, "No se pudo subir el PDF."));
    } finally {
      setUploading(false);
    }
  };

  return (
    <div className="mx-auto max-w-5xl">
      <header>
        <h1 className="text-3xl font-bold text-white">RFPs de clientes</h1>
        <p className="mt-2 text-slate-400">
          Sube la solicitud de propuesta en PDF. Se abre un ticket y el análisis dice qué tiene que hacer cada departamento.
        </p>
      </header>

      <div className="mt-6 rounded-2xl border border-slate-800 bg-slate-900 p-6">
        <label htmlFor="rfp-file" className="block text-sm font-semibold text-white">
          PDF de la RFP (máximo 10 MB)
        </label>
        <input
          id="rfp-file"
          type="file"
          accept=".pdf,application/pdf"
          disabled={uploading}
          onChange={handleFile}
          className="mt-3 block w-full text-sm text-slate-300 file:mr-4 file:cursor-pointer file:rounded-xl file:border-0 file:bg-cyan-400 file:px-4 file:py-2 file:font-semibold file:text-slate-950"
        />
        {uploading && <LoadingState label="Subiendo…" className="mt-3" />}
        {uploadError && <ErrorBanner message={uploadError} className="mt-3" />}
      </div>

      <h2 className="mt-10 text-xl font-semibold text-white">Tickets</h2>
      {error && (
        <div className="mt-3">
          <ErrorBanner message={error} />
          <button type="button" onClick={() => void retry()} className="mt-2 text-sm text-cyan-300 underline">
            Reintentar
          </button>
        </div>
      )}
      {loading ? (
        <LoadingState className="mt-4" />
      ) : tickets.length === 0 ? (
        !error && <p className="mt-3 text-slate-400">Todavía no hay ninguna RFP.</p>
      ) : (
        <div className="mt-4 overflow-x-auto">
          <table className="w-full text-left text-sm text-slate-300">
            <thead className="text-xs uppercase tracking-wide text-slate-400">
              <tr>
                <th className="py-2 pr-4">RFP</th>
                <th className="py-2 pr-4">Cliente</th>
                <th className="py-2 pr-4">Recibida</th>
                <th className="py-2">Estado</th>
              </tr>
            </thead>
            <tbody>
              {tickets.map((ticket) => (
                <tr key={ticket.ticket_id} className="border-t border-slate-800">
                  <td className="py-3 pr-4">
                    <Link href={`/rfp/${ticket.ticket_id}`} className="font-semibold text-cyan-300 hover:underline">
                      {ticket.rfp_id}
                    </Link>
                    <span className="block max-w-xs truncate text-xs text-slate-400">{ticket.original_filename}</span>
                  </td>
                  <td className="py-3 pr-4">{ticket.client_name ?? "—"}</td>
                  <td className="py-3 pr-4">{formatDateTime(ticket.created_at)}</td>
                  <td className="py-3" aria-live="polite">
                    <TicketStatusBadge ticket={ticket} />
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}
