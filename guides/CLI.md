# Пакетный экспорт Arctic

В Arctic 1.2 есть отдельные справки по [Markdown](MARKDOWN.md), [стилям](STYLES.md) и [сравнению траекторий](CAPTURE.md). В JSON профиля `swap_xy` меняет оси местами, `first_point` задаёт начало на первом штрихе. Оба флага по умолчанию выключены. При первом штрихе возможны отрицательные координаты, программа проверяет пределы хода.

Режим `marlin_e` доступен только для экспорта в файл. Нужен отдельный привод пера с заданным в JSON знаковым ходом `e_drop` от 0,1 до 5 мм по модулю и явный флаг `--e-pen-raised`. Этот профиль нельзя применять к экструдеру.

Arctic 1.2 includes [Markdown](MARKDOWN.md), [writing styles](STYLES.md) and [trajectory comparisons](CAPTURE.md). Set `swap_xy` or `first_point` in the profile to exchange axes or move the origin to the first stroke. The file-only `marlin_e` profile requires a dedicated raised pen drive, a signed `e_drop` magnitude from 0.1 to 5 mm and `--e-pen-raised`. Never use it with an extruder.

[English](#arctic-offline-cli) · [На главную](../README.md)

За один запуск можно получить рукописный PDF, файлы траекторий для каждой страницы и сводку в JSON. Экспорт, анализ, подготовка траектории, преобразование почерков и поиск таблиц работают локально. Только `--send-plan` после подтверждения может начать движение. Отдельные команды `--esp-…` обращаются к карте ESP3D по сети без запуска печати.

## Быстрый старт

Из папки с установленным `Pero-Rust.exe` запустите PowerShell. Первый пример проверяет документ и сохраняет только отчёт. Ключ `-Wait` позволяет дождаться завершения оконной программы.

```powershell
$job = Start-Process -FilePath '.\Pero-Rust.exe' -WindowStyle Hidden -Wait -PassThru -ArgumentList '--studio-cli "Конспект 1.docx" --analyze --report check.json'
$job.ExitCode
Get-Content -Raw -Encoding utf8 .\check.json | ConvertFrom-Json
```

Следующая команда сохранит страницы 1, 3 и 4 в одном PDF и создаст отдельный G-code для каждой заполненной страницы. Перед использованием машинных файлов проверьте настройки вашего оборудования.

```powershell
Start-Process -FilePath '.\Pero-Rust.exe' -WindowStyle Hidden -Wait -ArgumentList '--studio-cli notes.kxplot --pages 1,3-4 --format pdf,gcode --out result --profile grbl_z --report result\pages.json'
```

Из исходников с [зависимостями проекта](BUILD.md) доступны те же команды без флага запуска. При наличии консоли команда также возвращает JSON в стандартный вывод.

```powershell
python source/studio_cli.py --help
python source/studio_cli.py --list-fonts --list-profiles
python source/studio_cli.py notes.md lesson.docx "drafts/*.txt" --font font_01 --size 5.5 --out sheets
python source/studio_cli.py table.xlsx --sheets 2 --pages 1-2 --format pdf --report pages.json
python source/studio_cli.py drawing.dxf --layers Dimensions,Outline --fit --paper 297x210 --margin 8
python source/studio_cli.py card.NC --gcode-mode arctic --gcode-z-up 0 --gcode-z-down 5 --format pdf
python source/studio_cli.py sample.tap --gcode-mode z --gcode-z-up 2 --gcode-z-down -0.5 --gcode-y up --analyze
python source/studio_cli.py photo.png --photo-style drawing --quality fine --paper A5
python source/studio_cli.py plot.pdf --page 2 --format gcode --travel-only --profile grbl_z
```

## Входные файлы

| Файлы | Как готовится лист |
| --- | --- |
| `.kxplot` | Сохраняются размер листа, поля, почерк, выравнивание, письмо по линиям, формулы, таблицы, рисунки и объекты редактора. Аппаратные настройки из документа игнорируются. Для отсутствующего почерка укажите `--font`. |
| `.txt`, `.md`, `.markdown` | UTF-8, UTF-16 с BOM или Windows-1251. Разрыв страницы задаёт символ FF (U+000C). Поддерживаются заголовки, цитаты, выделение и зачёркивание, подписи ссылок, блоки кода. Внешние картинки не загружаются. |
| `.docx` | По умолчанию текст, формулы, таблицы и рисунки следуют в порядке Word. Объекты размещаются по блокам. Ручные разрывы разделяют страницы. Нумерация после смены почерка может отличаться от оригинала. |
| `.xlsx`, `.ods`, `.csv`, `.tsv` | Таблицы подгоняются по рабочей ширине. Высокие таблицы продолжаются на следующем листе. `--sheets` выбирает исходные вкладки, `--pages` выбирает уже сформированные листы. |
| `.dxf`, `.svg`, `.pdf` | Векторные линии в исходном масштабе. Для скана используйте исходное фото. `--fit` вписывает чертёж целиком с сохранением пропорций. |
| `.gcode`, `.nc`, `.ngc`, `.tap` | Импортируется только поддерживаемая геометрия. Команды контроллера из источника не пересылаются. |
| `.png`, `.jpg`, `.jpeg`, `.webp`, `.bmp`, `.tif`, `.tiff` | Рисунок или фото автоматически вписывается в лист. Для многостраничного TIFF используется первый кадр. |

Можно передать несколько путей, каталог или маску имени файла. Каталоги читаются без вложенных папок. Порядок заданных страниц сохраняется. Повторные номера и одинаковые пути исключаются. До 100 входных файлов за запуск, до 250 выбранных страниц и 6 миллионов точек на документ. Для таблиц и векторных чертежей размер файла ограничен 16 МБ, для фото 24 МБ и 32 мегапикселями.

## Параметры

| Параметр | Действие |
| --- | --- |
| `--analyze` | Вычисляет траектории и время без записи PDF и машинных файлов. |
| `--word-layout flow` | Рисунки сохраняют размеры в мм в пределах рабочего поля. Текст обтекает плавающие картинки или уходит под них при риске пересечения. Таблицы продолжаются с шапкой. Список `documents[].pages[].blocks` показывает порядок, размеры и штрихи блоков. |
| `--word-layout separate` | Прежний режим. Текст располагается первым, затем таблицы и рисунки на отдельных листах. |
| `--out DIR`, `--format pdf,gcode` | Папка по умолчанию `arctic-output`. Без параметра формата создаётся только PDF. Для EBB используется `--format ebb` или `pdf,ebb`. |
| `--report FILE.json` | Подробный результат. Для оконного EXE без консоли по умолчанию создаётся `arctic-report.json` в папке вывода. |
| `--overwrite` | Разрешает заменять результаты и названный отчёт. Входные файлы, профиль и выбранный шрифт защищены. По умолчанию занятое имя результата получает суффикс, занятое имя явно заданного отчёта вызывает ошибку. |
| `--pages 2,4-6`, `--sheets 1,3` | Нумерация с единицы для каждого входного файла. По умолчанию `all`. При выходе за диапазон соответствующий документ пропускается с ошибкой. |
| `--font ID`, `--size MM`, `--line-spacing MM` | ID, точное имя или путь к JSON либо `.plotfont`. Размер соответствует опорной высоте прописной буквы. Явный интервал отключает привязку текста к линиям. |
| `--paper A4`, `--margin MM`, `--fit` | Для новых текстов по умолчанию A4 с полями 10 мм. Поддерживаются A3, A4, A5, Letter и размеры в мм, например `210x148`. Для векторов поля и формат применяются при `--fit`. |
| `--background MODE`, `--grid-step MM` | Фон PDF выбирается из `none`, `squared`, `lined`, `double`, `project`. Последний воспроизводит линейку или клетку проекта. Фон PDF не добавляет команд плоттеру. |
| `--pen 0.32`, `--color "#143f92"` | Толщина линии в мм и цвет чернил в PDF. |
| `--layers A,B`, `--no-labels` | Выбор слоёв в чертеже и отключение текстовых подписей. |
| `--gcode-mode auto` | Заголовок Arctic в начале файла включает разбор подъёмов пера, нажима и оси Y вниз. Без заголовка применяются обычные правила G-code с осью Y вверх. Режим `standard` игнорирует заголовок. |
| `--gcode-mode arctic --gcode-z-up 0 --gcode-z-down 5` | Для .NC без заголовка укажите подъём и касание из файла в мм. Допустимы оба направления хода и отрицательные значения. В режиме Arctic можно опустить оба уровня, если первой командой Z в файле записан подъём. |
| `--gcode-mode z --gcode-z-up 2 --gcode-z-down -0.5 --gcode-y up` | Для сторонних файлов задайте два разных уровня в мм. Касанием считается достижение указанного уровня или дальнейшее движение по Z в ту же сторону. Ось Y задаётся отдельно через `up`, `down` или `auto`. Эти параметры влияют только на чтение геометрии, настройки устройства сохраняются. |
| `--photo-style MODE`, `--quality LEVEL` | Режимы `auto`, `portrait`, `tone`, `lines`, `wave`, `drawing`, `details`. Качество `draft`, `balanced` или `fine`. |

## Профили и проверка траекторий

`--profile` принимает имя режима или путь к локальному JSON. Поддержаны `grbl_z`, `grbl_servo`, `grbl_valve`, `marlin_z`, `marlin_servo`, `marlin_e` и `ebb`. Для сервопривода задайте `--servo-up` и `--servo-down`, для EBB нужны `--steps-x` и `--steps-y`. Вариант `--travel-only` оставляет перо поднятым, но создаёт файл с движениями по XY. Для расчёта без машинных файлов используйте `--analyze`.

Пример локального профиля для проверки с поднятым пером. Значения предназначены для демонстрации формата. Подберите положения Z, направления осей и пределы хода по своему устройству.

```json
{
  "mode": "grbl_z",
  "dry": true,
  "feed": 900,
  "travel": 1500,
  "up": 0,
  "down": 5,
  "vertical": 500,
  "wait": 0,
  "xmin": 0,
  "ymin": 0,
  "xmax": 210,
  "ymax": 297,
  "return_home": false
}
```

- `feed`, `travel`, `vertical` задаются в мм/мин, `wait` в миллисекундах. Параметры `--feed`, `--travel`, `--wait` заменяют значения из файла.
- `high`, `low` задают положения сервопривода. `sx`, `sy` задают число шагов на мм для EBB. `corexy`, `flip_x`, `flip_y`, `return_home`, `dry` принимают логические значения. При обычном экспорте без `dry` и `--travel-only` формируются команды опускания пера.
- Начало координат листа находится в левом верхнем углу. По умолчанию X направлен вправо, Y вниз. GRBL использует абсолютные рабочие координаты. Marlin перемещается по XY относительно заданного начала, EBB получает приращения шагов. Лимиты по умолчанию соответствуют формату страницы. CLI не определяет реальный размер станка.
- Программа проверяет поля хода и отказывается выгружать траекторию за пределами листа или профиля. Проверяются до 80 000 штрихов и 550 000 точек машинного файла на лист. Пустая страница сохраняется внутри многостраничного PDF, для неё отдельный машинный файл не создаётся.

В `documents[].pages[]` доступны габариты, рамка чернил, ход по осям, пропущенные знаки, длина письма и перемещений, команды и примерная длительность в секундах. Учитываются скорости, паузы и известные подъёмы Z. Разгон, смена бумаги и начальная высота пера в оценку не входят. `summary` суммирует успешные документы. При ошибке одного файла обработка остальных продолжается. Код возврата 0 означает успех, 1 означает ошибку документа, 2 означает ошибку параметров или отчёта.

### Особенности Word

Ширина таблицы подгоняется по полям. Картинка внутри ячейки переносится сразу под таблицу. Вложенная таблица может превратиться в текст. Рисунок в середине абзаца занимает отдельный блок между частями текста. Абсолютная вертикальная позиция плавающего рисунка из Word заменяется местом привязки в тексте. Используется прямоугольное обтекание. Внешние ссылки не открываются. При наличии связей документа неиспользуемые картинки архива пропускаются. Для старого файла без связей доступные изображения помещаются в конец. Проверяйте `warnings` и PDF до переноса на бумагу.

## Таблицы с фото и из PDF

```powershell
python source/studio_cli.py sheet.png --detect-tables form.kxplot --paper A4
python source/studio_cli.py book.pdf --pages 2,5 --detect-tables measurements.xlsx
python source/studio_cli.py sheet.jpg --detect-tables cells.json --ocr-lang ru-RU --ocr-table 1
```

Изображение должно показывать весь лист, внешнюю рамку и разделители ячеек. Для фото укажите размер бумаги, по умолчанию A4. Для PDF берётся размер исходной страницы. Доступны `--pages` для страниц и `--sheets` для номеров найденных таблиц на каждой странице. Нумерация с единицы. Входной файл до 16 МиБ, фото до 24 мегапикселей, выбор до 64 страниц и суммарно до 64 таблиц.

- `.xlsx` открывается в Excel или Calc. Сохраняются объединённые ячейки.
- `.json` содержит модели таблиц, исходные номера страниц, координаты и размеры в мм.
- `.kxplot` открывается в Arctic для заполнения готового бланка. При печати выводится содержимое ячеек. Рамки остаются направляющими. Для проекта выберите страницы одинакового размера. Страницы без таблиц пропускаются.

Текстовый слой PDF читается автоматически. Для пустых ячеек на скане `--ocr-lang` включает локальное распознавание Windows при наличии языкового пакета. `--ocr-table` указывает одну таблицу на каждой выбранной странице, по умолчанию первую. Без OCR поля можно заполнить вручную. Проверьте числа, единицы измерения и объединения перед печатью.

## Перенос почерка

```powershell
python source/studio_cli.py --font font_01 --convert-font handwriting.svg
python source/studio_cli.py handwriting.svg --convert-font restored.plotfont --font-name "Мой почерк"
python source/studio_cli.py my-font.ttf --alphabet ru,en,digits,math --convert-font letters.json
python source/studio_cli.py letters.json --characters "АБВabc123" --convert-font sample.svg
```

Укажите один файл или один установленный почерк через `--font`. Список доступен по `--list-fonts`. Принимаются JSON, `.plotfont`, однолинейные SVG-шрифты, TTF, OTF и WOFF 1. Результат сохраняется в новый JSON, `.plotfont` или SVG. Откройте JSON в конструкторе. SVG можно посмотреть в браузере или импортировать в мастерскую. SVG Arctic хранит до 512 вариантов буквы, отдельные точки, соединения, ручные назначения в слове и подсказки для соседних букв. При наличии лицензии OFL в исходном почерке её полный текст и сведения об авторе сохраняются в блоке метаданных. Другие редакторы могут удалить поля Arctic. Оставьте исходный JSON и лицензии. Для GFont и StrokeFont доступно [отдельное окно обмена](FONT_EXCHANGE.md).

Контурный шрифт преобразуется в линии приближённо. Проверьте засечки и пересечения. Выбирайте файлы, на использование которых у вас есть права. По умолчанию для контурных шрифтов берутся `en,ru,digits,punct`, для однолинейных все доступные знаки. `--alphabet` принимает коды языков из каталога мастерской, например `uk,el,de,fr`, а также `digits`, `punct` и `math`. Для своего набора используйте `--characters`. Пределы составляют 1024 знака при построении линий из контура, 4096 для готовых векторных шрифтов, 500 000 точек в наборе и 8 МиБ для SVG. В отчёте `missing` перечисляет отсутствующие символы, `extra_variants` показывает число пропущенных повторных или сверхлимитных форм.

## Карта ESP3D

Применяются [правила карты ESP3D](ESP.md). Закройте Arctic и Precision. Нужна Windows, доверенная локальная сеть, свободная карта и точный частный IPv4 без порта. Параметр `--card-idle` подтверждает, что плоттер простаивает и только вы используете карту. Подставьте адрес собственного ESP3D вместо `DEVICE_IP`. Для всех утилит выбирайте новые имена файлов. `--overwrite` отключён.

```powershell
python source/studio_cli.py --esp-list --esp-host DEVICE_IP --card-idle --report directory.json
python source/studio_cli.py --esp-get PAGE12.NC --esp-host DEVICE_IP --card-idle --save-as local-copy.nc
```

Скачивание через [обработчик `/sd/` ESP3D 3.x](https://github.com/luc-github/ESP3D/blob/3.X/docs/Handlers.md#sd) доступно только для явно выбранного файла `.NC` до 4 МиБ из корня. Имя должно в точности совпадать с именем в списке. Допустимы 1-8 заглавных латинских букв и цифр до расширения, начиная с буквы. Служебные имена заблокированы. Команда сверяет каталог перед чтением и после него. Полученный текст не выполняется и не считается проверенной программой.

Для записи укажите новый файл на карте и профиль `grbl_z` с высотами `up`, `down`, четырьмя пределами XY и выключенным `return_home`. Первый шаг читает каталог и создаёт локальный план с PDF для проверки.

```powershell
python source/studio_cli.py drawing.svg --pages 1 --profile trial.json --esp-host DEVICE_IP --card-idle --esp-name PAGE13.NC --esp-prepare sd-plan.json --report sd-preview.json
```

Проверьте PDF, адрес, имя, границы хода и режим пера. Профиль `trial.json` из примера выше оставляет перо поднятым. Сверьте `sha256` отчёта с `Get-FileHash .\sd-plan.json -Algorithm SHA256`. Только после проверки замените `PLAN_SHA256` полным хешем плана в команде записи.

```powershell
python source/studio_cli.py --profile trial.json --esp-host DEVICE_IP --card-idle --esp-name PAGE13.NC --esp-put sd-plan.json --confirm-upload PLAN_SHA256 --report sd-receipt.json
```

План действует две минуты. Отправляется только заново проверенная траектория одного листа. До записи сверяются исходный список файлов, свободное место, полное имя и короткие имена FAT. После записи проверяются имя и размер по каталогу. ESP3D не резервирует имя атомарно, поэтому исключите параллельный доступ к карте. При обрыве связи проверьте, остался ли неполный файл. Повторной отправки, удаления и запуска нет.

## Отправка одного проверенного листа

Для любого вызова `--send-plan` требуется Windows. Закройте окна Arctic и Precision, даже если получатель находится на `127.0.0.1`. Отдельный процесс `--fake-grbl` оставьте запущенным. Пример рассчитан **только на виртуальный GRBL ниже**. Сохраните пример профиля выше как `trial.json`. В первом терминале запустите эмулятор на порту 9797. Во втором подготовьте лист со своим небольшим SVG.

```powershell
python source/studio_cli.py drawing.svg --fit --paper A4 --pages 1 --format pdf,gcode --profile trial.json --travel-only --tcp 127.0.0.1:9797 --origin-wco=12,-7,3 --prepare-send trial-plan.json --report preview.json
```

При подготовке соединения нет. Откройте PDF. Сверьте номер листа, положение пера, границы `bounds_mm`, пределы `limits_mm`, конечную точку `expected_end_mm`, адрес, профиль и `program_sha256` с файлом G-code. Сводка находится в `documents[0].motion_plan`. Команда `Get-FileHash .\trial-plan.json -Algorithm SHA256` должна показать тот же SHA-256, что и `motion_plan.sha256`. Только после проверки вручную замените `PLAN_SHA256` в следующей команде полным 64-значным хешем самого плана.

```powershell
python source/studio_cli.py --send-plan trial-plan.json --confirm-motion PLAN_SHA256 --profile trial.json --travel-only --tcp 127.0.0.1:9797 --origin-wco=12,-7,3 --report delivery.json --cancel-file stop.flag
```

- Один входной файл и один лист. План действует 5 минут и привязан к пути. При первой попытке создаётся файл `.used`. Автоматического повтора, разблокировки и возврата в ноль нет. Для нового запуска подготовьте новый план. `--overwrite` в обоих шагах отключён.
- Траектория заново проходит через генератор профиля. План содержит точки, а не произвольные команды. Менять настройки подачи, ориентации, подачи пера и пределы можно только в JSON профиля до подготовки. `return_home` должен быть выключен. Обязательны `xmin`, `ymin`, `xmax`, `ymax` относительно проверенного рабочего нуля. Для `grbl_z` укажите высоту поднятого пера `up`. В CLI при таком приводе возможен только `--travel-only`. Для печати по Z используйте основную панель приложения.
- `grbl_servo` и `grbl_valve` требуют `--pen-only` в обоих шагах. Подтверждайте это только для отдельного привода пера без шпинделя и лазера. Для пробы оставьте `--travel-only`, при печати укажите `--draw` и `"dry":false`. Во время пробы каретка движется, привод получает команду подъёма.
- Реальное устройство доступно только в Windows при закрытых окнах Arctic и Precision. Для USB вместо `--tcp` нужны `--device COMn --baud RATE` в обоих шагах. Укажите фактическое смещение `--origin-wco=X,Y,Z` по свежему статусу вашего GRBL в мм. Не переносите цифры эмулятора в рабочий профиль. Сверьте физический ход, ориентацию осей, положение бумаги и доступность остановки до подтверждения. Программная проверка не измеряет запас от края механики.
- Перед движением проверяются `Idle`, рабочий ноль XY, высота поднятого пера для Z, WCO и `Ov:100,100,100`. Запрос `$$` считывает единицы отчёта, режим лазера, размеры и предельные подачи. Прошивка должна сообщать эти данные. После движения проверяются `Idle` и конечные координаты.
- Ctrl+C или появление файла `stop.flag` отменяет задание. При отсутствии `--cancel-file` имя маркера равно пути отчёта с окончанием `.cancel`. Оконная сборка всегда пишет отчёт, код 130 означает отмену. Для остановки из другого PowerShell создайте маркер командой `New-Item -ItemType File -Path .\stop.flag`. После прерывания проверьте фактическое положение пера. При потере связи программная остановка может не дойти до контроллера.

## Виртуальный GRBL

Для проверки сетевого клиента без плоттера есть отдельный режим `--fake-grbl`. Он принимает **одно прямое соединение** на `127.0.0.1`, не открывает физический порт и никуда не пересылает команды. Для каждого нового сеанса запустите команду ещё раз с новым именем журнала.

```powershell
python source/studio_cli.py --fake-grbl --port 9797 --capture trace.json --report server.json --timeout 600 --speed-factor 10
```

Для установленного приложения из папки с EXE можно запустить стенд в фоне.

```powershell
$server = Start-Process -FilePath '.\Pero-Rust.exe' -WindowStyle Hidden -PassThru -ArgumentList '--studio-cli --fake-grbl --port 9797 --capture trace.json --report server.json --timeout 600 --speed-factor 10'
```

1. Дождитесь появления `"phase": "waiting"` в `trace.json`. Если указан `--port 0`, прочитайте в том же файле выбранный `port`.
2. В Arctic выберите прямое подключение GRBL по TCP к `127.0.0.1`. Укажите порт из журнала. Поле кода моста оставьте пустым. Для этой проверки в клиенте нужно выбрать именно адрес эмулятора.
3. Проверьте отправку, паузу и возобновление. По умолчанию начальная рабочая точка равна `0,0,0`, смещение WCO равно `12,-7,3`. Машинные координаты складываются из рабочих и смещения.
4. Отключите клиент. В `trace.json` появятся `commands` со строками сеанса и `events` с последними 4096 событиями. Поле `phase` показывает результат работы стенда, поле `state` показывает состояние виртуального контроллера. Сводка в `server.json` создаётся после завершения сеанса.

| Опция | Назначение |
| --- | --- |
| `--capture trace.json`, `--timeout 300` | Обязательный локальный журнал и общий лимит ожидания с начала запуска, от 1 до 3600 секунд. |
| `--fault alarm --fault-at 8` | Выбранная ошибка на восьмой непустой строке. Запросы статуса и управляющие байты в нумерацию не входят. Варианты `alarm`, `error`, `reset`, `disconnect`, `hold`, `silence`. |
| `--wco 12,-7,3`, `--wpos 0,0,0` | Задают стартовое смещение и рабочую точку. Если первое число отрицательное, пишите `--wco=-5,2,0`. |
| `--position-report mpos` | Статус выдаёт машинные координаты и WCO. Вариант `wpos` выдаёт рабочие координаты, `no-wco` скрывает смещение для проверки отказа клиента. |
| `--ov 100,100,100`, `--pins XY`, `--initial-state Alarm` | Проценты подачи, быстрого хода и шпинделя, активные входы и начальное состояние. По умолчанию все входы свободны, состояние `Idle`. |
| `--realtime`, `--speed-factor 10`, `--ack-delay 20` | По умолчанию движения мгновенные. Можно выбрать реальное время по заданной подаче или ускорить его в несколько раз. Задержка подтверждения задаётся отдельно в мс. |

Тестовый стенд поддерживает линейные перемещения, подъём Z, паузы, ручную подачу, проверку WCO и Ov, обнуление, сон и сброс. Модель не учитывает ускорение, люфт, механику пера и все возможные прошивки. Успех стенда при намеренном обрыве связи означает, что обрыв был воспроизведён. Сам клиент должен остановить задание.

## Arctic offline CLI

[Russian instructions](#пакетный-экспорт-arctic) · [English overview](../README.en.md)

Arctic can render handwriting, make a vector PDF, generate one motion file per nonempty page and estimate drawing time offline. Rendering, analysis, font conversion, table detection and motion planning do not contact a device. Only a separate confirmed `--send-plan` starts motion. Explicit ESP3D operations access an SD card over the network without starting a print.

From PowerShell inside the installed app directory, run the preflight first. The desktop executable has no console. Use `-Wait` and give each report a fresh filename.

```powershell
$job = Start-Process -FilePath '.\Pero-Rust.exe' -WindowStyle Hidden -Wait -PassThru -ArgumentList '--studio-cli "Lesson 1.docx" --analyze --report preflight.json'
$job.ExitCode
Get-Content -Raw -Encoding utf8 .\preflight.json | ConvertFrom-Json
```

To export files after checking paper dimensions, pen settings and travel limits, use the same executable.

```powershell
Start-Process -FilePath '.\Pero-Rust.exe' -WindowStyle Hidden -Wait -ArgumentList '--studio-cli notes.kxplot --pages 1,3-4 --profile grbl_z --format pdf,gcode --out result --report result\jobs.json'
```

Developers can substitute `python source/studio_cli.py` for `Pero-Rust.exe --studio-cli`. Use `--help`, `--list-fonts` and `--list-profiles` to discover available inputs. The source entry point prints a JSON report. With no console, a report is automatically saved in the output directory.

| Option | Behavior |
| --- | --- |
| Local file, directory or filename pattern | Up to 100 files, no recursive traversal. Use `--pages 1,3-5` for one-based selection per document and `--sheets 2,1` for Excel or Calc worksheets. |
| `--analyze`, `--report result.json` | Preflight only. Reports ink and travel distances, limits, missing glyphs, command count and estimated seconds. The estimate excludes acceleration, initial Z motion and paper changes. |
| `--format pdf,gcode`, `--out DIR` | One combined PDF per document and one program per nonempty page. Default is PDF in `arctic-output`. Existing files get numbered suffixes unless `--overwrite` is used. A named report must be new unless replacement is allowed. |
| `--font ID`, `--size MM`, `--line-spacing MM` | Use a handwriting ID, name or local JSON or `.plotfont` file. Explicit line spacing overrides saved guide snapping. |
| `--paper A4`, `--margin 10`, `--fit` | A3, A4, A5, Letter or custom millimeters such as `297x210`. Vector dimensions remain native unless `--fit` is set. |
| `--background MODE`, `--grid-step MM`, `--pen 0.32`, `--color "#143f92"` | PDF appearance only. Ruling choices are `none`, `lined`, `squared`, `double` and `project`. |
| `--layers A,B`, `--no-labels` | Select drawing layers or skip vector text labels. |
| `--gcode-mode auto` | A leading Arctic header enables pressure-aware stroke detection and Y down. Without the header, standard G-code uses Y up. Use `standard` to ignore the header. |
| `--gcode-mode arctic --gcode-z-up 0 --gcode-z-down 5` | Read a headerless Arctic .NC file. Enter the signed lift and contact levels from the file in mm, in either direction. Both levels can be omitted in Arctic mode when the first Z move is a lift. |
| `--gcode-mode z --gcode-z-up 2 --gcode-z-down -0.5 --gcode-y up` | Custom input levels in mm. Reaching or passing the contact level in the specified direction turns ink on. Override the input Y axis with `up`, `down` or `auto`. These options affect geometry import only and leave output device settings unchanged. |
| `--photo-style MODE`, `--quality LEVEL` | Choose `auto`, `portrait`, `tone`, `lines`, `wave`, `drawing` or `details` with `draft`, `balanced` or `fine` quality. |

Arctic projects preserve layout and ignore saved machine commands. Text and basic Markdown use UTF-8, BOM-marked UTF-16 or Windows-1251. A form feed forces a new page. XLSX, ODS, CSV and TSV tables fit the writing area. DXF, SVG and vector PDF preserve physical size. Use PNG, JPEG, BMP, WebP or TIFF for scans. G-code, NC, NGC and TAP contribute geometry only. Original commands are never forwarded.

The default `--word-layout flow` places DOCX text, OMML, tables and pictures in source order. Inline pictures split paragraphs into blocks. Floating pictures use rectangular wrapping at their text anchor, or move text below if required to avoid collisions. Manual page breaks and repeated table headers are supported. Images inside a table are placed directly after it. Nested tables can fall back to text. Check the PDF, `warnings` and `documents[].pages[].blocks`. Page numbers can change after reflow. External links are never opened. Use `--word-layout separate` for the previous behavior with text first, followed by dedicated table and picture pages.

The optional `--profile` selects `grbl_z` by default, `grbl_servo`, `grbl_valve`, `marlin_z`, `marlin_servo`, `marlin_e`, `ebb`, or a local JSON file as shown above. Set `--servo-up` and `--servo-down` for servos. EBB needs `--steps-x`, `--steps-y` and `--format ebb` or `pdf,ebb`. Set `--feed` and `--travel` in mm/min and `--wait` in ms. `--travel-only` keeps the pen raised while retaining XY motion. Regular machine export generates pen-down instructions unless dry mode is set.

The sheet origin is the top left. X increases rightward, Y downward. GRBL uses absolute work coordinates, Marlin relative XY and EBB step deltas. Default travel limits follow the sheet for file exports. Configure physical limits, axis signs and pen positions for the actual machine before using the exported file.

Exit codes are 0 for success, 1 for an input failure and 2 for invalid options or a report error. A failed document does not stop the rest of the batch.


### Detect tables

```powershell
python source/studio_cli.py form.png --paper A4 --detect-tables blank.kxplot
python source/studio_cli.py book.pdf --pages 2,5 --detect-tables tables.xlsx
python source/studio_cli.py scan.jpg --ocr-lang en-US --ocr-table 1 --detect-tables cells.json
```

Use a full-page photo with visible borders and dividers. Photos default to A4. PDF pages keep their physical dimensions. Select pages with `--pages` and detected tables on each page with `--sheets`. Limits are 16 MiB per file, 24 megapixels per photo, 64 pages per selection and 64 tables overall. JSON retains source coordinates. XLSX preserves merged cells. A `.kxplot` project lets you fill a printed form in Arctic. Borders are guides and only cell content is plotted. Select pages of the same size for project output.

PDF text is extracted automatically when available. Optional Windows OCR fills empty cells in one chosen table per page, the first by default. It requires a local language pack. Verify numbers and merged cells before printing.

### Convert handwriting

```powershell
python source/studio_cli.py --font font_01 --convert-font handwriting.svg
python source/studio_cli.py handwriting.svg --convert-font restored.plotfont --font-name "My sample"
python source/studio_cli.py my-font.ttf --alphabet en,el,digits,math --convert-font letters.json
python source/studio_cli.py letters.json --characters "ABCabc123" --convert-font sample.svg
```

Choose one installed handwriting ID or one local JSON, `.plotfont`, stroke SVG font, TTF, OTF or WOFF 1 file. Output can be JSON, `.plotfont` or a stroke SVG font with a browser specimen. Arctic SVG retains up to 512 variants per character, dots, join handles, manual word positions and neighbour hints. When the source includes the full OFL text and attribution, Arctic stores them in SVG metadata. Other editors may remove these extensions. Keep the original JSON and licenses. For GFont and StrokeFont, use the [exchange dialog](FONT_EXCHANGE.md#exchange-in-arctic).

Outline conversion approximates centrelines. Check junctions and serifs. Use fonts you have the right to convert. The outline default is `en,ru,digits,punct`. Stroke fonts default to all available glyphs. Select workshop language codes with `--alphabet` and include `digits`, `punct` or `math` as needed. Alternatively pass an explicit `--characters` list. The report lists `missing` characters. The report also lists duplicate or excess forms under `extra_variants`. Limits are 1024 characters for outline conversion, 4096 for existing stroke fonts, 500,000 points per set and 8 MiB per SVG.

### ESP3D card

Read [ESP3D storage requirements](ESP.md#esp3d-sd-card). On Windows close Arctic and Precision. Use a trusted network. Replace `DEVICE_IP` with the exact private IPv4 address without a port. `--card-idle` confirms an idle plotter and exclusive access to the card. Utilities require fresh local destinations. Overwrite is disabled.

```powershell
python source/studio_cli.py --esp-list --esp-host DEVICE_IP --card-idle --report directory.json
python source/studio_cli.py --esp-get PAGE12.NC --esp-host DEVICE_IP --card-idle --save-as local-copy.nc
```

Downloads use the [ESP3D 3.x SD reader](https://github.com/luc-github/ESP3D/blob/3.X/docs/Handlers.md#sd) and require an exact root filename of up to eight uppercase letters or digits starting with a letter, followed by `.NC`. Reserved names are rejected. The CLI checks the directory before and after transfer and limits the file to 4 MiB. Downloaded text is untrusted and never executed.

For a new file provide a `grbl_z` profile with `up`, `down`, explicit XY travel limits and `return_home` off. First prepare one page and review the local PDF, address, name, limits and pen settings. The example `trial.json` profile above keeps the pen raised.

```powershell
python source/studio_cli.py drawing.svg --pages 1 --profile trial.json --esp-host DEVICE_IP --card-idle --esp-name PAGE13.NC --esp-prepare sd-plan.json --report sd-preview.json
```

Compare `sha256` in the report with `Get-FileHash .\sd-plan.json -Algorithm SHA256`. After review, replace `PLAN_SHA256` below with the complete digest.

```powershell
python source/studio_cli.py --profile trial.json --esp-host DEVICE_IP --card-idle --esp-name PAGE13.NC --esp-put sd-plan.json --confirm-upload PLAN_SHA256 --report sd-receipt.json
```

Plans expire after two minutes. Before writing, the CLI rebuilds and checks the geometry, verifies that the directory is unchanged, and checks space, filename and FAT aliases. After transfer it verifies the name and reported size. ESP3D cannot reserve a name atomically, so do not use another card client concurrently. Check for a partial file after an interruption. No retry, delete or run operation is provided.

### Confirming a single GRBL delivery

Every `--send-plan` invocation requires Windows and both Arctic desktop windows closed, including when using `127.0.0.1`. Leave the separate `--fake-grbl` process running. Use the simulator below for an initial check. Save the example JSON above as `trial.json`. Start the simulator in one terminal. In a second terminal, prepare one page from a small SVG.

```powershell
python source/studio_cli.py drawing.svg --fit --paper A4 --pages 1 --format pdf,gcode --profile trial.json --travel-only --tcp 127.0.0.1:9797 --origin-wco=12,-7,3 --prepare-send trial-plan.json --report preview.json
```

Inspect the PDF and `documents[0].motion_plan` in `preview.json`. Check the endpoint, actual bounds, travel limits, expected endpoint, coordinates and profile. Compare `program_sha256` with the G-code file and `sha256` with `Get-FileHash .\trial-plan.json -Algorithm SHA256`. After review, replace `PLAN_SHA256` below with the entire 64-digit hash of the plan.

```powershell
python source/studio_cli.py --send-plan trial-plan.json --confirm-motion PLAN_SHA256 --profile trial.json --travel-only --tcp 127.0.0.1:9797 --origin-wco=12,-7,3 --report delivery.json --cancel-file stop.flag
```

Plans expire after five minutes, bind one path and allow one attempt via a `.used` marker. No overwrite, automatic retry, unlock or return home. The typed program is rebuilt from verified geometry before connection. Supply explicit `xmin`, `xmax`, `ymin`, `ymax`, axis signs and actuator settings in the same profile at both steps. Disable `return_home`. GRBL Z only allows `--travel-only` with an explicit `up` setting. Use the main print panel for normal Z drawing. Servo and valve modes require `--pen-only` for a dedicated pen device with no laser or spindle. Confirm either `--travel-only` or `--draw` at both steps. Dry runs still lift the pen and move XY.

A real controller requires Windows with both Arctic desktop windows closed. Use either a numeric local `--tcp` endpoint or `--device COMn --baud RATE`. Obtain the actual `--origin-wco=X,Y,Z` in mm from a fresh status. Never reuse the simulator values. Check physical clearance, pen position and paper manually. Before motion Arctic checks Idle, work zero, raised Z where applicable, WCO and neutral overrides. The read-only `$$` query verifies millimetre reporting, laser mode off, configured travel and feed ceilings. Final position and Idle must agree with the confirmed job.

Ctrl+C or creating `stop.flag` cancels delivery with exit code 130. The default cancellation path appends `.cancel` to the JSON report name. The windowless build always saves a report. A disconnected device might not receive a stop command. Verify actual motion and pen position before any new job.

### Local GRBL simulator

Run `python source/studio_cli.py --fake-grbl --port 9797 --capture trace.json --report server.json --timeout 600 --speed-factor 10`. Alternatively, pass the same switches after `Pero-Rust.exe --studio-cli`. The simulator accepts **one direct TCP connection at 127.0.0.1 only**. It never opens a physical port or forwards incoming commands.

Wait for `phase=waiting` in the required capture file. Choose Arctic's direct network GRBL connection, host `127.0.0.1` and port `9797` with no bridge code. Port 0 automatically chooses an available port and records it in the capture file. Disconnect the client to finalize the command list and last 4096 events.

Use `--fault alarm --fault-at 8` to interrupt the eighth nonempty input line. Other choices are `error`, `reset`, `disconnect`, `hold` and `silence`. An interrupted capture confirms the requested fault was injected. Verify that the client stopped the job. Default startup offsets are `--wco 12,-7,3 --wpos 0,0,0 --ov 100,100,100`. Use `--position-report wpos` for direct work coordinates or `--position-report no-wco` to withhold the offset. To test lockouts, use `--pins XY` or `--initial-state Alarm`.

Motion is instantaneous by default. Choose `--realtime` or a positive `--speed-factor` for constant-feed timing. `--ack-delay` adds a delay in milliseconds. This limited linear-motion model has no acceleration, backlash, physical pen or full firmware emulation.

