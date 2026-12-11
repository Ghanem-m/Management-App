import io
import json
import os
import re
import secrets
import sqlite3
import zipfile
from contextlib import contextmanager
from threading import RLock
from datetime import datetime, timezone
from pathlib import Path

from docx import Document
from fastapi import FastAPI, File, Form, HTTPException, Request, UploadFile
from fastapi.responses import FileResponse, JSONResponse, Response
from fastapi.staticfiles import StaticFiles
from starlette.middleware.trustedhost import TrustedHostMiddleware

from standard_templates import standard_workbook, standard_document
from engine import check_package, extract, pricing, public_row
from exports import book_export, inspect_doc, inspect_workbook, word_export

BASE = Path(__file__).resolve().parent
DATA = Path(os.environ.get('AMCC_DATA', BASE/'data'))
DB = DATA/'saved-workspace.sqlite3'
MEMORY = 'file:amcc-session?mode=memory&cache=shared'
ANCHOR = sqlite3.connect(MEMORY,uri=True,check_same_thread=False)
LOCK = RLock()
TOKEN = secrets.token_urlsafe(32)
app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)
app.mount('/static',StaticFiles(directory=BASE/'static'),name='static')
app.add_middleware(TrustedHostMiddleware, allowed_hosts=os.environ.get('AMCC_HOSTS','localhost,127.0.0.1').split(','))


@contextmanager
def db():
    with LOCK:
        connection = sqlite3.connect(MEMORY,uri=True)
        connection.row_factory = sqlite3.Row
        try:
            with connection:
                yield connection
        finally:
            connection.close()


with db() as con:
    con.executescript("""
    CREATE TABLE IF NOT EXISTS opportunities (id TEXT PRIMARY KEY, body TEXT NOT NULL, revision INTEGER NOT NULL DEFAULT 1);
    CREATE TABLE IF NOT EXISTS files (id TEXT PRIMARY KEY, opportunity TEXT, name TEXT, kind TEXT, data BLOB);
    CREATE TABLE IF NOT EXISTS versions (id INTEGER PRIMARY KEY, opportunity TEXT, recorded TEXT, body TEXT);
    CREATE TABLE IF NOT EXISTS settings (key TEXT PRIMARY KEY, value TEXT);
    """)


@app.middleware('http')
async def private_headers(request:Request, call_next):
    if request.method in ('POST','PUT','DELETE') and request.headers.get('x-workspace-token') != TOKEN:
        return JSONResponse({'detail':'Refresh the workspace and retry.'},status_code=403)
    response = await call_next(request)
    response.headers['Cache-Control'] = 'no-store'
    response.headers['X-Content-Type-Options'] = 'nosniff'
    response.headers['Content-Security-Policy'] = "default-src 'self'; style-src 'self' 'unsafe-inline'; frame-ancestors 'self'; object-src 'none'"
    return response


def load(con, id):
    record = con.execute('SELECT * FROM opportunities WHERE id=?',(id,)).fetchone()
    if not record:
        raise HTTPException(404,'Opportunity not found.')
    return dict(json.loads(record['body']),revision=record['revision'])


def date_now():
    return datetime.now(timezone.utc).isoformat(timespec='seconds')


def save(con, state, snapshot=False):
    revision = state.pop('revision', None)
    key = state['id']
    state['updated'] = date_now()
    body = json.dumps(state)
    if revision is None:
        con.execute('INSERT INTO opportunities (id,body) VALUES (?,?)',(key,body))
    else:
        updated = con.execute('UPDATE opportunities SET body=?,revision=revision+1 WHERE id=? AND revision=?',
                              (body,key,revision))
        if updated.rowcount == 0:
            raise HTTPException(409,'This opportunity changed in another tab. Reload before saving.')
    if snapshot:
        con.execute('INSERT INTO versions (opportunity,recorded,body) VALUES (?,?,?)',(key,state['updated'],body))
    return dict(state,revision=(revision or 0)+1)


def new_state(data):
    return dict(id=secrets.token_hex(8),title=data.get('title','New opportunity'),customer=data.get('customer',''),
                reference=data.get('reference',''),deadline=data.get('deadline',''),stage='Intake',terms='',
                requirements=[],questions=[],costs=[],docs=[])


