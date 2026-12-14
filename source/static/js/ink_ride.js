(() => {
  const byId = id => document.getElementById(id);
  const targetAt = 0.76;
  const targetRadius = 0.10;
  const games = {
    checkpoint: { instructions: 'Поставь точку, когда перо попадёт в метку.', action: 'Поставить точку', score: 'Попадания' },
    race: { instructions: 'Нажимай «Рывок» или пробел, чтобы обогнать тень.', action: 'Рывок', score: 'Победы' },
    guess: { instructions: 'Выбери, с какой точки плоттер начнёт штрих.', action: 'Точка 1', score: 'Угадано' },
  };

  function makeTrack(stroke, width, height) {
    if (!Array.isArray(stroke) || stroke.length < 2) return null;
    let minX = Infinity, maxX = -Infinity, minY = Infinity, maxY = -Infinity;
    const marks = [];
    let distance = 0;
    for (const [x, y] of stroke) {
      if (!Number.isFinite(x) || !Number.isFinite(y)) return null;
      const previous = marks.at(-1);
      if (previous) {
        const delta = Math.hypot(x - previous.x, y - previous.y);
        if (!delta) continue;
        distance += delta;
      }
      marks.push({ x, y, distance });
      minX = Math.min(minX, x);
      maxX = Math.max(maxX, x);
      minY = Math.min(minY, y);
      maxY = Math.max(maxY, y);
    }
    if (distance < 0.35) return null;

    const scale = Math.min((width - 144) / Math.max(0.01, maxX - minX),
      (height - 84) / Math.max(0.01, maxY - minY));
    for (const mark of marks) {
      mark.x = (mark.x - (minX + maxX) / 2) * scale + width / 2;
      mark.y = (mark.y - (minY + maxY) / 2) * scale + height / 2;
    }
    const border = new Path2D();
    border.moveTo(marks[0].x, marks[0].y);
    for (const mark of marks.slice(1)) border.lineTo(mark.x, mark.y);
    const track = { marks, border, distance, duration: Math.min(3600, 1950 + distance * 19) };
    const start = targetAt - targetRadius;
    const end = targetAt + targetRadius;
    const first = position(track, start), last = position(track, end);
    const zone = new Path2D();
    zone.moveTo(first.x, first.y);
    for (const mark of marks) {
      if (mark.distance > start * distance && mark.distance < end * distance) zone.lineTo(mark.x, mark.y);
    }
    zone.lineTo(last.x, last.y);
    track.zone = zone;
    return track;
  }

  function position(track, fraction) {
    const distance = fraction * track.distance;
    const marks = track.marks;
    let low = 1, high = marks.length - 1;
    while (low < high) {
      const mid = (low + high) >> 1;
      if (marks[mid].distance < distance) low = mid + 1;
      else high = mid;
    }
    const a = marks[low - 1], b = marks[low];
    const t = (distance - a.distance) / (b.distance - a.distance);
    return { x: a.x + (b.x - a.x) * t, y: a.y + (b.y - a.y) * t };
  }

  class InkRide {
    constructor(panel) {
      this.panel = panel;
      this.canvas = byId('ink-ride-canvas');
      this.ctx = this.canvas.getContext('2d');
      this.openButton = byId('btn-ink-ride');
      this.startButton = byId('ink-ride-start');
      this.hitButton = byId('ink-ride-hit');
      this.secondButton = byId('ink-ride-second');
      this.stepButton = byId('ink-ride-step');
      this.modeSelect = byId('ink-ride-mode');
      this.mode = this.modeSelect.value;
      this.hint = byId('ink-ride-target');
      this.score = byId('ink-ride-score');
      this.feedback = byId('ink-ride-feedback');
      this.preview = document.querySelector('.simulation-sheet') || byId('sim-canvas');
      this.pane = byId('tab-visualizer');
      this.stopControls = byId('print-stop-controls');
      this.stopAnchor = document.createComment('Print stop and unlock controls');
      this.stopControls.before(this.stopAnchor);
      this.reducedMotion = matchMedia('(prefers-reduced-motion: reduce)');
      this.tick = this.tick.bind(this);
      this.reset();

      this.openButton.addEventListener('click', () => this.toggle());
      byId('ink-ride-close').addEventListener('click', () => this.toggle());
      this.startButton.addEventListener('click', () => this.startOrPause());
      this.hitButton.addEventListener('click', () => this.hit());
      this.secondButton.addEventListener('click', () => this.hit(2));
      this.stepButton.addEventListener('click', () => this.advance(0.16));
      this.modeSelect.addEventListener('change', () => this.selectGame());
      this.panel.addEventListener('keydown', event => {
        if (event.key === 'Escape' && event.target !== this.modeSelect) {
          event.stopPropagation();
          this.toggle();
        }
        if (this.mode === 'guess' && event.target !== this.modeSelect && ['1', '2'].includes(event.key)) {
          event.preventDefault();
          this.hit(Number(event.key));
        }
      });
      this.reducedMotion.addEventListener('change', () => this.pause());
      document.addEventListener('visibilitychange', () => {
        if (document.hidden) this.pause();
      });
      new MutationObserver(() => {
        if (!this.pane.classList.contains('active')) this.pause();
      }).observe(this.pane, { attributes: true, attributeFilter: ['class'] });
    }

    reset() {
      this.pause();
      this.track = null;
      this.source = null;
      this.index = 0;
      this.progress = 0;
      this.ghost = 0;
      this.hits = 0;
      this.attempts = 0;
      this.streak = 0;
      this.marked = false;
      this.updateButtons();
      this.updateScore();
    }

    selectGame() {
      this.mode = this.modeSelect.value;
      byId('ink-ride-title').textContent = this.modeSelect.selectedOptions[0].textContent;
      byId('ink-ride-instructions').textContent = games[this.mode].instructions;
      this.feedback.textContent = '';
      this.reset();
      this.draw();
    }

    toggle() {
      const open = this.panel.hidden;
      this.panel.hidden = !open;
      this.preview.hidden = open;
      this.openButton.setAttribute('aria-expanded', String(open));
      if (open) {
        byId('ink-ride-stop-slot').append(this.stopControls);
        this.selectGame();
        this.startButton.focus();
      } else {
        this.stopAnchor.after(this.stopControls);
        this.pause();
        window.visualizer?.render();
        this.openButton.focus();
      }
    }

    startOrPause() {
      if (this.running) {
        this.pause();
        return;
      }
      const visualizer = window.visualizer;
      if (!visualizer) return;
      if (!this.track || this.source !== visualizer.strokes) {
        this.reset();
        this.source = visualizer.strokes;
        this.index = visualizer.isStreaming
          ? Math.max(visualizer.lastStreamingStrokeIndex, visualizer.startStrokeIndex)
          : visualizer.startStrokeIndex;
        this.end = Math.min(this.source.length, visualizer.endStrokeIndex + 1);
        if (!this.nextTrack()) {
          this.feedback.textContent = 'На выбранной части листа пока нет штрихов для заезда.';
          this.draw();
          return;
        }
      }
      this.running = true;
      this.lastTime = 0;
      this.feedback.textContent = this.mode !== 'checkpoint' ? games[this.mode].instructions : this.reducedMotion.matches
        ? 'Шаг передвигает перо. Поставь точку, когда оно внутри метки.'
        : 'Поймай перо внутри золотой метки.';
      this.updateButtons();
      this.draw();
      if (this.mode === 'checkpoint' && this.reducedMotion.matches) this.stepButton.focus();
      else this.hitButton.focus();
      if (this.mode === 'race' || (this.mode === 'checkpoint' && !this.reducedMotion.matches)) {
        this.frame = requestAnimationFrame(this.tick);
      }
    }

    pause() {
      this.running = false;
      cancelAnimationFrame(this.frame);
      this.frame = 0;
      this.updateButtons();
    }

    nextTrack() {
      this.track = null;
      while (this.index < this.end && !this.track) {
        this.track = makeTrack(this.source[this.index++], this.canvas.width, this.canvas.height);
        if (this.mode === 'guess' && this.track) {
          const first = this.track.marks[0], last = this.track.marks.at(-1);
          if (Math.hypot(first.x - last.x, first.y - last.y) < 68) this.track = null;
        }
      }
      this.progress = 0;
      this.ghost = 0;
      this.firstLabel = this.mode === 'guess' && Math.random() < 0.5 ? 2 : 1;
      this.marked = false;
      return Boolean(this.track);
    }

    tick(time) {
      if (!this.running || !this.checkSource()) return;
      const elapsed = this.lastTime ? Math.min(50, time - this.lastTime) : 0;
      this.lastTime = time;
      const amount = elapsed / this.track.duration;
      if (this.mode === 'race') this.moveGhost(amount);
      else this.advance(amount);
      if (this.running) this.frame = requestAnimationFrame(this.tick);
    }

    advance(amount) {
      if (!this.running || !this.track || !this.checkSource()) return;
      this.progress += amount;
      if (this.progress >= 1) {
        if (!this.marked) this.record(false);
        this.finishRound();
      }
      this.draw();
    }

    moveGhost(amount) {
      this.ghost += amount;
      if (this.ghost >= 1) {
        this.record(false);
        this.finishRound();
      } else if (!this.reducedMotion.matches) this.draw();
    }

    finishRound() {
      if (!this.nextTrack()) {
        this.pause();
        this.feedback.textContent = 'Заезд завершён.';
      }
      this.updateButtons();
      this.draw();
    }

    hit(choice = 1) {
      if (!this.running || !this.track || !this.checkSource()) return;
      if (this.mode === 'race') {
        this.progress = Math.min(1, this.progress + 0.14);
        if (this.progress === 1) {
          this.record(true);
          this.finishRound();
        } else this.draw();
        return;
      }
      if (this.mode === 'guess') {
        if (this.marked) {
          if (choice === 1) this.finishRound();
          return;
        }
        this.marked = true;
        this.record(choice === this.firstLabel);
        this.updateButtons();
        this.hitButton.focus();
        this.draw();
        return;
      }
      if (this.marked) return;
      this.marked = true;
      this.record(this.inTarget());
      this.draw();
    }

    checkSource() {
      if (window.visualizer?.strokes === this.source) return true;
      this.reset();
      this.feedback.textContent = 'Траектория листа изменилась. Начни новый заезд.';
      this.draw();
      return false;
    }

    inTarget() {
      return Math.abs(this.progress - targetAt) <= targetRadius;
    }

    record(hit) {
      this.attempts++;
      this.streak = hit ? this.streak + 1 : 0;
      if (hit) this.hits++;
      this.updateScore();
      if (this.mode === 'race') {
        this.feedback.textContent = hit ? 'Ты опередил тень!' : 'Тень пришла первой.';
        return;
      }
      if (this.mode === 'guess') {
        this.feedback.textContent = hit ? 'Верно!' : `Плоттер начнёт с точки ${this.firstLabel}.`;
        return;
      }
      this.feedback.textContent = hit ? 'Точно в метку!' : 'Метка пропущена. Следующий штрих.';
    }

    updateButtons() {
      this.startButton.textContent = this.running ? 'Пауза игры' : this.track ? 'Продолжить заезд' : 'Начать заезд';
      this.hitButton.textContent = this.mode === 'guess' && this.marked ? 'Следующий штрих' : games[this.mode].action;
      this.hitButton.disabled = !this.running;
      this.secondButton.hidden = this.mode !== 'guess' || this.marked;
      this.secondButton.disabled = !this.running;
      this.stepButton.hidden = this.mode !== 'checkpoint' || !this.reducedMotion.matches;
      this.stepButton.disabled = !this.running;
    }

    updateScore() {
      const streak = this.streak > 1 ? ` · Серия ${this.streak}` : '';
      this.score.textContent = `${games[this.mode].score} ${this.hits} из ${this.attempts}${streak}`;
    }

    draw() {
      const ctx = this.ctx;
      ctx.clearRect(0, 0, this.canvas.width, this.canvas.height);
      this.hint.hidden = this.mode !== 'checkpoint';
      const ready = this.running && !this.marked && this.inTarget();
      if (ready !== this.wasReady) {
        this.hint.textContent = ready ? 'Точка сейчас' : 'Метка на штрихе';
        this.wasReady = ready;
      }
      if (!this.track) return;

      ctx.lineCap = 'round';
      ctx.lineJoin = 'round';
      ctx.strokeStyle = '#c2d3ca';
      ctx.lineWidth = 10;
      ctx.stroke(this.track.border);

      if (this.mode === 'race') {
        this.drawMarker(position(this.track, this.ghost), '#eaa955', 11);
        this.drawMarker(position(this.track, this.progress), '#20754c', 9);
        return;
      }
      if (this.mode === 'guess') {
        this.drawEndpoint(this.track.marks[0], this.firstLabel, this.marked);
        this.drawEndpoint(this.track.marks.at(-1), 3 - this.firstLabel, false);
        return;
      }
      ctx.strokeStyle = '#3f6758';
      ctx.lineWidth = 2;
      ctx.stroke(this.track.border);

      ctx.strokeStyle = ready ? '#e8a441' : '#f3c47c';
      ctx.lineWidth = 10;
      ctx.stroke(this.track.zone);

      const gate = position(this.track, targetAt);
      ctx.beginPath();
      ctx.arc(gate.x, gate.y, 19, 0, Math.PI * 2);
      ctx.lineWidth = ready ? 5 : 3;
      ctx.strokeStyle = ready ? '#865012' : '#a65e11';
      ctx.stroke();

      this.drawMarker(position(this.track, this.progress), ready ? '#ffce77' : '#20754c', 9);
    }

    drawMarker(pen, color, radius) {
      const ctx = this.ctx;
      ctx.beginPath();
      ctx.arc(pen.x, pen.y, radius, 0, Math.PI * 2);
      ctx.fillStyle = color;
      ctx.fill();
      ctx.strokeStyle = '#153728';
      ctx.lineWidth = 2;
      ctx.stroke();
    }

    drawEndpoint(mark, label, revealed) {
      this.drawMarker(mark, revealed ? '#20754c' : '#fcfefa', 17);
      this.ctx.font = 'bold 19px system-ui';
      this.ctx.textAlign = 'center';
      this.ctx.textBaseline = 'middle';
      this.ctx.fillStyle = revealed ? '#fff' : '#18392d';
      this.ctx.fillText(String(label), mark.x, mark.y);
    }
  }

  window.addEventListener('DOMContentLoaded', () => new InkRide(byId('ink-ride')));
})();
