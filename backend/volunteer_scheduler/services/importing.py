"""Bounded untrusted CSV/XLSX parsing, explicit mapping/review, atomic imports."""
import base64
import binascii
import csv
import hashlib
import io
import json
import re
from defusedxml.ElementTree import iterparse
import zipfile
from datetime import timedelta
from pathlib import PurePath
from openpyxl import load_workbook
from ..extensions import db
from ..models import ImportBatch, VolunteerProfile, ContactAccount, Qualification, VolunteerQualification
from ..models.common import utc_now
from ..security import APIError
from .scheduling_inputs import lock_inputs
from .roster import validate_record
from .notification_delivery import valid_email

FIELDS=['name','first_name','last_name','email','phone','qualifications','preferred_roles','notes']
MAX_FILE=512*1024
MAX_ROWS=500
MAX_COLUMNS=40
HEADER_ALIASES={
    'name':('full name','name'),
    'first_name':('first name','first','given name'),
    'last_name':('last name','last','surname','family name'),
    'email':('email address','email'),
    'phone':('phone number','phone','telephone'),
    'qualifications':('qualifications',),
    'preferred_roles':('preferred roles','roles'),
    'notes':('notes',),
}


def suggest_mapping(headers):
    """Suggest exact normalized aliases; unknown response columns stay ignored."""
    normalize=lambda value:re.sub(r'[^a-z]','',value.casefold())
    columns={normalize(header):index for index,header in reversed(list(enumerate(headers)))}
    mapping={}
    for field,aliases in HEADER_ALIASES.items():
        for alias in aliases:
            index=columns.get(normalize(alias))
            if index is not None and index not in mapping.values():
                mapping[field]=index
                break
    # Prefer the full-name column rather than suggesting an invalid combination.
    if 'name' in mapping:
        mapping.pop('first_name',None);mapping.pop('last_name',None)
    return mapping


def invalid(message): raise APIError(422,'import_validation',message)


def parse_file(payload):
    if not isinstance(payload,dict) or set(payload)!={'filename','content_base64'}: invalid('Choose a CSV or XLSX file.')
    filename=payload['filename']; encoded=payload['content_base64']
    if not isinstance(filename,str) or len(filename)>200 or not isinstance(encoded,str) or len(encoded)>MAX_FILE*4//3+8: invalid('Files must be no larger than 512 KiB.')
    try: content=base64.b64decode(encoded,validate=True)
    except (ValueError,binascii.Error): invalid('The uploaded file is malformed.')
    if not content or len(content)>MAX_FILE: invalid('Choose a nonempty file no larger than 512 KiB.')
    suffix=PurePath(filename).suffix.lower()
    records=[]
    parsed_characters=0
    def append_record(values):
        nonlocal parsed_characters
        parsed_characters+=sum(len(value) for value in values)
        if parsed_characters>2*1024*1024: invalid('Expanded spreadsheet cell text exceeds the 2 million character safety limit.')
        if any(len(value)>5000 for value in values): invalid('Each cell must contain at most 5000 characters.')
        records.append(values)
        if len(records)>MAX_ROWS+1: invalid('Use at most 500 data rows per import.')
    try:
        if suffix=='.csv':
            text=content.decode('utf-8-sig')
            if '\x00' in text: invalid('CSV must use UTF-8 text without null characters.')
            csv.field_size_limit(20000)
            reader=csv.reader(io.StringIO(text,newline=''),strict=True)
            for row in reader:
                append_record(row)
        elif suffix=='.xlsx':
            with zipfile.ZipFile(io.BytesIO(content)) as archive:
                entries=archive.infolist()
                if len(entries)>200 or sum(i.file_size for i in entries)>8*1024*1024 or len({i.filename for i in entries})!=len(entries): invalid('XLSX archive exceeds safe size limits or has duplicate parts.')
                if any(i.flag_bits&1 or i.file_size>2*1024*1024 or (i.file_size>1024 and i.file_size/max(1,i.compress_size)>100) or '..' in PurePath(i.filename).parts or i.filename.startswith('/') for i in entries): invalid('XLSX archive contains unsafe or excessively compressed parts.')
                # Bound sparse coordinates before openpyxl can allocate a huge row.
                for part in entries:
                    if part.filename.startswith('xl/worksheets/') and part.filename.endswith('.xml'):
                        with archive.open(part) as stream:
                            for _, element in iterparse(stream,events=('end',)):
                                if element.tag.rsplit('}',1)[-1]=='c':
                                    match=re.fullmatch(r'([A-Z]{1,3})([1-9][0-9]{0,6})',element.attrib.get('r',''))
                                    if not match: invalid('XLSX contains invalid cell coordinates.')
                                    column=0
                                    for char in match[1]:column=column*26+ord(char)-64
                                    if column>MAX_COLUMNS or int(match[2])>MAX_ROWS+1: invalid('XLSX coordinates exceed 500 data rows or 40 columns.')
                                element.clear()
                if any('vbaproject' in i.filename.lower() or 'externallinks/' in i.filename.lower() for i in entries): invalid('Macros and external workbook links are not supported.')
            workbook=load_workbook(io.BytesIO(content),read_only=True,data_only=False,keep_links=False)
            try:
                sheet=workbook.active
                if sheet is None: invalid('The workbook has no worksheet.')
                # Do not trust dimensions supplied by the archive.
                sheet.reset_dimensions()
                for row in sheet.iter_rows():
                    if len(row)>MAX_COLUMNS: invalid('Use at most 40 columns.')
                    if any(c.data_type=='f' for c in row): invalid('Remove spreadsheet formulas before importing. Only literal values are supported.')
                    append_record(['' if c.value is None else str(c.value) for c in row])
            finally: workbook.close()
        else: invalid('Supported formats are CSV and XLSX. Save older spreadsheets as XLSX or CSV.')
    except APIError: raise
    except Exception: invalid('The file could not be read. Use a valid UTF-8 CSV or XLSX workbook.')
    records=[row for row in records if any(str(v).strip() for v in row)]
    if len(records)<2: invalid('Include a header row and at least one volunteer.')
    headers=[str(v).strip() for v in records[0]]
    if len(headers)>MAX_COLUMNS or any(not h or len(h)>100 for h in headers) or len(set(h.casefold() for h in headers))!=len(headers): invalid('Use up to 40 unique, nonempty column headers (100 characters each).')
    if any(len(row)>len(headers) for row in records[1:]): invalid('A row has more values than the header. Check the file columns.')
    rows=[row+['']*(len(headers)-len(row)) for row in records[1:]]
    if any(len(v)>5000 for row in rows for v in row): invalid('Each cell must contain at most 5000 characters.')
    return headers,rows


