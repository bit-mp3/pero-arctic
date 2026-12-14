using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.IO.Compression;
using System.Net;
using System.Net.Http;
using System.Security.Cryptography;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;
using System.Threading.Tasks;

namespace ArcticSetup
{
    internal sealed class SetupFailure : Exception
    {
        internal readonly int HttpStatus;
        internal SetupFailure(string message, int httpStatus = 0) : base(message) { HttpStatus = httpStatus; }
    }

    internal sealed class ProgressInfo
    {
        internal readonly string Stage;
        internal readonly int Percent;
        internal readonly string Detail;

        internal ProgressInfo(string stage, int percent, string detail)
        {
            Stage = stage;
            Percent = percent;
            Detail = detail;
        }

        internal static string Size(long bytes)
        {
            return (bytes / (1024d * 1024d)).ToString("0.#",
                Language.IsEnglish ? CultureInfo.InvariantCulture : CultureInfo.GetCultureInfo("ru-RU")) +
                (Language.IsEnglish ? " MB" : " МБ");
        }
    }

    internal static class SafePath
    {
        private static readonly Regex Device = new Regex(
            @"^(?:CON|PRN|AUX|NUL|CONIN\$|CONOUT\$|COM[1-9¹²³]|LPT[1-9¹²³]) *(?:\..*)?$",
            RegexOptions.IgnoreCase | RegexOptions.CultureInvariant);

        internal static SetupFailure Unsafe()
        {
            return new SetupFailure("Проверьте папку установки. Она содержит ссылку или неожиданные файлы. Установка остановлена.");
        }

        internal static bool Exists(string path)
        {
            try
            {
                if ((File.GetAttributes(path) & FileAttributes.ReparsePoint) != 0) throw Unsafe();
                return true;
            }
            catch (FileNotFoundException) { return false; }
            catch (DirectoryNotFoundException) { return false; }
        }

        // Do not follow junctions, symbolic links or remote paths during extraction,
        // maintenance, rollback or deletion, even if a directory is already present.
        internal static void Check(string path)
        {
            if (String.IsNullOrEmpty(path) || (path.Length > 2 && path.IndexOf(':', 2) != -1)) throw Unsafe();
            string item = Path.GetFullPath(path);
            if (item.StartsWith(@"\\", StringComparison.Ordinal)) throw Unsafe();
            var chain = new Stack<string>();
            while (!String.IsNullOrEmpty(item))
            {
                chain.Push(item);
                item = Path.GetDirectoryName(item);
            }
            foreach (string part in chain) if (!Exists(part)) break;
        }

