# Translations

Laydown speaks 29 languages. Each has one file: `laydown/locale/<language>.po`. The first versions were made by AI with a
word list for printing terms and checked by machine. If you speak one of them, you will find things to improve. Please do.

## Correct a text

1. Open the `.po` file in any text editor, or in [Poedit](https://poedit.net).
2. Find the English text (`msgid`) and change the translation below it (`msgstr`).
3. Keep words in braces, such as `{name}`, exactly as they are. A single `&` marks the keyboard letter of a menu entry.
4. Check it: `python tools/translations.py check de`

One name for one thing: when a sentence mentions a setting, use the same word as the setting itself has.

## Add a language

1. Add it to `LANGUAGES` in `laydown/i18n.py`, its plural rule to `PLURALS` in `tools/translations.py`, and its tag to
   `AppxManifest.xml`.
2. `python tools/translations.py update` writes a file with every text to translate.
3. If its letters are not in Segoe UI, name a font in `laydown/ui/language.py`.
4. `python tools/look_at_languages.py <folder> <language>` (Windows) opens every part of the window and lists texts that are
   cut off. The pictures go into the folder.

## New texts in the code

Write them in English inside `tr("...")`, or `trn("{n} sheet", "{n} sheets", n)` where a number decides. Then run
`python tools/translations.py update` and translate what is new; the tests fail until every language has it.
