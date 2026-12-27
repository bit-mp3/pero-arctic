# Обмен почерками / Handwriting exchange

[Русский](#обмен-в-arctic) · [English](#exchange-in-arctic)

## Обмен в Arctic

Откройте **Инструменты Arctic → Почерк → Обмен GFont**. Для быстрого поиска нажмите **Ctrl+Shift+K** и введите `GFont`.

### Сохранить в файл

1. Выберите почерк из галереи или текущий черновик конструктора.
2. Выберите **GFont** для нескольких вариантов или **StrokeFont** для одной формы каждого знака.
3. Оставьте поле символов пустым для всего почерка или вставьте текст. Программа возьмёт только встречающиеся в нём буквы и знаки, без повторов и пробелов.
4. Проверьте число символов, вариантов и точек. В образце видны первые 24 начертания. Чтобы рассмотреть конкретную букву, введите её в поле символов.
5. Нажмите **Скачать .gfont** или **Скачать .strokefont**. Повторная загрузка доступна после обновления образца.

### Добавить из файла

Выберите `.gfont`, `.strokefont` или StrokeFont JSON с расширением `.json`. Обычный JSON из конструктора загружайте через **Открыть JSON** в конструкторе.

Введите имя для галереи. Проверьте на образце зелёную линию письма и положение нижних выносных элементов. Если нужно, поправьте **Сдвиг букв вверх**. Значение +1 поднимает буквы на 5% высоты заглавной, значение -1 опускает на 5%. Одна и та же поправка применяется ко всему выбранному набору.

До нажатия **Добавить почерк** галерея остаётся прежней. Каждый импорт создаёт отдельную запись. Если имя занято, Arctic добавит номер. Текущий почерк, документ, черновик и исходный файл сохраняются.

### Совместимость

| Формат | Переносится | Ограничения |
| --- | --- | --- |
| GFont | Числовые записи Unicode в обычном ZIP, линейные штрихи и отдельные точки. Дополнительные формы OpenHand версии 1, ширина, подсказки для положения в слове и соседних букв. Вход и выход на концах штрихов. | До 512 форм на символ, включая основную. В редакторах без расширения OpenHand видна только основная. Знаки выше U+FFFF, давление и время не переносятся. |
| StrokeFont | JSON с `format: "strokefont"`, `version: 1`, `units` и однолинейными записями `glyphs`. Возможны символы выше U+FFFF. | Одна форма на знак. Если выбранного варианта нет, берётся первый доступный. При экспорте используется сетка из 1000 единиц, поэтому координаты округляются. |

При импорте обычного GFont Arctic оценивает высоту и линию письма по заглавным буквам полного файла. Если заглавных нет, особенно важно проверить образец. Отступы и ширина приближённые, когда исходный формат не содержит метрик.

Arctic сохраняет ручные назначения в `word_positions` отдельно от подсказок `position` и `context.before` / `context.after`. Явные назначения имеют приоритет. Поля `leadIn` и `lift` остаются числовыми данными источника. Они не отправляются устройству. В исходном формате Arctic первые три формы хранятся под ключами `A`, `A_v2` и `A_v3`, дополнительные формы идут по порядку в плоском списке `glyphs.A.variants`. Если в старом файле отсутствует ключ второго или третьего варианта, соответствующее место сначала заполняется из списка. Явно пустой ключ сохраняет свой номер. В экспорт попадут только нарисованные варианты с перенумерованными назначениями.

Оба варианта экспорта сохраняют полную лицензию OFL и сведения об авторе, если они уже есть в исходном почерке Arctic. В GFont эти сведения помещаются в поле `arctic` первой записи `openhand/*.forms.json`, в StrokeFont в поле `arctic` корневого объекта. Там же хранятся дополнительные метрики Arctic. Стороннее приложение может проигнорировать или удалить такие поля при пересохранении. Оставьте исходный JSON и лицензии. Передавайте только те почерки, которыми вправе делиться.

### Локальная обработка

Входной файл может занимать до 16 МиБ. Пределы чтения составляют 32 МиБ после распаковки, 4096 символов, 12 000 точек в одном начертании и 500 000 точек в наборе. Если из-за пределов по точкам или вариантам не помещаются все дополнительные формы, окно покажет число пропущенных до сохранения. Основные формы идут первыми. Поддерживаются открытые ZIP с обычными и сжатыми Deflate-записями. Программа отвергает архивы с защитой, посторонними путями, дублирующимися записями и повреждёнными координатами. Распаковки на диск, внешних запросов и подключения плоттера нет. Подготовленный образец действует до 15 минут. Если срок истёк, обновите его.

## Exchange in Arctic

Open **Arctic tools → Handwriting → GFont exchange**. You can also press **Ctrl+Shift+K** and search for `GFont`.

**Export to file** lets you choose a gallery style or the current builder draft. Leave the character field empty to include everything, or paste text to include its unique characters. Check the counts and the first 24 forms, then download the file. Refresh the preview to download again.

**Import from file** accepts `.gfont`, `.strokefont` and StrokeFont `.json`. Use the builder's regular JSON import for native Arctic JSON. Check the green baseline and adjust **Vertical offset** if needed. A value of +1 raises the letters by 5% of the capital height. Click **Add style** to create a new gallery entry. Arctic keeps your current document, selected font, draft and original file intact.

* **GFont** supports unencrypted ZIP archives of numeric Unicode records, single-line paths, dots and OpenHand v1 forms. Arctic keeps up to 512 forms per character, including the primary, with word-position and neighbour hints. It preserves explicit `word_positions` overrides separately. Readers without OpenHand support see only the primary. Characters above U+FFFF, pressure and timing are omitted. If additional forms exceed the point or form limit, Arctic shows how many are skipped before you save. Source files without metrics need estimated bearings and baselines.
* **StrokeFont v1** uses one form per character. If the selected form is missing, Arctic uses the first available form. Coordinates are rounded to a grid of 1000 units. Non-BMP characters are supported.
* **Credits and licenses** are retained as inert metadata when present. The complete OFL text and additional Arctic metrics are in the `arctic` field of the first `openhand/*.forms.json` member or the top-level StrokeFont object. Other tools can discard extensions when resaving. Keep the original JSON and its licenses. Only distribute fonts that you have permission to share.
* **Local limits** are 16 MiB per file, 32 MiB after decompression, 4096 characters, 12,000 points per form, 500,000 points in the set and up to 512 source forms per character. Only stored or Deflate ZIP records are accepted. Archives are never extracted to disk. No plotter or external service is contacted. Refresh a preview after 15 minutes.

### Public data used for interoperability checks

The parser was implemented independently using the data layouts in [GrafiX GFont examples](https://github.com/Pr0beel/GrafiX/tree/6a2f924ab83866d5a05a3e5c5415c3432df2985b/font/plotter) and [VecScribe StrokeFont examples](https://github.com/xinitkey/VecScribe/tree/ec40faa7ad861bd48ffa89cbe6bb32be590f5dfe/src/vecscribe/data/fonts). Tests cover synthetic paths and Arctic's bundled fonts. Third-party example files are not included. Direct import into another manufacturer's application has not been tested.