def store_file(con,state,name,kind,data):
    duplicate = con.execute('SELECT id FROM files WHERE opportunity=? AND name=? AND kind=? AND data=?',
                            (state['id'],name,kind,data)).fetchone()
    if duplicate:
        return False
    file_id = secrets.token_hex(8)
    con.execute('INSERT INTO files VALUES(?,?,?,?,?)',(file_id,state['id'],name,kind,data))
    state['docs'].append(dict(id=file_id,name=name,kind=kind,analyzed=False))
    if state['stage'] == 'Ready':
        state['stage'] = 'Requirements'
    return True


def analyze_files(con,state):
    for source in state['docs']:
        if source.get('analyzed'):
            continue
        row = con.execute('SELECT data FROM files WHERE id=?',(source['id'],)).fetchone()
        try:
            requirements, questions = extract(source['name'],row['data'],source['kind'],source['id'])
        except Exception as error:
            raise HTTPException(422,f"Could not read {source['name']}. Check its format and password protection.") from error
        state['requirements'].extend(requirements)
        state['questions'].extend(questions)
        source['analyzed'] = True
    if state['stage'] == 'Ready':
        state['stage'] = 'Requirements'
    submissions = [r for r in state['requirements'] if 'Submission' in r['type']]
    dates = {date for r in submissions for date in re.findall(r'\b\d{4}-\d{2}-\d{2}\b',r['text'])}
    if len(dates) > 1:
        for r in submissions:
            r['flag'] = 'Multiple submission dates · confirm the controlling deadline'
            r['status'] = 'Needs review'
    elif len(dates) == 1 and not state['deadline']:
        state['deadline'] = dates.pop()



@app.get('/')
def index():
    return FileResponse(BASE/'static'/'index.html')


@app.get('/api/bootstrap')
def bootstrap():
    with db() as con:
        states = [load(con,r['id']) for r in con.execute('SELECT id FROM opportunities ORDER BY rowid')]
        return dict(token=TOKEN,opportunities=states,saved=DB.exists())


@app.post('/api/session/{action}')
def session(action:str):
    with LOCK:
        if action == 'save':
            DATA.mkdir(parents=True,exist_ok=True,mode=0o700)
            temporary = DATA/('workspace-'+secrets.token_hex(8)+'.tmp')
            destination = sqlite3.connect(temporary)
            try:
                ANCHOR.backup(destination)
            finally:
                destination.close()
            try:
                os.replace(temporary,DB)
            finally:
                temporary.unlink(missing_ok=True)
        elif action == 'load':
            if not DB.exists():
                raise HTTPException(404,'No saved workspace.')
            source = sqlite3.connect(DB)
            try:
                source.backup(ANCHOR)
            finally:
                source.close()
        elif action == 'clear':
            with ANCHOR:
                for table in ('opportunities','files','versions','settings'):
                    ANCHOR.execute(f'DELETE FROM {table}')
                ANCHOR.execute('PRAGMA shrink_memory')
        elif action == 'delete-saved':
            DB.unlink(missing_ok=True)
        else:
            raise HTTPException(404)
    return bootstrap()


@app.post('/api/opportunities/{id}/analyze')
def analyze(id:str):
    with db() as con:
        state = load(con,id)
        if any(not f.get('analyzed') for f in state['docs']):
            analyze_files(con,state)
            return save(con,state,True)
        return state


@app.post('/api/opportunities')
def create(data:dict):
    with db() as con:
        return save(con,new_state(data),True)


@app.put('/api/opportunities/{id}')
def update(id:str,data:dict):
    with db() as con:
        old = load(con,id)
        state = {**old,**{k:data[k] for k in ('title','customer','reference','deadline','stage','terms','requirements','questions','costs','revision') if k in data}}
        relevant = ('title','customer','reference','deadline','terms','requirements','questions','costs')
        if state['stage'] == 'Ready' and (old['stage'] != 'Ready' or any(state[k] != old[k] for k in relevant)):
            state['stage'] = 'Proposal'
        return save(con,state,bool(data.get('snapshot')))


@app.get('/api/opportunities/{id}/versions')
def versions(id:str):
    with db() as con:
        load(con,id)
        return [dict(id=r['id'],recorded=r['recorded'],body=json.loads(r['body'])) for r in
                con.execute('SELECT * FROM versions WHERE opportunity=? ORDER BY id DESC',(id,))]


