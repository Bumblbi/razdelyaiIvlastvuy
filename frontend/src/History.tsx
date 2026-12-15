import { useEffect, useState } from "react";
import { Link, useNavigate, useParams } from "react-router-dom";
import {
  api,
  type Created,
  type Progress,
  type Row,
  type Solution,
} from "./api";
import { useResource, useAction } from "./hooks";
import { Diagram, Results } from "./Diagram";
import s from "./ui.module.css";
const labels: Record<string, string> = {
  pending: "В очереди",
  running: "Выполняется",
  completed: "Завершено",
  failed: "Ошибка",
  cancelled: "Отменено",
  timeout: "Время истекло",
};
export function History() {
  const [page, setPage] = useState(1),
    [mode, setMode] = useState(""),
    [sort, setSort] = useState("desc");
  const [rounds, setRounds] = useState(""),
    [status, setStatus] = useState("");
  const { data, error } = useResource<{ items: Row[]; total: number }>(
    "/history?page_size=10&page=" +
      page +
      "&sort=" +
      sort +
      (mode ? "&mode=" + mode : "") +
      (rounds ? "&rounds=" + rounds : "") +
      (status ? "&status=" + status : ""),
  );
  const action = useAction();
  return (
    <section>
      <h1>История</h1>
      <div className={s.row}>
        <label>
          Режим
          <select
            value={mode}
            onChange={(e) => {
              setMode(e.target.value);
              setPage(1);
            }}
          >
            <option value="">Все</option>
            <option value="theoretical">Теория</option>
            <option value="practical">Практика</option>
          </select>
        </label>
        <label>
          Раунды
          <select
            value={rounds}
            onChange={(e) => {
              setRounds(e.target.value);
              setPage(1);
            }}
          >
            <option value="">Все</option>
            {Array.from({ length: 9 }, (_, i) => (
              <option key={i}>{i + 1}</option>
            ))}
          </select>
        </label>
        <label>
          Статус
          <select
            value={status}
            onChange={(e) => {
              setStatus(e.target.value);
              setPage(1);
            }}
          >
            <option value="">Все</option>
            {Object.entries(labels).map(([v, t]) => (
              <option key={v} value={v}>
                {t}
              </option>
            ))}
          </select>
        </label>
        <button
          onClick={() => {
            setSort(sort === "desc" ? "asc" : "desc");
            setPage(1);
          }}
        >
          {sort === "desc" ? "Сначала новые ↓" : "Сначала старые ↑"}
        </button>
      </div>
      {error ? (
        <p role="alert">{error}</p>
      ) : !data ? (
        <p>Загрузка…</p>
      ) : !data.total ? (
        <p>Нет решений</p>
      ) : (
        <>
          {data.items.map((item) => (
            <Link className={s.item} key={item.id} to={"/history/" + item.id}>
              {new Date(item.created_at).toLocaleString("ru")} ·{" "}
              {item.mode === "theoretical" ? "Теория" : "Практика"} ·{" "}
              {item.rounds} раунд. / {item.groups} гр. · {labels[item.status]}
            </Link>
          ))}
          <div className={s.row}>
            <button disabled={page === 1} onClick={() => setPage(page - 1)}>
              Назад
            </button>
            {page}
            <button
              disabled={page * 10 >= data.total}
              onClick={() => setPage(page + 1)}
            >
              Далее
            </button>
          </div>
          <button
            disabled={action.busy}
            onClick={() =>
              confirm("Удалить все решения во всех режимах?") &&
              action.run(async () => {
                await api("/history", "DELETE");
                location.reload();
              })
            }
          >
            Очистить всю историю
          </button>
        </>
      )}
      {action.error && <p role="alert">{action.error}</p>}
    </section>
  );
}
export function Detail() {
  const { id } = useParams();
  const navigate = useNavigate();
  const [data, set] = useState<Solution>(),
    [snapshot, progress] = useState<Created & { progress: Progress }>();
  const [failure, fail] = useState("");
  const { busy, run, error } = useAction();
  const path = "/history/" + id;
  useEffect(() => {
    let current = true,
      timer: number;
    async function poll() {
      try {
        const status = await api<Created & { progress: Progress }>(
          "/analysis/" + id + "/status",
        );
        if (!current) return;
        progress(status);
        if (["pending", "running"].includes(status.status))
          timer = window.setTimeout(poll, 1200);
        else {
          const result = await api<Solution>(path);
          if (current) set(result);
        }
      } catch (e) {
        if (current) fail((e as Error).message);
      }
    }
    poll();
    return () => {
      current = false;
      clearTimeout(timer);
    };
  }, [id, path]);
  return (
    <>
      <Link to="/history">← История</Link>
      <h1 aria-live="polite">
        {snapshot ? labels[snapshot.status] : "Решение"}
      </h1>
      {failure ? (
        <p role="alert">{failure}</p>
      ) : !data ? (
        <section>
          {snapshot?.progress.percent != null ? (
            <progress
              max="100"
              value={snapshot.progress.percent}
              aria-label="Общий прогресс"
            />
          ) : (
            "Загрузка…"
          )}
          {snapshot?.progress.groups.length ? (
            <Diagram
              count={snapshot.progress.groups.length}
              progress={snapshot.progress}
              width={undefined}
            />
          ) : null}
          {snapshot && ["pending", "running"].includes(snapshot.status) && (
            <button
              disabled={busy}
              onClick={() =>
                run(async () => {
                  await api("/analysis/" + id + "/cancel", "POST");
                })
              }
            >
              Отменить
            </button>
          )}
        </section>
      ) : (
        <>
          <section className={s.row}>
            <button
              disabled={busy}
              onClick={() =>
                run(async () => {
                  const record = await api<Created>(path + "/repeat", "POST");
                  navigate("/history/" + record.id);
                })
              }
            >
              Повторить
            </button>
            <button
              disabled={busy}
              onClick={() =>
                run(async () => {
                  const file = await api(path + "/export");
                  const a = document.createElement("a");
                  a.href = URL.createObjectURL(
                    new Blob([JSON.stringify(file, null, 2)], {
                      type: "application/json",
                    }),
                  );
                  a.download = "cryptolab-" + id + ".json";
                  a.click();
                  setTimeout(() => URL.revokeObjectURL(a.href), 1000);
                })
              }
            >
              Экспорт JSON
            </button>
            <button
              disabled={busy}
              onClick={() =>
                confirm("Удалить решение?") &&
                run(async () => {
                  await api(path, "DELETE");
                  navigate("/history");
                })
              }
            >
              Удалить
            </button>
          </section>
          <Diagram
            count={data.input.groups}
            width={data.complexity.keys_per_group}
            progress={data.progress}
          />
          <section>
            <h2>Исходные данные · {data.input.encoding}</h2>
            <p>Шифротекст: {data.input.ciphertext || "не задан"}</p>
            {data.input.mode === "practical" && (
              <>
                <p>Открытый текст: {data.input.plaintext}</p>
                <p>
                  Шаблон: {data.input.key_template} · неизвестных бит:{" "}
                  {data.input.unknown_bits}
                </p>
              </>
            )}
          </section>
          <Results data={data} />
        </>
      )}
      {error && <p role="alert">{error}</p>}
    </>
  );
}
