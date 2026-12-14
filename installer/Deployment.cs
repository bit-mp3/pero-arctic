using System;
using System.Collections.Generic;
using System.IO;
using System.Linq;
using System.Reflection;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;
using Microsoft.Win32;

namespace ArcticSetup
{
    // An update only replaces a directory that this installer owns.
    // Unknown files or changed content make the operation fail before the swap.
    internal sealed class Receipt
    {
        internal const string Filename = ".pero-arctic-files";
        internal const string Uninstall = "Uninstall.exe";
        private const string Header = "Pero.Arctic.Desktop/1";
        internal readonly Dictionary<string, string> Files;
        internal readonly Version Version;
        internal string Menu = "-";
        internal string Desktop = "-";

        internal Receipt(Dictionary<string, string> files, string version)
        {
            Files = files;
            Version = new Version(version);
        }

        internal void Save(string root)
        {
            string path = SafePath.Child(root, Filename);
            using (var stream = new FileStream(path, FileMode.CreateNew, FileAccess.Write, FileShare.None))
            using (var writer = new StreamWriter(stream, new UTF8Encoding(false)))
            {
                writer.WriteLine(Header);
                writer.WriteLine(Version.ToString());
                writer.WriteLine(Menu);
                writer.WriteLine(Desktop);
                foreach (var pair in Files) writer.WriteLine(pair.Value + "\t" + pair.Key);
                writer.Flush();
                stream.Flush(true);
            }
        }

        internal static Receipt Read(string root, CancellationToken token)
        {
            SafePath.Check(root);
            if (!SafePath.Exists(root)) return null;
            string path = SafePath.Child(root, Filename);
            if (!SafePath.Exists(path) || !File.Exists(path) || new FileInfo(path).Length > 16 * 1024 * 1024)
                throw SafePath.Unsafe();
            string[] lines = File.ReadAllLines(path, Encoding.UTF8);
            Version ignored;
            if (lines.Length < 7 || lines.Length > 25005 || lines[0] != Header ||
                !Version.TryParse(lines[1], out ignored)) throw SafePath.Unsafe();
            var known = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
            var expected = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            for (int i = 4; i < lines.Length; i++)
            {
                string[] fields = lines[i].Split('\t');
                if (fields.Length != 2 || !Regex.IsMatch(fields[0], "^[A-F0-9]{64}$")) throw SafePath.Unsafe();
                string relative = fields[1];
                SafePath.Child(root, relative);
                if (known.ContainsKey(relative) || relative.Equals(Filename, StringComparison.OrdinalIgnoreCase))
                    throw SafePath.Unsafe();
                known.Add(relative, fields[0]);
                for (int j = relative.IndexOf('/'); j >= 0; j = relative.IndexOf('/', j + 1))
                    expected.Add(relative.Substring(0, j));
            }
            if (!known.ContainsKey(Package.Index) || !known.ContainsKey(Package.Executable) ||
                !known.ContainsKey(Uninstall)) throw SafePath.Unsafe();
            Inspect(root, "", known, expected, token);
            return new Receipt(known, lines[1]) { Menu = lines[2], Desktop = lines[3] };
        }

        private static void Inspect(string folder, string prefix, Dictionary<string, string> known,
            HashSet<string> expectedDirectories, CancellationToken token)
        {
            foreach (string item in Directory.EnumerateFileSystemEntries(folder))
            {
                token.ThrowIfCancellationRequested();
                if (!SafePath.Exists(item)) throw SafePath.Unsafe();
                string relative = prefix + Path.GetFileName(item);
                if (Directory.Exists(item))
                {
                    if (!expectedDirectories.Contains(relative)) throw SafePath.Unsafe();
                    Inspect(item, relative + "/", known, expectedDirectories, token);
                }
                else if (relative != Filename)
                {
                    string hash;
                    if (!known.TryGetValue(relative, out hash) || Package.FileHash(item) != hash)
                        throw new SetupFailure("В папке программы есть изменённые или посторонние файлы. Сохраните их в другой папке и повторите.");
                }
            }
        }

