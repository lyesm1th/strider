from core import *
def seed(c):
 if c.execute('SELECT count(*) FROM users').fetchone()[0]:return
 for name,role in [('admin','admin'),('manager','manager'),('leader','leader')]:c.execute('INSERT INTO users(name,password,role) VALUES(?,?,?)',(name,password('Strider-demo-2026'),role))
 c.commit();rows=[]
 for i,(title,region,city,cat,lat,lon) in enumerate([('Логістичний комплекс «Північ»','Львівська','Львів','Склад/логістика',49.88,24.04),('Виробничий корпус №2','Вінницька','Вінниця','Промисловість',49.24,28.52),('Складський термінал','Київська','Бровари','Склад/логістика',50.51,30.79),('Реконструкція виробничого цеху','Львівська','Львів','Промисловість',49.82,23.98),('Торговий комплекс','Київська','Київ','Комерція',None,None),('Склад готової продукції','Вінницька','Вінниця','Склад/логістика',49.19,28.49)],1):
  r=dict(document_id=f'DEMO-D{i}',object_id=f'DEMO-O{i}',title=title,address=f'{city}, умовна адреса {i}',region=region,locality=city,category=cat,work_type='Нове будівництво',number=f'ДЕМО-{i:04}',type='Дозвіл',state='Діючий (демо)',issued=f'2026-11-{i+10:02}',modified=f'2026-11-{i+10:02}',participants=[])
  if lat is not None:r.update(lat=lat,lon=lon)
  rows.append(r)
 ingest(c,'demo',rows);c.execute("UPDATE objects SET status='В роботі',owner=2,next_action=? WHERE id=2",(today(),));c.execute("UPDATE objects SET status='Опрацьований' WHERE id=4");c.execute("UPDATE objects SET status='Нецікавий',reason='Демонстраційний приклад' WHERE id=5");c.commit()
