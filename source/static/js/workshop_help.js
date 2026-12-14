/* Illustrated, self-contained reference for the two handwriting workshops. */
(() => {
  'use strict';
  const $ = id => document.getElementById(id);
  const pages = [
    ['start', 'С чего начать', `
      <p class="guide-lead">Начните с двух букв. На них удобно проверить размер, расстояние и плавность перехода.</p>
      <ol class="guide-steps">
        <li><b>Назовите почерк.</b> Для чистого холста нажмите «Новый почерк». Чтобы оставить исходный шрифт, работайте с копией через «Сохранить как новый».</li>
        <li><b>Выберите алфавит.</b> Откройте строчные буквы. Для примера на русском нарисуйте «м» и «а». Пишите основную часть от жёлтой до зелёной линии.</li>
        <li><b>Соедините пару.</b> У «м» поставьте выход, у «а» вход. Введите «мама» в поле под холстом. Если второе «м» отделилось, настройте также выход у «а» и вход у «м».</li>
        <li><b>Продолжайте рисовать.</b> Переход к другой букве запускает автосохранение. «К пустой букве» пропускает готовые рисунки.</li>
      </ol>
      <button type="button" class="guide-next" data-topic="joins">Попробовать соединение на схеме →</button>`],
    ['joins', 'Вход и выход', `
      <p class="guide-lead">Линия идёт от <strong class="out-text">выхода первой буквы</strong> ко <strong class="in-text">входу следующей</strong>. Для пары «ма» нужны ровно эти две точки.</p>
      <figure class="join-demo">
        <svg viewBox="0 0 400 124" role="img" aria-labelledby="pair-svg-title">
          <title id="pair-svg-title">Соединение рукописных букв м и а</title>
          <path stroke="#b5cbe0" stroke-dasharray="4 4" d="M12 47H388"/>
          <path stroke="#91beae" d="M12 102H388"/>
          <g fill="none" stroke="#1b457e" stroke-width="3.1" stroke-linecap="round" stroke-linejoin="round">
            <path d="M40 95Q54 95 70 60L77 46Q78 44 79 48L85 99Q86 104 89 98L124 48Q128 44 126 52L114 92Q109 110 130 96L155 85"/>
            <path d="M235 65C248 49 296 32 288 66S242 113 235 95Q228 81 235 65M297 46L282 89Q279 111 299 97L343 67"/>
            <path id="join-demo-curve" d="M155 85C192 60 214 91 235 65" stroke="#7952a4" stroke-width="4"/>
          </g>
          <g id="demo-out-point" fill="#ae3230">
            <path d="M155 85L155 33H124" stroke="currentColor" fill="none" stroke-dasharray="3 3"/>
            <circle cx="155" cy="85" r="6.5" stroke="white" stroke-width="2"/>
            <text x="121" y="26" text-anchor="middle" font-size="16" font-weight="600">Выход</text>
          </g>
          <g id="demo-in-point" fill="#086648">
            <path d="M235 65V33H266" stroke="currentColor" fill="none" stroke-dasharray="3 3"/>
            <circle cx="235" cy="65" r="6.5" stroke="white" stroke-width="2"/>
            <text x="268" y="26" text-anchor="middle" font-size="16" font-weight="600">Вход</text>
          </g>
        </svg>
        <div class="demo-toggles">
          <label><input id="demo-out" type="checkbox" checked>Выход у «м»</label>
          <label><input id="demo-in" type="checkbox" checked>Вход у «а»</label>
        </div>
        <figcaption id="demo-result" role="status"></figcaption>
        <small>Галочки меняют только пример. Рисунок на холсте сохранится.</small>
      </figure>
      <h3>Как поставить точки на своём рисунке</h3>
      <ol class="guide-steps">
        <li>Откройте «м» и нажмите <b>«Выход»</b>. На последнем движении основной линии коснитесь места, откуда ручка пойдёт вправо.</li>
        <li>Откройте «а» и нажмите <b>«Вход»</b>. Поставьте точку там, где ручка должна коснуться буквы слева. Для заглавной в начале слова обычно достаточно выхода.</li>
        <li>При установке удерживайте кнопку мыши или перо и потяните. Квадратик задаёт изгиб линии. Для входа тяните к предыдущей букве, для выхода к следующей. Для исправления выберите ту же точку и поставьте её заново.</li>
      </ol>
      <h3>Авто, отключение и удаление</h3>
      <p><b>Авто</b> ставит вход в начало первого штриха и выход в конец последнего. Если вы закончили «ё», «й» или «i» отдельной точкой или дужкой, переставьте выход на основной штрих вручную.</p>
      <p><b>Связи этой буквы</b> включают или временно отключают соединения выбранного варианта. Сами точки остаются. Крестик рядом с «Входом» или «Выходом» удаляет одну точку. Крестик после «Авто» удаляет обе.</p>
      <p><b>Линия не появилась?</b> Проверьте галочки на обеих буквах и нужные точки у каждого нарисованного варианта. Пробел, цифра, знак и перенос разрывают соединение. Если хотите писать раздельно, отключите связи.</p>`],
    ['languages', 'Алфавиты и знаки', `
      <p class="guide-lead">Выбор языка меняет набор карточек и пример для проверки. В одном почерке можно рисовать буквы нескольких языков.</p>
      <dl>
        <dt>Алфавит</dt><dd>Выберите язык в списке слева. RU и EN быстро открывают русский и английский. Наборы встроены в мастерскую и доступны без интернета.</dd>
        <dt>Строчные и прописные</dt><dd>«а» и «А» рисуются отдельно. Одинаковая латинская «a» в английском и французском использует один рисунок. Русская «а» имеет свой код и свой рисунок. Для «ä» и «é» есть отдельные карточки.</dd>
        <dt>Готово и к пустой букве</dt><dd>Считаются оба регистра. Достаточно одного варианта со штрихами. Пропущенные буквы ищутся по кругу, сначала до конца алфавита, потом с начала.</dd>
        <dt>Знаки</dt><dd>Здесь цифры, пунктуация, греческие знаки, степени, индексы, математические действия и стрелки. Для испанского в пунктуацию добавляются ¿ и ¡.</dd>
        <dt>Свои символы</dt><dd>Нажмите «Знаки», затем «+ Раздел символов». Задайте название и вставьте символы или коды Unicode, например Ω, ∆, U+00B0. За один раз можно добавить до 512 знаков. Повторы и пробелы пропускаются.</dd>
      </dl>
      <p>Одна карточка соответствует одному символу. Сочетания из нескольких букв, например ch, пишутся по буквам. Если вы ввели букву и акцент раздельно, попробуйте вставить готовый знак «é».</p>`],
    ['draw', 'Инструменты', `
      <dl>
        <dt>Рисовать</dt><dd>Ведите по холсту мышью, пальцем или пером. Каждое касание создаёт штрих. Одиночное нажатие оставляет точку. Лишние промежуточные точки упрощаются автоматически.</dd>
        <dt>Назад</dt><dd>Отменяет последнее действие на текущем варианте. Перед переходом к другой букве проверьте рисунок.</dd>
        <dt>Ластик</dt><dd>Проведите по ненужной части штриха. Для продолжения письма нажмите «Рисовать».</dd>
        <dt>Двигать</dt><dd>Перетащите рисунок целиком. Вместе с ним переместятся точки соединения и их направляющие.</dd>
        <dt>Очистить</dt><dd>Убирает штрихи открытого варианта. Для удаления точек соединения есть отдельные крестики.</dd>
        <dt>На базовую линию</dt><dd>Ставит самую нижнюю точку на зелёную черту. Это удобно для «а» или «м». У «у» и «р» хвост обычно ниже строки, поэтому их лучше поставить вручную.</dd>
      </dl>`],
    ['size', 'Линии и размер', `
      <p class="guide-lead">Зелёная горизонталь служит опорой для букв. Сначала выровняйте по ней «а», затем проверяйте остальные рядом с ней.</p>
      <dl>
        <dt>Верх и середина</dt><dd>Голубая направляющая задаёт высоту заглавных, жёлтая помогает выдержать высоту строчных. Отдельные элементы могут выходить выше.</dd>
        <dt>Спуск и хвост</dt><dd>Красная и фиолетовая линии помогают рисовать петли и нижние выносные элементы. Не обрезайте хвост по зелёной линии.</dd>
        <dt>Ширина</dt><dd>Две вертикальные границы задают место под символ. Рисунок может выступать за них. Меняйте границы ползунками или стрелками на клавиатуре и проверяйте расстояние в слове.</dd>
        <dt>Высота буквы</dt><dd>Введите число и нажмите «Применить». Измерение включает точки и хвосты. Пропорционально меняются ширина и точки соединения. Для одной высоты сразу у всех вариантов откройте галерею.</dd>
        <dt>Размер на бумаге</dt><dd>Миллиметры в конструкторе относятся к шаблону. В документе весь почерк масштабируется по размеру письма. Строчная «а» обычно ниже прописной «А».</dd>
      </dl>`],
    ['variants', 'Варианты и тест', `
      <dl>
        <dt>Вариант 1</dt><dd>Основной рисунок. При переходе на другую букву открывается первый вариант.</dd>
        <dt>Варианты 2 и 3</dt><dd>До собственной правки они повторяют основной. Измените наклон, петлю или конец штриха. У самостоятельного варианта свои размер и точки связи. На листе варианты могут чередоваться.</dd>
        <dt>Живой тест</dt><dd>Введите слово в поле под холстом. Текущая буква повторяется выбранным вариантом. Например, на «мама» видны оба направления перехода. Проверяйте каждый вариант по очереди.</dd>
        <dt>Пример</dt><dd>При смене языка стандартная фраза меняется автоматически. Если вы уже напечатали свой текст, кнопка «Пример» вставит фразу в позицию курсора или заменит выделенный фрагмент.</dd>
        <dt>Пустые места</dt><dd>Тест может показывать буквы из шаблона. Убедитесь, что для нужных символов есть собственные штрихи в сетке.</dd>
      </dl>`],
    ['library', 'Шаблоны и галерея', `
      <dl>
        <dt>Новый почерк</dt><dd>Начинает пустой набор. Перед сменой почерка сохраните текущий или скачайте JSON.</dd>
        <dt>Базовый шаблон</dt><dd>Выберите источник для копирования. «Из шаблона» переносит одну букву в открытый вариант. «Взять все» заменяет весь набор букв шаблоном.</dd>
        <dt>Дополнить буквы</dt><dd>Укажите источник, выберите категорию и отметьте нужные буквы или возьмите всю категорию. Переносятся варианты, размеры и точки. Для замены уже нарисованных символов включите замену осознанно.</dd>
        <dt>Галерея</dt><dd>Откройте почерк, чтобы посмотреть рисунки и варианты. Для редактирования выберите букву. Изменяя высоту, смотрите, выбраны все варианты или один.</dd>
      </dl>`],
    ['save', 'Сохранение и передача', `
      <dl>
        <dt>Автосохранение</dt><dd>При переходе на другую букву сохраняются рисунки и точки. Проверьте строку состояния под названием. Для резервной копии скачайте JSON.</dd>
        <dt>Сохранить изменения</dt><dd>Обновляет ваш сохранённый почерк. Если кнопка недоступна, создайте отдельную копию.</dd>
        <dt>Сохранить как новый</dt><dd>Сохраняет отдельный почерк под указанным именем. Удобно перед изменением существующего набора.</dd>
        <dt>Скачать и открыть JSON</dt><dd>JSON хранит рисунки, варианты, размеры и точки связи. Для переноса откройте этот файл в конструкторе на другом компьютере и сохраните почерк там.</dd>
        <dt>Поделиться с другом</dt><dd>Создаёт ZIP с автономной мастерской. По умолчанию в ней чистый холст. Чтобы передать рисунки, включите «Добавить текущий почерк». Получателю нужно распаковать архив и открыть HTML в браузере.</dd>
      </dl><p id="guide-storage"></p>`],
  ];

  function setup() {
    const b = window.fontBuilder || window.fontStudio;
    if (!b || $('workshop-guide')) return;
    const offline = !!window.fontStudio;
    const old = $('studio-quick-help');
    const dialog = document.createElement('dialog');
    dialog.id = 'workshop-guide';
    dialog.setAttribute('aria-labelledby','guide-title');
    dialog.innerHTML =
      '<header><h2 id="guide-title">Справка конструктора</h2><button type="button" id="workshop-guide-close" aria-label="Закрыть справку">×</button></header>' +
      '<div class="guide-layout"><nav aria-label="Темы справки"></nav><div class="guide-copy" tabindex="0"></div></div>';
    const nav = dialog.querySelector('nav'), copy = dialog.querySelector('.guide-copy');
    for (const [id,label,content] of pages) {
      const button = document.createElement('button');
      button.type = 'button';
      button.dataset.topic = id;
      button.textContent = label;
      const section = document.createElement('section');
      section.id = 'guide-' + id;
      button.setAttribute('aria-controls', section.id);
      section.innerHTML = '<h3 class="guide-topic">' + label + '</h3>' + content;
      nav.append(button);
      copy.append(section);
    }
    const licenses = old?.querySelector('details');
    if (licenses) copy.querySelector('#guide-save').append(licenses);
    old?.replaceWith(dialog);
    if (!dialog.isConnected) document.body.append(dialog);
    $('guide-storage').textContent = offline
      ? 'Локальные почерки сохраняются в этом браузере. Перед очисткой его данных скачайте JSON.'
      : 'Ваши почерки остаются на этом компьютере. Архив создаётся локально и никуда не отправляется.';
    if (offline) {
      const guide = document.createElement('p');
      guide.textContent = 'Галочка «Буква» показывает бледный образец на холсте. Он не добавляется к штрихам.';
      $('guide-draw').append(guide);
    }
    function topic(id) {
      for (const section of copy.children) section.hidden = section.id !== 'guide-' + id;
      for (const button of nav.children) {
        if (button.dataset.topic === id) button.setAttribute('aria-current','page');
        else button.removeAttribute('aria-current');
      }
      copy.scrollTop = 0;
      copy.setAttribute('aria-label', $('guide-' + id).querySelector('h3').textContent);
    }
    const demo = () => {
      const start = $('demo-out').checked, end = $('demo-in').checked;
      $('demo-out-point').style.display = start ? '' : 'none';
      $('demo-in-point').style.display = end ? '' : 'none';
      $('join-demo-curve').style.display = start && end ? '' : 'none';
      $('demo-result').textContent = start && end ? 'Линия соединяет обе буквы.' :
        start ? 'У «а» нет входа. Линии некуда прийти.' :
        end ? 'У «м» нет выхода. Линии неоткуда начаться.' : 'Точки отключены. Буквы написаны отдельно.';
      $('pair-svg-title').textContent = 'Буквы «м» и «а». ' + $('demo-result').textContent;
    };
    $('demo-in').onchange = $('demo-out').onchange = demo;
    dialog.addEventListener('click', e => {
      const jump = e.target.closest('button[data-topic]');
      if (!jump) return;
      topic(jump.dataset.topic);
      if (!nav.contains(jump)) copy.focus({preventScroll:true});
    });
    let lastOpener;
    const open = (id, opener) => {
      lastOpener = opener;
      $('demo-in').checked = $('demo-out').checked = true;
      demo();
      topic(id);
      dialog.showModal();
      $('workshop-guide-close').focus({preventScroll:true});
      dialog.scrollTop = copy.scrollTop = 0;
    };
    $('workshop-guide-close').onclick = () => dialog.close();
    dialog.addEventListener('close', () => lastOpener?.focus({preventScroll:true}));
    const full = $('btn-top-help') || document.createElement('button');
    if (!full.id) {
      full.type = 'button';
      full.className = 'alphabet-link';
      full.id = 'builder-help';
      document.querySelector('.glyph-drawing-header .glyph-tools')?.prepend(full);
    }
    full.textContent = 'Справка';
    full.title = 'Все инструменты конструктора и примеры';
    full.setAttribute('aria-haspopup','dialog');
    full.onclick = () => open('start', full);
    const bar = document.querySelector('.creator-anchors, .glyph-anchors-bar');
    const hint = document.createElement('div');
    hint.className = 'join-direction';
    hint.innerHTML = '<span id="join-guidance" role="status"></span>' +
      '<button class="alphabet-link" id="join-help" type="button" aria-haspopup="dialog">Как соединять?</button>';
    bar.append(hint);
    $('join-help').onclick = () => open('joins', $('join-help'));
    const controls = {
      entry: $('btn-anchor-in') || document.querySelector('[data-mode="join_in"]'),
      exit: $('btn-anchor-out') || document.querySelector('[data-mode="join_out"]'),
      enabled: $('chk-cursive-connect') || $('join-enabled'),
      auto: $('btn-anchor-auto') || $('join-auto'),
      clear: $('btn-anchor-clear') || $('join-clear')
    };
    controls.entry.title = 'Вход. Отсюда буква принимает линию от предыдущей буквы. Потяните влево для изгиба.';
    controls.exit.title = 'Выход. Отсюда начинается линия к следующей букве. Потяните вправо для изгиба.';
    controls.auto.title = 'Поставить вход в начало первого штриха, выход в конец последнего. Проверьте буквы с точками.';
    controls.clear.title = 'Удалить обе точки соединения у этого варианта';
    controls.clear.setAttribute('aria-label', controls.clear.title);
    controls.enabled.title = 'Отключить или включить связи, сохранив обе точки';
    for (const [key,label] of [['entry','Вход'],['exit','Выход']]) {
      const button = controls[key];
      button.textContent = label;
      button.classList.add('join-tool', 'join-' + key);
      button.setAttribute('aria-describedby', 'join-guidance');
    }
    const feedback = $('join-guidance');
    const update = () => {
      const g = b.getCurrentGlyph();
      const entry = offline ? b.activeAnchorMode === 'in' : controls.entry.classList.contains('active');
      const exit = offline ? b.activeAnchorMode === 'out' : controls.exit.classList.contains('active');
      controls.entry.setAttribute('aria-pressed',String(entry));
      controls.exit.setAttribute('aria-pressed',String(exit));
      const hasIn = g.join_in?.point || g.in_point;
      const hasOut = g.join_out?.point || g.out_point;
      let text = 'Выход первой буквы ведёт ко входу следующей.';
      if (entry) text = 'Коснитесь начала буквы. Потяните влево.';
      else if (exit) text = 'Коснитесь конца буквы. Потяните вправо.';
      else if (!/^\p{L}$/u.test(b.currentChar)) text = 'Соединения работают только между буквами.';
      else if (hasIn || hasOut) {
        text = !controls.enabled.checked ? 'Связи выключены. Точки сохранены.' :
          hasIn && hasOut ? 'Есть вход и выход. Проверьте пару в живом тесте.' :
          hasIn ? 'Есть вход. Для связи справа добавьте выход.' :
          'Есть выход. Для связи слева добавьте вход.';
      }
      if (feedback.textContent !== text) feedback.textContent = text;
    };
    const board = b.renderGlyphBoard.bind(b);
    b.renderGlyphBoard = function(...args) {
      const result = board(...args);
      update();
      return result;
    };
    document.addEventListener('click', e => {
      if (e.target.closest('.creator-anchors,.glyph-anchors-bar,.drawing-board-wrapper')) queueMicrotask(update);
    });
    update();
    window.workshopGuideReady = true;
  }
  if (document.readyState === 'loading') window.addEventListener('DOMContentLoaded', setup);
  else setup();
})();
