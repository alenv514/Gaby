# =============================================================================
# tests/test_modelador_datos.py — Pruebas del Modelador de Bases de Datos y ER
# =============================================================================
import sqlite3
from pathlib import Path

import pytest

import herramientas
from herramientas.modelador_datos import (
    auditar_esquema_sql,
    disenar_modelo_er,
    DEFINICION_HERRAMIENTAS,
    TOOLS_MAP,
)


@pytest.mark.parametrize("motor", ["postgresql", "sqlite", "mysql"])
def test_disenar_modelo_er_dsl_completo(tmp_path: Path, motor: str):
    """Verifica generación de erDiagram Mermaid, modelos Python y SQL DDL en los 3 motores."""
    dsl = (
        "clientes(id PK, nombre, email UK, telefono); "
        "mascotas(id PK, nombre, especie, cliente_id FK->clientes); "
        "citas(id PK, mascota_id FK->mascotas, fecha, costo, motivo)"
    )
    res = disenar_modelo_er(
        nombre_sistema="Clinica Veterinaria",
        entidades=dsl,
        motor_sql=motor,
        ruta_destino=str(tmp_path),
    )
    assert "[OK] Modelo Entidad-Relación y esquema SQL generados" in res

    ruta_md = tmp_path / "Modelo_Datos_clinica_veterinaria.md"
    ruta_sql = tmp_path / "schema_clinica_veterinaria.sql"
    assert ruta_md.exists()
    assert ruta_sql.exists()

    contenido_md = ruta_md.read_text(encoding="utf-8")
    assert "erDiagram" in contenido_md
    assert 'CLIENTES ||--o{ MASCOTAS : "tiene"' in contenido_md
    assert 'MASCOTAS ||--o{ CITAS : "tiene"' in contenido_md
    assert "class Clientes:" in contenido_md

    contenido_sql = ruta_sql.read_text(encoding="utf-8")
    assert "CREATE TABLE IF NOT EXISTS clientes" in contenido_sql
    assert "FOREIGN KEY (cliente_id) REFERENCES clientes(id) ON DELETE RESTRICT" in contenido_sql
    assert "FOREIGN KEY (mascota_id) REFERENCES mascotas(id) ON DELETE RESTRICT" in contenido_sql
    assert "ON DELETE CASCADE" not in contenido_sql
    assert "CREATE INDEX IF NOT EXISTS idx_mascotas_cliente_id" in contenido_sql


def test_sql_generado_es_100_por_ciento_ejecutable_en_sqlite(tmp_path: Path):
    """Ejecuta el archivo .sql generado dentro de un motor SQLite real en memoria."""
    disenar_modelo_er(
        nombre_sistema="tienda_online",
        entidades="usuarios(id PK, nombre, email UK); pedidos(id PK, usuario_id FK->usuarios, monto, pagado)",
        motor_sql="sqlite",
        ruta_destino=str(tmp_path),
    )
    sql_script = (tmp_path / "schema_tienda_online.sql").read_text(encoding="utf-8")

    with sqlite3.connect(":memory:") as conn:
        conn.executescript(sql_script)
        conn.execute("INSERT INTO usuarios (nombre, email) VALUES ('Alen', 'alen@uta.edu.ec')")
        conn.execute("INSERT INTO pedidos (usuario_id, monto, pagado) VALUES (1, 49.99, 1)")
        fila = conn.execute("SELECT u.nombre, p.monto FROM pedidos p JOIN usuarios u ON p.usuario_id = u.id").fetchone()
        assert fila == ("Alen", 49.99)


def test_disenar_modelo_er_inferencia_lista_simple(tmp_path: Path):
    """Verifica que al pasar una lista simple de nombres infiere columnas y relaciones."""
    res = disenar_modelo_er(
        nombre_sistema="Biblioteca",
        entidades="autores, libros, prestamos",
        motor_sql="sqlite",
        ruta_destino=str(tmp_path),
    )
    assert "[OK]" in res
    sql_script = (tmp_path / "schema_biblioteca.sql").read_text(encoding="utf-8")
    with sqlite3.connect(":memory:") as conn:
        conn.executescript(sql_script)


def test_validacion_parametros_vacios():
    """Verifica manejo limpio de parámetros vacíos."""
    assert "[ERROR]" in disenar_modelo_er("", "usuarios")
    assert "[ERROR]" in disenar_modelo_er("sistema", "   ")


