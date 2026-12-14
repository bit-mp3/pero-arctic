using System;
using System.Collections.Generic;
using System.Globalization;
using System.IO;
using System.Text;
using System.Text.RegularExpressions;
using System.Threading;

namespace ArcticSetup
{
    internal static class Language
    {
        private static readonly Dictionary<string, string> English = new Dictionary<string, string>(StringComparer.Ordinal)
        {
            { "GitHub вернул код {0}. Повторите попытку или скачайте архив вручную.", "GitHub returned HTTP {0}. Retry or download the ZIP manually." },
            { "GitHub вернул неподтверждённый адрес загрузки.", "GitHub returned an unverified download URL." },
            { "GitHub не передал адрес архива.", "GitHub did not return an archive URL." },
            { "Windows не смогла восстановить запись приложения или ярлыки. Проверьте права и повторите попытку.", "Windows could not restore the app entry or shortcuts. Check permissions and try again." },
            { "Windows отказала в доступе. Проверьте права на личную папку приложений.", "Windows denied access. Check permissions for your personal apps folder." },
            { "«Перо Arctic» установлено", "Pero Arctic installed" },
            { "В Windows найдена другая запись приложения. Существующая установка сохранена.", "Windows found another entry for this app. Your current installation is unchanged." },
            { "В папке программы есть изменённые или посторонние файлы. Сохраните их в другой папке и повторите.", "The app folder contains changed or unexpected files. Save them in another folder and try again." },
            { "Ваши проекты и настройки сохранятся.", "Your projects and settings will be kept." },
            { "Готово", "Done" },
            { "Добавить ярлык на рабочий стол", "Add a desktop shortcut" },
            { "Загрузка отменена", "Download canceled" },
            { "Загрузка прервалась. Проверьте подключение к интернету и повторите попытку.", "The download was interrupted. Check your internet connection and try again." },
            { "Загрузка с GitHub", "Downloading from GitHub" },
            { "Закрыть", "Close" },
            { "Запуск не удался. Проверьте папку приложения и повторите попытку.", "Could not start. Check the app folder and try again." },
            { "Контрольная сумма архива не совпала. Установка отменена. Скачайте файл заново.", "The archive checksum did not match. Installation canceled. Download the file again." },
            { "Не удалось завершить операцию. Повторите попытку или откройте страницу выпуска на GitHub.", "Could not finish. Try again or open the release page on GitHub." },
            { "Не удалось открыть браузер. Проверьте параметры Windows.", "Could not open your browser. Check Windows settings." },
            { "Не удалось получить архив с GitHub. Проверьте подключение к интернету и повторите попытку.", "Could not download the archive from GitHub. Check your internet connection and try again." },
            { "Не удалось прочитать архив. Повторите загрузку или скачайте архив вручную.", "Could not read the archive. Try again or download the ZIP manually." },
            { "Не удалось создать ярлык.", "Could not create a shortcut." },
            { "Недостаточно места на диске. Освободите {0} и повторите.", "Not enough disk space. Free up {0} and try again." },
            { "Некоторые временные файлы остались в папке Programs.", "Some temporary files remain in the Programs folder." },
            { "Нужен Microsoft Edge WebView2", "Microsoft Edge WebView2 required" },
            { "Открыть Перо", "Open Pero" },
            { "Отмена", "Cancel" },
            { "Отмена…", "Canceling…" },
            { "Отменить", "Cancel" },
            { "Папка приложения", "App folder" },
            { "Перо Arctic", "Pero Arctic" },
            { "Повторить", "Retry" },
            { "Подготовка удаления", "Preparing to uninstall" },
            { "После загрузки сверим контрольную сумму и распакуем файлы в папку приложения.", "After downloading, the installer will check the file and extract it to the app folder." },
            { "Приложение готово к работе. Для редактирования документа интернет не нужен.", "The app is ready. You can edit documents offline." },
            { "Приложение удалено", "App removed" },
            { "Проверить снова", "Check again" },
            { "Проверка загрузки", "Verifying download" },
            { "Проверка папки программы", "Checking the app folder" },
            { "Проверьте папку установки. Она содержит ссылку или неожиданные файлы. Установка остановлена.", "Check the installation folder. It contains a link or unexpected files. Installation stopped." },
            { "Проверьте свободное место и доступ к папке программы. Закройте «Перо Arctic» и повторите попытку.", "Check your free disk space and access to the app folder. Close Pero Arctic and try again." },
            { "Программа и её ярлыки будут удалены. Проекты, настройки и ваши почерки сохранятся.", "The app and its shortcuts will be removed. Your projects, settings and handwriting will be kept." },
            { "Программа уже удалена.", "The app has already been removed." },
            { "Проекты, почерки и настройки сохранены.", "Your projects, handwriting and settings were kept." },
            { "Путь к папке слишком длинный. Скачайте ZIP и распакуйте в папку с коротким путём.", "The folder path is too long. Download the ZIP and extract it to a shorter path." },
            { "Размер архива не совпал с ожидаемым. Повторите загрузку.", "Archive size mismatch. Download the file again." },
            { "Распаковка файлов", "Extracting files" },
            { "Скачать WebView2 с сайта Microsoft", "Get WebView2 from Microsoft" },
            { "Скачать ZIP с GitHub", "Download ZIP from GitHub" },
            { "Скачать и установить", "Download and install" },
            { "Слишком много перенаправлений от GitHub. Повторите попытку позже.", "Too many redirects from GitHub. Try again later." },
            { "Соединение с GitHub", "Connecting to GitHub" },
            { "Создание ярлыков", "Creating shortcuts" },
            { "Сохраните работу, закройте «Перо Arctic» и повторите попытку.", "Save your work, close Pero Arctic and try again." },
            { "У вас уже установлена более новая версия «Перо Arctic».", "You already have a newer version of Pero Arctic." },
            { "Удаление", "Uninstall" },
            { "Удаление «Перо Arctic»", "Uninstall Pero Arctic" },
            { "Удаление остановлено", "Uninstall stopped" },
            { "Удаление отменено", "Uninstall canceled" },
            { "Удаление приложения", "Removing the app" },
            { "Удалить", "Uninstall" },
            { "Удалить «Перо Arctic»?", "Uninstall Pero Arctic?" },
            { "Установите компонент Evergreen WebView2 Runtime с сайта Microsoft. Затем вернитесь к установке «Перо».", "Install Evergreen WebView2 Runtime from Microsoft, then return to the Pero installer." },
            { "Установить", "Install" },
            { "Установка", "Install" },
            { "Установка «Перо Arctic»", "Install Pero Arctic" },
            { "Установка для текущего пользователя", "Install for this user" },
            { "Установка остановлена", "Installation stopped" },
            { "Установщик уже открыт. Перейдите к его окну на панели задач.", "The installer is already running. Open it from the taskbar." },
            { "Часть ярлыков не создана. Приложение доступно в папке установки.", "Some shortcuts could not be created. You can open the app from its installation folder." },
            { "Язык интерфейса", "Interface language" },
            { "Язык можно изменить в приложении.", "You can change the language in the app." },
            { "Язык не сохранён. Выберите его в приложении.", "Language not saved. Select it in the app." },
        };

