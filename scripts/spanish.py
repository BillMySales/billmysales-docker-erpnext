"""Spanish texts for a site whose language is Spanish (run by setup.sh).

    spanish.py <site>         # every run: texts of printed documents and emails
    spanish.py <site> --new   # also, once, the records of a new site

Every run:
- Adds the translations ERPNext lacks (config/erpnext/texts.es.json) as
  Translation records, and corrects its wrong ones (`corrections`). One
  added by a user stays.
- Makes the fixed English texts of ERPNext's print formats and letter heads
  translatable (`Billed To` -> `{{ _("Billed To") }}`). An upgrade can
  bring the originals back; the users' own formats aren't touched.

New site: the unit of measure of new items (printed on invoices), the week
from Monday, no advertising in the emails, and in Chile "IVA" instead of "VAT".
"""

import json
import os
import re
import sys

import frappe
from frappe.translate import clear_cache as clear_translations
from frappe.translate import get_translations_from_apps

TEXTS = "/usr/local/share/stack/config/texts.es.json"
# Fixed texts of the print formats, with the English source of their translation.
PHRASES = [
    "A/C Payee", "Address", "Amount", "Authorised Signatory", "Bill From", "Bill To", "Billed To",
    "Company", "Contact", "Customer Address", "Customer Contact", "Customer Mobile No",
    "Customer Name", "Date", "Delivery Note", "Description", "Grand Total", "In Words",
    "Item Code", "Item Name", "Mobile No", "Party Name", "Prepared By", "Purchase Order", "Qty",
    "Quotation", "Rate", "Received Payment as Above", "Request for Quotation", "Sales Order",
    "Supplier", "Supplier Name", "Total",
]
PHRASE = re.compile(r"(>\s*)(" + "|".join(sorted(map(re.escape, PHRASES), key=len, reverse=True)) + r")(:?\s*(?:<|{{))")
TITLE = re.compile(r'{{ ("[A-Z][A-Za-z ]+") if doc\.is_return else ("[A-Z][A-Za-z ]+") }}')
# A United States tax form, in English by law.
SKIP = ["IRS 1099 Form"]


def translatable(html):
    html = PHRASE.sub(r'\1{{ _("\2") }}\3', html)
    return TITLE.sub(r"{{ _(\1) if doc.is_return else _(\2) }}", html)


def walk(node):
    """Applies translatable() to every `html` of a format made with the builder."""
    if isinstance(node, dict):
        return {k: translatable(v) if k == "html" and isinstance(v, str) else walk(v) for k, v in node.items()}
    if isinstance(node, list):
        return [walk(item) for item in node]
    return node


def add_translations():
    with open(TEXTS, encoding="utf-8") as source:
        texts = json.load(source)
    shipped = get_translations_from_apps("es")
    own = frappe.get_all("Translation", filters={"language": ["like", "es%"]}, pluck="source_text")
    missing = {text: value for text, value in texts["missing"].items() if not shipped.get(text) and text not in own}
    for text, correction in texts["corrections"].items():
        if shipped.get(text) == correction["replaces"] and text not in own:
            missing[text] = correction["text"]
    for text, value in missing.items():
        frappe.get_doc(
            {"doctype": "Translation", "language": "es", "source_text": text, "translated_text": value}
        ).insert(ignore_permissions=True)
    return len(missing)


def fix_formats():
    changed = 0
    for row in frappe.get_all(
        "Print Format", filters={"standard": "Yes", "name": ["not in", SKIP]}, fields=["name", "html", "format_data"]
    ):
        values = {}
        if row.html and translatable(row.html) != row.html:
            values["html"] = translatable(row.html)
        if row.format_data:
            data = json.loads(row.format_data)
            if walk(data) != data:
                values["format_data"] = json.dumps(walk(data))
        if values:
            frappe.db.set_value("Print Format", row.name, values, update_modified=False)
            frappe.clear_document_cache("Print Format", row.name)
            changed += 1
    for row in frappe.get_all("Letter Head", fields=["name", "content"]):
        content = (row.content or "").replace("{{ doc.doctype }}", "{{ _(doc.doctype) }}")
        if content != (row.content or ""):
            frappe.db.set_value("Letter Head", row.name, "content", content, update_modified=False)
            frappe.clear_document_cache("Letter Head", row.name)
            changed += 1
    return changed


def new_site():
    if not frappe.db.exists("UOM", "Unidad"):
        frappe.get_doc({"doctype": "UOM", "uom_name": "Unidad", "must_be_whole_number": 1}).insert()
    stock = frappe.get_doc("Stock Settings")
    stock.stock_uom = "Unidad"
    stock.save()

    system = frappe.get_doc("System Settings")
    system.first_day_of_the_week = "Monday"
    system.disable_standard_email_footer = 1
    system.save()

    if system.country != "Chile":
        return
    for account in frappe.get_all("Account", filters={"account_name": "VAT"}, fields=["name", "company"]):
        abbr = frappe.get_cached_value("Company", account.company, "abbr")
        frappe.db.set_value("Account", account.name, "account_name", "IVA")
        frappe.rename_doc("Account", account.name, f"IVA - {abbr}", force=True)
    for doctype in ("Sales Taxes and Charges", "Purchase Taxes and Charges"):
        for row in frappe.get_all(
            doctype, filters={"description": ["like", "VAT @%"], "docstatus": 0}, fields=["name", "rate"]
        ):
            frappe.db.set_value(doctype, row.name, "description", f"IVA {row.rate:g}%")
    frappe.clear_cache()


def main():
    os.chdir("/home/frappe/frappe-bench/sites")
    frappe.init(sys.argv[1])
    frappe.connect()
    try:
        if (frappe.db.get_single_value("System Settings", "language") or "").split("-")[0] != "es":
            return
        frappe.local.lang = "es"
        if "--new" in sys.argv[2:]:
            new_site()
            print("    unit of measure, week and taxes in Spanish")
        texts, formats = add_translations(), fix_formats()
        if texts or formats:
            print(f"    {texts} translations added, {formats} print formats and letter heads corrected")
        frappe.db.commit()
        if texts:
            # Saving one only clears `es`, not its variants (es-CL).
            clear_translations()
    finally:
        frappe.destroy()


if __name__ == "__main__":
    main()
