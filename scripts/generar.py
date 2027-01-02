#!/usr/bin/env python3
"""Genera el buscador local de forma determinista o comprueba su consistencia."""
import argparse
import json
from pathlib import Path
import re
import sys
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parent.parent
MARK = '@@FUENTES_JSON@@'
TERRITORY_MARK = '@@COBERTURA_JSON@@'
MUNICIPAL_MARK = '@@MUNICIPIOS_JSON@@'
CONTEXT_MARK = '@@CONTEXTO_JSON@@'
HOSTS = {
    'archivogeneral.carm.es',
    'archena.es',
    'archivo.murcia.es',
    'genae.org',
    'www.alicante.es',
    'www.almoradi.es',
    'www.elcampello.es',
    'archivodiocesano.com',
    'www.boe.es',
    'losalcazares.es',
    'www.aledo.es',
    'transparencia.cehegin.es',
    'archivo.mazarron.es',
    'www.regmurcia.com',
    'www.archivo.diputacionalicante.es',
    'censoarchivos.cultura.gob.es',
    'archivos.castillalamancha.es',
    'www.juntadeandalucia.es',
    'pares.cultura.gob.es',
    'internet.ahdv-geah.org',
    'artxiboa.mendezmende.org',
    'agn.navarra.es',
    'iglesianavarra.org',
    'aheb.albadoc.com',
    'www.familysearch.org',
}


