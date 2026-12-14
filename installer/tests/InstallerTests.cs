#if OFFLINE_TEST
using System;
using System.Collections.Generic;
using System.Drawing;
using System.Drawing.Imaging;
using System.Globalization;
using System.IO;
using System.Net;
using System.Net.Http;
using System.Text;
using System.Threading;
using System.Threading.Tasks;
using System.Windows.Forms;

namespace ArcticSetup
{
    // Test-only entry point. No Application.Run, WebView2 lookup, network, shell
    // registration, app launch or live installation. All files stay in output.
    internal static class InstallerTests
    {
        private static int assertions;

        internal static void Require(bool condition, string name)
        {
            if (!condition) throw new InvalidOperationException(name);
            assertions++;
        }

        private static void Reject(Action operation, string name)
        {
            try { operation(); }
            catch (SetupFailure) { assertions++; return; }
            throw new InvalidOperationException(name);
        }

        // A fake handler never opens a socket. Reuse the production response
        // validation, redirect logic and copy loop with a local ZIP stream.
        private sealed class TransferProbe : HttpMessageHandler, IProgress<ProgressInfo>
        {
            public string Archive;
            public string Scenario;
            public int Requests;
            public int Percent;
            private const string Cdn = "https://release-assets.githubusercontent.com/payload";

            public void Report(ProgressInfo info) { Percent = info.Percent; }

            protected override Task<HttpResponseMessage> SendAsync(HttpRequestMessage request, CancellationToken token)
            {
                token.ThrowIfCancellationRequested();
                if (request.RequestUri.AbsoluteUri != (Requests == 0 ? Package.AssetUrl : Cdn))
                    throw new InvalidOperationException("Unexpected HTTP target");
                Requests++;
                if (Scenario == "offline") return Task.FromResult(new HttpResponseMessage(HttpStatusCode.NotFound));
                if (Requests == 1 || Scenario == "loop")
                {
                    var redirect = new HttpResponseMessage(HttpStatusCode.Redirect);
                    redirect.Headers.Location = new Uri(Scenario == "host" ? "https://example.invalid/payload" : Cdn);
                    return Task.FromResult(redirect);
                }
                var response = new HttpResponseMessage(HttpStatusCode.OK);
                response.Content = new StreamContent(Scenario == "short" ? Stream.Null : File.OpenRead(Archive));
                if (Scenario == "size") response.Content.Headers.ContentLength = Release.DownloadBytes + 1;
                if (Scenario == "short") response.Content.Headers.ContentLength = Release.DownloadBytes;
                return Task.FromResult(response);
            }

            public void Run() { Package.Receive(this, Stream.Null, this, CancellationToken.None).GetAwaiter().GetResult(); }
        }

        private static void Transport(string archive)
        {
            using (var probe = new TransferProbe { Archive = archive })
            {
                probe.Run();
                Require(probe.Requests == 2 && probe.Percent == 68, "Local transport replay");
            }
            foreach (string scenario in new [] { "host", "loop", "offline", "size", "short" })
            {
                using (var probe = new TransferProbe { Archive = archive, Scenario = scenario })
                {
                    Reject(probe.Run, scenario);
                    if (scenario == "host") Require(probe.Requests == 1, "Reject redirect before following it");
                    if (scenario == "loop") Require(probe.Requests == 6, "Bounded redirects");
                }
            }
            using (var probe = new TransferProbe { Archive = archive })
            {
                bool cancelled = false;
                try { Package.Receive(probe, Stream.Null, probe, new CancellationToken(true)).GetAwaiter().GetResult(); }
                catch (OperationCanceledException) { cancelled = true; }
                Require(cancelled && probe.Requests == 0, "Cancel before first request");
            }
        }

        private static void MakePackage(string root, string value)
        {
            var files = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            foreach (string file in new [] { Package.Executable, Package.Index, Receipt.Uninstall, "Пример/данные.txt" })
            {
                string path = SafePath.Child(root, file);
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                File.WriteAllText(path, value);
                files.Add(file, Package.FileHash(path));
            }
            new Receipt(files, Release.Version).Save(root);
        }

