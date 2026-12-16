"""
report_engine.py ver 1.0
For CogniFinance ver 0.9.73
Centralized PDF generation engine using ReportLab.
"""
import os
import html
from datetime import datetime
from decimal import Decimal
from reportlab.lib.pagesizes import letter
from reportlab.lib import colors
from reportlab.lib.styles import getSampleStyleSheet, ParagraphStyle
from reportlab.lib.units import inch
from reportlab.platypus import SimpleDocTemplate, Table, TableStyle, Paragraph, Spacer, HRFlowable
from reportlab.lib.enums import TA_RIGHT, TA_CENTER, TA_LEFT
from ledger import GeneralLedger
from reconciliation_errors import account_amount


def _money(value: Decimal) -> str:
    """Accounting-style currency: negatives in parentheses."""
    if value < 0:
        return f"(${abs(value):,.2f})"
    return f"${value:,.2f}"


def reconciliation_pdf_totals(ledger: GeneralLedger, account_name: str,
                              start_date: str, end_date: str):
    """(signed uncleared amount, cleared ledger balance) for the PDF summary.

    Both figures are in the ACCOUNT'S OWN currency (what the statement shows),
    so they add up: cleared + uncleared == the account's running balance.
    """
    txs = ledger.get_transactions_for_account(account_name, start_date, end_date)
    uncleared = [tx for tx in txs if not tx.reconciled]
    uncleared_amount = sum(
        (account_amount(ledger, tx, account_name) for tx in uncleared), Decimal("0.00"))
    cleared_balance = ledger.cleared_balance_as_of(account_name, end_date)
    return uncleared_amount, cleared_balance

