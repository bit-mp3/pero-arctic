# Tables, photos and page sharing

[Русский](TABLES_AND_IMAGES.md)

## Tables

Open **Insert → Table** or **Arctic tools → Tables and forms**. Double-clicking a table or its continuation on a later page opens the same table. **From project** lets you find a table even if its grid is hidden.

### Edit on the page

- Drag a cell to move the table. The horizontal position applies to all parts. Each continuation can have a separate top offset. Rows reflow with repeated headers and merged cells kept together.
- Drag the right edge to resize the table or an internal divider to redistribute width between two adjacent columns. A merged cell has no draggable internal border.
- The selection toolbar accepts a width in mm for the whole table or the left column of the selected pair. Double-click a cell to edit it directly.
- Tab to the page and press Enter. Up and Down select a table. Left and Right adjust width by 1 mm, with Shift by 0.1 mm, or with Ctrl select another divider. Enter opens the editor. Esc cancels dragging or clears selection.
- Delete or × removes the entire table including continuations. Ctrl+Z restores it on the same page. Ctrl+Y redoes the edit.

- Choose **Open file** and pick an XLSX, ODS, CSV, TSV, DOCX, PDF or image file. Choose a worksheet for a workbook or a page for a PDF. If several grids are detected, choose the one to import.
- To paste a rectangular range from Excel, select the starting cell and press Ctrl+V. Line breaks inside quoted TSV fields are preserved.
- Select the first cell, then Shift-click the last one. On touch screens, tap the cell address above the table and choose the last cell. Select entire rows or columns using their headers.
- **Merge** combines nonempty values, separated by spaces. **Split** keeps the combined text in the top-left cell. **Undo** restores the original values.
- Change column width, row height and alignment across a selection. The **Structure** menu inserts or deletes rows and columns. Enter moves down and Shift+Enter adds a line inside a cell.
- Under paper size and placement, set the table origin, the number of header rows and dimensions in millimetres. Changing the paper size repaginates the table.

The letter height setting controls capital letters in the selected handwriting. Long entries wrap or shrink within a cell. The preview lists affected cells and the smallest letter height for the displayed portion. Increase row height or column width if the text looks too small. Merged rows move to the next page together. Headers can repeat. If a merged group is taller than an entire page, reduce its height before inserting it.

### Fit rows to text

Set **Letters, mm** and select **Fit rows to text** below the preview. Arctic measures the selected handwriting across the table and grows crowded rows. Column widths, text and merged cells stay intact. Review page breaks and repeated headers with the page selector. Ctrl+Z undoes resizing. Run this action again after editing text or column widths.

If a single character exceeds the available width or a row group exceeds the page height, widen the column or split the text. An unsuccessful fit keeps the original dimensions. **Preprinted form** disables this action to preserve alignment.

**Clip to complete lines at full size** is off by default. Turn it on to retain the chosen size on a fixed form. If text overflows, only the first complete lines that fit will print. Warnings below the preview list clipped cells and cells where no text fits on the selected page. Check each page. The project and XLSX keep the full text.

### Try it

Copy these four tab-separated lines and paste them into A1.

```text
No.	Trial	U, V	I, A
1	No load	12.4	0.10
2	Under load	11.9	0.85
3	Repeat	12.0	0.80
```

Select A1:D1 and centre the header. Set a total of 45 rows and a row height of 10 mm. Select the second page in the preview and check the repeated header.

### Back to Excel

Choose **Download XLSX**. If multiple tables are available, save the open table or all project tables, each on a separate worksheet. Insert a new draft into the project before exporting the whole set. The export keeps merged cells, alignment and frozen header rows. Sizes convert to Excel units, so column widths can vary slightly. Values are stored as literal text. Original Excel formulas and macros are not restored.

### Import details

Standard DOCX import turns supported tables into separate objects. Word illustrations remain separate images. Their positions relative to cells may differ. If Arctic cannot represent a table as a rectangular grid, its text stays in the document. Open a DOCX in the table editor to select an individual table.

Arctic does not run Excel, formulas or macros and does not follow external links. XLSX formulas use the stored results when available. Otherwise, the formula appears as plain text. Some custom number formats and workbook styles may differ. Spreadsheet files can be up to 16 MB. A table can contain up to 1,000 rows, 64 columns and 12,000 cells.

## Filling in a preprinted form

1. Photograph the whole page, including its corners, or open a PDF page or scan. The table needs visible lines and an outer border.
2. Check the detected rows, merged cells and dimensions. Arctic uses the PDF page dimensions and estimates photo scale from the current paper size. After perspective correction, verify the margins and width with a ruler.
3. If you need the original text, run text recognition. Windows OCR uses the selected local language pack and fills only empty cells. Verify numbers and symbols manually.
4. For preprinted paper, keep **Preprinted form, write text only** enabled. Dashed guides do not print. Clear values that are already present on paper.
5. For a fresh table on blank paper, clear the preprinted form option. Check margins and dimensions before printing.

Faint or broken lines and irregular merged cells may need manual corrections. To read an entire page, use the separate text recognition tool for photos and PDFs.

