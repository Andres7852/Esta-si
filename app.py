import os, re
from datetime import datetime
from flask import Flask, render_template, request, redirect, url_for, flash, session, send_from_directory, send_file, abort
from werkzeug.utils import secure_filename
from werkzeug.security import generate_password_hash, check_password_hash
from sqlalchemy import create_engine, Column, Integer, String, DateTime, Text, Float, ForeignKey
from sqlalchemy.orm import sessionmaker, relationship, declarative_base
from docx import Document

BASE_DIR = os.path.abspath(os.path.dirname(__file__))
UPLOAD_FOLDER = os.path.join(BASE_DIR, 'static', 'uploads')
FORMATOS_FOLDER = os.path.join(BASE_DIR, 'formatos')
os.makedirs(UPLOAD_FOLDER, exist_ok=True)
os.makedirs(FORMATOS_FOLDER, exist_ok=True)

ALLOWED_EXT = {'pdf','doc','docx','png','jpg','jpeg'}

app = Flask(__name__)
app.secret_key = 'CAMBIA_esta_clave'


# --- DB ---
Base = declarative_base()
engine = create_engine('sqlite:///' + os.path.join(BASE_DIR, 'monitorias.db'), connect_args={'check_same_thread':False})
SessionLocal = sessionmaker(bind=engine)
db = SessionLocal()

class User(Base):
    __tablename__ = 'users'
    id = Column(Integer, primary_key=True)
    username = Column(String, unique=True, nullable=False)
    password = Column(String, nullable=False)
    role = Column(String, nullable=False)  # 'estudiante','profesor','decano'
    code = Column(String, nullable=True)
    created_at = Column(DateTime, default=datetime.utcnow)

class Monitoria(Base):
    __tablename__ = 'monitorias'
    id = Column(Integer, primary_key=True)
    profesor_id = Column(Integer, ForeignKey('users.id'))
    materia = Column(String)
    titulo = Column(String)
    descripcion = Column(Text)
    archivo_pdf = Column(String, nullable=True)  # uploaded PDF of filled form
    plantilla = Column(Text)
    estado = Column(String, default='pendiente')  # pendiente, aceptada, rechazada, activa, finalizada
    horas_programadas = Column(Float, default=0.0)
    horas_cumplidas = Column(Float, default=0.0)
    created_at = Column(DateTime, default=datetime.utcnow)
    profesor = relationship('User', foreign_keys=[profesor_id])

class Postulacion(Base):
    __tablename__ = 'postulaciones'
    id = Column(Integer, primary_key=True)
    monitoria_id = Column(Integer, ForeignKey('monitorias.id'))
    estudiante_id = Column(Integer, ForeignKey('users.id'))
    archivo_cedula = Column(String, nullable=True)
    archivo_hojadevida = Column(String, nullable=True)
    mensaje = Column(Text, nullable=True)
    estado = Column(String, default='enviada')  # enviada, aceptada, rechazada
    created_at = Column(DateTime, default=datetime.utcnow)
    estudiante = relationship('User', foreign_keys=[estudiante_id])
    monitoria = relationship('Monitoria', foreign_keys=[monitoria_id])

class Asistencia(Base):
    __tablename__ = 'asistencias'
    id = Column(Integer, primary_key=True)
    monitoria_id = Column(Integer, ForeignKey('monitorias.id'))
    monitor_id = Column(Integer, ForeignKey('users.id'))  # the student accepted as monitor
    archivo_lista = Column(String)
    horas_registradas = Column(Float, default=0.0)
    fecha = Column(DateTime, default=datetime.utcnow)

Base.metadata.create_all(engine)

MATERIAS = ['Calculo','Analisis Geometrico','Estructuras de Datos','Algebra y Trigonometria','Fundamentos de D. Software']

def allowed_file(filename):
    return '.' in filename and filename.rsplit('.',1)[1].lower() in ALLOWED_EXT

