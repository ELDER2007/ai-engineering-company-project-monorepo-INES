/**
 * The knowledge base screen (`views/KnowledgePage.tsx`, /knowledge): ask, wait, read the answer or an error; light and dark.
 *
 * Layout shared by every frontend test file: HAPPY PATH, EDGE CASES, FAILURE MODES. Arrange / Act / Assert.
 */
import { act, fireEvent, render, screen, waitFor } from "@testing-library/react";
import { ApiError } from "@/lib/api";
import KnowledgePage, { THEME_KEY } from "@/views/KnowledgePage";

const mockAsk = jest.fn();
jest.mock("@/lib/knowledge", () => ({
  ...jest.requireActual("@/lib/knowledge"),
  askKnowledgeBase: (...args: unknown[]) => mockAsk(...args),
}));

beforeEach(() => {
  window.localStorage.clear();
  mockAsk.mockReset();
});

const field = () => screen.getByLabelText("Tu pregunta") as HTMLTextAreaElement;
const send = () => screen.getByRole("button", { name: /^(Preguntar|Consultando…)$/ });
const type = (text: string) => fireEvent.change(field(), { target: { value: text } });
const ask = (text: string) => {
  type(text);
  fireEvent.click(send());
};

/** A call that stays waiting until the test decides how it ends. */
function pending() {
  let resolve!: (answer: string) => void;
  let reject!: (error: unknown) => void;
  mockAsk.mockImplementation(() => new Promise<string>((res, rej) => ((resolve = res), (reject = rej))));
  return { resolve: (a: string) => act(async () => resolve(a)), reject: (e: unknown) => act(async () => reject(e)) };
}

// ---------------------------------------------------------------- HAPPY PATH

test("at first there is a question box and neither an answer nor an error", () => {
  render(<KnowledgePage />);

  expect(screen.getByRole("heading", { level: 1, name: "Base de conocimiento" })).toBeInTheDocument();
  expect(field()).toBeInTheDocument();
  expect(screen.queryByRole("heading", { name: "Respuesta" })).toBeNull();
  expect(screen.queryByRole("alert")).toBeNull();
  expect(screen.queryByRole("status")).toBeNull();
});

test("it sends the trimmed question and shows the answer, with its lines, under the question it answers", async () => {
  mockAsk.mockResolvedValue("Primera línea ficticia.\nFuente: documento — sección");
  render(<KnowledgePage />);

  ask("  ¿Cuánto cuesta lo ficticio?  ");

  await screen.findByRole("heading", { name: "Respuesta" });
  expect(mockAsk).toHaveBeenCalledTimes(1);
  expect(mockAsk.mock.calls[0][0]).toBe("¿Cuánto cuesta lo ficticio?");
  expect(screen.getByTestId("knowledge-answer").textContent).toBe("Primera línea ficticia.\nFuente: documento — sección");
  expect(screen.getByTestId("knowledge-answer")).toHaveClass("whitespace-pre-wrap");
  expect(screen.getByText("Pregunta: ¿Cuánto cuesta lo ficticio?")).toBeInTheDocument();
  expect(screen.getByText(/Comprueba precios, plazos y condiciones/)).toBeInTheDocument();
});

test("Ctrl + Enter sends the question; Enter alone does not", async () => {
  mockAsk.mockResolvedValue("ok");
  render(<KnowledgePage />);
  type("pregunta ficticia");

  fireEvent.keyDown(field(), { key: "Enter" });
  expect(mockAsk).not.toHaveBeenCalled();
  fireEvent.keyDown(field(), { key: "Enter", ctrlKey: true });

  await screen.findByRole("heading", { name: "Respuesta" });
  expect(mockAsk).toHaveBeenCalledTimes(1);
});

// ---------------------------------------------------------------- loading

test("while it waits it says so, blocks a second sending, and removes the previous answer", async () => {
  mockAsk.mockResolvedValue("respuesta anterior ficticia");
  render(<KnowledgePage />);
  ask("primera");
  await screen.findByText("respuesta anterior ficticia");
  const call = pending();
  mockAsk.mockClear();

  ask("segunda");

  expect(screen.getByRole("status")).toHaveTextContent("Consultando la base de conocimiento…");
  expect(send()).toBeDisabled();
  expect(screen.queryByText("respuesta anterior ficticia")).toBeNull(); // it cannot pass for the answer to the new question
  expect(screen.queryByRole("heading", { name: "Respuesta" })).toBeNull();
  fireEvent.keyDown(field(), { key: "Enter", ctrlKey: true });
  expect(mockAsk).toHaveBeenCalledTimes(1);

  await call.resolve("respuesta nueva ficticia");

  expect(screen.queryByRole("status")).toBeNull();
  expect(send()).toBeEnabled();
  expect(screen.getByText("respuesta nueva ficticia")).toBeInTheDocument();
});

// ---------------------------------------------------------------- FAILURE MODES: a failure never looks like an empty answer

test.each([
  [503, "no está disponible"],
  [0, "No se pudo conectar"],
  [408, "ha tardado demasiado"],
  [500, "ha tenido un problema"],
  [502, "no ha devuelto una respuesta válida"],
])("a failure (%i) is shown as an error, with no answer box at all", async (status, words) => {
  mockAsk.mockRejectedValue(new ApiError("technical detail", status));
  render(<KnowledgePage />);

  ask("pregunta ficticia");

  const alert = await screen.findByRole("alert");
  expect(alert).toHaveTextContent("No se ha obtenido ninguna respuesta");
  expect(alert).toHaveTextContent(words);
  expect(alert).not.toHaveTextContent("technical detail");
  expect(screen.queryByRole("heading", { name: "Respuesta" })).toBeNull();
  expect(screen.queryByTestId("knowledge-answer")).toBeNull();
  expect(screen.queryByRole("status")).toBeNull();
  expect(send()).toBeEnabled();
  expect(field().value).toBe("pregunta ficticia"); // what was typed is not lost
});

