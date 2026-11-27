# Checklists and aircraft

Both are edited in the configuration page, `/config` → **Content**, from a PC browser or from the tablet.

## Checklists

![Checklist editor](../img/config-checklist-editor.png)

- **New**, **Duplicate** (the shipped examples can only be duplicated), **Edit**, **✕** (moved to a `.trash` folder).
- The editor shows chapters, sections (folded: tap ▸) and lines. Each line has a **kind**:

  | Kind | On the tablet |
  |---|---|
  | Check | item and response, ticked; *indented* and *important* (bold) options |
  | Info | item and value, not ticked (limits, legends) |
  | Subtitle | a heading inside a section |
  | Note | italic text |
  | Warning | red text with ⚠ |
  | Text | a plain line |
  | Table row | cells separated by `\|` |

  A chapter marked *reference only* has nothing to tick (limits, legends). **+** inserts a line below, ▲▼ move, ✕
  removes. Empty lines are dropped when saving; the previous version stays as `.bak` next to the file.
- **Original PDF**: attach the document the checklist comes from; the tablet opens it with the *PDF* button.
- Tablets see the change within 30 seconds; the ticks of a changed checklist are cleared.

### Import from PDF

*Import from PDF* reads a PDF and makes a **draft** checklist with the PDF attached, then opens the editor with the
PDF next to it (on wide screens). It recognises:

- headings on dark bands, or bold capital lines, as sections; bold centred lines as chapters or subtitles;
- text on the left with a value on the right, or `ITEM ....... VALUE`, as items (indented when further right,
  important when bold);
- italics as notes, `-` steps as items, several cells as table rows;
- running headers and footers (dropped).

*From page* skips a cover or a table of contents. Scanned PDFs (images, no text) cannot be read. The import is a
starting point: compare it with the PDF and correct it.

## Aircraft profiles

A profile describes an aircraft: name, **keywords**, registration, callsign, **checklist**, cruise TAS, fuel flow,
fuel unit and type, usable fuel, taxi fuel, final reserve, **minimum runway**, **climb and descent** (rate and ground
speed), notes.

- **Picked by itself**: the profile whose keywords (comma-separated, e.g. `TBM 850, TBM850`) appear in the aircraft
  name sent by the simulator, or in the plan's aircraft. On the Flight page you can choose one by hand (per tablet).
- **Used by**: the fuel tool (trip time at the profile's TAS, fuel flow, reserve, taxi, maximum fuel), the kneeboard
  (aircraft, registration, callsign), Checklists (opens the profile's checklist) and the airport pages (runways
  shorter than the minimum are marked **short**) and the vertical profile (top of climb and top of descent; without
  climb and descent figures it uses 500 ft/min at 80% of the cruise TAS and a 3° descent, marked *generic*).

## Sharing: packages

**⤓** next to a checklist or a profile saves a `.kneedeck.json` package; a profile travels with its checklist.
Registration, callsign and the PDF are left out. *Import package…* adds it to another Kneedeck as new copies (never
overwrites). Only share content you made yourself or that is freely licensed: not copies of aircraft manuals.