def test_auditar_esquema_sql_detecta_smells():
    """Verifica que el auditor detecta tablas sin PK y llaves foráneas sin FK ni índice."""
    sql_malo = """
    CREATE TABLE logs_auditoria (
        mensaje TEXT,
        usuario_id INTEGER
    );
    """
    reporte = auditar_esquema_sql(sql_malo)
    assert "[AUDITORÍA DE ESQUEMA SQL]" in reporte
    assert "[CRÍTICO] Tabla 'logs_auditoria' no define PRIMARY KEY" in reporte
    assert "parece llave foránea pero no declara FOREIGN KEY" in reporte
    assert "no tiene índice CREATE INDEX" in reporte
    assert "erDiagram" in reporte


def test_auditar_archivo_sqlite_real(tmp_path: Path):
    """Crea una base SQLite real y verifica su ingeniería inversa a erDiagram."""
    db_file = tmp_path / "universidad.db"
    with sqlite3.connect(str(db_file)) as conn:
        conn.executescript(
            """
            CREATE TABLE materias (
                id INTEGER PRIMARY KEY,
                nombre TEXT NOT NULL
            );
            CREATE TABLE tareas (
                id INTEGER PRIMARY KEY,
                materia_id INTEGER NOT NULL,
                titulo TEXT NOT NULL,
                FOREIGN KEY (materia_id) REFERENCES materias(id)
            );
            CREATE INDEX idx_tareas_materia ON tareas(materia_id);
            """
        )

    reporte = auditar_esquema_sql(str(db_file))
    assert "100/100 (EXCELENTE)" in reporte
    assert 'MATERIAS ||--o{ TAREAS : "materia_id"' in reporte


def test_proteccion_sagrada_bitacora_db():
    """Verifica que bitacora.db esté estrictamente bloqueada de inspección."""
    res = auditar_esquema_sql("bitacora.db")
    assert "[BLOQUEADO]" in res


def test_registro_en_herramientas_init():
    """Verifica que las herramientas estén registradas en el catálogo global."""
    assert "disenar_modelo_er" in TOOLS_MAP
    assert "auditar_esquema_sql" in TOOLS_MAP
    assert "disenar_modelo_er" in herramientas.HERRAMIENTAS_MAP
    assert "auditar_esquema_sql" in herramientas.HERRAMIENTAS_MAP
    nombres = [s["function"]["name"] for s in DEFINICION_HERRAMIENTAS]
    assert "disenar_modelo_er" in nombres
    assert "auditar_esquema_sql" in nombres


def test_disenar_modelo_er_turnoya_corrige_todos_los_hallazgos_auditoria(tmp_path: Path):
    """
    Verifica que disenar_modelo_er en modo neutro (Cambio D):
    - Genere DDL determinista exclusivamente para las tablas declaradas en el DSL
    - Conserve relaciones FK explicitas y orden topologico (sin ciclos ni errores de sintaxis)
    - No inyecte tablas ni triggers no declarados en los artefactos de entrada
    """
    dsl = (
        "organizaciones(id PK, codigo UK, nombre, creado_en); "
        "miembros(id PK, org_id FK->organizaciones, email UK, activo, creado_en); "
        "registros(id PK, org_id FK->organizaciones, miembro_id FK->miembros, valor, estado, creado_en)"
    )
    res = disenar_modelo_er(
        nombre_sistema="ProyectoCanarioER",
        entidades=dsl,
        motor_sql="postgresql",
        ruta_destino=str(tmp_path / "pg"),
    )
    assert "[OK]" in res
    sql = (tmp_path / "pg" / "schema_proyectocanarioer.sql").read_text(encoding="utf-8")

    for tabla in ("organizaciones", "miembros", "registros"):
        assert f"CREATE TABLE IF NOT EXISTS {tabla}" in sql

    assert sql.index("CREATE TABLE IF NOT EXISTS organizaciones") < sql.index("CREATE TABLE IF NOT EXISTS miembros")
    assert sql.index("CREATE TABLE IF NOT EXISTS miembros") < sql.index("CREATE TABLE IF NOT EXISTS registros")
    assert "FOREIGN KEY (org_id) REFERENCES organizaciones(id)" in sql
    assert "FOREIGN KEY (miembro_id) REFERENCES miembros(id)" in sql

    # Cero inyeccion de tablas, CHECKs o triggers de otros dominios
    for prohibido in (
        "citas", "cita_servicios", "pagos", "planes", "suscripciones", "promociones",
        "fn_validar_cita_sin_bloqueo_agenda", "btree_gist", "timescaledb", "fincas",
    ):
        assert prohibido not in sql.lower()

    # Verificar que una version SQLite equivalente sea 100% ejecutable
    res_sqlite = disenar_modelo_er(
        nombre_sistema="ProyectoCanarioSQLite",
        entidades=dsl,
        motor_sql="sqlite",
        ruta_destino=str(tmp_path / "sqlite"),
    )
    assert "[OK]" in res_sqlite
    sql_sqlite = (tmp_path / "sqlite" / "schema_proyectocanariosqlite.sql").read_text(encoding="utf-8")
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.executescript(sql_sqlite)
    conn.close()