class ReportEngine:
    """Generates formal PDF deliverables for CogniFinance."""

    @staticmethod
    def generate_reconciliation_pdf(ledger: GeneralLedger, account_name: str,
                                    start_date: str, end_date: str,
                                    statement_balance: Decimal, output_path: str):
        """
        Generates a professional Bank Reconciliation Report.
        """
        doc = SimpleDocTemplate(output_path, pagesize=letter,
                                rightMargin=0.75*inch, leftMargin=0.75*inch,
                                topMargin=0.75*inch, bottomMargin=0.75*inch)

        styles = getSampleStyleSheet()

        # Custom Styles for Accounting Reports
        styles.add(ParagraphStyle(name='ReportTitle', parent=styles['Heading1'], fontSize=16, spaceAfter=12, alignment=TA_CENTER, textColor=colors.HexColor('#111827')))
        styles.add(ParagraphStyle(name='SectionHeader', parent=styles['Heading2'], fontSize=12, spaceBefore=12, spaceAfter=6, textColor=colors.HexColor('#059669'))) # Emerald
        styles.add(ParagraphStyle(name='RightAlign', parent=styles['Normal'], alignment=TA_RIGHT))
        styles.add(ParagraphStyle(name='BoldRight', parent=styles['Normal'], alignment=TA_RIGHT, fontName='Helvetica-Bold'))
        styles.add(ParagraphStyle(name='TotalRow', parent=styles['Normal'], fontName='Helvetica-Bold', fontSize=11, textColor=colors.HexColor('#111827')))

        elements = []

        # --- 1. HEADER ---
        elements.append(Paragraph("Bank Reconciliation Report", styles['ReportTitle']))
        elements.append(Paragraph(f"<b>Account:</b> {html.escape(str(account_name))}", styles['Normal']))
        elements.append(Paragraph(f"<b>Statement Period:</b> {start_date} to {end_date}", styles['Normal']))
        elements.append(Paragraph(f"<b>Prepared On:</b> {datetime.now().strftime('%Y-%m-%d %H:%M')}", styles['Normal']))
        elements.append(Spacer(1, 0.2*inch))
        elements.append(HRFlowable(width="100%", thickness=2, color=colors.HexColor('#E5E7EB')))
        elements.append(Spacer(1, 0.2*inch))

        # --- 2. DATA GATHERING ---
        txs = ledger.get_transactions_for_account(account_name, start_date, end_date)

        cleared_txs = [tx for tx in txs if tx.reconciled]
        uncleared_txs = [tx for tx in txs if not tx.reconciled]

        uncleared_amount = sum(
            (account_amount(ledger, tx, account_name) for tx in uncleared_txs),
            Decimal("0.00"))
        cleared_balance = ledger.cleared_balance_as_of(account_name, end_date)

        # --- 3. SUMMARY SECTION ---
        elements.append(Paragraph("Reconciliation Summary", styles['SectionHeader']))

        summary_data = [
            ["Statement Ending Balance:", "", _money(statement_balance)],
            ["", "", ""],
            ["Uncleared Transactions (signed):", f"({len(uncleared_txs)})", _money(uncleared_amount)],
            ["", "", ""],
            ["Cleared Ledger Balance:", "", _money(cleared_balance)]
        ]

        summary_table = Table(summary_data, colWidths=[3*inch, 1*inch, 1.5*inch])
        summary_table.setStyle(TableStyle([
            ('ALIGN', (2, 0), (2, -1), 'RIGHT'),
            ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
            ('FONTNAME', (0, -1), (-1, -1), 'Helvetica-Bold'), # Bold the final line
            ('LINEABOVE', (0, -1), (-1, -1), 1, colors.black), # Line above total
            ('LINEBELOW', (0, -1), (-1, -1), 2, colors.black), # Double line under total
            ('VALIGN', (0, 0), (-1, -1), 'MIDDLE'),
            ('BOTTOMPADDING', (0, 0), (-1, -1), 6),
            ('TOPPADDING', (0, 0), (-1, -1), 6),
        ]))
        elements.append(summary_table)
        elements.append(Spacer(1, 0.3*inch))

        # --- 4. STATISTICS ---
        stats_data = [
            ["Total Transactions in Period:", str(len(txs))],
            ["Cleared Transactions:", str(len(cleared_txs))],
            ["Uncleared (Outstanding) Transactions:", str(len(uncleared_txs))]
        ]
        stats_table = Table(stats_data, colWidths=[4*inch, 1.5*inch])
        stats_table.setStyle(TableStyle([
            ('ALIGN', (1, 0), (1, -1), 'RIGHT'),
            ('FONTNAME', (0, 0), (-1, -1), 'Helvetica'),
            ('GRID', (0, 0), (-1, -1), 0.5, colors.HexColor('#E5E7EB')),
            ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#F9FAFB')),
        ]))
        elements.append(stats_table)
        elements.append(Spacer(1, 0.3*inch))

        # --- 5. UNCLEARED TRANSACTIONS (The "Outstanding" List) ---
        if uncleared_txs:
            elements.append(Paragraph("Uncleared Transactions (Outstanding)", styles['SectionHeader']))

            uncleared_data = [["Date", "Description", "Amount"]]
            for tx in uncleared_txs:
                amt = account_amount(ledger, tx, account_name)
                uncleared_data.append([
                    tx.date,
                    Paragraph(html.escape(str(tx.description)), styles['Normal']),
                    Paragraph(_money(amt), styles['RightAlign'])
                ])

            uncleared_table = Table(uncleared_data, colWidths=[1*inch, 3.5*inch, 1*inch])
            uncleared_table.setStyle(TableStyle([
                ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#E5E7EB')),
                ('TEXTCOLOR', (0, 0), (-1, 0), colors.HexColor('#111827')),
                ('ALIGN', (2, 0), (2, -1), 'RIGHT'),
                ('FONTNAME', (0, 0), (-1, 0), 'Helvetica-Bold'),
                ('FONTSIZE', (0, 0), (-1, 0), 10),
                ('BOTTOMPADDING', (0, 0), (-1, 0), 8),
                ('GRID', (0, 1), (-1, -1), 0.5, colors.HexColor('#E5E7EB')),
                ('ROWBACKGROUNDS', (0, 1), (-1, -1), [colors.white, colors.HexColor('#F9FAFB')]),
            ]))
            elements.append(uncleared_table)

        # Build PDF
        doc.build(elements)
        return True