def render(root=ROOT):
    rows = json.loads((root / 'fuentes.json').read_text(encoding='utf-8'))
    if not isinstance(rows, list):
        raise ValueError('fuentes.json debe contener una lista de registros')
    for row in rows:
        if not isinstance(row, dict) or not isinstance(row.get('url'), str):
            raise ValueError('Cada registro debe incluir una URL oficial')
        url = urlsplit(row['url'])
        campo_mirra_pdf = (
            row.get('ine') == '03051' and row.get('signatura') == '400/1'
            and row['url'] == 'https://archivo.diputacionalicante.es/fondos_digitalizados/CAMPO_MIRRA/400-1.PDF'
        )
        if url.scheme != 'https' or (url.netloc not in HOSTS and not campo_mirra_pdf):
            raise ValueError('URL fuera de los archivos oficiales del piloto')
        if row.get('estado_enlace') == 'aviso_certificado':
            if row.get('alternativa_url') not in {
                    'https://censoarchivos.cultura.gob.es/CensoGuia/fondoDetail.htm?id=607501',
                    'https://www.diputacionalicante.es/areas/archivo-diputacion/'} or not row.get('alternativa_etiqueta'):
                raise ValueError('Alternativa oficial no aprobada para el aviso de certificado')
    territorial = json.loads((root / 'territorios-ine.json').read_text(encoding='utf-8'))
    expected_codes = {f'{n:02}' for n in range(1, 53)}
    if set(territorial['territorios']) != expected_codes:
        raise ValueError('La relación territorial debe contener los 52 códigos INE')
    counts = dict.fromkeys(territorial['territorios'], 0)
    directory = json.loads((root / 'municipios-ine-03-30.json').read_text(encoding='utf-8'))
    towns = directory['municipios']
    town_counts = dict.fromkeys(towns, 0)
    if ({p: sum(k.startswith(p) for k in towns) for p in ('03', '30')} != {'03': 141, '30': 45}
            or len(towns) != 186 or any(len(k) != 5 or not k.isascii() or not k.isdigit()
                                       or not isinstance(n, str) or not n.strip() for k, n in towns.items())):
        raise ValueError('Marco municipal inválido: se esperan 141 códigos de Alicante y 45 de Murcia')
    seen = set()
    for row in rows:
        key = (row['archivo'], row['url'], row['serie'], row['signatura'])
        if key in seen:
            raise ValueError('Referencia repetida en el catálogo')
        seen.add(key)
        code, municipality = row.get('codigo_territorio'), row.get('ine')
        if code not in counts:
            raise ValueError('Código territorial INE inválido')
        if municipality and (not isinstance(municipality, str) or len(municipality) != 5
                             or not municipality.isascii() or not municipality.isdigit()
                             or municipality[:2] != code):
            raise ValueError('Código municipal INE incompatible con el territorio')
        if municipality and code in ('03', '30'):
            if municipality not in town_counts:
                raise ValueError('Código municipal ausente en la relación oficial INE')
            town_counts[municipality] += 1
        counts[code] += 1
    coverage = [dict(codigo=k, territorio=v, fichas=counts[k],
                     estado='Muestra parcial' if counts[k] else 'Sin fichas en este corte')
                for k, v in territorial['territorios'].items()]
    municipal = [dict(codigo=k, municipio=v, fichas=town_counts[k]) for k, v in towns.items()]
    context = json.loads((root / 'contexto-municipal.json').read_text(encoding='utf-8'))
    if not isinstance(context, list):
        raise ValueError('contexto-municipal.json debe contener una lista')
    for item in context:
        if (not isinstance(item, dict)
                or any(not isinstance(item.get(k), str) for k in
                       ('ine', 'municipio', 'tipo', 'signatura', 'url', 'nota', 'clase', 'fechas_literal'))
                or item['ine'] not in towns
                or item['clase'] not in ('Custodia y consulta', 'Jurisdicción histórica', 'Índice externo')):
            raise ValueError('Orientación municipal no válida')
        if 'cobertura_indice_url' in item and (item['clase'] != 'Índice externo'
                                               or item['cobertura_indice_url'] != 'https://genae.org/cobertura/localidad/20'):
            raise ValueError('URL de cobertura de índice no aprobada')
        context_url = urlsplit(item['url'])
        borm_historical_route = (
            item['clase'] == 'Jurisdicción histórica'
            and item['ine'] == '30902'
            and item['url'] == 'https://www.borm.es/eli/es-mc/d/1983/10/13/77/dof/spa/pdf'
        )
        if context_url.scheme != 'https' or (context_url.netloc not in HOSTS and not borm_historical_route):
            raise ValueError('URL de orientación no oficial')
    template = (root / 'buscador.html.in').read_text(encoding='utf-8')
    if any(template.count(marker) != 1 for marker in (MARK, TERRITORY_MARK, MUNICIPAL_MARK, CONTEXT_MARK)):
        raise ValueError('La plantilla debe contener exactamente un marcador de datos')
    # Evita, entre otros casos, que un valor de datos pueda cerrar el bloque JSON.
    embedded = json.dumps(rows, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')
    coverage_json = json.dumps(coverage, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')
    municipal_json = json.dumps(municipal, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')
    context_json = json.dumps(context, ensure_ascii=False, separators=(',', ':')).replace('<', r'\u003c')
    return template.replace(MARK, embedded).replace(TERRITORY_MARK, coverage_json).replace(MUNICIPAL_MARK, municipal_json).replace(CONTEXT_MARK, context_json).encode('utf-8')


# Un rollo cubre un libro o unos pocos: un rango de decadas con un solo DGS promete continuidad que puede no
# tener. El indice localiza la unidad, no prueba lo que hay dentro, asi que la ficha tiene que decir como lo sabe.
DGS_RE = re.compile(r'DGS\s*(\d{7})', re.IGNORECASE)
LONG_RANGE_YEARS = 20
CONTINUITY_FIELD = 'rango_continuo_comprobado'


def _years(row):
    """(desde, hasta) as integers, or None when either side is not a plain year."""
    try:
        return int(str(row.get('desde'))), int(str(row.get('hasta')))
    except (TypeError, ValueError):
        return None


def range_warnings(rows):
    """Avisos, nunca rechazos: una ficha con DGS y un rango largo que no dice si la cobertura es continua.

    La regla avisa y no rechaza: el catalogo sigue generandose. El mensaje dice que falta y por que, para que
    quien escriba la ficha sepa que campo poner y de donde sale la duda."""
    out = []
    for number, row in enumerate(rows, 1):
        match = DGS_RE.search(str(row.get('signatura') or ''))
        span = _years(row)
        if not match or span is None:
            continue
        desde, hasta = span
        if hasta - desde <= LONG_RANGE_YEARS:
            continue
        if isinstance(row.get(CONTINUITY_FIELD), bool):
            continue
        out.append(
            f'fila {number} ({row.get("punto")} · {row.get("serie")}, DGS {match.group(1)}): '
            f'el indice da un rango de {hasta - desde} anios en un solo DGS y la ficha no dice si la cobertura '
            f'es continua. Anade `{CONTINUITY_FIELD}` (true si los items no dejan hueco, false si lo dejan) y, '
            f'cuando sea false, la marca de no continuidad en `precision_fecha`. Un rango largo con un DGS '
            f'promete continuidad que el indice no prueba.')
    return out


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--check', action='store_true', help='No escribe; falla si index.html no coincide')
    args = parser.parse_args()
    dest = ROOT / 'index.html'
    try:
        for warning in range_warnings(json.loads((ROOT / 'fuentes.json').read_text(encoding='utf-8'))):
            print(f'aviso: {warning}', file=sys.stderr)
        expected = render()
        if args.check:
            if not dest.is_file() or dest.read_bytes() != expected:
                print('index.html no coincide. Ejecuta python3 scripts/generar.py.', file=sys.stderr)
                return 1
        else:
            dest.write_bytes(expected)
    except (OSError, ValueError) as exc:
        print(exc, file=sys.stderr)
        return 1
    return 0


if __name__ == '__main__':
    sys.exit(main())