        private static void Storage(string stage)
        {
            foreach (string file in new [] { "../x", "a/../x", "a//b", @"a\b", "a/b.", "a/b ", "a/nul.txt",
                "com1", "AUX", "CONIN$", "con .txt", "a:file", "C:/file", "./file", "/file", "x/control\t.txt" })
                Reject(delegate { SafePath.Child(stage, file); }, file);
            Reject(delegate { SafePath.Check(Path.Combine(stage, "new:stream.json")); }, "Alternate data stream");
            foreach (string url in new [] { "http://github.com/x", "https://github.com.invalid/x",
                "https://anything@github.com/x", "https://github.com:444/x", "file:///C:/test" })
                Require(!Package.Trusted(new Uri(url)), "Disallowed host");
            Require(Package.Trusted(new Uri(Package.AssetUrl)), "Release URL");
            Require(Package.AssetUrl == "https://github.com/bit-mp3/pero-arctic/releases/download/v" +
                Release.Version + "/Pero-Arctic-Windows-x64.zip", "Download uses the exact public tag");
            var stable = new Version("1.0");
            foreach (string preview in new [] { "1.8.76.111", "1.8.76.112", "1.8.76.113" })
            {
                Require(!Deployment.IsDowngrade(new Version(preview), stable), "Migrate preview " + preview);
                Require(!Deployment.IsDowngrade(new Version(preview), new Version("1.1.1")), "Skip first stable " + preview);
            }
            foreach (string newer in new [] { "1.0.1", "1.1", "1.8.76", "1.8.76.114", "2.0" })
                Require(Deployment.IsDowngrade(new Version(newer), stable), "Reject downgrade from " + newer);
            Require(!Deployment.IsDowngrade(new Version("1.0.0"), stable), "Equivalent public version");
            Require(!Deployment.IsDowngrade(new Version("1.9"), new Version("1.10")), "Compare numbers");
            Require(Package.Trusted(new Uri("https://release-assets.githubusercontent.com/payload")), "Release CDN");

            string root = Path.Combine(stage, "mock");
            string ready = Path.Combine(stage, "ready");
            string profile = Path.Combine(stage, "mock-user-data");
            File.WriteAllText(profile, "notes");
            Require(Receipt.Read(root, CancellationToken.None) == null, "First install");
            Directory.CreateDirectory(root);
            Reject(delegate { Receipt.Read(root, CancellationToken.None); }, "Foreign directory");
            MakePackage(root, "first");
            MakePackage(ready, "second");
            Receipt previous = Receipt.Read(root, CancellationToken.None);
            Require(previous.Files.Count == 4, "Receipt");
            string extra = Path.Combine(root, "new.txt");
            File.WriteAllText(extra, "draft");
            Reject(delegate { Receipt.Read(root, CancellationToken.None); }, "Unknown file");
            Require(File.ReadAllText(extra) == "draft", "Unknown file preserved");
            File.Delete(extra);
            string exe = SafePath.Child(root, Package.Executable);
            string shortcut = Path.Combine(stage, "mock.lnk");
            Task.Run(delegate { Shortcut.Create(exe, shortcut); }).GetAwaiter().GetResult();
            byte[] data = File.ReadAllBytes(shortcut);
            Require(Encoding.Unicode.GetString(data).Contains(Shortcut.AppId) ||
                    Encoding.Unicode.GetString(data, 1, data.Length - 1).Contains(Shortcut.AppId), "AppUserModelID");
            Reject(delegate { Shortcut.Create(exe, shortcut); }, "Do not replace an existing link");
            File.WriteAllText(exe, "unexpected");
            Reject(delegate { Receipt.Read(root, CancellationToken.None); }, "Changed file");
            Require(File.ReadAllText(exe) == "unexpected", "Changed file preserved");
            File.WriteAllText(exe, "first");
            bool failed = false;
            try { Deployment.Swap(root, ready, previous, delegate { throw new IOException("rollback"); }); }
            catch (IOException e) { if (e.Message != "rollback") throw; failed = true; }
            Require(failed && File.ReadAllText(exe) == "first" && Directory.Exists(ready), "Rollback on update");
            Require(Deployment.Swap(root, ready, previous, delegate {}), "Update");
            Require(File.ReadAllText(exe) == "second" && !Directory.Exists(ready), "Replacement");
            Receipt current = Receipt.Read(root, CancellationToken.None);
            failed = false;
            try { Deployment.Swap(root, null, current, delegate { throw new IOException("rollback"); }); }
            catch (IOException e) { if (e.Message != "rollback") throw; failed = true; }
            Require(failed && File.ReadAllText(exe) == "second", "Rollback on removal");
            Require(Deployment.Swap(root, null, current, delegate {}), "Removal");
            Require(!Directory.Exists(root) && Directory.GetDirectories(stage).Length == 0, "No leftover staging");
            Require(File.ReadAllText(profile) == "notes", "Profile untouched");
        }

