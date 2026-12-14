import unittest
from core import preview
from edessb import CHERNIHIV_MUO, parse_chernihiv_muo

HEADER = """<tr><th colspan="2">Затвердження містобудівних умов та обмежень</th>
<th>Замовник об'єкта будівництва</th><th>Назва об'єкта будівництва</th><th>Адреса об'єкта будівництва</th>
<th>Інформація про внесення змін до містобудівних умов та обмежень</th>
<th>Підстава для скасування або зупинення дії містобудівних умов та обмежень</th>
<th>Електронна скан-копія примірника містобудівних умов та обмежень</th></tr>"""

def row(order, number, applicant, title='Нове будівництво виробничо-складської будівлі', cancellation=''):
    return '<tr>'+''.join(f'<td>{v}</td>' for v in (order,number,applicant,title,'вул. Умовна, 1','',cancellation,''))+'</tr>'

class MunicipalTest(unittest.TestCase):
    def test_identity_and_first_party_metadata(self):
        newest = row('Розпорядження ЧМВА від 11.11. 2026 №578','108-М від 12.11.2026','ТОВ «Тест»')
        old = row('578 від 11.11.2025','108-M від 12.11.2025','Фізична особа')
        parsed = parse_chernihiv_muo(f'<table><tr><td>Інша таблиця</td></tr></table><table>{HEADER}{newest}{old}{newest}</table>')
        self.assertEqual(len(parsed),2)
        one,two=parsed
        self.assertEqual(one['document_id'],'chernihiv-muo:2026:2026-11-11:578:108-М')
        self.assertEqual(one['object_id'],one['document_id'])
        self.assertEqual(one['issued'],'2026-11-12')
        self.assertEqual(one['category'],'Склад/логістика')
        self.assertEqual(one['type'],'МУО · не дозвіл')
        self.assertIn('не підтверджено',one['state'])
        self.assertEqual(one['url'],CHERNIHIV_MUO)
        self.assertEqual(one['participants'],[{'name':'ТОВ «Тест»','entity_type':'company','role':'Замовник за МУО'}])
        self.assertEqual(two['participants'],[])
        self.assertNotEqual(one['document_id'],two['document_id'])
        for record in parsed:
            self.assertFalse({'lat','lon','start_date'} & record.keys())
        good,bad=preview(parsed)
        self.assertEqual((len(good),len(bad)),(2,0))

    def test_bad_shape_ambiguous_and_invalid_date(self):
        invalid = row('578 від 11.11.2025','108-М від 31.11.2025','ТОВ «Тест»')
        valid = row('578 від 11.11.2025','108-М від 12.11.2025','ТОВ «Тест»')
        for html in (f'<table>{invalid}</table>',f'<table>{HEADER}{invalid}</table>',
                     f'<table>{HEADER}{valid}</table><table>{HEADER}{valid}</table>'):
            with self.assertRaises(ValueError):parse_chernihiv_muo(html)

    def test_conflicting_stable_key(self):
        a=row('578 від 11.11.2025','108-М від 12.11.2025','ТОВ «Тест»')
        b=row('578 від 11.11.2025','108-М від 12.11.2025','ТОВ «Інше»')
        with self.assertRaises(ValueError):parse_chernihiv_muo(f'<table>{HEADER}{a}{b}</table>')
