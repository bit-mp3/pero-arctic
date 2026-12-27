/**
 * Machine Controller Module for Pero Arctic
 * Handles Jogging, Pen Up/Down, Origin Zeroing, Grbl Console,
 * and high-speed motion settings.
 */

class MachineController {
  constructor() {
    this.currentStep = 10.0; // mm
    this._initEvents();
  }

  setStep(val) {
    this.currentStep = parseFloat(val);
    document.querySelectorAll('.btn-step').forEach(btn => {
      if (parseFloat(btn.getAttribute('data-step')) === this.currentStep) {
        btn.classList.add('active');
      } else {
        btn.classList.remove('active');
      }
    });
  }

  async sendManual(path, payload = {}) {
    try {
      const response = await fetch('/api/' + path, {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({link:window.visualizer?.link??null,...payload})
      });
      const result = await response.json();
      if (!response.ok || !result.success) {
        throw Error(result.error || 'Плоттер не подтвердил команду.');
      }
      return result;
    } catch (error) {
      this.logConsole(error.message, 'error');
      alert(error.message);
      return null;
    }
  }

  jog(dx, dy, dz) {
    const feed = parseFloat(document.getElementById('cfg-travel')?.value || 10000);
    return this.sendManual('jog', { dx, dy, dz, feed });
  }

  penUp() { return this.sendManual('pen', {action: 'up'}); }

  penDown() { return this.sendManual('pen', {action: 'down'}); }

  async setZero() {
    const link=window.visualizer?.link;
    const result=await this.sendManual('zero', {axes: 'XYZ'});
    if(result?.success)window.arcticOrigin?.acknowledge(link);
    return result;
  }

  returnZero() {
    const feed = parseFloat(document.getElementById('cfg-travel')?.value || 10000);
    return this.sendManual('return-zero', {feed});
  }

  updateUnlockControls() {
    const view = window.visualizer;
    const connected = !!window.app?.isConnected && !window.PERO_EMBEDDED_WRITER;
    const locked = view?.printRangeLocked || view?.isPaused || view?._alignmentActive || this._machineBusy;
    const disabled = !connected || locked || this._sleeping || this._unlocking;
    const reason = !connected ? 'Сначала подключите плоттер.' :
      locked ? 'Дождитесь завершения печати или остановки.' :
      this._sleeping ? 'Моторы уже отпущены (Sleep). Для начала выберите «Новая печать отсюда».' :
      this._unlocking ? 'Ожидание ответа контроллера…' : 'Снять аварию без перемещения пера ($X)';
    for (const id of ['btn-unlock', 'btn-unlock-print']) {
      const button = document.getElementById(id);
      if (!button) continue;
      if (button.disabled !== !!disabled) button.disabled = !!disabled;
      if (button.dataset.reason !== reason) {
        button.dataset.reason = reason;
        button.title = reason;
      }
      button.setAttribute('aria-busy', String(!!this._unlocking));
    }
    if (!connected || locked) this.showUnlockResult('');
    return !disabled;
  }

  showUnlockResult(text) {
    const status = document.getElementById('print-unlock-status');
    if (status && status.textContent !== text) status.textContent = text;
  }

  async unlock() {
    if (!this.updateUnlockControls()) return null;
    const epoch = window.visualizer?._requestEpoch;
    clearTimeout(this._unlockTimeout);
    this._unlocking = true;
    this.updateUnlockControls();
    this.showUnlockResult('Ожидание ответа контроллера…');
    try {
      const result = await this.sendManual('unlock');
      if (epoch === window.visualizer?._requestEpoch && window.app?.isConnected) {
        this.showUnlockResult(result?.success ? 'Контроллер подтвердил снятие аварии.' : 'Снятие аварии не подтверждено.');
        this._unlockTimeout = setTimeout(() => this.showUnlockResult(''), 5000);
      } else {
        this.showUnlockResult('');
      }
      return result;
    } finally {
      this._unlocking = false;
      this.updateUnlockControls();
    }
  }

  softReset() { return this.sendManual('reset'); }

