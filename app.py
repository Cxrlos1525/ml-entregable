from flask import Flask, render_template, request, jsonify, redirect, url_for, send_from_directory
import os
from werkzeug.utils import secure_filename
import mysql.connector
from mysql.connector import Error
import pandas as pd
import numpy as np
from sklearn.ensemble import RandomForestClassifier
from sklearn.model_selection import train_test_split
from sklearn.metrics import accuracy_score, classification_report
from sklearn.preprocessing import LabelEncoder
from datetime import datetime
import warnings
warnings.filterwarnings('ignore')

app = Flask(__name__)


#CONFIGURACION MYSQL
DB_CONFIG = {
    'host': 'localhost',
    'user': 'root',
    'password': 'Carlos15',        
    'database': 'municipalidad_db',
    'charset': 'utf8mb4'
}

UPLOAD_FOLDER = os.path.join(os.path.dirname(os.path.abspath(__file__)), 'uploads')
ALLOWED_EXTENSIONS = {'pdf', 'png', 'jpg', 'jpeg', 'doc', 'docx', 'xlsx'}
os.makedirs(UPLOAD_FOLDER, exist_ok=True)

def extension_permitida(filename):
    return '.' in filename and filename.rsplit('.', 1)[1].lower() in ALLOWED_EXTENSIONS

#variable global para el modelo entrenado
modelo_global = None
le_global = None
accuracy_global = 0.0


# BASE DE DATOS

def get_conn():
    conn = mysql.connector.connect(**DB_CONFIG)
    return conn


def inicializar_db():
    cfg_sin_db = {k: v for k, v in DB_CONFIG.items() if k != 'database'}
    conn = mysql.connector.connect(**cfg_sin_db)
    cursor = conn.cursor()
    cursor.execute("CREATE DATABASE IF NOT EXISTS municipalidad_db CHARACTER SET utf8mb4 COLLATE utf8mb4_unicode_ci")
    cursor.close()
    conn.close()

    conn = get_conn()
    cursor = conn.cursor()

    tablas = [
        """
        CREATE TABLE IF NOT EXISTS ciudadanos (
            id_ciudadano INT AUTO_INCREMENT PRIMARY KEY,
            dni VARCHAR(20) UNIQUE NOT NULL,
            nombre VARCHAR(100) NOT NULL,
            apellido VARCHAR(100) NOT NULL,
            telefono VARCHAR(20),
            email VARCHAR(100),
            fecha_registro DATE DEFAULT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS tipos_tramite (
            id_tipo INT AUTO_INCREMENT PRIMARY KEY,
            nombre_tramite VARCHAR(100) NOT NULL,
            descripcion TEXT,
            tiempo_esperado_dias INT,
            area_responsable VARCHAR(100)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS tramites (
            id_tramite INT AUTO_INCREMENT PRIMARY KEY,
            id_ciudadano INT NOT NULL,
            id_tipo INT NOT NULL,
            fecha_ingreso DATE NOT NULL,
            fecha_resolucion DATE,
            estado VARCHAR(20) DEFAULT 'pendiente',
            dias_espera INT DEFAULT 0,
            num_documentos INT DEFAULT 1,
            reclamos_previos INT DEFAULT 0,
            prioridad_predicha VARCHAR(20),
            notificado TINYINT DEFAULT 0,
            FOREIGN KEY (id_ciudadano) REFERENCES ciudadanos(id_ciudadano),
            FOREIGN KEY (id_tipo) REFERENCES tipos_tramite(id_tipo)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS notificaciones (
            id_notif INT AUTO_INCREMENT PRIMARY KEY,
            id_tramite INT NOT NULL,
            mensaje TEXT NOT NULL,
            fecha_envio DATETIME DEFAULT CURRENT_TIMESTAMP,
            canal VARCHAR(20) DEFAULT 'sistema',
            estado_envio VARCHAR(20) DEFAULT 'enviado',
            FOREIGN KEY (id_tramite) REFERENCES tramites(id_tramite)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS documentos (
            id_documento INT AUTO_INCREMENT PRIMARY KEY,
            id_tramite INT NOT NULL,
            nombre_archivo VARCHAR(200) NOT NULL,
            tipo_documento VARCHAR(100) NOT NULL,
            fecha_subida DATE DEFAULT NULL,
            tamanio_kb INT DEFAULT 0,
            FOREIGN KEY (id_tramite) REFERENCES tramites(id_tramite)
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS postulantes (
            id_postulante INT AUTO_INCREMENT PRIMARY KEY,
            dni VARCHAR(20) UNIQUE NOT NULL,
            nombre VARCHAR(100) NOT NULL,
            apellido VARCHAR(100) NOT NULL,
            edad INT NOT NULL,
            puesto VARCHAR(100) NOT NULL,
            anios_experiencia INT DEFAULT 0,
            nivel_educacion INT DEFAULT 1,
            tiene_certificados TINYINT DEFAULT 0,
            puntaje_entrevista INT DEFAULT 0,
            resultado_predicho VARCHAR(20),
            fecha_postulacion DATE DEFAULT NULL
        )
        """,
        """
        CREATE TABLE IF NOT EXISTS feedback (
            id_feedback INT AUTO_INCREMENT PRIMARY KEY,
            id_tramite INT NOT NULL,
            puntaje INT,
            comentario TEXT,
            fecha DATE DEFAULT NULL,
            FOREIGN KEY (id_tramite) REFERENCES tramites(id_tramite)
        )
        """
    ]

    for sql in tablas:
        cursor.execute(sql)

    conn.commit()

    cursor.execute("SELECT COUNT(*) FROM ciudadanos")
    cuenta = cursor.fetchone()[0]
    if cuenta == 0:
        _insertar_datos_demo(conn, cursor)

    cursor.close()
    conn.close()


