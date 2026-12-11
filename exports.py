import ast
import io
import re
import zipfile
from copy import deepcopy
from decimal import Decimal, ROUND_HALF_UP
from xml.etree import ElementTree as ET

from docx import Document
from lxml import etree
from openpyxl import load_workbook
from openpyxl.utils import get_column_letter, column_index_from_string

from engine import BOOK_FIELDS, CONTACT, PUBLIC_HEADERS, public_row

NS = '{http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
REL = '{http://schemas.openxmlformats.org/officeDocument/2006/relationships}'
XML_SPACE = '{http://www.w3.org/XML/1998/namespace}space'
NUMBERS = {'quantity', 'cost', 'sell', 'periods', 'line_cost', 'line_sell'}


def inspect_workbook(data):
    book = load_workbook(io.BytesIO(data), keep_links=False)
    sheets = []
    for sheet in book:
        preview = []
        for cells in sheet.iter_rows(max_row=min(sheet.max_row, 70), max_col=min(sheet.max_column, 35)):
            values = {c.coordinate: str(c.value)[:180] for c in cells if c.value is not None}
            if values:
                preview.append(values)
        headers = {'customer description': 'description', 'qty': 'quantity', 'unit cost': 'cost',
                   'unit sell': 'sell', 'extended cost': 'line_cost', 'extended sell': 'line_sell',
                   'total cost': 'line_cost', 'total sell': 'line_sell'}
        proposal = None
        for row, cells in enumerate(sheet.iter_rows(max_row=min(sheet.max_row, 40), max_col=min(sheet.max_column, 35)), 1):
            columns = {}
            for cell in cells:
                key = str(cell.value or '').strip().lower()
                field = headers.get(key, key)
                if field in BOOK_FIELDS + ['line_cost', 'line_sell']:
                    columns[field] = cell.column_letter
            if {'description', 'quantity', 'sell'} <= columns.keys():
                following_row = max(row + 1, sheet.max_row)
                for scan in range(row + 1, sheet.max_row + 1):
                    if any(str(sheet.cell(scan, col).value or '').strip().lower() in
                           {'total', 'grand total', 'subtotal', 'gross profit'} for col in range(1, min(sheet.max_column, 35) + 1)):
                        following_row = scan - 1
                        break
                if following_row >= row + 1:
                    proposal = dict(sheet=sheet.title, start=row+1, end=following_row, columns=columns)
                break
        sheets.append(dict(name=sheet.title, protected=bool(sheet.protection.sheet), rows=preview, proposal=proposal))
    return dict(sheets=sheets, names=list(book.defined_names))


def inspect_doc(data):
    doc = Document(io.BytesIO(data))
    return dict(paragraphs=[dict(index=i, text=p.text[:300]) for i,p in enumerate(doc.paragraphs) if p.text.strip()][:100],
                tables=[dict(index=i, columns=len(t.columns), rows=[[c.text[:180] for c in row.cells] for row in t.rows[:10]])
                        for i,t in enumerate(doc.tables)])


def sheet_paths(package):
    wb = ET.fromstring(package.read('xl/workbook.xml'))
    reb = ET.fromstring(package.read('xl/_rels/workbook.xml.rels'))
    paths = {r.attrib['Id']: target.lstrip('/') if target.startswith('/') else 'xl/' + target
             for r in reb for target in [r.attrib['Target']]}
    return {s.attrib['name']: paths[s.attrib[REL+'id']] for s in wb.find(NS+'sheets')}


