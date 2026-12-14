(() => {
  function init() {
    if (window.PERO_TEXT_DRAFT) return;
    const ribbon = document.querySelector('#editor-ribbon .ribbon-top');
    if (!ribbon) return;

    const button = document.createElement('button');
    button.id = 'open-text-editor';
    button.type = 'button';
    button.className = 'btn btn-sm btn-tool';
    button.textContent = 'Редактор текста';
    button.title = 'Открыть текстовый редактор на рабочем листе';
    button.disabled = true;
    ribbon.insertBefore(button, ribbon.querySelector('.ribbon-tabs'));
  }

  if (document.readyState === 'loading') {
    window.addEventListener('DOMContentLoaded', init);
  } else {
    init();
  }
})();
