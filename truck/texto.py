import re
import unicodedata

PATRON_NOMBRE = re.compile(r"[A-Za-zÁÉÍÓÚÜÑáéíóúüñ][A-Za-zÁÉÍÓÚÜÑáéíóúüñ' -]*")


def clp(n):
    """Formatea un numero como pesos chilenos: $1.234.567"""
    return "$" + f"{int(round(n or 0)):,}".replace(",", ".")


def fecha(d):
    return d.strftime("%d-%m-%Y") if d else "—"


def nombre_titulo(texto):
    return " ".join((texto or "").split()).title()


def nombre_cliente(r):
    partes = [r.get("pnombre_cli"), r.get("snombre_cli"), r.get("appaterno_cli")]
    return " ".join(p for p in partes if p).title()


def sin_tildes(texto):
    """Minusculas y sin tildes, para buscar 'munoz' y encontrar 'Muñoz'."""
    base = unicodedata.normalize("NFKD", str(texto))
    return "".join(c for c in base if not unicodedata.combining(c)).casefold()


def limpiar_texto(texto):
    """Quita espacios sobrantes y deja el texto en mayúsculas, como están los datos de Oracle."""
    return " ".join((texto or "").split()).upper()


def formato_rut(rut):
    r = str(rut)
    return f"{int(r):,}".replace(",", ".") if r.isdigit() else r


def partir_rut(texto):
    """'12.345.678-5' -> (12345678, '5'). Lanza ValueError si el formato no sirve."""
    limpio = re.sub(r"[.\s]", "", texto or "").upper()
    m = re.fullmatch(r"(\d{7,8})-([0-9K])", limpio)
    if not m:
        raise ValueError("Escribe el RUT con guion y dígito verificador, por ejemplo 12.345.678-5.")
    return int(m.group(1)), m.group(2)


def telefono_o_error(texto, etiqueta, errores):
    """Devuelve el teléfono como número, None si está vacío, o agrega un error."""
    limpio = re.sub(r"[\s+]", "", texto or "")
    if not limpio:
        return None
    if not re.fullmatch(r"\d{7,15}", limpio):
        errores.append(f"{etiqueta}: escribe solo números, entre 7 y 15 dígitos.")
        return None
    return int(limpio)


def iniciales(nombre):
    partes = [p for p in str(nombre).split() if p]
    if not partes:
        return "?"
    return (partes[0][0] + (partes[-1][0] if len(partes) > 1 else "")).upper()


def detalle_multa(m):
    det = m.get("detalles", {})
    if "dias_retraso" in det:
        return f'{det["dias_retraso"]} día(s) de retraso'
    return det.get("descripcion") or "—"
