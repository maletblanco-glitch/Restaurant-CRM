import os
import io
import base64
import smtplib
from email.mime.text import MIMEText
from email.mime.multipart import MIMEMultipart
from datetime import datetime, date
from flask import Flask, render_template, request, redirect, url_for, flash, jsonify, send_file
from flask_sqlalchemy import SQLAlchemy
from dotenv import load_dotenv

load_dotenv()

app = Flask(__name__)
app.config['SECRET_KEY'] = os.getenv('SECRET_KEY', 'dev-secret-key-cambiar-en-produccion')
app.config['SQLALCHEMY_DATABASE_URI'] = os.getenv('DATABASE_URL', 'sqlite:///restaurant.db')
app.config['SQLALCHEMY_TRACK_MODIFICATIONS'] = False

db = SQLAlchemy(app)

# ─────────────────────────────────────────────
# MODELOS
# ─────────────────────────────────────────────

class Cliente(db.Model):
    __tablename__ = 'clientes'
    id = db.Column(db.Integer, primary_key=True)
    nombre = db.Column(db.String(100), nullable=False)
    telefono = db.Column(db.String(20))
    email = db.Column(db.String(120))
    cumpleanos = db.Column(db.String(10))          # formato YYYY-MM-DD
    alergias = db.Column(db.Text)
    platos_favoritos = db.Column(db.Text)
    fecha_registro = db.Column(db.String(20), default=lambda: datetime.now().strftime('%Y-%m-%d'))
    ultima_visita = db.Column(db.String(20))
    acepta_promociones = db.Column(db.Boolean, default=True)
    notas = db.Column(db.Text)
    visitas = db.relationship('Visita', backref='cliente', lazy=True, cascade='all, delete-orphan')
    envios = db.relationship('EnvioPromocion', backref='cliente', lazy=True, cascade='all, delete-orphan')

    def cumple_hoy(self):
        if not self.cumpleanos:
            return False
        try:
            hoy = date.today()
            cumple = datetime.strptime(self.cumpleanos, '%Y-%m-%d').date()
            return cumple.month == hoy.month and cumple.day == hoy.day
        except Exception:
            return False

    def to_dict(self):
        return {
            'id': self.id,
            'nombre': self.nombre,
            'telefono': self.telefono,
            'email': self.email,
            'cumpleanos': self.cumpleanos,
            'alergias': self.alergias,
            'platos_favoritos': self.platos_favoritos,
            'fecha_registro': self.fecha_registro,
            'ultima_visita': self.ultima_visita,
            'acepta_promociones': self.acepta_promociones,
        }


class Visita(db.Model):
    __tablename__ = 'visitas'
    id = db.Column(db.Integer, primary_key=True)
    cliente_id = db.Column(db.Integer, db.ForeignKey('clientes.id'), nullable=False)
    fecha = db.Column(db.String(20), default=lambda: datetime.now().strftime('%Y-%m-%d %H:%M'))


class Promocion(db.Model):
    __tablename__ = 'promociones'
    id = db.Column(db.Integer, primary_key=True)
    titulo = db.Column(db.String(200), nullable=False)
    mensaje = db.Column(db.Text, nullable=False)
    canal = db.Column(db.String(20), nullable=False)   # email | sms | whatsapp
    fecha_envio = db.Column(db.String(20), default=lambda: datetime.now().strftime('%Y-%m-%d %H:%M'))
    total_destinatarios = db.Column(db.Integer, default=0)
    exitosos = db.Column(db.Integer, default=0)
    envios = db.relationship('EnvioPromocion', backref='promocion', lazy=True, cascade='all, delete-orphan')


class EnvioPromocion(db.Model):
    __tablename__ = 'envios_promocion'
    id = db.Column(db.Integer, primary_key=True)
    promocion_id = db.Column(db.Integer, db.ForeignKey('promociones.id'), nullable=False)
    cliente_id = db.Column(db.Integer, db.ForeignKey('clientes.id'), nullable=False)
    estado = db.Column(db.String(20), default='pendiente')  # enviado | error
    error_msg = db.Column(db.Text)


