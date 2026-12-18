"use client";

// Nexova's knowledge base for the sales team: type a question, send it and read the answer of POST /knowledge/query.
//
// The four states are told apart on purpose: nothing asked yet, waiting, an ERROR (red, "no answer was obtained", with a retry) and an answer. A failed
// call never leaves an empty answer on screen, and the previous answer is removed as soon as a new question is sent, so it cannot pass for the new one.
//
// Light and dark: the rest of the backoffice is dark only, so the choice is made for THIS page (its own surface). It starts with the preference of the
// system and remembers what the person picks. The side menu keeps the dark style of the backoffice.
import { type FormEvent, type KeyboardEvent, useEffect, useRef, useState } from "react";
import { Loader2, Moon, Sun } from "lucide-react";
import { MAX_QUESTION_LENGTH, askKnowledgeBase, describeKnowledgeError } from "@/lib/knowledge";

type Theme = "light" | "dark";
type Exchange =
  | { status: "idle" }
  | { status: "loading" }
  | { status: "error"; question: string; message: string }
  | { status: "answered"; question: string; answer: string };

export const THEME_KEY = "nexova-knowledge-theme";

function initialTheme(): Theme {
  try {
    const saved = window.localStorage.getItem(THEME_KEY);
    if (saved === "light" || saved === "dark") return saved;
  } catch {
    /* storage blocked: follow the system */
  }
  return window.matchMedia?.("(prefers-color-scheme: light)").matches ? "light" : "dark";
}

function usePageTheme() {
  const [theme, setTheme] = useState<Theme>("dark"); // the server draws the style of the backoffice; the browser's choice comes after
  useEffect(() => setTheme(initialTheme()), []);
  const toggle = () => {
    const next: Theme = theme === "dark" ? "light" : "dark";
    setTheme(next);
    try {
      window.localStorage.setItem(THEME_KEY, next);
    } catch {
      /* not remembered, but applied */
    }
  };
  return { theme, toggle };
}

