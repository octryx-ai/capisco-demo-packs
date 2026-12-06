"""Invoice lines in the columns of Online Retail II, normalised into order_lines rows (shared by both sources).

Online Retail II columns: Invoice, StockCode, Description, Quantity, InvoiceDate, Price, Customer ID, Country.
An invoice starting with C is a cancellation, one starting with A an accounting adjustment.
"""
from __future__ import annotations

import csv
import re
from datetime import datetime
from pathlib import Path

SOURCE_COLUMNS = ("Invoice", "StockCode", "Description", "Quantity", "InvoiceDate", "Price", "Customer ID", "Country")
LINE_COLUMNS = ("line_id", "invoice_no", "line_no", "invoice_kind", "stock_code", "description", "quantity",
                "unit_price", "invoiced_at", "customer_id", "country", "line_kind", "source")
# Stock codes that are not goods (rule line-kind/v1); every other code is a product.
SERVICE_CODES = {
    "POST": "postage", "DOT": "postage", "C2": "postage",
    "D": "discount", "M": "manual", "m": "manual",
    "BANK CHARGES": "fee", "AMAZONFEE": "fee", "CRUK": "fee", "PADS": "fee", "S": "fee",
    "ADJUST": "adjustment", "ADJUST2": "adjustment", "B": "adjustment",
}
SERVICE_PREFIXES = (("gift_", "voucher"), ("TEST", "test"))
LINE_KINDS = ("product", "postage", "discount", "manual", "fee", "adjustment", "voucher", "test", "write_off")
TIME_FORMAT = "%Y-%m-%d %H:%M:%S"


def invoice_kind(invoice: str) -> str:
    if invoice.startswith("C"):
        return "cancellation"
    if invoice.startswith("A"):
        return "adjustment"
    return "sale"


def line_kind(stock_code: str, invoice: str, quantity: int) -> str:
    """What a line is: goods, a service line, or a stock write-off (negative quantity outside a cancellation)."""
    if stock_code in SERVICE_CODES:
        return SERVICE_CODES[stock_code]
    for prefix, kind in SERVICE_PREFIXES:
        if stock_code.startswith(prefix):
            return kind
    if quantity < 0 and invoice_kind(invoice) == "sale":
        return "write_off"
    return "product"


def customer_text(value) -> str:
    """Customer ID as digits ('13085'); the spreadsheet stores it as a number, missing for guest orders."""
    if value in (None, ""):
        return ""
    return str(int(float(value)))


def time_text(value) -> str:
    if isinstance(value, datetime):
        return value.strftime(TIME_FORMAT)
    return datetime.fromisoformat(str(value)).strftime(TIME_FORMAT)


def number_text(value) -> str:
    """Prices as written in the source, without float noise ('2.55', '0.001')."""
    text = repr(float(value)) if not isinstance(value, str) else value
    return re.sub(r"\.0$", "", text)


class LineNumbers:
    """Numbers the lines of each invoice 1, 2, ... in source order, so line ids are stable."""

    def __init__(self):
        self.seen: dict = {}

    def next(self, invoice: str) -> int:
        self.seen[invoice] = self.seen.get(invoice, 0) + 1
        return self.seen[invoice]


def normalise(raw: tuple, numbers: LineNumbers, source: str) -> tuple:
    """One source row (SOURCE_COLUMNS order) -> one order_lines row (LINE_COLUMNS order)."""
    invoice, code, description, quantity, invoiced_at, price, customer, country = raw
    invoice, code = str(invoice).strip(), str(code).strip()
    quantity = int(float(quantity))
    line_no = numbers.next(invoice)
    return (f"{invoice}-{line_no}", invoice, line_no, invoice_kind(invoice), code,
            " ".join(str(description or "").split()), quantity, number_text(price), time_text(invoiced_at),
            customer_text(customer), str(country).strip(), line_kind(code, invoice, quantity), source)


def write_csv(path: Path, columns: tuple, rows) -> int:
    path.parent.mkdir(parents=True, exist_ok=True)
    count = 0
    with path.open("w", newline="", encoding="utf-8") as handle:
        writer = csv.writer(handle, lineterminator="\n")
        writer.writerow(columns)
        for row in rows:
            writer.writerow(row)
            count += 1
    return count


def read_lines(path: Path) -> list:
    """order_lines.csv as tuples with typed quantity, price and time (for the synthetic parts of the pack)."""
    with path.open(newline="", encoding="utf-8") as handle:
        reader = csv.reader(handle)
        header = tuple(next(reader))
        if header != LINE_COLUMNS:
            raise ValueError(f"{path}: unexpected header {header}")
        return [Line(row) for row in reader]


class Line:
    """Typed view of one order_lines row."""

    __slots__ = ("line_id", "invoice_no", "invoice_kind", "stock_code", "description", "quantity", "unit_price",
                 "invoiced_at", "customer_id", "country", "line_kind")

    def __init__(self, row):
        (self.line_id, self.invoice_no, _, self.invoice_kind, self.stock_code, self.description, quantity, price,
         invoiced_at, self.customer_id, self.country, self.line_kind, _) = row
        self.quantity, self.unit_price = int(quantity), float(price)
        self.invoiced_at = datetime.strptime(invoiced_at, TIME_FORMAT)

    @property
    def amount(self) -> float:
        return self.quantity * self.unit_price

    @property
    def is_sale(self) -> bool:
        """A sold product line: a sale invoice, goods, positive quantity and price."""
        return (self.invoice_kind == "sale" and self.line_kind == "product" and self.quantity > 0
                and self.unit_price > 0)
