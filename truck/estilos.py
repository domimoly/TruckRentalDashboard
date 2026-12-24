import base64
from pathlib import Path

import streamlit as st

FONDO = "#000000"
LATERAL = "#0A0A0A"
TARJETA = "#161616"
CAMPO = "#232323"
BORDE = "rgba(255,255,255,0.11)"
TEXTO = "#F5F5F5"
APAGADO = "#9A9A9A"
ACENTO = "#4DA3FF"
LILA = "#7C5CE0"
TINTA = "#0B0F19"
PALETA = ["#4DA3FF", "#FFD23F", "#35B8A5", "#B04CC9", "#F0508A", "#41BCD6", "#7C5CE0", "#FF6B57"]
TONOS = {"naranja": "#FFD23F", "verde": "#35B8A5", "lila": "#B76CE0", "celeste": "#4DA3FF", "gris": "#9A9A9A"}
KPI_COLORES = [("#3D8BF2", "#FFFFFF"), ("#8E3FB0", "#FFFFFF"), ("#2E9688", "#FFFFFF"), ("#FFD23F", "#1A1400")]
ESTADO_TONO = {"PENDIENTE": "naranja", "PAGADA": "verde", "CONDONADA": "lila"}

ICONOS = {
    "camion": ('<path d="M2 6.6A1.6 1.6 0 0 1 3.6 5H13a1.6 1.6 0 0 1 1.6 1.6V16H2z"/>'
               '<path d="M14.6 9h3.1l3.3 3.6V16h-6.4"/>'
               '<circle cx="7" cy="17.6" r="2"/><circle cx="17.4" cy="17.6" r="2"/>'),
    "panel": ('<rect x="3.5" y="12" width="4" height="8" rx="1.2"/>'
              '<rect x="10" y="4" width="4" height="16" rx="1.2"/>'
              '<rect x="16.5" y="9" width="4" height="11" rx="1.2"/>'),
    "alerta": '<path d="M12 3.6 21.4 19.6H2.6z"/><path d="M12 10v4.4"/><path d="M12 17.2v.1"/>',
    "lista": '<path d="M8.5 6.5H20M8.5 12H20M8.5 17.5H20"/><path d="M4.2 6.5h.1M4.2 12h.1M4.2 17.5h.1"/>',
    "sync": ('<path d="M20 11a8 8 0 0 0-14.3-4.6L4 8.4"/><path d="M4 4v4.4h4.4"/>'
             '<path d="M4 13a8 8 0 0 0 14.3 4.6l1.7-2"/><path d="M20 20v-4.4h-4.4"/>'),
    "base": ('<ellipse cx="12" cy="6" rx="7.5" ry="3"/><path d="M4.5 6v6c0 1.7 3.4 3 7.5 3s7.5-1.3 7.5-3V6"/>'
             '<path d="M4.5 12v6c0 1.7 3.4 3 7.5 3s7.5-1.3 7.5-3v-6"/>'),
    "moneda": ('<circle cx="12" cy="12" r="8.5"/><path d="M12 7v10"/>'
               '<path d="M14.6 9.4c-.4-1-1.4-1.5-2.6-1.5-1.5 0-2.6.7-2.6 1.8 0 2.5 5.2 1.3 5.2 3.8 0 1.1-1.1 1.8-2.6 1.8-1.3 0-2.3-.6-2.7-1.6"/>'),
    "reloj": '<circle cx="12" cy="12" r="8.5"/><path d="M12 7.2V12l3.2 2"/>',
    "documento": ('<path d="M6 3.5h8l4 4v13H6z"/><path d="M14 3.5v4h4"/><path d="M9 12.5h6M9 16h6"/>'),
    "enchufe": ('<path d="M9 3v5M15 3v5"/><path d="M6.5 8h11v3.5a5.5 5.5 0 0 1-11 0z"/><path d="M12 17v4"/>'),
    "usuario": '<circle cx="12" cy="8" r="3.8"/><path d="M4.5 20.2c.9-3.9 3.7-6.1 7.5-6.1s6.6 2.2 7.5 6.1"/>',
    "camion_mas": ('<path d="M2 8.6A1.6 1.6 0 0 1 3.6 7H12a1.6 1.6 0 0 1 1.6 1.6V16H2z"/>'
                   '<path d="M13.6 10h3.5l3 3.4V16h-6.5"/>'
                   '<circle cx="6.5" cy="17.6" r="2"/><circle cx="16.6" cy="17.6" r="2"/>'
                   '<path d="M18 3v5M15.5 5.5h5"/>'),
    "usuario_mas": ('<circle cx="10" cy="8" r="3.8"/><path d="M3.5 20.2c.9-3.9 3.4-6.1 6.5-6.1 1.2 0 2.3.3 3.2.8"/>'
                    '<path d="M18 14v6M15 17h6"/>'),
    "herramienta": ('<path d="M15.2 3.8a4.6 4.6 0 0 0-4.3 6.2L4.2 16.7a2 2 0 0 0 2.8 2.8L13.7 12.8'
                    'a4.6 4.6 0 0 0 6.2-4.3l-2.9 2.9-2.6-.4-.4-2.6 2.9-2.9a4.6 4.6 0 0 0-1.7-.7z"/>'),
    "revision": ('<path d="M9 4.5H6.5A1.5 1.5 0 0 0 5 6v13a1.5 1.5 0 0 0 1.5 1.5h11A1.5 1.5 0 0 0 19 19V6'
                 'a1.5 1.5 0 0 0-1.5-1.5H15"/><rect x="9" y="3" width="6" height="3.4" rx="1.2"/>'
                 '<path d="M8.8 13.4l2.3 2.3 4.2-4.6"/>'),
    "salir": '<path d="M10 4H5.5A1.5 1.5 0 0 0 4 5.5v13A1.5 1.5 0 0 0 5.5 20H10"/><path d="M15 8l4 4-4 4M19 12H9"/>',
}