        internal void RemovePrevious(string root)
        {
            SafePath.Check(root);
            var folders = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
            foreach (var file in Files)
            {
                string path = SafePath.Child(root, file.Key);
                SafePath.Check(path);
                if (File.Exists(path))
                {
                    if (Package.FileHash(path) != file.Value) throw SafePath.Unsafe();
                    File.Delete(path);
                }
                for (string parent = Path.GetDirectoryName(path); !String.Equals(parent, root, StringComparison.OrdinalIgnoreCase);
                     parent = Path.GetDirectoryName(parent))
                {
                    if (parent == null || !parent.StartsWith(root + "\\", StringComparison.OrdinalIgnoreCase))
                        throw SafePath.Unsafe();
                    folders.Add(parent);
                }
            }
            foreach (string dir in folders.OrderByDescending(x => x.Length))
                if (Directory.Exists(dir)) Directory.Delete(dir, false);
            string manifest = SafePath.Child(root, Filename);
            if (SafePath.Exists(manifest)) File.Delete(manifest);
            Directory.Delete(root, false);
        }
    }

    // Only the explicit Install and Remove actions call WindowsIntegration.
    // Neither offline verification nor rendering a preview can create shortcuts.
    internal sealed class WindowsIntegration
    {
        private const string KeyName = @"Software\Microsoft\Windows\CurrentVersion\Uninstall\PeroArctic";
        private const string Owner = Shortcut.AppId;
        private static readonly string[] Names = {
            "ArcticOwner", "DisplayName", "InstallLocation", "DisplayVersion", "Publisher",
            "DisplayIcon", "UninstallString", "NoModify", "NoRepair", "EstimatedSize", "URLInfoAbout"
        };
        private readonly Stack<Action> undo = new Stack<Action>();
        internal bool LinkSkipped;

        private static bool Ours(RegistryKey key)
        {
            return (string)key.GetValue("ArcticOwner", "") == Owner &&
                String.Equals((string)key.GetValue("InstallLocation", ""), Deployment.Root, StringComparison.OrdinalIgnoreCase);
        }

        private void Register(bool remove)
        {
            var original = new Dictionary<string, object>();
            bool existing;
            using (var key = Registry.CurrentUser.OpenSubKey(KeyName))
            {
                existing = key != null;
                if (existing)
                {
                    if (!Ours(key)) throw new SetupFailure("В Windows найдена другая запись приложения. Существующая установка сохранена.");
                    foreach (string name in Names)
                    {
                        object value = key.GetValue(name);
                        if (value != null) original.Add(name, value);
                    }
                }
            }
            undo.Push(delegate
            {
                using (var key = Registry.CurrentUser.CreateSubKey(KeyName))
                {
                    foreach (string name in Names)
                    {
                        if (original.ContainsKey(name)) key.SetValue(name, original[name]);
                        else key.DeleteValue(name, false);
                    }
                }
                if (!existing) RemoveEmptyKey();
            });

            if (remove)
            {
                if (!existing) return;
                using (var key = Registry.CurrentUser.OpenSubKey(KeyName, true))
                {
                    if (key == null || !Ours(key)) throw SafePath.Unsafe();
                    foreach (string name in Names) key.DeleteValue(name, false);
                }
                RemoveEmptyKey();
                return;
            }

            using (var key = Registry.CurrentUser.CreateSubKey(KeyName))
            {
                key.SetValue("ArcticOwner", Owner);
                key.SetValue("DisplayName", "Перо Arctic");
                key.SetValue("InstallLocation", Deployment.Root);
                key.SetValue("DisplayVersion", Release.Version);
                key.SetValue("Publisher", "bit-mp3");
                key.SetValue("DisplayIcon", "\"" + Deployment.Executable + "\",0");
                key.SetValue("UninstallString", "\"" + Path.Combine(Deployment.Root, Receipt.Uninstall) + "\" --uninstall");
                key.SetValue("NoModify", 1, RegistryValueKind.DWord);
                key.SetValue("NoRepair", 1, RegistryValueKind.DWord);
                key.SetValue("EstimatedSize", (int)((Release.InstalledBytes + 1023) / 1024), RegistryValueKind.DWord);
                key.SetValue("URLInfoAbout", "https://github.com/bit-mp3/pero-arctic");
            }
        }

        private static void RemoveEmptyKey()
        {
            using (var key = Registry.CurrentUser.OpenSubKey(KeyName))
            {
                if (key == null || key.SubKeyCount != 0 || key.ValueCount != 0) return;
            }
            Registry.CurrentUser.DeleteSubKey(KeyName, false);
        }

