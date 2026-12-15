import { createRoot } from "react-dom/client";
import { useEffect, useState } from "react";
import {
  BrowserRouter,
  Link,
  NavLink,
  Navigate,
  Routes,
  Route,
  useLocation,
} from "react-router-dom";
import { api, type User } from "./api";
import { Account, Privacy } from "./Account";
import { History, Detail } from "./History";
import Simulator from "./Simulator";
import s from "./ui.module.css";
function App() {
  const [user, set] = useState<User | null>();
  const location = useLocation();
  useEffect(() => {
    let current = true;
    const expired = () => {
      current = false;
      set(null);
    };
    window.addEventListener("expired", expired);
    api<User>("/auth/me").then((u) => {
      if (current) set(u);
    }, expired);
    return () => {
      current = false;
      window.removeEventListener("expired", expired);
    };
  }, []);
  const login = <Navigate replace to="/login" />;
  return (
    <>
      <header>
        <nav>
          <Link to="/" className={s.logo}>
            <svg width="34" height="34" viewBox="0 0 32 32" aria-hidden="true">
              <path fill="#6145e9" d="M16 0 30 8v16l-14 8L2 24V8z" />
              <path
                fill="none"
                stroke="white"
                strokeWidth="2.5"
                d="m22 12-6-3.5L9 12v8l7 3.5 6-3.5M16 13v6"
              />
            </svg>
            КриптоЛаб
          </Link>
          <NavLink to="/">Симулятор</NavLink>
          <NavLink to="/theory">Теория</NavLink>
          <NavLink to="/history">История</NavLink>
          <NavLink to="/help">Справка</NavLink>
          <Link className={s.login} to={user ? "/profile" : "/login"}>
            {user?.username || "Войти"}
          </Link>
        </nav>
      </header>
      <main>
        {user === undefined ? (
          <p>Проверяем сессию…</p>
        ) : (
          <Routes>
            <Route path="/" element={<Simulator signed={!!user} />} />
            <Route
              path="/login"
              element={
                user ? (
                  <Navigate to="/profile" />
                ) : (
                  <Account key="login" update={set} />
                )
              }
            />
            <Route
              path="/register"
              element={
                user ? (
                  <Navigate to="/profile" />
                ) : (
                  <Account key="register" register update={set} />
                )
              }
            />
            <Route
              path="/profile"
              element={user ? <Account user={user} update={set} /> : login}
            />
            <Route path="/history" element={user ? <History /> : login} />
            <Route
              path="/history/:id"
              element={user ? <Detail key={location.pathname} /> : login}
            />
            <Route
              path="/privacy"
              element={
                <section>
                  <Privacy />
                </section>
              }
            />
            <Route
              path="/theory"
              element={
                <section className={s.narrow}>
                  <h1>Как устроен AES-128</h1>
                  <p>
                    Блок из 16 байт представляют как матрицу 4 × 4. Расписание
                    ключей разворачивает исходный 128-битный ключ в набор
                    раундовых ключей. Перед первым раундом блок складывают с
                    начальным ключом по XOR.
                  </p>
                  <h2>Один раунд</h2>
                  <p>
                    SubBytes заменяет каждый байт по таблице, ShiftRows
                    циклически сдвигает строки, MixColumns перемешивает байты
                    столбца. Затем AddRoundKey добавляет раундовый ключ по XOR.
                    В последнем раунде MixColumns пропускают.
                  </p>
                  <h2>Разделение работы</h2>
                  <p>
                    В стандартном AES-128 десять раундов. В учебной версии их от
                    одного до девяти. Длина ключа остаётся прежней. При r
                    раундах и N вариантах модель оценивает работу как r × N.
                    Каждая из k групп получает непересекающийся диапазон из N /
                    k вариантов.
                  </p>
                  <p>
                    Если четыре исполнителя работают одновременно, каждый
                    получает четверть работы. Суммарная сложность сохраняется.
                    Идеальное ускорение не учитывает подготовку ключей,
                    сравнение блоков и обмен данными. Для фактической оценки
                    нужны сопоставимые замеры.
                  </p>
                  <Link to="/">К симулятору →</Link>
                </section>
              }
            />
            <Route
              path="/help"
              element={
                <section className={s.narrow}>
                  <h1>Справка</h1>
                  <h2>Первый расчёт</h2>
                  <p>
                    Оставьте теоретический режим, выберите число раундов и
                    групп. Нажмите «Выполнить криптоанализ». На схеме выберите
                    группу, чтобы увидеть её диапазон. Раскройте этапы под
                    результатом для просмотра формул.
                  </p>
                  <h2>Учебная практика</h2>
                  <p>
                    Войдите, выберите практический режим и загрузите пример.
                    Блоки должны содержать по 16 байт. Формат HEX требует 32
                    символа, Base64 — стандартное дополнение. Шаблон ключа
                    всегда в HEX, последние 2, 3 или 4 позиции отмечаются
                    вопросительными знаками.
                  </p>
                  <h2>Сохранение</h2>
                  <p>
                    После входа решения сохраняются автоматически. В истории
                    можно открыть запись, повторить расчёт или скачать JSON. В
                    файле будут открытые учебные данные.
                  </p>
                  <Link to="/privacy">Политика обработки данных</Link>
                </section>
              }
            />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        )}
      </main>
    </>
  );
}
createRoot(document.getElementById("root")!).render(
  <BrowserRouter>
    <App />
  </BrowserRouter>,
);