# ─────────────────────────────────────────────
# SERVICIOS DE ENVÍO
# ─────────────────────────────────────────────

def enviar_email(destinatario_email, asunto, mensaje):
    mail_server = os.getenv('MAIL_SERVER', 'smtp.gmail.com')
    mail_port = int(os.getenv('MAIL_PORT', 587))
    mail_user = os.getenv('MAIL_USERNAME')
    mail_pass = os.getenv('MAIL_PASSWORD')
    mail_from = os.getenv('MAIL_DEFAULT_SENDER', mail_user)

    if not mail_user or not mail_pass:
        return False, 'Credenciales de email no configuradas en .env'

    try:
        msg = MIMEMultipart('alternative')
        msg['Subject'] = asunto
        msg['From'] = mail_from
        msg['To'] = destinatario_email
        html = f"""
        <html><body style="font-family:Arial,sans-serif;max-width:600px;margin:auto;padding:20px;">
          <div style="background:#1a1a2e;color:white;padding:20px;border-radius:8px 8px 0 0;text-align:center;">
            <h2 style="margin:0;">🍽️ Restaurante</h2>
          </div>
          <div style="background:#f9f9f9;padding:20px;border-radius:0 0 8px 8px;border:1px solid #ddd;">
            <p style="white-space:pre-line;">{mensaje}</p>
          </div>
        </body></html>
        """
        msg.attach(MIMEText(html, 'html'))
        with smtplib.SMTP(mail_server, mail_port) as server:
            server.starttls()
            server.login(mail_user, mail_pass)
            server.sendmail(mail_from, destinatario_email, msg.as_string())
        return True, 'OK'
    except Exception as e:
        return False, str(e)


def enviar_sms(telefono, mensaje):
    try:
        from twilio.rest import Client
        account_sid = os.getenv('TWILIO_ACCOUNT_SID')
        auth_token = os.getenv('TWILIO_AUTH_TOKEN')
        from_number = os.getenv('TWILIO_PHONE_NUMBER')
        if not account_sid or not auth_token or not from_number:
            return False, 'Credenciales de Twilio no configuradas en .env'
        client = Client(account_sid, auth_token)
        client.messages.create(body=mensaje, from_=from_number, to=telefono)
        return True, 'OK'
    except Exception as e:
        return False, str(e)


def enviar_whatsapp(telefono, mensaje):
    try:
        from twilio.rest import Client
        account_sid = os.getenv('TWILIO_ACCOUNT_SID')
        auth_token = os.getenv('TWILIO_AUTH_TOKEN')
        from_number = os.getenv('TWILIO_WHATSAPP_NUMBER', 'whatsapp:+14155238886')
        if not account_sid or not auth_token:
            return False, 'Credenciales de Twilio no configuradas en .env'
        client = Client(account_sid, auth_token)
        to_number = f'whatsapp:{telefono}' if not telefono.startswith('whatsapp:') else telefono
        client.messages.create(body=mensaje, from_=from_number, to=to_number)
        return True, 'OK'
    except Exception as e:
        return False, str(e)


# ─────────────────────────────────────────────
# RUTAS PÚBLICAS
# ─────────────────────────────────────────────

@app.route('/')
def index():
    return redirect(url_for('admin_dashboard'))


@app.route('/registro', methods=['GET', 'POST'])
def registro():
    if request.method == 'POST':
        nombre = request.form.get('nombre', '').strip()
        if not nombre:
            flash('El nombre es requerido.', 'error')
            return render_template('registro.html')

        cliente = Cliente(
            nombre=nombre,
            telefono=request.form.get('telefono', '').strip(),
            email=request.form.get('email', '').strip(),
            cumpleanos=request.form.get('cumpleanos', '').strip() or None,
            alergias=request.form.get('alergias', '').strip(),
            platos_favoritos=request.form.get('platos_favoritos', '').strip(),
            ultima_visita=datetime.now().strftime('%Y-%m-%d'),
            acepta_promociones='acepta_promociones' in request.form,
        )
        db.session.add(cliente)
        db.session.flush()

        visita = Visita(cliente_id=cliente.id)
        db.session.add(visita)
        db.session.commit()

        return render_template('registro_exitoso.html', cliente=cliente)

    return render_template('registro.html')


