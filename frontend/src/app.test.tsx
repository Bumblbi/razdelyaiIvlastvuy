import { afterEach, expect, it, vi } from "vitest";
import { cleanup, fireEvent, render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { api, validBlock } from "./api";
import { History } from "./History";
import { Account } from "./Account";
import Simulator from "./Simulator";
afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});
it("требует 16 байт и каноническое дополнение", () => {
  expect(validBlock("AB".repeat(16), "HEX")).toBe(true);
  expect(validBlock("00".repeat(15), "HEX")).toBe(false);
  expect(validBlock(btoa("a".repeat(16)), "Base64")).toBe(true);
  expect(validBlock(btoa("a".repeat(16)).slice(0, -2), "Base64")).toBe(false);
});
it("передаёт cookie и заголовок записи, показывает сообщение API", async () => {
  const fetch = vi
    .fn()
    .mockResolvedValue(
      new Response(JSON.stringify({ message: "Нет доступа" }), { status: 403 }),
    );
  vi.stubGlobal("fetch", fetch);
  await expect(api("/analysis", "POST", {})).rejects.toThrow("Нет доступа");
  expect(fetch.mock.calls[0][1]).toMatchObject({
    credentials: "include",
    headers: { "X-CSRF-Protection": "1" },
  });
});
it("перестраивает схему и закрывает практику для гостя", () => {
  render(
    <MemoryRouter>
      <Simulator signed={false} />
    </MemoryRouter>,
  );
  fireEvent.click(screen.getByLabelText("8"));
  expect(screen.getByText("Группа 1 · 1/8 пространства ключей")).toBeTruthy();
  fireEvent.change(screen.getByLabelText("Режим"), {
    target: { value: "practical" },
  });
  expect(
    screen.getByRole("link", { name: /Войдите/ }).getAttribute("href"),
  ).toBe("/login");
});
it("выводит запись со ссылкой на решение", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(
      Response.json({
        items: [
          {
            id: "one",
            created_at: "2026-12-15",
            rounds: 4,
            groups: 2,
            mode: "theoretical",
            status: "completed",
          },
        ],
        total: 1,
      }),
    ),
  );
  render(
    <MemoryRouter>
      <History />
    </MemoryRouter>,
  );
  expect((await screen.findByRole("link")).getAttribute("href")).toBe(
    "/history/one",
  );
});
it("не отмечает согласие заранее", async () => {
  vi.stubGlobal(
    "fetch",
    vi.fn().mockResolvedValue(Response.json({ text: "Текст", version: "1" })),
  );
  render(
    <MemoryRouter>
      <Account register update={() => {}} />
    </MemoryRouter>,
  );
  expect(
    ((await screen.findByRole("checkbox")) as HTMLInputElement).checked,
  ).toBe(false);
});
it("показывает восемь этапов ответа backend/app/analysis.py без округления и убирает устаревший результат", async () => {
  const data = (await import("./theory.fixture.json")).default;
  vi.stubGlobal("fetch", vi.fn().mockResolvedValue(Response.json(data)));
  render(
    <MemoryRouter>
      <Simulator signed={false} />
    </MemoryRouter>,
  );
  fireEvent.click(
    screen.getByRole("button", { name: "Выполнить криптоанализ" }),
  );
  await screen.findByText("Ход решения");
  expect(document.querySelectorAll("details")).toHaveLength(8);
  expect(screen.getByText(data.complexity.full_complexity)).toBeTruthy();
  fireEvent.click(screen.getByLabelText("2"));
  expect(screen.queryByText("Ход решения")).toBeNull();
});