def test_on_delete_restrict_por_defecto_y_cascade_solo_explicito(tmp_path: Path):
    """
    Cambio 2: Verifica que toda FK usa ON DELETE RESTRICT por defecto (incluso NULL sin política),
    y solo genera ON DELETE CASCADE o SET NULL cuando el DSL o modelo lo declara explícitamente.
    """
    from core.hechos_proyecto import extraer_tablas_desde_texto_sql
    from core.modelo_proyecto import NOMBRE_ARCHIVO_MODELO, crear_modelo_vacio

    dsl = (
        "nodos_raiz(id PK, codigo UK); "
        "eventos_audit(id PK, nodo_id FK->nodos_raiz, actor_ref_id FK->nodos_raiz NULL); "
        "cache_temporal(id PK, nodo_id FK->nodos_raiz CASCADE)"
    )
    res_dsl = disenar_modelo_er(
        nombre_sistema="PolDeleteDSL",
        entidades=dsl,
        motor_sql="postgresql",
        ruta_destino=str(tmp_path / "dsl"),
    )
    assert "[OK]" in res_dsl
    sql_dsl = (tmp_path / "dsl" / "schema_poldeletedsl.sql").read_text(encoding="utf-8")
    assert "FOREIGN KEY (nodo_id) REFERENCES nodos_raiz(id) ON DELETE RESTRICT" in sql_dsl
    assert "FOREIGN KEY (actor_ref_id) REFERENCES nodos_raiz(id) ON DELETE RESTRICT" in sql_dsl
    assert "FOREIGN KEY (nodo_id) REFERENCES nodos_raiz(id) ON DELETE CASCADE" in sql_dsl

    # Verificar extracción SQL + modelo_proyecto.json con CASCADE solo donde se declara
    tabs_sql, _ = extraer_tablas_desde_texto_sql(
        "CREATE TABLE padres (id BIGINT PRIMARY KEY);\n"
        "CREATE TABLE detalles (id BIGINT PRIMARY KEY, padre_id BIGINT REFERENCES padres(id));\n"
        "CREATE TABLE anexos (id BIGINT PRIMARY KEY, padre_id BIGINT REFERENCES padres(id) ON DELETE CASCADE);\n",
        archivo_origen="demo.sql",
    )
    tab_det = next(t for t in tabs_sql if t["nombre"] == "detalles")
    tab_anx = next(t for t in tabs_sql if t["nombre"] == "anexos")
    assert tab_det.get("fk_on_delete") == {}
    assert tab_anx.get("fk_on_delete") == {"padre_id": "CASCADE"}

    proy_mod = tmp_path / "modelo_json"
    proy_mod.mkdir()
    mod = crear_modelo_vacio("PolDeleteModelo")
    mod["entidades"] = [
        {"nombre": "contenedores", "atributos": ["clave"], "estados": [], "origen": {"archivo": "spec.md", "linea": 1}},
        {
            "nombre": "trazas",
            "atributos": ["contenedores_id", "valor"],
            "estados": [],
            "origen": {"archivo": "spec.md", "linea": 2},
        },
        {
            "nombre": "sesion_adjuntos",
            "atributos": ["contenedores_id"],
            "on_delete": {"contenedores_id": "CASCADE"},
            "estados": [],
            "origen": {"archivo": "spec.md", "linea": 3},
        },
    ]
    (proy_mod / NOMBRE_ARCHIVO_MODELO).write_text(
        __import__("json").dumps(mod, ensure_ascii=False, indent=2),
        encoding="utf-8",
    )
    res_mod = disenar_modelo_er(nombre_sistema="PolDeleteModelo", ruta_destino=str(proy_mod))
    assert "[OK]" in res_mod
    sql_mod = (proy_mod / "schema_poldeletemodelo.sql").read_text(encoding="utf-8")
    assert "FOREIGN KEY (contenedores_id) REFERENCES contenedores(id) ON DELETE RESTRICT" in sql_mod
    assert "FOREIGN KEY (contenedores_id) REFERENCES contenedores(id) ON DELETE CASCADE" in sql_mod


