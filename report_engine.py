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
from currency import format_money as _format_money
from reconciliation_errors import account_amount
from reconciliation_rules import reconciliation_tolerance, statement_balance_in_ledger_sign


def _money(value: Decimal, code: str = None) -> str:
    """Accounting-style currency in ``code``'s symbol and decimals.

    Negatives stay in parentheses. ``code`` is the account's own currency (the
    one the statement is in); no code keeps the historical dollar look.
    """
    if value < 0:
        return f"({_format_money(abs(value), code)})"
    return _format_money(value, code)


def reconciliation_pdf_totals(ledger: GeneralLedger, account_name: str,
                              start_date: str, end_date: str):
    """(signed uncleared amount, cleared ledger balance) for the PDF summary.

    Both figures are CUMULATIVE through ``end_date`` and in the ACCOUNT'S OWN
    currency (what the statement shows), so they add up:
    cleared + uncleared == the account's running balance as of end_date.
    A statement ending balance is cumulative too, so this is the only scoping
    under which a variance line proves anything.

    ``start_date`` is the report window's start (it labels the statement
    period); the totals themselves do not start there.
    """
    del start_date  # the totals are cumulative; the window only labels the report
    cleared_balance = ledger.cleared_balance_as_of(account_name, end_date)
    running_balance = ledger.running_balance_as_of(account_name, end_date, native=True)
    uncleared_amount = running_balance - cleared_balance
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
        # A statement's ending balance is cumulative, so the figures it is
        # proven against must be cumulative through end_date too. The period
        # window only bounds the transaction statistics below.
        acc = ledger.accounts.get(account_name)
        code = (acc.currency if acc is not None else ledger.base_currency)
        txs = ledger.get_transactions_for_account(account_name, start_date, end_date)
        cleared_txs = [tx for tx in txs if tx.reconciled]
        uncleared_txs = [
            tx for tx in ledger.get_transactions_for_account(account_name, None, end_date)
            if not tx.reconciled
        ]

        uncleared_amount, cleared_balance = reconciliation_pdf_totals(
            ledger, account_name, start_date, end_date)

        # Prove the statement in one sign convention: the entered figure is
        # bank sign on a liability (negative when owed) and has to be flipped
        # to the ledger's credit-normal sign before subtracting the ledger side.
        statement_in_ledger_sign = statement_balance_in_ledger_sign(acc, statement_balance)
        ledger_side = cleared_balance + uncleared_amount
        variance = statement_in_ledger_sign - ledger_side
        balanced = abs(variance) <= reconciliation_tolerance(acc, ledger.base_currency)

        # --- 3. SUMMARY SECTION ---
        elements.append(Paragraph("Reconciliation Summary", styles['SectionHeader']))

        summary_data = [
            ["Statement ending balance (entered):", "", _money(statement_balance, code)],
            ["Statement (ledger sign):", "", _money(statement_in_ledger_sign, code)],
            ["", "", ""],
            ["Cleared balance (cumulative):", "", _money(cleared_balance, code)],
            ["Uncleared (cumulative):", f"({len(uncleared_txs)})", _money(uncleared_amount, code)],
            ["Cleared + uncleared:", "", _money(ledger_side, code)],
            ["", "", ""],
            ["Variance:", "Matched" if balanced else "Out of balance", _money(variance, code)],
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
        elements.append(Paragraph(
            "Variance = Statement (ledger sign) - (Cleared + Uncleared).",
            styles['Normal']))
        elements.append(Spacer(1, 0.3*inch))

        # --- 4. STATISTICS ---
        stats_data = [
            ["Total Transactions in Period:", str(len(txs))],
            ["Cleared Transactions in Period:", str(len(cleared_txs))],
            [f"Uncleared (outstanding through {end_date}):", str(len(uncleared_txs))]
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
            elements.append(Paragraph(
                f"Uncleared Transactions (Outstanding through {end_date})",
                styles['SectionHeader']))

            uncleared_data = [["Date", "Description", "Amount"]]
            for tx in uncleared_txs:
                amt = account_amount(ledger, tx, account_name)
                uncleared_data.append([
                    tx.date,
                    Paragraph(html.escape(str(tx.description)), styles['Normal']),
                    Paragraph(_money(amt, code), styles['RightAlign'])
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
