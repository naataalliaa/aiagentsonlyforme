# What Digital Products This Platform Actually Supports

*(Updated: the platform now covers every Etsy-accepted digital-download format for
text-based products — PDF, image, Excel, Word, and EPUB, bundled into one ZIP. Video and
music remain not built — see why below.)*

## TL;DR

For any text-based digital product, this platform generates the real written content,
a real cover image (Stability AI), a real multi-page print-ready PDF (ReportLab), and —
when the product genuinely calls for it — a real Excel workbook, Word document, and/or
EPUB ebook, all bundled into one ZIP. That covers every Etsy digital-download format
except audio and video, which nothing in this platform generates.

## Etsy's actual accepted digital-download formats, and this platform's coverage

Per Etsy's own seller documentation (subject to Etsy changing it): PDF, JPG/PNG/GIF,
DOC/DOCX, XLS/XLSX, PPT/PPTX, EPUB, MP3/MP4/MOV/WAV, ZIP — up to 5 files per listing.

| Etsy format | Covered? | How |
|---|---|---|
| PDF | ✅ Yes | `agents/pdf_rendering.py` — real multi-page layout, ReportLab |
| JPG/PNG/GIF | ✅ Yes (PNG) | `integrations/stability.py` — real Stability AI image |
| DOC/DOCX | ✅ Yes, when it fits | `agents/file_rendering.py::render_docx` — real Word document |
| XLS/XLSX | ✅ Yes, when it fits | `agents/file_rendering.py::render_excel` — real spreadsheet |
| PPT/PPTX | ❌ Not built | No slide-deck renderer exists yet |
| EPUB | ✅ Yes, when it fits | `agents/file_rendering.py::render_epub` — real, valid EPUB |
| MP3/MP4/MOV/WAV | ❌ Not built | No audio or video generation anywhere in the platform |
| ZIP | ✅ Yes | `agents/file_rendering.py::bundle_zip` — everything generated, bundled together |

**"When it fits" is a real decision, not a checkbox.** The Design & Visual Production
Agent's own LLM call looks at the product and decides whether xlsx/docx/epub add genuine
value (a budget tracker → xlsx; a novella-style guide → epub; most simple printables →
neither, PDF alone is right). Verified live: a "Monthly Budget Tracker" product correctly
triggered an xlsx recommendation with the reasoning *"customers will type into cells and
rely on SUM/formula automation, which only works in a native spreadsheet file"* — and
correctly declined docx/epub for the same product.

## Why video/audio remain unsupported — the actual reason, not an oversight

- No video generation, editing, or hosting integration exists — no ffmpeg, no video AI,
  no YouTube API.
- No audio/music generation exists — no music AI, no text-to-speech, no audio editing.
- These were explicitly deferred, not forgotten — see prior conversation: images were
  prioritized first given cost/complexity, video and music were intentionally not built
  yet.

## Honest limitations even within what's covered

- **Typography**: no custom font files are bundled, so the design plan's suggested
  typography maps to the closest built-in PDF/Office font family (Helvetica/Times/
  Courier), not the exact font named.
- **Layout**: real, working, automatically generated structure (title, colored headers,
  embedded image, pagination) — not equivalent to a human designer's bespoke layout.
- **Excel**: a straightforward text-to-spreadsheet transfer (one row per section), not
  smart detection of fill-in-the-blank patterns turned into dedicated input cells.
- **Print-shop readiness**: standard-page PDFs, not die-cut/bleed-ready files for things
  like wedding invitations that need exact trim dimensions.

## Marketplace reality check

| Marketplace | Fits which product types | Publishing status |
|---|---|---|
| Etsy | Printables, planners, templates, digital stationery, ebooks | Real integration code exists — needs your Etsy developer app + OAuth credentials |
| Gumroad | Ebooks, templates, PDF courses, software licenses | Real code exists — needs your credentials |
| Payhip | Same as Gumroad | Real code exists — needs your credentials |
| Amazon KDP | Ebooks (Kindle) | No public API exists at all — content can be drafted, but you must always manually upload through KDP's own dashboard |
| Creative Market, Teachers Pay Teachers | Templates, printables, worksheets | Same as KDP — manual upload only, by platform design |
| YouTube, Spotify, TikTok, etc. | N/A | Never integrated — no code exists |

## Not supported at all

| Product type | Why not |
|---|---|
| YouTube videos / video courses | No video generation, editing, or upload integration |
| Music, songs, audio products, podcasts | No audio-generation or audio-editing capability |
| Standalone stock photo / clipart packs (not attached to a text product) | Design agent generates images as part of a product, not a pipeline for selling images as the product |
| Pinterest-only graphic products | Pinterest integration is for *promoting* products via pins, not a marketplace to sell on |
| Slide decks (PPT/PPTX) | No slide-deck renderer built yet — same category as PDF/Excel/Word, just not built |
| Fonts | No font-design capability |
| Software, apps, plugins, code-as-product | No pipeline to package/sell code |
| Physical products (including actual furniture) | Out of scope — digital-only. Furniture/kitchen-science *printables* (build plans, activity worksheets) are fully supported |
| 3D models / game assets | No 3D modeling capability |

## Bottom line

**Good fit:** printable planners, trackers, worksheets, ebooks, guides, budget/spreadsheet
templates, kids' activity/educational printables. The platform drafts real content,
generates a real image, and renders every applicable Etsy document/spreadsheet/ebook
format as a real downloadable file — bundled into one ZIP, ready for a human to review
and publish (or auto-publish once you add marketplace OAuth credentials).

**Poor fit:** YouTube videos, music, slide decks, or standalone image/graphic packs not
attached to a text product.