def svg(nombre, tam=20, color="currentColor", ancho=1.8):
    return (f'<svg xmlns="http://www.w3.org/2000/svg" width="{tam}" height="{tam}" viewBox="0 0 24 24" '
            f'fill="none" stroke="{color}" stroke-width="{ancho}" stroke-linecap="round" '
            f'stroke-linejoin="round">{ICONOS[nombre]}</svg>')


def svg_uri(nombre):
    """El icono como data URI, para usarlo de mascara CSS (toma el color del texto)."""
    return "data:image/svg+xml;base64," + base64.b64encode(svg(nombre, 24, "#000").encode()).decode()


def logo(tam=40):
    return (f'<span class="tr-logo" style="width:{tam}px;height:{tam}px;border-radius:{tam * 0.3:.0f}px">'
            f'{svg("camion", int(tam * 0.6), "#FFFFFF", 1.9)}</span>')


def construir_css(iconos_menu, autenticado):
    css = Path(__file__).with_name("estilos.css").read_text(encoding="utf-8")
    chips = "".join(f".c-{n} {{ color: {c}; }} .c-{n} i {{ background: {c}; }}\n" for n, c in TONOS.items())
    css = css.replace("__CHIPS__", chips)
    for clave, valor in {
        "FONDO": FONDO, "LATERAL": LATERAL, "TARJETA": TARJETA, "CAMPO": CAMPO, "BORDE": BORDE, "TEXTO": TEXTO,
        "APAGADO": APAGADO, "ACENTO": ACENTO, "LILA": LILA, "TINTA": TINTA, "VERDE": TONOS["verde"],
    }.items():
        css = css.replace(f"__{clave}__", valor)
    for i, icono in enumerate(iconos_menu, start=1):
        css += (f'\n[data-testid="stSidebar"] [role="radiogroup"] > div:nth-of-type({i}) '
                f'{{ --icono: url("{svg_uri(icono)}"); }}')
    for i, icono in enumerate(["documento", "moneda", "alerta", "reloj"], start=1):
        css += (f'\n.st-key-kpis [data-testid="stColumn"]:nth-child({i}) [data-testid="stMetric"] '
                f'{{ --icono: url("{svg_uri(icono)}"); }}')
    for i, (fondo, texto) in enumerate(KPI_COLORES, start=1):
        css += (f'\n.st-key-kpis [data-testid="stColumn"]:nth-child({i}) [data-testid="stMetric"], '
                f'.st-key-sync_kpis [data-testid="stColumn"]:nth-child({i}) [data-testid="stMetric"] '
                f'{{ --kpi-bg: {fondo}; --kpi-fg: {texto}; }}')
    if not autenticado:
        css += ('\n[data-testid="stSidebar"], [data-testid="stSidebarCollapsedControl"], '
                '[data-testid="collapsedControl"] { display: none !important; }')
    return css


def inyectar_estilos(iconos_menu, autenticado):
    st.markdown(f"<style>{construir_css(iconos_menu, autenticado)}</style>", unsafe_allow_html=True)