def reconcile_totals(book, mappings, changes, totals):
    checked = set()
    active = set()
    computed = {}

    def evaluate(sheet, address):
        key = (sheet, address)
        if key in computed:
            return computed[key]
        if key in active or len(active) >= 100:
            raise ValueError(f'{sheet}!{address}: circular or deeply nested reconciliation formula.')
        changed = changes.get(sheet, {}).get(address)
        value = changed[1] if changed else book[sheet][address].value
        if value is None:
            return Decimal(0)
        if isinstance(value, (int, float, Decimal)):
            return Decimal(str(value))
        if changed or not isinstance(value, str) or not value.startswith('='):
            raise ValueError(f'{sheet}!{address}: expected a number or supported formula.')
        active.add(key)
        text = value[1:].replace('$','').upper()
        text = re.sub(r'SUM\(([A-Z]+[0-9]+):([A-Z]+[0-9]+)\)',r'SUM_RANGE("\1","\2")',text)
        tree = ast.parse(text,mode='eval')

        def evaluate_node(node):
            if isinstance(node, ast.Constant) and isinstance(node.value,(int,float)):
                return Decimal(str(node.value))
            if isinstance(node, ast.Name) and re.fullmatch(r'[A-Z]{1,3}[0-9]+',node.id):
                return evaluate(sheet,node.id)
            if isinstance(node, ast.BinOp):
                left,right = evaluate_node(node.left),evaluate_node(node.right)
                if isinstance(node.op,ast.Add):
                    return left+right
                if isinstance(node.op,ast.Sub):
                    return left-right
                if isinstance(node.op,ast.Mult):
                    return left*right
            if isinstance(node,ast.Call) and isinstance(node.func,ast.Name):
                if node.func.id=='ROUND' and len(node.args)==2 and evaluate_node(node.args[1])==2:
                    return evaluate_node(node.args[0]).quantize(Decimal('.01'),ROUND_HALF_UP)
                if node.func.id=='SUM_RANGE' and len(node.args)==2 and all(
                        isinstance(arg,ast.Constant) and isinstance(arg.value,str)
                        and re.fullmatch(r'[A-Z]{1,3}[0-9]+',arg.value) for arg in node.args):
                    begin,end = (arg.value for arg in node.args)
                    from openpyxl.utils.cell import range_boundaries
                    c1,r1,c2,r2 = range_boundaries(f'{begin}:{end}')
                    if (c2-c1+1)*(r2-r1+1)>10000:
                        raise ValueError('Reconciliation formula range exceeds 10,000 cells.')
                    return sum((evaluate(sheet,f'{get_column_letter(c)}{r}') for c in range(c1,c2+1)
                                for r in range(r1,r2+1)),Decimal(0))
            raise ValueError(f'{sheet}!{address}: formula needs manual mapping to a supported reconciliation cell.')

        try:
            result = evaluate_node(tree.body)
        finally:
            active.remove(key)
        computed[key] = result
        return result

    for rule in mappings:
        for check in rule.get('reconcile', []):
            sheet = rule['sheet']
            address = check['cell'].upper()
            field = check['field']
            desired = next((t for t in totals if t['currency']==check['currency'].upper()
                            and t['option']==check.get('option','Base')),None)
            if field not in {'cost','sell','profit','boq'} or desired is None or not re.fullmatch(r'[A-Z]{1,3}[0-9]+',address):
                raise ValueError(f'{sheet}: confirm each reconciliation cell, field, option and currency.')
            if book[sheet][address].data_type != 'f':
                raise ValueError(f'{sheet}!{address}: map an existing totals formula.')
            actual = evaluate(sheet,address)
            expected = desired['sell' if field=='boq' else field]
            if actual != expected:
                raise ValueError(f'{sheet}!{address}: {actual} does not match reviewed {field} of {expected}.')
            checked.add((desired['currency'],desired['option'],field))
    for total in totals:
        for field in ('cost','sell','profit','boq'):
            if (total['currency'],total['option'],field) not in checked:
                raise ValueError(f"Map the {field} reconciliation cell for {total['option']} in {total['currency']}.")
    return computed


