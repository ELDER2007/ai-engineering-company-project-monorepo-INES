// Shapes of the RFP routes (services/api/rfp/schemas.py).

export type TicketStatus = "analizando" | "descartado" | "analisis_completo";

export interface TicketSummary {
  ticket_id: string;
  rfp_id: string;
  status: TicketStatus;
  original_filename: string;
  created_at: string;
  updated_at: string;
  discard_reason: string | null;
  /** Why the analysis could not finish; the status stays `analizando`. */
  error: string | null;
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
}