def _insertar_datos_demo(conn, cursor):
    tipos = [
        ('Licencia de construccion', 'Permiso para obras en viviendas', 30, 'Obras Publicas'),
        ('Certificado de residencia', 'Constancia de domicilio', 3, 'Registro Civil'),
        ('Licencia de funcionamiento', 'Permiso para negocios', 15, 'Comercio'),
        ('Partida de nacimiento', 'Copia certificada de nacimiento', 2, 'Registro Civil'),
        ('Queja vecinal', 'Reporte de problemas en el vecindario', 7, 'Fiscalizacion'),
        ('Pago de impuesto predial', 'Declaracion y pago de predio', 1, 'Rentas'),
        ('Habilitacion urbana', 'Aprobacion de lotizacion', 60, 'Urbanismo'),
        ('Certificado de no adeudo', 'Constancia de pagos al dia', 2, 'Rentas'),
    ]
    for t in tipos:
        cursor.execute(
            "INSERT INTO tipos_tramite (nombre_tramite, descripcion, tiempo_esperado_dias, area_responsable) VALUES (%s,%s,%s,%s)",
            t
        )

    ciudadanos = [
        ('12345678', 'Juan', 'Quispe', '987654321', 'juan@gmail.com'),
        ('23456789', 'Maria', 'Condori', '976543210', 'maria@hotmail.com'),
        ('34567890', 'Pedro', 'Mamani', '965432109', None),
        ('45678901', 'Rosa', 'Huanca', '954321098', 'rosa@gmail.com'),
        ('56789012', 'Carlos', 'Flores', '943210987', 'carlos@yahoo.com'),
        ('67890123', 'Ana', 'Torres', '932109876', None),
        ('78901234', 'Luis', 'Vargas', '921098765', 'luis@gmail.com'),
        ('89012345', 'Elena', 'Ramos', '910987654', 'elena@gmail.com'),
        ('90123456', 'Jorge', 'Choque', '901876543', None),
        ('01234567', 'Lucia', 'Apaza', '890765432', 'lucia@hotmail.com'),
        ('11223344', 'Miguel', 'Soto', '879654321', None),
        ('22334455', 'Carmen', 'Llanos', '868543210', 'carmen@gmail.com'),
        ('33445566', 'Roberto', 'Paz', '857432109', None),
        ('44556677', 'Sandra', 'Cruz', '846321098', 'sandra@hotmail.com'),
        ('55667788', 'Felix', 'Yupanqui', '835210987', None),
    ]
    for c in ciudadanos:
        cursor.execute(
            "INSERT INTO ciudadanos (dni, nombre, apellido, telefono, email) VALUES (%s,%s,%s,%s,%s)",
            c
        )

    conn.commit()

    np.random.seed(42)
    meses = ['2024-01', '2024-02', '2024-03', '2024-04', '2024-05',
             '2024-06', '2024-07', '2024-08', '2024-09', '2024-10']

    for i in range(180):
        id_c = int(np.random.randint(1, 16))
        id_t = int(np.random.randint(1, 9))
        dias = int(np.random.randint(1, 65))
        docs = int(np.random.randint(1, 8))
        reclamos = int(np.random.randint(0, 4))
        mes = np.random.choice(meses)
        dia = int(np.random.randint(1, 28))
        fecha = f"{mes}-{dia:02d}"

        rand_v = np.random.random()
        if dias > 25 or reclamos >= 2 or rand_v < 0.35:
            prioridad = 'alta'
        elif dias > 8 or reclamos == 1 or id_t in [1, 3, 7] or rand_v < 0.70:
            prioridad = 'media'
        else:
            prioridad = 'baja'

        estados = ['resuelto', 'rechazado', 'en_proceso']
        pesos = [0.6, 0.2, 0.2]
        estado = np.random.choice(estados, p=pesos)

        cursor.execute('''
            INSERT INTO tramites
            (id_ciudadano, id_tipo, fecha_ingreso, estado, dias_espera,
             num_documentos, reclamos_previos, prioridad_predicha, notificado)
            VALUES (%s,%s,%s,%s,%s,%s,%s,%s,1)
        ''', (id_c, id_t, fecha, estado, dias, docs, reclamos, prioridad))

    # tramites pendientes nuevos
    for i in range(20):
        id_c = int(np.random.randint(1, 16))
        id_t = int(np.random.randint(1, 9))
        dias = int(np.random.randint(0, 45))
        docs = int(np.random.randint(1, 7))
        reclamos = int(np.random.randint(0, 3))
        cursor.execute('''
            INSERT INTO tramites
            (id_ciudadano, id_tipo, fecha_ingreso, estado, dias_espera,
             num_documentos, reclamos_previos, notificado)
            VALUES (%s,%s,CURDATE(),'pendiente',%s,%s,%s,0)
        ''', (id_c, id_t, dias, docs, reclamos))

    conn.commit()
    _insertar_docs_y_postulantes(conn, cursor)


