# Account Manager Command Center

A single-user tender workspace for manual uploads, on-demand requirement analysis, clarifications, costing and Office exports. Tender processing and exports run on your computer without online services or Microsoft 365 credentials.

## Launch on Windows x64

1. Use **Extract All** to unpack the entire ZIP into a folder you control.
2. Double-click **Launch Account Manager.cmd** in the extracted folder. The bundled Python runtime and dependencies launch offline.
3. Your default browser opens **http://127.0.0.1:3000/**. Keep the command window open during use. If Windows has no default browser, open the address manually.
4. Close the command window to stop the app. If port 3000 is in use, close the existing listener before relaunching.

The workspace starts empty every time. **Session → Save workspace** is optional and creates `data/saved-workspace.sqlite3` beside the app. It contains the opportunities, uploaded documents, mappings and versions in that session. **Load saved workspace** restores this file on demand. **Clear session** empties the current workspace. **Delete saved workspace** removes the saved copy. Exported files are separate downloads under your browser's control.

The launcher entry point was exercised on Linux. The bundled Windows runtime, Windows batch launcher, and Microsoft Office rendering require execution on a native Windows machine.

## Work an opportunity

1. Create an opportunity and upload each RFP, RFQ, annex or quote using **Tender Documents**. PDF, DOCX, XLSX, CSV, TXT and Markdown are supported. Text-only PDF extraction flags blank pages for manual OCR. Click **Analyze pending files** after uploading. The requirement register links findings to the original file and locator.
2. Verify deadlines, conflicting dates, mandatory requirements, SLAs, milestones and every requested pricing schedule against the source. Review or exclude each register item. Add missing items manually.
3. Review the customer, vendor and internal presales questionnaires. The suggestions use local, rule-based discovery for technologies including SIEM, endpoint detection, managed SOC, firewalls, PAM, DLP, vulnerability management, SOAR and WAF. Add technology-specific questions where needed. Enter answers and linked cost line IDs or assumptions. Download editable Word copies by audience as needed.
4. Convert reviewed requirements into cost lines or add lines manually. Use quantity for license counts or service effort. Quote and role fields are internal. Use contract term for the number of monthly, quarterly or annual billing periods. Prices use the entered currency and options remain separate. The app does not source or convert FX rates. A zero price must be explicitly entered. Add customer-visible scope details to the customer-facing description.
5. Upload the original Office files from **Template Mapping**. Verify the mappings against your originals, including internal and customer-facing ranges. Review the customer BOQ, terms and validation on **Proposal & Export**, then confirm and download the ZIP. It contains the internal workbook and the separate customer Word proposal. The app does not send either file.
6. Open **Version History** to save or inspect snapshots or restore one as a new version. The app saves current edits immediately when you click Save. Uploads and exports also save snapshots.

## Mapping notes

The two original templates were unavailable for verification. The release starts empty and includes only standard export layouts. New opportunities can use the standard Excel and Word layouts without templates. A package titled **Standard Financial Package** uses these layouts. With two approved mappings, the default is to use your uploaded templates.

**Excel.** Inspect sheet names, existing formulas, cell addresses and named ranges in the app. Save a JSON array of sheet ranges. Each entry uses the Excel sheet name, a first and last data row, and a field-to-column map. An optional category routes selected lines to dedicated ranges. The `reconcile` entries point to workbook total formulas by currency and option.

```json
[
  {
    "sheet": "Internal P&L",
    "start": 5,
    "end": 24,
    "columns": {
      "description": "B", "quantity": "G", "currency": "H", "cost": "I",
      "sell": "J", "billing": "K", "periods": "L", "line_cost": "P", "line_sell": "Q"
    },
    "reconcile": [
      {"cell": "P26", "field": "cost", "currency": "SAR", "option": "Base"},
      {"cell": "Q26", "field": "sell", "currency": "SAR", "option": "Base"},
      {"cell": "Q27", "field": "profit", "currency": "SAR", "option": "Base"}
    ]
  },
  {
    "sheet": "Customer BOQ",
    "start": 5,
    "end": 24,
    "columns": {
      "option": "A", "category": "B", "description": "C", "quantity": "D",
      "unit": "E", "billing": "F", "periods": "G", "currency": "H", "sell": "I", "line_sell": "J"
    },
    "reconcile": [{"cell": "J26", "field": "boq", "currency": "SAR", "option": "Base"}]
  }
]
```

Keep mapped inputs writable and existing data rows blank. Formula checks support explicit same-sheet arithmetic, `ROUND(...,2)`, and `SUM(A1:A10)`. Mapped line formulas support quantity times unit value, times periods where applicable. Unsupported reconciliation formulas block export until a supported cell is mapped. The app updates formula caches for the verified calculations and asks Excel to recalculate on open. It preserves the original workbook and its existing formula text. Native Office rendering and the original workbook's formulas, protection, and formatting require validation once supplied.

**Word.** Use zero-based indices for the existing BOQ table and its prototype body row. Map Word column labels such as `Description`, `Qty`, `Currency`, `Billing`, `Periods`, `Unit sell`, and `Total` to cell indices. Use `contact` with one body paragraph for the entire block or four entries for separate lines. A table cell location is an array of `[table, row, column, paragraph]`. Map optional body paragraphs with `title`, `customer`, and `terms`. The preview shows the data going into the BOQ. Open the resulting DOCX in Word for the page layout. The selected prototype row is copied for each line and subtotal. Confirm that the original Word file contains only customer-facing content before first use.

## Acceptance results

The included synthetic tender uses 90 days of SIEM retention with initial ingestion and storage-tier gaps, separate implementation effort, and 12 months of managed SOC. The release includes no synthetic opportunities. The test suite used a separate synthetic tender and test-only Office templates. It also verified that a blank selling price blocks export.

| Measure | Sample result |
| --- | ---: |
| SIEM annual subscription | SAR 91,000.00 |
| Professional services | SAR 28,000.00 |
| Managed SOC, 12 months | SAR 150,000.00 |
| Excel and Word customer total | SAR 269,000.00 |
| Internal cost | SAR 201,200.00 |
| Gross profit | SAR 67,800.00 |
| Gross margin | 25.20% |

Automated checks verify the manual upload-to-export path, source locations, SIEM question behavior, XLSX formula text and style IDs, named ranges, worksheet protection, cached totals, Word line and grand totals, the Word contact block, and exclusion of internal cost, vendor and quote values from the sample Word document.
