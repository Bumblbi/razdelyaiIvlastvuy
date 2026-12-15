# КриптоЛаб

## Общий запуск через Docker

Установите и запустите Docker Desktop с Linux-контейнерами. Node.js, Python и локальная установка зависимостей для этого способа не нужны.

Для новой локальной демонстрационной базы можно один раз скопировать `.env.example` в `.env`. В примере указан публичный ключ. Для обычной работы создайте собственный ключ из корня репозитория в PowerShell:

```powershell
if (-not (Test-Path -LiteralPath .env)) {
    $dbKeyBytes = New-Object byte[] 32
    $dbKeyRng = [System.Security.Cryptography.RandomNumberGenerator]::Create()
    try { $dbKeyRng.GetBytes($dbKeyBytes) } finally { $dbKeyRng.Dispose() }
    $dbKeyHex = [BitConverter]::ToString($dbKeyBytes).Replace('-', '').ToLowerInvariant()
    "DB_KEY=$dbKeyHex" | Set-Content -LiteralPath .env -Encoding ascii
}
```

Запустите приложение из того же каталога:

```powershell
docker compose up --build -d --wait
```

- Интерфейс — [http://localhost:5173](http://localhost:5173).
- Проверка сервера через Nginx — [http://localhost:5173/health](http://localhost:5173/health).
- Журналы — `docker compose logs -f`.
- Остановка — `docker compose down`. Шифрованная база останется в томе `lab-data`. Сохраните тот же `DB_KEY` для следующих запусков.

Если порт занят, задайте другой `WEB_PORT` в корневом `.env` и откройте соответствующий адрес. Этот Compose рассчитан на локальную работу по HTTP.

## Запуск фронтенда для разработки

С установленным Node.js 22.12+ выполните `npm.cmd ci` и `npm.cmd run dev` в каталоге `frontend`. При таком запуске `npm ci` создаёт локальный `node_modules`, а API запускается отдельно. См. инструкции для [фронтенда](frontend/README.md) и [бэкенда](backend/README.md).