def save_file(f):
    if not f or f.filename=='': return None
    if not allowed_file(f.filename):
        return None
    filename = secure_filename(f"{datetime.utcnow().strftime('%Y%m%d%H%M%S%f')}_{f.filename}")
    path = os.path.join(UPLOAD_FOLDER, filename)
    f.save(path)
    return filename

def require_login(fn):
    def wrapper(*args, **kwargs):
        if 'user_id' not in session:
            return redirect(url_for('index'))
        return fn(*args, **kwargs)
    wrapper.__name__ = fn.__name__
    return wrapper

def current_user():
    uid = session.get('user_id')
    if not uid: return None
    return db.query(User).get(uid)

# --- Routes ---
@app.route('/')
def index():
    user = current_user()
    if user:
        if user.role=='decano': return redirect(url_for('decano_dashboard'))
        if user.role=='profesor': return redirect(url_for('profesor_dashboard'))
        return redirect(url_for('estudiante_dashboard'))
    return render_template('index.html', user=None)

@app.route('/register', methods=['POST'])
def register():
    username = request.form.get('username','').strip()
    password = request.form.get('password','').strip()
    role = request.form.get('role','estudiante')
    code = request.form.get('code','').strip()
    if not username or not password or role not in ('estudiante','profesor','decano'):
        flash('Completa todos los campos', 'danger'); return redirect(url_for('index'))
    if role in ('profesor','decano'):
        if not code or not re.fullmatch(r'[A-Za-z0-9]+', code):
            flash('Código alfanumérico requerido para profesor/decano', 'danger'); return redirect(url_for('index'))
    if db.query(User).filter_by(username=username).first():
        flash('Usuario en uso', 'danger'); return redirect(url_for('index'))
    hashed = generate_password_hash(password)
    u = User(username=username, password=hashed, role=role, code=code if role in ('profesor','decano') else None)
    db.add(u); db.commit()
    flash('Registrado correctamente, inicia sesión', 'success')
    return redirect(url_for('index'))

@app.route('/login', methods=['POST'])
def login():
    username = request.form.get('username','').strip()
    password = request.form.get('password','').strip()
    u = db.query(User).filter_by(username=username).first()
    if not u or not check_password_hash(u.password, password):
        flash('Credenciales incorrectas', 'danger'); return redirect(url_for('index'))
    session['user_id'] = u.id
    flash('Sesión iniciada', 'success')
    return redirect(url_for('index'))

@app.route('/logout')
def logout():
    session.clear(); flash('Sesión cerrada','info'); return redirect(url_for('index'))

# --- Profesor routes ---
@app.route('/profesor')
@require_login
def profesor_dashboard():
    u = current_user()
    if u.role!='profesor': flash('Acceso denegado','danger'); return redirect(url_for('index'))
    mis = db.query(Monitoria).filter_by(profesor_id=u.id).order_by(Monitoria.created_at.desc()).all()
    return render_template('profesor_dashboard.html', user=u, monitorias=mis, materias=MATERIAS)

@app.route('/profesor/formato/download')
@require_login
def descargar_formato():
    u = current_user()
    if u.role!='profesor': abort(403)
    # generate docx
    doc = Document()
    doc.add_heading('Formato de Solicitud de Monitoría', level=1)
    doc.add_paragraph('Profesor: _______________________________')
    doc.add_paragraph('Materia: _______________________________')
    doc.add_paragraph('Título: _______________________________')
    doc.add_paragraph('Justificación:')
    doc.add_paragraph('______________________________________________________________________')
    doc.add_paragraph('Duración (horas): __________')
    doc.add_paragraph('Horario propuesto: _______________________________')
    fname = f"formato_{u.id}.docx"
    path = os.path.join(FORMATOS_FOLDER, fname)
    doc.save(path)
    return send_file(path, as_attachment=True, download_name='formato_monitoria.docx')

