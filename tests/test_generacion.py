import json
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
PATTERN = r'<script id="dataset" type="application/json">(.*?)</script>'


def run(root, *args):
    return subprocess.run([sys.executable, 'scripts/generar.py', *args], cwd=root, capture_output=True)


class Generacion(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        for filename in ('fuentes.json', 'territorios-ine.json', 'municipios-ine-03-30.json', 'buscador.html.in', 'index.html', 'contexto-municipal.json'):
            shutil.copyfile(ROOT / filename, self.root / filename)
        (self.root / 'scripts').mkdir()
        shutil.copyfile(ROOT / 'scripts/generar.py', self.root / 'scripts/generar.py')
        self.data = self.root / 'fuentes.json'
        self.html = self.root / 'index.html'

    def test_archivo_versionado_y_datos_coinciden(self):
        self.assertEqual(run(self.root, '--check').returncode, 0)
        embedded = re.search(PATTERN, self.html.read_text(encoding='utf-8'), re.S).group(1)
        self.assertEqual(json.loads(embedded), json.loads(self.data.read_text(encoding='utf-8')))

    def test_datos_editados_fallan_sin_reescribir_y_regenerar_los_refleja(self):
        old = self.html.read_bytes()
        rows = json.loads(self.data.read_text(encoding='utf-8'))
        rows[0]['nota'] = '</script><p>nota de prueba</p>'
        self.data.write_text(json.dumps(rows), encoding='utf-8')
        self.assertEqual(run(self.root, '--check').returncode, 1)
        self.assertEqual(self.html.read_bytes(), old)
        self.assertEqual(run(self.root).returncode, 0)
        self.assertEqual(run(self.root, '--check').returncode, 0)
        generated = self.html.read_text(encoding='utf-8')
        self.assertNotIn(rows[0]['nota'], generated)
        self.assertEqual(json.loads(re.search(PATTERN, generated, re.S).group(1)), rows)

    def _with_row(self, row):
        rows = json.loads(self.data.read_text(encoding='utf-8'))
        rows.append(row)
        self.data.write_text(json.dumps(rows, ensure_ascii=False), encoding='utf-8')
        return rows

    def test_avisa_de_un_rango_largo_con_un_solo_dgs_sin_decir_la_cobertura(self):
        self._with_row({'municipio': 'Murcia', 'ine': '30030', 'provincia': 'Murcia', 'codigo_territorio': '30',
                        'relacion_territorial': 'municipio de la ficha', 'punto': 'Inventada', 'serie': 'Bautismos',
                        'desde': '1900', 'hasta': '1950', 'signatura': 'DGS 9999999', 'acceso': 'Solo ficha',
                        'url': 'https://www.familysearch.org/records/images/search-results?imageGroupNumbers=9999999', 'archivo': 'FamilySearch (microfilm); el original lo custodia la parroquia', 'nota': 'ficha inventada de prueba'})
        run(self.root)  # regenera: el aviso no impide escribir
        result = run(self.root, '--check')
        self.assertEqual(result.returncode, 0)
        self.assertIn('aviso:', result.stderr.decode())
        self.assertIn('DGS 9999999', result.stderr.decode())
        self.assertIn('rango de 50 anios', result.stderr.decode())
        self.assertIn('rango_continuo_comprobado', result.stderr.decode())

    def test_no_avisa_cuando_la_ficha_dice_si_la_cobertura_es_continua(self):
        self._with_row({'municipio': 'Murcia', 'ine': '30030', 'provincia': 'Murcia', 'codigo_territorio': '30',
                        'relacion_territorial': 'municipio de la ficha', 'punto': 'Inventada', 'serie': 'Bautismos',
                        'desde': '1900', 'hasta': '1950', 'signatura': 'DGS 9999999', 'acceso': 'Solo ficha',
                        'url': 'https://www.familysearch.org/records/images/search-results?imageGroupNumbers=9999999', 'archivo': 'FamilySearch (microfilm); el original lo custodia la parroquia', 'nota': 'ficha inventada de prueba',
                        'rango_continuo_comprobado': False})
        result = run(self.root, '--check')
        self.assertNotIn('aviso:', result.stderr.decode())

    def test_un_rango_corto_con_dgs_no_avisa(self):
        self._with_row({'municipio': 'Murcia', 'ine': '30030', 'provincia': 'Murcia', 'codigo_territorio': '30',
                        'relacion_territorial': 'municipio de la ficha', 'punto': 'Inventada', 'serie': 'Bautismos',
                        'desde': '1900', 'hasta': '1910', 'signatura': 'DGS 9999999', 'acceso': 'Solo ficha',
                        'url': 'https://www.familysearch.org/records/images/search-results?imageGroupNumbers=9999999', 'archivo': 'FamilySearch (microfilm); el original lo custodia la parroquia', 'nota': 'ficha inventada de prueba'})
        result = run(self.root, '--check')
        self.assertNotIn('aviso:', result.stderr.decode())

    def test_cobertura_procede_de_fichas_y_conserva_todo_el_marco_ine(self):
        html = self.html.read_text(encoding='utf-8')
        content = re.search(r'<script id="coverage-data" type="application/json">(.*?)</script>', html, re.S)
        coverage = {r['codigo']: r for r in json.loads(content.group(1))}
        self.assertEqual(set(coverage), {f'{n:02}' for n in range(1, 53)})
        self.assertEqual({k: v['fichas'] for k, v in coverage.items() if v['fichas']}, {'01': 2, '02': 2, '03': 22, '04': 2, '16': 1, '18': 2, '20': 3, '30': 221, '31': 2, '47': 1, '48': 1})
        self.assertEqual(coverage['51']['estado'], 'Sin fichas en este corte')

    def test_lote_norte_no_promueve_indice_o_guia_a_unidad_anual(self):
        rows = json.loads(self.data.read_text(encoding='utf-8'))
        north = [r for r in rows if r['codigo_territorio'] in ('01', '20', '31', '48')]
        self.assertEqual(len(north), 8)
        self.assertTrue(all(not r['fecha_apta_para_filtro'] for r in north))
        self.assertTrue(all(r['acceso'] != 'Imágenes abiertas' for r in north))
        self.assertEqual([r['ine'] for r in north if r['ine']], ['20016'] * 3)
        self.assertEqual([r['signatura'] for r in north if r['signatura']], ['ES.01059.AHPA/2.2.2.1'])

    def test_aia_enlaza_la_guia_oficial_sin_promover_acceso_en_linea(self):
        html = self.html.read_text(encoding='utf-8')
        embedded = re.search(PATTERN, html, re.S).group(1)
        aia = [r for r in json.loads(embedded) if r['ine'] == '20016']
        self.assertEqual(len(aia), 3)
        self.assertEqual({r['url'] for r in aia}, {
            'https://artxiboa.mendezmende.org/es/fondos-documentales/parroquias-indizadas.html'})
        self.assertEqual({r['acceso'] for r in aia}, {'Índice en sala con cita'})
        self.assertEqual({(r['desde'], r['hasta']) for r in aia}, {
            ('1634', '1900'), ('1626', '1900'), ('1733', '1900')})
        self.assertTrue(all(not r['fecha_apta_para_filtro'] for r in aia))

    def test_municipios_separan_marco_de_presencia_documental(self):
        html = self.html.read_text(encoding='utf-8')
        content = re.search(r'<script id="municipal-data" type="application/json">(.*?)</script>', html, re.S)
        by_code = {r['codigo']: r for r in json.loads(content.group(1))}
        self.assertEqual(len(by_code), 186)
        self.assertEqual(sum(k.startswith('03') and bool(v['fichas']) for k, v in by_code.items()), 16)
        self.assertEqual(sum(k.startswith('30') and bool(v['fichas']) for k, v in by_code.items()), 44)
        self.assertEqual(by_code['03055']['municipio'], 'Catral')
        self.assertEqual(by_code['03059']['municipio'], 'Crevillent')
        self.assertEqual(by_code['03059']['fichas'], 0)
        self.assertEqual(by_code['03118']['fichas'], 1)

    def test_el_campello_usa_fechas_de_guia_no_signaturas_de_unidad(self):
        data = json.loads(self.data.read_text(encoding='utf-8'))
        rows = [r for r in data if r['ine'] == '03050']
        self.assertEqual(len(rows), 5)
        self.assertEqual({(r['serie'], r['desde'], r['hasta']) for r in rows}, {
            ('Libros de Actas de Plenos', '1904', '2012'),
            ('Libros - Padrones de Habitantes', '1931', '2008'),
            ('Quintas', '1931', '1998'), ('Deslindes', '1871', '1998'),
            ('Padrones de contribución', '1893', '2011')})
        self.assertTrue(all(r['nivel'] == 'Serie en guía' and r['acceso'] == 'Guía oficial'
                            and not r['signatura'] and not r['fecha_apta_para_filtro'] for r in rows))
        self.assertFalse(any(r['ine'] == '30902' for r in data))
        ctx = json.loads((self.data.parent / 'contexto-municipal.json').read_text(encoding='utf-8'))
        self.assertEqual(sum(r['ine'] == '30902' and r['signatura'] == 'BOE-A-1989-23069' for r in ctx), 1)

    def test_piloto_murcia_limita_catalogo_tabla_y_jurisdiccion(self):
        rows = json.loads(self.data.read_text(encoding='utf-8'))
        for cota in ('HACIENDA,3909', 'NOT,1815/f.161r', 'DIP,3492/07', 'BENEFICENCIA,15920'):
            self.assertEqual(sum(r['signatura'] == cota for r in rows), 1)
        notarial, = [r for r in rows if r['signatura'] == 'NOT,3048/45']
        self.assertEqual((notarial['desde'], notarial['hasta'], notarial['nivel'], notarial['acceso']),
                         ('1751', '1751', 'Unidad', 'Solo ficha'))
        self.assertIn('12/08/1751', notarial['nota'])
        copia, = [r for r in rows if r['signatura'] == 'FR,CD-318']
        self.assertEqual((copia['ine'], copia['acceso'], copia['custodia_tipo']),
                         ('30037', 'Solo ficha', 'Reproducción'))
        self.assertFalse(any(r['ine'] == '30902' for r in rows))
        ph_pdf = 'https://archivo.murcia.es/Shared/RootFolder/Cuadro/09._PADRONES_Y_CENSOS_Tabla.pdf'
        table_entries = [r for r in rows if r['url'] == ph_pdf]
        self.assertEqual(len(table_entries), 15)
        self.assertTrue(all(r['acceso'] == 'Unidad en inventario' for r in table_entries))
        context = json.loads((self.root / 'contexto-municipal.json').read_text(encoding='utf-8'))
        self.assertEqual({r['ine'] for r in context if r['url'] == ph_pdf}, {'30030', '30901'})
        self.assertTrue(all(r['clase'] == 'Custodia y consulta' for r in context if r['url'] == ph_pdf))
        with self.subTest('No autorizar otras URLs de BORM'):
            antecedente, = [r for r in context if r['signatura'] == 'Decreto 77/1983']
            antecedente['url'] = 'https://www.borm.es/otra-ruta'
            (self.root / 'contexto-municipal.json').write_text(json.dumps(context), encoding='utf-8')
            self.assertEqual(run(self.root).returncode, 1)

    def test_murcia_02_cotejo_documental_sin_cobertura_inferida(self):
        rows = json.loads(self.data.read_text(encoding='utf-8'))
        expected = {'FR,AGS,R-17/1': '30016', 'DIP,3604/08': '30016', 'FR,AGS,R-59/5': '30016',
                    'FR,AGS,R-103/3': '30024', 'DIP,3595/08': '30024', 'HACIENDA,48396/22': '30024',
                    'FR,AGS,R-16/30': '30005', 'DIP,3492/08,02': '30005', 'DIP,1057/6': '30005',
                    'HACIENDA,3867': '30027', 'DIP,3642/02,01': '30027', 'DIP,7910/f.1387r-1389v': '30027'}
        lot = [r for r in rows if r['signatura'] in expected]
        self.assertEqual(len(lot), 12)
        selected = {r['signatura']: r for r in lot}
        self.assertEqual({k: v['ine'] for k, v in selected.items()}, expected)
        self.assertEqual(len({r['url'] for r in lot}), 12)
        self.assertEqual(sum(r['acceso'] == 'Acceso digital descrito' for r in lot), 9)
        self.assertTrue(all(r['acceso'] in {'Acceso digital descrito', 'Solo ficha'} for r in lot))
        for key, literal in [('FR,AGS,R-17/1', '07–13/06/1586'), ('FR,AGS,R-16/30', '30/04–07/05/1586')]:
            r = selected[key]
            self.assertEqual((r['desde'], r['hasta'], r['fecha_documento_literal']), ('1586','1586',literal))
            self.assertIn('1579–1584', r['contenido_fechas_literal'])
        r = selected['DIP,1057/6']
        self.assertEqual((r['nivel'],r['fecha_documento_literal']),('Fracción de serie','26/07/1875–04/08/1884'))
        self.assertFalse(r['fecha_apta_para_filtro'])
        self.assertIn('1.013 imágenes', selected['HACIENDA,3867']['nota'])
        self.assertEqual(selected['HACIENDA,3867']['serie'], 'Catastro de Ensenada')
        self.assertEqual(selected['DIP,3642/02,01']['serie'], 'Quintas')
        self.assertEqual(sum(r['signatura'] == 'DIP,3642/02,02' for r in rows), 1)
        self.assertEqual(selected['DIP,7910/f.1387r-1389v']['serie'], 'Censo electoral')
        self.assertEqual(sum(r['signatura'] == 'NOT,3048/45' for r in rows), 1)

    def test_detalles_de_unidad_reproduccion_y_fondo_no_se_confunden(self):
        rows = json.loads(self.data.read_text(encoding='utf-8'))
        beniel, = [r for r in rows if r['signatura'] == 'DIP,4749/01,02']
        self.assertEqual((beniel['ine'], beniel['desde'], beniel['hasta'], beniel['nivel']),
                         ('30010', '1915', '1915', 'Unidad'))
        self.assertEqual(beniel['custodia_tipo'], 'Copia certificada')
        self.assertEqual(beniel['acceso'], 'Solo ficha')
        gineta, = [r for r in rows if r['signatura'] == 'FR,AGS,R-16/25']
        self.assertEqual((gineta['ine'], gineta['desde'], gineta['hasta'], gineta['nivel']),
                         ('02035', '1552', '1554', 'Unidad'))
        self.assertEqual(gineta['fecha_documento_literal'], '6–24 de agosto de 1555')
        self.assertEqual(gineta['custodia_tipo'], 'Microfilm')
        self.assertEqual(gineta['custodia_original'], 'Archivo General de Simancas')
        self.assertEqual(gineta['signatura_original'], 'AGS, EH, leg. 31, fol. 38')
        self.assertFalse(gineta['fecha_apta_para_filtro'])
        fondo, = [r for r in rows if r['ine'] == '04053']
        self.assertEqual((fondo['nivel'], fondo['desde'], fondo['hasta']), ('Fondo', '1739', '2015'))
        self.assertFalse(fondo['fecha_apta_para_filtro'])
        self.assertFalse(fondo['signatura'])

    def test_custodia_y_tramos_no_acreditan_cobertura_anual(self):
        rows = json.loads(self.data.read_text(encoding='utf-8'))
        ori = next(r for r in rows if r['ine'] == '03099')
        self.assertEqual(ori['codigo_territorio'], '03')
        self.assertEqual(ori['archivo'], 'Archivo General de la Región de Murcia')
        self.assertFalse(any(r['ine'] == '03049' for r in rows))
        alb = next(r for r in rows if r['ine'] == '03005')
        self.assertIn('Crevillent', alb['archivo'])
        self.assertFalse(any(r['ine'] == '03059' for r in rows))

    def test_censo_electoral_distingue_inventario_y_ficha_directa(self):
        rows = json.loads(self.data.read_text(encoding='utf-8'))
        census = [r for r in rows if r['serie'] == 'Censo electoral' and r['desde'] == '1922']
        self.assertEqual(len(census), 42)
        self.assertEqual(len({r['ine'] for r in census}), 42)
        self.assertEqual(sum(r['acceso'] == 'Unidad en inventario' for r in census), 39)
        self.assertTrue(all(r['fecha_apta_para_filtro'] and r['desde'] == r['hasta'] == '1922'
                            and r['acceso'] != 'Imágenes abiertas' for r in census))
        self.assertEqual({r['ine'] for r in census} & {'30033', '30901', '30902'}, set())

    def test_quintas_y_amillaramientos_no_confunden_inventario_serie_e_imagenes(self):
        rows = json.loads(self.data.read_text(encoding='utf-8'))
        lote = [r for r in rows if r['provincia'] == 'Murcia'
                and r['serie'] in {'Quintas: expediente general', 'Quintas', 'Amillaramientos'}]
        self.assertEqual(len(lote), 107)
        by_access = {a: sum(r['acceso'] == a for r in lote) for a in ['Unidad en inventario', 'Solo ficha', 'Serie descrita', 'Acceso digital descrito']}
        self.assertEqual(by_access, {'Unidad en inventario': 88, 'Solo ficha': 10, 'Serie descrita': 6, 'Acceso digital descrito': 3})
        self.assertEqual(sum(r['fecha_apta_para_filtro'] for r in lote), 101)
        self.assertTrue(all(not r['desde'] and not r['hasta'] for r in lote if r['nivel'] == 'Serie'))
        self.assertTrue(all('no ficha individual' in r['etiqueta_enlace'] for r in lote if r['acceso'] in {'Unidad en inventario','Serie descrita'}))
        self.assertEqual({r['ine'] for r in lote} & {'30033', '30901', '30902'}, set())

    def test_campo_mirra_400_1_es_una_unidad_sin_cobertura_anual(self):
        rows = json.loads(self.data.read_text(encoding='utf-8'))
        unit, = [r for r in rows if r['ine'] == '03051' and r['signatura'] == '400/1']
        self.assertEqual(unit['serie'], 'Actas del Ayuntamiento Pleno')
        self.assertEqual(unit['acceso'], 'PDF público cotejado en parte')
        self.assertEqual((unit['desde'], unit['hasta']), ('1836', '1838'))
        self.assertFalse(unit['fecha_apta_para_filtro'])
        self.assertIn('1839 y 1840', unit['nota'])
        self.assertEqual(run(self.root).returncode, 0)
        official = unit['url']
        for field, invalid in [('ine', '03053'), ('signatura', '400/13'),
                               ('url', official + '?extra=1'), ('url', official.replace('https:', 'http:'))]:
            with self.subTest(field=field):
                changed = [dict(row, **{field: invalid}) if row is unit else row for row in rows]
                self.data.write_text(json.dumps(changed), encoding='utf-8')
                self.assertEqual(run(self.root).returncode, 1)

    def test_tres_quintas_con_ficha_individual_y_sin_acceso_a_imagen(self):
        rows = json.loads(self.data.read_text(encoding='utf-8'))
        entries = {
            ('30002', 'DIP,3627/02,02'): ('5161141', '1897'),
            ('30003', 'DIP,3627/03,02'): ('5161145', '1897'),
            ('30004', 'DIP,3645/04,02'): ('5255858', '1899'),
        }
        for (ine, ref), (record, year) in entries.items():
            with self.subTest(ine=ine, ref=ref):
                row, = [r for r in rows if (r['ine'], r['signatura']) == (ine, ref)]
                self.assertEqual((row['desde'], row['hasta']), (year, year))
                self.assertEqual((row['nivel'], row['acceso']), ('Unidad documental compuesta', 'Solo ficha'))
                self.assertEqual(row['url'], 'https://archivogeneral.carm.es/archivoGeneral/'
                                             f'arg.detalle_documento?idDetalle={record}')
                self.assertIn('no hay imágenes', row['nota'])

    def test_ocho_fichas_murcia_separan_catalogo_de_cobertura_y_de_imagenes(self):
        rows = json.loads(self.data.read_text(encoding='utf-8'))
        expected = {
            'AMCT AP00039': ('30016', '3477', 'Actas capitulares'),
            'AMCI LEG-160-D-01': ('30019', '6003', 'Libro de elección de oficios'),
            'AMMUL LEG 1, N 1': ('30029', '2955', 'Actas capitulares'),
            'AMMUL LEG 6, N 1': ('30029', '5356', 'Actas capitulares'),
            'AMCE CAC SECCIÓN 1º LEGAJO 3 Nº 1_1': ('30017', '3130', 'Actas capitulares'),
            'AMCE LAC SECCIÓN 1ª LEGAJO 134 Nº 2': ('30017', '3149', 'Actas capitulares'),
            'AMCE INVENTARIO 167': ('30017', '3836', 'Expediente de roturación de tierras baldías'),
            'DIP,5221/39,01': ('30039', '5251084', 'Quintas: relación de soldados ingresados en Caja'),
        }
        for ref, (ine, rid, serie) in expected.items():
            with self.subTest(ref=ref):
                row, = [r for r in rows if r.get('signatura') == ref]
                self.assertEqual((row['ine'], row['serie'], row['acceso']), (ine, serie, 'Solo ficha'))
                if rid == '5251084':
                    self.assertTrue(row['url'].endswith(f'idDetalle={rid}'))
                    self.assertEqual((row['nivel'], row['desde'], row['hasta']),
                                     ('Unidad documental simple', '1887', '1887'))
                    self.assertIn('no un expediente general', row['nota'])
                else:
                    self.assertIn(f'&id={rid}&', row['url'])
                    self.assertEqual(row['nivel'], 'Unidad documental compuesta')
                    self.assertIn('no se abrieron imágenes', row['nota'].lower())
                    self.assertIn('visor y PDF', row['nota'])
                self.assertEqual(row['fecha_apta_para_filtro'], rid in {'3149', '5251084'})
        discrepante, = [r for r in rows if r.get('signatura') == 'AMCE INVENTARIO 167']
        self.assertEqual((discrepante['fecha_documento_literal'], discrepante['desde'], discrepante['hasta']),
                         ('1605-01-21', '1605', '1605'))
        self.assertIn('01/04/1605', discrepante['nota'])
        self.assertNotIn('idDetalle=2283004', {r['url'].split('?', 1)[-1] for r in rows})

    def test_cotejo_parcial_y_fecha_de_ficha_no_son_cobertura_del_original(self):
        rows = {r['signatura']: r for r in json.loads(self.data.read_text(encoding='utf-8'))}
        actas = rows['oai:aledo.es:mirath-00032']
        deslinde = rows['oai:aledo.es:mirath-00055']
        self.assertEqual(actas['acceso'], 'PDF público cotejado en parte')
        self.assertIn('páginas 1 y 2', actas['nota'])
        self.assertEqual((deslinde['ine'], deslinde['desde'], deslinde['hasta'], deslinde['fechas_literal_catalogo']), ('30006', '', '', '1797'))
        self.assertFalse(deslinde['fecha_apta_para_filtro'])
        self.assertNotIn('DIP,3995', rows)
        self.assertEqual(rows['HACIENDA,3835/1']['acceso'], 'Visor o descarga enlazados')
        self.assertEqual(rows['DIP,7457/13']['acceso'], 'Solo ficha')

    def test_contexto_legal_y_de_custodia_no_entra_en_recuentos(self):
        rows = {r['signatura']: r for r in json.loads(self.data.read_text(encoding='utf-8'))}
        context = json.loads((self.data.parent / 'contexto-municipal.json').read_text(encoding='utf-8'))
        self.assertEqual(len(context), 15)
        pointed_units = [r for r in context if r['signatura'] and r['signatura'] in rows]
        self.assertEqual({r['signatura'] for r in pointed_units}, {'FR,CD-318', 'DIP,3965/02,01'})
        self.assertTrue(all(r['ine'] == '30902' and rows[r['signatura']]['ine'] == '30037' and
                            r['url'] == rows[r['signatura']]['url'] for r in pointed_units))
        self.assertFalse(any(r['ine'] == '30902' for r in rows.values()))
        self.assertEqual(rows['ES.30033.AM/1']['nivel'], 'Fondo')
        santomera = rows['AMMU LEG-1060-N-2-1']
        self.assertEqual(santomera['fechas_literal_catalogo'], '[1786]')
        self.assertIn('Ayuntamiento de Murcia', santomera['nota'])
        self.assertFalse(santomera['fecha_apta_para_filtro'])

    def test_tres_referencias_alicantinas_no_son_tres_municipios_ni_unidades(self):
        rows = json.loads(self.data.read_text(encoding='utf-8'))
        lot = [r for r in rows if r['punto'] in {'Archivo Histórico Provincial de Alicante',
                                                'Archivo Municipal de Alicante', 'Archivo Histórico Diocesano de Orihuela'}]
        self.assertEqual(len(lot), 3)
        self.assertEqual([r['ine'] for r in lot], ['', '03014', ''])
        self.assertEqual([r['nivel'] for r in lot], ['Fondo', 'Guía de fondos', 'Guía de sección'])
        self.assertTrue(all(not r['fecha_apta_para_filtro'] and not r['desde'] and not r['hasta'] for r in lot))

    def test_mazarron_directo_y_beniel_externo_no_se_promueven_a_imagenes(self):
        rows = json.loads(self.data.read_text(encoding='utf-8'))
        matches = [r for r in rows if r['ine'] == '30026' and r['serie'] == 'Padrones de vecindario']
        self.assertEqual(len(matches), 1)
        self.assertEqual((matches[0]['signatura'], matches[0]['desde'], matches[0]['hasta'], matches[0]['acceso']),
                         ('LEG 386 Nº1', '1787', '1787', 'Solo ficha'))
        self.assertFalse(any(r['ine'] == '30010' and r['serie'].startswith('Matrimonios') for r in rows))
        context = json.loads((self.data.parent / 'contexto-municipal.json').read_text(encoding='utf-8'))
        beniel, = [r for r in context if r['ine'] == '30010']
        self.assertEqual((beniel['clase'], beniel['fechas_literal']), ('Índice externo', '1822–1840'))
        self.assertIn('ni acredita acceso a imágenes', beniel['nota'])

    def test_padrones_de_murcia_conservan_productor_y_toponimos_sin_duplicados(self):
        rows = json.loads(self.data.read_text(encoding='utf-8'))
        lot = [r for r in rows if r['signatura'].startswith('PH ') and r.get('toponimos_historicos')]
        self.assertEqual({r['signatura'] for r in lot},
                         {f'PH {n}' for n in (3, 7, 12, 28, 29, 44, 47, 68, 72, 80, 87, 96, 102, 133, 137, 152, 154, 170, 172, 193, 196, 227, 230, 259, 262, 282)})
        self.assertEqual(len(lot), 26)
        self.assertTrue(all(r['ine'] == '30030' and 'Ayuntamiento de Murcia' in r['relacion_territorial'] for r in lot))
        self.assertEqual(sum('El Raal' in r['toponimos_historicos'] for r in lot), 17)
        self.assertEqual(sum('Santomera' in r['toponimos_historicos'] for r in lot), 17)
        self.assertEqual(sum(r['acceso'] == 'Unidad en inventario' for r in lot), 15)

    def test_padrones_1925_a_1945_enlazan_inventario_sin_supuestos_de_acceso(self):
        rows = json.loads(self.data.read_text(encoding='utf-8'))
        expected = {'PH 96': ('1925', 'Santomera'), 'PH 137': ('1930', 'Santomera'),
                    'PH 154': ('1935', 'Santomera'), 'PH 170': ('1945', 'El Raal'),
                    'PH 172': ('1945', 'Santomera')}
        selected = [r for r in rows if r['signatura'] in expected]
        self.assertEqual(len(selected), 5)
        for r in selected:
            year, place = expected[r['signatura']]
            with self.subTest(reference=r['signatura']):
                self.assertEqual((r['ine'], r['desde'], r['hasta'], r['toponimos_historicos']), ('30030', year, year, [place]))
                self.assertEqual(r['acceso'], 'Unidad en inventario')
                self.assertEqual(r['url'], 'https://archivo.murcia.es/Shared/RootFolder/Cuadro/09._PADRONES_Y_CENSOS_Tabla.pdf')
                self.assertIn('No se comprobó visor ni se abrieron imágenes', r['nota'])

    def test_padrones_1950_a_1965_conservan_el_solape_en_una_unidad(self):
        rows = json.loads(self.data.read_text(encoding='utf-8'))
        expected = {'PH 193': ('1950', ['El Raal']), 'PH 196': ('1950', ['Santomera']),
                    'PH 227': ('1955', ['El Raal']), 'PH 230': ('1955', ['Santomera']),
                    'PH 259': ('1960', ['El Raal']), 'PH 262': ('1960', ['Santomera']),
                    'PH 282': ('1965', ['El Raal', 'Santomera'])}
        selected = [r for r in rows if r['signatura'] in expected]
        self.assertEqual(len(selected), len(expected))
        self.assertEqual(set(r['signatura'] for r in selected), set(expected))
        for r in selected:
            year, places = expected[r['signatura']]
            with self.subTest(reference=r['signatura']):
                self.assertEqual((r['ine'], r['desde'], r['hasta'], r['toponimos_historicos']), ('30030', year, year, places))
                self.assertEqual(r['nivel'], 'Unidad')
                self.assertEqual(r['acceso'], 'Unidad en inventario')
                self.assertEqual(r['url'], 'https://archivo.murcia.es/Shared/RootFolder/Cuadro/09._PADRONES_Y_CENSOS_Tabla.pdf')
                self.assertIn('No se comprobó visor ni se abrieron imágenes', r['nota'])

    def test_vega_baja_no_confunde_fondos_y_serie_con_unidades(self):
        rows = json.loads(self.data.read_text(encoding='utf-8'))
        expected = {'03015': ('Serie', 'Guía oficial'), '03058': ('Fondo', 'Solo ficha'),
                    '03109': ('Fondo', 'Solo ficha'), '03113': ('Fondo', 'Solo ficha'),
                    '03120': ('Fondo', 'Solo ficha')}
        selected = [r for r in rows if r['ine'] in expected]
        self.assertEqual(len(selected), 5)
        self.assertEqual({r['ine']: (r['nivel'], r['acceso']) for r in selected}, expected)
        self.assertTrue(all(not r['fecha_apta_para_filtro'] and not r['desde'] and not r['hasta'] for r in selected))
        self.assertFalse(any(r['ine'] in {'03034', '03080'} for r in rows))
        self.assertEqual(next(r['signatura'] for r in selected if r['ine'] == '03120'), 'ES.3120.AM/1')
        self.assertTrue(all(not r['signatura'] for r in selected if r['ine'] != '03120'))

    def test_carmesi_beniel_usa_fichas_individuales_y_no_supone_imagenes(self):
        rows = json.loads(self.data.read_text(encoding='utf-8'))
        expected = {'AMB 1/1': ('1834', '7718'), 'AMB 1/4': ('1849', '7721'), 'AMB 215-1': ('1901', '8013')}
        records = [r for r in rows if r['signatura'] in expected]
        self.assertEqual(len(records), len(expected))
        self.assertEqual(set(r['signatura'] for r in records), set(expected))
        for row in records:
            year, identifier = expected[row['signatura']]
            with self.subTest(reference=row['signatura']):
                self.assertEqual((row['ine'], row['nivel'], row['desde'], row['hasta']), ('30010', 'Unidad', year, year))
                self.assertEqual(row['acceso'], 'Visor o descarga enlazados')
                self.assertTrue(row['fecha_apta_para_filtro'])
                self.assertIn(f'id={identifier}&', row['url'])
                self.assertIn('No se abrieron imágenes', row['nota'])
                self.assertEqual('Digitalización Proyecto Carmesí' in row['nota'], row['signatura'] != 'AMB 215-1')

    def test_fichas_santomera_separan_enlace_al_visor_imagen_y_fecha_atribuida(self):
        rows = json.loads(self.data.read_text(encoding='utf-8'))
        ph28, = [r for r in rows if r['signatura'] == 'PH 28']
        self.assertEqual((ph28['ine'], ph28['desde'], ph28['hasta'], ph28['nivel'], ph28['toponimos_historicos']),
                         ('30030', '1885', '1885', 'Unidad', ['Santomera']))
        self.assertEqual(ph28['acceso'], 'Visor o descarga enlazados')
        self.assertEqual(ph28['url'], 'https://archivo.murcia.es/fondos/details.vm?q=parent:0001416551&lang=es&view=archivo&s=27')
        self.assertIn('No se inspeccionaron folios', ph28['nota'])
        ph12, = [r for r in rows if r['signatura'] == 'PH 12']
        self.assertEqual(ph12['acceso'], 'Imágenes abiertas')
        self.assertEqual(ph12['url'], 'https://archivo.murcia.es/fondos/viewer.vm?id=1445586&view=archivo&lang=es')
        self.assertIn('inicial del nombre de pila de quien encabeza el hogar en la vista 2', ph12['nota'])
        self.assertIn('vista 3, folio 1', ph12['nota'])
        atribuida, = [r for r in rows if r['signatura'] == 'AMMU LEG-1060-N-2-1']
        self.assertEqual(atribuida['toponimos_historicos'], ['Santomera'])
        self.assertEqual((atribuida['desde'], atribuida['hasta'], atribuida['fechas_literal_catalogo']), ('', '', '[1786]'))
        self.assertFalse(atribuida['fecha_apta_para_filtro'])
        self.assertIn('productor Ayuntamiento de Murcia', atribuida['nota'])

    def test_cobertura_parroquial_es_orientacion_y_no_duplica_beniel(self):
        path = self.data.parent / 'contexto-municipal.json'
        context = json.loads(path.read_text(encoding='utf-8'))
        beniel, = [r for r in context if r['ine'] == '30010']
        self.assertEqual(beniel['url'], 'https://genae.org/libro/450')
        self.assertEqual(beniel['cobertura_indice_url'], 'https://genae.org/cobertura/localidad/20')
        santomera, = [r for r in context if r['ine'] == '30901' and r['clase'] == 'Índice externo']
        self.assertEqual(santomera['url'], 'https://genae.org/cobertura/localidad/89')
        self.assertIn('ni acceso a imágenes', santomera['nota'])
        self.assertNotIn('genae.org', self.data.read_text(encoding='utf-8'))
        beniel['cobertura_indice_url'] = 'https://example.invalid/'
        path.write_text(json.dumps(context), encoding='utf-8')
        result = run(self.root)
        self.assertEqual(result.returncode, 1)
        self.assertIn('cobertura de índice no aprobada', result.stderr.decode())

    def test_rechaza_duplicados_y_codigos_que_no_figuran_en_ine(self):
        rows = json.loads(self.data.read_text(encoding='utf-8'))
        self.data.write_text(json.dumps(rows + [rows[0]]), encoding='utf-8')
        self.assertIn(b'Referencia repetida', run(self.root).stderr)
        rows[0]['ine'] = '30999'
        self.data.write_text(json.dumps(rows), encoding='utf-8')
        self.assertIn(b'ausente', run(self.root).stderr)

    @unittest.skipUnless(shutil.which('node'), 'Node necesario para validar JavaScript generado')
    def test_javascript_generado_es_sintacticamente_valido(self):
        html = self.html.read_text(encoding='utf-8')
        script = re.search(r'<script>(.*?)</script>', html, re.S).group(1)
        result = subprocess.run(['node', '--check'], input=script, text=True, capture_output=True)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_html_manual_o_ausente_no_pasa(self):
        self.html.write_text('edición accidental', encoding='utf-8')
        self.assertEqual(run(self.root, '--check').returncode, 1)
        self.html.unlink()
        self.assertEqual(run(self.root, '--check').returncode, 1)
        self.assertFalse(self.html.exists())

    def test_plantilla_sin_marcador_o_con_dos_falla(self):
        template = self.root / 'buscador.html.in'
        for text in ('', '@@FUENTES_JSON@@\n@@FUENTES_JSON@@'):
            with self.subTest(text=text):
                template.write_text(text, encoding='utf-8')
                self.assertEqual(run(self.root).returncode, 1)

    def test_no_admite_enlace_ajeno_ni_protocolo_inseguro(self):
        rows = json.loads(self.data.read_text(encoding='utf-8'))
        for url in ('https://example.invalid', 'javascript:alert(1)', 'http://archivogeneral.carm.es',
                    'https://archivogeneral.carm.es@example.invalid'):
            with self.subTest(url=url):
                rows[0]['url'] = url
                self.data.write_text(json.dumps(rows), encoding='utf-8')
                self.assertEqual(run(self.root).returncode, 1)


class Buscador(unittest.TestCase):
    """El buscador encuentra la fuente por su nombre y por su nota, no solo por topónimo etiquetado."""

    @staticmethod
    def normaliza(texto):
        import unicodedata
        sin = ''.join(c for c in unicodedata.normalize('NFD', texto) if unicodedata.category(c) != 'Mn')
        return ' '.join(sin.lower().split())

    def test_el_campo_de_texto_busca_en_el_nombre_de_la_fuente_y_en_la_nota(self):
        html = (ROOT / 'index.html').read_text(encoding='utf-8')
        self.assertIn('const searchable=r=>[r.punto,r.serie,r.archivo,r.nota,...(r.toponimos_historicos||[])]', html)
        self.assertIn('searchable(r).includes(historical)', html)

    def test_una_parroquia_se_encuentra_por_su_nombre_sin_toponimo_etiquetado(self):
        rows = json.loads((ROOT / 'fuentes.json').read_text(encoding='utf-8'))
        consulta = self.normaliza('Santa María de la Gracia')
        halladas = []
        for r in rows:
            texto = ' '.join([r.get('punto', ''), r.get('serie', ''), r.get('archivo', ''), r.get('nota', '')]
                             + list(r.get('toponimos_historicos') or []))
            if consulta in self.normaliza(texto):
                halladas.append(r)
        self.assertTrue(halladas, 'el nombre de la parroquia no aparece en ninguna ficha')
        self.assertTrue(any(r['punto'] == 'Santa María de la Gracia' for r in halladas))

    def test_un_nombre_que_no_esta_en_ninguna_ficha_no_devuelve_nada(self):
        rows = json.loads((ROOT / 'fuentes.json').read_text(encoding='utf-8'))
        consulta = self.normaliza('Parroquia Inventada del Nada')
        halladas = [r for r in rows if consulta in self.normaliza(
            ' '.join([r.get('punto', ''), r.get('serie', ''), r.get('archivo', ''), r.get('nota', '')]
                     + list(r.get('toponimos_historicos') or [])))]
        self.assertEqual(halladas, [])