def _insertar_docs_y_postulantes(conn, cursor):
    tipos_doc = ['DNI','Recibo de agua','Plano de construccion',
                 'Declaracion jurada','Titulo de propiedad',
                 'Boleta de pago','Certificado medico','Contrato']
    puestos = ['Tecnico administrativo','Asistente contable',
               'Inspector municipal','Secretaria','Chofer',
               'Ingeniero de obras','Informatico','Asesor legal']
    nombres = [
        ('Ricardo','Huanca'),('Patricia','Quispe'),('Marco','Condori'),
        ('Yesenia','Torres'),('Jhon','Mamani'),('Lidia','Flores'),
        ('Oscar','Vargas'),('Vanesa','Ramos'),('Edwin','Soto'),
        ('Karla','Cruz'),('Dante','Apaza'),('Miriam','Choque'),
        ('Renzo','Paz'),('Silvia','Llanos'),('Cesar','Yupanqui'),
        ('Nelly','Huanca'),('Boris','Quispe'),('Diana','Condori'),
        ('Walter','Torres'),('Roxana','Mamani'),
    ]
    np.random.seed(99)
    for id_tramite in range(1, 61):
        for _ in range(int(np.random.randint(1, 4))):
            tipo = np.random.choice(tipos_doc)
            nombre = tipo.lower().replace(' ', '_') + f'_{id_tramite}.pdf'
            cursor.execute(
                'INSERT INTO documentos (id_tramite, nombre_archivo, tipo_documento, tamanio_kb) VALUES (%s,%s,%s,%s)',
                (id_tramite, nombre, tipo, int(np.random.randint(50, 2000)))
            )
    dnis = [f'7{i:07d}' for i in range(1, 21)]
    for i, (nom, ape) in enumerate(nombres):
        edad = int(np.random.randint(22, 55))
        puesto = np.random.choice(puestos)
        exp = int(np.random.randint(0, 15))
        edu = int(np.random.randint(1, 5))
        cert = int(np.random.randint(0, 2))
        puntaje = int(np.random.randint(30, 100))
        score = (exp * 4) + (edu * 10) + (cert * 8) + (puntaje * 0.4)
        resultado = 'apto' if score >= 60 else ('en_revision' if score >= 35 else 'no_apto')
        cursor.execute(
            'INSERT INTO postulantes (dni,nombre,apellido,edad,puesto,anios_experiencia,nivel_educacion,tiene_certificados,puntaje_entrevista,resultado_predicho) VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)',
            (dnis[i], nom, ape, edad, puesto, exp, edu, cert, puntaje, resultado)
        )
    conn.commit()


#MODELO ML
def entrenar_modelo():
    global modelo_global, le_global, accuracy_global
    conn = get_conn()
    df = pd.read_sql("""
        SELECT dias_espera, num_documentos, reclamos_previos,
               id_tipo, prioridad_predicha as prioridad
        FROM tramites
        WHERE estado IN ('resuelto','rechazado')
          AND prioridad_predicha IS NOT NULL
    """, conn)
    conn.close()

    if len(df) < 10:
        return False

    X = df[['dias_espera', 'num_documentos', 'reclamos_previos', 'id_tipo']]
    le = LabelEncoder()
    y = le.fit_transform(df['prioridad'])

    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42
    )

    modelo = RandomForestClassifier(n_estimators=100, max_depth=8, random_state=42)
    modelo.fit(X_train, y_train)

    y_pred = modelo.predict(X_test)
    acc = accuracy_score(y_test, y_pred)

    modelo_global = modelo
    le_global = le
    accuracy_global = round(acc * 100, 2)
    return True


def predecir_prioridad(dias_espera, num_documentos, reclamos, id_tipo):
    if modelo_global is None:
        entrenar_modelo()
    X = pd.DataFrame([[dias_espera, num_documentos, reclamos, id_tipo]],
                     columns=['dias_espera', 'num_documentos', 'reclamos_previos', 'id_tipo'])
    pred = modelo_global.predict(X)
    return le_global.inverse_transform(pred)[0]


#RUTAS PRINCIPALES

@app.route('/')
def index():
    return render_template('index.html')

@app.route('/dashboard')
def dashboard():
    return render_template('dashboard.html')

