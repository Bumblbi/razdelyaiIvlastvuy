import { Link, useNavigate } from "react-router-dom";
import { api, type User, type Policy } from "./api";
import { useResource, useAction } from "./hooks";
import s from "./ui.module.css";
export function Privacy({ consent = false }) {
  const { data, error } = useResource<Policy>("/privacy");
  if (!data) return <p role="alert">{error || "Загрузка политики…"}</p>;
  return (
    <>
      <h2>Политика обработки данных · {data.version}</h2>
      <p style={{ whiteSpace: "pre-line" }}>{data.text}</p>
      {consent && (
        <>
          <input type="hidden" name="consent_version" value={data.version} />
          <label>
            <input required type="checkbox" name="consent" /> Принимаю условия
            обработки данных
          </label>
        </>
      )}
    </>
  );
}
export function Account({
  register = false,
  user,
  update,
}: {
  register?: boolean;
  user?: User;
  update: (value: User | null) => void;
}) {
  const navigate = useNavigate(),
    { run, busy, error } = useAction();
  function exit() {
    update(null);
    navigate("/login");
  }
  return (
    <form
      className={s.narrow}
      onSubmit={(e) => {
        e.preventDefault();
        const values = Object.fromEntries(new FormData(e.currentTarget));
        run(async () => {
          if (register && !values.consent_version)
            throw Error("Дождитесь загрузки политики.");
          if (user || register)
            if (
              values.password_confirmation !==
              (user ? values.new_password : values.password)
            )
              throw Error("Пароли не совпадают.");
          if (user) {
            await api("/users/me/password", "PATCH", values);
            exit();
            return;
          }
          const profile = await api<User>(
            register ? "/auth/register" : "/auth/login",
            "POST",
            register ? { ...values, consent: true } : values,
          );
          update(profile);
          navigate("/");
        });
      }}
    >
      <h1>{user ? user.username : register ? "Регистрация" : "Вход"}</h1>
      {user ? (
        <>
          <button
            type="button"
            disabled={busy}
            onClick={() =>
              run(async () => {
                await api("/auth/logout", "POST");
                exit();
              })
            }
          >
            Выйти
          </button>
          <h2>Смена пароля</h2>
          <label>
            Текущий пароль
            <input
              name="current_password"
              type="password"
              autoComplete="current-password"
              required
            />
          </label>
        </>
      ) : (
        <label>
          Логин
          <input
            name="username"
            required
            pattern="[a-zA-Z0-9_]{3,30}"
            title="3–30 латинских букв, цифр или знаков подчёркивания"
            autoComplete="username"
          />
        </label>
      )}
      <label>
        {user ? "Новый пароль" : "Пароль"}
        <input
          type="password"
          name={user ? "new_password" : "password"}
          required
          minLength={12}
          maxLength={128}
          placeholder="От 12 до 128 символов"
          autoComplete={user || register ? "new-password" : "current-password"}
        />
      </label>
      {(user || register) && (
        <label>
          Повторите пароль
          <input
            name="password_confirmation"
            required
            type="password"
            autoComplete="new-password"
          />
        </label>
      )}
      {register && <Privacy consent />}
      {error && <p role="alert">{error}</p>}
      <button className={s.primary} disabled={busy}>
        {user
          ? "Изменить пароль и выйти"
          : register
            ? "Создать аккаунт"
            : "Войти"}
      </button>
      {user ? (
        <button
          type="button"
          disabled={busy}
          onClick={() =>
            confirm("Безвозвратно удалить профиль и историю?") &&
            run(async () => {
              await api("/users/me", "DELETE");
              exit();
            })
          }
        >
          Удалить профиль
        </button>
      ) : (
        <Link to={register ? "/login" : "/register"}>
          {register ? "Уже есть аккаунт" : "Создать аккаунт"}
        </Link>
      )}
    </form>
  );
}
