# Наборы письма Arctic

Создайте заготовку из папки с приложением. В PowerShell команда дождётся завершения обработки.

~~~powershell
Start-Process .\Pero-Rust.exe -WindowStyle Hidden -Wait -ArgumentList '--studio-cli --style-template study.toml'
~~~

Поменяйте в файле имя набора, размер письма в мм и нужные параметры листа. Запустите преобразование в новый файл.

~~~powershell
Start-Process .\Pero-Rust.exe -WindowStyle Hidden -Wait -ArgumentList '--studio-cli --import-style study.toml --preset-file study.json --report check.json'
~~~

Откройте Ctrl+Shift+K, затем «Порядок листов и скорость» > «Наборы для предметов» > «Импорт из JSON». Выберите study.json. Проверьте поля и почерк до применения. Наборы с совпадающими именами пропускаются. Для нового варианта дайте заготовке другое имя.

## Форматы

* Собственная заготовка Arctic с меткой `arctic_style = 1` хранит один набор. Поддерживаются строки, числа и логические значения по одному параметру в строке. Редактируйте значения в выданной структуре. Кодировка UTF-8, ограничение 256 КБ. Полноценный синтаксис TOML с массивами и многострочными строками не поддерживается.
* Для [PenKaku](https://github.com/Symb0x76/PenKaku/blob/master/crates/penkaku-core/src/handwriting.rs#L437-L442) распознаются таблицы `[handwriting.first_line_indent]`, `[handwriting.line_start_offset]` и `[deformation.rotation_deg]` с отдельными полями min и max. Единицы вращения приведены в [описании диапазонов](https://github.com/Symb0x76/PenKaku/blob/master/crates/penkaku-core/src/deformation.rs#L23-L28).
* В [ChiXie3 config.ini](https://github.com/Symb0x76/PenKaku/blob/master/docs/chixie3-features.md#L2194-L2229) распознаются стандартные A4, A5 и Letter с ориентацией из DrawConfig, отступ и разброс начала строки из WriteConfig, диапазон вращения из CharacterDeformation.

Во внешних файлах переносятся только перечисленные параметры. Для отступа берётся середина диапазона в мм, для смещения по строкам и поворота букв сохраняется ширина диапазона. Алгоритм распределения значений у Arctic свой. Остальные параметры берутся из заготовки Arctic с почерком 1. В отчёте будет предупреждение. Настройки устройства, учётная запись и файлы шрифтов в набор не входят.

## English

Create an editable template with the first PowerShell command. Set a unique name and adjust the writing size and paper layout. Convert the file with the second command. Press Ctrl+Shift+K, then choose Page order and speed > Subject presets > Import JSON. Existing preset names are skipped.

Arctic handles one UTF-8 preset at a time, up to 256 KB. Keep the scalar fields and section names from the template. For PenKaku TOML, only first-line indentation, line-start variation and rotation ranges are supported. ChiXie3 INI can also supply standard paper size and orientation. Range conversion is approximate. Other fields use Arctic defaults, including handwriting 1. Check the report and preview before applying. These commands create files only.
