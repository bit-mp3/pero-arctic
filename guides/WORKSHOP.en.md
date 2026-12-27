**English** · [Русский](WORKSHOP.md)

# Handwriting workshop

[Download page](https://bit-mp3.github.io/pero-arctic/en.html) · [Download the workshop ZIP](https://github.com/bit-mp3/pero-arctic/releases/latest/download/Pero-Workshop.zip)

Open **Handwriting** in the Windows app or extract the ZIP and open **Pero-Workshop.html** in a browser. You can draw offline without a plotter. Use the menu beside the logo to choose English or Русский. The workshop remembers this choice separately from your alphabet.

## Your first word

1. Choose **New handwriting** and give it a name. To follow the diagram below, select **Russian** under **Alphabet**, then **Lowercase**.
2. Draw “м” and “а”. Keep the main body of each letter between the yellow and green lines. Choose the next letter in the grid. On narrow screens, swipe sideways through the letters.
3. On “м”, select **Exit** and touch the end of the main stroke. On “а”, select **Entry** and touch the start of the stroke. Enable **Join this letter** on both drawings.
4. Type **ма** in the **Live handwriting test** below the canvas. For **мама** you will also need an exit on “а” and an entry on “м”.
5. Choose **Save as new**. To transfer your work to another computer, choose **Download JSON**.

## Entry and exit

![How the exit of one letter connects to the entry of another](../docs/images/en/connections.png)

**Entry** is the green dot where the line arrives from the previous letter. **Exit** is the red dot where it leaves for the next one. An initial capital often needs only an exit. The last letter can have just an entry.

To shape the curve, press and drag while setting a point. The small square controls the direction. Drag toward the previous letter for entry and toward the next for exit. To move a point, select the same tool and place it again. You can resume drawing straight away.

| Control | Effect |
| --- | --- |
| Auto | Places the entry at the beginning of the first stroke and the exit at the end of the last one. Check the exit after adding the dots or accents on “ё”, “й”, “ü” and “i”. |
| Join this letter | Turns joins on or off for the current variant, keeping both points. |
| × beside Entry or Exit | Clears one point. The last × in the row clears both. |
| How to join letters | Opens the interactive “ма” diagram. Disable either point to see what breaks the join. Your own drawing stays intact. |

If a join disappears, check the exit on the left letter, the entry on the right and both checkboxes. Variants 2 and 3 may have different points. Spaces, numbers, symbols and line breaks interrupt joins.

## Alphabets

Changing the alphabet updates the letter grid and sample phrase. Your drawings stay in one style. All alphabets are included in both the Windows app and the HTML workshop. Each has a **Lowercase** and **Uppercase** set. **RU** and **EN** are shortcuts for Russian and English.

![Drawing ü in the German alphabet](../docs/images/en/handwriting.png)

The counter covers both cases. A letter counts as drawn if any variant has strokes. **Next blank** jumps to the next empty card. The same Latin “a” works in several languages. Cyrillic “а” is a separate letter, as are “u” and “ü”.

The workshop includes 52 left-to-right alphabets.

| Script | Languages |
| --- | --- |
| Cyrillic | Bashkir, Belarusian, Bulgarian, Kazakh, Kyrgyz, Macedonian, Mongolian, Ossetian, Russian, Serbian, Tajik, Tatar, Ukrainian |
| Latin | Azerbaijani, Albanian, English, Basque, Welsh, Hungarian, Vietnamese, Danish, Indonesian, Irish, Icelandic, Spanish, Italian, Catalan, Latvian, Lithuanian, Malay, Maltese, German, Dutch, Norwegian, Polish, Portuguese, Romanian, Slovak, Slovenian, Turkish, Turkmen, Uzbek, Finnish, French, Croatian, Czech, Swedish, Esperanto, Estonian |
| Other | Armenian, Greek, Georgian |

Each card holds one character. Write combinations such as “ch” letter by letter. Use precomposed accented characters such as “é”. The workshop does not translate document text, supply handwritten drawings for every language or perform contextual right-to-left shaping.

**Symbols** includes numbers, punctuation, math operators, subscripts, superscripts and arrows. Create a custom section and paste several characters or Unicode codes such as `Ω Δ U+00B0`. Add up to 512 characters at once. Spaces and duplicates are skipped.

The character sets were checked against [Unicode CLDR exemplars](https://cldr.unicode.org/translation/core-data/exemplars). Card order and variants are defined in the [local catalog](https://github.com/bit-mp3/pero-arctic/blob/main/source/static/js/alphabets.js).

## Drawing and size

| Control | How to use it |
| --- | --- |
| Draw | Draw with a mouse, finger or pen. Each contact starts a new stroke. |
| Undo | Reverses the most recent change to this variant. Check the result before switching letters. |
| Eraser | Drag over the portion of a stroke you want to remove. Select Draw when done. |
| Move | Drag the drawing together with its entry, exit and handles. |
| Clear | Removes the strokes of the current variant. Clear the join points separately as needed. |
| Snap to baseline | Places the lowest point on the green line. Position letters with descenders, such as “p” and “y”, manually. |
| Canvas guides | Blue marks the capital height. Yellow guides lowercase letters. Green is the baseline. Red and purple guide descenders. |
| Character width | The vertical guides reserve space for the letter. Strokes can extend past them. Adjust the guides and check spacing in a word. |
| Letter height | Enter a height and choose Apply. It includes accents and descenders. Width and joins scale with the drawing. The gallery can resize one variant or all of them. |

## Variants, samples and saving

- **Variant 1** opens when you switch letters. The second and third variants initially follow the first. Edit a loop, angle or stroke ending, then check the joins on each variant.
- **Sample** uses a phrase in the selected alphabet. Changing the alphabet keeps any text you typed. The button inserts a sample at the cursor or replaces a selection.
- **Copy from template** copies one letter. **Copy all** replaces the set of letters. Save a copy first.
- **Add letters** lets you select a source style, a category, individual characters or the entire category. Variants, sizes and joins transfer together. Existing letters are preserved by default. Enable replacement before selection to overwrite them.
- **Handwriting gallery** shows drawings from saved styles. Select an alphabet in the workshop and open its tab in the gallery. Click a drawing to open that variant on the canvas.
- **Autosave** runs when you switch letters. Check the message below the name. **Save changes** updates the open user style. **Save as new** makes a separate copy.
- **Download JSON** exports letters, variants, dimensions and joins. To restore, use **Open JSON** and save the style. HTML drafts live in browser storage. Save a file before clearing browser data or moving the HTML.
- **Share with a friend** makes an offline workshop ZIP with the selected alphabet. Your drawings are omitted by default. Select **Include current handwriting** to share them. The recipient extracts the ZIP and opens the HTML file.
