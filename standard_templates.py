"""Built-in export layouts for opportunities without approved custom mappings."""
import io

from docx import Document
from openpyxl import Workbook
from openpyxl.styles import Font, PatternFill
from openpyxl.utils import get_column_letter

from engine import BOOK_FIELDS, PUBLIC_HEADERS


def standard_workbook(result):
    workbook = Workbook()
    workbook.remove(workbook.active)
    mappings = []
    for index, total in enumerate(result['totals'], 1):
        currency, option = total['currency'], total['option']
        count = sum(r['currency'] == currency and r['option'] == option for r in result['rows'])
        start, last = 4, 3 + count
        for internal in (True, False):
            kind = 'P&L' if internal else 'BOQ'
            name = f'{kind} {index} {currency}'
            sheet = workbook.create_sheet(name)
            sheet['A1'] = f'{kind} · {option} · {currency}'
            sheet['A1'].font = Font(bold=True, size=14)
            fields = (BOOK_FIELDS + ['line_cost', 'line_sell'] if internal else
                      ['option','category','description','quantity','unit','billing','periods','currency','sell','line_sell'])
            labels = [field.replace('_',' ').title() for field in fields] if internal else PUBLIC_HEADERS
            columns = {field:get_column_letter(i) for i,field in enumerate(fields,1)}
            for i, label in enumerate(labels, 1):
                cell = sheet.cell(3,i,label)
                cell.fill = PatternFill('solid',fgColor='173B47')
                cell.font = Font(color='FFFFFF',bold=True)
                sheet.column_dimensions[cell.column_letter].width = 36 if fields[i-1]=='description' else 16
            for row in range(start,last+1):
                for field in ('cost','sell','line_cost','line_sell'):
                    if field in columns:
                        sheet[f'{columns[field]}{row}'].number_format = '#,##0.00'
                for field,unit in [('line_cost','cost'),('line_sell','sell')]:
                    if field in columns:
                        sheet[f'{columns[field]}{row}'] = f"=ROUND({columns['quantity']}{row}*{columns[unit]}{row}*{columns['periods']}{row},2)"
            checks = []
            for field, output in ([('line_cost','cost'),('line_sell','sell')] if internal else [('line_sell','boq')]):
                col = columns[field]
                total_cell = f'{col}{last+2}'
                sheet[total_cell] = f'=SUM({col}{start}:{col}{last})'
                checks.append(dict(cell=total_cell,field=output,currency=currency,option=option))
            sheet[f'A{last+2}'] = 'Total'
            if internal:
                sell, cost = columns['line_sell'],columns['line_cost']
                cell = f'{sell}{last+3}'
                sheet[f'A{last+3}'] = 'Gross profit'
                sheet[cell] = f'={sell}{last+2}-{cost}{last+2}'
                checks.append(dict(cell=cell,field='profit',currency=currency,option=option))
            sheet.freeze_panes = 'A4'
            mappings.append(dict(sheet=name,start=start,end=last,columns=columns,option=option,currency=currency,reconcile=checks))
    stream = io.BytesIO()
    workbook.save(stream)
    return stream.getvalue(), mappings


def standard_document():
    doc = Document()
    doc.add_heading('Financial Proposal',0)
    doc.add_heading('Opportunity',1)
    doc.add_paragraph('Customer')
    doc.add_heading('Bill of Quantities',2)
    table = doc.add_table(rows=2, cols=len(PUBLIC_HEADERS))
    table.style = 'Light Shading Accent 1'
    for cell, heading in zip(table.rows[0].cells, PUBLIC_HEADERS):
        cell.text = heading
    doc.add_heading('Commercial Terms',2)
    doc.add_paragraph('Terms')
    doc.add_heading('Account Manager',2)
    doc.add_paragraph('Contact')
    stream = io.BytesIO()
    doc.save(stream)
    return stream.getvalue(), dict(table=0,prototype=1,columns={label:i for i,label in enumerate(PUBLIC_HEADERS)},
                                  title=1,customer=2,terms=5,contact=[7])
