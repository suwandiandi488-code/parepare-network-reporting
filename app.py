
# -*- coding: utf-8 -*-
import os, sqlite3
from datetime import datetime, date
from flask import Flask, render_template, request, redirect, url_for, flash, session, send_file
from werkzeug.utils import secure_filename
import pandas as pd

APP_TITLE = 'Parepare Network Reporting'
UPLOAD_FOLDER = 'uploads'
ALLOWED_EXTENSIONS = {'png','jpg','jpeg','gif','pdf'}
BRANCH_ALLOWED = 'Parepare'

app = Flask(__name__)
app.secret_key = os.environ.get('APP_SECRET', 'change-this-secret')
app.config['UPLOAD_FOLDER'] = UPLOAD_FOLDER
DB_PATH = os.path.join(os.path.dirname(__file__), 'app.db')

def get_db():
    con = sqlite3.connect(DB_PATH)
    con.row_factory = sqlite3.Row
    return con

def init_db():
    con = get_db(); cur = con.cursor()
    cur.execute("CREATE TABLE IF NOT EXISTS users (id INTEGER PRIMARY KEY AUTOINCREMENT, name TEXT, email TEXT UNIQUE, branch TEXT, role TEXT, password TEXT);")
    cur.execute("CREATE TABLE IF NOT EXISTS reports (id INTEGER PRIMARY KEY AUTOINCREMENT, cluster TEXT NOT NULL, title TEXT, description TEXT, speedtest_path TEXT, gnet_path TEXT, location_path TEXT, latitude REAL, longitude REAL, status TEXT NOT NULL DEFAULT 'To Do', created_by INTEGER, created_at TEXT NOT NULL, updated_at TEXT);")
    cur.execute("CREATE TABLE IF NOT EXISTS responses (id INTEGER PRIMARY KEY AUTOINCREMENT, report_id INTEGER NOT NULL, status TEXT NOT NULL, notes TEXT, action_plan TEXT, estimate_finish TEXT, actual_finish TEXT, responder_id INTEGER, created_at TEXT NOT NULL);")
    con.commit(); con.close()

def seed_demo_users():
    con = get_db(); cur = con.cursor()
    users = [
        ('Mobile Branch Parepare','mobile@parepare.co.id','Parepare','reporter','mobile123'),
        ('Network Branch Parepare','network@parepare.co.id','Parepare','network','network123')
    ]
    for u in users:
        try: cur.execute('INSERT INTO users(name,email,branch,role,password) VALUES (?,?,?,?,?)', u)
        except sqlite3.IntegrityError: pass
    con.commit(); con.close()

@app.route('/login', methods=['GET','POST'])
def login():
    if request.method == 'POST':
        email = request.form.get('email','').strip(); password = request.form.get('password','')
        con = get_db(); cur = con.cursor(); cur.execute('SELECT * FROM users WHERE email=?', (email,)); u = cur.fetchone(); con.close()
        if not u: flash('Pengguna tidak ditemukan','error')
        elif (u['password'] or '') != password: flash('Password salah','error')
        elif (u['branch'] or '') != BRANCH_ALLOWED: flash('Akses ditolak: bukan pegawai organik Branch Parepare','error')
        else:
            session['user_id'] = u['id']; session['name'] = u['name']; session['role'] = u['role']
            return redirect(url_for('dashboard'))
    return render_template('login.html', app_title=APP_TITLE)

@app.route('/logout')
def logout(): session.clear(); return redirect(url_for('login'))

def login_required(fn):
    from functools import wraps
    @wraps(fn)
    def wrapper(*args, **kwargs):
        if 'user_id' not in session: return redirect(url_for('login'))
        return fn(*args, **kwargs)
    return wrapper

CLUSTERS = ['Pare Sidrap','Mamuju Majene','Luwu Palopo','Toraja']

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.',1)[1].lower() in ALLOWED_EXTENSIONS

@app.route('/')
@login_required
def dashboard():
    today = date.today()
    start_date = request.args.get('start_date', f"{today.year}-{str(today.month).zfill(2)}-01")
    end_date = request.args.get('end_date', f"{today.year}-{str(today.month).zfill(2)}-31")
    year = request.args.get('year', str(today.year))
    con = get_db(); cur = con.cursor(); cur.execute('SELECT * FROM reports')
    reports = [dict(r) for r in cur.fetchall()]; con.close()
    def in_range(r):
        try: d = datetime.fromisoformat(r['created_at']).date()
        except: return False
        sd = datetime.fromisoformat(start_date).date(); ed = datetime.fromisoformat(end_date).date()
        return sd <= d <= ed and d.year == int(year)
    reports_range = [r for r in reports if in_range(r)]
    summary = {c: {'To Do':0,'On Progress':0,'Done':0} for c in CLUSTERS}
    for r in reports_range:
        if r['cluster'] in summary:
            s = r['status'] if r['status'] in summary[r['cluster']] else 'To Do'
            summary[r['cluster']][s] += 1
    return render_template('dashboard.html', app_title=APP_TITLE, clusters=CLUSTERS, summary=summary, reports=reports_range, start_date=start_date, end_date=end_date, year=year)

