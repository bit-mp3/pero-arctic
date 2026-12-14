using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Net.Http;
using System.Reflection;
using System.Runtime.InteropServices;
using System.Runtime.Versioning;
using System.Text;
using System.Threading;
using System.Windows.Forms;
using Microsoft.Win32;

[assembly: AssemblyTitle("Установка «Перо Arctic»")]
[assembly: AssemblyProduct("Перо Arctic")]
[assembly: AssemblyCompany("bit-mp3")]
[assembly: AssemblyDescription("Установка перьевого редактора для Windows")]
[assembly: TargetFramework(".NETFramework,Version=v4.7.2")]
[assembly: ComVisible(false)]

namespace ArcticSetup
{
    internal static class Program
    {
        private const string WebViewKey = @"Software\Microsoft\EdgeUpdate\Clients\{F3017226-FE2A-4295-8BDF-00C3A9A7E4C5}";
        internal const string RuntimeLink = "https://developer.microsoft.com/microsoft-edge/webview2/#download";

        [DllImport("kernel32.dll")]
        private static extern bool SetDefaultDllDirectories(uint flags);

        internal static bool WebViewAvailable()
        {
            foreach (RegistryHive hive in new[] { RegistryHive.LocalMachine, RegistryHive.CurrentUser })
            {
                foreach (RegistryView view in new[] { RegistryView.Registry32, RegistryView.Registry64 })
                {
                    try
                    {
                        using (var root = RegistryKey.OpenBaseKey(hive, view))
                        using (var key = root.OpenSubKey(WebViewKey))
                        {
                            Version version;
                            if (key != null && Version.TryParse(key.GetValue("pv") as string, out version) && version.Major > 0) return true;
                        }
                    }
                    catch (UnauthorizedAccessException) {}
                    catch (System.Security.SecurityException) {}
                }
            }
            return false;
        }

        internal static string Message(Exception error)
        {
            if (error is SetupFailure) return error.Message;
            if (error is UnauthorizedAccessException || error is System.Security.SecurityException)
                return "Windows отказала в доступе. Проверьте права на личную папку приложений.";
            if (error is HttpRequestException || error is OperationCanceledException)
                return "Не удалось получить архив с GitHub. Проверьте подключение к интернету и повторите попытку.";
            if (error is InvalidDataException)
                return "Не удалось прочитать архив. Повторите загрузку или скачайте архив вручную.";
            if (error is PathTooLongException)
                return "Путь к папке слишком длинный. Скачайте ZIP и распакуйте в папку с коротким путём.";
            if (error is IOException)
                return "Проверьте свободное место и доступ к папке программы. Закройте «Перо Arctic» и повторите попытку.";
            return "Не удалось завершить операцию. Повторите попытку или откройте страницу выпуска на GitHub.";
        }

        [STAThread]
        private static int Main(string[] args)
        {
            SetDefaultDllDirectories(0x00000800); // LOAD_LIBRARY_SEARCH_SYSTEM32
            if (args.Length != 0 && args[0] == "--verify-only")
                return args.Length == 3 ? VerifyPackage(args[1], args[2], false) : 2;
            if (args.Length != 0 && args[0] == "--verify-online")
                return args.Length == 2 ? VerifyPackage(null, args[1], true) : 2;
            if (args.Length > 1 || (args.Length == 1 && args[0] != "--uninstall")) return 2;
            Language.Initialize();
            Application.EnableVisualStyles();
            Application.SetCompatibleTextRenderingDefault(false);
            try
            {
                string location = Assembly.GetExecutingAssembly().Location;
                if (String.Equals(location, Path.Combine(Deployment.Root, Receipt.Uninstall), StringComparison.OrdinalIgnoreCase))
                {
                    // Run outside the installed directory, so no files stay locked
                    // during removal. Windows can clean up this small temporary EXE.
                    string scratch = SafePath.NewDirectory(Path.GetTempPath(), ".pa-");
                    string copy = Path.Combine(scratch, Receipt.Uninstall);
                    File.Copy(location, copy, false);
                    if (Package.FileHash(copy) != Package.FileHash(location)) throw SafePath.Unsafe();
                    Process.Start(new ProcessStartInfo(copy, "--uninstall") {
                        WorkingDirectory = scratch, UseShellExecute = false
                    });
                    return 0;
                }
                bool available;
                using (var mutex = new Mutex(false, @"Local\Pero.Arctic.Setup-" + Environment.UserName, out available))
                {
                    if (!available) throw new SetupFailure("Установщик уже открыт. Перейдите к его окну на панели задач.");
                    Application.Run(new SetupWindow(args.Length == 1));
                }
                return 0;
            }
            catch (Exception error)
            {
                MessageBox.Show(Language.T(Message(error)), Language.T("Перо Arctic"), MessageBoxButtons.OK, MessageBoxIcon.Error);
                return 1;
            }
        }