def test_fk_hereda_tipo_pk_uuid_y_aprueba_casilla(tmp_path: Path):
    """Cambio 3: Al generar DDL con PK UUID, la FK hija hereda UUID y aprueba coherencia FK->PK."""
    from core.modelo_proyecto import NOMBRE_ARCHIVO_MODELO, crear_modelo_vacio, obtener_modelo_para_generador
    from core.verificador_documentos import evaluar_consistencia_artefactos

    dir_dsl = tmp_path / "uuid_dsl"
    res = disenar_modelo_er(
        nombre_sistema="CanarioUUID",
        entidades="zonas(id PK UUID, clave UK); lecturas(id PK UUID, zona_id FK->zonas, marca)",
        motor_sql="postgresql",
        ruta_destino=str(dir_dsl),
    )
    assert "[OK]" in res
    sql_txt = (dir_dsl / "schema_canariouuid.sql").read_text(encoding="utf-8")
    md_txt = (dir_dsl / "Modelo_Datos_canariouuid.md").read_text(encoding="utf-8")
    assert "zona_id UUID NOT NULL" in sql_txt
    assert "uuid zona_id FK" in md_txt
    assert "zona_id: str" in md_txt

    modelo_dsl = obtener_modelo_para_generador(dir_dsl, nombre_proyecto="CanarioUUID", persistir=False)
    ev = evaluar_consistencia_artefactos(modelo_dsl, ruta_dir=dir_dsl)
    casilla_fk = next(c for c in ev["casillas"] if c["id"] == "integridad_fk_tablas")
    assert casilla_fk["estado"] == "OK"
    assert ev["errores"] == []

    # También desde entidades Fase 2 declarando id PK UUID
    dir_ent = tmp_path / "uuid_ent"
    dir_ent.mkdir()
    mod = crear_modelo_vacio("EntUUID")
    mod["entidades"] = [
        {"nombre": "grupos", "pk_tipo": "uuid", "atributos": ["clave"], "estados": [], "origen": {"archivo": "e.md", "linea": 1}},
        {"nombre": "nodos", "pk_tipo": "uuid", "atributos": ["grupos_id"], "estados": [], "origen": {"archivo": "e.md", "linea": 2}},
    ]
    (dir_ent / NOMBRE_ARCHIVO_MODELO).write_text(__import__("json").dumps(mod, indent=2), encoding="utf-8")
    res_ent = disenar_modelo_er(nombre_sistema="EntUUID", motor_sql="postgresql", ruta_destino=str(dir_ent))
    assert "[OK]" in res_ent
    sql_ent = (dir_ent / "schema_entuuid.sql").read_text(encoding="utf-8")
    assert "grupos_id UUID NOT NULL" in sql_ent
    ev_ent = evaluar_consistencia_artefactos(obtener_modelo_para_generador(dir_ent, "EntUUID", persistir=False), ruta_dir=dir_ent)
    assert ev_ent["todas_ok"] is True