        private string Link(Environment.SpecialFolder folder, bool want, bool remove, string prior)
        {
            string directory = Environment.GetFolderPath(folder);
            if (String.IsNullOrEmpty(directory) || !Directory.Exists(directory))
            {
                LinkSkipped |= want;
                return "-";
            }
            string link = Path.Combine(directory, "Перо Arctic.lnk");
            try { SafePath.Check(link); }
            catch (SetupFailure) { LinkSkipped |= want; return "-"; }
            if (File.Exists(link))
            {
                if (prior == "-" || Package.FileHash(link) != prior)
                {
                    LinkSkipped |= want;
                    return "-";
                }
                if (remove)
                {
                    byte[] saved = File.ReadAllBytes(link);
                    File.Delete(link);
                    undo.Push(delegate
                    {
                        SafePath.Check(link);
                        using (var file = new FileStream(link, FileMode.CreateNew)) file.Write(saved, 0, saved.Length);
                    });
                }
                return prior;
            }
            if (remove || !want) return "-";

            string temporary = Path.Combine(directory, "PeroArctic-" + Guid.NewGuid().ToString("N") + ".lnk");
            try
            {
                Shortcut.Create(Deployment.Executable, temporary);
                string hash = Package.FileHash(temporary);
                File.Move(temporary, link);
                undo.Push(delegate
                {
                    SafePath.Check(link);
                    if (File.Exists(link) && Package.FileHash(link) == hash) File.Delete(link);
                });
                return hash;
            }
            finally
            {
                if (SafePath.Exists(temporary)) File.Delete(temporary);
            }
        }

        internal void Apply(Receipt previous, Receipt next, bool desktop)
        {
            try
            {
                string menuLink = Link(Environment.SpecialFolder.Programs, next != null, next == null,
                    previous == null ? "-" : previous.Menu);
                string desktopLink = Link(Environment.SpecialFolder.DesktopDirectory, next != null && desktop, next == null,
                    previous == null ? "-" : previous.Desktop);
                if (next != null)
                {
                    next.Menu = menuLink;
                    next.Desktop = desktopLink;
                    next.Save(Deployment.Root);
                }
                Register(next == null);
            }
            catch
            {
                bool restored = true;
                while (undo.Count > 0)
                {
                    try { undo.Pop()(); }
                    catch (Exception) { restored = false; }
                }
                if (!restored)
                    throw new SetupFailure("Windows не смогла восстановить запись приложения или ярлыки. Проверьте права и повторите попытку.");
                throw;
            }
        }
    }

    internal static class Deployment
    {
        private static readonly string Local = Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData);
        private static readonly string Programs = Path.Combine(Local, "Programs");
        internal static readonly string Root = Path.Combine(Programs, "PeroArctic");
        internal static readonly string Executable = Path.Combine(Root, Package.Executable);

        internal static bool IsDowngrade(Version previous, Version next)
        {
            // These are the only three published preview receipts. A future
            // public 1.8.76 has no revision and must still be protected.
            if (previous.Major == 1 && previous.Minor == 8 && previous.Build == 76 &&
                previous.Revision >= 111 && previous.Revision <= 113 &&
                next.Major >= 1 && next.Revision < 0)
                return false;
            return Normalized(previous) > Normalized(next);
        }

        private static Version Normalized(Version number)
        {
            return new Version(number.Major, number.Minor, Math.Max(0, number.Build), Math.Max(0, number.Revision));
        }

        private static Mutex AppLock()
        {
            bool available;
            string user = Environment.GetEnvironmentVariable("USERNAME") ?? "user";
            var gate = new Mutex(false, @"Local\PeroArctic-" + user, out available);
            if (!available)
            {
                gate.Dispose();
                throw new SetupFailure("Сохраните работу, закройте «Перо Arctic» и повторите попытку.");
            }
            return gate;
        }

