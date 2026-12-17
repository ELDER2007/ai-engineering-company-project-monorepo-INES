// Shapes of the RFP routes (services/api/rfp/schemas.py).

export type TicketStatus =
  | "analizando"
  | "descartado"
  | "analisis_completo"
  | "generando_borrador"
  | "en_evaluación"
  | "needs_human_review";

export interface TicketSummary {
  ticket_id: string;
  rfp_id: string;
  status: TicketStatus;
  original_filename: string;
  created_at: string;
  updated_at: string;
  discard_reason: string | null;
  /** Why the analysis or the drafting could not finish; the status stays where it was. */
  error: string | null;
  /** Part 2 finished: the drafts and their evaluations exist, and the ticket waits for part 3. */
  drafted: boolean;
  client_name: string | null;
  departments_needed: string[];
}

export interface DepartmentSection {
  department_id: string;
  department_name: string;
  /** Person at Nexova to ask. */
  ask: string;
  key_aspects: {
    summary: string;
    tasks: string[];
    figures: { what: string; value: string; quote: string }[];
    open_questions: string[];
  };
  /** Part 2: the Markdown of the section, or null until it is drafted. */
  draft_content: string | null;
  /** Part 2: how the evaluators judged it. While the ticket is being drafted it only holds the progress. */
  evaluation: SectionEvaluation | null;
}

export interface Issue {
  rule: string;
  problem: string;
  fix: string;
  fixable: boolean;
}

/** The structured evaluation of one draft (the `EvaluationResult` of the ticket). */
export interface EvaluationResult {
  department_id: string;
  iteration: number;
  readability: { passed: boolean; score: number | null; details: Record<string, unknown>; issues: Issue[] };
  relevance: { passed: boolean; missing_aspects: string[]; details: Record<string, unknown>; issues: Issue[] };
  compliance: { passed: boolean; rule_ids: string[]; violations: Issue[]; details: Record<string, unknown> };
  overall_pass: boolean;
  /** Concrete and actionable: what the writer is told to fix. */
  feedback_for_generator: string;
}

/**
 * What a section keeps in `evaluation`: the `EvaluationResult` of its last draft with how the loop ended next to it. While the
 * section is being drafted only the progress is there (`in_progress`, `iteration`) and the evaluation fields may be missing.
 */
export interface SectionEvaluation extends Partial<EvaluationResult> {
  in_progress?: boolean;
  /** "passed" or "needs_human_review"; absent while the section is being drafted. */
  status?: "passed" | "needs_human_review";
  iterations?: number;
  stopped_early?: boolean;
  history?: EvaluationResult[];
}

export interface RfpMetadata {
  client_name: string | null;
  client_hq: string | null;
  client_contact: string | null;
  currency: string | null;
  services_requested: string[];
  scope: string | null;
  deadline: string | null;
  budget_range: string | null;
  departments_needed: string[];
  readability: {
    word_count: number;
    estimated_tokens: number;
    flesch: number | null;
    flesch_kincaid: number | null;
    gunning_fog: number | null;
    note: string;
  };
  overview: string | null;
}

export interface SalesRequest {
  department_id: string;
  department_name: string;
  owner: string;
  ask_for: string[];
  tasks: string[];
  ask_the_client: string[];
}

export interface TicketDetail extends TicketSummary {
  metadata: RfpMetadata | null;
  sections: DepartmentSection[];
  /** What part 2 starts from; null until the analysis is complete. */
  handoff: { sales_requests: SalesRequest[]; not_covered: string[] } | null;
  /** What part 3 reads; null until the drafting has finished. */
  draft_handoff: { needs_human_review: string[]; max_iterations: number } | null;
}
