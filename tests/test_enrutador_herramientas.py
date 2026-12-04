# =============================================================================
# tests/test_enrutador_herramientas.py — Enrutador de Gaby Arquitecta
# =============================================================================
from herramientas import (
    DEFINICION_HERRAMIENTAS,
    HERRAMIENTAS_CORE_SCHEMAS,
    HERRAMIENTAS_MAP,
    MAPA_SCHEMAS_POR_CAPSULA,
    obtener_definicion_herramientas,
    obtener_mapa_herramientas,
)


class TestEnrutadorGabyArquitecta:
    """Verifica que Gaby Arquitecta expone todas las herramientas de ingeniería
    y cero herramientas personales (música, domótica, bitácora, relación, Telegram)."""

    def test_ausencia_total_de_herramientas_personales(self):
        herramientas_personales_excluidas = {
            "reproducir_en_spotify",
            "controlar_musica",
            "controlar_luz",
            "controlar_enchufe",
            "descubrir_luces_red",
            "enviar_mensaje_telegram",
            "guardar_nota_bitacora",
            "guardar_hecho_sobre_alen",
            "activar_modo_entorno",
            "controlar_brillo",
            "apagar_monitores",
        }
        nombres_mapa = set(HERRAMIENTAS_MAP.keys())
        nombres_defs = {s["function"]["name"] for s in DEFINICION_HERRAMIENTAS}
        assert herramientas_personales_excluidas.isdisjoint(nombres_mapa)
        assert herramientas_personales_excluidas.isdisjoint(nombres_defs)

    def test_herramientas_arquitectura_y_codigo_presentes(self):
        tools_dev = obtener_definicion_herramientas(["arquitecta_dev"])
        nombres_dev = {s["function"]["name"] for s in tools_dev}

        esperadas = {
            "auditar_arquitectura_proyecto",
            "generar_blueprint_arquitectura",
            "generar_hoja_ruta_refactor",
            "ejecutar_red_team_arquitectura",
            "razonar_arquitectura_profunda",
            "disenar_modelo_er",
            "auditar_esquema_sql",
            "disenar_contrato_api",
            "auditar_contrato_api",
            "revisar_cambios_git",
            "verificar_sintaxis_y_linter",
            "generar_grafo_archivo",
            "leer_archivo",
            "modificar_archivo",
            "deshacer_cambio_archivo",
            "ejecutar_powershell",
            "buscar_conversaciones_pasadas",
            "guardar_habilidad",
            "delegar_subtareas",
        }
        assert esperadas.issubset(nombres_dev)

    def test_modo_por_defecto_conserva_nucleo_arquitecta_sin_duplicados(self):
        tools_default = obtener_definicion_herramientas([])
        nombres = [s["function"]["name"] for s in tools_default]
        assert len(nombres) == len(set(nombres))
        assert "generar_blueprint_arquitectura" in nombres
        assert "auditar_esquema_sql" in nombres

    def test_integridad_estructural_en_todas_las_capsulas(self):
        assert obtener_mapa_herramientas() == HERRAMIENTAS_MAP
        for modo in (None, [], ["arquitecta_dev"], ["sistema"], ["docs_web"], ["arquitecta_dev", "docs_web"]):
            lista = obtener_definicion_herramientas(modo)
            nombres = [s["function"]["name"] for s in lista]
            assert len(nombres) == len(set(nombres))
            for nom in nombres:
                assert nom in HERRAMIENTAS_MAP

    def test_cero_herramientas_huerfanas_y_limpieza_memoria_personal(self):
        import herramientas.memoria as mod_memoria
        import herramientas.subagentes as mod_subagentes

        assert len(HERRAMIENTAS_MAP) == 89
        assert len(DEFINICION_HERRAMIENTAS) == 89

        alcanzables = {s["function"]["name"] for s in HERRAMIENTAS_CORE_SCHEMAS}
        for schemas_capsula in MAPA_SCHEMAS_POR_CAPSULA.values():
            alcanzables.update(s["function"]["name"] for s in schemas_capsula)

        assert set(HERRAMIENTAS_MAP.keys()) == alcanzables

        for fn_personal in ("guardar_hecho_sobre_alen", "recordar_hechos_sobre_alen", "olvidar_hecho_sobre_alen"):
            assert not hasattr(mod_memoria, fn_personal)
            assert fn_personal not in mod_subagentes._HERRAMIENTAS_PERMITIDAS_SUBAGENTE