        // Installer and editor share a preference in the user profile. The
        // installed program directory is verified independently by the receipt.
        private static string Preference
        {
            get { return Path.Combine(Environment.GetFolderPath(Environment.SpecialFolder.LocalApplicationData),
                                      "PeroArctic", "ui-language.json"); }
        }

        internal static bool IsEnglish;
        internal static string T(string source)
        {
            string target;
            return IsEnglish && English.TryGetValue(source, out target) ? target : source;
        }

        internal static void Initialize()
        {
            IsEnglish = CultureInfo.CurrentUICulture.TwoLetterISOLanguageName != "ru";
            try
            {
                SafePath.Check(Preference);
                if (SafePath.Exists(Preference) && new FileInfo(Preference).Length <= 128)
                {
                    Match result = Regex.Match(File.ReadAllText(Preference),
                        @"^\s*\{\s*""code""\s*:\s*""(ru|en)""\s*\}\s*$", RegexOptions.CultureInvariant);
                    if (result.Success) IsEnglish = result.Groups[1].Value == "en";
                }
            }
            catch (Exception) { /* Default to the Windows display language. */ }
        }

        internal static bool Save()
        {
            return SaveTo(Preference);
        }

        internal static bool SaveTo(string path)
        {
            string temporary = null;
            try
            {
                SafePath.Check(path);
                Directory.CreateDirectory(Path.GetDirectoryName(path));
                SafePath.Check(path);
                string temp = path + "." + Guid.NewGuid().ToString("N") + ".tmp";
                using (var stream = new FileStream(temp, FileMode.CreateNew, FileAccess.Write, FileShare.None))
                {
                    temporary = temp;
                    byte[] data = Encoding.UTF8.GetBytes(IsEnglish ? "{\"code\":\"en\"}" : "{\"code\":\"ru\"}");
                    stream.Write(data, 0, data.Length);
                }
                for (int attempt = 0; ; attempt++)
                {
                    try
                    {
                        if (SafePath.Exists(path)) File.Replace(temporary, path, null);
                        else File.Move(temporary, path);
                        break;
                    }
                    catch (IOException)
                    {
                        if (attempt >= 2) throw;
                        Thread.Sleep(40);
                    }
                }
                temporary = null;
                return true;
            }
            catch (Exception)
            {
#if OFFLINE_TEST
                throw;
#else
                return false;
#endif
            }
            finally
            {
                if (temporary != null)
                    try { File.Delete(temporary); } catch (Exception) {}
            }
        }
    }
}