def book_export(data, mappings, rows, totals):
    book = load_workbook(io.BytesIO(data), keep_links=False)
    changes = {}
    coverage = {row['line']: set() for row in rows}
    ranges = {}
    for rule in mappings:
        sheet = book[rule['sheet']]
        columns = {field: col.strip().upper() for field,col in rule['columns'].items() if col.strip()}
        if len(set(columns.values())) != len(columns) or not set(columns) <= set(BOOK_FIELDS) | {'line_cost', 'line_sell'}:
            raise ValueError(f'{sheet.title}: duplicate columns or unknown fields.')
        for col in columns.values():
            if not re.fullmatch('[A-Z]{1,3}', col) or column_index_from_string(col) > 16384:
                raise ValueError(f'{sheet.title}: invalid column {col}.')
        start, end = int(rule['start']), int(rule['end'])
        if not 1 <= start <= end <= 1048576 or end-start > 5000:
            raise ValueError(f'{sheet.title}: invalid mapped row range.')
        selected = [r for r in rows if all(not rule.get(key) or r[key] == rule[key] for key in ('category','option','currency'))]
        if len(selected) > end-start+1:
            raise ValueError(f'{sheet.title}: {len(selected)} lines exceed the mapped capacity.')
        if any(start <= prior_end and prior_start <= end for prior_start,prior_end in ranges.get(sheet.title,[])):
            raise ValueError(f'{sheet.title}: mapping ranges overlap.')
        ranges.setdefault(sheet.title,[]).append((start,end))
        for offset, row in enumerate(selected):
            number = start + offset
            coverage[row['line']].update(columns)
            for field, col in columns.items():
                cell = sheet[f'{col}{number}']
                value = row.get(field, '')
                if cell.data_type == 'f' and field in ('line_cost', 'line_sell'):
                    unit = 'cost' if field == 'line_cost' else 'sell'
                    if not {unit, 'quantity'} <= columns.keys():
                        raise ValueError(f'{sheet.title}!{cell.coordinate}: map the formula input columns.')
                    refs = [columns['quantity']+str(number), columns[unit]+str(number)]
                    if 'periods' in columns:
                        refs.append(columns['periods']+str(number))
                    actual = str(cell.value).upper().replace('$','').replace(' ','')
                    expr = '*'.join(refs)
                    if actual != f'=ROUND({expr},2)' and (actual != f'={expr}' or (value != row[unit] * row['quantity'] * row['periods'])):
                        raise ValueError(f'{sheet.title}!{cell.coordinate}: this formula cannot be reconciled automatically. Map an approved writable total column or use ROUND({expr},2).')
                    if 'periods' not in columns and row['periods'] != 1:
                        raise ValueError(f'{sheet.title}!{cell.coordinate}: formula is missing billing periods.')
                    continue
                if cell.data_type == 'f' or (sheet.protection.sheet and cell.protection.locked) or cell.__class__.__name__ == 'MergedCell':
                    raise ValueError(f'{sheet.title}!{cell.coordinate}: target is a formula, protected or merged cell.')
                changes.setdefault(sheet.title, {})[cell.coordinate] = (field, value)
        for number in range(start+len(selected), end+1):
            for field, col in columns.items():
                cell = sheet[f'{col}{number}']
                if cell.value is not None and cell.data_type != 'f':
                    raise ValueError(f'{sheet.title}!{cell.coordinate}: unused mapped input contains template data. Confirm a clean input range.')
    required = {'description', 'quantity', 'cost', 'sell', 'currency', 'line_cost', 'line_sell'}
    for row in rows:
        fields = required | ({'periods', 'billing'} if row['periods'] != 1 else set())
        if fields - coverage[row['line']]:
            raise ValueError(f"Line {row['line']} is missing Excel mapping fields: {', '.join(sorted(fields-coverage[row['line']]))}.")
    computed = reconcile_totals(book, mappings, changes, totals)
    output = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(data)) as source, zipfile.ZipFile(output, 'w', zipfile.ZIP_DEFLATED) as target:
        lookup = sheet_paths(source)
        paths = {lookup[sheet]: (sheet, changes.get(sheet, {})) for sheet in
                 set(changes) | {sheet for sheet,_ in computed}}
        for name in source.namelist():
            content = source.read(name)
            if name in paths:
                root = etree.fromstring(content)
                data_el = root.find(NS+'sheetData')
                rows_el = {int(r.get('r')): r for r in data_el}
                sheet_name, inputs = paths[name]
                for address,(field,value) in inputs.items():
                    match = re.fullmatch(r'([A-Z]+)([0-9]+)', address)
                    col, number = match.group(1), int(match.group(2))
                    if number not in rows_el:
                        new = etree.Element(NS+'row', r=str(number))
                        next_row = next((r for r in data_el if int(r.get('r')) > number), None)
                        if next_row is not None:
                            next_row.addprevious(new)
                        else:
                            data_el.append(new)
                        rows_el[number] = new
                    row_el = rows_el[number]
                    cell = next((c for c in row_el if c.get('r') == address), None)
                    if cell is None:
                        cell = etree.Element(NS+'c', r=address)
                        next_cell = next((c for c in row_el if c.tag == NS+'c' and
                            column_index_from_string(re.match(r'[A-Z]+', c.get('r'))[0]) > column_index_from_string(col)), None)
                        if next_cell is not None:
                            next_cell.addprevious(cell)
                        else:
                            row_el.append(cell)
                    for child in list(cell):
                        if child.tag in {NS+'v', NS+'is'}:
                            cell.remove(child)
                    if field in NUMBERS:
                        cell.set('t','n')
                        etree.SubElement(cell, NS+'v').text = str(value)
                    else:
                        cell.set('t','inlineStr')
                        etree.SubElement(etree.SubElement(cell, NS+'is'), NS+'t', {XML_SPACE:'preserve'}).text = str(value)
                for cell in data_el.iter(NS+'c'):
                    key = (sheet_name,cell.get('r'))
                    if key in computed and cell.find(NS+'f') is not None:
                        cached = cell.find(NS+'v')
                        if cached is None:
                            cached = etree.SubElement(cell,NS+'v')
                        cached.text = str(computed[key])
                content = etree.tostring(root)
            elif name == 'xl/workbook.xml':
                root = etree.fromstring(content)
                calc = root.find(NS+'calcPr')
                if calc is not None:
                    calc.set('fullCalcOnLoad','1')
                    calc.set('forceFullCalc','1')
                content = etree.tostring(root)
            target.writestr(name, content)
    return output.getvalue()