@app.route('/tramites')
def tramites():
    return render_template('tramites.html')

@app.route('/ciudadanos')
def ciudadanos():
    return render_template('ciudadanos.html')

@app.route('/notificaciones')
def notificaciones():
    return render_template('notificaciones.html')

@app.route('/modelo')
def modelo():
    return render_template('modelo.html')


#DASHBOARD

@app.route('/api/dashboard/stats')
def api_dashboard_stats():
    conn = get_conn()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT COUNT(*) as c FROM tramites"); total = cursor.fetchone()['c']
    cursor.execute("SELECT COUNT(*) as c FROM tramites WHERE estado='pendiente'"); pendientes = cursor.fetchone()['c']
    cursor.execute("SELECT COUNT(*) as c FROM tramites WHERE estado='resuelto'"); resueltos = cursor.fetchone()['c']
    cursor.execute("SELECT COUNT(*) as c FROM tramites WHERE estado='en_proceso'"); en_proceso = cursor.fetchone()['c']
    cursor.execute("SELECT COUNT(*) as c FROM tramites WHERE estado='rechazado'"); rechazados = cursor.fetchone()['c']
    cursor.execute("SELECT COUNT(*) as c FROM tramites WHERE prioridad_predicha='alta' AND estado='pendiente'"); alta_prioridad = cursor.fetchone()['c']
    cursor.execute("SELECT COUNT(*) as c FROM notificaciones"); total_notif = cursor.fetchone()['c']
    cursor.execute("SELECT COUNT(*) as c FROM ciudadanos"); ciudadanos_count = cursor.fetchone()['c']

    cursor.execute("""
        SELECT tt.nombre_tramite, COUNT(*) as total,
               AVG(t.dias_espera) as promedio_dias
        FROM tramites t
        JOIN tipos_tramite tt ON t.id_tipo = tt.id_tipo
        GROUP BY tt.nombre_tramite
        ORDER BY total DESC
    """)
    por_tipo = cursor.fetchall()

    cursor.execute("""
        SELECT DATE_FORMAT(fecha_ingreso,'%Y-%m') as mes, COUNT(*) as total
        FROM tramites
        GROUP BY mes
        ORDER BY mes
        LIMIT 10
    """)
    por_mes = cursor.fetchall()

    cursor.execute("""
        SELECT prioridad_predicha, COUNT(*) as total
        FROM tramites
        WHERE estado='pendiente' AND prioridad_predicha IS NOT NULL
        GROUP BY prioridad_predicha
    """)
    prioridades = cursor.fetchall()

    cursor.close()
    conn.close()

    return jsonify({
        'stats': {
            'total': total, 'pendientes': pendientes,
            'resueltos': resueltos, 'en_proceso': en_proceso,
            'rechazados': rechazados, 'alta_prioridad': alta_prioridad,
            'notificaciones': total_notif, 'ciudadanos': ciudadanos_count,
            'accuracy_modelo': accuracy_global
        },
        'por_tipo': por_tipo,
        'por_mes': por_mes,
        'prioridades': prioridades
    })


#TRAMITES

@app.route('/api/tramites', methods=['GET'])
def api_get_tramites():
    estado = request.args.get('estado', '')
    prioridad = request.args.get('prioridad', '')
    page = int(request.args.get('page', 1))
    per_page = 15

    conn = get_conn()
    cursor = conn.cursor(dictionary=True)

    where = []
    params = []

    if estado:
        where.append("t.estado = %s")
        params.append(estado)
    if prioridad:
        where.append("t.prioridad_predicha = %s")
        params.append(prioridad)

    where_sql = ("WHERE " + " AND ".join(where)) if where else ""

    cursor.execute(f"SELECT COUNT(*) as c FROM tramites t {where_sql}", params)
    total = cursor.fetchone()['c']

    offset = (page - 1) * per_page
    cursor.execute(f"""
        SELECT t.id_tramite, CONCAT(c.nombre,' ',c.apellido) as ciudadano,
               c.dni, tt.nombre_tramite, t.fecha_ingreso, t.estado,
               t.dias_espera, t.reclamos_previos, t.prioridad_predicha,
               t.num_documentos, t.notificado
        FROM tramites t
        JOIN ciudadanos c ON t.id_ciudadano = c.id_ciudadano
        JOIN tipos_tramite tt ON t.id_tipo = tt.id_tipo
        {where_sql}
        ORDER BY
            CASE t.prioridad_predicha WHEN 'alta' THEN 1 WHEN 'media' THEN 2 ELSE 3 END,
            t.dias_espera DESC
        LIMIT %s OFFSET %s
    """, params + [per_page, offset])
    rows = cursor.fetchall()

    cursor.close()
    conn.close()

    #Convertir fechas a string para JSON
    for r in rows:
        if r.get('fecha_ingreso'):
            r['fecha_ingreso'] = str(r['fecha_ingreso'])

    return jsonify({
        'tramites': rows,
        'total': total,
        'page': page,
        'pages': (total + per_page - 1) // per_page
    })


