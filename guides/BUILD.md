# Сборка для Windows x64

Для обычной установки достаточно [готового EXE](https://github.com/bit-mp3/pero-arctic/releases/latest/download/Pero-Arctic-Setup.exe). Дальнейшие команды предназначены для разработки.

## Состав проекта

| Каталог | Назначение |
| --- | --- |
| `source/desktop_launcher.py` | Вход в настольное приложение, WebView2 и локальный профиль |
| `source/app.py` | Локальный API и компоновка листов |
| `source/static/` | HTML, CSS, JavaScript и автономная мастерская |
| `source/fonts/` | Десять пронумерованных наборов штрихов |
| `source/gcode_engine.py`, `source/serial_engine.py` | Подготовка задания и обмен с контроллером |
| `rust/` | Нативные преобразования штрихов и реализация для сравнительных тестов |
| `installer/` | Установщик на C# и изолированные проверки |
| `tests/` | Тесты редактора, проверки сервера в `tests/backend/` и локальный тестовый сервер |
| `guides/` | Инструкции для пользователей и разработчиков |
| `docs/` | Статическая страница загрузки и проба почерка |

## Подготовка

Выпуск проверен на Windows x64 с CPython 3.10.11, pip 23.0.1, setuptools 65.5.0, Rust 1.100.0 и PowerShell 7. Для запуска окна нужен WebView2 Runtime. Для сборки установщика нужен компилятор C# из .NET Framework 4.x. Для Rust используйте среду Windows x64 с соответствующим линковщиком.

Клонируйте репозиторий в отдельный каталог. Все команды ниже выполняются в PowerShell в корне этого каталога.

```powershell
py -3.10 -m venv .venv
$python = (Resolve-Path .\.venv\Scripts\python.exe).Path
& $python -m pip install --require-hashes --no-build-isolation -r requirements-windows.txt
& $python -m pip check
```

Список ориентирован на CPython 3.10 x64 под Windows. В нём зафиксированы версии и SHA-256 дистрибутивов. Пакет proxy-tools распространяется как архив исходников. Остальные пакеты устанавливаются из колёс.

## Нативный модуль

У библиотеки нет внешних зависимостей Rust. При использовании Cargo выполните следующие команды.

```powershell
cargo test --manifest-path rust/Cargo.toml
cargo build --manifest-path rust/Cargo.toml --release
Copy-Item -LiteralPath .\rust\target\release\pero_trajectory.dll -Destination .\source\pero_trajectory.dll
```

Эквивалентный маршрут сборки выпуска использует rustc для Windows GNU x64 и встроенные средства линковки.

```powershell
rustc --edition=2021 --test rust/src/lib.rs -C opt-level=2 -C link-self-contained=yes -o trajectory-tests.exe
.\trajectory-tests.exe
rustc --edition=2021 --crate-name pero_trajectory --crate-type cdylib rust/src/lib.rs -C opt-level=3 -C codegen-units=1 -C lto=yes -C strip=symbols -C link-self-contained=yes --remap-path-prefix "$((Get-Location).Path)=." -o source/pero_trajectory.dll
```

## Проверки и сборка EXE

```powershell
& $python tools/sync_workshop.py --check
& $python check.py
& $python -m unittest discover -s tests/backend
& $python -m PyInstaller --distpath dist --workpath build Pero.spec
& $python tests/test_frozen.py .\dist\Pero-Rust\Pero-Rust.exe
```

Дождитесь успешного завершения каждой команды. Нативный тест дважды открывает скрытое окно с временным профилем. Соединения с реальным устройством отключены.

Для ручной проверки интерфейса без реального устройства запустите `& $python tests/serve_page_test.py` и откройте `http://127.0.0.1:8894/`. Сервер разработки слушает только локальный адрес. Завершите его через Ctrl+C. Обычный запуск `& $python source/desktop_launcher.py` использует основной профиль этой редакции программы.

### Замер скорости на больших документах

Оставьте `tests/serve_page_test.py` запущенным. Во втором окне PowerShell из корня проекта используйте Python с Playwright и установленный Microsoft Edge. Тест создаёт образцы проекта и Word в памяти, открывает их через интерфейс «Текст + почерк» и делает восемь переходов в каждом документе.

```powershell
python tests/test_large_document_ui.py --verify --cases short:312 project:260 word:260 compact:312
```

Для сравнения сборок добавьте `--save` с путём к новому JSON-файлу для каждого запуска. Используйте один и тот же набор образцов. Сначала сравните число страниц (`total`) и контрольные суммы (`hash`) для одинаковых страниц. Они учитывают строки, штрихи редактора, траектории и G-code. Затем сопоставьте время открытия (`open`) и медианы переходов (`turns`) в миллисекундах. Поле `visible` показывает время до отображения листа в обеих панелях, `ready` учитывает подготовку команд печати. Ключ `--verify` дополнительно проверяет быстрые переходы, сохранность активного задания и изображения на разных страницах. После замеров остановите сервер через Ctrl+C.

## Перевод интерфейса

Новые подписи и тексты добавляйте в `source/static/js/i18n_en.js`. У сообщений с переменными используйте одинаковые номера подстановок в исходной строке и переводе. Пример можно найти в `tests/test_interface_language_ui.py`. Данные документов и пользовательские названия оставляйте в исходном виде. Встроенный перевод работает локально. Для автономной мастерской обновите встроенные модули командой `python tools/sync_workshop.py`. Выбор интерфейса хранится в `ui-language.json`, алфавита в `alphabet.json`. Для установщика используется `installer/Language.cs`.

## Упаковка

Создайте новый каталог выпуска. Упаковщик не перезаписывает готовый ZIP. Не используйте приложение с личным профилем как источник сборки.

```powershell
& $python tools/package.py --app-dir .\dist\Pero-Rust --output .\release
.\installer\build.ps1 -Package .\release\Pero-Arctic-Windows-x64.zip -Output .\release\Pero-Arctic-Setup.exe -Version '1.2'
& $python tools/package.py --checksums --output .\release
.\installer\tests\check.ps1 -Package .\release\Pero-Arctic-Windows-x64.zip -OutputDirectory .\setup-tests
```

В установщик зашиваются версия, размер и SHA-256 собранного архива. Проверьте согласованность версии в `version_info.txt`, параметре `-Version` и теге выпуска. При изменении ZIP заново соберите установщик и суммы. Для публикации под другим именем измените адрес в `installer/Package.cs`, ссылки в документации и на сайте. Подробности и команды проверки приведены в [инструкции установщика](../installer/README.md).

## Уведомления о выпусках

1. Укажите один номер вида `1.0` или `1.0.1` в полях `FileVersion` и `ProductVersion` в `version_info.txt`, в `installer/build.ps1`, `installer/tests/check.ps1` и в `guides/START.txt` и `guides/START.en.txt`. Для числовых полей Windows `filevers` и `prodvers` дополните его справа нулями до четырёх чисел, например `(1,0,0,0)`. В тег GitHub эти нули не входят. Для следующей версии увеличьте номер, например с `1.0` до `1.0.1` или `1.1`. При замене библиотеки Rust обновите эталонный SHA-256 в `tools/compare_release.py`. Если менялись общие файлы конструктора, выполните `python tools/sync_workshop.py` до упаковки.
2. Соберите приложение и онлайн-установщик для одного тега, например `v1.2`. Подготовьте черновик GitHub Release. Добавьте в описание раздел «## Что нового» с короткими пунктами, начинающимися с дефиса. Для английского интерфейса добавьте раздел «## What's new» с английскими пунктами. Редактор покажет до четырёх пунктов для выбранного языка как обычный текст.
3. Приложите все пять файлов выпуска и проверьте контрольные суммы. Для уведомления обязательны полностью загруженные `Pero-Arctic-Setup.exe` и `Pero-Arctic-Windows-x64.zip` на том же теге. Только после проверки публикуйте стабильный выпуск с отметкой Latest. Одна отправка кода в main или тега уведомление не вызывает.
4. Открытая Windows-версия сверяет числовые компоненты тега с установленной версией через [GitHub Releases API](https://docs.github.com/en/rest/releases/releases#get-the-latest-release). Повторные запросы используют [ETag](https://docs.github.com/en/rest/using-the-rest-api/best-practices-for-using-the-rest-api). Состояние хранится в `updates.json` внутри профиля. При ошибке связи программа повторит попытку позже. При запуске с `--self-test` сети и внешней навигации нет.
5. Для будущих выпусков проверяйте обновление из версии 1.0 или более новой через «Обновления» и «Проверить сейчас». Загрузка открывает системный браузер с адресом EXE конкретного тега. Установщик запускает сам пользователь.

При переносе проекта в свой репозиторий поменяйте также `REPO` в `source/release_updates.py`, проверочные адреса в тестах и ссылки в документации. Служб Windows или отдельного сервера рассылки у приложения нет.

## Страница программы

```powershell
& $python tools/build_demo.py
& $python -m http.server 8896 --bind 127.0.0.1 --directory docs
```

Страница работает без серверной обработки. Генератор берёт из коллекции только знаки для браузерной пробы. Для GitHub Pages используется каталог `docs` ветки `main`. После проверки остановите сервер через Ctrl+C.