        [STAThread]
        private static int Main(string[] args)
        {
            if (args.Length != 2) return 2;
            string output = Path.GetFullPath(args[0]);
            string archive = Path.GetFullPath(args[1]);
            SafePath.Check(output);
            SafePath.Check(archive);
            if (SafePath.Exists(output)) return 2;
            Directory.CreateDirectory(output);
            string report = Path.Combine(output, "result.txt");
            try
            {
                Transport(archive);
                string scratch = SafePath.NewDirectory(output, ".pa-");
                try { Storage(scratch); }
                finally { SafePath.ClearScratch(scratch); }
                Thread.CurrentThread.CurrentCulture = CultureInfo.GetCultureInfo("ru-RU");
                Application.EnableVisualStyles();
                Application.SetCompatibleTextRenderingDefault(false);
                SetupWindow.Preview(output);
                File.WriteAllText(report, "PASS: " + assertions + " checks, hidden UI only.");
                return 0;
            }
            catch (Exception e)
            {
                File.WriteAllText(report, e.GetType().Name + ": " + e.Message + "\n" + e.StackTrace);
                return 1;
            }
        }
    }

    internal sealed partial class SetupWindow
    {
        private void Snapshot(string directory, string name)
        {
            CreateControl();
            PerformLayout();
            InstallerTests.Require(!Visible, "Preview opened a window");
            using (var buffer = new Bitmap(Width, Height))
            {
                DrawToBitmap(buffer, new Rectangle(0, 0, Width, Height));
                int inset = (Width - ClientSize.Width) / 2;
                var area = new Rectangle(inset, Height - ClientSize.Height - inset, ClientSize.Width, ClientSize.Height);
                using (var image = buffer.Clone(area, PixelFormat.Format32bppArgb))
                {
                    // A hidden form does not print child windows. Detach each
                    // child to read its own visibility and draw it offscreen.
                    for (int i = Controls.Count - 1; i >= 0; i--)
                    {
                        Control child = Controls[i];
                        Rectangle bounds = child.Bounds;
                        child.Font = child.Font;
                        child.Parent = null;
                        if (child.Visible) child.DrawToBitmap(image, bounds);
                        Controls.Add(child);
                        Controls.SetChildIndex(child, i);
                    }
                    image.Save(Path.Combine(directory, name + ".png"), ImageFormat.Png);
                }
            }
        }

