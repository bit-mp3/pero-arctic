# Проверки Arctic

Все команды выполняются из корня репозитория после [подготовки среды](../guides/BUILD.md). Пользователям установленной программы эти файлы не нужны.

| Что проверить | Команда |
| --- | --- |
| Основные сценарии, включая подготовку печати | `python check.py` |
| Сервер, формулы, импорт и файлы | `python -m unittest discover -s tests/backend` |
| Логику редактора в Node.js 22 | `node --test "tests/test_*.js"` |
| Готовую сборку Windows | `python tests/test_frozen.py dist/Pero-Rust/Pero-Rust.exe` |

## Редактор в браузере

1. Выполните `python tests/serve_page_test.py`. Тестовый сервер работает на порту 8894 с временным профилем и отключённым доступом к плоттеру.
2. Откройте второй терминал с Python, Playwright и Microsoft Edge. Выполните `python tests/test_word_flow_ui.py` для проверки Word или `python tests/test_large_document_ui.py --verify` для замера открытия документов и переходов между листами.
3. После проверки остановите сервер сочетанием Ctrl+C.

[Подробная инструкция по проверкам](../guides/TESTING.md) · [Как измерить время открытия](../guides/BUILD.md#замер-скорости-на-больших-документах)