@app.route('/reports')
@login_required
def reports_list():
    con = get_db(); cur = con.cursor()
    cur.execute('SELECT r.*, (SELECT name FROM users u WHERE u.id=r.created_by) as creator_name FROM reports r ORDER BY r.created_at DESC')
    rows = [dict(r) for r in cur.fetchall()]; con.close()
    return render_template('reports_list.html', app_title=APP_TITLE, rows=rows)

@app.route('/reports/new', methods=['GET','POST'])
@login_required
def report_new():
    if request.method == 'POST':
        cluster = request.form.get('cluster'); title = request.form.get('title'); description = request.form.get('description')
        latitude = request.form.get('latitude'); longitude = request.form.get('longitude')
        def save_file(field):
            f = request.files.get(field)
            if f and allowed_file(f.filename):
                name = secure_filename(f.filename); ts = datetime.now().strftime('%Y%m%d%H%M%S')
                dest = f"{ts}_{field}_{name}"; f.save(os.path.join(UPLOAD_FOLDER, dest)); return dest
            return None
        speedtest = save_file('speedtest'); gnet = save_file('gnet'); location_img = save_file('location_img')
        con = get_db(); cur = con.cursor()
        cur.execute(
            'INSERT INTO reports(cluster,title,description,speedtest_path,gnet_path,location_path,latitude,longitude,status,created_by,created_at) VALUES (?,?,?,?,?,?,?,?,?,?,?)',
            (cluster, title, description, speedtest, gnet, location_img, float(latitude) if latitude else None, float(longitude) if longitude else None, 'To Do', session['user_id'], datetime.now().isoformat())
        )
        con.commit(); con.close(); flash('Report berhasil dibuat','success')
        return redirect(url_for('reports_list'))
    return render_template('report_new.html', app_title=APP_TITLE, clusters=CLUSTERS)

@app.route('/reports/<int:rid>')
@login_required
def report_view(rid):
    con = get_db(); cur = con.cursor()
    cur.execute('SELECT r.*, (SELECT name FROM users u WHERE u.id=r.created_by) as creator_name FROM reports r WHERE r.id=?', (rid,))
    r = cur.fetchone()
    cur.execute('SELECT s.*, (SELECT name FROM users u WHERE u.id=s.responder_id) as responder_name FROM responses s WHERE s.report_id=? ORDER BY s.created_at DESC', (rid,))
    responses = [dict(x) for x in cur.fetchall()]; con.close()
    if not r: return redirect(url_for('reports_list'))
    return render_template('report_view.html', app_title=APP_TITLE, r=dict(r), responses=responses)

@app.route('/reports/<int:rid>/respond', methods=['POST'])
@login_required
def report_respond(rid):
    if session.get('role') not in ('network','admin'):
        flash('Akses terbatas untuk Network Branch Parepare','error'); return redirect(url_for('report_view', rid=rid))
    status = request.form.get('status'); notes = request.form.get('notes')
    action_plan = request.form.get('action_plan') if status=='On Progress' else None
    estimate_finish = request.form.get('estimate_finish') if status=='On Progress' else None
    actual_finish = request.form.get('actual_finish') if status=='Done' else None
    con = get_db(); cur = con.cursor()
    cur.execute('INSERT INTO responses(report_id,status,notes,action_plan,estimate_finish,actual_finish,responder_id,created_at) VALUES (?,?,?,?,?,?,?,?)', (rid, status, notes, action_plan, estimate_finish, actual_finish, session['user_id'], datetime.now().isoformat()))
    cur.execute('UPDATE reports SET status=?, updated_at=? WHERE id=?', (status, datetime.now().isoformat(), rid))
    con.commit(); con.close(); flash('Respon tersimpan','success')
    return redirect(url_for('report_view', rid=rid))

@app.route('/export_excel')
@login_required
def export_excel():
    start = request.args.get('start_date'); end = request.args.get('end_date')
    con = get_db(); df = pd.read_sql_query('SELECT * FROM reports', con); con.close()
    if start and end:
        df['created_at_dt'] = pd.to_datetime(df['created_at'])
        m = (df['created_at_dt'] >= pd.to_datetime(start)) & (df['created_at_dt'] <= pd.to_datetime(end))
        df = df.loc[m]
    pivot = df.pivot_table(index='cluster', columns='status', values='id', aggfunc='count', fill_value=0).reset_index()
    export = os.path.join(UPLOAD_FOLDER, f"summary_{datetime.now().strftime('%Y%m%d_%H%M%S')}.xlsx")
    with pd.ExcelWriter(export, engine='openpyxl') as w:
        df.drop(columns=['created_at_dt'], errors='ignore').to_excel(w, sheet_name='Reports', index=False)
        pivot.to_excel(w, sheet_name='Summary', index=False)
    return send_file(export, as_attachment=True)

@app.route('/uploads/<path:fname>')
@login_required
def serve_uploads(fname): return send_file(os.path.join(UPLOAD_FOLDER, fname))

if __name__=='__main__':
    if not os.path.exists(DB_PATH): init_db(); seed_demo_users()
    else: init_db()
    os.makedirs(UPLOAD_FOLDER, exist_ok=True)
    app.run(host='0.0.0.0', port=5000, debug=True)