        internal static void Preview(string directory)
        {
            Language.IsEnglish = false;
            string preference = Path.Combine(directory, "test-profile", "ui-language.json");
            InstallerTests.Require(Language.SaveTo(preference) && File.ReadAllText(preference).Contains("ru"), "Russian preference");
            foreach (float factor in new[] {1f, 1.5f})
            {
                using (var ui = new SetupWindow(false, factor))
                {
                    ui.english.Checked = true;
                    InstallerTests.Require(ui.heading.Text == "Install for this user" &&
                        ui.primary.Text == "Download and install" && ui.english.AccessibleName == "Interface language, English",
                        "Switch to English");
                    InstallerTests.Require(ui.desktop.Checked && ui.body.Text.Contains(" MB"), "Settings and English units");
                    InstallerTests.Require(TextRenderer.MeasureText(ui.primary.Text, ui.primary.Font).Width < ui.primary.Width &&
                        TextRenderer.MeasureText(ui.heading.Text, ui.heading.Font).Width < ui.heading.Width, "English button and label fit");
                    ui.Snapshot(directory, factor == 1f ? "setup-en" : "setup-en-150");
                    ui.RuntimeNeeded();
                    InstallerTests.Require(ui.link.Text == "Get WebView2 from Microsoft", "WebView label");
                    ui.russian.Checked = true;
                    InstallerTests.Require(ui.primary.Text == "Проверить снова", "Runtime in Russian");
                    ui.english.Checked = true;
                    using (ui.active = new CancellationTokenSource())
                    {
                        ui.BeginOperation();
                        ui.OnProgress(new ProgressInfo("Загрузка с GitHub", 20, "5 MB"));
                        InstallerTests.Require(ui.heading.Text == "Downloading from GitHub" && !ui.russian.Enabled, "English stage");
                    }
                    ui.active = null;
                    ui.SetMode(Mode.Retry, "Установка остановлена", Program.Message(new HttpRequestException()), "Повторить");
                    InstallerTests.Require(ui.primary.Text == "Retry" && ui.body.Text.Contains("GitHub"), "English retry");
                    ui.Complete("");
                    InstallerTests.Require(ui.primary.Text == "Open Pero", "Launch text");
                }
                using (var ui = new SetupWindow(true, factor))
                {
                    InstallerTests.Require(ui.primary.Text == "Uninstall" && ui.AcceptButton == ui.secondary, "English removal");
                    ui.Complete("");
                    InstallerTests.Require(ui.primary.Text == "Done", "English removal complete");
                }
                InstallerTests.Require(Language.IsEnglish, "Uninstall preview retained English");
                for (int change = 0; change < 4; change++)
                {
                    Language.IsEnglish = change % 2 == 1;
                    InstallerTests.Require(Language.SaveTo(preference) &&
                        File.ReadAllText(preference).Contains(Language.IsEnglish ? "en" : "ru"), "Switch saved language");
                }
                Language.IsEnglish = false;
            }
            using (var ui = new SetupWindow(false, 1))
            {
                InstallerTests.Require(ui.CancelButton == ui.secondary && ui.AcceptButton == ui.primary, "Default keys");
                ui.Snapshot(directory, "setup-ready");
                ui.RuntimeNeeded();
                ui.Snapshot(directory, "setup-runtime");
                using (ui.active = new CancellationTokenSource())
                {
                    ui.BeginOperation();
                    ui.OnProgress(new ProgressInfo("Загрузка с GitHub", 45,
                        ProgressInfo.Size(Release.DownloadBytes * 2 / 3) + " из " + ProgressInfo.Size(Release.DownloadBytes)));
                    InstallerTests.Require(ui.AcceptButton == null && ui.secondary.Enabled, "Cancel download");
                    ui.Snapshot(directory, "setup-download");
                    ui.Stop(false);
                    InstallerTests.Require(ui.active.IsCancellationRequested, "Cancellation");
                }
                using (ui.active = new CancellationTokenSource())
                {
                    ui.BeginOperation();
                    ui.OnProgress(new ProgressInfo("Создание ярлыков", 98, ""));
                    ui.Stop(false);
                    InstallerTests.Require(!ui.secondary.Enabled && !ui.active.IsCancellationRequested, "Commit guard");
                }
                ui.active = null;
                ui.SetMode(Mode.Retry, "Установка остановлена", Program.Message(new HttpRequestException()), "Повторить");
                ui.Snapshot(directory, "setup-retry");
                ui.Complete("");
                ui.Snapshot(directory, "setup-done");
            }
            using (var ui = new SetupWindow(true, 1))
            {
                InstallerTests.Require(ui.AcceptButton == ui.secondary && ui.CancelButton == ui.secondary, "Confirm removal");
                ui.Snapshot(directory, "setup-remove");
                ui.Complete("");
                InstallerTests.Require(ui.AcceptButton == ui.primary && ui.CancelButton == ui.primary, "Close removal");
            }
            using (var ui = new SetupWindow(false, 1.5f)) ui.Snapshot(directory, "setup-150");
        }
    }
}
#endif
