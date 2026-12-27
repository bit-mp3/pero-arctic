"""Bundle the isolated Windows preview with a local bilingual index of the actual tools."""
import argparse
import json
from pathlib import Path
import tempfile
import zipfile
import hashlib

from package import GUIDES, entries, package, digest, packaged_guide

DOCS = ['PRECISION.md','FORMULAS.md','FONT_EXCHANGE.md','CLI.md','ESP.md',
        'TABLES_AND_IMAGES.md','TABLES_AND_IMAGES.en.md','MARKDOWN.md','STYLES.md','CAPTURE.md']

RU = """Arctic Studio Preview  /  Windows x64
Руководство по инструментам

Слева от «Главной» выберите «Только текст», «Текст + почерк» или «Только почерк».
Через меню «Файл» можно импортировать Word, PDF и TXT, открыть и сохранить проект. Здесь же находятся история версий, снимки, резервная копия и журнал заданий.
Нажмите Ctrl+Shift+K или откройте «Инструменты». Введите название на русском или английском, например «Тестовый лист», «Размер и варианты» или «Расчёт времени». Стрелки выбирают результат, Enter открывает его. Для команд плоттера поиск показывает кнопку без запуска движения.
«Проверка» содержит подробный отчёт по листам и сравнение с печатью.
«Очистить весь документ» затрагивает все его страницы. Перед очисткой появится запрос подтверждения.
На вкладке «Вставка» выберите объект. Настройки изображения доступны, когда оно выделено.
На «Главной» откройте «Пробу почерка», введите фразу и сравните два образца. Кнопка «Применить к документу» переносит настройки. Фраза остаётся в окне пробы.
Укажите отступ первой строки на «Главной». Чтобы убрать его, введите 0 и нажмите Enter. Левое поле задаётся в «Разметке». Видимость красной линии меняется в разделе «Вид».
В «Разметке» выберите клетку или линейку, укажите шаг и включите «По линиям». При клетке 5 мм «Каждая строка» даёт шаг письма 5 мм, «Через одну» даёт 10 мм. Чтобы вернуть ручной интервал, снимите отметку «По линиям».
В «Печати» справа выберите участок листа. Запуск, пауза и аварийный стоп закреплены внизу.
«Перо и бумага» открывает настройки нуля, калибровку и пробу листа.
Серию листов можно задать в разделе «Скорость и порядок штрихов».
Мини-игры находятся в меню «Ещё» над листом. Кнопка «К листу» закрывает игру.

1. Распакуйте всю папку Arctic-Studio. Оставьте рядом с Pero-Rust.exe файл Precision.preview и папку _internal. Запустите Pero-Rust.exe.
2. Нажмите Ctrl+Shift+K. Можно искать по названию или выбрать раздел. Язык меняется в настройках Arctic.
3. Для проверки без станка выберите «Виртуальный плоттер». Введите несколько строк. Откройте «Проверка перед печатью», нажмите «По записи». Посмотрите на ноль, первую точку, размеры записи и границы.
4. Для тетради откройте «Калибровка тетради и пера». На вкладке «Сетка» проверьте реальный шаг бумаги по нескольким клеткам и задайте точки привязки. На вкладке «Ручка и люфт» проверьте первое уверенное касание. На вкладке «Высота бумаги» можно учесть перепад по шести точкам. Для выбора строки и начала письма откройте «Ноль и первая строка».
5. Сначала проверьте держатель, если стержень сдвигается от руки. Автоматической проверки усилия нет. Проверяйте направление осей и допустимый ход для своего станка. Пробный проход с поднятым пером физически двигает каретку. В этом выпуске аппаратные сценарии проверялись только программно.
6. Для повторной печати выделите пропуски в «Симуляция и допечатка» и сверьте первый и последний штрихи. Оценка остановки после обрыва приближённая. Проверяйте её по бумаге. Возобновление после аварии требует проверки положения.
7. Основной Arctic хранится отдельно. Этот выпуск использует профиль предыдущей тестовой версии Precision Preview в %LOCALAPPDATA%\\PeroArcticPrecision. Перенести почерки можно через «Перенос настроек». Не подключайте одновременно две программы к одной плате.

Ограничения. Перенесены рабочие сценарии пяти проектов. Закрытые облачные кабинеты, защищённые шрифты и чужие прошивки не входят. Для Marlin E доступен только экспорт. Обмен стилями сторонних программ частичный. Функции сравнения файлов и преобразования стилей находятся в командной строке.
"""
EN = """Arctic Studio Preview  /  Windows x64
Tool guide

Select Text only, Text + handwriting or Handwriting only next to Home.
Use File to import Word, PDF or TXT, open or save a project, access version history, snapshots, backup and the print log.
Press Ctrl+Shift+K or open Tools. Search in English or Russian, for example Test sheet, Size and variants or Time estimate. Use the arrow keys to select and Enter to open. Hardware controls are highlighted without sending motion commands.
Review includes the full report and comparison with the printed version.
Clear entire document affects all pages and asks for confirmation.
Use Insert to add objects. Select an image to access its settings.
In Home, choose Try handwriting and enter a phrase to compare two samples. Apply to document updates your settings. The sample text stays in the dialog.
To remove a first-line indent, enter 0 in Home and press Enter. Set the left margin in Layout. Show or hide the red guide in View.
In Layout, select grid or ruled paper, set the pitch and enable Follow lines. On a 5 mm grid, Every line spaces rows 5 mm apart. Every other spaces them 10 mm apart. Turn off Follow lines to restore manual spacing.
In Print, select the stroke range on the right. Start, pause and emergency stop stay at the bottom.
Open Pen and paper to set the origin, calibrate or test the sheet.
Choose Speed and stroke order to set up a print run.
Open More above the preview to play stroke games. Return to the sheet to exit.

Extract the entire Arctic-Studio folder. Keep Precision.preview and _internal beside Pero-Rust.exe. Run Pero-Rust.exe and press Ctrl+Shift+K to find any tool.
Choose Virtual plotter to try a few lines without a machine. In the print check, zoom to the writing and compare the origin, first stroke and margins. Check notebook pitch over several cells. For contact, test the first consistent stroke, then adjust the six-point height map if needed.
Check the holder and travel before using a machine. Software cannot fix a slipping pen or measure force. A raised-pen run still moves the carriage. Recheck the estimated restart stroke on paper after a disconnect. Only simulated hardware was tested.
The regular Arctic profile stays separate. This build shares the Precision Preview profile in %LOCALAPPDATA%\\PeroArcticPrecision. Do not connect two applications to the same device.
No third-party accounts, protected fonts or firmware are included. Marlin E is file-only. Import of third-party writing styles is partial. Capture comparisons and style conversion are CLI tools.
"""
LINKS = """
VecScribe   https://github.com/xinitkey/VecScribe
OpenHand    https://github.com/ReNothingg/OpenHand
GrafiX      https://github.com/Pr0beel/GrafiX
Plotterm    https://github.com/Kofein123/Plotterm
PenKaku     https://github.com/Symb0x76/PenKaku

GRBL        https://github.com/gnea/grbl/wiki/Grbl-v1.1-Interface
Marlin      https://marlinfw.org/docs/gcode/M083.html
EBB         https://evil-mad.github.io/EggBot/ebb.html
"""

