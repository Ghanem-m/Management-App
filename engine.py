import io
import re
import zipfile
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP
from pathlib import Path

from docx import Document
from openpyxl import load_workbook
from openpyxl.utils.cell import coordinate_from_string, column_index_from_string
from pypdf import PdfReader

CATEGORIES = ['Solution', 'Professional Services', 'Managed Security Services']
CONTACT = ['Mohamad Ghanem', 'Account manager', '0549508023', 'mghanem@is.com.sa']
CENT = Decimal('.01')
BOOK_FIELDS = ['category', 'description', 'option', 'vendor', 'sku', 'unit', 'quantity', 'currency',
               'cost', 'sell', 'billing', 'periods', 'quote', 'role', 'coverage']


def check_package(data):
    with zipfile.ZipFile(io.BytesIO(data)) as package:
        if sum(entry.file_size for entry in package.infolist()) > 70_000_000:
            raise ValueError('Office file expands beyond 70 MB.')
        for entry in package.infolist():
            name = entry.filename.lower()
            if name.endswith(('.xml', '.rels')):
                content = package.read(entry)
                if re.search(br'<!\s*(?:DOCTYPE|ENTITY)', content, re.I):
                    raise ValueError('Office files with XML declarations for external entities are unsupported.')
            if 'vbaproject' in name or '/embeddings/' in name or '/externallinks/' in name:
                raise ValueError('Remove macros, embedded objects, and external workbook links before upload.')


def blocks(name, data):
    ext = Path(name).suffix.lower()
    if ext in {'.xlsx', '.docx'}:
        check_package(data)
    if ext == '.pdf':
        reader = PdfReader(io.BytesIO(data))
        if reader.is_encrypted or len(reader.pages) > 300:
            raise ValueError('Use an unlocked PDF with 300 pages or fewer.')
        for i, page in enumerate(reader.pages, 1):
            yield f'Page {i}', page.extract_text() or ''
    elif ext == '.docx':
        doc = Document(io.BytesIO(data))
        heading = ''
        for i, paragraph in enumerate(doc.paragraphs, 1):
            if paragraph.style.name.startswith('Heading'):
                heading = paragraph.text
            yield f'{heading + " · " if heading else ""}Paragraph {i}', paragraph.text
        for i, table in enumerate(doc.tables, 1):
            for j, row in enumerate(table.rows, 1):
                yield f'Table {i}, row {j}', ' | '.join(cell.text for cell in row.cells)
    elif ext == '.xlsx':
        book = load_workbook(io.BytesIO(data), read_only=True, data_only=True, keep_links=False)
        for sheet in book:
            for row in sheet.iter_rows(max_row=min(sheet.max_row or 1000, 5000), max_col=min(sheet.max_column or 30, 60)):
                cells = [cell for cell in row if cell.value is not None]
                if cells:
                    yield f'{sheet.title}!{cells[0].coordinate}:{cells[-1].coordinate}', ' | '.join(f'{cell.coordinate}: {cell.value}' for cell in cells)
    elif ext in {'.txt', '.csv', '.md'}:
        for i, line in enumerate(data.decode('utf-8-sig').splitlines(), 1):
            yield f'Line {i}', line
    else:
        raise ValueError('Choose PDF, DOCX, XLSX, TXT, Markdown, or CSV.')