def test_modo_validar_no_regenera_si_existe_create_table(tmp_path: Path):
    """Cambio 1: Si el proyecto ya contiene CREATE TABLE en .sql o .md, disenar_modelo_er valida y NO regenera."""
    # 1. Caso .sql existente válido -> valida y preserva contenido intacto
    dir_sql = tmp_path / "con_sql"
    dir_sql.mkdir()
    sql_original = (
        "-- SQL propio del proyecto\n"
        "CREATE TABLE sedes (id UUID PRIMARY KEY, codigo VARCHAR(20) UNIQUE NOT NULL);\n"
        "CREATE TABLE turnos (id UUID PRIMARY KEY, sede_id UUID NOT NULL REFERENCES sedes(id) ON DELETE RESTRICT);\n"
        "CREATE INDEX idx_turnos_sede_id ON turnos(sede_id);\n"
    )
    ruta_sql = dir_sql / "migracion_001.sql"
    ruta_sql.write_text(sql_original, encoding="utf-8")

    res_val = disenar_modelo_er(
        nombre_sistema="ProyConSQL",
        entidades="sedes(id PK, nombre)",
        ruta_destino=str(dir_sql),
    )
    assert "[OK]" in res_val and "[VALIDACIÓN DE MODELO ER EXISTENTE]" in res_val
    assert ruta_sql.read_text(encoding="utf-8") == sql_original
    assert not (dir_sql / "schema_proyconsql.sql").exists()
    assert not (dir_sql / "Modelo_Datos_proyconsql.md").exists()

    # 2. Caso bloque ```sql en archivo .md -> valida sin crear .sql ni alterar .md
    dir_md = tmp_path / "con_md"
    dir_md.mkdir()
    md_original = (
        "# Especificación\n```sql\n"
        "CREATE TABLE equipos (id BIGINT PRIMARY KEY);\n"
        "CREATE TABLE partes (id BIGINT PRIMARY KEY, equipo_id UUID NOT NULL REFERENCES equipos(id));\n"
        "```\n"
    )
    ruta_md = dir_md / "01_modelo.md"
    ruta_md.write_text(md_original, encoding="utf-8")

    res_md = disenar_modelo_er(nombre_sistema="ProyConMD", ruta_destino=str(dir_md))
    assert "[VALIDACIÓN DE MODELO ER EXISTENTE" in res_md and "[FALLO]" in res_md
    assert ruta_md.read_text(encoding="utf-8") == md_original
    assert not (dir_md / "schema_proyconmd.sql").exists()
    assert not (dir_md / "Modelo_Datos_proyconmd.md").exists()