@app.post('/api/opportunities/{id}/upload')
async def upload(id:str,kind:str=Form(),file:UploadFile=File()):
    data = await file.read(16_000_001)
    if len(data)>16_000_000:
        raise HTTPException(400,'Use files up to 16 MB.')
    try:
        with db() as con:
            state = load(con,id)
            if kind not in ('Tender','Annex','Vendor quote') or Path(file.filename or '').suffix.lower() not in (
                '.pdf','.docx','.xlsx','.txt','.csv','.md'):
                raise HTTPException(400,'Choose a supported document type and file format.')
            if store_file(con,state,Path(file.filename or 'upload').name,kind,data):
                return save(con,state,True)
            return state
    except (ValueError,zipfile.BadZipFile,UnicodeError) as error:
        raise HTTPException(400,str(error)) from error
    except Exception as error:
        if isinstance(error,HTTPException):
            raise
        raise HTTPException(400,'Unable to read this document. Check file format and password protection.') from error


def download(data,name,mime='application/octet-stream'):
    from urllib.parse import quote
    return Response(data,media_type=mime,headers={'Content-Disposition':"attachment; filename*=UTF-8''"+quote(name,safe='')})


@app.get('/api/files/{id}')
def get_file(id:str):
    with db() as con:
        row = con.execute('SELECT * FROM files WHERE id=? AND opportunity IS NOT NULL',(id,)).fetchone()
        if not row:
            raise HTTPException(404,'Source file not found.')
        return download(row['data'],row['name'])


def settings(con,key):
    row = con.execute('SELECT value FROM settings WHERE key=?',(key,)).fetchone()
    return json.loads(row['value']) if row else None


@app.get('/api/templates')
def templates():
    with db() as con:
        return {key:settings(con,key) for key in ['xlsx','docx']}


@app.post('/api/templates/{ext}')
async def template_upload(ext:str,file:UploadFile=File()):
    data = await file.read(16_000_001)
    if ext not in ('xlsx','docx') or not (file.filename or '').lower().endswith('.'+ext) or len(data)>16_000_000:
        raise HTTPException(400,'Choose the matching Office file up to 16 MB.')
    try:
        check_package(data)
        inspected = inspect_workbook(data) if ext=='xlsx' else inspect_doc(data)
    except Exception as error:
        raise HTTPException(400, f'Could not inspect this template. {error}') from error
    entry = dict(id=secrets.token_hex(8),name=Path(file.filename).name,inspection=inspected,mapping=None)
    with db() as con:
        con.execute('INSERT INTO files VALUES(?,NULL,?,?,?)',(entry['id'],entry['name'],ext,data))
        con.execute('INSERT OR REPLACE INTO settings VALUES(?,?)',(ext,json.dumps(entry)))
    return entry


@app.put('/api/templates/{ext}')
def template_mapping(ext:str,body:dict):
    with db() as con:
        entry = settings(con,ext)
        if ext not in ('xlsx','docx') or not entry or entry['id'] != body.get('id'):
            raise HTTPException(409,'Upload or refresh the current template.')
        mapping = body.get('mapping')
        if ext == 'xlsx':
            sheets = {s['name'] for s in entry['inspection']['sheets']}
            if not isinstance(mapping,list) or not mapping or any(
                    not isinstance(r,dict) or not {'sheet','start','end','columns'} <= r.keys()
                    or r['sheet'] not in sheets or not isinstance(r['columns'],dict) for r in mapping):
                raise HTTPException(400,'Enter an array of mappings with a valid sheet, start, end and columns.')
        elif not isinstance(mapping,dict) or not {'table','prototype','columns','contact'} <= mapping.keys():
            raise HTTPException(400,'Map the BOQ table, prototype row, columns and contact paragraphs.')
        entry['mapping'] = mapping
        con.execute('UPDATE settings SET value=? WHERE key=?',(json.dumps(entry),ext))
        return entry


