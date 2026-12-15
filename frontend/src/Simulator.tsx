import { useState } from "react";
import { Link, useNavigate } from "react-router-dom";
import {
  api,
  validBlock,
  type Input,
  type Created,
  type Solution,
} from "./api";
import { useAction } from "./hooks";
import { Diagram, Results } from "./Diagram";
import s from "./ui.module.css";
const initial: Input = {
  mode: "theoretical",
  rounds: 4,
  groups: 4,
  encoding: "HEX",
  ciphertext: null,
};
export default function Simulator({ signed }: { signed: boolean }) {
  const [form, set] = useState(initial);
  const [answer, show] = useState<Solution>();
  const { run, error, busy } = useAction();
  const navigate = useNavigate();
  function update(patch: Partial<Input>) {
    set({ ...form, ...patch });
    show(undefined);
  }
  const practice = form.mode === "practical";
  const invalid =
    !!form.ciphertext && !validBlock(form.ciphertext, form.encoding);
  function submit() {
    if (invalid) return;
    run(async () => {
      if (signed) {
        const saved = await api<Created>("/analysis", "POST", form);
        navigate("/history/" + saved.id);
      } else if (!practice)
        show(await api<Solution>("/analysis/estimate", "POST", form));
    });
  }
  return (
    <>
      <small>ЛАБОРАТОРИЯ &nbsp; / &nbsp; AES-128</small>
      <h1>Разделяй и побеждай</h1>
      <p>
        Исследуйте, как распределяется работа между группами при анализе
        AES-128.
      </p>
      <div className={s.grid}>
        <form
          onSubmit={(e) => {
            e.preventDefault();
            submit();
          }}
        >
          <h2>Параметры анализа</h2>
          <fieldset disabled={busy}>
            <label>
              Режим
              <select
                value={form.mode}
                onChange={(e) => {
                  show(undefined);
                  set({
                    ...initial,
                    mode: e.target.value as Input["mode"],
                    unknown_bits: e.target.value === "practical" ? 8 : null,
                  });
                }}
              >
                <option value="theoretical">Теоретический</option>
                <option value="practical">Практический</option>
              </select>
            </label>
            <label>
              Количество раундов <output>{form.rounds}</output>
              <input
                type="range"
                min="1"
                max="9"
                value={form.rounds}
                onChange={(e) => update({ rounds: +e.target.value })}
              />
            </label>
            <div className={s.row}>
              <span>1</span>
              <span>9</span>
            </div>
            <fieldset>
              <legend>Количество групп</legend>
              <div className={s.choices}>
                {[2, 4, 8].map((n) => (
                  <label key={n}>
                    <input
                      type="radio"
                      name="groups"
                      checked={form.groups === n}
                      onChange={() => update({ groups: n })}
                    />
                    {n}
                  </label>
                ))}
              </div>
            </fieldset>
            <label>
              Формат блока
              <select
                value={form.encoding}
                onChange={(e) =>
                  update({ encoding: e.target.value as Input["encoding"] })
                }
              >
                <option>HEX</option>
                <option>Base64</option>
              </select>
            </label>
            <label>
              Шифротекст {practice ? "" : "(необязательно)"}
              <input
                value={form.ciphertext ?? ""}
                required={practice}
                placeholder={
                  form.encoding === "HEX"
                    ? "32 HEX-символа"
                    : "16 байт в Base64"
                }
                onChange={(e) => update({ ciphertext: e.target.value || null })}
              />
            </label>
            {invalid && (
              <div role="alert">
                Укажите блок из 16 байт в формате {form.encoding}.
              </div>
            )}
            {practice && (
              <>
                <label>
                  Открытый текст
                  <input
                    required
                    value={form.plaintext ?? ""}
                    onChange={(e) => update({ plaintext: e.target.value })}
                  />
                </label>
                <label>
                  Неизвестные биты
                  <select
                    value={form.unknown_bits ?? 8}
                    onChange={(e) => update({ unknown_bits: +e.target.value })}
                  >
                    {[8, 12, 16].map((n) => (
                      <option key={n}>{n}</option>
                    ))}
                  </select>
                </label>
                <label>
                  Шаблон учебного ключа
                  <input
                    required
                    pattern={
                      "[a-fA-F0-9]{" +
                      (32 - form.unknown_bits! / 4) +
                      "}(?:[?]{" +
                      form.unknown_bits! / 4 +
                      "}|0{" +
                      form.unknown_bits! / 4 +
                      "})"
                    }
                    placeholder="32 позиции HEX с ? в конце"
                    value={form.key_template ?? ""}
                    onChange={(e) => update({ key_template: e.target.value })}
                  />
                </label>
                {form.plaintext &&
                  !validBlock(form.plaintext, form.encoding) && (
                    <div role="alert">Проверьте формат открытого блока.</div>
                  )}
              </>
            )}
            <div className={s.row}>
              <button
                type="button"
                onClick={() =>
                  run(async () => {
                    const examples = await api<Input[]>("/analysis/examples");
                    const example = examples.find((x) => x.mode === form.mode)!;
                    set(
                      practice
                        ? example
                        : {
                            ...example,
                            ciphertext:
                              examples.find((x) => x.mode === "practical")
                                ?.ciphertext ?? null,
                          },
                    );
                    show(undefined);
                  })
                }
              >
                Загрузить пример
              </button>
              <button
                type="button"
                onClick={() => {
                  set(initial);
                  show(undefined);
                }}
              >
                Сбросить параметры
              </button>
            </div>
            <p>
              Используйте только учебные данные.{" "}
              {signed
                ? "Решение сохранится в истории."
                : "Гостевые расчёты не сохраняются."}
            </p>
            {practice && !signed ? (
              <Link to="/login">Войдите для запуска практики</Link>
            ) : (
              <button
                className={s.primary}
                disabled={
                  invalid ||
                  !!(
                    practice && !validBlock(form.plaintext ?? "", form.encoding)
                  )
                }
              >
                {busy ? "Загрузка…" : "Выполнить криптоанализ"}
              </button>
            )}
          </fieldset>
          {error && <div role="alert">{error}</div>}
        </form>
        <div>
          <Diagram
            key={form.groups}
            count={form.groups}
            progress={answer?.progress}
            width={answer?.complexity.keys_per_group}
          />
          {!answer && (
            <section>
              <h2>
                {practice ? "Учебный эксперимент" : "Теоретическая модель"}
              </h2>
              <p>
                {practice
                  ? "Сервер проверит до 65 536 вариантов учебного ключа."
                  : "Перебор не запускается. Сервер рассчитает нагрузку для пространства из 2¹²⁸ ключей и покажет восемь этапов решения."}
              </p>
              <Link to="/theory">Как работает метод →</Link>
            </section>
          )}
        </div>
      </div>
      {answer && <Results data={answer} />}
    </>
  );
}
