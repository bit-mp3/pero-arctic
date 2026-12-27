/* Node check of protected ranges and word-local corrections, no network. */
'use strict';
const assert=require('node:assert/strict');
const proof=require('../source/static/js/proofreading.js');
const model=require('../source/static/js/writing_tools.js');

const text='📎 Приввет \x60ошбика\x60 прверка. \n'+
  '$\\alpha=mistakke$ $$\\frac{неверрно}{тест}$$ \\(wrong\\) \\[wrong\\] \n'+
  'https://test.site/Приввет mail@пример.рф ftp://example.com \n'+
  '\x60\x60\x60python\nprint("неверрно")\n\x60\x60\x60\n'+
  '![фотто](риссунок.png){width=60} [website](https://arctic.net) \n'+
  'world \\newpage mistakke по-русски café 55abc var_one hello2';
const found=proof.words(text,0,text.length,model);
assert.deepEqual(found.map(r=>r.value),['Приввет','прверка','world','mistakke','по-русски','café']);
assert.equal(found[0].a,3);
assert.equal(found[0].b,10);
assert.equal(proof.words(text,4,10,model).length,0);
assert.deepEqual(proof.words(text,3,10,model).map(r=>r.value),['Приввет']);
const styles=[{alignment:'center',inline_runs:[{start:3,end:10,bold:true}]}];
const result=proof.build(text,styles,new Map([[found[0],'Привет'],[found[1],'проверка']]),model);
assert.deepEqual(result.styles[0],{alignment:'center',inline_runs:[{start:3,end:9,bold:true}]});
assert.equal(result.text,text.replace('Приввет','Привет').replace('прверка','проверка'));
assert.equal(result.move(found[0].b),9);
assert.equal(result.move(text.length),result.text.length);
assert.throws(()=>proof.build(text,styles,new Map([[found[0],'$bad$']]),model));
assert.throws(()=>proof.build('different',styles,new Map([[found[0],'Привет']]),model));
const bilingual=proof.batches(found,'mixed');
assert.deepEqual([...bilingual.get('ru-RU').keys()],['Приввет','прверка','по-русски']);
assert.deepEqual([...proof.batches(found,'en-US').get('en-US').keys()],[...bilingual.get('en-US').keys()]);
const pairs=proof.words('Приввет Приввет',0,15,model);
assert.equal(proof.batches(pairs,'ru-RU').get('ru-RU').get('Приввет').length,2);
assert.equal(proof.build('Приввет Приввет',[],new Map([[pairs[1],'Привет']]),model).text,'Приввет Привет');
console.log('PASS UTF-16, marked-up text, blocks, bilingual grouping, inline formatting and exact occurrences');
