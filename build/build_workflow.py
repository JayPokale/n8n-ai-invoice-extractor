"""Generate the n8n invoice-extraction workflow, deploy it to the local test n8n and export it.

    python3 build/build_workflow.py                       # write workflow/invoice-extractor.json only
    python3 build/build_workflow.py --deploy              # deploy the generated workflow, re-export it
    python3 build/build_workflow.py --deploy --from-file  # deploy the exported file as published

Same extraction rules and checks as github.com/JayPokale/ai-invoice-extractor (extract.py, validate.py), so both are scored
by the same score.py against the same ground truth.
"""
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
TABLE = "invoices"
COLUMNS = [("file", "string"), ("status", "string"), ("issues", "string"), ("vendor_name", "string"),
           ("vendor_tax_id", "string"), ("invoice_number", "string"), ("invoice_date", "string"),
           ("due_date", "string"), ("currency", "string"), ("subtotal", "number"), ("discount", "number"),
           ("tax_rate", "number"), ("tax_amount", "number"), ("total", "number"), ("line_items", "string")]

S, N = {"type": "string"}, {"type": "number"}
SCHEMA = {
    "type": "object",
    "properties": {
        "vendor_name": S,
        "vendor_tax_id": {"type": "string", "description": "As printed without its label; empty if not printed"},
        "invoice_number": S,
        "invoice_date": {"type": "string", "description": "YYYY-MM-DD; empty if not printed"},
        "due_date": {"type": "string", "description": "YYYY-MM-DD; empty if not printed"},
        "currency": {"type": "string", "description": "ISO 4217 code"},
        "line_items": {"type": "array", "items": {"type": "object", "properties": {
            "description": S, "quantity": N, "unit_price": N, "amount": N},
            "required": ["description", "quantity", "unit_price", "amount"]}},
        "subtotal": N, "discount": N, "tax_rate": N, "tax_amount": N, "total": N,
    },
    "required": ["vendor_name", "vendor_tax_id", "invoice_number", "invoice_date", "due_date", "currency",
                 "line_items", "subtotal", "discount", "tax_rate", "tax_amount", "total"],
}

PROMPT = """=Extract the data from the invoice below.

Rules:
- Copy what is printed. Never correct, recalculate or fill in values, even if the arithmetic looks wrong.
- Use an empty string for a text field that is not printed on the invoice. Do not work out a missing date from payment terms.
- vendor_* fields describe the business that issued the invoice, not the customer.
- vendor_tax_id: the vendor's VAT / GST / ABN / sales-tax registration number as printed but without its label ("GB 123 4567 89", not "VAT Reg. No. GB 123 4567 89"), or empty.
- Dates as YYYY-MM-DD. Read day/month order the way the invoice's country writes dates (03/09/2026 on a US invoice is 2026-03-09; 12/02/2026 on a UK or Australian invoice is 2026-02-12).
- currency: ISO 4217 code (GBP, USD, EUR, INR, ...). Work out which dollar from the vendor's country.
- Numbers use a dot as decimal separator and no thousands separators or symbols (German "1.234,56" -> 1234.56; Indian "1,23,456.00" -> 123456.00).
- line_items: every billable line, in order, across all pages. description is the item text exactly as printed, without values that have their own column (item codes, HSN/SAC codes, units).
- subtotal: the printed total before discount and tax.
- discount: total discount as a positive number, 0 if there is none.
- tax_rate: total tax percentage (20 for 20%). If tax is split (e.g. CGST 9% + SGST 9%), add the parts; tax_amount is then the sum of the parts.

Invoice text (from the PDF):
<<<
{{ $('Settings').item.json.text }}
>>>"""