  logConsole(msg, type = "info") {
    const box = document.getElementById('console-log');
    if (!box) return;
    const line = document.createElement('div');
    line.className = `log-line ${type}`;
    line.textContent = `[${new Date().toLocaleTimeString()}] ${msg}`;
    box.appendChild(line);
    box.scrollTop = box.scrollHeight;
  }

  clearConsole() {
    const box = document.getElementById('console-log');
    if (box) box.innerHTML = "";
  }

  updateCoordinates(mpos, wpos) {
    const xEl = document.getElementById('val-mpos-x');
    const yEl = document.getElementById('val-mpos-y');
    const zEl = document.getElementById('val-mpos-z');
    if (xEl && mpos) xEl.textContent = mpos[0].toFixed(2);
    if (yEl && mpos) yEl.textContent = mpos[1].toFixed(2);
    if (zEl && mpos) zEl.textContent = mpos[2].toFixed(2);
  }

  _initEvents() {
    // Step selector
    document.querySelectorAll('.btn-step').forEach(btn => {
      btn.addEventListener('click', (e) => {
        this.setStep(e.target.getAttribute('data-step'));
      });
    });

    // Jog buttons
    document.getElementById('jog-y-plus')?.addEventListener('click', () => this.jog(0, this.currentStep, 0));
    document.getElementById('jog-y-minus')?.addEventListener('click', () => this.jog(0, -this.currentStep, 0));
    document.getElementById('jog-x-plus')?.addEventListener('click', () => this.jog(this.currentStep, 0, 0));
    document.getElementById('jog-x-minus')?.addEventListener('click', () => this.jog(-this.currentStep, 0, 0));
    document.getElementById('btn-return-zero')?.addEventListener('click', () => this.returnZero());

    // Z and actions
    document.getElementById('btn-pen-up')?.addEventListener('click', () => this.penUp());
    document.getElementById('btn-pen-down')?.addEventListener('click', () => this.penDown());
    document.getElementById('btn-set-zero-all')?.addEventListener('click', () => this.setZero());
    document.getElementById('btn-unlock')?.addEventListener('click', () => this.unlock());
    document.getElementById('btn-unlock-print')?.addEventListener('click', () => this.unlock());
    this.updateUnlockControls();
    document.getElementById('btn-soft-reset')?.addEventListener('click', () => this.softReset());
    document.getElementById('btn-clear-console')?.addEventListener('click', () => this.clearConsole());

    // Speed sliders live display
    const feedSlider = document.getElementById('cfg-feed');
    const feedVal = document.getElementById('cfg-feed-val');
    if (feedSlider && feedVal) {
      feedSlider.addEventListener('input', (e) => {
        feedVal.textContent = `${e.target.value} мм/мин`;
        window.editor?.triggerRecompile();
      });
    }

    const travelSlider = document.getElementById('cfg-travel');
    const travelVal = document.getElementById('cfg-travel-val');
    if (travelSlider && travelVal) {
      travelSlider.addEventListener('input', (e) => {
        travelVal.textContent = `${e.target.value} мм/мин`;
        window.editor?.triggerRecompile();
      });
    }

    // Terminal command
    const cmdInput = document.getElementById('console-cmd-input');
    const sendBtn = document.getElementById('btn-send-cmd');
    const sendCmd = async () => {
      if (!cmdInput || !cmdInput.value.trim()) return;
      const cmd = cmdInput.value.trim();
      cmdInput.value = "";
      this.logConsole(`> ${cmd}`, "info");
      try {
        const res = await fetch('/api/command', {
          method: 'POST',
          headers: { 'Content-Type': 'application/json' },
          body: JSON.stringify({cmd,link:window.visualizer?.link??null})
        });
        const data = await res.json();
        if (!res.ok || data.success === false) throw Error(data.error || 'Команда отклонена');
        if (data.response) {
          data.response.split('\n').forEach(line => {
            if (line.trim()) this.logConsole(line, line.includes('error') ? 'error' : 'ok');
          });
        }
      } catch (e) {
        this.logConsole(`Ошибка: ${e}`, "error");
      }
    };
    sendBtn?.addEventListener('click', sendCmd);
    cmdInput?.addEventListener('keydown', (e) => {
      if (e.key === 'Enter') sendCmd();
    });
  }
}
