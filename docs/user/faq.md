# FAQ

## Does it cost anything?

On the Microsoft Store it is a one-time purchase after a 15-day free trial, with no subscription and no ads, and
buying it supports development. The GitHub downloads and the source code are free and open source under AGPL-3.0.

## Does it upload my documents?

No. Your files are never uploaded to a server. The version from the Microsoft Store asks Windows about your purchase and
the prices; the builds from GitHub use no internet at all.

## Will my pages lose quality?

No. They are embedded as vectors, not re-rendered. Text stays text.

## My PDF has bleed. Does that work?

Yes, that is rather the point. Laydown imposes the trim box by default and can carry your bleed past the cut line.
If your PDF has no boxes, it uses the whole page.

## What's creep?

When you nest folded sheets inside each other, the inner pages stick out further at the open edge. Trimming the stack
flush takes more off them, so their margins end up narrower. Creep compensation nudges the pages to even that out. On
a thin booklet you can ignore it.

## The backs don't line up with the fronts

Your printer turns the sheet the other way. Change **Sheet turns over** under Layout ▸ Second Side and print one sheet
to check. For a landscape sheet, "flip on short edge" in a printer dialog means left to right, and "flip on long edge"
means top to bottom.

## My printer only prints on one side

Click the printer button and choose **Print the fronts**. Put the sheets back into the printer with the empty side to be
printed next, print again and choose **Print the backs**. Which way round the paper goes in depends on the printer, so
try it with one sheet first.

## Can I change the language?

Yes: **View ▸ Language**. By default Laydown speaks the language of your system.

## Can it do work-and-turn?

Not yet. That's a press technique where both forms go on one plate, and getting it subtly wrong wastes plates and
paper, so it stays out until someone who runs a press has checked it. See the [roadmap](../../ROADMAP.md).

## Does it work on macOS or Linux?

Yes. Laydown runs on macOS 11 or later (Apple silicon and Intel) and on 64-bit Linux. Those builds are on
[GitHub](https://github.com/damt-xyz/laydown/releases/latest); the Microsoft Store is for Windows.

## Is there a 32-bit Windows build?

No, and there can't be a sensible one: PyQt6, the toolkit the interface is built on, only publishes 64-bit Windows
packages. Building it for 32-bit would mean compiling Qt itself from source, which this project can't support.

## Why does Windows or macOS warn when I open the GitHub build?

Those builds are not code-signed yet. On Windows choose **More info → Run anyway**; on macOS right-click the app and
choose **Open**. The Microsoft Store version is signed. See [Install and uninstall](install.md).