RULES = [
    (r'\bsiem\b|security information and event', r'gb\s*/\s*day|\beps\b|gb per day', 'Average and peak ingestion in GB/day or EPS, and log sources', 'Ingestion volume drives licensed capacity and onboarding effort.', 'Customer'),
    (r'\bsiem\b|log retention', r'searchable.+archiv|archiv.+searchable', 'Required split between searchable and archive retention', 'Searchable and archived data can have different storage and license costs.', 'Customer'),
    (r'\bsiem\b|log retention', r'\d+\s*(?:day|month|year)s?\s*(?:of\s*)?(?:log\s*)?retention|retention.{0,40}\d+\s*(?:day|month|year)', 'Minimum log retention period', 'Retention duration determines storage demand.', 'Customer'),
    (r'\bedr\b|\bxdr\b|endpoint detection', r'\d[\d,]*\s+(endpoints|devices|servers|workstations)', 'Endpoint counts by operating system and device type', 'Device counts and mix determine license tiers and deployment effort.', 'Customer'),
    (r'firewall|\bngfw\b', r'\b[gm]bps\b', 'Inspected throughput, site count, traffic profile and high availability requirements', 'Traffic and availability determine appliance capacity and subscription tiers.', 'Customer'),
    (r'\bmss\b|managed security|managed soc|\bsoc\b', r'24\s*[x×/]\s*7|8\s*[x×/]\s*5', 'Coverage hours, time zone, incident volumes and escalation responsibilities', 'Staffing and shift coverage drive recurring service cost.', 'Customer'),
    (r'\bpam\b|privileged access management', r'\d[\d,]*\s+(privileged |service )?(users|accounts|assets)', 'Privileged user, managed account and target counts, plus session recording needs', 'Identity and target counts affect licensing and deployment effort.', 'Customer'),
    (r'\bdlp\b|data loss prevention', r'\d[\d,]*\s+(users|devices|endpoints)', 'User and device counts, monitored channels and data classifications', 'Protected users, channels and policy complexity affect licensing and rollout effort.', 'Customer'),
    (r'vulnerability management|vulnerability assessment', r'\d[\d,]*\s+(assets|hosts|applications)', 'Counts of in-scope assets and applications, required assessment cadence and reporting', 'Asset count and cadence affect licensing and analyst workload.', 'Customer'),
    (r'\bsoar\b|security orchestration', r'\d[\d,]*\s+(playbooks|integrations)', 'Required integration and playbook inventory, ownership and acceptance scope', 'Integration coverage and playbook complexity affect engineering effort.', 'Internal presales'),
    (r'\bwaf\b|web application firewall', r'\d[\d,]*\s+(applications|domains)|requests per second', 'Protected application and domain counts, peak request rates and deployment model', 'Application count and traffic affect licensing and deployment effort.', 'Customer'),
    (r'implement|onboard|migration|deploy', r'acceptance criteria|acceptance test', 'Implementation work split, dependencies, acceptance criteria and estimated effort', 'Delivery effort and acceptance milestones determine services and payment exposure.', 'Internal presales'),
]
TYPES = {
    'Submission': r'deadline|submit|due date|due by|closing|portal',
    'Pricing': r'pric|\bboq\b|bill of quantities|breakdown|option|one.time|recurr',
    'SLA': r'\bsla\b|response time|\buptime\b|availability',
    'Milestone': r'milestone|go.live|deliver|onboard|implement',
    'Commercial': r'payment|validity|currency|\bvat\b|warranty|contract|billing',
}


def extract(name, data, kind, file_id):
    source = list(blocks(name, data))[:5000]
    context = ' '.join(value for _, value in source).lower()
    requirements = []
    questions = []
    for index, (where, value) in enumerate(source):
        value = value.strip()
        if not value:
            if where.startswith('Page'):
                requirements.append(dict(id=f'{file_id}-{index}', file=file_id, where=where,
                    text='No searchable text on this page. Review the original or upload an OCR copy.',
                    type='Technical', mandatory=False, flag='Missing text', status='Needs review'))
            continue
        if kind == 'Vendor quote':
            continue
        mandatory = bool(re.search(r'\b(must|shall|mandatory|required)\b', value, re.I))
        labels = [label for label, pattern in TYPES.items() if re.search(pattern, value, re.I)]
        matches = [rule for rule in RULES if re.search(rule[0], value, re.I)]
        if not (mandatory or labels or matches or '?' in value or len(value) > 18):
            continue
        item = dict(id=f'{file_id}-{index}', file=file_id, where=where, text=value[:5000],
                    type=', '.join(labels) or 'Technical', mandatory=mandatory,
                    flag='' if mandatory or labels else 'Low confidence', status='Needs review')
        requirements.append(item)
        for _, evidence, missing, impact, audience in matches:
            if not re.search(evidence, context, re.I) and not any(q['missing'] == missing for q in questions):
                questions.append(question(item['id'], missing, impact, audience))
        if 'SLA' in labels and not re.search(r'\d\s*(minute|hour|%|day)', value, re.I):
            questions.append(question(item['id'], 'Response and resolution targets by severity',
                                      'Service targets affect staffing and escalation coverage.', 'Customer'))
    submissions = [r for r in requirements if 'Submission' in r['type']]
    dates = {date for r in submissions for date in re.findall(r'\b\d{4}-\d{2}-\d{2}\b', r['text'])}
    if len(dates) > 1:
        for r in submissions:
            r['flag'] = 'Multiple submission dates · confirm the controlling deadline'
    elif not dates and submissions:
        for r in submissions:
            r['flag'] = 'Confirm submission date and time zone'
    if kind == 'Vendor quote':
        questions.append(question('', 'Confirm quoted SKUs, quantities, currency, validity and lead time',
                                  'Quote coverage and validity affect landed cost and delivery commitments.', 'Vendor'))
    return requirements, questions