test("retry asks the same question again and replaces the error with the answer", async () => {
  mockAsk.mockRejectedValueOnce(new ApiError("x", 503)).mockResolvedValueOnce("ahora sí");
  render(<KnowledgePage />);
  ask("pregunta que falla");
  await screen.findByRole("alert");
  type("otra cosa escrita después");

  fireEvent.click(screen.getByRole("button", { name: "Reintentar" }));

  await screen.findByText("ahora sí");
  expect(mockAsk.mock.calls.map((call) => call[0])).toEqual(["pregunta que falla", "pregunta que falla"]);
  expect(screen.queryByRole("alert")).toBeNull();
});

// ---------------------------------------------------------------- EDGE CASES

test.each(["", "   \n  "])("an empty question (%j) is not sent: it says what is missing and goes back to the box", (text) => {
  render(<KnowledgePage />);

  ask(text);

  expect(mockAsk).not.toHaveBeenCalled();
  expect(screen.getByRole("alert")).toHaveTextContent("Escribe una pregunta.");
  expect(field()).toHaveAttribute("aria-invalid", "true");
  expect(field()).toHaveFocus();
  type("ya hay algo");
  expect(screen.queryByRole("alert")).toBeNull();
});

test("the box has a label and accepts at most what the API accepts", () => {
  render(<KnowledgePage />);

  expect(field().maxLength).toBe(2000);
  type("hola");
  expect(screen.getByText(/4 \/ 2000 caracteres/)).toBeInTheDocument();
});

test("what the model writes is shown as text, never run as HTML", async () => {
  mockAsk.mockResolvedValue('<img src=x onerror="alert(1)"><b>negrita</b>');
  const { container } = render(<KnowledgePage />);

  ask("pregunta ficticia");

  await screen.findByRole("heading", { name: "Respuesta" });
  expect(screen.getByTestId("knowledge-answer").textContent).toContain("<b>negrita</b>");
  expect(container.querySelector("img, b")).toBeNull();
});

test("leaving the page cancels the waiting call and nothing is updated afterwards", async () => {
  const errors = jest.spyOn(console, "error").mockImplementation(() => {});
  const call = pending();
  const { unmount } = render(<KnowledgePage />);
  ask("pregunta ficticia");
  const signal = mockAsk.mock.calls[0][1] as AbortSignal;

  unmount();

  expect(signal.aborted).toBe(true);
  await call.reject(new ApiError("x", 0));
  expect(errors).not.toHaveBeenCalled();
  errors.mockRestore();
});

// ---------------------------------------------------------------- light and dark

const theme = (container: HTMLElement) => container.querySelector("[data-theme]")!;

function systemPrefersLight(light: boolean) {
  window.matchMedia = jest.fn().mockImplementation((query: string) => ({ matches: light && query.includes("light"), media: query })) as unknown as typeof window.matchMedia;
}

test.each([
  [true, "light"],
  [false, "dark"],
])("without a saved choice it follows the system (prefers light: %s)", async (light, expected) => {
  systemPrefersLight(light);

  const { container } = render(<KnowledgePage />);

  await waitFor(() => expect(theme(container)).toHaveAttribute("data-theme", expected));
  expect(theme(container).classList.contains("dark")).toBe(expected === "dark");
});

test("the button switches both ways and the choice is remembered, over the system's", async () => {
  systemPrefersLight(false);
  const { container, unmount } = render(<KnowledgePage />);

  fireEvent.click(screen.getByRole("button", { name: "Modo claro" }));
  expect(theme(container)).toHaveAttribute("data-theme", "light");
  expect(window.localStorage.getItem(THEME_KEY)).toBe("light");
  unmount();

  const again = render(<KnowledgePage />);
  await waitFor(() => expect(theme(again.container)).toHaveAttribute("data-theme", "light"));
  fireEvent.click(screen.getByRole("button", { name: "Modo oscuro" }));
  expect(theme(again.container).classList.contains("dark")).toBe(true);
});

test("with the storage blocked the button still works", () => {
  systemPrefersLight(false);
  const blocked = jest.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
    throw new Error("blocked");
  });
  const { container } = render(<KnowledgePage />);

  fireEvent.click(screen.getByRole("button", { name: "Modo claro" }));

  expect(theme(container)).toHaveAttribute("data-theme", "light");
  blocked.mockRestore();
});

test("every coloured surface and text of the screen has its dark and its light style", async () => {
  mockAsk.mockResolvedValue("ok");
  const { container } = render(<KnowledgePage />);
  ask("pregunta ficticia");
  await screen.findByRole("heading", { name: "Respuesta" });

  const missing = Array.from(container.querySelectorAll<HTMLElement>("[class]"))
    .map((element) => element.getAttribute("class")!.split(/\s+/))
    .filter((classes) => classes.some((c) => /^(bg|border|text)-(white|slate|cyan|rose)(-|$|\/)/.test(c)))
    .filter((classes) => !classes.some((c) => c.startsWith("dark:")));

  expect(missing).toEqual([]);
});
