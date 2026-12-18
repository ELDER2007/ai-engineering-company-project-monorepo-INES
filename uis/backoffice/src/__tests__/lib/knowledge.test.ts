/**
 * The call to the knowledge base (`lib/knowledge.ts`): what it sends, what counts as an answer and what is an error.
 *
 * Layout shared by every frontend test file: HAPPY PATH, EDGE CASES, FAILURE MODES. Arrange / Act / Assert.
 *
 * @jest-environment node
 */
import { ApiError } from "@/lib/api";
import { MAX_QUESTION_LENGTH, TIMEOUT_MS, askKnowledgeBase, describeKnowledgeError } from "@/lib/knowledge";
// @ts-expect-error next.config.mjs is plain JavaScript without type declarations
import nextConfig from "../../../next.config.mjs";

const fetchMock = jest.fn();
beforeEach(() => {
  global.fetch = fetchMock as unknown as typeof fetch;
});
afterEach(() => jest.useRealTimers());

const answerWith = (body: unknown, status = 200) =>
  fetchMock.mockResolvedValue(new Response(typeof body === "string" ? body : JSON.stringify(body), { status, headers: { "Content-Type": "application/json" } }));

const failure = async (): Promise<ApiError> => {
  try {
    await askKnowledgeBase("pregunta ficticia");
  } catch (err) {
    return err as ApiError;
  }
  throw new Error("it was taken as an answer");
};

// ---------------------------------------------------------------- HAPPY PATH

test("it posts only the question and gives back the text of the answer", async () => {
  answerWith({ answer: "Respuesta ficticia.\nFuente: documento — sección" });

  const answer = await askKnowledgeBase("¿Cuánto cuesta lo ficticio?");

  expect(answer).toBe("Respuesta ficticia.\nFuente: documento — sección");
  const [url, init] = fetchMock.mock.calls[0];
  expect(url).toBe("/api/knowledge/query");
  expect(init.method).toBe("POST");
  expect(JSON.parse(init.body)).toEqual({ question: "¿Cuánto cuesta lo ficticio?" });
  expect(init.headers.get("Content-Type")).toBe("application/json");
});

test("next.config forwards /api/knowledge to the API before the generic /api rule", async () => {
  const rules = await nextConfig.rewrites!();
  const list = rules as { source: string; destination: string }[];

  const mine = list.findIndex((rule) => rule.source === "/api/knowledge/:path*");

  expect(list[mine].destination).toBe("http://localhost:8000/knowledge/:path*");
  expect(mine).toBeGreaterThanOrEqual(0);
  expect(mine).toBeLessThan(list.findIndex((rule) => rule.source === "/api/:path*"));
});

test("the longest question is the one the API accepts", () => {
  expect(MAX_QUESTION_LENGTH).toBe(2000);
});

// ---------------------------------------------------------------- EDGE CASES: a "200 OK" without a usable answer is NOT an answer

test.each([{}, { answer: "" }, { answer: "   \n " }, { answer: null }, { answer: 7 }, { answer: ["x"] }, null, { respuesta: "x" }])(
  "a 200 with %j is an error, never an empty answer",
  async (body) => {
    answerWith(body);

    const error = await failure();

    expect(error.status).toBe(502);
  },
);

test("a 200 that is not JSON (a page of a proxy) is an error", async () => {
  answerWith("<html>gateway</html>");

  expect((await failure()).status).toBe(502);
});

// ---------------------------------------------------------------- FAILURE MODES

test.each([401, 422, 500, 503])("a %i keeps its status", async (status) => {
  answerWith({ detail: "internal detail" }, status);

  expect((await failure()).status).toBe(status);
});

test("no connection is status 0", async () => {
  fetchMock.mockRejectedValue(new TypeError("fetch failed"));

  expect((await failure()).status).toBe(0);
});

test("after the time limit it stops waiting and says it took too long", async () => {
  jest.useFakeTimers();
  fetchMock.mockImplementation((_url, init) => new Promise((_resolve, reject) => init.signal.addEventListener("abort", () => reject(new Error("aborted")))));
  const pending = failure();

  await jest.advanceTimersByTimeAsync(TIMEOUT_MS - 1);
  expect(fetchMock.mock.calls[0][1].signal.aborted).toBe(false);
  await jest.advanceTimersByTimeAsync(1);

  expect((await pending).status).toBe(408);
});

test("cancelling from outside aborts the request", async () => {
  fetchMock.mockImplementation((_url, init) => new Promise((_resolve, reject) => init.signal.addEventListener("abort", () => reject(new Error("aborted")))));
  const outside = new AbortController();
  const pending = askKnowledgeBase("pregunta ficticia", outside.signal).catch((err: ApiError) => err.status);

  outside.abort();

  expect(await pending).toBe(0);
});

test.each([
  [0, "No se pudo conectar"],
  [408, "ha tardado demasiado"],
  [503, "no está disponible"],
  [502, "no ha devuelto una respuesta válida"],
  [500, "ha tenido un problema"],
  [422, "no es válida"],
  [401, "sesión ha caducado"],
  [418, "No se pudo obtener una respuesta"],
])("status %i is explained in plain Spanish without the technical text", (status, words) => {
  const said = describeKnowledgeError(new ApiError("technical detail with a secret", status));

  expect(said).toContain(words);
  expect(said).not.toContain("technical detail");
});

test("an error that is not from the API still gets a sentence", () => {
  expect(describeKnowledgeError(new Error("boom"))).toContain("No se pudo obtener una respuesta");
});
