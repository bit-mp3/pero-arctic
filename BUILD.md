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
& $python check.py
& $python -m PyInstaller --distpath dist --workpath build Pero.spec
& $python test_frozen.py .\dist\Pero-Rust\Pero-Rust.exe
```

Дождитесь успешного завершения каждой команды. Нативный тест дважды открывает скрытое окно с временным профилем. Соединения с реальным устройством отключены.

Для ручной проверки интерфейса без реального устройства запустите `& $python serve_page_test.py` и откройте `http://127.0.0.1:8894/`. Сервер разработки слушает только локальный адрес. Завершите его через Ctrl+C. Обычный запуск `& $python source/desktop_launcher.py` использует основной профиль этой редакции программы.

## Упаковка

Создайте новый каталог выпуска. Упаковщик не перезаписывает готовый ZIP. Не используйте приложение с личным профилем как источник сборки.

```powershell
& $python tools/package.py --app-dir .\dist\Pero-Rust --output .\release
.\installer\build.ps1 -Package .\release\Pero-Arctic-Windows-x64.zip -Output .\release\Pero-Arctic-Setup.exe -Version '1.8.76.111'
& $python tools/package.py --checksums --output .\release
.\installer\tests\check.ps1 -Package .\release\Pero-Arctic-Windows-x64.zip -OutputDirectory .\setup-tests
```

В установщик зашиваются версия, размер и SHA-256 собранного архива. Проверьте согласованность версии в `version_info.txt`, параметре `-Version` и теге выпуска. При изменении ZIP заново соберите установщик и суммы. Для публикации под другим именем измените адрес в `installer/Package.cs`, ссылки в документации и на сайте. Подробности и команды проверки приведены в [инструкции установщика](installer/README.md).

## Страница программы

```powershell
& $python tools/build_demo.py
& $python -m http.server 8896 --bind 127.0.0.1 --directory docs
```

Страница работает без серверной обработки. Генератор берёт из коллекции только знаки для браузерной пробы. Для GitHub Pages используется каталог `docs` ветки `main`. После проверки остановите сервер через Ctrl+C.
