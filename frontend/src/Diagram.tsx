import { useState } from "react";
import type { Progress, Solution } from "./api";
import s from "./ui.module.css";
const colors = [
  "#9880ff",
  "#44dccb",
  "#ffb667",
  "#f687af",
  "#67bfff",
  "#c8eb77",
  "#f59470",
  "#c996ff",
];
function Cube({
  x,
  y,
  size,
  color,
}: {
  x: number;
  y: number;
  size: number;
  color: string;
}) {
  return (
    <g transform={`translate(${x} ${y}) scale(${size})`} fill={color}>
      <path d="M0 -30 30 -15 30 18 0 34 -30 18 -30 -15Z" />
      <path fill="#fff" opacity=".29" d="M0 -30 30 -15 0 1 -30 -15Z" />
      <path fill="#101333" opacity=".32" d="M0 1 30 -15 30 18 0 34Z" />
      <path
        d="M-15 -22 15 -7V26M15 -22 -15 -7V26M-30 2 0 18 30 2"
        stroke="#151634"
        opacity=".45"
        fill="none"
      />
    </g>
  );
}
export function Diagram({
  count,
  progress,
  width,
}: {
  count: number;
  progress?: Progress;
  width?: string;
}) {
  const [active, set] = useState(0);
  const group = progress?.groups[active];
  const cols = Math.min(4, count);
  return (
    <section className={s.dark}>
      <div className={s.row}>
        <h2>Разделение на группы</h2>
        <small>
          {width ? "Результат" : progress ? "Выполнение" : "Предпросмотр"}
        </small>
      </div>
      <svg
        viewBox="0 0 520 230"
        role="img"
        aria-label={
          "Пространство ключей разделено на " + count + " равных групп"
        }
      >
        <defs>
          <pattern
            id="dots"
            width="15"
            height="15"
            patternUnits="userSpaceOnUse"
          >
            <circle cx="2" cy="2" r="1" fill="#ffffff20" />
          </pattern>
        </defs>
        <rect width="520" height="230" fill="url(#dots)" />
        <Cube x={78} y={109} size={1.85} color="#896aff" />
        <text x="78" y="199">
          AES-128
        </text>
        <path
          d="M151 110h52m-9 -8 9 8-9 8"
          stroke="#bdb7ef"
          strokeWidth="2"
          fill="none"
        />
        {Array.from({ length: count }, (_, i) => {
          const x = 225 + (((i % cols) + 0.5) * 280) / cols,
            y = count === 8 ? 50 + 110 * Math.floor(i / cols) : 102;
          return (
            <g
              key={i}
              className={s.cube}
              onClick={() => set(i)}
              style={{ animationDelay: i * 55 + "ms" }}
            >
              <Cube
                x={x}
                y={y}
                size={cols === 2 ? 1.38 : 0.92}
                color={colors[i]}
              />
              <text x={x} y={y + (cols === 2 ? 70 : 52)}>
                {progress?.groups[i]?.matched ? "✓ " : ""}Г{i + 1}
              </text>
            </g>
          );
        })}
      </svg>
      <div className={s.tabs}>
        {colors.slice(0, count).map((color, i) => (
          <button
            type="button"
            key={i}
            style={{ borderColor: color }}
            aria-pressed={i === active}
            onClick={() => set(i)}
          >
            Г{i + 1}
          </button>
        ))}
      </div>
      <p>
        Группа {active + 1} ·{" "}
        {width ? width + " вариантов" : "1/" + count + " пространства ключей"}
      </p>
      {group && (
        <>
          <code>
            [{group.start}, {group.end_exclusive})
          </code>
          {group.percent != null && (
            <progress
              aria-label="Прогресс группы"
              max="100"
              value={group.percent}
            />
          )}
        </>
      )}
    </section>
  );
}
export function Results({ data }: { data: Solution }) {
  const c = data.complexity,
    r = data.result;
  return (
    <section>
      <h2>
        Результат · {data.input.rounds} раунд. / {data.input.groups} гр.
      </h2>
      <p>
        {data.input.mode === "theoretical"
          ? "Теоретическая оценка без перебора"
          : r.executed
            ? `Проверено: ${r.checked_keys} · ${r.execution_time_ms} мс`
            : "Проверка не выполнена"}
      </p>
      {data.input.mode === "practical" && (
        <p>
          {data.status !== "completed"
            ? "Поиск не завершён"
            : r.candidates.join(", ") ||
              "Ключ не найден в заданном пространстве поиска"}
        </p>
      )}
      <dl>
        {Object.entries({
          "Общая работа": c.full_complexity,
          "Работа группы": c.group_complexity,
          "Идеальное ускорение": c.ideal_speedup + "×",
        }).map(([k, v]) => (
          <div key={k}>
            <dt>{k}</dt>
            <dd>{v}</dd>
          </div>
        ))}
      </dl>
      <h2>Ход решения</h2>
      {data.steps.map((step) => (
        <details key={step.number}>
          <summary>
            {step.number}. {step.title}
          </summary>
          <p>{step.description}</p>
          <code>{step.formula}</code>
          <p>{step.result}</p>
        </details>
      ))}
    </section>
  );
}
