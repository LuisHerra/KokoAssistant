#!/usr/bin/env python3
"""
cambiar_fecha.py — Cambia la fecha de modificación (y opcionalmente de acceso) de un archivo.

Uso:
    python cambiar_fecha.py <archivo> <fecha> [--acceso]

Ejemplos:
    python cambiar_fecha.py documento.txt "2024-06-15 10:30:00"
    python cambiar_fecha.py foto.jpg "2023-12-31 23:59:59" --acceso
    python cambiar_fecha.py informe.pdf "2025-01-01"
"""

import os
import sys
import argparse
import time
from datetime import datetime


FORMATOS = [
    "%Y-%m-%d %H:%M:%S",
    "%Y-%m-%d %H:%M",
    "%Y-%m-%d",
    "%d/%m/%Y %H:%M:%S",
    "%d/%m/%Y %H:%M",
    "%d/%m/%Y",
]


def parsear_fecha(texto: str) -> float:
    """Convierte una cadena de texto a timestamp Unix."""
    for fmt in FORMATOS:
        try:
            dt = datetime.strptime(texto, fmt)
            return dt.timestamp()
        except ValueError:
            continue
    formatos_ejemplo = "\n  ".join(FORMATOS)
    raise ValueError(
        f"Formato de fecha no reconocido: '{texto}'\n"
        f"Formatos aceptados:\n  {formatos_ejemplo}"
    )


def cambiar_fecha(ruta: str, nueva_fecha: str, cambiar_acceso: bool = False) -> None:
    """Modifica las marcas de tiempo del archivo indicado."""
    if not os.path.exists(ruta):
        raise FileNotFoundError(f"Archivo no encontrado: '{ruta}'")

    timestamp_nuevo = parsear_fecha(nueva_fecha)

    # Obtener la fecha de acceso actual para no modificarla (salvo que se indique)
    stat = os.stat(ruta)
    tiempo_acceso = timestamp_nuevo if cambiar_acceso else stat.st_atime

    os.utime(ruta, (tiempo_acceso, timestamp_nuevo))

    # Verificar el cambio
    dt_nueva = datetime.fromtimestamp(timestamp_nuevo)
    print(f"✓ Fecha de modificación actualizada correctamente")
    print(f"  Archivo  : {os.path.abspath(ruta)}")
    print(f"  Nueva fecha de modificación: {dt_nueva.strftime('%Y-%m-%d %H:%M:%S')}")
    if cambiar_acceso:
        print(f"  Nueva fecha de acceso      : {dt_nueva.strftime('%Y-%m-%d %H:%M:%S')}")


def main():
    parser = argparse.ArgumentParser(
        description="Cambia la fecha de modificación de un archivo.",
        formatter_class=argparse.RawDescriptionHelpFormatter,
        epilog="""
Ejemplos:
  python cambiar_fecha.py notas.txt "2024-06-15 10:30:00"
  python cambiar_fecha.py foto.jpg "2023-12-31" --acceso
  python cambiar_fecha.py informe.pdf "01/01/2025 08:00"
        """
    )
    parser.add_argument("archivo", help="Ruta al archivo a modificar")
    parser.add_argument(
        "fecha",
        help='Nueva fecha. Formatos: "YYYY-MM-DD HH:MM:SS", "YYYY-MM-DD", "DD/MM/YYYY HH:MM:SS", "DD/MM/YYYY"'
    )
    parser.add_argument(
        "--acceso",
        action="store_true",
        help="Cambiar también la fecha de último acceso (por defecto solo se cambia la de modificación)"
    )

    args = parser.parse_args()

    try:
        cambiar_fecha(args.archivo, args.fecha, args.acceso)
    except FileNotFoundError as e:
        print(f"✗ Error: {e}", file=sys.stderr)
        sys.exit(1)
    except ValueError as e:
        print(f"✗ Error de formato: {e}", file=sys.stderr)
        sys.exit(1)
    except PermissionError:
        print(f"✗ Sin permisos para modificar: '{args.archivo}'", file=sys.stderr)
        sys.exit(1)


if __name__ == "__main__":
    main()
