/* One selector for the three presentations of the same document. */
(() => {
  function init() {
    if (window.PERO_TEXT_DRAFT || window.PERO_EMBEDDED_WRITER) return;
    const ribbon = document.querySelector('#editor-ribbon .ribbon-top');
    if (!ribbon || document.getElementById('document-view-mode')) return;
    const label = document.createElement('label');
    label.className = 'document-view-switch';
    label.innerHTML = '<svg aria-hidden="true" width="17" height="17" viewBox="0 0 20 20" fill="none" stroke="currentColor" stroke-width="1.5"><rect x="2" y="3" width="16" height="14" rx="2"/><path d="M10 3v14M5 7h2M5 10h2M13 7h2M13 10h2"/></svg>';
    const mode = document.createElement('select');
    mode.id = 'document-view-mode';
    mode.setAttribute('aria-label', 'Вид рабочего листа');
    mode.setAttribute('aria-controls', 'writer-pane plotter-pane');
    mode.disabled = true;
    for (const [value, name] of [['writer','Только текст'],['split','Текст + почерк'],['ink','Только почерк']]) {
      mode.add(new Option(name, value));
    }
    mode.value = 'ink';
    label.append(mode);
    ribbon.insertBefore(label, ribbon.querySelector('.ribbon-tabs'));
  }
  if (document.readyState === 'loading') window.addEventListener('DOMContentLoaded', init);
  else init();
})();