        internal static string Child(string root, string relative)
        {
            if (String.IsNullOrEmpty(relative) || relative.Contains(@"\") || relative[0] == '/')
                throw Unsafe();
            foreach (string part in relative.Split('/'))
            {
                if (part.Length == 0 || part.Length > 255 || part.EndsWith(".", StringComparison.Ordinal) ||
                    part.EndsWith(" ", StringComparison.Ordinal) || part.IndexOfAny(Path.GetInvalidFileNameChars()) >= 0 ||
                    Device.IsMatch(part)) throw Unsafe();
            }
            string canonical = Path.GetFullPath(root).TrimEnd('\\') + "\\";
            string path = Path.GetFullPath(Path.Combine(canonical, relative.Replace('/', '\\')));
            if (!path.StartsWith(canonical, StringComparison.OrdinalIgnoreCase)) throw Unsafe();
            return path;
        }

        internal static string NewDirectory(string parent, string prefix)
        {
            Check(parent);
            string path = Path.Combine(parent, prefix + Guid.NewGuid().ToString("N"));
            if (Exists(path)) throw Unsafe();
            Directory.CreateDirectory(path);
            Check(path);
            return path;
        }

        // Only used on random, newly created staging or diagnostic directories.
        // Old installations use the receipt-based cleanup in Deployment instead.
        internal static void ClearScratch(string root)
        {
            if (!Regex.IsMatch(Path.GetFileName(root), @"^\.pa-[0-9a-f]{32}$")) throw Unsafe();
            Check(root);
            if (Directory.Exists(root)) ClearScratchContents(root);
        }

        private static void ClearScratchContents(string dir)
        {
            Check(dir);
            foreach (string path in Directory.EnumerateFileSystemEntries(dir))
            {
                if (!Exists(path)) continue;
                if (Directory.Exists(path)) ClearScratchContents(path);
                else File.Delete(path);
            }
            Directory.Delete(dir, false);
        }
    }

    internal static class Package
    {
        internal const string AssetUrl = "https://github.com/bit-mp3/pero-arctic/releases/download/v" +
            Release.Version + "/Pero-Arctic-Windows-x64.zip";
        internal const string Executable = "Pero-Rust.exe";
        internal const string Index = "_internal/static/index.html";
        internal const string Root = "Pero-Arctic/";
        internal const int BufferSize = 128 * 1024;

        private static readonly HashSet<string> Hosts = new HashSet<string>(StringComparer.OrdinalIgnoreCase) {
            "github.com", "release-assets.githubusercontent.com", "objects.githubusercontent.com",
            "github-releases.githubusercontent.com"
        };

        internal static bool Trusted(Uri url)
        {
            return url != null && url.IsAbsoluteUri && url.Scheme == Uri.UriSchemeHttps &&
                url.Port == 443 && url.UserInfo.Length == 0 && Hosts.Contains(url.IdnHost);
        }

        internal static async Task Download(Stream destination, IProgress<ProgressInfo> progress, CancellationToken token)
        {
            ServicePointManager.SecurityProtocol = SecurityProtocolType.Tls12;
            using (var handler = new HttpClientHandler { AllowAutoRedirect = false, UseCookies = false })
                await Receive(handler, destination, progress, token).ConfigureAwait(false);
        }

        internal static async Task Receive(HttpMessageHandler handler, Stream destination,
            IProgress<ProgressInfo> progress, CancellationToken token)
        {
            using (var client = new HttpClient(handler, false))
            {
                client.Timeout = TimeSpan.FromSeconds(60);
                client.DefaultRequestHeaders.UserAgent.ParseAdd("Pero-Arctic-Setup/" + Release.Version);
                Uri url = new Uri(AssetUrl);
                for (int attempt = 0; attempt < 6; attempt++)
                {
                    token.ThrowIfCancellationRequested();
                    if (!Trusted(url)) throw new SetupFailure("GitHub вернул неподтверждённый адрес загрузки.");
                    using (var response = await client.GetAsync(url, HttpCompletionOption.ResponseHeadersRead, token).ConfigureAwait(false))
                    {
                        int status = (int)response.StatusCode;
                        if (status == 301 || status == 302 || status == 303 || status == 307 || status == 308)
                        {
                            Uri location = response.Headers.Location;
                            if (location == null) throw new SetupFailure("GitHub не передал адрес архива.");
                            url = new Uri(url, location);
                            continue;
                        }
                        if (status != 200)
                            throw new SetupFailure(String.Format(Language.T("GitHub вернул код {0}. Повторите попытку или скачайте архив вручную."), status), status);
                        long? length = response.Content.Headers.ContentLength;
                        if (length.HasValue && length.Value != Release.DownloadBytes) throw SizeError();
                        using (Stream input = await response.Content.ReadAsStreamAsync().ConfigureAwait(false))
                        using (var timeout = CancellationTokenSource.CreateLinkedTokenSource(token))
                        using (timeout.Token.Register(input.Dispose))
                        {
                            try
                            {
                                var watch = Stopwatch.StartNew();
                                var buffer = new byte[BufferSize];
                                long received = 0;
                                while (true)
                                {
                                    timeout.CancelAfter(TimeSpan.FromSeconds(45));
                                    int read = await input.ReadAsync(buffer, 0, buffer.Length, timeout.Token).ConfigureAwait(false);
                                    token.ThrowIfCancellationRequested();
                                    if (read == 0) break;
                                    received += read;
                                    if (received > Release.DownloadBytes) throw SizeError();
                                    await destination.WriteAsync(buffer, 0, read, token).ConfigureAwait(false);
                                    if (watch.ElapsedMilliseconds >= 80 || received == Release.DownloadBytes)
                                    {
                                        progress.Report(new ProgressInfo("Загрузка с GitHub", (int)(received * 68 / Release.DownloadBytes),
                                            ProgressInfo.Size(received) + (Language.IsEnglish ? " of " : " из ") + ProgressInfo.Size(Release.DownloadBytes)));
                                        watch.Restart();
                                    }
                                }
                                if (received != Release.DownloadBytes) throw SizeError();
                                return;
                            }
                            catch (Exception)
                            {
                                token.ThrowIfCancellationRequested();
                                if (timeout.IsCancellationRequested)
                                    throw new SetupFailure("Загрузка прервалась. Проверьте подключение к интернету и повторите попытку.");
                                throw;
                            }
                        }
                    }
                }
            }
            throw new SetupFailure("Слишком много перенаправлений от GitHub. Повторите попытку позже.");
        }

        private static SetupFailure SizeError()
        {
            return new SetupFailure("Размер архива не совпал с ожидаемым. Повторите загрузку.");
        }

        internal static string Hex(byte[] value)
        {
            return BitConverter.ToString(value).Replace("-", "");
        }

        internal static string FileHash(string path)
        {
            using (Stream input = File.OpenRead(path))
            using (SHA256 hash = SHA256.Create()) return Hex(hash.ComputeHash(input));
        }

        internal static Dictionary<string, string> VerifyAndExtract(Stream archive, string directory,
            IProgress<ProgressInfo> progress, CancellationToken token)
        {
            token.ThrowIfCancellationRequested();
            progress.Report(new ProgressInfo("Проверка загрузки", 68, "SHA-256"));
            if (archive.Length != Release.DownloadBytes) throw SizeError();
            archive.Position = 0;
            using (SHA256 sha = SHA256.Create())
            {
                if (Hex(sha.ComputeHash(archive)) != Release.Sha256)
                    throw new SetupFailure("Контрольная сумма архива не совпала. Установка отменена. Скачайте файл заново.");
            }
            token.ThrowIfCancellationRequested();
            archive.Position = 0;
            // Keep the *same* exclusively owned stream open through verification
            // and extraction. No path is reopened after the integrity check.
            using (var zip = new ZipArchive(archive, ZipArchiveMode.Read, true, Encoding.UTF8))
            {
                if (zip.Entries.Count != Release.EntryCount) throw SizeError();
                SafePath.Check(directory);
                if (SafePath.Exists(directory)) throw SafePath.Unsafe();
                Directory.CreateDirectory(directory);
                var files = new Dictionary<string, string>(StringComparer.OrdinalIgnoreCase);
                var names = new HashSet<string>(StringComparer.OrdinalIgnoreCase);
                long total = 0;
                var buffer = new byte[BufferSize];
                var watch = Stopwatch.StartNew();
                progress.Report(new ProgressInfo("Распаковка файлов", 72, ""));
                foreach (ZipArchiveEntry entry in zip.Entries)
                {
                    token.ThrowIfCancellationRequested();
                    if (!entry.FullName.StartsWith(Root, StringComparison.Ordinal) ||
                        (entry.ExternalAttributes & (int)FileAttributes.ReparsePoint) != 0 ||
                        ((entry.ExternalAttributes >> 16) & 0xF000) == 0xA000) throw SafePath.Unsafe();
                    string relative = entry.FullName.Substring(Root.Length);
                    if (relative == "") continue;
                    bool isFolder = relative.EndsWith("/", StringComparison.Ordinal);
                    if (isFolder) relative = relative.Substring(0, relative.Length - 1);
                    if (!names.Add(relative) || relative.Equals(Receipt.Filename, StringComparison.OrdinalIgnoreCase) ||
                        relative.Equals(Receipt.Uninstall, StringComparison.OrdinalIgnoreCase)) throw SafePath.Unsafe();
                    string output = SafePath.Child(directory, relative);
                    SafePath.Check(output);
                    if (isFolder) continue;
                    if (entry.Length > Release.InstalledBytes - total) throw SizeError();
                    Directory.CreateDirectory(Path.GetDirectoryName(output));
                    using (Stream input = entry.Open())
                    using (Stream file = new FileStream(output, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                    using (SHA256 sha = SHA256.Create())
                    {
                        long entrySize = 0;
                        while (true)
                        {
                            token.ThrowIfCancellationRequested();
                            int read = input.Read(buffer, 0, buffer.Length);
                            if (read == 0) break;
                            entrySize += read;
                            total += read;
                            if (entrySize > entry.Length || total > Release.InstalledBytes) throw SizeError();
                            sha.TransformBlock(buffer, 0, read, buffer, 0);
                            file.Write(buffer, 0, read);
                            if (watch.ElapsedMilliseconds >= 90)
                            {
                                progress.Report(new ProgressInfo("Распаковка файлов", 72 + (int)(total * 23 / Release.InstalledBytes),
                                    ProgressInfo.Size(total) + (Language.IsEnglish ? " of " : " из ") + ProgressInfo.Size(Release.InstalledBytes)));
                                watch.Restart();
                            }
                        }
                        if (entrySize != entry.Length) throw SizeError();
                        sha.TransformFinalBlock(new byte[0], 0, 0);
                        files.Add(relative, Hex(sha.Hash));
                    }
                }
                if (total != Release.InstalledBytes || !files.ContainsKey(Executable) || !files.ContainsKey(Index))
                    throw SizeError();
                return files;
            }
        }
    }
}