def question(requirement, missing, impact, audience):
    return dict(requirement=requirement, missing=missing, impact=impact, audience=audience,
                blocking=True, answer='', affects='')


def amount(value):
    try:
        number = Decimal(str(value))
        if not number.is_finite() or number < 0 or number > Decimal('1000000000'):
            raise ValueError
        return number
    except (InvalidOperation, ValueError):
        raise ValueError('Enter a number between 0 and 1,000,000,000.')


def pricing(opportunity):
    issues, rows = [], []
    totals = {}
    for index, raw in enumerate(opportunity.get('costs', []), 1):
        label = f'Line {index}'
        try:
            if not raw.get('description', '').strip() or raw.get('category') not in CATEGORIES:
                raise ValueError('Enter a customer description and category.')
            currency = raw.get('currency', '').strip().upper()
            if not re.fullmatch(r'[A-Z]{3}', currency):
                raise ValueError('Enter a three-letter currency code.')
            quantity, cost, sell = (amount(raw.get(field)) for field in ('quantity', 'cost', 'sell'))
            billing = raw.get('billing')
            if billing not in ('One-time', 'Monthly', 'Quarterly', 'Annual'):
                raise ValueError('Select a billing period.')
            periods = Decimal(1) if billing == 'One-time' else amount(raw.get('periods'))
            if quantity <= 0 or periods <= 0 or periods % 1:
                raise ValueError('Quantity and term must be positive. Use a whole number of billing periods.')
            if any(number.as_tuple().exponent < -2 for number in (cost, sell)):
                raise ValueError('Enter unit prices with up to two decimals.')
            line_cost, line_sell = [(number * quantity * periods).quantize(CENT, ROUND_HALF_UP) for number in (cost, sell)]
            if line_sell < line_cost:
                issues.append(dict(text=f'{label} has negative gross margin.', blocking=False))
            key = (currency, raw.get('option') or 'Base')
            summation = totals.setdefault(key, dict(currency=currency, option=key[1], cost=Decimal(0), sell=Decimal(0)))
            summation['cost'] += line_cost
            summation['sell'] += line_sell
            rows.append(dict(raw, line=index, currency=currency, quantity=quantity, cost=cost, sell=sell,
                             periods=periods, line_cost=line_cost, line_sell=line_sell, option=key[1]))
        except ValueError as error:
            issues.append(dict(text=f'{label} · {error}', blocking=True))
    if not opportunity.get('costs'):
        issues.append(dict(text='Add at least one cost line.', blocking=True))
    if any(r['status'] == 'Needs review' for r in opportunity.get('requirements', [])):
        issues.append(dict(text='Review all extracted requirements.', blocking=True))
    if any(q.get('blocking') and not q.get('answer', '').strip() for q in opportunity.get('questions', [])):
        issues.append(dict(text='Answer or clear all costing blockers.', blocking=True))
    for total in totals.values():
        total['profit'] = total['sell'] - total['cost']
        total['margin'] = (total['profit'] / total['sell'] * 100).quantize(CENT) if total['sell'] else None
    return dict(rows=rows, totals=list(totals.values()), issues=issues)


def public_row(row):
    return [row['option'], row['category'], row['description'], str(row['quantity']), row.get('unit', ''),
            row['billing'], str(row['periods']), row['currency'], f"{row['sell']:.2f}", f"{row['line_sell']:.2f}"]


PUBLIC_HEADERS = ['Option', 'Category', 'Description', 'Qty', 'Unit', 'Billing', 'Periods', 'Currency', 'Unit sell', 'Total']