        // Antivirus and the Windows indexer can briefly hold freshly written
        // directories open. Retry the rename without ever replacing a target.
        private static void Rename(string source, string destination)
        {
            for (int attempt = 0; ; attempt++)
            {
                SafePath.Check(source);
                SafePath.Check(destination);
                if (SafePath.Exists(destination)) throw SafePath.Unsafe();
                try { Directory.Move(source, destination); return; }
                catch (IOException e)
                {
                    int code = e.HResult & 0xFFFF;
                    if (attempt >= 6 || (code != 5 && code != 32 && code != 33)) throw;
                }
                catch (UnauthorizedAccessException) { if (attempt >= 6) throw; }
                Thread.Sleep(40 * (attempt + 1));
            }
        }

        // Staging and backup reside on the same volume. Keep the backup outside
        // scratch so a failed rollback can never trigger its automatic deletion.
        internal static bool Swap(string root, string prepared, Receipt previous, Action register)
        {
            SafePath.Check(root);
            string backup = null;
            if (previous != null)
            {
                backup = Path.Combine(Path.GetDirectoryName(root), ".pa-old-" + Guid.NewGuid().ToString("N"));
                Rename(root, backup);
            }
            bool active = false;
            try
            {
                if (prepared != null)
                {
                    SafePath.Check(prepared);
                    Rename(prepared, root);
                    active = true;
                }
                register();
            }
            catch
            {
                if (active) Rename(root, prepared);
                if (backup != null) Rename(backup, root);
                throw;
            }
            if (previous != null)
            {
                try { previous.RemovePrevious(backup); }
                catch (Exception) { return false; }
            }
            return true;
        }

        internal static async Task<string> Execute(bool remove, bool desktop,
            IProgress<ProgressInfo> progress, CancellationToken token)
        {
            if (String.IsNullOrWhiteSpace(Local)) throw SafePath.Unsafe();
            SafePath.Check(Root);
            using (AppLock()) {}
            string stage = null;
            var integration = new WindowsIntegration();
            bool cleanup = true;
            try
            {
                Receipt next = null;
                string ready = null;
                if (!remove)
                {
                    if (SafePath.Exists(Root) && !SafePath.Exists(Path.Combine(Root, Receipt.Filename)))
                        throw SafePath.Unsafe();
                    var disk = new DriveInfo(Path.GetPathRoot(Programs));
                    if (disk.AvailableFreeSpace < Release.DownloadBytes + Release.InstalledBytes + 32 * 1024 * 1024)
                        throw new SetupFailure(String.Format(Language.T("Недостаточно места на диске. Освободите {0} и повторите."),
                            ProgressInfo.Size(Release.DownloadBytes + Release.InstalledBytes + 32 * 1024 * 1024)));
                    stage = SafePath.NewDirectory(Programs, ".pa-");
                    ready = Path.Combine(stage, "ready");
                    using (var file = new FileStream(Path.Combine(stage, "package.zip"), FileMode.CreateNew,
                        FileAccess.ReadWrite, FileShare.None, Package.BufferSize, true))
                    {
                        await Package.Download(file, progress, token).ConfigureAwait(false);
                        next = new Receipt(Package.VerifyAndExtract(file, ready, progress, token), Release.Version);
                    }
                    string helper = Path.Combine(ready, Receipt.Uninstall);
                    File.Copy(Assembly.GetExecutingAssembly().Location, helper, false);
                    next.Files.Add(Receipt.Uninstall, Package.FileHash(helper));
                }

                progress.Report(new ProgressInfo("Проверка папки программы", remove ? 20 : 96, ""));
                using (AppLock())
                {
                    Receipt previous = Receipt.Read(Root, token);
                    if (remove && previous == null) throw new SetupFailure("Программа уже удалена.");
                    if (!remove && previous != null && IsDowngrade(previous.Version, next.Version))
                        throw new SetupFailure("У вас уже установлена более новая версия «Перо Arctic».");
                    token.ThrowIfCancellationRequested();
                    progress.Report(new ProgressInfo(remove ? "Удаление приложения" : "Создание ярлыков", 98, ""));
                    cleanup = Swap(Root, ready, previous, delegate { integration.Apply(previous, next, desktop); });
                }
            }
            finally
            {
                if (stage != null)
                {
                    try { SafePath.ClearScratch(stage); }
                    catch (Exception) { cleanup = false; }
                }
            }
            if (!cleanup) return "Некоторые временные файлы остались в папке Programs.";
            if (integration.LinkSkipped) return "Часть ярлыков не создана. Приложение доступно в папке установки.";
            return "";
        }
    }
}
