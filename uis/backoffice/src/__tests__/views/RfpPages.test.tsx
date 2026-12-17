/**
 * The RFP pages: upload and ticket list (/rfp) and one ticket (/rfp/[ticketId]).
 *
 * Layout shared by every frontend test file: HAPPY PATH, EDGE CASES, FAILURE MODES. Arrange / Act / Assert.
 */
import { act, fireEvent, render, screen, within } from "@testing-library/react";
import RfpTicketDetailPage from "@/views/RfpTicketDetailPage";
import RfpTicketsPage from "@/views/RfpTicketsPage";
import { ApiError } from "@/lib/api";
import { POLL_MS } from "@/lib/rfp";
import type { TicketDetail, TicketSummary } from "@/types/rfp";

const mockUser = jest.fn();
const mockList = jest.fn();
const mockGet = jest.fn();
const mockUpload = jest.fn();
const mockRetry = jest.fn();
jest.mock("@/auth/AuthContext", () => ({ useAuth: () => ({ user: mockUser() }) }));
jest.mock("next/navigation", () => ({ useParams: () => ({ ticketId: "t-1" }) }));
jest.mock("@/lib/rfp", () => ({
  ...jest.requireActual("@/lib/rfp"),
  listTickets: () => mockList(),
  getTicket: (id: string) => mockGet(id),
  uploadRfp: (file: File) => mockUpload(file),
  retryTicket: (id: string) => mockRetry(id),
}));

const SUMMARY: TicketSummary = {
  ticket_id: "t-1",
  rfp_id: "RFP-1234ABCD",
  status: "analizando",
  original_filename: "vantex.pdf",
  created_at: "2026-12-09T10:00:00Z",
  updated_at: "2026-12-09T10:00:00Z",
  discard_reason: null,
  error: null,
  client_name: null,
  departments_needed: [],
};

const DONE: TicketDetail = {
  ...SUMMARY,
  status: "analisis_completo",
  client_name: "Vantex Retail Group",
  departments_needed: ["seleccion"],
  metadata: {
    client_name: "Vantex Retail Group",
    client_hq: "España",
    client_contact: "Ricardo Núñez",
    currency: "EUR",
    services_requested: ["Selección ejecutiva"],
    scope: null,
    deadline: "August 18, 2026",
    budget_range: null,
    departments_needed: ["seleccion"],
    readability: { word_count: 212, estimated_tokens: 357, flesch: 28.09, flesch_kincaid: 13.19, gunning_fog: 12.18, note: "Aproximado." },
    overview: "Vantex pide selección.",
  },
  sections: [
    {
      department_id: "seleccion",
      department_name: "Talent Selection Operations",
      ask: "Javier Almeida",
      key_aspects: {
        summary: "Cubrir 5 posiciones.",
        tasks: ["Definir perfiles"],
        figures: [{ what: "Posiciones", value: "5", quote: "5 posiciones de mandos medios" }],
        open_questions: ["¿Plazo de cierre?"],
      },
    },
  ],
  handoff: {
    not_covered: [],
    sales_requests: [
      {
        department_id: "seleccion",
        department_name: "Talent Selection Operations",
        owner: "Javier Almeida",
        ask_for: ["Roles a cubrir", "Tiempo estimado de cierre"],
        tasks: ["Definir perfiles"],
        ask_the_client: ["¿Plazo de cierre?"],
      },
    ],
  },
};

const pdf = (name = "rfp.pdf") => new File(["%PDF-1.4"], name, { type: "application/pdf" });
const choose = (file: File) => fireEvent.change(screen.getByLabelText(/PDF de la RFP/), { target: { files: [file] } });
const tick = () => act(async () => void (await jest.advanceTimersByTimeAsync(POLL_MS)));

beforeEach(() => {
  mockUser.mockReset().mockReturnValue({ id: "1", email: "admin@nexova.com", role: "admin" });
  mockList.mockReset().mockResolvedValue([]);
  mockGet.mockReset().mockResolvedValue(DONE);
  mockUpload.mockReset().mockResolvedValue({ ticket_id: "t-1", rfp_id: "RFP-1234ABCD", status: "analizando" });
  mockRetry.mockReset().mockResolvedValue({ ticket_id: "t-1", rfp_id: "RFP-1234ABCD", status: "analizando" });
});

