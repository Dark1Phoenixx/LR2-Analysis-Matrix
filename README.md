# Анализ матрицы — ЛР №1–3

Репозиторий продолжает учебный проект «Анализ матрицы». В ЛР №3 программа проверяет размерности, вычисляет значения `sin(i + j / 2)` для матрицы `n × m` и считает элементы, большие нуля.

## Запуск прежнего интерфейса ЛР №2

```bash
python src/main.py
```

## Запуск интеграции ЛР №3

```bash
python -m src.integration examples/request.json --output response.json
python -m unittest discover -s tests -v
```

Клиент передаёт запрос worker-процессу через JSON-файл. Протокол и mapping описаны в `docs/integration.md`; сценарии проверок — в `docs/integration_test.md`.

## CI/CD

GitHub Actions запускает Flake8, тесты и отчёт coverage при push и pull request. Для тега `v*` после успешного CI собирается ZIP-архив и создаётся GitHub Release.

## Лабораторная работа №4

Вариант 20, тестирование проекта по уровням 1–3. Команды и сценарии
описаны в [плане тестирования](docs/testing.md), показатели приведены
в [метриках](docs/testing_metrics.md). Workflow Matrix testing выполняет
Flake8, регрессионный набор и полный набор unittest с порогом покрытия 75%.

## ЛР №5 — MongoDB и веб-интерфейс

Вариант 20, сквозной проект «Анализ матрицы», уровень 3. Требуются
Python 3.11 или 3.12 и запущенная локальная MongoDB 7.0.

```bash
python -m pip install -r requirements-database.txt
python -m src.database_migrations --seed
python -m src.database_web
```

Интерфейс: <http://127.0.0.1:5000/>. Swagger UI: <http://127.0.0.1:5000/swagger/>.
Подключение по умолчанию: mongodb://127.0.0.1:27017, база matrix_lab.
Переменные MONGO_URI и MONGO_DB переопределяют эти настройки.
Для локального запуска MongoDB в Docker можно использовать
`docker run --name matrix-mongo -d -p 127.0.0.1:27017:27017 -v matrix-mongo-data:/data/db mongo:7.0.24`.

```bash
export MONGO_TEST_URI=mongodb://127.0.0.1:27017
python -m unittest discover -s tests -v
```

- [Схема, API и миграции](docs/database.md)
- [Протокол испытаний](docs/database_test.md)
- [Сравнение СУБД](docs/database_comparison.md)
- [Ревью кода](docs/database_review.md)