@app.route('/api/tramites', methods=['POST'])
def api_crear_tramite():
    data = request.get_json()
    conn = get_conn()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("SELECT id_ciudadano FROM ciudadanos WHERE dni = %s", (data['dni'],))
    ciudadano = cursor.fetchone()

    if not ciudadano:
        cursor.execute(
            "INSERT INTO ciudadanos (dni, nombre, apellido, telefono, email) VALUES (%s,%s,%s,%s,%s)",
            (data['dni'], data['nombre'], data['apellido'],
             data.get('telefono', ''), data.get('email', ''))
        )
        conn.commit()
        cursor.execute("SELECT id_ciudadano FROM ciudadanos WHERE dni = %s", (data['dni'],))
        id_ciudadano = cursor.fetchone()['id_ciudadano']
    else:
        id_ciudadano = ciudadano['id_ciudadano']

    dias = int(data.get('dias_espera', 0))
    docs = int(data.get('num_documentos', 1))
    reclamos = int(data.get('reclamos_previos', 0))
    id_tipo = int(data['id_tipo'])

    prioridad = None
    if modelo_global:
        prioridad = predecir_prioridad(dias, docs, reclamos, id_tipo)

    cursor.execute('''
        INSERT INTO tramites
        (id_ciudadano, id_tipo, fecha_ingreso, estado, dias_espera,
         num_documentos, reclamos_previos, prioridad_predicha, notificado)
        VALUES (%s,%s,CURDATE(),'pendiente',%s,%s,%s,%s,0)
    ''', (id_ciudadano, id_tipo, dias, docs, reclamos, prioridad))
    conn.commit()

    id_nuevo = cursor.lastrowid
    cursor.close()
    conn.close()
    return jsonify({'ok': True, 'id_tramite': id_nuevo, 'prioridad': prioridad})


@app.route('/api/tramites/<int:id_tramite>/estado', methods=['PUT'])
def api_actualizar_estado(id_tramite):
    data = request.get_json()
    nuevo_estado = data.get('estado')
    conn = get_conn()
    cursor = conn.cursor()
    if nuevo_estado == 'resuelto':
        cursor.execute(
            "UPDATE tramites SET estado=%s, fecha_resolucion=CURDATE() WHERE id_tramite=%s",
            (nuevo_estado, id_tramite)
        )
    else:
        cursor.execute(
            "UPDATE tramites SET estado=%s WHERE id_tramite=%s",
            (nuevo_estado, id_tramite)
        )
    conn.commit()
    cursor.close()
    conn.close()
    return jsonify({'ok': True})


#CIUDADANOS

@app.route('/api/ciudadanos', methods=['GET'])
def api_get_ciudadanos():
    conn = get_conn()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT c.id_ciudadano, c.dni, c.nombre, c.apellido,
               c.telefono, c.email,
               COUNT(t.id_tramite) as total_tramites
        FROM ciudadanos c
        LEFT JOIN tramites t ON c.id_ciudadano = t.id_ciudadano
        GROUP BY c.id_ciudadano
        ORDER BY c.nombre
    """)
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return jsonify({'ciudadanos': rows})


@app.route('/api/ciudadanos/buscar')
def api_buscar_ciudadano():
    dni = request.args.get('dni', '')
    conn = get_conn()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM ciudadanos WHERE dni = %s", (dni,))
    row = cursor.fetchone()
    cursor.close()
    conn.close()
    if row:
        if row.get('fecha_registro'):
            row['fecha_registro'] = str(row['fecha_registro'])
        return jsonify({'found': True, 'ciudadano': row})
    return jsonify({'found': False})


#NOTIFICACIONES

@app.route('/api/notificaciones', methods=['GET'])
def api_get_notificaciones():
    conn = get_conn()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT n.id_notif, n.id_tramite,
               CONCAT(c.nombre,' ',c.apellido) as ciudadano,
               tt.nombre_tramite, n.mensaje,
               n.fecha_envio, n.canal, n.estado_envio,
               t.prioridad_predicha
        FROM notificaciones n
        JOIN tramites t ON n.id_tramite = t.id_tramite
        JOIN ciudadanos c ON t.id_ciudadano = c.id_ciudadano
        JOIN tipos_tramite tt ON t.id_tipo = tt.id_tipo
        ORDER BY n.fecha_envio DESC
        LIMIT 50
    """)
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    for r in rows:
        if r.get('fecha_envio'):
            r['fecha_envio'] = str(r['fecha_envio'])
    return jsonify({'notificaciones': rows})