# ─────────────────────────────────────────────
# ADMIN: DASHBOARD
# ─────────────────────────────────────────────

@app.route('/admin')
def admin_dashboard():
    total = Cliente.query.count()
    hoy = date.today()
    mes = hoy.month
    dia = hoy.day
    cumples = [c for c in Cliente.query.all() if c.cumple_hoy()]
    recientes = Cliente.query.order_by(Cliente.fecha_registro.desc()).limit(5).all()
    ultima_semana = Cliente.query.filter(
        Cliente.fecha_registro >= (hoy.replace(day=max(1, hoy.day - 7))).strftime('%Y-%m-%d')
    ).count()
    promo_count = Promocion.query.count()
    return render_template(
        'admin/dashboard.html',
        total=total,
        cumples=cumples,
        recientes=recientes,
        ultima_semana=ultima_semana,
        promo_count=promo_count,
    )


# ─────────────────────────────────────────────
# ADMIN: CLIENTES
# ─────────────────────────────────────────────

@app.route('/admin/clientes')
def admin_clientes():
    q = request.args.get('q', '').strip()
    query = Cliente.query
    if q:
        like = f'%{q}%'
        query = query.filter(
            db.or_(
                Cliente.nombre.ilike(like),
                Cliente.email.ilike(like),
                Cliente.telefono.ilike(like),
            )
        )
    clientes = query.order_by(Cliente.fecha_registro.desc()).all()
    return render_template('admin/clientes.html', clientes=clientes, q=q)


@app.route('/admin/clientes/<int:id>')
def admin_cliente_detalle(id):
    cliente = Cliente.query.get_or_404(id)
    visitas = Visita.query.filter_by(cliente_id=id).order_by(Visita.fecha.desc()).all()
    return render_template('admin/cliente_detalle.html', cliente=cliente, visitas=visitas)


@app.route('/admin/clientes/<int:id>/editar', methods=['GET', 'POST'])
def admin_cliente_editar(id):
    cliente = Cliente.query.get_or_404(id)
    if request.method == 'POST':
        cliente.nombre = request.form.get('nombre', '').strip()
        cliente.telefono = request.form.get('telefono', '').strip()
        cliente.email = request.form.get('email', '').strip()
        cliente.cumpleanos = request.form.get('cumpleanos', '').strip() or None
        cliente.alergias = request.form.get('alergias', '').strip()
        cliente.platos_favoritos = request.form.get('platos_favoritos', '').strip()
        cliente.notas = request.form.get('notas', '').strip()
        cliente.acepta_promociones = 'acepta_promociones' in request.form
        db.session.commit()
        flash('Cliente actualizado correctamente.', 'success')
        return redirect(url_for('admin_cliente_detalle', id=id))
    return render_template('admin/cliente_editar.html', cliente=cliente)


@app.route('/admin/clientes/<int:id>/eliminar', methods=['POST'])
def admin_cliente_eliminar(id):
    cliente = Cliente.query.get_or_404(id)
    db.session.delete(cliente)
    db.session.commit()
    flash('Cliente eliminado.', 'success')
    return redirect(url_for('admin_clientes'))


@app.route('/admin/clientes/<int:id>/visita', methods=['POST'])
def admin_registrar_visita(id):
    cliente = Cliente.query.get_or_404(id)
    visita = Visita(cliente_id=id)
    cliente.ultima_visita = datetime.now().strftime('%Y-%m-%d')
    db.session.add(visita)
    db.session.commit()
    flash('Visita registrada.', 'success')
    return redirect(url_for('admin_cliente_detalle', id=id))


# ─────────────────────────────────────────────
# ADMIN: PROMOCIONES
# ─────────────────────────────────────────────