def replace_paragraph(paragraph, value):
    if paragraph.runs:
        paragraph.runs[0].text = value
        for run in paragraph.runs[1:]:
            run.text = ''
    else:
        paragraph.add_run(value)


def word_export(data, mapping, opportunity, result):
    doc = Document(io.BytesIO(data))
    table = doc.tables[int(mapping['table'])]
    prototype_index = int(mapping['prototype'])
    if not 1 <= prototype_index < len(table.rows):
        raise ValueError('Select an existing BOQ prototype row below the header.')
    columns = mapping['columns']
    if not {'Description','Qty','Currency','Unit sell','Total'} <= columns.keys():
        raise ValueError('Map description, quantity, currency, unit sell and total.')
    if any(h not in PUBLIC_HEADERS for h in columns) or len(set(columns.values())) != len(columns):
        raise ValueError('Use unique column indices and supported customer fields.')
    original = table.rows[prototype_index]
    for col in columns.values():
        if not isinstance(col, int) or not 0 <= col < len(original.cells):
            raise ValueError('A mapped Word column is outside the template row.')
    if len({id(cell._tc) for cell in original.cells}) != len(original.cells):
        raise ValueError('Select an unmerged BOQ prototype row.')
    if any(r['periods'] != 1 for r in result['rows']) and not {'Billing','Periods'} <= columns.keys():
        raise ValueError('Map Billing and Periods to show recurring terms in the proposal.')
    if any(r['option'] != 'Base' for r in result['rows']) and 'Option' not in columns:
        raise ValueError('Map Option to separate alternative pricing.')
    records = [dict(zip(PUBLIC_HEADERS, public_row(row))) for row in result['rows']]
    for totals in result['totals']:
        records.append({'Description': f"{totals['option']} total", 'Currency': totals['currency'], 'Total': f"{totals['sell']:.2f}"})
    template = deepcopy(original._tr)
    for index, record in enumerate(records):
        if index:
            table.rows[prototype_index+index-1]._tr.addnext(deepcopy(template))
        for name, col in columns.items():
            cell = table.rows[prototype_index+index].cells[col]
            replace_paragraph(cell.paragraphs[0], record.get(name, ''))
            for paragraph in cell.paragraphs[1:]:
                replace_paragraph(paragraph, '')
    locations = mapping['contact']
    if len(locations) not in {1,4}:
        raise ValueError('Map the contact block to one paragraph or four distinct paragraphs.')
    if len({str(loc) for loc in locations}) != len(locations):
        raise ValueError('Contact locations must be distinct.')
    for loc,value in zip(locations, CONTACT if len(locations)==4 else ['\n'.join(CONTACT)]):
        if isinstance(loc,int) and loc >= 0:
            paragraph = doc.paragraphs[loc]
        elif isinstance(loc,list) and len(loc)==4 and all(isinstance(n,int) and n>=0 for n in loc) and loc[0] != int(mapping['table']):
            paragraph = doc.tables[loc[0]].cell(loc[1],loc[2]).paragraphs[loc[3]]
        else:
            raise ValueError('Use a body paragraph index or [table, row, column, paragraph] for contact.')
        replace_paragraph(paragraph,value)
    for field in ['customer','title','terms']:
        if field in mapping:
            replace_paragraph(doc.paragraphs[int(mapping[field])], opportunity.get(field,''))
        elif field == 'terms' and opportunity.get('terms','').strip():
            raise ValueError('Map a Word terms paragraph or clear the opportunity-specific terms.')
    output = io.BytesIO()
    doc.save(output)
    return output.getvalue()