export default function KnowledgePage() {
  const { theme, toggle } = usePageTheme();
  const [question, setQuestion] = useState("");
  const [missing, setMissing] = useState(false);
  const [exchange, setExchange] = useState<Exchange>({ status: "idle" });
  const inFlight = useRef<AbortController | null>(null);
  const field = useRef<HTMLTextAreaElement>(null);
  const loading = exchange.status === "loading";

  useEffect(() => () => inFlight.current?.abort(), []); // leaving the page stops waiting

  async function send(asked: string) {
    if (inFlight.current) return; // one question at a time
    const controller = new AbortController();
    inFlight.current = controller;
    setExchange({ status: "loading" });
    try {
      const answer = await askKnowledgeBase(asked, controller.signal);
      if (!controller.signal.aborted) setExchange({ status: "answered", question: asked, answer });
    } catch (err) {
      if (!controller.signal.aborted) setExchange({ status: "error", question: asked, message: describeKnowledgeError(err) });
    } finally {
      inFlight.current = null;
    }
  }

  function submit(event?: FormEvent) {
    event?.preventDefault();
    const asked = question.trim();
    if (!asked) {
      setMissing(true);
      field.current?.focus();
      return;
    }
    setMissing(false);
    void send(asked);
  }

  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (event.key === "Enter" && (event.ctrlKey || event.metaKey)) submit(event);
  }

  const focus = "focus-visible:outline-cyan-700 dark:focus-visible:outline-cyan-300";

  return (
    <div className={theme === "dark" ? "dark" : ""} data-theme={theme}>
      {/* The negative margins take the padding of <main>, so the whole area of the page changes with the theme. */}
      <div className="-mx-8 -my-10 min-h-screen bg-white px-4 py-8 text-slate-900 [color-scheme:light] sm:px-8 sm:py-10 dark:bg-slate-950 dark:text-slate-200 dark:[color-scheme:dark]">
        <div className="mx-auto max-w-3xl">
          <header className="flex flex-wrap items-start justify-between gap-4">
            <div>
              <h1 className="text-2xl font-bold text-slate-900 dark:text-white">Base de conocimiento</h1>
              <p className="mt-1 text-sm text-slate-600 dark:text-slate-400">
                Pregunta lo que necesites antes o durante una llamada con un prospecto.
              </p>
            </div>
            <button
              type="button"
              onClick={toggle}
              className={`flex items-center gap-2 rounded-lg border border-slate-300 px-3 py-2 text-sm text-slate-700 hover:bg-slate-100 dark:border-slate-700 dark:text-slate-200 dark:hover:bg-slate-800 ${focus}`}
            >
              {theme === "dark" ? <Sun size={16} aria-hidden="true" /> : <Moon size={16} aria-hidden="true" />}
              {theme === "dark" ? "Modo claro" : "Modo oscuro"}
            </button>
          </header>

          <form onSubmit={submit} noValidate className="mt-8">
            <label htmlFor="knowledge-question" className="block text-sm font-medium text-slate-700 dark:text-slate-300">
              Tu pregunta
            </label>
            <textarea
              id="knowledge-question"
              ref={field}
              rows={3}
              maxLength={MAX_QUESTION_LENGTH}
              value={question}
              onChange={(event) => {
                setQuestion(event.target.value);
                setMissing(false);
              }}
              onKeyDown={onKeyDown}
              aria-invalid={missing}
              aria-describedby={missing ? "knowledge-question-error" : "knowledge-question-hint"}
              placeholder="¿Qué pasa si la terna no me convence?"
              className={`mt-1 w-full rounded-lg border border-slate-300 bg-white px-3 py-2 text-sm text-slate-900 placeholder:text-slate-500 aria-[invalid=true]:border-rose-600 dark:border-slate-700 dark:bg-slate-900 dark:text-white dark:placeholder:text-slate-400 dark:aria-[invalid=true]:border-rose-400 ${focus}`}
            />
            {missing ? (
              <p id="knowledge-question-error" role="alert" className="mt-1 text-xs text-rose-700 dark:text-rose-300">
                Escribe una pregunta.
              </p>
            ) : (
              <p id="knowledge-question-hint" className="mt-1 text-xs text-slate-600 dark:text-slate-400">
                {question.length} / {MAX_QUESTION_LENGTH} caracteres. Ctrl + Enter envía la pregunta.
              </p>
            )}
            <button
              type="submit"
              disabled={loading}
              className={`mt-3 rounded-lg bg-cyan-700 px-4 py-2 text-sm font-semibold text-white hover:bg-cyan-800 disabled:cursor-not-allowed disabled:opacity-60 dark:bg-cyan-400 dark:text-slate-950 dark:hover:bg-cyan-300 ${focus}`}
            >
              {loading ? "Consultando…" : "Preguntar"}
            </button>
          </form>

          <div className="mt-8" aria-live="polite" aria-busy={loading}>
            {loading && (
              <p role="status" className="flex items-center gap-3 text-sm text-slate-700 dark:text-slate-300">
                <Loader2 className="animate-spin" size={20} aria-hidden="true" />
                Consultando la base de conocimiento…
              </p>
            )}

            {exchange.status === "error" && (
              <div role="alert" className="rounded-xl border border-rose-300 bg-rose-50 px-4 py-3 text-sm text-rose-800 dark:border-rose-500/30 dark:bg-rose-500/10 dark:text-rose-300">
                <p className="font-semibold">No se ha obtenido ninguna respuesta</p>
                <p className="mt-1">{exchange.message}</p>
                <button
                  type="button"
                  onClick={() => void send(exchange.question)}
                  className={`mt-3 rounded-lg border border-rose-400 px-3 py-1.5 text-sm font-medium hover:bg-rose-100 dark:border-rose-400/60 dark:hover:bg-rose-500/20 ${focus}`}
                >
                  Reintentar
                </button>
              </div>
            )}

            {exchange.status === "answered" && (
              <section aria-labelledby="knowledge-answer-title" className="rounded-xl border border-slate-200 bg-slate-50 px-5 py-4 dark:border-slate-800 dark:bg-slate-900/60">
                <h2 id="knowledge-answer-title" className="text-lg font-semibold text-slate-900 dark:text-white">
                  Respuesta
                </h2>
                <p className="mt-1 break-words text-xs text-slate-600 dark:text-slate-400">Pregunta: {exchange.question}</p>
                {/* Text only, never HTML: what a model writes is not trusted as markup. */}
                <p className="mt-3 whitespace-pre-wrap break-words text-sm leading-6" data-testid="knowledge-answer">
                  {exchange.answer}
                </p>
                <p className="mt-4 border-t border-slate-200 pt-3 text-xs text-slate-600 dark:border-slate-800 dark:text-slate-400">
                  Respuesta escrita por un modelo de IA a partir de los documentos de Nexova. Comprueba precios, plazos y condiciones antes de comunicarlos.
                </p>
              </section>
            )}
          </div>
        </div>
      </div>
    </div>
  );
}
