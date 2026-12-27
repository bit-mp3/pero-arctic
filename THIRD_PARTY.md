# Компоненты и права

Исходный код «Перо Arctic» опубликован для ознакомления. Общая лицензия на код проекта владельцем не назначена. У сторонних компонентов свои условия. Их тексты входят в комплект программы.

## Почерки и интерфейс

* Для автономного каталога использованы исходные файлы Caveat, Neucha, Pangolin, Shantell Sans, Playpen Sans, Yomogi, Klee One, Great Vibes, Marck Script и Bad Script из [Google Fonts](https://github.com/google/fonts/tree/ba5b6e57f9ba58c967fbe54dafb5eaa12fcc77c9/ofl). Лицензия SIL Open Font License 1.1. Уведомления и оригиналы находятся в `_internal/static/ofl`, контрольные суммы записаны в manifest.json.

* Авторские почерки с номерами от 1 до 5 предоставил владелец проекта. В файлах остались геометрия, варианты символов и параметры соединений.
* В почерках с номерами от 6 до 10 сохранена атрибуция исходной коллекции KX-02. Отдельная лицензия на эти данные в комплекте отсутствует. Перед самостоятельным распространением проверьте разрешение правообладателей.
* Для интерфейса и сайта используется Golos Text. Условия SIL Open Font License 1.1 находятся в `source/static/fonts/GolosText-OFL.txt`. В Windows-версии путь начинается с `_internal/static/`.
* Палитру интерфейса рассчитывает [Material Color Utilities](https://github.com/material-foundation/material-color-utilities). Текст Apache License 2.0 находится в `source/static/vendor/material-color-utilities/LICENSE`.

## Сборка для Windows

Версии и хэши пакетов Python записаны в `requirements-windows.txt`. При сборке `tools/package.py` помещает уведомления и лицензии из установленных пакетов в каталог `licenses` внутри ZIP. Туда также входят лицензии Python, pySerial, Rust, компонентов Microsoft WebView2, а также шрифтов DejaVu и STIX из Matplotlib.

| Компонент | Назначение | Источник |
| --- | --- | --- |
| CPython, PyInstaller | Интерпретатор и упаковка приложения | [Python](https://www.python.org/), [PyInstaller](https://pyinstaller.org/) |
| aiohttp, pywebview, pythonnet | Локальный сервер, окно и интеграция с Windows | [aiohttp](https://github.com/aio-libs/aiohttp), [pywebview](https://github.com/r0x0r/pywebview), [pythonnet](https://github.com/pythonnet/pythonnet) |
| Microsoft WebView2 SDK | Встраивание редактора через системную среду WebView2 | [SDK 1.0.3856.49](https://www.nuget.org/packages/Microsoft.Web.WebView2/1.0.3856.49) |
| pySerial 3.5 | Последовательный порт | [Лицензия](https://github.com/pyserial/pyserial/blob/v3.5/LICENSE.txt) |
| Rust | Стандартная библиотека нативного модуля | [Rust 1.100.0](https://github.com/rust-lang/rust/tree/1.100.0) |
| Pillow, OpenCV, NumPy, Matplotlib, pypdf | Изображения, вычисления и документы | [Pillow](https://github.com/python-pillow/Pillow), [OpenCV](https://github.com/opencv/opencv-python), [NumPy](https://github.com/numpy/numpy), [Matplotlib](https://github.com/matplotlib/matplotlib), [pypdf](https://github.com/py-pdf/pypdf) |

WebView2 Runtime устанавливается отдельно через Microsoft при необходимости. Сервисы OpenAI доступны по собственному ключу пользователя и не входят в дистрибутив.
