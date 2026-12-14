/* One tile per encoded character. Spell digraphs with their component letters.
   The catalogue is local so the workshop also works on an offline computer. */
(() => {
  'use strict';
  const latin = 'abcdefghijklmnopqrstuvwxyz';
  const russian = 'абвгдеёжзийклмнопрстуфхцчшщъыьэюя';
  // id, picker label, lowercase in writing order, short sample, extra letters.
  const data = [
    ['ru', 'Русский', russian, 'Мама мыла раму'],
    ['en', 'Английский', latin, 'Hello, world!'],
    ['az', 'Азербайджанский', 'abcçdeəfgğhxıijkqlmnoöprsştuüvyz', 'Gözəl gün'],
    ['sq', 'Албанский', 'abcçdeëfghijklmnopqrstuvxyz', 'Ditë e mirë'],
    ['hy', 'Армянский', 'աբգդեզէըթժիլխծկհձղճմյնշոչպջռսվտրցւփքևօֆ', 'Բարի լույս'],
    ['eu', 'Баскский', 'abcdefghijklmnñopqrstuvwxyz', 'Egun on', 'ç'],
    ['ba', 'Башкирский', 'аәбвгғдеёжзҙийкҡлмнңоөпрсҫтуүфхһцчшщъыьэюя', 'Хәйерле көн'],
    ['be', 'Белорусский', 'абвгдеёжзійклмнопрстуўфхцчшыьэюя', 'Добры дзень'],
    ['bg', 'Болгарский', 'абвгдежзийклмнопрстуфхцчшщъьюя', 'Добро утро', 'ѝ'],
    ['cy', 'Валлийский', 'abcdefghilmnoprstuwy', 'Bore da', 'jâêîôûŵŷáéíóúẃýàèìòùẁỳäëïöüẅÿ'],
    ['hu', 'Венгерский', 'aábcdeéfghiíjklmnoóöőpqrstuúüűvwxyz', 'Jó reggelt'],
    ['vi', 'Вьетнамский', 'aăâbcdđeêghiklmnoôơpqrstuưvxy', 'Chào buổi sáng',
      'àảãáạằẳẵắặầẩẫấậèẻẽéẹềểễếệìỉĩíịòỏõóọồổỗốộờởỡớợùủũúụừửữứựỳỷỹýỵ'],
    ['el', 'Греческий', 'αβγδεζηθικλμνξοπρσςτυφχψω', 'Καλή μέρα', 'άέήίόύώϊϋΐΰ'],
    ['ka', 'Грузинский', 'აბგდევზთიკლმნოპჟრსტუფქღყშჩცძწჭხჯჰ', 'დილა მშვიდობისა'],
    ['da', 'Датский', latin + 'æøå', 'God morgen', 'é'],
    ['id', 'Индонезийский', latin, 'Selamat pagi'],
    ['ga', 'Ирландский', 'aábcdeéfghiílmnoóprstuú', 'Maidin mhaith'],
    ['is', 'Исландский', 'aábdðeéfghiíjklmnoóprstuúvxyýþæö', 'Góðan dag'],
    ['es', 'Испанский', 'abcdefghijklmnñopqrstuvwxyz', '¡Buenos días!', 'áéíóúü', '¡¿'],
    ['it', 'Итальянский', 'abcdefghilmnopqrstuvz', 'Città di Roma', 'jkwxyàèéìíîòóùú'],
    ['kk', 'Казахский', 'аәбвгғдеёжзийкқлмнңоөпрстуұүфхһцчшщъыіьэюя', 'Қайырлы күн'],
    ['ca', 'Каталанский', latin, 'Bon dia', 'àçèéíïòóúü', '·'],
    ['ky', 'Киргизский', 'абвгдеёжзийклмнңоөпрстуүфхцчшщъыьэюя', 'Кутман таң'],
    ['lv', 'Латышский', 'aābcčdeēfgģhiījkķlļmnņoprsštuūvzž', 'Labrīt'],
    ['lt', 'Литовский', 'aąbcčdeęėfghiįyjklmnoprsštuųūvzž', 'Labas rytas'],
    ['mk', 'Македонский', 'абвгдѓежзѕијклљмнњопрстќуфхцчџш', 'Добро утро'],
    ['ms', 'Малайский', latin, 'Selamat pagi'],
    ['mt', 'Мальтийский', 'abċdefġghħijklmnopqrstuvwxżz', 'Bonġu', 'àèìòù'],
    ['mn', 'Монгольский', 'абвгдеёжзийклмноөпрстуүфхцчшщъыьэюя', 'Өглөөний мэнд'],
    ['de', 'Немецкий', 'aäbcdefghijklmnoöpqrsßtuüvwxyz', 'Grüße aus Köln'],
    ['nl', 'Нидерландский', latin, 'Goedemorgen', 'áéíóúàèäëïöüĳ'],
    ['nb', 'Норвежский', latin + 'æøå', 'God morgen', 'àéèêóòô'],
    ['os', 'Осетинский', 'аӕбвгдеёжзийклмнопрстуфхцчшщъыьэюя', 'Дӕ бон хорз'],
    ['pl', 'Польский', 'aąbcćdeęfghijklłmnńoóprsśtuwyzźż', 'Dzień dobry'],
    ['pt', 'Португальский', latin, 'Bom dia, coração', 'áàâãçéêíóôõúü'],
    ['ro', 'Румынский', 'aăâbcdefghiîjklmnopqrsștțuvwxyz', 'Bună ziua', 'şţ'],
    ['sr', 'Сербский', 'абвгдђежзијклљмнњопрстћуфхцчџш', 'Добро јутро'],
    ['sk', 'Словацкий', 'aáäbcčdďeéfghiíjklĺľmnňoóôpqrŕsštťuúvwxyýzž', 'Dobré ráno'],
    ['sl', 'Словенский', 'abcčdefghijklmnoprsštuvzž', 'Dobro jutro'],
    ['tg', 'Таджикский', 'абвгғдеёжзиӣйкқлмнопрстуӯфхҳчҷшъэюя', 'Субҳ ба хайр'],
    ['tt', 'Татарский', 'аәбвгдеёжҗзийклмнңоөпрстуүфхһцчшщъыьэюя', 'Хәерле көн'],
    ['tr', 'Турецкий', 'abcçdefgğhıijklmnoöprsştuüvyz', 'İyi günler', 'âîû'],
    ['tk', 'Туркменский', 'abçdeäfghijžklmnňoöprsştuüwyýz', 'Ertiriňiz haýyrly'],
    ['uz', 'Узбекский', 'abcdefghijklmnopqrstuvxyz', 'Oʻzbek tili', '', 'ʻʼ‘’'],
    ['uk', 'Украинский', 'абвгґдеєжзиіїйклмнопрстуфхцчшщьюя', 'Добрий ранок', '', 'ʼ’'],
    ['fi', 'Финский', latin + 'åäö', 'Hyvää huomenta', 'šž'],
    ['fr', 'Французский', latin, 'Un été à Paris', 'àâæçéèêëîïôœùûüÿ'],
    ['hr', 'Хорватский', 'abcčćdđefghijklmnoprsštuvzž', 'Dobro jutro'],
    ['cs', 'Чешский', 'aábcčdďeéěfghiíjklmnňoópqrřsštťuúůvwxyýzž', 'Dobré ráno'],
    ['sv', 'Шведский', latin + 'åäö', 'God morgon', 'àé'],
    ['eo', 'Эсперанто', 'abcĉdefgĝhĥijĵklmnoprsŝtuŭvz', 'Bonan matenon'],
    ['et', 'Эстонский', 'abcdefghijklmnopqrsšzžtuvwõäöüxy', 'Tere hommikust'],
  ];
  const languages = new Map();
  const unique = chars => [...new Set(chars)].join('');
  for (const [id, label, base, sample, accents = '', punctuation = ''] of data) {
    const lower = unique(base + accents);
    // Uppercase expansions such as Armenian և are sequences of existing tiles.
    const upper = unique(Array.from(lower, ch => {
      if (ch === 'ß') return 'ẞ';
      const letter = ch.toLocaleUpperCase(id === 'el' ? 'und' : id);
      return Array.from(letter).length === 1 ? letter : '';
    }).join(''));
    languages.set(id, Object.freeze({id, label, lower, upper, sample, punctuation}));
  }
  const options = (select, selected) => {
    for (const {id, label} of languages.values()) select.add(new Option(label, id));
    select.value = selected;
  };
  const hasInk = (font, ch) => [ch, ch + '_v2', ch + '_v3'].some(key =>
    font.glyphs?.[key]?.strokes?.some(path => path.length));
  function gallerySections(sections, font, filter) {
    const language = (window.fontBuilder || window.fontStudio)?.alphabet;
    if (language && !['ru', 'en'].includes(language.id)) {
      const chars = language.upper + language.lower;
      if (filter === 'alphabet') {
        return [{id:'alphabet', title:language.label, chars}];
      }
      if (filter === 'all' || filter === 'variants') {
        for (const section of sections) {
          section.chars = [...section.chars].filter(ch => !chars.includes(ch)).join('');
        }
        sections.unshift({id:'alphabet', title:language.label, chars});
      }
    }
    const known = new Set(sections.flatMap(s => [...s.chars]));
    const keys = Object.keys(font.glyphs).map(key => key.replace(/_v[23]$/u, ''));
    const other = [...new Set([...(font.custom_symbols || []), ...keys])]
      .filter(ch => [...ch].length === 1 && !known.has(ch) && hasInk(font, ch));
    if (other.length) sections.push({id:'custom', title:'Другие буквы и свои символы', chars:other.join('')});
    return sections;
  }
  window.peroAlphabets = Object.freeze({languages, options, hasInk, unique, gallerySections});
})();