@app.route('/api/notificaciones/generar', methods=['POST'])
def api_generar_notificaciones():
    conn = get_conn()
    cursor = conn.cursor(dictionary=True)

    cursor.execute("""
        SELECT t.id_tramite, c.nombre, c.apellido, c.email, c.telefono,
               tt.nombre_tramite, t.prioridad_predicha, t.dias_espera
        FROM tramites t
        JOIN ciudadanos c ON t.id_ciudadano = c.id_ciudadano
        JOIN tipos_tramite tt ON t.id_tipo = tt.id_tipo
        WHERE t.notificado = 0 AND t.estado = 'pendiente'
          AND t.prioridad_predicha IS NOT NULL
    """)
    pendientes = cursor.fetchall()

    generadas = 0
    for row in pendientes:
        id_t     = row['id_tramite']
        nombre   = row['nombre']
        apellido = row['apellido']
        email    = row['email']
        telefono = row['telefono']
        tipo     = row['nombre_tramite']
        prioridad = row['prioridad_predicha']
        dias     = row['dias_espera']

        if prioridad == 'alta':
            mensaje = (f"Estimado/a {nombre} {apellido}: Su tramite '{tipo}' "
                      f"(ID: {id_t}) fue identificado como PRIORITARIO con {dias} dias de espera. "
                      f"Sera atendido en las proximas 48 horas.")
        elif prioridad == 'media':
            mensaje = (f"Estimado/a {nombre} {apellido}: Su tramite '{tipo}' "
                      f"(ID: {id_t}) esta siendo procesado. "
                      f"Tiempo estimado: 5 a 10 dias habiles.")
        else:
            mensaje = (f"Estimado/a {nombre} {apellido}: Su tramite '{tipo}' "
                      f"(ID: {id_t}) fue recibido y esta en cola de atencion.")

        canal = 'email' if email else ('sms' if telefono else 'sistema')

        cursor.execute(
            "INSERT INTO notificaciones (id_tramite, mensaje, canal) VALUES (%s,%s,%s)",
            (id_t, mensaje, canal)
        )
        cursor.execute(
            "UPDATE tramites SET notificado=1 WHERE id_tramite=%s",
            (id_t,)
        )
        generadas += 1

    conn.commit()
    cursor.close()
    conn.close()
    return jsonify({'ok': True, 'generadas': generadas})


#MODELO ML

@app.route('/api/modelo/entrenar', methods=['POST'])
def api_entrenar():
    ok = entrenar_modelo()
    if not ok:
        return jsonify({'ok': False, 'error': 'No hay suficientes datos de entrenamiento'})
    return jsonify({'ok': True, 'accuracy': accuracy_global})


@app.route('/api/modelo/clasificar', methods=['POST'])
def api_clasificar_pendientes():
    if modelo_global is None:
        entrenar_modelo()
    conn = get_conn()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("""
        SELECT id_tramite, dias_espera, num_documentos, reclamos_previos, id_tipo
        FROM tramites
        WHERE estado = 'pendiente' AND prioridad_predicha IS NULL
    """)
    pendientes = cursor.fetchall()

    clasificados = 0
    for row in pendientes:
        prioridad = predecir_prioridad(
            row['dias_espera'], row['num_documentos'],
            row['reclamos_previos'], row['id_tipo']
        )
        cursor.execute(
            "UPDATE tramites SET prioridad_predicha=%s WHERE id_tramite=%s",
            (prioridad, row['id_tramite'])
        )
        clasificados += 1

    conn.commit()
    cursor.close()
    conn.close()
    return jsonify({'ok': True, 'clasificados': clasificados})


@app.route('/api/modelo/importancia')
def api_importancia():
    if modelo_global is None:
        return jsonify({'importancia': []})
    features = ['dias_espera', 'num_documentos', 'reclamos_previos', 'id_tipo']
    imp = modelo_global.feature_importances_
    data = sorted(zip(features, [round(float(i)*100, 1) for i in imp]),
                  key=lambda x: -x[1])
    return jsonify({'importancia': [{'variable': k, 'valor': v} for k, v in data]})


@app.route('/api/tipos_tramite')
def api_tipos_tramite():
    conn = get_conn()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT * FROM tipos_tramite ORDER BY nombre_tramite")
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    return jsonify({'tipos': rows})


#MODELO ML PARA CURRICULOS

modelo_cv_global = None
le_cv_global = None


def entrenar_modelo_cv():
    global modelo_cv_global, le_cv_global
    conn = get_conn()
    df = pd.read_sql("""
        SELECT anios_experiencia, nivel_educacion,
               tiene_certificados, puntaje_entrevista,
               resultado_predicho as resultado
        FROM postulantes
        WHERE resultado_predicho IS NOT NULL
    """, conn)
    conn.close()
    if len(df) < 5:
        return False
    X = df[['anios_experiencia', 'nivel_educacion',
            'tiene_certificados', 'puntaje_entrevista']]
    le = LabelEncoder()
    y  = le.fit_transform(df['resultado'])
    X_train, X_test, y_train, y_test = train_test_split(
        X, y, test_size=0.2, random_state=42
    )
    modelo = RandomForestClassifier(n_estimators=100, random_state=42)
    modelo.fit(X_train, y_train)
    modelo_cv_global = modelo
    le_cv_global     = le
    return True