## Photos and drawings

Open **Arctic tools → Photos and drawings** or **Choose style and size** in the selected image settings. With an existing image selected, **Apply** updates it. Opening another file and choosing **Insert** creates a new image.

Automatic mode distinguishes high-contrast line drawings from photographs using their brightness distribution. Choose a style to override it.

| Style | How it draws |
| --- | --- |
| Portrait | Local contrast and angled strokes bring out subtle lighting |
| Hatching | Layers of hatching add density in the shadows |
| Lines | Parallel lines change density across the image |
| Wave | Brightness modulates a continuous path |
| Line art | Thin outlines for monochrome artwork |
| Contours | Local detail under uneven lighting |

**Fit** preserves the full image and its proportions. **Crop to margins** lets you shift the crop with a slider. **Stretch** changes the proportions. An existing image can keep its current size. Captions are drawn below the image using the document handwriting. Compare the source and preview before applying.

Ink length is the distance travelled with the pen down. XY travel time uses the drawing and travel speeds. Acceleration and pen lifts add time, so use the estimate to compare styles. Point and lift counts are calculated before print profile optimisation.

## Reserving space for printed illustrations

1. Open **Arctic tools → Pictures to cut out**. Choose whether to plot new pictures with the pen or reserve space for illustrations from Word or all ordinary insertions. Arctic remembers the setting.
2. Open a Word file or insert pictures. In the cutout panel select individual pictures, all pictures or **Word only**. **Arrange in rows** places the selected images side by side and moves the rest to new rows or pages. **Reset positions** reverts the draft arrangement before applying.
3. Switch between **On the page** and **A4 cutouts**. The pen draws two corners and a number. The shaded area is for preview only. **Apply and download A4** saves the layout and exports only checked pictures. When pictures 2 and 4 are checked, their numbers remain 2 and 4. Print the PDF at actual size (100%). Rotating a picture by 90° preserves its dimensions.
4. To plot a picture with the pen again, uncheck it and choose **Apply to sheet**. Create a fresh PDF when you add, remove, resize or reorder illustrations.

Word can reuse an image at different sizes. Arctic reads each occurrence, its dimensions, rectangular crop, right-angle rotation, explicit page breaks and positions relative to the page or margins. Inline pictures follow the handwritten text. Line wrapping, margins and existing objects can change the layout. Oversized pictures scale to the writing area with a warning. Office charts, pictures in complex shapes, arbitrary rotation, headers and external links may require exporting a PNG first. Check the preview before printing.

## Sharing pages and using templates

Open **Arctic tools → Share pages**.

1. In **Send**, check the current page. Download a `.paths.json` file or choose an output folder. When writing directly to a folder, Arctic creates a new file and verifies the saved contents.
2. On the other computer, open the file in **Receive**. Refresh shared folders manually. If your environment does not support a directory picker, use the download and open-file buttons.
3. **1:1** keeps the origin at the top-left of the page. If the destination paper is smaller, fit the drawing to the margins and check the scale. Choose **Add to new page**. This inserts a movable vector drawing on a separate page. Printing requires a separate action.
4. Under **SVG templates**, open a file or select a folder. Choosing a filename opens the scaling preview for manual insertion. Only files directly inside the selected folder are listed.

The file contains a format identifier, paper dimensions and stroke coordinates in millimetres. It excludes editable source text, fonts, image files, machine settings and motion commands. **Drawings and handwritten text remain visible.** Check the preview before sharing. The importer rejects files over 12 MB, page sides over 2,000 mm, more than 60,000 strokes or 300,000 points, additional fields and coordinates outside the paper.

This example defines one line 20 mm long.

```json
{"format":"arctic.paths.v1","width_mm":210,"height_mm":297,"strokes":[[[10,10],[30,10]]]}
```

### Multiple folders and template exchange

Where folder selection is supported, choose several folders one at a time. Each section remembers up to 12 recent folders in the current window. **Forget folder** removes a folder from that list. Files on disk stay intact. Restarting clears the list.

- Refreshing is manual by default. **Refresh while the library is open** checks names every three seconds on the visible SVG tab. Changing folders, leaving that tab or closing the library turns the option off. No drawings are sent or inserted automatically. Opening a file reads its latest contents. The list shows up to 500 matches from the first 5,000 entries.
- To share templates, choose a folder, filter the names and verify the count on **Download ZIP**. The archive contains filenames and vector paths at the original SVG scale. Colours, layers and source metadata are excluded. Convert labels to paths first. Filenames and visible paths can contain personal information.
- **Open ZIP** loads validated paths in memory. Choose a drawing, review the scale and insert it manually. No files are extracted to disk or changed in your folder.

Use a flat ZIP of individual SVG files without folders, links, scripts, live text, embedded images, duplicate names or passwords. Limits are 80 files of up to 2 MB each, 12 MB combined, 100,000 points per template and 300,000 points or 60,000 paths for the whole collection. Width and height must each be between 1 and 2,000 mm. Convert complex SVG effects to ordinary paths first.
