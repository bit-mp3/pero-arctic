**English** · [Русский](README.md)

[![Pero Arctic. Handwritten documents for a pen plotter](docs/images/en/cover.png)](https://bit-mp3.github.io/pero-arctic/en.html)

<p align="center">
  <a href="https://github.com/bit-mp3/pero-arctic/releases/latest/download/Pero-Arctic-Setup.exe"><img src="docs/images/en/download.svg" width="298" alt="Download Pero Arctic for Windows x64, EXE"></a>
</p>

<p align="center">
  <a href="https://bit-mp3.github.io/pero-arctic/en.html"><b>Try the handwriting styles</b></a> ·
  <a href="https://github.com/bit-mp3/pero-arctic/releases/latest">Release files</a> ·
  <a href="#your-first-page">Your first page</a> ·
  <a href="BUILD.md">Build from source</a>
</p>

# Pero Arctic 1.1

**New in 1.1** Choose your first ruled line, write on alternate lines, keep page breaks when importing Word documents and test the sheet with Arctic SIM. Find notes, version history and export in File. Press Ctrl+Shift+K to search for a command.

[Tables and images](TABLES_AND_IMAGES.en.md) · [Command line](CLI.md)

Type on the left and see your handwriting on the right. Pick one of ten styles or draw your own letters. You can edit and preview the pen paths before connecting a plotter.

**Choose English or Русский** beside the logo. The editor remembers your choice. The workshop’s Alphabet menu controls which letters you draw, independently of the interface language.

![The same page as typed text and handwriting in style 1](docs/images/en/editor.png)

## Download

For **Windows 10 and 11 x64**, run [**Pero-Arctic-Setup.exe**](https://github.com/bit-mp3/pero-arctic/releases/latest/download/Pero-Arctic-Setup.exe), select your language and choose **Download and install**. The installer downloads the application from GitHub, checks its SHA-256 digest and adds a Start menu shortcut. A desktop shortcut is optional.

| File | When to use it |
| --- | --- |
| [Windows installer](https://github.com/bit-mp3/pero-arctic/releases/latest/download/Pero-Arctic-Setup.exe) | Install or update the editor. Internet access is required during setup. |
| [Portable app](https://github.com/bit-mp3/pero-arctic/releases/latest/download/Pero-Arctic-Windows-x64.zip) | Extract the whole folder and open `Pero-Rust.exe`. |
| [HTML workshop](https://github.com/bit-mp3/pero-arctic/releases/latest/download/Pero-Workshop.zip) | Draw letters offline in your browser. Extract the ZIP and open `Pero-Workshop.html`. |
| [Ten JSON styles](https://github.com/bit-mp3/pero-arctic/releases/latest/download/Pero-Fonts.zip) | Transfer or edit individual handwriting files. All ten are already in the app. |
| [Checksums](https://github.com/bit-mp3/pero-arctic/releases/latest/download/SHA256SUMS.txt) | Verify all four downloads. |

<details>
<summary><b>System requirements, file verification and removal</b></summary>

You need .NET Framework 4.7.2 or 4.8 and [Microsoft Edge WebView2 Runtime](https://developer.microsoft.com/microsoft-edge/webview2/#download). Setup offers a link to Microsoft if WebView2 is missing. You do not need to install Python or Rust separately.

![Windows setup with the English language selected](docs/images/en/installer.png)

The EXE is unsigned. Windows may show a warning. Verify the repository address and compare this PowerShell result with the matching entry in `SHA256SUMS.txt`.

```powershell
Get-FileHash -Algorithm SHA256 -LiteralPath .\Pero-Arctic-Setup.exe
```

Save your work, close the editor and run the new installer to update. To remove the app, go to Windows Settings > Apps > Pero Arctic. See the [installer notes](installer/README.md) for details.

</details>

## Updates

Choose **Updates** beside the logo. In a narrow window, look for the two arrows. You can check manually or turn automatic checks off.

Pero checks stable GitHub releases at startup and once an hour while open. It reuses checks made within the last hour. The prompt waits while a print is running or paused. You can review changes and download the installer, defer the reminder for a day or skip a release. Save the project and close the editor before running setup.

**Moving from a preview build.** If the version in Updates has four numbers, [download the installer manually](https://github.com/bit-mp3/pero-arctic/releases/latest/download/Pero-Arctic-Setup.exe) once and run it over your existing installation. This keeps your handwriting and settings. Version 1.0 and later recognize the new release numbers.

To update the offline workshop, download the new ZIP and transfer your letters using JSON.

<details>
<summary><b>Where to find the installed version</b></summary>

**Download EXE** opens the installer for the displayed release in your browser. Choose **Remind me tomorrow** to see it again in 24 hours. **Skip this version** hides the prompt until a newer release. You can still open **Updates** to review it.

The installed version number appears below the Updates heading.

![Pero Arctic 1.0 with automatic checks enabled](docs/images/en/updates.png)

</details>

## Your first page

1. **Document**. Replace the sample on the left. Use **Insert > Import** for DOCX, PDF or TXT. Check equations, pictures and line breaks after import.
2. **Handwriting**. Choose a style and size at the top. Check the right pane. Each style contains its own set of characters.
3. **Layout**. Choose a notebook, a spread or A4. Set margins, grid size or line spacing. Enable line alignment when using ruled paper.
4. **Review**. Check for missing characters and marks outside the page. Save the project as a `.kxplot` file.
5. **Print**. Inspect the paths. To repeat just part of the page, choose the first and last strokes. Check your device settings and try a short sample on scrap paper first.

> [!IMPORTANT]
> Pero targets compatible GRBL pen plotters with a Z-axis pen lift. The origin, axis direction, travel limits and pen heights depend on your hardware. This release uses simulated controller tests. It has not been tested on a physical plotter.

## Create your handwriting

1. Open **Handwriting > New handwriting**. Choose one of 52 alphabets to see the lowercase and uppercase letters and a sample phrase. The alphabets work offline.
2. Draw two letters along the green baseline. Each letter can have up to three variants. The workshop saves edits when you switch letters.
3. For cursive, set an **exit** at the end of the first letter and an **entry** at the start of the next. Type the pair in the live test. **How to join letters** shows an interactive example.

| Workshop | Gallery |
| --- | --- |
| [![Letter size and joins](docs/images/en/handwriting.png)](docs/images/en/handwriting.png) | [![Letter variants and test phrase](docs/images/en/gallery.png)](docs/images/en/gallery.png) |
| Move the letter, align it with the baseline and adjust its joins. | Compare styles with the same phrase. Resize a single variant or all three. |

One style can contain many alphabets. A Latin letter can be reused across languages. Draw “ü” and “u” separately. Open **Symbols** to create a section for characters outside the built-in sets.

**Add letters** copies one letter or a whole category from another style. **Share with a friend** sends a blank workshop with your chosen alphabet. Select **Include current handwriting** to include your drawings.

[Illustrated guide to joins, size and variants](WORKSHOP.en.md) · [Download the offline workshop](https://github.com/bit-mp3/pero-arctic/releases/latest/download/Pero-Workshop.zip)

## What goes on the page

- Text with indents and alignment, equations with fractions, roots and indices, code and tables.
- Drawings, traced images, function plots and problem templates with Given and Find sections.
- Custom character variants and joins. Save a paper profile for repeated work.

<details>
<summary><b>Reprint a missing section</b></summary>

In **Print**, choose the first and last strokes. Check the blue selection. Gray strokes will be skipped. Switching pages in the editor leaves the running job unchanged.

![Only the blue strokes are selected](docs/images/en/printing.png)

**Pause** keeps the job. **Emergency stop** cancels it. **Clear alarm** sits directly below Emergency stop. Resolve the cause of the alarm before using it. It only sends the unlock command, without moving the pen or resuming the job. It is unavailable while printing or paused. In Sleep the motors are already released. Position the raised pen and use **New print from here** for the next job.

![Clear alarm below Emergency stop on the right of the Print tab](docs/images/en/print-controls.png)

A hardware error may require a separate check. The software stop depends on a working connection. If the connection fails, use the device manufacturer's stop procedure.

</details>

<details>
<summary><b>Local files and network access</b></summary>

The update checker contacts GitHub’s public API. GitHub receives the IP address with the request. The check sends no text, handwriting, keys or plotter data. The editor works offline. You can disable checks under **Updates**.

The installed and portable editions share a local profile in `%LOCALAPPDATA%\PeroArctic`. Save important projects and handwriting to separate files. Uninstalling the app keeps the profile.

The editor and workshop work without a cloud account. The optional AI assistant uses your own OpenAI API key. Submitting a request sends the text and formatting instructions to OpenAI and can incur API charges. Review suggestions before applying them. Windows stores the key locally. It is omitted from exported backups.

</details>

## Development and feedback

[Build](BUILD.md) · [Test coverage](TESTING.md) · [Third-party components and rights](THIRD_PARTY.md) · [Security](SECURITY.md)

[Report a bug](https://github.com/bit-mp3/pero-arctic/issues/new/choose). Include the version number, steps to reproduce and expected behavior. Use a sample without private documents or API keys.