def predecir_curriculo(exp, edu, cert, puntaje):
    if modelo_cv_global is None:
        entrenar_modelo_cv()
    X = pd.DataFrame([[exp, edu, cert, puntaje]],
                     columns=['anios_experiencia', 'nivel_educacion',
                               'tiene_certificados', 'puntaje_entrevista'])
    pred = modelo_cv_global.predict(X)
    return le_cv_global.inverse_transform(pred)[0]


#RUTAS NUEVAS

@app.route('/documentos')
def documentos():
    return render_template('documentos.html')

@app.route('/curriculos')
def curriculos():
    return render_template('curriculos.html')


# API DOCUMENTOS

@app.route('/api/documentos')
def api_get_documentos():
    id_tramite = request.args.get('id_tramite', '')
    conn = get_conn()
    cursor = conn.cursor(dictionary=True)
    if id_tramite:
        cursor.execute("""
            SELECT d.id_documento, d.id_tramite, d.nombre_archivo,
                   d.tipo_documento, d.fecha_subida, d.tamanio_kb,
                   CONCAT(c.nombre,' ',c.apellido) as ciudadano,
                   tt.nombre_tramite
            FROM documentos d
            JOIN tramites t   ON d.id_tramite   = t.id_tramite
            JOIN ciudadanos c ON t.id_ciudadano = c.id_ciudadano
            JOIN tipos_tramite tt ON t.id_tipo  = tt.id_tipo
            WHERE d.id_tramite = %s
            ORDER BY d.fecha_subida DESC
        """, (id_tramite,))
    else:
        cursor.execute("""
            SELECT d.id_documento, d.id_tramite, d.nombre_archivo,
                   d.tipo_documento, d.fecha_subida, d.tamanio_kb,
                   CONCAT(c.nombre,' ',c.apellido) as ciudadano,
                   tt.nombre_tramite
            FROM documentos d
            JOIN tramites t   ON d.id_tramite   = t.id_tramite
            JOIN ciudadanos c ON t.id_ciudadano = c.id_ciudadano
            JOIN tipos_tramite tt ON t.id_tipo  = tt.id_tipo
            ORDER BY d.fecha_subida DESC
            LIMIT 100
        """)
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    for r in rows:
        if r.get('fecha_subida'):
            r['fecha_subida'] = str(r['fecha_subida'])
    return jsonify({'documentos': rows})


@app.route('/api/documentos', methods=['POST'])
def api_agregar_documento():
    if 'archivo' not in request.files:
        return jsonify({'ok': False, 'error': 'No se envio ningun archivo'}), 400
    archivo = request.files['archivo']
    if archivo.filename == '':
        return jsonify({'ok': False, 'error': 'Archivo sin nombre'}), 400
    if not extension_permitida(archivo.filename):
        return jsonify({'ok': False, 'error': 'Tipo de archivo no permitido'}), 400

    id_tramite = request.form.get('id_tramite')
    tipo_doc   = request.form.get('tipo_documento', 'Otro')

    if not id_tramite:
        return jsonify({'ok': False, 'error': 'Falta el ID del tramite'}), 400

    nombre_seguro = secure_filename(archivo.filename)
    ruta_destino  = os.path.join(UPLOAD_FOLDER, nombre_seguro)

    if os.path.exists(ruta_destino):
        base, ext = os.path.splitext(nombre_seguro)
        nombre_seguro = f'{base}_t{id_tramite}{ext}'
        ruta_destino  = os.path.join(UPLOAD_FOLDER, nombre_seguro)

    archivo.save(ruta_destino)
    tamanio_kb = round(os.path.getsize(ruta_destino) / 1024, 1)

    try:
        conn = get_conn()
        cursor = conn.cursor()
        cursor.execute(
            'INSERT INTO documentos (id_tramite, nombre_archivo, tipo_documento, tamanio_kb, fecha_subida) VALUES (%s,%s,%s,%s,CURDATE())',
            (int(id_tramite), nombre_seguro, tipo_doc, tamanio_kb)
        )
        conn.commit()
        cursor.close()
        conn.close()
        return jsonify({'ok': True, 'nombre': nombre_seguro, 'tamanio_kb': tamanio_kb})
    except Exception as e:
        if os.path.exists(ruta_destino):
            os.remove(ruta_destino)
        return jsonify({'ok': False, 'error': str(e)}), 500


@app.route('/api/documentos/<int:id_doc>', methods=['DELETE'])
def api_eliminar_documento(id_doc):
    conn = get_conn()
    cursor = conn.cursor(dictionary=True)
    cursor.execute('SELECT nombre_archivo FROM documentos WHERE id_documento=%s', (id_doc,))
    row = cursor.fetchone()
    if row:
        ruta = os.path.join(UPLOAD_FOLDER, row['nombre_archivo'])
        if os.path.exists(ruta):
            os.remove(ruta)
    cursor.execute('DELETE FROM documentos WHERE id_documento=%s', (id_doc,))
    conn.commit()
    cursor.close()
    conn.close()
    return jsonify({'ok': True})


