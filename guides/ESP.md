# Карта памяти ESP3D

[English](#esp3d-sd-card)

**Инструменты > Оборудование > Карта памяти ESP3D** показывает содержимое корня карты, занятый объём и размер файлов. Можно записать текущую страницу Arctic в новый файл `.NC`. Запись не запускает печать.

Предпросмотр учитывает поворот листа и положение рабочего нуля. Arctic проверяет перемещения из файла с учётом этого нуля. Если они выходят за границы листа, подготовка останавливается.

### Перед записью

Подходит ESP3D 3.x с прямым или общим доступом к microSD / TF через [обработчик списка и загрузки файлов SD](https://github.com/luc-github/ESP3D/blob/3.X/docs/Handlers.md#sdfiles). Карта, которую видит только контроллер плоттера, не поддерживается. Arctic не входит в учётную запись ESP3D. Если устройство запрашивает авторизацию, работа с картой прекращается.

Нужна доверенная локальная сеть. ESP3D принимает файл по незашифрованному HTTP на порту 80. Введите точный частный IPv4 из диапазона 10.x.x.x, 172.16.x.x до 172.31.x.x или 192.168.x.x. Последний октет должен быть от 1 до 254. Arctic не опрашивает сеть и не запоминает адрес между сеансами.

1. Откройте нужную страницу. Убедитесь, что плоттер не печатает и другие программы не используют карту. Укажите адрес, отметьте подтверждение и нажмите **Прочитать карту**.
2. Укажите имя без расширения, например `PAGE12`. Допустимы от одной до восьми латинских букв и цифр, первый символ буква. Arctic переводит имя в верхний регистр и добавляет `.NC`. Имена для запуска программ, обновления прошивки и настройки устройства заблокированы.
3. Нажмите **Подготовить**. Сверьте изображение, номер страницы, число штрихов и размер файла. Подготовка проходит локально. Нужен непустой лист без пропущенных символов и без действующей калибровки конкретного листа (перекос, сетка, карта высот). Снимок задания вместе с геометрией и настройками ограничен 4 МБ и 100 000 строками.
4. Проверьте адрес и имя ещё раз. Отметьте подтверждение и нажмите **Записать на карту**. Подтверждение действует две минуты и только один раз. До ответа не извлекайте карту и не записывайте на неё другие файлы.

### Что проверяется

Arctic отправляет только проверенные команды пера для одной страницы. Комментарии, исходный проект, шрифты и настройки программы в файл не входят. Команды рассчитаны для профиля пера Arctic с осями XYZ. Перед самостоятельным запуском на совместимом контроллере проверьте настройки пера, начало координат и пределы хода.

Arctic сверяет доступное место, полное имя и короткий псевдоним FAT. Если перед записью список изменился, появился файл с таким именем, данные неполны или началась печать в Arctic, отправка блокируется. Для проверки ограничены объём ответа (256 КиБ) и число записей в корне (1000). Отправка без проверки списка недоступна.

**Не используйте карту одновременно с другими программами.** [Загрузчик ESP3D](https://github.com/luc-github/ESP3D/blob/3.X/esp3d/src/modules/http/handlers/upload-SD-files.cpp) не резервирует имя и может заменить файл, созданный кем-то между последней проверкой и записью. [Интерфейс SD](https://github.com/luc-github/ESP3D/blob/3.X/esp3d/src/modules/http/handlers/handle-SD-files.cpp) не подтверждает, что независимый контроллер простаивает.

После записи Arctic повторно читает каталог и проверяет имя и размер с учётом округления ESP3D. Это не побайтовая сверка. При обрыве связи на карте мог остаться неполный файл. Проверьте карту вручную. Arctic не повторяет загрузку автоматически и не предлагает удаление, замену или запуск файлов.

## ESP3D SD card

Open **Tools > Devices > ESP3D SD card** to inspect the root folder, capacity and file sizes. Arctic can write the current page to a new `.NC` file. Saving a file does not start a print.

The preview uses the rotated sheet dimensions and the work zero position. Arctic checks the file's moves against the sheet at that work zero and stops preparation if they go outside it.

### Before writing

Requires ESP3D 3.x with direct or shared microSD / TF access through the [SD file handler](https://github.com/luc-github/ESP3D/blob/3.X/docs/Handlers.md#sdfiles). Controller-only cards and device sign-in are unsupported. An authentication challenge stops the operation.

Use a trusted local network. ESP3D file transfer uses unencrypted HTTP on port 80. Enter the exact private IPv4 address in 10.x.x.x, 172.16.x.x through 172.31.x.x or 192.168.x.x. The last octet must be between 1 and 254. Arctic does not scan the network or remember the address between sessions.

1. Select the intended page. Make sure the plotter is idle and you have exclusive access to the card. Enter the address, check the box and choose **Read card**.
2. Enter a file name without the extension, for example `PAGE12`. Use one to eight ASCII letters and digits, starting with a letter. Arctic converts the name to uppercase and adds `.NC`. Startup, firmware and configuration names are reserved.
3. Choose **Prepare page**. Check the preview, page number, stroke count and file size. Preparation stays local. Use a non-empty page without missing glyphs or active sheet calibration (skew, grid or surface). The job snapshot including geometry and settings is limited to 4 MB and 100,000 lines.
4. Check the address and name. Confirm the proposed file and choose **Write to card**. The confirmation is valid for two minutes and one use. Keep the card inserted and prevent other writes until you see the result.

### What gets verified

Only validated pen commands for one page are sent. Comments, the original project, fonts and preferences stay local. The file uses Arctic's XYZ pen profile. Before independently running the file on a compatible controller, check pen settings, the origin and travel limits.

Arctic checks capacity, the long file name and the FAT short alias. The transfer stops if the directory changed, a matching name exists, the listing is incomplete or Arctic is printing. Verification limits are 256 KiB per response and 1,000 root entries. There is no unchecked upload mode.

**Use one writer at a time.** The [ESP3D uploader](https://github.com/luc-github/ESP3D/blob/3.X/esp3d/src/modules/http/handlers/upload-SD-files.cpp) cannot reserve a name. It could replace a file another device creates between the final check and transfer. The [SD endpoint](https://github.com/luc-github/ESP3D/blob/3.X/esp3d/src/modules/http/handlers/handle-SD-files.cpp) cannot establish that an independent controller is idle.

Arctic refreshes the directory after upload and checks the file name and approximate size allowing for ESP3D rounding. This is not a byte-for-byte comparison. A lost response can mean a partial file remains. Check the card manually. Arctic does not retry, delete, overwrite on request or run files.