@app.get('/api/opportunities/{id}/preview')
def preview(id:str):
    with db() as con:
        state = load(con,id)
        result = pricing(state)
        mapped = all((settings(con,key) or {}).get('mapping') for key in ('xlsx','docx'))
        if any(not source.get('analyzed') for source in state['docs']):
            result['issues'].append(dict(text='Analyze pending uploads before exporting.',blocking=True))
        return dict(totals=result['totals'],rows=[public_row(row) for row in result['rows']],
                    issues=result['issues'],mapped=mapped)


@app.post('/api/opportunities/{id}/export')
def export(id:str,body:dict):
    with db() as con:
        state = load(con,id)
        if state['revision'] != body.get('revision') or not body.get('approved'):
            raise HTTPException(409,'Review and approve the current proposal preview.')
        result = pricing(state)
        if any(issue['blocking'] for issue in result['issues']):
            raise HTTPException(422,'Resolve blocking items in the proposal preview.')
        if any(not issue['blocking'] for issue in result['issues']) and not body.get('marginApproved'):
            raise HTTPException(422,'Acknowledge the margin warning before export.')
        if any(not source.get('analyzed') for source in state['docs']):
            raise HTTPException(422,'Analyze pending uploads first.')
        if body.get('standard'):
            xlsx,docx = standard_workbook(result),standard_document()
            prefix = 'Standard '
        else:
            assets = []
            for key in ('xlsx','docx'):
                template = settings(con,key)
                if not template or not template['mapping']:
                    raise HTTPException(422,'Approve both mappings or select the standard layouts.')
                row = con.execute('SELECT data FROM files WHERE id=?',(template['id'],)).fetchone()
                assets.append((row[0],template['mapping']))
            xlsx,docx = assets
            prefix = ''
        try:
            excel = book_export(*xlsx,result['rows'],result['totals'])
            word = word_export(*docx,state,result)
        except (ValueError, KeyError, IndexError, TypeError, AttributeError, SyntaxError) as error:
            raise HTTPException(422,f'Mapping validation failed. {error}') from error
        content = io.BytesIO()
        with zipfile.ZipFile(content,'w',zipfile.ZIP_DEFLATED) as package:
            package.writestr(prefix+'Internal P&L and BOQ.xlsx',excel)
            package.writestr(prefix+'Financial Proposal.docx',word)
        state['stage'] = 'Ready'
        save(con,state,True)
        return download(content.getvalue(),prefix+'Financial Package.zip','application/zip')


@app.post('/api/opportunities/{id}/questionnaire')
def questionnaire(id:str, body:dict):
    audience = body.get('audience')
    if audience not in ('Customer','Vendor','Internal presales'):
        raise HTTPException(400,'Select an audience.')
    with db() as con:
        state = load(con,id)
    doc = Document()
    doc.add_heading(f'{audience} clarification questionnaire',0)
    doc.add_paragraph(state['title'])
    requirements = {row['id']:row for row in state['requirements']}
    for n,q in enumerate((q for q in state['questions'] if q['audience']==audience),1):
        doc.add_heading(f"{n}. {q['missing']}",2)
        r = requirements.get(q.get('requirement'))
        if r:
            source = next((f['name'] for f in state['docs'] if f['id'] == r.get('file')),'Manual requirement')
            doc.add_paragraph(f"{source} · {r.get('where','')}")
            doc.add_paragraph(r['text'])
        doc.add_paragraph(f"Why it matters: {q['impact']}")
        doc.add_paragraph(f"Costing blocker: {'Yes' if q['blocking'] else 'No'}")
        doc.add_paragraph(f"Response: {q.get('answer','')}")
        if audience == 'Internal presales' and q.get('affects'):
            doc.add_paragraph(f"Affected lines or assumptions: {q['affects']}")
    stream = io.BytesIO()
    doc.save(stream)
    return download(stream.getvalue(),f'{audience} clarification questionnaire.docx')


@app.post('/api/opportunities/{id}/restore')
def restore(id:str,body:dict):
    with db() as con:
        current = load(con,id)
        if current['revision'] != body.get('revision'):
            raise HTTPException(409,'Refresh before restoring.')
        row = con.execute('SELECT body FROM versions WHERE opportunity=? AND id=?',(id,body.get('version'))).fetchone()
        if row is None:
            raise HTTPException(404,'Snapshot not found.')
        return save(con,dict(json.loads(row['body']),revision=current['revision']),True)
