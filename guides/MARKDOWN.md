# Markdown для пакетного экспорта

Открывайте файлы .md и .markdown через Arctic. При экспорте из командной строки действуют те же обозначения разрывов, выравнивания и таблиц.

~~~powershell
Start-Process -FilePath '.\Pero-Rust.exe' -WindowStyle Hidden -Wait -ArgumentList '--studio-cli notes.md --md-asset "C:\Images\chart.png" --md-handwritten --md-quote-line --format pdf,gcode --out pages --report check.json'
~~~

Команда сохраняет файлы без отправки на плоттер. Для каждого рисунка укажите отдельный ключ --md-asset с уникальным именем файла. В исходнике допустимо только имя, например chart.png. Программа не открывает ссылки и не ищет файлы в папке документа. Поддерживаются GIF, BMP, PNG, JPEG, WebP и TIFF до 24 МиБ и 32 мегапикселей. Строка рисунка должна быть отдельной. Если изображение с указанным именем не передано, экспорт возвращает ошибку.

# Пример файла notes.md

````markdown
# Результаты
## Измерения

-> Строка по центру <-
-> Подпись справа ->
- [x] Измерить
- [ ] Проверить
> Цитата

| Время | Путь |
|:---|---:|
| 1 | 3 |
| 2 | 6 |

```graph
y = sin(x)
x: -6..6
```

===

![Рис. 1](chart.png){width=60}

```qr
Arctic
```
````

Отдельная строка `===` между абзацами и `\newpage` переносят текст на следующий лист. Для горизонтальной черты используйте `----` или `====`. Сочетание `===` и `\newpage` на соседних строках сохраняет прежнюю черту перед разрывом.

С `--md-handwritten` жирный текст отмечается прямым подчёркиванием, курсив волнистым. `--md-quote-line` добавляет линию рядом с цитатой. В отчёте поле `blocks` для страниц с объектами содержит их положение в миллиметрах, число штрихов и диапазон строк таблицы.

## English

The command above generates local PDF and G-code files without sending them to a device. Each image needs a separate explicit `--md-asset` option. Use only its unique filename in the Markdown source. External links are never opened. Use `===` between paragraphs or `\newpage` for a new page, `----` for a divider. Graphs accept a single function with optional x and y ranges. Use `--md-handwritten` for straight and wavy emphasis, `--md-quote-line` for a quote margin line. Missing attachments stop export.