# validate.py, ported: same rules, same wording
CHECK_JS = r"""// The same checks as validate.py: plain code, no AI. An empty list means the invoice passed.
const s = $('Settings').item.json;
const ai = $json.output;
const ISO = new Set(`AED AFN ALL AMD ANG AOA ARS AUD AWG AZN BAM BBD BDT BGN BHD BIF BMD BND BOB BRL BSD BTN BWP BYN BZD
CAD CDF CHF CLP CNY COP CRC CUP CVE CZK DJF DKK DOP DZD EGP ERN ETB EUR FJD FKP GBP GEL GHS GIP GMD
GNF GTQ GYD HKD HNL HTG HUF IDR ILS INR IQD IRR ISK JMD JOD JPY KES KGS KHR KMF KPW KRW KWD KYD KZT
LAK LBP LKR LRD LSL LYD MAD MDL MGA MKD MMK MNT MOP MRU MUR MVR MWK MXN MYR MZN NAD NGN NIO NOK NPR
NZD OMR PAB PEN PGK PHP PKR PLN PYG QAR RON RSD RUB RWF SAR SBD SCR SDG SEK SGD SHP SLE SOS SRD SSP
STN SVC SYP SZL THB TJS TMT TND TOP TRY TTD TWD TZS UAH UGX USD UYU UZS VES VND VUV WST XAF XCD XCG
XOF XPF YER ZAR ZMW ZWG`.split(/\s+/));
const TOL = 0.01;
const num = (v) => (typeof v === 'number' && Number.isFinite(v) ? v : null);
const close = (a, b, t = TOL) => Math.abs(a - b) <= t + 1e-9;
const blank = (v) => (v === undefined || v === null || String(v).trim() === '' ? null : v);

const inv = {
  vendor_name: blank(ai.vendor_name), vendor_tax_id: blank(ai.vendor_tax_id), invoice_number: blank(ai.invoice_number),
  invoice_date: blank(ai.invoice_date), due_date: blank(ai.due_date), currency: blank(ai.currency),
  subtotal: ai.subtotal, discount: ai.discount, tax_rate: ai.tax_rate, tax_amount: ai.tax_amount, total: ai.total,
  line_items: (ai.line_items || []).map((i) => ({ description: i.description, quantity: i.quantity, unit_price: i.unit_price, amount: i.amount })),
};
const issues = ['vendor_name', 'invoice_number', 'invoice_date', 'currency', 'subtotal', 'total']
  .filter((f) => inv[f] === null || inv[f] === undefined || inv[f] === '').map((f) => `missing ${f}`);
const dates = {};
for (const f of ['invoice_date', 'due_date']) {
  const v = inv[f];
  if (v === null) continue;
  const d = /^\d{4}-\d{2}-\d{2}$/.test(v) ? new Date(v + 'T00:00:00Z') : null;
  if (!d || isNaN(d) || d.toISOString().slice(0, 10) !== v) issues.push(`${f} is not a valid YYYY-MM-DD date: '${v}'`);
  else dates[f] = d;
}
if (dates.invoice_date && dates.due_date && dates.due_date < dates.invoice_date) issues.push('due_date is before invoice_date');
if (inv.currency !== null && !ISO.has(inv.currency)) issues.push(`currency '${inv.currency}' is not an ISO 4217 code`);
if (!inv.line_items.length) issues.push('no line items');
const amounts = [];
inv.line_items.forEach((it, k) => {
  const n = k + 1, q = num(it.quantity), p = num(it.unit_price), a = num(it.amount);
  if (a === null) { issues.push(`line ${n}: amount is not a number`); return; }
  amounts.push(a);
  if (q !== null && p !== null && !close(q * p, a, Math.max(TOL, Math.abs(q) * 0.005)))
    issues.push(`line ${n}: ${q} x ${p} = ${(q * p).toFixed(2)}, but the amount is ${a.toFixed(2)}`);
});
const v = {};
for (const f of ['subtotal', 'discount', 'tax_amount', 'total']) {
  const raw = inv[f];
  if (raw === null || raw === undefined) v[f] = ['discount', 'tax_amount'].includes(f) ? 0 : null;
  else if (num(raw) === null) { issues.push(`${f} is not a number: ${JSON.stringify(raw)}`); v[f] = null; }
  else v[f] = num(raw);
}
const sum = amounts.reduce((x, y) => x + y, 0);
if (v.subtotal !== null && inv.line_items.length && amounts.length === inv.line_items.length && !close(sum, v.subtotal))
  issues.push(`line items add up to ${sum.toFixed(2)}, but the subtotal is ${v.subtotal.toFixed(2)}`);
if (![v.subtotal, v.discount, v.tax_amount, v.total].includes(null) && !close(v.subtotal - v.discount + v.tax_amount, v.total))
  issues.push(`subtotal - discount + tax = ${(v.subtotal - v.discount + v.tax_amount).toFixed(2)}, but the total is ${v.total.toFixed(2)}`);

// One flat row: the table stores the list fields as text
return { json: { file: s.file, status: issues.length ? 'needs_review' : 'ok', issues: issues.join('; '),
  ...inv, line_items: JSON.stringify(inv.line_items) } };"""

