/**
 * @jest-environment node
 *
 * The API calls of the RFP pages (`lib/rfp.ts`): paths, the multipart upload and the messages.
 */
import { ApiError } from "@/lib/api";
import { describeRfpError, draftTicket, fileProblem, getTicket, isRunning, listTickets, MAX_PDF_BYTES, retryTicket, uploadRfp } from "@/lib/rfp";

const fetchMock = jest.fn();
const answer = (body: unknown, status = 200) => new Response(JSON.stringify(body), { status });

beforeEach(() => {
  fetchMock.mockReset().mockResolvedValue(answer([]));
  global.fetch = fetchMock;
});

describe("rfp API calls", () => {
  it("reads the list and one ticket through the /api/rfp prefix, escaping the id", async () => {
    await listTickets();
    fetchMock.mockResolvedValue(answer({}));
    await getTicket("a/../b");

    expect(fetchMock.mock.calls.map(([url]) => url)).toEqual(["/api/rfp/tickets", "/api/rfp/tickets/a%2F..%2Fb"]);
  });

  it("uploads the file as multipart, without forcing a content type", async () => {
    fetchMock.mockResolvedValue(answer({ ticket_id: "t-1" }, 202));

    await uploadRfp(new File(["%PDF-"], "rfp.pdf"));

    const [url, init] = fetchMock.mock.calls[0];
    expect(url).toBe("/api/rfp/tickets");
    expect(init.method).toBe("POST");
    expect((init.body as FormData).get("file")).toBeInstanceOf(File);
    expect(new Headers(init.headers).has("Content-Type")).toBe(false);
  });

  it("asks to analyse a ticket again", async () => {
    fetchMock.mockResolvedValue(answer({ ticket_id: "t-1" }, 202));

    await retryTicket("t-1");

    const [url, init] = fetchMock.mock.calls[0];
    expect([url, init.method]).toEqual(["/api/rfp/tickets/t-1/retry", "POST"]);
  });

  it("asks to draft the proposal of a ticket", async () => {
    fetchMock.mockResolvedValue(answer({ ticket_id: "t-1" }, 202));

    await draftTicket("t-1");

    const [url, init] = fetchMock.mock.calls[0];
    expect([url, init.method]).toEqual(["/api/rfp/tickets/t-1/draft", "POST"]);
  });

  it("turns a refused upload into an ApiError with its status", async () => {
    fetchMock.mockResolvedValue(answer({ detail: "The file is not a PDF." }, 422));

    await expect(uploadRfp(new File(["x"], "rfp.pdf"))).rejects.toMatchObject({ status: 422 });
  });

  it("checks the file before sending it", () => {
    expect(fileProblem(new File(["x"], "RFP.PDF"))).toBeNull();
    expect(fileProblem(new File(["x"], "rfp.txt"))).toContain("PDF");
    expect(fileProblem({ name: "big.pdf", size: MAX_PDF_BYTES + 1 } as File)).toContain("10 MB");
  });

  it("knows when a ticket is still running", () => {
    expect(isRunning({ status: "analizando", error: null, drafted: false })).toBe(true);
    expect(isRunning({ status: "analizando", error: "down", drafted: false })).toBe(false);
    expect(isRunning({ status: "descartado", error: null, drafted: false })).toBe(false);
    expect(isRunning({ status: "generando_borrador", error: null, drafted: false })).toBe(true);
    expect(isRunning({ status: "en_evaluación", error: null, drafted: false })).toBe(true);
    expect(isRunning({ status: "en_evaluación", error: null, drafted: true })).toBe(false); // finished: it waits for part 3
    expect(isRunning({ status: "en_evaluación", error: "down", drafted: false })).toBe(false);
    expect(isRunning({ status: "needs_human_review", error: null, drafted: true })).toBe(false);
  });

  it("gives a message the user can act on", () => {
    for (const status of [0, 403, 404, 413, 422, 500]) {
      expect(describeRfpError(new ApiError("technical", status))).not.toContain("technical");
    }
    expect(describeRfpError(new ApiError("technical", 409))).toContain("ya se está procesando");
    expect(describeRfpError(new ApiError("Algo concreto", 418))).toBe("Algo concreto");
    expect(describeRfpError(new Error("boom"), "Respaldo")).toBe("Respaldo");
  });
});