def upload(org,actor,payload):
    headers,records=parse_file(payload)
    try:
        # Bounded retention: discard expired/completed personal source files after 24h.
        db.session.execute(db.delete(ImportBatch).where(ImportBatch.organization_id==org,ImportBatch.expires_at<utc_now()))
        pending=db.session.scalar(db.select(db.func.count()).select_from(ImportBatch).where(ImportBatch.organization_id==org))
        if pending>=20: invalid('This organization has 20 recent import previews. Wait for older previews to expire.')
        row=ImportBatch(organization_id=org,created_by_user_id=actor,headers=headers,records=records,expires_at=utc_now()+timedelta(days=1))
        db.session.add(row);db.session.commit();return row
    except Exception:db.session.rollback();raise


def batch(org,identity):
    row=db.session.scalar(db.select(ImportBatch).where(ImportBatch.organization_id==org,ImportBatch.id==identity))
    if row is None: raise APIError(404,'not_found','Resource not found.')
    if row.expires_at<=utc_now(): invalid('This import preview expired. Upload the file again.')
    return row


def roster(org):
    # Contact matches warn, they never infer identity or household membership.
    return [(v.id,v.name,v.email,v.phone) for v in db.session.scalars(db.select(VolunteerProfile).where(VolunteerProfile.organization_id==org))] + [(v.id,v.name,v.email,v.phone) for v in db.session.scalars(db.select(ContactAccount).where(ContactAccount.organization_id==org))]


def digest(value): return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False).encode()).hexdigest()


def validate_rows(row,mapping,existing):
    if not isinstance(mapping,dict) or not mapping or mapping.keys()-set(FIELDS) or any(type(v) is not int or not 0<=v<len(row.headers) for v in mapping.values()) or len(set(mapping.values()))!=len(mapping): invalid('Map each supported field to a distinct existing column.')
    if 'name' not in mapping and not {'first_name','last_name'}<=mapping.keys(): invalid('Map Full name, or both First name and Last name.')
    if 'name' in mapping and ('first_name' in mapping or 'last_name' in mapping): invalid('Choose Full name or First name and Last name, rather than both.')
    result=[];seen=list(existing)
    for index,raw in enumerate(row.records):
        fields={k:raw[v].strip() for k,v in mapping.items()};errors=[]
        name=fields.get('name') or ' '.join(fields.get(k,'') for k in ['first_name','last_name']).strip()
        values={'name':name,'email':fields.get('email') or None,'phone':fields.get('phone') or None}
        try: values=validate_record('volunteers',values)
        except APIError as e: errors.extend(f'{k}: {v}' for k,v in (e.fields or {}).items())
        if values.get('email') and not valid_email(values['email']): errors.append('email: Enter a valid email address.')
        if any(any(ord(c)<32 and c not in '\t\n\r' for c in v) for v in fields.values()): errors.append('Remove control characters.')
        if any(v.lstrip().startswith(('=','+','-','@')) for k,v in fields.items() if k!='phone'): errors.append('Remove formula-like cell values before importing.')
        # CSV quoting/column boundaries have already been handled by csv.reader.
        # Split only the two checkbox fields, never names, notes or raw CSV rows.
        tags=lambda key:list(dict.fromkeys(t.strip() for t in re.split(r'[,;]',fields.get(key,'')) if t.strip()))
        qualifications=tags('qualifications');preferred=tags('preferred_roles')
        if any(len(v)>200 for v in qualifications+preferred) or len(qualifications)>30 or len(preferred)>30: errors.append('Use up to 30 qualifications/preferred roles, each at most 200 characters, separated by commas or semicolons.')
        duplicate=[]
        for identity,other_name,email,phone in seen:
            matching=[]
            if name.casefold()==other_name.casefold(): matching.append('name')
            if values.get('email') and email and values['email'].casefold()==email.casefold():matching.append('email')
            if values.get('phone') and phone and ''.join(c for c in values['phone'] if c.isdigit())==''.join(c for c in phone if c.isdigit()):matching.append('phone')
            if matching: duplicate.append({'reference':identity,'fields':matching})
        seen.append((f'file row {index+2}',name,values.get('email'),values.get('phone')))
        result.append({'row':index+2,'values':{**values,'qualifications':qualifications,'preferred_roles':preferred,'notes':fields.get('notes') or None},'errors':errors,'duplicates':duplicate[:20]})
    return result


