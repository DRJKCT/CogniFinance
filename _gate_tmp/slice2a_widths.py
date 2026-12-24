from reportlab.pdfbase.pdfmetrics import stringWidth

TEXTS = [
    "CIBC Credit Card Statement", "Trans date", "Post date", "Description", "Category", "Amount",
    "Nov 05", "Nov 06", "COFFEE", "Dining", "Groceries", "Transit", "AMAZON", "ORDER 5678",
    "45.00", "20.00", "30.00", "70.00",
    "Tangerine Bank Statement", "Transaction Date", "Transaction Description", "Amount($)", "Balance($)",
    "05 Nov 2025", "10 Nov 2025", "25 Nov 2025", "COFFEE SHOP", "BILL PAYMENT", "PAYROLL DEPOSIT",
    "AMAZON MARKETPLACE", "Opening Balance", "Closing Balance", "1,000.00", "980.00", "935.00", "965.00",
    "Tangerine Credit Card Statement", "Posted Date", "05-Nov-2025", "06-Nov-2025", "GROCERY STORE",
    "TRANSIT PASS", "Total purchases", "$120.00", "$20.00", "$70.00", "$30.00",
    "Bank Statement", "Date", "2025-11-05", "2025-11-08", "2025-11-12", "2025-11-20",
    "2025-01-01", "ITEM 001", "ITEM 350", "1.00", "2.00", "1,175.00", "875.00", "950.00", "910.00",
    "895.00", "925.00", "915.00", "890.00", "2025-11-07", "2025-11-14", "2025-11-18", "2025-11-22",
    "2025-11-26", "2025-11-28", "05.11.2025", "20,00", "980,00", "1.000,00", "950,00", "CR", "DR",
    "20.00 DR", "45.00 CR", "15.00 DR", "Credit Card Statement", "120.00", "121.00",
    "CIBC VISA PAYMENT", "Statement", "Card number 1234", "Page 1 of 1",
    "Tangerine Bank - Page 1 of 1", "Page 1 of 3", "Page 1 of 10", "2025-12-16",
]
for text in TEXTS:
    print(f"{text!r}: {stringWidth(text, 'Helvetica', 9):.1f}")