@app.route('/profesor/crear', methods=['GET','POST'])
@require_login
def profesor_crear():
    u = current_user()
    if u.role!='profesor': flash('Acceso denegado','danger'); return redirect(url_for('index'))
    if request.method=='POST':
        materia = request.form.get('materia')
        titulo = request.form.get('titulo') or f"Monitoría - {materia}"
        descripcion = request.form.get('descripcion','')
        horas = float(request.form.get('horas') or 0)
        plantilla = request.form.get('plantilla','')
        archivo = request.files.get('archivo_pdf')
        if not archivo or archivo.filename=='':
            flash('Sube el PDF del formato rellenado','danger'); return redirect(url_for('profesor_crear'))
        if not archivo.filename.lower().endswith('.pdf'):
            flash('El archivo debe ser PDF','danger'); return redirect(url_for('profesor_crear'))
        fname = save_file(archivo)
        m = Monitoria(profesor_id=u.id, materia=materia, titulo=titulo, descripcion=descripcion, archivo_pdf=fname, plantilla=plantilla, horas_programadas=horas, estado='pendiente')
        db.add(m); db.commit()
        flash('Solicitud enviada al Decano','success')
        return redirect(url_for('profesor_dashboard'))
    plantilla_default = '[Nombre]\nObjetivos:\n- \nContenidos:\n- '
    return render_template('crear_solicitud.html', user=u, materias=MATERIAS, plantilla_default=plantilla_default)

@app.route('/monitoria/<int:mid>/postulantes')
@require_login
def ver_postulantes(mid):
    u = current_user()
    m = db.query(Monitoria).get(mid)
    if not m: flash('Monitoría no encontrada','danger'); return redirect(url_for('profesor_dashboard'))
    if u.role not in ('profesor','decano'): flash('Acceso denegado','danger'); return redirect(url_for('index'))
    if u.role=='profesor' and m.profesor_id!=u.id: flash('No eres propietario','danger'); return redirect(url_for('index'))
    postulaciones = db.query(Postulacion).filter_by(monitoria_id=mid).all()
    return render_template('postulaciones.html', user=u, m=m, postulaciones=postulaciones)

@app.route('/postulacion/<int:pid>/resolver', methods=['POST'])
@require_login
def resolver_postulacion(pid):
    u = current_user()
    p = db.query(Postulacion).get(pid)
    if not p: flash('Postulación no encontrada','danger'); return redirect(url_for('index'))
    m = p.monitoria
    if u.role=='profesor' and m.profesor_id!=u.id: flash('Acceso denegado','danger'); return redirect(url_for('index'))
    accion = request.form.get('accion')
    if accion=='aceptar':
        ya = db.query(Postulacion).filter_by(monitoria_id=m.id, estado='aceptada').first()
        if ya: flash('Ya hay un monitor aceptado','warning'); return redirect(url_for('ver_postulantes', mid=m.id))
        p.estado='aceptada'; m.estado='activa'; db.commit(); flash('Postulación aceptada','success')
    else:
        p.estado='rechazada'; db.commit(); flash('Postulación rechazada','info')
    return redirect(url_for('ver_postulantes', mid=m.id))

# --- Decano ---
@app.route('/decano')
@require_login
def decano_dashboard():
    u = current_user()
    if u.role!='decano': flash('Acceso denegado','danger'); return redirect(url_for('index'))
    monitorias_activas = db.query(Monitoria).filter(Monitoria.estado.in_(['aceptada','activa'])).all()
    solicitudes = db.query(Monitoria).filter_by(estado='pendiente').all()
    return render_template('decano_dashboard.html', user=u, monitorias=monitorias_activas, solicitudes=solicitudes)

@app.route('/decano/resolver/<int:mid>', methods=['POST'])
@require_login
def decano_resolver(mid):
    u = current_user()
    if u.role!='decano': flash('Acceso denegado','danger'); return redirect(url_for('index'))
    accion = request.form.get('accion')
    m = db.query(Monitoria).get(mid)
    if not m: flash('No encontrado','danger'); return redirect(url_for('decano_dashboard'))
    m.estado = 'aceptada' if accion=='aceptar' else 'rechazada'; db.commit(); flash('Acción realizada','success')
    return redirect(url_for('decano_dashboard'))