def preview(org,identity,payload):
    if not isinstance(payload,dict) or set(payload)!={'mapping'}: invalid('Provide a column mapping.')
    try:
        lock_inputs(org);row=batch(org,identity)
        if row.completed_at: invalid('This import is complete. Upload another file to create more records.')
        existing=roster(org);records=validate_rows(row,payload['mapping'],existing)
        row.preview={'rows':records,'roster_hash':digest(existing)};row.preview_hash=digest(row.preview)
        db.session.commit();return row
    except Exception:db.session.rollback();raise


def confirm(org,identity,payload):
    required={'preview_hash','include_rows','acknowledge_duplicates','confirm_qualifications'}
    if not isinstance(payload,dict) or not required<=set(payload) or set(payload)-required-{'initialize_availability'}: invalid('Review the preview and explicitly confirm selected rows.')
    if type(payload.get('initialize_availability',False)) is not bool: invalid('Choose whether to initialize availability.')
    try:
        lock_inputs(org);row=batch(org,identity)
        if row.completed_at:
            if row.summary.get('confirmation_hash')!=digest(payload): raise APIError(409,'import_complete','This batch was already imported with a different selection.')
            db.session.commit();return row.summary
        if not row.preview or row.preview_hash!=payload['preview_hash']: raise APIError(409,'preview_changed','Preview this mapping again before confirming.')
        if row.preview['roster_hash']!=digest(roster(org)): raise APIError(409,'roster_changed','The roster changed. Preview again to review current duplicate warnings.')
        included=payload['include_rows']
        available={r['row']:r for r in row.preview['rows']}
        if not isinstance(included,list) or not included or any(type(i) is not int or i not in available for i in included) or len(set(included))!=len(included): invalid('Select distinct rows shown in this preview.')
        selected=[available[i] for i in included]
        if any(r['errors'] for r in selected): invalid('Correct invalid rows in the source file, or exclude them before confirming.')
        if any(r['duplicates'] for r in selected) and payload['acknowledge_duplicates'] is not True: invalid('Confirm keeping possible duplicates as separate profiles, or exclude those rows.')
        if any(r['values']['qualifications'] for r in selected) and payload['confirm_qualifications'] is not True: invalid('Confirm that you reviewed the qualifications as accurate before importing them.')
        qualification_map={q.normalized_name:q for q in db.session.scalars(db.select(Qualification).where(Qualification.organization_id==org))}
        ids=[]
        for record in selected:
            values=dict(record['values']);qualifications=values.pop('qualifications')
            volunteer=VolunteerProfile(organization_id=org,email_notifications=False,sms_notifications=False,**values)
            db.session.add(volunteer);db.session.flush();ids.append(volunteer.id)
            if payload.get('initialize_availability',False):
                from .readiness import initialize_full_availability
                initialize_full_availability(org,volunteer.id)
            for name in qualifications:
                normalized=name.casefold()
                if normalized not in qualification_map:
                    q=Qualification(organization_id=org,name=name,normalized_name=normalized)
                    db.session.add(q);db.session.flush();qualification_map[normalized]=q
                db.session.add(VolunteerQualification(organization_id=org,volunteer_id=volunteer.id,qualification_id=qualification_map[normalized].id))
        row.summary={'imported':len(ids),'excluded':len(available)-len(ids),'volunteer_ids':ids,'confirmation_hash':digest(payload)}
        row.completed_at=utc_now();row.records=[];row.preview=None
        db.session.commit();return row.summary
    except Exception:db.session.rollback();raise
