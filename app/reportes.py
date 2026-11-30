import csv
import io
from datetime import date
from flask import Blueprint, Response, abort, render_template, request
from flask_login import login_required
from sqlalchemy import or_
from .models import Persona, CarpetaFisica, CentroTrabajo, Prestamo
from .security import registrar_auditoria

reportes_bp = Blueprint("reportes", __name__)

TIPOS = {
    "historias": "Historias laborales",
    "activas": "Historias activas",
    "retiradas": "Historias retiradas",
    "centros": "Historias por centro de trabajo",
    "prestamos": "Préstamos y devoluciones",
    "estado_prestamos": "Estado de los préstamos",
}

ENC_CARPETAS = ["ID único", "Documento", "Nombre", "Centro", "Carpeta", "Fecha ingreso",
                "Fecha retiro", "Estado", "Archivada", "Ubicación"]
ENC_PRESTAMOS = ["Carpeta", "Historia laboral", "Documento", "Solicitante", "Área", "Motivo",
                 "Fecha préstamo", "Devolución prevista", "Devolución real", "Estado", "Vencido"]
ENC_CENTROS = ["Centro", "Total carpetas", "Activas", "Retiradas"]


def _fila_carpeta(c):
    return [c.identificador_unico, f"{c.persona.tipo_documento.codigo} {c.persona.numero_documento}",
            c.persona.nombre_completo, c.centro.nombre, c.consecutivo_carpeta, c.fecha_ingreso.isoformat(),
            c.fecha_retiro.isoformat() if c.fecha_retiro else "", c.estado,
            "Sí" if c.archivada else "No", c.disponibilidad_fisica]


def _fila_prestamo(p):
    return [p.carpeta.consecutivo_carpeta, p.carpeta.persona.nombre_completo, p.carpeta.persona.numero_documento,
            p.solicitante, p.area_solicitante, p.motivo, p.fecha_prestamo.strftime("%Y-%m-%d %H:%M"),
            p.fecha_devolucion_prevista.isoformat(),
            p.fecha_devolucion_real.strftime("%Y-%m-%d %H:%M") if p.fecha_devolucion_real else "",
            p.estado, "Sí" if p.vencido else "No"]


def _respuesta(tipo, encabezados, filas):
    buf = io.StringIO()
    escritor = csv.writer(buf, delimiter=";")
    escritor.writerow(encabezados)
    escritor.writerows(filas)
    registrar_auditoria("EXPORTAR", "REPORTES", f"{TIPOS[tipo]} ({len(filas)} filas)")
    nombre = f"{tipo}_{date.today():%Y%m%d}.csv"
    return Response("﻿" + buf.getvalue(), mimetype="text/csv; charset=utf-8",
                    headers={"Content-Disposition": f'attachment; filename="{nombre}"'})


@reportes_bp.route("/")
@login_required
def index():
    return render_template("reportes/index.html", tipos=TIPOS)


@reportes_bp.route("/csv")
@login_required
def csv_export():
    tipo = request.args.get("tipo", "historias")
    q = (request.args.get("q") or "").strip()
    estado = request.args.get("estado", "")
    if tipo not in TIPOS:
        abort(400)

    if tipo in ("historias", "activas", "retiradas"):
        consulta = CarpetaFisica.query.join(Persona).join(CentroTrabajo)
        if q:
            consulta = consulta.filter(or_(Persona.nombre_completo.ilike(f"%{q}%"), Persona.numero_documento.ilike(f"%{q}%")))
        if tipo == "activas":
            consulta = consulta.filter(CarpetaFisica.estado == "activo", CarpetaFisica.archivada.is_(False))
        elif tipo == "retiradas":
            consulta = consulta.filter(CarpetaFisica.estado == "retirado")
        filas = [_fila_carpeta(c) for c in consulta.order_by(CentroTrabajo.nombre, CarpetaFisica.consecutivo_carpeta).all()]
        return _respuesta(tipo, ENC_CARPETAS, filas)

    if tipo == "centros":
        filas = []
        for centro in CentroTrabajo.query.order_by(CentroTrabajo.nombre).all():
            carpetas = centro.carpetas
            filas.append([centro.nombre, len(carpetas),
                          sum(1 for c in carpetas if c.estado == "activo" and not c.archivada),
                          sum(1 for c in carpetas if c.estado == "retirado")])
        return _respuesta(tipo, ENC_CENTROS, filas)

    consulta = Prestamo.query.join(CarpetaFisica).join(Persona)
    if q:
        consulta = consulta.filter(or_(Persona.nombre_completo.ilike(f"%{q}%"), Persona.numero_documento.ilike(f"%{q}%"),
                                       Prestamo.solicitante.ilike(f"%{q}%"), Prestamo.area_solicitante.ilike(f"%{q}%")))
    if tipo == "estado_prestamos":
        consulta = consulta.filter(Prestamo.estado == "prestado")
    elif estado in ("prestado", "devuelto"):
        consulta = consulta.filter(Prestamo.estado == estado)
    elif estado == "vencidos":
        consulta = consulta.filter(Prestamo.estado == "prestado", Prestamo.fecha_devolucion_prevista < date.today())
    filas = [_fila_prestamo(p) for p in consulta.order_by(Prestamo.fecha_prestamo.desc()).all()]
    return _respuesta(tipo, ENC_PRESTAMOS, filas)