# --- Estudiante ---
@app.route('/estudiante')
@require_login
def estudiante_dashboard():
    u = current_user()
    if u.role!='estudiante': flash('Acceso denegado','danger'); return redirect(url_for('index'))
    monitorias = db.query(Monitoria).filter(Monitoria.estado.in_(['aceptada','activa'])).all()
    mis_post = db.query(Postulacion).filter_by(estudiante_id=u.id).all()
    return render_template('estudiante_dashboard.html', user=u, monitorias=monitorias, mis_post=mis_post)

@app.route('/monitoria/<int:mid>', methods=['GET','POST'])
@require_login
def ver_monitoria(mid):
    u = current_user()
    m = db.query(Monitoria).get(mid)
    if not m: flash('Monitoría no encontrada','danger'); return redirect(url_for('estudiante_dashboard'))
    if request.method=='POST':
        if u.role!='estudiante': flash('Solo estudiantes pueden postular','danger'); return redirect(url_for('ver_monitoria', mid=mid))
        ced = request.files.get('cedula'); hoja = request.files.get('hojadevida')
        if not ced or not hoja: flash('Sube cedula y hoja','danger'); return redirect(url_for('ver_monitoria', mid=mid))
        fced = save_file(ced); fhoja = save_file(hoja)
        p = Postulacion(monitoria_id=m.id, estudiante_id=u.id, archivo_cedula=fced, archivo_hojadevida=fhoja, mensaje=request.form.get('mensaje',''), estado='enviada')
        db.add(p); db.commit(); flash('Postulación enviada','success'); return redirect(url_for('estudiante_dashboard'))
    return render_template('ver_monitoria.html', user=u, m=m)

@app.route('/mis_monitorias', methods=['GET','POST'])
@require_login
def mis_monitorias():
    u = current_user()
    if u.role!='estudiante': flash('Acceso denegado','danger'); return redirect(url_for('index'))
    aceptadas = db.query(Postulacion).filter_by(estudiante_id=u.id, estado='aceptada').all()
    if request.method=='POST':
        monitoria_id = int(request.form.get('monitoria_id')); archivo = request.files.get('archivo_lista'); horas = float(request.form.get('horas') or 0)
        if not archivo: flash('Sube lista','danger'); return redirect(url_for('mis_monitorias'))
        fname = save_file(archivo); a = Asistencia(monitoria_id=monitoria_id, monitor_id=u.id, archivo_lista=fname, horas_registradas=horas); db.add(a)
        m = db.query(Monitoria).get(monitoria_id); m.horas_cumplidas = (m.horas_cumplidas or 0) + horas; db.commit(); flash('Lista subida','success'); return redirect(url_for('mis_monitorias'))
    return render_template('mis_monitorias.html', user=u, aceptadas=aceptadas)

# --- Upload serve ---
@app.route('/uploads/<path:filename>')
def uploaded_file(filename):
    return send_from_directory(UPLOAD_FOLDER, filename)

# --- ensure demo users ---
def ensure_demo():
    if db.query(User).filter_by(username='decano1').count()==0:
        db.add(User(username='decano1', password=generate_password_hash('admin'), role='decano', code='DECANO001'))
    if db.query(User).filter_by(username='profesor1').count()==0:
        db.add(User(username='profesor1', password=generate_password_hash('prof1'), role='profesor', code='PROF001'))
    if db.query(User).filter_by(username='estudiante1').count()==0:
        db.add(User(username='estudiante1', password=generate_password_hash('est1'), role='estudiante'))
    db.commit()

if __name__=='__main__':
    ensure_demo(); print('Iniciando app en http://127.0.0.1:5000'); app.run(debug=True)