def test_propiedades_neutras_esquema_er_tipos_unicidad_nulabilidad_y_topologia(tmp_path: Path):
    """
    Cambio 6: Sustituye en propiedades neutras las verificaciones estructurales de DDL:
    - Unicidad compuesta UK(a, b) sin UNIQUE global indebido
    - Semántica temporal diferenciada (auditoría con DEFAULT, programada NOT NULL sin DEFAULT, eventos NULL)
    - Booleanos con defaults diferenciados, precisión monetaria NUMERIC(12,2) y tipos explícitos (SMALLINT, TEXT, VARCHAR)
    - Orden topológico multinivel (4 niveles), ON DELETE RESTRICT por defecto y ejecución real en SQLite
    - Cero inyección de tablas o triggers no declarados
    """
    from core.practicas_modelo import evaluar_buenas_practicas_modelo
    from core.modelo_proyecto import obtener_modelo_para_generador
    from herramientas.modelador_datos import auditar_esquema_sql

    dsl = (
        "planes_base(id PK, codigo UK, tarifa_base, valido_desde, activo, creado_en); "
        "organizaciones(id PK, plan_id FK->planes_base, slug UK, nombre, creado_en); "
        "miembros(id PK, org_id FK->organizaciones, email, telefono, activo, email_verificado, plataforma VARCHAR(30), puntuacion SMALLINT, observacion, UK(org_id, email), UK(org_id, telefono), creado_en); "
        "dispositivos_cliente(id PK, miembro_id FK->miembros, token_clave TEXT UK, ultimo_uso_en, activo, creado_en); "
        "operaciones_lote(id PK, org_id FK->organizaciones, miembro_id FK->miembros NULL, codigo_op UK, inicio, fin, enviada_en, fecha_cierre, importe_total, cantidad_items, creado_en); "
        "operacion_items(id PK, operacion_id FK->operaciones_lote, referencia_txt TEXT, UK(operacion_id, referencia_txt))"
    )
    dir_pg = tmp_path / "pg_props"
    res_pg = disenar_modelo_er(
        nombre_sistema="PropiedadesER",
        entidades=dsl,
        motor_sql="postgresql",
        ruta_destino=str(dir_pg),
    )
    assert "[OK]" in res_pg
    sql = (dir_pg / "schema_propiedadeser.sql").read_text(encoding="utf-8")

    # 1. Unicidad compuesta declarada y ausencia de duplicado auditado
    assert "CONSTRAINT uq_miembros_org_id_email UNIQUE (org_id, email)" in sql
    assert "CONSTRAINT uq_miembros_org_id_telefono UNIQUE (org_id, telefono)" in sql
    assert "CONSTRAINT uq_operacion_items_operacion_id_referencia_txt UNIQUE (operacion_id, referencia_txt)" in sql
    assert "created_at" not in sql
    assert "creado_en TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP" in sql

    # 2. Tipos exactos y defaults estructurales neutros
    assert "tarifa_base NUMERIC(12,2) NOT NULL DEFAULT 0.00" in sql
    assert "importe_total NUMERIC(12,2) NOT NULL DEFAULT 0.00" in sql
    assert "cantidad_items INTEGER NOT NULL DEFAULT 0" in sql
    assert "puntuacion SMALLINT NOT NULL DEFAULT 0" in sql
    assert "plataforma VARCHAR(30) NOT NULL" in sql
    assert "token_clave TEXT NOT NULL UNIQUE" in sql
    assert "activo BOOLEAN NOT NULL DEFAULT TRUE" in sql
    assert "email_verificado BOOLEAN NOT NULL DEFAULT FALSE" in sql
    assert "observacion TEXT NULL" in sql

    # 3. Semántica temporal neutra: fechas programadas sin DEFAULT CURRENT_TIMESTAMP; marcas de evento NULL
    assert "valido_desde TIMESTAMPTZ NOT NULL," in sql
    assert "inicio TIMESTAMPTZ NOT NULL," in sql
    assert "fin TIMESTAMPTZ NOT NULL," in sql
    assert "inicio TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP" not in sql
    assert "fin TIMESTAMPTZ NOT NULL DEFAULT CURRENT_TIMESTAMP" not in sql
    assert "enviada_en TIMESTAMPTZ NULL," in sql
    assert "fecha_cierre TIMESTAMPTZ NULL," in sql
    assert "ultimo_uso_en TIMESTAMPTZ NULL," in sql

    # 4. Integridad referencial RESTRICT por defecto (incluyendo FK anulable) e índices por FK
    assert "miembro_id BIGINT NULL" in sql
    assert "FOREIGN KEY (miembro_id) REFERENCES miembros(id) ON DELETE RESTRICT" in sql
    assert "FOREIGN KEY (org_id) REFERENCES organizaciones(id) ON DELETE RESTRICT" in sql
    assert "FOREIGN KEY (operacion_id) REFERENCES operaciones_lote(id) ON DELETE RESTRICT" in sql
    assert "ON DELETE CASCADE" not in sql
    assert "CREATE INDEX IF NOT EXISTS idx_operaciones_lote_org_id ON operaciones_lote(org_id);" in sql

    # 5. Orden topológico estricto de 5 niveles sin triggers ni tablas inventadas
    idx_planes = sql.index("CREATE TABLE IF NOT EXISTS planes_base")
    idx_orgs = sql.index("CREATE TABLE IF NOT EXISTS organizaciones")
    idx_miembros = sql.index("CREATE TABLE IF NOT EXISTS miembros")
    idx_ops = sql.index("CREATE TABLE IF NOT EXISTS operaciones_lote")
    idx_items = sql.index("CREATE TABLE IF NOT EXISTS operacion_items")
    assert idx_planes < idx_orgs < idx_miembros < idx_ops < idx_items
    assert "CREATE TRIGGER" not in sql
    assert "CREATE OR REPLACE FUNCTION" not in sql

    # 6. Auditoría SQL limpia y evaluación estructural con habilidades/*.json
    aud = auditar_esquema_sql(str(dir_pg / "schema_propiedadeser.sql"))
    assert "[ERROR]" not in aud
    mod_er = obtener_modelo_para_generador(dir_pg, nombre_proyecto="PropiedadesER", persistir=False)
    recs_limpio = evaluar_buenas_practicas_modelo(mod_er)
    ids_rec = {r["id"] for r in recs_limpio}
    assert "BP-REL-01" in ids_rec and "BP-REL-03" in ids_rec
    assert not (ids_rec & {"BP-REL-02", "BP-REL-05", "BP-REL-06"})

    # 7. Equivalente SQLite ejecutable al 100% con PRAGMA foreign_keys = ON
    dir_sq = tmp_path / "sq_props"
    res_sq = disenar_modelo_er(
        nombre_sistema="PropiedadesSQLite",
        entidades=dsl,
        motor_sql="sqlite",
        ruta_destino=str(dir_sq),
    )
    assert "[OK]" in res_sq
    sql_sq = (dir_sq / "schema_propiedadessqlite.sql").read_text(encoding="utf-8")
    conn = sqlite3.connect(":memory:")
    conn.execute("PRAGMA foreign_keys = ON;")
    conn.executescript(sql_sq)
    conn.close()






