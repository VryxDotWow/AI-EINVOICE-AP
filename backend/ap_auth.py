from __future__ import annotations
from functools import wraps
from flask import session, jsonify, request
from werkzeug.security import generate_password_hash, check_password_hash
from backend.ap_db import get_connection

VALID_CLASSES = {'AP','PAID_CASH','PAID_CREDIT_CARD','PAID_DEBIT_CARD','PAID_BANK_TRANSFER','PAID_CHEQUE','NEEDS_VERIFICATION'}

def current_user():
    return session.get('vryx_user')

def require_user(min_level=1, admin=False):
    def deco(fn):
        @wraps(fn)
        def wrapped(*args, **kwargs):
            u=current_user()
            if not u: return jsonify({'error':'Authentication required'}),401
            if int(u['user_level']) < min_level: return jsonify({'error':'Insufficient user level'}),403
            if admin and not u.get('is_admin'): return jsonify({'error':'Administrator permission required'}),403
            return fn(*args, **kwargs)
        return wrapped
    return deco

def setup_status():
    with get_connection() as c:
        n=c.execute('SELECT COUNT(*) AS n FROM public.AP_APP_USERS').fetchone()['n']
    return {'setup_required': int(n)==0}

def bootstrap_owner(data):
    if not setup_status()['setup_required']: raise ValueError('Initial system-owner setup is already complete.')
    username=str(data.get('username','')).strip().lower(); display=str(data.get('display_name','')).strip(); password=str(data.get('password',''))
    if len(username)<3 or len(display)<2 or len(password)<12: raise ValueError('Provide a username, display name, and password of at least 12 characters.')
    with get_connection() as c:
        row=c.execute("INSERT INTO public.AP_APP_USERS(username,display_name,password_hash,user_level,is_admin,is_system_owner) VALUES(%s,%s,%s,3,TRUE,TRUE) RETURNING user_id,username,display_name,user_level,is_admin,is_system_owner",(username,display,generate_password_hash(password))).fetchone()
    return dict(row)

def login(data):
    username=str(data.get('username','')).strip().lower(); password=str(data.get('password',''))
    with get_connection() as c:
        row=c.execute('SELECT user_id,username,display_name,password_hash,user_level,is_admin,is_system_owner,is_active FROM public.AP_APP_USERS WHERE username=%s',(username,)).fetchone()
    if not row or not row['is_active'] or not check_password_hash(row['password_hash'],password): raise ValueError('Invalid credentials or inactive account.')
    user={k:row[k] for k in ('user_id','username','display_name','user_level','is_admin','is_system_owner')}
    session['vryx_user']=user
    return user

def create_user(data, actor):
    username=str(data.get('username','')).strip().lower(); display=str(data.get('display_name','')).strip(); password=str(data.get('password','')); level=int(data.get('user_level',0)); admin=bool(data.get('is_admin',False))
    if not username or len(display)<2 or len(password)<12 or level not in (1,2,3): raise ValueError('Username, display name, valid level and password of at least 12 characters are required.')
    if admin and level!=3: raise ValueError('Administrator accounts must be Level 3.')
    with get_connection() as c:
        row=c.execute('INSERT INTO public.AP_APP_USERS(username,display_name,password_hash,user_level,is_admin) VALUES(%s,%s,%s,%s,%s) RETURNING user_id,username,display_name,user_level,is_admin,is_active',(username,display,generate_password_hash(password),level,admin)).fetchone()
    return dict(row)

def list_users():
    with get_connection() as c:
        return [dict(r) for r in c.execute('SELECT user_id,username,display_name,user_level,is_admin,is_system_owner,is_active,created_at FROM public.AP_APP_USERS ORDER BY user_level DESC,username').fetchall()]

def set_classification(intake_id, data, actor):
    new=str(data.get('classification','')).upper()
    if new not in VALID_CLASSES: raise ValueError('Unsupported classification.')
    with get_connection() as c:
        row=c.execute('SELECT intake_id,user_classification,ai_classification FROM public.AP_UPLOAD_INTAKE_QUEUE WHERE intake_id=%s FOR UPDATE',(str(intake_id),)).fetchone()
        if not row: raise ValueError('Staged document not found.')
        old=row['user_classification'] or row['ai_classification']
        # L1 can classify in first stage; changing an existing classification requires L2+.
        if old and old != new and int(actor['user_level']) < 2: raise ValueError('Level 2 authorization is required to change an existing classification.')
        c.execute("UPDATE public.AP_UPLOAD_INTAKE_QUEUE SET user_classification=%s,classification_status='CONFIRMED',classification_changed_by=%s,classification_changed_at=NOW() WHERE intake_id=%s",(new,actor['user_id'],str(intake_id)))
        c.execute("INSERT INTO public.AP_CLASSIFICATION_AUDIT(intake_id,old_classification,new_classification,changed_by,changed_by_username,changed_by_level,action_type,reason) VALUES(%s,%s,%s,%s,%s,%s,'CLASSIFICATION_SET',%s)",(str(intake_id),old,new,actor['user_id'],actor['username'],actor['user_level'],str(data.get('reason',''))))
    return {'intake_id':str(intake_id),'old_classification':old,'new_classification':new,'changed_by':actor['username'],'changed_by_level':actor['user_level']}


def update_user(user_id, data, actor):
    level=int(data.get('user_level',0)); admin=bool(data.get('is_admin',False)); active=bool(data.get('is_active',True))
    display=str(data.get('display_name','')).strip()
    if level not in (1,2,3) or len(display)<2: raise ValueError('Valid display name and user level 1-3 are required.')
    with get_connection() as c:
        target=c.execute('SELECT user_id,is_system_owner,is_admin FROM public.AP_APP_USERS WHERE user_id=%s FOR UPDATE',(int(user_id),)).fetchone()
        if not target: raise ValueError('User not found.')
        if target['is_system_owner'] and not actor.get('is_system_owner'): raise ValueError('Only the System Owner can modify the System Owner account.')
        if target['is_system_owner'] and (not admin or level!=3 or not active): raise ValueError('System Owner must remain active, Level 3 and administrator.')
        if admin and level!=3: raise ValueError('Administrators must be Level 3.')
        if target['is_admin'] and not actor.get('is_system_owner') and int(target['user_id'])!=int(actor['user_id']): raise ValueError('Only the System Owner can modify another administrator.')
        row=c.execute('UPDATE public.AP_APP_USERS SET display_name=%s,user_level=%s,is_admin=%s,is_active=%s,updated_at=NOW() WHERE user_id=%s RETURNING user_id,username,display_name,user_level,is_admin,is_system_owner,is_active,created_at',(display,level,admin,active,int(user_id))).fetchone()
        return dict(row)

def reset_user_password(user_id, password, actor):
    if len(str(password))<12: raise ValueError('Password must contain at least 12 characters.')
    with get_connection() as c:
        target=c.execute('SELECT user_id,is_system_owner,is_admin FROM public.AP_APP_USERS WHERE user_id=%s FOR UPDATE',(int(user_id),)).fetchone()
        if not target: raise ValueError('User not found.')
        if target['is_system_owner'] and not actor.get('is_system_owner'): raise ValueError('Only the System Owner can reset the System Owner password.')
        if target['is_admin'] and not actor.get('is_system_owner'): raise ValueError('Only the System Owner can reset an administrator password.')
        c.execute('UPDATE public.AP_APP_USERS SET password_hash=%s,updated_at=NOW() WHERE user_id=%s',(generate_password_hash(password),int(user_id)))
    return {'user_id':int(user_id),'password_reset':True}