        // Both verification modes stop before the installer UI and OS integration.
        // Only --verify-online fetches a release, using the exact same downloader
        // and pinned URL as the installer. The report must be a NEW local file.
        private static int VerifyPackage(string source, string destination, bool online)
        {
            try
            {
                destination = Path.GetFullPath(destination);
                SafePath.Check(destination);
                string parent = Path.GetDirectoryName(destination);
                if (!String.Equals(Path.GetExtension(destination), ".json", StringComparison.OrdinalIgnoreCase)
                    || !Directory.Exists(parent) || SafePath.Exists(destination)) return 2;
                if (!online)
                {
                    source = Path.GetFullPath(source);
                    SafePath.Check(source);
                }
                string result = online ? "download_failed" : "read_failed";
                string digest = "";
                int count = 0;
                int status = 0;
                long bytes = 0;
                string stage = SafePath.NewDirectory(parent, ".pa-");
                try
                {
                    var progress = new Progress<ProgressInfo>();
                    using (var input = online
                        ? new FileStream(Path.Combine(stage, "package.zip"), FileMode.CreateNew,
                            FileAccess.ReadWrite, FileShare.None, Package.BufferSize, true)
                        : new FileStream(source, FileMode.Open, FileAccess.Read, FileShare.Read))
                    {
                        if (online)
                        {
                            using (var limit = new CancellationTokenSource(TimeSpan.FromMinutes(15)))
                                Package.Download(input, progress, limit.Token).GetAwaiter().GetResult();
                            status = 200;
                            result = "read_failed";
                        }
                        bytes = input.Length;
                        input.Position = 0;
                        using (var sha = System.Security.Cryptography.SHA256.Create())
                            digest = Package.Hex(sha.ComputeHash(input));
                        input.Position = 0;
                        result = digest == Release.Sha256 && bytes == Release.DownloadBytes
                            ? "extract_failed" : "hash_or_size_mismatch";
                        var files = Package.VerifyAndExtract(input, Path.Combine(stage, "ready"), progress, CancellationToken.None);
                        count = files.Count;
                        foreach (var file in files)
                            if (Package.FileHash(SafePath.Child(Path.Combine(stage, "ready"), file.Key)) != file.Value)
                                throw new InvalidDataException();
                        result = "ok";
                    }
                }
                catch (Exception error)
                {
                    var failure = error as SetupFailure;
                    if (failure != null && failure.HttpStatus != 0) status = failure.HttpStatus;
                    if (error is OperationCanceledException) result = "timeout";
                }
                finally
                {
                    try { SafePath.ClearScratch(stage); }
                    catch (Exception) { result = "cleanup_failed"; }
                }
                using (var file = new FileStream(destination, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                using (var writer = new StreamWriter(file, new UTF8Encoding(false)))
                {
                    writer.WriteLine("{\"success\":" + (result == "ok" ? "true" : "false") +
                        ",\"result\":\"" + result + "\",\"version\":\"" + Release.Version + "\",\"files\":" +
                        count.ToString(CultureInfo.InvariantCulture) + ",\"bytes\":" + bytes.ToString(CultureInfo.InvariantCulture) +
                        ",\"sha256\":\"" + digest + "\",\"expectedSha256\":\"" + Release.Sha256 +
                        "\",\"httpStatus\":" + status.ToString(CultureInfo.InvariantCulture) +
                        ",\"offline\":" + (online ? "false" : "true") + "}");
                }
                return result == "ok" ? 0 : 1;
            }
            catch (Exception) { return 2; }
        }
    }
}
