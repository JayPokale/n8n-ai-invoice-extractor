# AI invoice extraction in n8n: PDF invoices to checked rows

The n8n version of the [Python invoice extractor](https://github.com/JayPokale/ai-invoice-extractor): each PDF invoice that arrives is read, every field and line item is extracted by AI into a fixed schema, and **plain code checks the maths** before anything is saved. Invoices whose line items don't add up to the subtotal, whose totals don't match, or that lack a date are marked `needs_review`, and accounts get a Slack message. The AI copies what's printed; it never "fixes" a supplier's numbers.

![The workflow in n8n](screenshots/workflow.png)

## What it does

1. **Receives** a PDF (here a form upload to a webhook; in your setup an email attachment, a new file in Google Drive or Dropbox, or an n8n Form).
2. **Reads the text** from the PDF with n8n's built-in *Extract From File* node. No OCR service is needed for PDFs that contain text.
3. **Extracts** supplier, tax number, invoice number, dates, currency, every line item (description, quantity, unit price, amount), subtotal, discount, tax rate, tax and total. The rules are the same as the Python version: copy what's printed; dates as YYYY-MM-DD read the way the invoice's country writes them; German `1.658,60` and Indian `1,53,100.00` become plain numbers; split taxes (CGST + SGST) are added up.
4. **Checks** with code, not AI: required fields, valid dates, the due date not before the invoice date, a real ISO currency code, each line's quantity × price, line items against the subtotal, and subtotal − discount + tax against the total.
5. **Logs** one row per invoice (line items as JSON) and replies with the record. `needs_review` invoices alert accounts in Slack with the reason.

If the AI step fails, the invoice is still logged as `needs_review`, so nothing disappears.

## Test run

The same 8 invoices and ground truth as the Python version: fictional companies in 7 countries and 5 layouts, a 40-line two-page invoice, a 10% discount, a supplier's arithmetic error and a missing date ([`test/samples/`](test/samples/)). Scored field by field with the same scorer ([`test/score.py`](test/score.py)).

**Result: 362 to 364 of 364 fields across 5 runs (363, 363, 363, 362, 364).** Every invoice-level field was right in every run (88/88), the two problem invoices were flagged every time (8/8 statuses), and the 2 review alerts were sent every time. Runs 4 and 5 used the final file as published here, imported into a fresh workflow with an empty table; run 5 used this folder's self-contained test runner and scored 364/364. Full output of that run: [`out/invoices.json`](out/invoices.json), [`out/alerts.json`](out/alerts.json).

**Every miss was the same ambiguous case:** "(hours)" dropped from a line description ("Content updates (hours)" → "Content updates"; once also on invoice 01). The text n8n reads from the PDF contains "(hours)"; the model treats it as a unit, which the prompt says to leave out of descriptions. The ground truth keeps it. On a client job, this rule is set to the client's preference and tested on their invoices; it wasn't tuned to this test set.

The Python version scores 364/364 on the same files. It reads the PDF with `pdftotext -layout`, which keeps the columns apart; n8n's built-in reader joins each row into one line of text.

The two problem invoices, as accounts sees them in Slack (from that run):

```
🧾 Invoice needs a look: 07_uk_arithmetic_error.pdf
Thistle & Pine Cleaning Services Ltd · INV-3381 · GBP 1560
line items add up to 1240.00, but the subtotal is 1300.00

🧾 Invoice needs a look: 08_nz_missing_date.pdf
Orchard Byte Web Services Ltd · OB-0219 · NZD 956.23
missing invoice_date
```

**AI service stopped** ([`test/run_fallback.py`](test/run_fallback.py)): the invoice was logged as `needs_review` ("extraction failed: the AI step did not return a result") and accounts were alerted, 8 seconds after the upload.

## Made for your business

- **Where invoices come from:** replace **New invoice** with a Gmail/Outlook trigger (attachments), a Drive/Dropbox "new file" trigger or an n8n Form. Map the PDF to `data`.
- **Where rows go:** Google Sheets, Airtable, Xero or QuickBooks, instead of or as well as the table.
- **Scanned (image) PDFs:** add an OCR step before the AI (a vision model or an OCR service); text PDFs need none.
- **Your fields:** add PO numbers, cost centres or project codes to the schema in **AI extract** and to the checks.

## Run it yourself

You need n8n (self-hosted or Cloud) and an OpenAI API key, in your own account.

1. **Import** [`workflow/invoice-extractor.json`](workflow/invoice-extractor.json).
2. **Create a data table** `invoices` with the text columns `file, status, issues, vendor_name, vendor_tax_id, invoice_number, invoice_date, due_date, currency, line_items` and the number columns `subtotal, discount, tax_rate, tax_amount, total`.
3. Select your OpenAI credential in **AI model** (`gpt-5-mini`; any OpenAI-compatible endpoint works through the credential's Base URL).
4. In **Settings**, set your Slack incoming-webhook URL. **Publish**, then upload a PDF: `curl -F "data=@invoice.pdf" https://<your-n8n>/webhook/invoice-in`.

To repeat the test against a local n8n (`http://127.0.0.1:5678`): `python3 test/run_demo.py`. It uploads the 8 samples, records the Slack alerts on port 8788, writes `out/invoices.json` and `out/alerts.json`, and prints the field-by-field score.

**Test setup:** n8n 2.50.9 (self-hosted). The AI step ran through an OpenAI-compatible endpoint backed by Claude Haiku. Each invoice took about 6 seconds end to end (12.6 s for the 40-line, two-page one).

## Limits of this demo

- 8 invoices is a small test. Before going live, I'd run 30–50 of your real invoices the same way and show you the score.
- Text PDFs only; scanned images need an OCR step.
- The checks catch inconsistent numbers, not a consistent mistake (if the AI misread both a line and the subtotal the same way, the maths still adds up). That's why every field was also scored against the ground truth.
- The webhook has no authentication because the test harness calls it. A real trigger (email, Drive, a form with auth) doesn't need one.

## Who built this

Jay Pokale. I build AI automations and data pipelines for small businesses (n8n, Make, Zapier, Python), at a fixed price, in your own accounts. Get in touch: [studio.jaypokale.me](https://studio.jaypokale.me)