REPLY_BODY = ("={{ { file: $json.file, status: $json.status, issues: $json.issues ? $json.issues.split('; ') : [], "
              "vendor_name: $json.vendor_name, vendor_tax_id: $json.vendor_tax_id || null, invoice_number: $json.invoice_number, "
              "invoice_date: $json.invoice_date || null, due_date: $json.due_date || null, currency: $json.currency, "
              "subtotal: $json.subtotal, discount: $json.discount, tax_rate: $json.tax_rate, tax_amount: $json.tax_amount, "
              "total: $json.total, line_items: JSON.parse($json.line_items || '[]') } }}")
ALERT_BODY = ("={{ { text: `🧾 Invoice needs a look: ${$json.file}\\n${$json.vendor_name || 'unknown vendor'} · "
              "${$json.invoice_number || 'no number'} · ${$json.currency || ''} ${$json.total ?? ''}\\n${$json.issues}` } }}")


def node(name, ntype, version, pos, params, **extra):
    return {"parameters": params, "name": name, "type": ntype, "typeVersion": version, "position": pos,
            "id": name.lower().replace(" ", "-").replace("?", "").replace(":", "").replace("(", "").replace(")", ""), **extra}


def sv(k, v, t="string"):
    return {"id": k, "name": k, "value": v, "type": t}