afterEach(() => jest.useRealTimers());

describe("RfpTicketsPage", () => {
  describe("happy path", () => {
    it("uploads the PDF and shows the new ticket", async () => {
      mockList.mockResolvedValueOnce([]).mockResolvedValue([SUMMARY]);
      render(<RfpTicketsPage />);
      await screen.findByText("Todavía no hay ninguna RFP.");

      choose(pdf());

      expect(await screen.findByRole("link", { name: "RFP-1234ABCD" })).toHaveAttribute("href", "/rfp/t-1");
      expect(mockUpload).toHaveBeenCalledTimes(1);
      expect(screen.getByText("Analizando")).toBeInTheDocument();
    });

    it("asks again while a ticket is being analysed and stops when it finishes", async () => {
      jest.useFakeTimers();
      mockList.mockResolvedValueOnce([SUMMARY]).mockResolvedValue([{ ...SUMMARY, status: "analisis_completo" }]);
      render(<RfpTicketsPage />);
      await act(async () => {});

      await tick();
      expect(screen.getByText("Análisis completo")).toBeInTheDocument();
      expect(mockList).toHaveBeenCalledTimes(2);

      await tick();
      expect(mockList).toHaveBeenCalledTimes(2);
    });
  });

  describe("edge cases", () => {
    it("shows a ticket whose analysis failed as failed, and does not keep asking for it", async () => {
      jest.useFakeTimers();
      mockList.mockResolvedValue([{ ...SUMMARY, error: "the model API answered HTTP 500" }]);
      render(<RfpTicketsPage />);
      await act(async () => {});

      await tick();

      expect(screen.getByText("Fallido")).toBeInTheDocument();
      expect(screen.queryByText("Analizando")).not.toBeInTheDocument();
      expect(mockList).toHaveBeenCalledTimes(1);
    });

    it("is closed to a plain user and reads nothing", () => {
      mockUser.mockReturnValue({ id: "2", email: "user@nexova.com", role: "user" });
      render(<RfpTicketsPage />);

      expect(screen.getByRole("alert")).toHaveTextContent("Solo administradores y managers");
      expect(mockList).not.toHaveBeenCalled();
    });

    it("does not send a file that is not a PDF", async () => {
      render(<RfpTicketsPage />);
      await screen.findByText("Todavía no hay ninguna RFP.");

      choose(new File(["x"], "notes.docx"));

      expect(screen.getByRole("alert")).toHaveTextContent("tiene que ser un archivo PDF");
      expect(mockUpload).not.toHaveBeenCalled();
    });
  });

  describe("failure modes", () => {
    it("says why an upload was refused", async () => {
      mockUpload.mockRejectedValue(new ApiError("The file is not a PDF.", 422));
      render(<RfpTicketsPage />);
      await screen.findByText("Todavía no hay ninguna RFP.");

      choose(pdf());

      expect(await screen.findByRole("alert")).toHaveTextContent("no es un PDF válido");
    });
  });
});

