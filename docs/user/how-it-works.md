# Using Laydown

## From PDF to press-ready file

1. **Open your PDF.** Use the button, press `Ctrl+O`, or drag the file onto the window. Several files are joined.
2. **Pick your sheet.** Choose the sheet size, how many pages go on it, the marks and the bleed.
3. **Check the preview.** That is your printed sheet. The pink outlines are the cut lines.
4. **Generate the PDF.** Click **Generate PDF**, save the file and send it to the printer.

The settings are grouped in the Source, Layout, Sheet and Marks tabs. [Features](features.md) lists them all.

## The preview is the real thing

The sheets on screen are rendered from an actual imposition, not a sketch of one. The pink outlines are the cut lines
that run will use, so the preview cannot show you one thing and print another.

Zoom with Ctrl and the mouse wheel, drag to move around, and point at a page to see its number and printed size.

## Ready-made jobs

The **Presets** menu sets up common jobs in one click: booklets on A4, A3 or SRA3, a perfect-bound book, cards on both
sides, labels, tickets and handouts. Change what you like and save it as your own.

## Printing both sides

Booklets always use both sides. For cards and other layouts, switch on **Print both sides** under Layout ▸ Second Side.
**Sheet turns over** has to match your printer: print one sheet, hold it up to the light, and if the backs don't sit
behind their fronts, choose the other one.

## Preflight warnings

Before you export, Laydown checks the job: margins that don't fit, pages being shrunk to fit their cell, too little
bleed, low-resolution images, fonts that are not embedded. You hear about it while you can still fix it, not at the
guillotine.

## Page size

By default pages print at their actual size and only shrink when they do not fit their cell (preflight tells you when
that happens). Choose **Fit to cell** under Layout ▸ Arrangement to enlarge pages to fill the cell instead.

## Bleed and page boxes

If your PDF has a trim box and bleed, the way a print-ready export does, Laydown imposes the trim box by default and
can carry the bleed past the cut line, so a slightly-off cut still lands on ink. If your PDF has no boxes, it uses
the whole page.

A file exported without bleed can still be cut to the edge: **Make missing bleed** under Source mirrors the edge of
each page outwards. It works best on backgrounds and photos; look closely at pages with text near the edge.

## Creep

When folded sheets are nested inside each other, the inner pages stick out further at the open edge. Trimming the
stack flush takes more off them, so their margins end up narrower. Creep compensation shifts the pages to even that
out. On a thin booklet you can ignore it.