def workflow():
    table = {"__rl": True, "mode": "name", "value": TABLE}
    review = [sv("file", "={{ $('Settings').item.json.file }}"), sv("status", "needs_review"),
              sv("issues", "extraction failed: the AI step did not return a result")] + \
             [sv(k, "") for k in ("vendor_name", "vendor_tax_id", "invoice_number", "invoice_date", "due_date", "currency")] + \
             [sv(k, None, "number") for k in ("subtotal", "discount", "tax_rate", "tax_amount", "total")] + [sv("line_items", "[]")]
    nodes = [
        node("Note: how it works", "n8n-nodes-base.stickyNote", 1, [-60, -380], {
            "content": "## AI invoice extraction\nEach PDF invoice is read, its fields and every line item are extracted by AI into a fixed schema, and **plain code checks the maths**: line items against the subtotal, subtotal − discount + tax against the total, dates and currency. Anything that doesn't add up is marked **needs_review** and alerts accounts. The AI copies what's printed and never corrects it.",
            "width": 560, "height": 240, "color": 4}),
        node("Note: connect your source", "n8n-nodes-base.stickyNote", 1, [540, -380], {
            "content": "## Connect your invoices\nReplace **New invoice** with a Gmail or Outlook trigger (attachments), a Google Drive or Dropbox *new file* trigger, or an n8n Form with a file field. Map the file to `data`.\n\nSend the rows to Google Sheets, Airtable, Xero or QuickBooks instead of (or as well as) the table.",
            "width": 520, "height": 240, "color": 5}),
        node("New invoice", "n8n-nodes-base.webhook", 2.1, [0, 0],
             {"httpMethod": "POST", "path": "invoice-in", "responseMode": "responseNode", "options": {}},
             webhookId="invoice-in"),
        node("Read PDF text", "n8n-nodes-base.extractFromFile", 1.1, [220, 0],
             {"operation": "pdf", "binaryPropertyName": "data", "options": {}}),
        node("Settings", "n8n-nodes-base.set", 3.4, [440, 0], {"assignments": {"assignments": [
            sv("alert_webhook_url", "http://127.0.0.1:8788/slack"),
            sv("file", "={{ $('New invoice').item.binary.data.fileName }}"),
            sv("text", "={{ $json.text }}"),
        ]}, "options": {}}),
        node("AI extract", "@n8n/n8n-nodes-langchain.informationExtractor", 1.2, [660, 0],
             {"text": PROMPT, "schemaType": "manual", "inputSchema": json.dumps(SCHEMA, indent=2), "options": {}},
             retryOnFail=True, maxTries=3, onError="continueErrorOutput"),
        node("AI model", "@n8n/n8n-nodes-langchain.lmChatOpenAi", 1.3, [660, 220],
             {"model": {"__rl": True, "mode": "id", "value": "gpt-5-mini"}, "responsesApiEnabled": False,
              "options": {"temperature": 0, "maxRetries": 1, "timeout": 180000}},
             credentials={"openAiApi": {"id": "", "name": "OpenAI account"}}),
        node("Check the numbers", "n8n-nodes-base.code", 2, [980, -100], {"mode": "runOnceForEachItem", "jsCode": CHECK_JS}),
        node("Needs review (AI failed)", "n8n-nodes-base.set", 3.4, [980, 140], {"assignments": {"assignments": review}, "options": {}}),
        node("Log invoice", "n8n-nodes-base.dataTable", 1.1, [1200, 0],
             {"dataTableId": table, "columns": {"mappingMode": "autoMapInputData", "value": {}, "matchingColumns": [], "schema": []},
              "options": {}}),
        node("Reply", "n8n-nodes-base.respondToWebhook", 1.4, [1420, 0],
             {"respondWith": "json", "responseBody": REPLY_BODY, "options": {}}),
        node("Needs review?", "n8n-nodes-base.if", 2.2, [1640, 0], {
            "conditions": {"options": {"caseSensitive": True, "leftValue": "", "typeValidation": "strict", "version": 2},
                           "conditions": [{"id": "review", "leftValue": "={{ $json.status }}", "rightValue": "needs_review",
                                           "operator": {"type": "string", "operation": "equals"}}],
                           "combinator": "and"}, "options": {}}),
        node("Alert accounts", "n8n-nodes-base.httpRequest", 4.2, [1860, -80],
             {"method": "POST", "url": "={{ $('Settings').item.json.alert_webhook_url }}", "sendBody": True,
              "specifyBody": "json", "jsonBody": ALERT_BODY, "options": {}},
             retryOnFail=True, maxTries=3, onError="continueRegularOutput"),
    ]
    main = lambda *targets: {"main": [[{"node": t, "type": "main", "index": 0} for t in b] for b in targets]}
    connections = {
        "New invoice": main(["Read PDF text"]),
        "Read PDF text": main(["Settings"]),
        "Settings": main(["AI extract"]),
        "AI model": {"ai_languageModel": [[{"node": "AI extract", "type": "ai_languageModel", "index": 0}]]},
        "AI extract": main(["Check the numbers"], ["Needs review (AI failed)"]),
        "Check the numbers": main(["Log invoice"]),
        "Needs review (AI failed)": main(["Log invoice"]),
        "Log invoice": main(["Reply"]),
        "Reply": main(["Needs review?"]),
        "Needs review?": main(["Alert accounts"], []),
    }
    return {"name": "AI invoice extraction", "nodes": nodes, "connections": connections,
            "settings": {"executionOrder": "v1", "timezone": "Europe/London"}}


def main():
    out = ROOT / "workflow" / "invoice-extractor.json"
    if "--from-file" in sys.argv:
        wf = json.loads(out.read_text())
    else:
        wf = workflow()
        out.parent.mkdir(exist_ok=True)
        out.write_text(json.dumps(wf, indent=2, ensure_ascii=False) + "\n")
        print("wrote", out)
    if "--deploy" in sys.argv:
        sys.path.insert(0, str(ROOT.parent.parent / "bin"))
        import n8n_local as n8n
        n8n.login()
        cred = n8n.ensure_openai_credential()
        n8n.reset_data_table(TABLE, COLUMNS)
        wid = n8n.deploy(wf, {"openAiApi": cred})
        if "--from-file" not in sys.argv:
            out.write_text(json.dumps(n8n.export(wid), indent=2, ensure_ascii=False) + "\n")
        print("deployed", wid)


if __name__ == "__main__":
    main()
