"""Migración única: el consecutivo deja de ser único en toda la base y pasa a ser único
solo entre carpetas activas. Al retirar o archivar una carpeta, su número queda disponible.

Uso (con la aplicación cerrada):
    python migrar_consecutivos.py "RUTA\\historias_laborales.db"
"""
import datetime
import shutil
import sqlite3
import sys
from pathlib import Path

if len(sys.argv) != 2:
    sys.exit("Uso: python migrar_consecutivos.py RUTA_DE_LA_BASE")

db = Path(sys.argv[1]).resolve()
if not db.exists():
    sys.exit(f"No existe la base: {db}")

con = sqlite3.connect(db)
cur = con.cursor()
if cur.execute("select 1 from sqlite_master where type='index' and name='uq_consecutivo_activo'").fetchone():
    sys.exit("La base ya está migrada.")

respaldo = db.with_name(f"{db.stem}_antes_migracion_{datetime.date.today():%Y%m%d}.db")
con.close()
shutil.copy2(db, respaldo)
print("Copia de seguridad:", respaldo)
con = sqlite3.connect(db)
cur = con.cursor()

ddl = cur.execute("select sql from sqlite_master where type='table' and name='carpeta_fisica'").fetchone()[0]
viejo = "consecutivo_carpeta INTEGER NOT NULL UNIQUE"
if viejo not in ddl:
    sys.exit("El esquema no es el esperado; no se modificó la base.")

indices = [r[0] for r in cur.execute("select sql from sqlite_master where type='index' and tbl_name='carpeta_fisica' and sql is not null")]
cols = [r[1] for r in cur.execute("PRAGMA table_info(carpeta_fisica)")]
lista = ", ".join(cols)

cur.execute("PRAGMA foreign_keys=OFF")
cur.execute("BEGIN")
nuevo = ddl.replace("CREATE TABLE carpeta_fisica", "CREATE TABLE carpeta_fisica_nueva", 1).replace(viejo, "consecutivo_carpeta INTEGER NOT NULL", 1)
cur.execute(nuevo)
cur.execute(f"INSERT INTO carpeta_fisica_nueva ({lista}) SELECT {lista} FROM carpeta_fisica")
cur.execute("DROP TABLE carpeta_fisica")
cur.execute("ALTER TABLE carpeta_fisica_nueva RENAME TO carpeta_fisica")
for sql in indices:
    cur.execute(sql)
cur.execute("CREATE UNIQUE INDEX uq_consecutivo_activo ON carpeta_fisica(consecutivo_carpeta) WHERE estado = 'activo' AND archivada = 0")

liberados = cur.execute("""UPDATE consecutivo_carpeta SET disponible = 1, carpeta_id = NULL
    WHERE carpeta_id IN (SELECT id FROM carpeta_fisica WHERE estado <> 'activo' OR archivada = 1)""").rowcount
con.commit()

print("Consecutivos liberados por carpetas retiradas o archivadas:", liberados)
print("Carpetas:", cur.execute("select count(*) from carpeta_fisica").fetchone()[0])
print("Integridad:", cur.execute("PRAGMA integrity_check").fetchone()[0])
print("Claves foráneas:", cur.execute("PRAGMA foreign_key_check").fetchall() or "ok")
con.close()
print("Migración terminada.")