@app.route('/api/documentos/descargar/<int:id_doc>')
def api_descargar_documento(id_doc):
    conn = get_conn()
    cursor = conn.cursor(dictionary=True)
    cursor.execute('SELECT nombre_archivo FROM documentos WHERE id_documento=%s', (id_doc,))
    row = cursor.fetchone()
    cursor.close()
    conn.close()
    if not row:
        return jsonify({'error': 'Documento no encontrado'}), 404
    return send_from_directory(UPLOAD_FOLDER, row['nombre_archivo'], as_attachment=True)


@app.route('/api/documentos/stats')
def api_docs_stats():
    conn = get_conn()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT COUNT(*) as c FROM documentos"); total = cursor.fetchone()['c']
    cursor.execute("""
        SELECT tipo_documento, COUNT(*) as total
        FROM documentos GROUP BY tipo_documento ORDER BY total DESC
    """)
    por_tipo = cursor.fetchall()
    cursor.execute("""
        SELECT tt.nombre_tramite, COUNT(d.id_documento) as total
        FROM documentos d
        JOIN tramites t ON d.id_tramite = t.id_tramite
        JOIN tipos_tramite tt ON t.id_tipo = tt.id_tipo
        GROUP BY tt.nombre_tramite ORDER BY total DESC
    """)
    por_tramite = cursor.fetchall()
    cursor.close()
    conn.close()
    return jsonify({'total': total, 'por_tipo': por_tipo, 'por_tramite': por_tramite})


#API CURRICULOS

@app.route('/api/curriculos')
def api_get_curriculos():
    resultado = request.args.get('resultado', '')
    conn = get_conn()
    cursor = conn.cursor(dictionary=True)
    if resultado:
        cursor.execute("""
            SELECT * FROM postulantes WHERE resultado_predicho = %s
            ORDER BY puntaje_entrevista DESC
        """, (resultado,))
    else:
        cursor.execute("""
            SELECT * FROM postulantes
            ORDER BY
                CASE resultado_predicho
                    WHEN 'apto' THEN 1
                    WHEN 'en_revision' THEN 2
                    ELSE 3
                END,
                puntaje_entrevista DESC
        """)
    rows = cursor.fetchall()
    cursor.close()
    conn.close()
    for r in rows:
        if r.get('fecha_postulacion'):
            r['fecha_postulacion'] = str(r['fecha_postulacion'])
    return jsonify({'postulantes': rows})


@app.route('/api/curriculos', methods=['POST'])
def api_registrar_postulante():
    data = request.get_json()
    exp     = int(data.get('anios_experiencia', 0))
    edu     = int(data.get('nivel_educacion', 1))
    cert    = int(data.get('tiene_certificados', 0))
    puntaje = int(data.get('puntaje_entrevista', 0))
    resultado = predecir_curriculo(exp, edu, cert, puntaje)
    conn = get_conn()
    cursor = conn.cursor()
    cursor.execute("""
        INSERT INTO postulantes
        (dni, nombre, apellido, edad, puesto, anios_experiencia,
         nivel_educacion, tiene_certificados, puntaje_entrevista, resultado_predicho)
        VALUES (%s,%s,%s,%s,%s,%s,%s,%s,%s,%s)
    """, (data['dni'], data['nombre'], data['apellido'],
          int(data.get('edad', 25)), data['puesto'],
          exp, edu, cert, puntaje, resultado))
    conn.commit()
    cursor.close()
    conn.close()
    return jsonify({'ok': True, 'resultado': resultado})


@app.route('/api/curriculos/stats')
def api_cv_stats():
    conn = get_conn()
    cursor = conn.cursor(dictionary=True)
    cursor.execute("SELECT COUNT(*) as c FROM postulantes"); total = cursor.fetchone()['c']
    cursor.execute("SELECT COUNT(*) as c FROM postulantes WHERE resultado_predicho='apto'"); aptos = cursor.fetchone()['c']
    cursor.execute("SELECT COUNT(*) as c FROM postulantes WHERE resultado_predicho='en_revision'"); revision = cursor.fetchone()['c']
    cursor.execute("SELECT COUNT(*) as c FROM postulantes WHERE resultado_predicho='no_apto'"); no_apto = cursor.fetchone()['c']
    cursor.execute("""
        SELECT puesto, COUNT(*) as total
        FROM postulantes GROUP BY puesto ORDER BY total DESC
    """)
    por_puesto = cursor.fetchall()
    cursor.close()
    conn.close()
    return jsonify({
        'total': total, 'aptos': aptos,
        'en_revision': revision, 'no_apto': no_apto,
        'por_puesto': por_puesto
    })


@app.route('/api/curriculos/entrenar', methods=['POST'])
def api_entrenar_cv():
    ok = entrenar_modelo_cv()
    return jsonify({'ok': ok})


if __name__ == '__main__':
    inicializar_db()
    entrenar_modelo()
    entrenar_modelo_cv()
    app.run(debug=True, port=5000)