@app.route('/admin/promociones')
def admin_promociones():
    promociones = Promocion.query.order_by(Promocion.fecha_envio.desc()).all()
    return render_template('admin/promociones.html', promociones=promociones)


@app.route('/admin/promociones/nueva', methods=['GET', 'POST'])
def admin_nueva_promocion():
    clientes = Cliente.query.filter_by(acepta_promociones=True).order_by(Cliente.nombre).all()

    if request.method == 'POST':
        titulo = request.form.get('titulo', '').strip()
        mensaje = request.form.get('mensaje', '').strip()
        canal = request.form.get('canal', '')
        destinatarios_ids = request.form.getlist('destinatarios')

        if not titulo or not mensaje or not canal or not destinatarios_ids:
            flash('Todos los campos son requeridos.', 'error')
            return render_template('admin/nueva_promocion.html', clientes=clientes)

        promo = Promocion(
            titulo=titulo,
            mensaje=mensaje,
            canal=canal,
            total_destinatarios=len(destinatarios_ids),
        )
        db.session.add(promo)
        db.session.flush()

        exitosos = 0
        for cid in destinatarios_ids:
            cliente = Cliente.query.get(int(cid))
            if not cliente:
                continue

            ok, err = False, 'Sin contacto'
            if canal == 'email' and cliente.email:
                ok, err = enviar_email(cliente.email, titulo, mensaje)
            elif canal == 'sms' and cliente.telefono:
                ok, err = enviar_sms(cliente.telefono, mensaje)
            elif canal == 'whatsapp' and cliente.telefono:
                ok, err = enviar_whatsapp(cliente.telefono, mensaje)
            else:
                err = f'Sin {canal} registrado'

            if ok:
                exitosos += 1
            envio = EnvioPromocion(
                promocion_id=promo.id,
                cliente_id=cliente.id,
                estado='enviado' if ok else 'error',
                error_msg=None if ok else err,
            )
            db.session.add(envio)

        promo.exitosos = exitosos
        db.session.commit()

        flash(f'Promoción enviada: {exitosos}/{len(destinatarios_ids)} mensajes exitosos.', 'success')
        return redirect(url_for('admin_promociones'))

    return render_template('admin/nueva_promocion.html', clientes=clientes)


@app.route('/admin/promociones/<int:id>')
def admin_promocion_detalle(id):
    promo = Promocion.query.get_or_404(id)
    envios = EnvioPromocion.query.filter_by(promocion_id=id).all()
    return render_template('admin/promocion_detalle.html', promo=promo, envios=envios)


# ─────────────────────────────────────────────
# ADMIN: QR CODE
# ─────────────────────────────────────────────

@app.route('/admin/qr')
def admin_qr():
    base_url = os.getenv('BASE_URL', request.host_url.rstrip('/'))
    registro_url = f"{base_url}/registro"
    return render_template('admin/qr.html', registro_url=registro_url)


@app.route('/admin/qr/imagen')
def admin_qr_imagen():
    import qrcode
    base_url = os.getenv('BASE_URL', request.host_url.rstrip('/'))
    registro_url = f"{base_url}/registro"
    qr = qrcode.QRCode(version=1, box_size=10, border=4)
    qr.add_data(registro_url)
    qr.make(fit=True)
    img = qr.make_image(fill_color='#1a1a2e', back_color='white')
    buf = io.BytesIO()
    img.save(buf, format='PNG')
    buf.seek(0)
    return send_file(buf, mimetype='image/png', download_name='qr-registro.png')


# ─────────────────────────────────────────────
# API JSON
# ─────────────────────────────────────────────

@app.route('/api/clientes', methods=['GET'])
def api_clientes():
    clientes = Cliente.query.order_by(Cliente.fecha_registro.desc()).all()
    return jsonify([c.to_dict() for c in clientes])


# ─────────────────────────────────────────────
# INIT
# ─────────────────────────────────────────────

with app.app_context():
    db.create_all()

if __name__ == '__main__':
    port = int(os.environ.get('PORT', 5001))
    app.run(debug=True, host='0.0.0.0', port=port)