describe("RfpTicketDetailPage", () => {
  describe("happy path", () => {
    it("says what each department has to do and whom to ask", async () => {
      render(<RfpTicketDetailPage />);

      const section = await screen.findByRole("region", { name: "Talent Selection Operations" });
      expect(within(section).getByText("Preguntar a Javier Almeida")).toBeInTheDocument();
      expect(within(section).getByText("Definir perfiles")).toBeInTheDocument();
      expect(within(section).getByText("¿Plazo de cierre?")).toBeInTheDocument();
      expect(screen.getByText("EUR")).toBeInTheDocument();
      expect(screen.getByText("August 18, 2026")).toBeInTheDocument();
      const summary = screen.getByRole("region", { name: "Qué pedir a quién" });
      expect(summary).toHaveTextContent("Javier Almeida · Talent Selection Operations");
      expect(summary).toHaveTextContent("Pídele: Roles a cubrir; Tiempo estimado de cierre");
      expect(summary).toHaveTextContent("Para esta RFP: Definir perfiles");
      expect(mockGet).toHaveBeenCalledWith("t-1");
    });

    it("follows the status until the analysis ends", async () => {
      jest.useFakeTimers();
      mockGet.mockResolvedValueOnce({ ...SUMMARY, metadata: null, sections: [], handoff: null }).mockResolvedValue(DONE);
      render(<RfpTicketDetailPage />);
      await act(async () => {});
      expect(screen.getByText(/Analizando el documento/)).toBeInTheDocument();

      await tick();

      expect(screen.getByText("Preguntar a Javier Almeida")).toBeInTheDocument();
      await tick();
      expect(mockGet).toHaveBeenCalledTimes(2);
    });
  });

  describe("edge cases", () => {
    it("explains why a document was discarded", async () => {
      mockGet.mockResolvedValue({ ...DONE, status: "descartado", discard_reason: "Es publicidad.", sections: [], handoff: null });
      render(<RfpTicketDetailPage />);

      expect(await screen.findByText(/No es una solicitud de propuesta. Es publicidad./)).toBeInTheDocument();
      expect(screen.queryByText("Qué tiene que hacer cada departamento")).not.toBeInTheDocument();
    });

    it("lets a person say that a discarded document is an RFP", async () => {
      mockGet
        .mockResolvedValueOnce({ ...DONE, status: "descartado", discard_reason: "Es publicidad.", sections: [], handoff: null })
        .mockResolvedValue(DONE);
      render(<RfpTicketDetailPage />);

      fireEvent.click(await screen.findByRole("button", { name: "Sí es una RFP: analizarla" }));

      expect(await screen.findByText("Preguntar a Javier Almeida")).toBeInTheDocument();
      expect(mockRetry).toHaveBeenCalledWith("t-1");
    });

    it("warns of what no department covers", async () => {
      mockGet.mockResolvedValue({ ...DONE, handoff: { ...DONE.handoff!, not_covered: ["We also need payroll services."] } });
      render(<RfpTicketDetailPage />);

      const warning = await screen.findByRole("region", { name: "Lo que ningún departamento cubre" });
      expect(warning).toHaveTextContent("«We also need payroll services.»");
    });
  });

  describe("failure modes", () => {
    it("changes from analysing to failed when the analysis fails while the page is open", async () => {
      jest.useFakeTimers();
      const running = { ...SUMMARY, metadata: null, sections: [], handoff: null };
      mockGet.mockResolvedValueOnce(running).mockResolvedValue({ ...running, error: "falló el modelo de IA" });
      render(<RfpTicketDetailPage />);
      await act(async () => {});
      expect(screen.getByText("Analizando")).toBeInTheDocument();

      await tick();

      expect(screen.getByText("Fallido")).toBeInTheDocument();
      expect(screen.getByRole("alert")).toHaveTextContent("El análisis ha fallado: falló el modelo de IA.");
      expect(screen.queryByText("Analizando")).not.toBeInTheDocument();
      expect(screen.queryByText(/Analizando el documento/)).not.toBeInTheDocument();
      expect(screen.getByRole("button", { name: "Volver a analizar" })).toBeInTheDocument();
      await tick();
      expect(mockGet).toHaveBeenCalledTimes(2);
    });

    it("offers to analyse a failed ticket again and says why it could not", async () => {
      mockGet.mockResolvedValue({ ...SUMMARY, error: "falló el modelo de IA", metadata: null, sections: [], handoff: null });
      mockRetry.mockRejectedValue(new ApiError("Only a failed or discarded ticket can be analysed again.", 409));
      render(<RfpTicketDetailPage />);

      fireEvent.click(await screen.findByRole("button", { name: "Volver a analizar" }));

      expect(await screen.findByText(/ya se está analizando o ya terminó/)).toBeInTheDocument();
    });

    it("says that the ticket does not exist", async () => {
      mockGet.mockRejectedValue(new ApiError("Ticket not found", 404));
      render(<RfpTicketDetailPage />);

      expect(await screen.findByRole("alert")).toHaveTextContent("No se encontró este ticket.");
    });
  });
});
