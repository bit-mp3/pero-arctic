using System;
using System.Diagnostics;
using System.Drawing;
using System.Drawing.Drawing2D;
using System.Globalization;
using System.IO;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace ArcticSetup
{
    internal static class Ink
    {
        internal static readonly bool Contrast = SystemInformation.HighContrast;
        internal static readonly Color Paper = Contrast ? SystemColors.Window : Color.FromArgb(246, 248, 253);
        internal static readonly Color White = Contrast ? SystemColors.Window : Color.White;
        internal static readonly Color Text = Contrast ? SystemColors.WindowText : Color.FromArgb(15, 33, 71);
        internal static readonly Color Muted = Contrast ? SystemColors.WindowText : Color.FromArgb(66, 85, 115);
        internal static readonly Color Blue = Contrast ? SystemColors.Highlight : Color.FromArgb(18, 74, 181);
        internal static readonly Color Border = Contrast ? SystemColors.WindowText : Color.FromArgb(210, 221, 241);
        internal static readonly Color Warning = Contrast ? SystemColors.WindowText : Color.FromArgb(157, 41, 32);

        internal static GraphicsPath Round(RectangleF r, float radius)
        {
            var path = new GraphicsPath();
            float d = Math.Min(radius * 2f, Math.Min(r.Width, r.Height));
            path.AddArc(r.Left, r.Top, d, d, 180, 90);
            path.AddArc(r.Right - d, r.Top, d, d, 270, 90);
            path.AddArc(r.Right - d, r.Bottom - d, d, d, 0, 90);
            path.AddArc(r.Left, r.Bottom - d, d, d, 90, 90);
            path.CloseFigure();
            return path;
        }
    }

    internal sealed class ActionButton : Button
    {
        private readonly bool primary;
        private bool hot;
        private bool down;

        internal ActionButton(bool isPrimary)
        {
            primary = isPrimary;
            UseVisualStyleBackColor = false;
            FlatStyle = FlatStyle.Flat;
            FlatAppearance.BorderSize = 0;
            Cursor = Cursors.Hand;
            BackColor = Ink.Paper;
            ForeColor = primary ? (Ink.Contrast ? SystemColors.HighlightText : Color.White) : Ink.Text;
            SetStyle(ControlStyles.UserPaint | ControlStyles.OptimizedDoubleBuffer, true);
        }

        protected override void OnMouseEnter(EventArgs e) { base.OnMouseEnter(e); hot = true; Invalidate(); }
        protected override void OnMouseLeave(EventArgs e) { base.OnMouseLeave(e); hot = false; down = false; Invalidate(); }
        protected override void OnMouseDown(MouseEventArgs e) { base.OnMouseDown(e); down = true; Invalidate(); }
        protected override void OnMouseUp(MouseEventArgs e) { base.OnMouseUp(e); down = false; Invalidate(); }

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.Clear(BackColor);
            g.SmoothingMode = SmoothingMode.AntiAlias;
            Color fill = primary ? Ink.Blue : Ink.White;
            if (!Ink.Contrast && Enabled && (hot || down))
                fill = primary ? (down ? Color.FromArgb(13, 43, 111) : Color.FromArgb(13, 57, 148))
                               : Color.FromArgb(229, 236, 253);
            if (!Enabled) fill = Ink.Contrast ? SystemColors.Window : Ink.Border;
            var bounds = new RectangleF(1, 1, Width - 3, Height - 3);
            using (var shape = Ink.Round(bounds, Height * .22f))
            using (var brush = new SolidBrush(fill))
            using (var border = new Pen(primary ? fill : (Ink.Contrast ? Ink.Text : Color.FromArgb(164, 183, 214)), 1.2f))
            {
                g.FillPath(brush, shape);
                g.DrawPath(border, shape);
            }
            Color label = Enabled ? ForeColor : (Ink.Contrast ? SystemColors.GrayText : Ink.Muted);
            TextRenderer.DrawText(g, Text, Font, ClientRectangle, label,
                TextFormatFlags.HorizontalCenter | TextFormatFlags.VerticalCenter | TextFormatFlags.SingleLine);
            if (Focused && ShowFocusCues)
            {
                using (var border = new Pen(label, 1.5f))
                using (var outline = Ink.Round(new RectangleF(5, 5, Width - 11, Height - 11), Height * .16f))
                    g.DrawPath(border, outline);
            }
        }
    }

    internal sealed class Meter : Control
    {
        internal int Percent;
        internal Meter()
        {
            DoubleBuffered = true;
            AccessibleRole = AccessibleRole.ProgressBar;
            TabStop = false;
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            Graphics g = e.Graphics;
            g.Clear(Ink.White);
            g.SmoothingMode = SmoothingMode.AntiAlias;
            float w = Width - 1;
            float h = Height - 1;
            using (var bg = Ink.Round(new RectangleF(0, 0, w, h), h / 2))
            using (var brush = new SolidBrush(Ink.Border))
                g.FillPath(brush, bg);
            if (Percent > 0)
            {
                using (var fg = Ink.Round(new RectangleF(0, 0, Math.Max(1f, w * Percent / 100f), h), h / 2))
                using (var brush = new SolidBrush(Ink.Blue))
                    g.FillPath(brush, fg);
            }
        }
    }

    internal sealed partial class SetupWindow : Form
    {
        private enum Mode { Ready, Running, Retry, Runtime, Done }
        private Mode state;
        private readonly bool removing;
        private readonly float scale;
        private readonly Label heading;
        private readonly Label body;
        private readonly Label folder;
        private readonly Label summary;
        private readonly Label amount;
        private readonly CheckBox desktop;
        private readonly LinkLabel link;
        private readonly ActionButton primary;
        private readonly ActionButton secondary;
        private readonly Meter bar;
        private CancellationTokenSource active;
        private bool closing;
        private bool finalizing;

        internal SetupWindow(bool remove) : this(remove, 0) {}

        private SetupWindow(bool remove, float previewScale)
        {
            removing = remove;
            Text = remove ? "Удаление «Перо Arctic»" : "Установка «Перо Arctic»";
            AccessibleName = Text;
            AutoScaleMode = AutoScaleMode.None;
            using (Graphics canvas = Graphics.FromHwnd(IntPtr.Zero)) scale = canvas.DpiX / 96f;
            if (previewScale > 0) scale = previewScale;
            FormBorderStyle = FormBorderStyle.FixedSingle;
            MaximizeBox = false;
            MinimizeBox = true;
            StartPosition = FormStartPosition.CenterScreen;
            DoubleBuffered = true;
            BackColor = Ink.White;
            ForeColor = Ink.Text;
            Font = TypeAt(10.5f, false);
            Icon = Icon.ExtractAssociatedIcon(Application.ExecutablePath);
            ClientSize = new Size(Px(600), Px(410));
            AutoScroll = true;
            AutoScrollMinSize = ClientSize;
            Size screen = Screen.PrimaryScreen.WorkingArea.Size;
            if (screen.Height < Height || screen.Width < Width)
                Size = new Size(Math.Min(screen.Width, Width + SystemInformation.VerticalScrollBarWidth),
                                Math.Min(screen.Height, Height));

            var brand = Copy("Перо Arctic", 94, 19, 252, 37, 17.5f, true, Ink.Text);
            brand.BackColor = Ink.Paper;
            var version = Copy("Windows x64     /     " + Release.Version, 95, 55, 246, 24, 9.4f, false, Ink.Muted);
            version.BackColor = Ink.Paper;
            heading = Copy("", 34, 120, 532, 38, 17, true, Ink.Text);
            body = Copy("", 35, 162, 532, 58, 11, false, Ink.Muted);
            body.TextAlign = ContentAlignment.TopLeft;
            folder = Copy(@"%LOCALAPPDATA%\Programs\PeroArctic", 35, 219, 530, 28, 10.5f, false, Ink.Text);
            folder.AccessibleName = "Папка приложения " + folder.Text;
            desktop = new CheckBox {
                Text = "Добавить ярлык на рабочий стол", Bounds = Box(36, 264, 527, 38),
                BackColor = Ink.White, ForeColor = Ink.Text, Checked = true, TabIndex = 0,
                UseVisualStyleBackColor = false
            };
            Controls.Add(desktop);
            bar = new Meter { Bounds = Box(37, 235, 526, 12) };
            Controls.Add(bar);
            summary = Copy("", 35, 254, 355, 32, 10.5f, false, Ink.Muted);
            amount = Copy("", 392, 254, 174, 32, 11, true, Ink.Blue);
            amount.TextAlign = ContentAlignment.MiddleRight;
            link = new LinkLabel {
                Bounds = Box(35, 247, 526, 42), ForeColor = Ink.Blue, BackColor = Ink.White, LinkColor = Ink.Blue, TabIndex = 1,
                ActiveLinkColor = Ink.Text, VisitedLinkColor = Ink.Blue, TextAlign = ContentAlignment.MiddleLeft
            };
            link.LinkClicked += delegate
            {
                try { Process.Start(new ProcessStartInfo(state == Mode.Runtime ? Program.RuntimeLink : Package.AssetUrl) { UseShellExecute = true }); }
                catch (Exception) { body.Text = "Не удалось открыть браузер. Проверьте параметры Windows."; }
            };
            Controls.Add(link);
            primary = new ActionButton(true) {
                Bounds = Box(343, 346, 221, 46), Font = TypeAt(11, true), TabIndex = 2
            };
            secondary = new ActionButton(false) {
                Bounds = Box(192, 346, 140, 46), Font = TypeAt(10.5f, false), TabIndex = 3
            };
            Controls.Add(primary);
            Controls.Add(secondary);
            primary.Click += OnPrimary;
            secondary.Click += delegate { if (state == Mode.Running) Stop(false); else Close(); };
            AcceptButton = primary;
            CancelButton = secondary;
            // Do not assign DialogResult.Cancel: during a transfer the secondary
            // action cancels the pending operation without destroying the window.
            secondary.DialogResult = DialogResult.None;
            FormClosing += delegate(object sender, FormClosingEventArgs e) {
                if (active == null) return;
                e.Cancel = true;
                Stop(true);
            };
            Ready();
        }

        private int Px(int units) { return (int)Math.Round(units * scale); }
        private Rectangle Box(int x, int y, int w, int h) { return new Rectangle(Px(x), Px(y), Px(w), Px(h)); }
        private Font TypeAt(float size, bool semibold)
        {
            return new Font(semibold ? "Segoe UI Semibold" : "Segoe UI", size * scale * 96f / 72f,
                FontStyle.Regular, GraphicsUnit.Pixel);
        }

        private Label Copy(string text, int x, int y, int w, int h, float size, bool semibold, Color color)
        {
            var label = new Label { Text = text, AutoSize = false, Bounds = Box(x, y, w, h),
                TextAlign = ContentAlignment.MiddleLeft, Font = TypeAt(size, semibold),
                BackColor = Ink.White, ForeColor = color, UseMnemonic = false };
            Controls.Add(label);
            return label;
        }

        protected override void OnPaint(PaintEventArgs e)
        {
            base.OnPaint(e);
            Graphics g = e.Graphics;
            g.TranslateTransform(AutoScrollPosition.X, AutoScrollPosition.Y);
            g.SmoothingMode = SmoothingMode.AntiAlias;
            using (var paper = new SolidBrush(Ink.Paper))
            using (var edge = new Pen(Ink.Border, 1))
            {
                g.FillRectangle(paper, Box(0, 0, 600, 98));
                g.FillRectangle(paper, Box(0, 328, 600, 82));
                g.DrawLine(edge, 0, Px(98), Px(600), Px(98));
                g.DrawLine(edge, 0, Px(328), Px(600), Px(328));
            }
            if (Icon != null) g.DrawIcon(Icon, Box(36, 27, 44, 44));
            if (Ink.Contrast) return;
            // A small single-stroke path above the fold refers to a plotter's
            // actual pen motion. Keep this purely decorative and stationary.
            g.ScaleTransform(scale, scale);
            using (var dots = new SolidBrush(Color.FromArgb(196, 209, 235)))
                for (int x = 349; x < 608; x += 16)
                    for (int y = 9; y <= 91; y += 16) g.FillEllipse(dots, x, y, 2, 2);
            using (var path = new GraphicsPath())
            using (var pen = new Pen(Ink.Blue, 2.7f))
            using (var ink = new SolidBrush(Ink.Blue))
            {
                pen.StartCap = pen.EndCap = LineCap.Round;
                pen.LineJoin = LineJoin.Round;
                path.AddBezier(360, 66, 383, 69, 398, 54, 411, 37);
                path.AddBezier(411, 37, 440, -1, 424, 52, 405, 60);
                path.AddBezier(405, 60, 381, 70, 430, 73, 443, 45);
                path.AddBezier(443, 45, 445, 41, 438, 62, 442, 62);
                path.AddBezier(442, 62, 453, 62, 468, 41, 473, 45);
                path.AddBezier(473, 45, 477, 49, 464, 58, 477, 56);
                path.AddBezier(477, 56, 489, 55, 505, 39, 516, 21);
                path.AddBezier(516, 21, 526, 10, 527, 32, 496, 52);
                path.AddBezier(496, 52, 469, 72, 524, 68, 531, 50);
                path.AddBezier(531, 50, 537, 38, 532, 62, 543, 56);
                path.AddBezier(543, 56, 549, 54, 556, 49, 565, 41);
                g.DrawPath(pen, path);
                g.FillEllipse(ink, 560, 36, 10, 10);
            }
        }

        private void SetMode(Mode mode, string title, string description, string next)
        {
            state = mode;
            heading.Text = title;
            heading.ForeColor = mode == Mode.Retry ? Ink.Warning : Ink.Text;
            body.Text = description;
            folder.Visible = mode == Mode.Ready || (mode == Mode.Done && !removing);
            desktop.Visible = mode == Mode.Ready && !removing;
            bar.Visible = summary.Visible = amount.Visible = mode == Mode.Running;
            link.Visible = !removing && (mode == Mode.Runtime || mode == Mode.Retry);
            link.Text = mode == Mode.Runtime ? "Скачать WebView2 с сайта Microsoft" : "Скачать ZIP с GitHub";
            bool busy = mode == Mode.Running;
            primary.Visible = !busy;
            primary.Text = next;
            secondary.Visible = mode != Mode.Done || !removing;
            secondary.Enabled = true;
            secondary.Bounds = Box(busy ? 424 : 192, 346, 140, 46);
            secondary.Text = busy ? "Отменить" : (mode == Mode.Done || mode == Mode.Retry ? "Закрыть" : "Отмена");
            bool confirmRemoval = removing && mode != Mode.Done && !busy;
            AcceptButton = busy ? null : (confirmRemoval ? secondary : primary);
            CancelButton = removing && mode == Mode.Done ? primary : secondary;
            secondary.DialogResult = primary.DialogResult = DialogResult.None;
            if (!busy) ActiveControl = confirmRemoval ? secondary : primary;
        }

        private void Ready()
        {
            if (removing)
                SetMode(Mode.Ready, "Удалить «Перо Arctic»?",
                    "Программа и её ярлыки будут удалены. Проекты, настройки и ваши почерки сохранятся.", "Удалить");
            else
                SetMode(Mode.Ready, "Установка для текущего пользователя",
                    "С GitHub загрузятся приложение и почерки (" + ProgressInfo.Size(Release.DownloadBytes) +
                    ").\nПосле установки они займут " + ProgressInfo.Size(Release.InstalledBytes) + " на диске.", "Скачать и установить");
        }

        private void RuntimeNeeded()
        {
            SetMode(Mode.Runtime, "Нужен Microsoft Edge WebView2",
                "Установите компонент Evergreen WebView2 Runtime с сайта Microsoft. Затем вернитесь к установке «Перо».", "Проверить снова");
        }

        private void BeginOperation()
        {
            finalizing = false;
            SetMode(Mode.Running, removing ? "Подготовка удаления" : "Соединение с GitHub",
                removing ? "Ваши проекты и настройки сохранятся." :
                    "После загрузки сверим контрольную сумму и распакуем файлы в папку приложения.", "");
            OnProgress(new ProgressInfo(heading.Text, 0, ""));
        }

        private void Complete(string note)
        {
            if (note.Length == 0) note = removing ? "Проекты, почерки и настройки сохранены."
                : "Приложение готово к работе. Для редактирования документа интернет не нужен.";
            SetMode(Mode.Done, removing ? "Приложение удалено" : "«Перо Arctic» установлено", note,
                removing ? "Готово" : "Открыть Перо");
        }

        private void OnProgress(ProgressInfo info)
        {
            if (active == null || active.IsCancellationRequested) return;
            if (info.Percent >= 98) finalizing = true;
            secondary.Enabled = !finalizing;
            heading.Text = info.Stage;
            amount.Text = (removing ? "Удаление " : "Установка ") + info.Percent.ToString(CultureInfo.CurrentCulture) + " %";
            summary.Text = info.Detail;
            bar.Percent = info.Percent;
            bar.AccessibleName = info.Stage + ", " + amount.Text;
            bar.Invalidate();
        }

        private void Stop(bool close)
        {
            closing |= close;
            if (active == null || finalizing) return;
            secondary.Enabled = false;
            heading.Text = "Отмена…";
            active.Cancel();
        }

        private async void OnPrimary(object sender, EventArgs e)
        {
            if (state == Mode.Running || active != null) return;
            if (state == Mode.Done)
            {
                if (!removing)
                {
                    try
                    {
                        SafePath.Check(Deployment.Executable);
                        Process.Start(new ProcessStartInfo(Deployment.Executable) {
                            WorkingDirectory = Deployment.Root, UseShellExecute = false
                        });
                    }
                    catch (Exception) { body.Text = "Запуск не удался. Проверьте папку приложения и повторите попытку."; return; }
                }
                Close();
                return;
            }
            if (!removing && !Program.WebViewAvailable()) { RuntimeNeeded(); return; }
            bool addDesktop = desktop.Checked;
            using (var cancellation = new CancellationTokenSource())
            {
                active = cancellation;
                BeginOperation();
                var progress = new Progress<ProgressInfo>(OnProgress);
                try
                {
                    CancellationToken token = active.Token;
                    string note = await Task.Run(() => Deployment.Execute(removing, addDesktop, progress, token));
                    Complete(note);
                }
                catch (Exception error)
                {
                    if (cancellation.IsCancellationRequested && error is OperationCanceledException)
                    {
                        Ready();
                        heading.Text = removing ? "Удаление отменено" : "Загрузка отменена";
                        primary.Text = "Повторить";
                    }
                    else
                        SetMode(Mode.Retry, removing ? "Удаление остановлено" : "Установка остановлена",
                            Program.Message(error), "Повторить");
                }
                finally { active = null; }
            }
            if (closing) Close();
        }
    }
}
