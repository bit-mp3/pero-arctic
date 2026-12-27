/* The menu never owns print controls. Closing it must not invoke the job shortcut. */
(() => {
  const menu = document.getElementById('print-more');
  if (!menu || window.PERO_TEXT_DRAFT || window.PERO_EMBEDDED_WRITER) return;
  const trigger = document.getElementById('print-more-button');
  const dismiss = e => {
    if (menu.open && !menu.contains(e.target)) menu.open = false;
  };
  document.addEventListener('pointerdown', dismiss, true);
  document.addEventListener('focusin', dismiss, true);
  window.addEventListener('keydown', e => {
    if (!menu.open || e.key !== 'Escape') return;
    e.preventDefault();
    e.stopPropagation();
    menu.open = false;
    trigger.focus();
  }, true);
  document.getElementById('btn-ink-ride').addEventListener('click', () => { menu.open = false; });
})();