def guide(index, language):
    ru=language=='ru'
    names = (['Текст и таблицы','Почерк','Печать','Плоттер','Рисунки','Файлы'] if ru else
             ['Text and tables','Handwriting','Printing','Devices','Graphics','Files'])
    rows = index[language]
    assert len(rows)==len({t['id'] for t in rows})==41
    doc = [RU if ru else EN]
    for i in [2,3,1,0,4,5]:
        doc.append('\n'+names[i].upper()+'\n')
        for t in rows:
            if t['group']==i:
                doc.append(t['title']+'\n    '+t['summary']+'\n')
    doc.extend(['\nСправка в папке приложения' if ru else '\nIncluded manuals',
                '   '.join(DOCS),'\nПроекты и протоколы' if ru else '\nProjects and protocols',LINKS])
    return '\n'.join(doc).replace('\u2013','-').replace('\u2014','-')

def main():
    parser=argparse.ArgumentParser()
    for arg in ('app','index','output'):
        parser.add_argument(arg,type=Path)
    args=parser.parse_args()
    index=json.loads(args.index.read_text(encoding='utf-8-sig'))
    target=args.output/'Arctic-Studio-Preview-Windows-x64.zip'
    assert not target.exists()
    records=[(p,n) for p,n in entries(args.app.resolve(),precision_preview=True)
             if n not in ('START.txt','START.en.txt','PRECISION.md')]
    assert any(n=='Precision.preview' for p,n in records)
    for name in DOCS:
        assert (GUIDES/name).is_file()
        records.append((GUIDES/name,name))
    with tempfile.TemporaryDirectory() as work:
        for lang,name in [('ru','START.txt'),('en','START.en.txt')]:
            path=Path(work)/name
            path.write_text(guide(index,lang),encoding='utf-8-sig')
            records.append((path,name))
        package(target,((p,'Arctic-Studio/'+name) for p,name in records))
        with zipfile.ZipFile(target) as z:
            for p,name in records:
                if not name.startswith('_internal') or name.endswith(('.dll','.html','.ttf','.js','.css')):
                    content = packaged_guide(p)
                    expected = digest(p) if content is None else hashlib.sha256(content).hexdigest()
                    assert hashlib.sha256(z.read('Arctic-Studio/'+name)).hexdigest() == expected, name
            with (args.output/'Arctic-Studio-Guide.txt').open('xb') as f:
                f.write(z.read('Arctic-Studio/START.txt'))
    print(digest(target))

if __name__=='__main__':
    main()
