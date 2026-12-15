"""Strider launcher. Local GUI, Git updates, isolated working database, private backups."""
import argparse
import json
import os
import queue
import subprocess
import sys
import time
import tkinter as tk
import uuid
import webbrowser
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from tkinter import ttk, messagebox, simpledialog, filedialog

from launcher_engine import Runtime, singleton, DEFAULT_ROOT, read_json, atomic_json, console_python, install
from cloud_backup import run_once, test_connection, list_backups, download, validated_endpoint, error_label, export_portable, restore_portable_profile

# Two antialiased 76×28 PNG switch states, with a centered and symmetrically inset thumb.
STARTUP_SWITCH = (
    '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'
    'AAAASUVORK5CYII=',
)


class GlassButton:
    """A real mouse/keyboard-operated glass control on the launcher canvas."""
    def __init__(self, owner, x, y, w, h, kind, text, command, icon='', state='normal', primary=False):
        self.owner, self.canvas, self.command = owner, owner.canvas, command
        self.state, self.hover, self.focused = state, False, False
        self.tag = 'control_' + str(len(owner.controls))
        self.x, self.y, self.w, self.h = x, y, w, h
        self.kind, self.primary = kind, primary
        self.image = self.canvas.create_image(x, y, anchor='nw', tags=self.tag)
        self.outline = None if primary else self.canvas.create_rectangle(x+5,y+5,x+w-5,y+h-5,outline='',width=1,tags=self.tag)
        self.caption = self.canvas.create_text(x+(26 if icon else w/2),y+h/2,anchor='w' if icon else 'center', text=text, fill='#f5f2f5', font=('Segoe UI',20 if primary else 11,'bold' if primary else 'normal'),tags=self.tag)
        self.symbol = None
        if icon:
            self.canvas.coords(self.caption,x+(76 if primary else 57),y+h/2)
            self.symbol=self.canvas.create_text(x+(35 if primary else 29),y+h/2,text=icon,fill='#f8f4f7',font=('Segoe UI Symbol',25 if primary else 16),tags=self.tag)
        self.canvas.tag_bind(self.tag,'<Enter>',lambda e:self.set_hover(True))
        self.canvas.tag_bind(self.tag,'<Leave>',lambda e:self.set_hover(False))
        self.canvas.tag_bind(self.tag,'<Button-1>',lambda e:self.click())
        owner.controls.append(self);self.paint()
    def set_hover(self, value):
        self.hover=value; self.canvas.configure(cursor='hand2' if value and self.state!='disabled' else '');self.paint()
    def paint(self):
        visual='disabled' if self.state=='disabled' else 'hover' if self.hover else 'normal'
        self.canvas.itemconfigure(self.image,image=self.owner.images['glass-'+self.kind+'-'+visual])
        caption='#aaa3af' if self.state=='disabled' else '#ffecbc' if self.primary and self.focused else '#f5f2f5'
        self.canvas.itemconfigure(self.caption,fill=caption)
        if self.symbol:self.canvas.itemconfigure(self.symbol,fill='#8c8491' if self.state=='disabled' else '#f8f4f7')
        if self.outline is not None:self.canvas.itemconfigure(self.outline,outline='#f8a6b4' if self.focused and self.state!='disabled' else '')
    def configure(self, **kw):
        if 'state' in kw:self.state=kw['state']
        if 'text' in kw:self.canvas.itemconfigure(self.caption,text=kw['text'])
        self.paint()
    def click(self, *, keyboard=False):
        if self.state!='disabled':
            self.owner.focus_control(self,visible=keyboard)
            return self.command()


class Window:
    def __init__(self, root, home, minimized=False):
        self.root = root
        self.home = Path(home)
        self.runtime = Runtime(home)
        self.pool = ThreadPoolExecutor(max_workers=1)
        self.events = queue.Queue()
        self.busy = False
        self.pending = None
        self.demo = False
        self.restart = False
        self.closing = False
        self.close_requested = False
        self.rejected_commit = None
        self.rejected_reason = None
        root.title('Strider Launcher')
        root.geometry('1000x640');root.resizable(False,False)
        root.configure(bg='#17151c')
        root.protocol('WM_DELETE_WINDOW', self.close)
        # Native title bar uses the OS's dark theme and rounded-corner request where supported.
        if os.name=='nt':
            try:
                import ctypes
                from ctypes import wintypes
                root.update_idletasks()
                user=ctypes.windll.user32;user.GetParent.argtypes=[wintypes.HWND];user.GetParent.restype=wintypes.HWND
                hwnd=user.GetParent(root.winfo_id())
                dark=ctypes.c_int(1);corner=ctypes.c_int(2)
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd,20,ctypes.byref(dark),ctypes.sizeof(dark))
                ctypes.windll.dwmapi.DwmSetWindowAttribute(hwnd,33,ctypes.byref(corner),ctypes.sizeof(corner))
            except Exception:pass
        self.assets=Path(__file__).resolve().parent/'assets'
        self.images={p.stem:tk.PhotoImage(file=str(p)) for p in self.assets.glob('*.png')}
        try:
            root.iconphoto(True,self.images['strider-icon'])
            if os.name=='nt':root.iconbitmap(str(self.assets/'strider.ico'))
        except tk.TclError:pass
        style=ttk.Style(root);style.theme_use('clam')
        style.configure('.',font=('Segoe UI',11),background='#242129',foreground='#f4eff5')
        style.configure('TFrame',background='#242129');style.configure('TLabel',background='#242129',foreground='#f4eff5')
        style.configure('TButton',background='#39333f',foreground='#f6f2f6',borderwidth=0,padding=(13,10),relief='flat')
        style.map('TButton',background=[('disabled','#29252e'),('active','#574552')])
        style.configure('TEntry',fieldbackground='#39333f',foreground='#ffffff',insertcolor='#ffffff')
        style.configure('Treeview',background='#29262e',fieldbackground='#29262e',foreground='#f4eff5',rowheight=30)
        self.canvas=tk.Canvas(root,width=1000,height=640,highlightthickness=0,bd=0,bg='#17151c',takefocus=True)
        self.canvas.pack(fill='both',expand=True);c=self.canvas
        self.controls=[];self.focused=None
        c.create_image(0,0,anchor='nw',image=self.images['launcher-bg'])
        c.create_image(36,34,anchor='nw',image=self.images['strider-wordmark'])
        c.create_line(282,42,282,91,fill='#d84251',width=2)
        c.create_image(304,45,anchor='nw',image=self.images['company-logo'])
        c.create_text(37,108,anchor='w',text='Реєстр будівельних об’єктів',font=('Segoe UI',14),fill='#c1b9c7')
        c.create_line(35,140,965,140,fill='#51404d')
        self.version=tk.StringVar();self.status=tk.StringVar(value='Підготовка…');self.cloud=tk.StringVar(value='Резервування: перевірка…');self.info=tk.StringVar(value='')
        self.db_status=tk.StringVar(value='Підготовка локального сервера…')
        self.open_btn=GlassButton(self,36,168,478,114,'hero','Запустити Strider',self.open_workspace,icon='▶',primary=True,state='disabled')
        self.check_btn=GlassButton(self,36,299,478,55,'action','Перевірити оновлення',self.check,icon='↻')
        self.cloud_btn=GlassButton(self,36,365,478,55,'action','Налаштувати резервне копіювання',self.configure_cloud,icon='☁')
        self.update_btn=GlassButton(self,36,431,478,55,'action','Встановити оновлення',self.apply,icon='↓',state='disabled')
        c.create_text(39,514,anchor='w',text='Ваші дані залишаються на ПК під час оновлень.',font=('Segoe UI',10),fill='#b7aab9')
        c.create_image(552,159,anchor='nw',image=self.images['glass-panel-normal'])
        self.canvas_var(self.version,575,184,width=365,font=('Segoe UI',12,'bold'))
        c.create_line(575,209,944,209,fill='#51454f')
        self.section_label('ОНОВЛЕННЯ',575,224)
        self.canvas_var(self.status,575,249,width=365,font=('Segoe UI',11),anchor='nw')
        self.canvas_var(self.info,575,301,width=365,font=('Segoe UI',9),fill='#b9adbd',anchor='nw',limit=100)
        c.create_line(575,334,944,334,fill='#51454f')
        self.section_label('ЛОКАЛЬНА БАЗА',575,349)
        self.canvas_var(self.db_status,575,373,width=365,font=('Segoe UI',10),anchor='nw')
        c.create_line(575,404,944,404,fill='#51454f')
        self.section_label('ХМАРНА КОПІЯ',575,419)
        self.canvas_var(self.cloud,575,444,width=365,font=('Segoe UI',10),anchor='nw',limit=155)
        self.auto_check=tk.BooleanVar(value=self.runtime.settings.get('check_on_start',True))
        self.toggle_tag='startup_switch'
        c.create_text(39,547,text='Автоперевірка при запуску',font=('Segoe UI',11),fill='#e4dce7',anchor='w',tags=self.toggle_tag)
        self.switch_images=tuple(tk.PhotoImage(data=p) for p in STARTUP_SWITCH)
        self.switch_body=c.create_image(253,533,anchor='nw',image=self.switch_images[0],tags=self.toggle_tag)
        c.tag_bind(self.toggle_tag,'<Button-1>',lambda e:self.toggle_startup());c.tag_bind(self.toggle_tag,'<Enter>',lambda e:c.configure(cursor='hand2'));c.tag_bind(self.toggle_tag,'<Leave>',lambda e:c.configure(cursor=''))
        self.paint_switch()
        c.create_image(34,571,anchor='nw',image=self.images['glass-toolbar-normal'])
        self.demo_btn=GlassButton(self,44,581,142,42,'small','Демо-режим',self.switch_demo)
        self.github_btn=GlassButton(self,193,581,142,42,'small','Релізи',self.open_releases)
        self.settings_btn=GlassButton(self,342,581,224,44,'footer','Налаштування',self.settings_menu)
        self.logs_btn=GlassButton(self,573,581,142,42,'small','Журнал',lambda:self.folder(self.home/'logs'))
        self.data_btn=GlassButton(self,722,581,224,44,'footer','Папка даних',lambda:self.folder(self.home/'data'))
        self.actions=[self.check_btn,self.demo_btn,self.github_btn,self.cloud_btn,self.settings_btn]
        c.bind('<Tab>',lambda e:self.cycle_focus(1));c.bind('<Shift-Tab>',lambda e:self.cycle_focus(-1));c.bind('<ISO_Left_Tab>',lambda e:self.cycle_focus(-1));c.bind('<Return>',self.keyboard_activate);c.bind('<space>',self.keyboard_activate)
        c.focus_set()
        self.refresh_version()
        self.submit('startup-check' if self.auto_check.get() else 'start', self.startup_check if self.auto_check.get() else self.start_local)
        root.after(200, self.drain)
        root.after(3000, self.worker_tick)
        root.after(6*60*60*1000, self.backup_tick)
        if minimized:
            root.after(300, root.iconify)

    def open_workspace(self):
        if os.name != 'nt':
            return webbrowser.open(self.runtime.url)
        roots=[os.environ.get(k) for k in ('ProgramFiles(x86)','ProgramFiles','LOCALAPPDATA')]
        for root in filter(None,roots):
            edge=Path(root)/'Microsoft'/'Edge'/'Application'/'msedge.exe'
            if edge.is_file():
                return subprocess.Popen([str(edge),'--app='+self.runtime.url+'?desktop=1',
                                         '--user-data-dir='+str(self.runtime.root/'launcher'/'browser-profile'),
                                         '--no-first-run'],creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
        messagebox.showerror('Strider','Для окремого вікна Strider потрібен Microsoft Edge.')

    def section_label(self,text,x,y):
        self.canvas.create_text(x,y,text=text,anchor='nw',fill='#bbaebd',font=('Segoe UI',9,'bold'))

    def canvas_var(self,var,x,y,width=365,font=('Segoe UI',11),fill='#f4eff5',anchor='w',limit=125):
        def text():
            value=var.get()
            return value if len(value)<=limit else value[:limit-1]+'…'
        item=self.canvas.create_text(x,y,text=text(),width=width,font=font,fill=fill,anchor=anchor)
        var.trace_add('write',lambda *args:self.canvas.itemconfigure(item,text=text()))
        return item

    def focus_control(self, control, *, visible=True):
        if self.focused:self.focused.focused=False;self.focused.paint()
        self.focused=control;control.focused=visible;control.paint();self.canvas.focus_set()

    def cycle_focus(self, step):
        active=[x for x in self.controls if x.state!='disabled']
        if active:
            index=active.index(self.focused) if self.focused in active else (-1 if step==1 else 0)
            self.focus_control(active[(index+step)%len(active)])
        return 'break'

    def keyboard_activate(self,event):
        if self.focused:self.focused.click(keyboard=True)
        return 'break'

    def paint_switch(self):
        self.canvas.itemconfigure(self.switch_body,image=self.switch_images[int(self.auto_check.get())])

    def toggle_startup(self):
        value=not self.auto_check.get()
        cfg=read_json(self.home/'config'/'launcher.json',{});cfg['check_on_start']=value
        try:atomic_json(self.home/'config'/'launcher.json',cfg)
        except OSError:messagebox.showerror('Strider','Не вдалося зберегти налаштування');return
        self.auto_check.set(value);self.paint_switch()

    def settings_menu(self):
        if self.busy:return
        menu=tk.Menu(self.root,tearoff=False,bg='#2d2832',fg='#f5f1f6',activebackground='#9f293d',activeforeground='white',font=('Segoe UI',11))
        menu.add_command(label='Створити копію зараз',command=lambda:self.submit('backup',lambda:run_once(self.home,True)))
        menu.add_command(label='Експорт бази та звітів у ZIP…',command=self.portable_export)
        menu.add_command(label='Підключити приватну папку синхронізації…',command=self.choose_sync_folder)
        menu.add_command(label='Зберегти ZIP у підключену папку',command=lambda:self.portable_export(True))
        menu.add_command(label='Відкрити ZIP резервної копії окремо…',command=self.portable_restore)
        menu.add_command(label='Командний режим LAN/VPN…',command=self.configure_team)
        crm=tk.Menu(menu,tearoff=False)
        crm.add_command(label='Локальна репетиція без з’єднання',command=self.crm_test)
        crm.add_command(label='Підключити Bitrix24 лише для читання…',command=self.crm_readonly)
        crm.add_command(label='Дозволити ручну передачу в Bitrix24…',command=self.crm_enable_write)
        crm.add_command(label='Вимкнути передачу й читання',command=self.crm_disable)
        menu.add_cascade(label='Інтеграція Bitrix24',menu=crm)
        menu.add_command(label='Відновити з хмари',command=self.restore)
        menu.add_command(label='Створити адміністратора',command=self.admin)
        menu.add_command(label='Автоперевірка при запуску: '+('увімкнено' if self.auto_check.get() else 'вимкнено'),command=self.toggle_startup)
        menu.add_separator();menu.add_command(label='Завершити роботу',command=self.close)
        try:menu.tk_popup(self.root.winfo_rootx()+342,self.root.winfo_rooty()+500)
        finally:menu.grab_release()

    def crm_test(self):
        if messagebox.askyesno('Bitrix24', 'Увімкнути симуляцію Bitrix24? У CRM нічого не надійде.'):
            cfg=read_json(self.home/'config'/'crm.json',{});cfg.update(mode='test',write_enabled=False)
            atomic_json(self.home/'config'/'crm.json',cfg)
            self.status.set('Bitrix24: локальна симуляція. Оновіть вкладку Strider.')

    def crm_disable(self):
        cfg=read_json(self.home/'config'/'crm.json',{})
        cfg.update(mode='off',write_enabled=False)
        atomic_json(self.home/'config'/'crm.json',cfg)
        self.status.set('Bitrix24: вимкнено.')

    def crm_readonly(self):
        import re
        from credentials import BitrixTransport,save_bitrix
        key=simpledialog.askstring('Bitrix24','Код одиночного текстового поля ліда для ID Strider (UF_CRM_…):',parent=self.root)
        if not key:return
        secret=simpledialog.askstring('Bitrix24','Вхідний HTTPS-вебхук (вводьте лише тут, не в чаті):',show='*',parent=self.root)
        if not secret:return
        mapping=simpledialog.askstring('Відповідальні Bitrix24','Пари ID Strider=ID Bitrix24 через кому. Необов’язково для читання:',parent=self.root)
        if mapping is None:return
        try:
            owners={}
            for raw in mapping.split(','):
                raw=raw.strip()
                if not raw:continue
                if not re.fullmatch(r'[1-9]\d{0,17}\s*=\s*[1-9]\d{0,17}',raw):raise ValueError('Формат: 2=37,3=42')
                a,b=map(int,raw.split('='));owners[str(a)]=b
            gateway=BitrixTransport(secret.strip(),key.strip())
        except (OSError,RuntimeError,ValueError) as err:
            messagebox.showerror('Bitrix24',str(err));return
        def connect_crm():
            result=gateway.preflight()
            save_bitrix(self.home,secret.strip(),key.strip())
            atomic_json(self.home/'config'/'crm.json',{'mode':'live','key_field':result['key_field'],'owners':owners,'write_enabled':False})
            return result
        self.submit('crm-readonly',connect_crm)

    def crm_enable_write(self):
        cfg=read_json(self.home/'config'/'crm.json',{})
        if cfg.get('mode')!='live' or not cfg.get('owners'):
            messagebox.showerror('Bitrix24','Спершу підключіть режим читання й задайте відповідність ID менеджерів.');return
        if not messagebox.askyesno('Bitrix24','Дозволити створення або прив’язку картки та передачу фото лише після явного підтвердження під кожним об’єктом? Нічого не буде відправлено зараз.'):
            return
        cfg['write_enabled']=True
        atomic_json(self.home/'config'/'crm.json',cfg)
        self.status.set('Bitrix24: ручний запис дозволено. Оновіть вкладку Strider.')

    def configure_team(self):
        import ipaddress
        import ssl
        file=self.home/'config'/'team.json'
        cfg=read_json(file,{})
        if cfg.get('enabled'):
            if not messagebox.askyesno('Командний режим',f"Пілот увімкнений: https://{cfg['ip']}:{cfg.get('port',8766)}/\nВимкнути після перезапуску Strider?"):return
            cfg['enabled']=False;atomic_json(file,cfg)
            self.status.set('Командний режим вимкнеться після перезапуску.');return
        if not messagebox.askyesno('Командний режим','Підключення тільки з приватної LAN або вже дозволеної VPN. Не відкривайте порт в інтернет. Переконайтесь, що п’ять ПК довіряють сертифікату, який містить IP вузла. Налаштувати?'):return
        ip=simpledialog.askstring('Командний режим','Приватна IPv4-адреса цього ПК:',parent=self.root)
        if not ip:return
        try:
            host=ipaddress.IPv4Address(ip.strip())
            if not any(host in ipaddress.IPv4Network(n) for n in ('10.0.0.0/8','172.16.0.0/12','192.168.0.0/16','100.64.0.0/10')):raise ValueError()
        except ValueError:
            messagebox.showerror('Командний режим','Потрібна адреса приватної мережі.');return
        port=simpledialog.askinteger('Командний режим','HTTPS-порт:',initialvalue=8766,minvalue=1024,maxvalue=65535,parent=self.root)
        if port is None:return
        cert=filedialog.askopenfilename(parent=self.root,title='Виберіть PEM-сертифікат і ланцюжок')
        if not cert:return
        key=filedialog.askopenfilename(parent=self.root,title='Виберіть приватний PEM-ключ (не пересилайте його менеджерам)')
        if not key:return
        try:ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER).load_cert_chain(cert,key,password='')
        except (OSError,ssl.SSLError):
            messagebox.showerror('Командний режим','Не вдалося прочитати сертифікат і незашифрований ключ.');return
        atomic_json(file,{'enabled':True,'ip':str(host),'port':port,'cert':cert,'key':key})
        self.status.set(f'Після перезапуску адреса пілоту: https://{host}:{port}/')

    def portable_restore(self):
        archive=filedialog.askopenfilename(parent=self.root,title='Виберіть довірену резервну копію Strider',filetypes=[('ZIP Strider','*.zip')])
        if not archive:return
        parent=filedialog.askdirectory(parent=self.root,mustexist=True,title='Виберіть папку для окремого профілю')
        if not parent:return
        dest=Path(parent).resolve()/('Strider-Restore-'+uuid.uuid4().hex[:8])
        home=self.home.resolve()
        if home in dest.parents:
            messagebox.showerror('Strider','Виберіть папку поза робочим профілем Strider.');return
        def restore():
            result=restore_portable_profile(archive,dest)
            install(dest,self.runtime.folder())
            cfg=read_json(dest/'config'/'launcher.json',{});cfg['port']=self.runtime.port+1 if self.runtime.port!=65535 else self.runtime.port-1
            cfg['check_on_start']=False
            atomic_json(dest/'config'/'launcher.json',cfg)
            return result
        self.submit('portable-restore',restore)

    def choose_sync_folder(self):
        if self.busy:return
        if not messagebox.askyesno('Strider', 'Виберіть приватну папку OneDrive, Google Drive чи іншого клієнта. '
                'ZIP із робочими даними потраплятиме туди лише за вашою командою. '
                'Це копії, не спільна база. Продовжити?'):
            return
        dest=filedialog.askdirectory(parent=self.root,mustexist=True)
        if not dest:return
        path=Path(dest).resolve(); root=self.home.resolve()
        if path==root or root in path.parents or path in root.parents:
            messagebox.showerror('Strider','Виберіть окрему приватну папку поза каталогом Strider.')
            return
        atomic_json(self.home/'config'/'portable-sync.json',{'folder':str(path)})
        self.status.set('Папка підключена. Дані ще не скопійовано.')

    def portable_export(self, sync=False):
        if self.busy:return
        if sync:
            dest=read_json(self.home/'config'/'portable-sync.json',{}).get('folder','')
            if not dest or not Path(dest).is_dir():
                messagebox.showinfo('Strider','Спочатку підключіть наявну приватну папку синхронізації.')
                return
        else:
            dest=filedialog.asksaveasfilename(parent=self.root,title='Зберегти базу та звіти',defaultextension='.zip',
                initialfile=time.strftime('Strider-%Y%m%d-%H%M%S.zip'),filetypes=[('ZIP архів','*.zip')])
        if dest:self.submit('portable-export',lambda:export_portable(self.home,dest,sync_folder=sync))

    def folder(self, p):
        if os.name == 'nt':
            os.startfile(str(p))
        else:
            subprocess.Popen(['xdg-open', str(p)])

    def refresh_version(self):
        version = read_json(self.runtime.folder() / 'version.json', {}).get('version', 'невідома')
        self.version.set(f'Версія {version}  ·  ' + ('ДЕМО' if self.demo else 'РОБОЧА БАЗА'))

    def submit(self, kind, fn):
        if self.busy or self.closing or self.close_requested:
            return False
        self.busy = True
        for btn in [*self.actions, self.update_btn]:
            btn.configure(state='disabled')
        if kind in ('start','startup-check','apply','demo','restore-adopt'):self.open_btn.configure(state='disabled')
        if kind != 'periodic':
            self.status.set({'start': 'Запуск сервера…', 'check': 'Перевірка оновлень…', 'apply': 'Тести, резервна копія та встановлення…', 'backup': 'Резервування…', 'demo': 'Перемикання середовища…', 'admin': 'Створення адміністратора…', 'cloud-setup': 'Перевірка доступу до R2…', 'restore-list': 'Отримання історії хмарних копій…', 'restore-download': 'Завантаження та перевірка копії…', 'restore-adopt': 'Резервування поточної та відновлення нової бази…'}.get(kind, 'Виконується…'))
        future = self.pool.submit(fn)
        def done(f):
            try:
                self.events.put((kind, f.result(), None))
            except Exception as e:
                err = error_label(e) if kind.startswith(('cloud-', 'restore-')) else str(e)
                self.events.put((kind, None, err))
        future.add_done_callback(done)
        return True

    def cloud_status(self, state):
        state = state or {}
        status = {'verified': 'Хмарна копія підтверджена (HEAD)', 'not_configured': 'Хмара не налаштована', 'sync_folder_unverified': 'Скопійовано у папку; хмара не підтверджена', 'error': 'Помилка хмарної копії', 'pending': 'Очікує завантаження', 'large_db_paused': 'База понад 512 МіБ · автокопії призупинено; ручна копія доступна'}.get(state.get('cloud_status'), 'Очікування')
        receipt = state.get('cloud_receipt', {})
        self.cloud.set('Резервування: ' + status + '\nЛокальна копія: ' + str(state.get('local_utc', '—'))[:19] + ' UTC · Хмара: ' + str(receipt.get('verified_utc', '—'))[:19] + (' UTC' if receipt.get('verified_utc') else '') + (' · ' + state['error'][:100] if state.get('error') else ''))

    def drain(self):
        try:
            while True:
                kind, val, err = self.events.get_nowait()
                self.busy = False
                if self.close_requested:
                    self.begin_shutdown()
                    return
                running=bool(self.runtime.server and self.runtime.server.poll() is None)
                self.db_status.set(('Демобаза' if self.demo else 'Робоча база')+' · сервер працює' if running else 'Сервер не запущено')
                self.open_btn.configure(state='normal' if running else 'disabled')
                for btn in self.actions:
                    btn.configure(state='normal')
                if err:
                    self.status.set('Помилка: ' + err[:350])
                    self.info.set('Дані та резервні копії не видалені. Перевірте журнали або налаштування.')
                    if kind in ('portable-export', 'cloud-setup', 'restore-list', 'restore-download', 'restore-adopt'):
                        messagebox.showerror('Strider', 'Операцію не завершено: ' + err[:240])
                elif kind in ('check', 'startup-check'):
                    commit, giterr, backup = val
                    self.pending = commit if commit and commit != self.runtime.current else None
                    if giterr:
                        self.status.set('Оновлення: ' + giterr[:240])
                        self.info.set('Локальна версія залишається доступною.')
                    else:
                        self.status.set('Оновлення завантажене та перевірене: ' + self.pending[:12] if self.pending else 'Встановлено актуальну версію')
                        self.info.set('Остання перевірка: ' + time.strftime('%H:%M:%S'))
                    if backup is not None:
                        self.cloud_status(backup)
                    if kind == 'startup-check' and self.pending:
                        self.submit('apply', lambda: self.runtime.apply(self.pending, self.demo))
                elif kind == 'apply':
                    self.pending = None
                    self.refresh_version()
                    self.restart = True
                    self.close()
                    return
                elif kind == 'backup':
                    self.cloud_status(val)
                    self.status.set('Перевірку резервування завершено')
                elif kind == 'portable-export':
                    self.status.set('ZIP скопійовано у папку; хмара не підтверджена' if val['sync_folder'] else 'ZIP збережено')
                    self.info.set(val['path'])
                    messagebox.showinfo('Strider', self.status.get()+'\n'+val['path'])
                elif kind == 'cloud-setup':
                    self.cloud_status(val)
                    self.status.set('R2 підключено. Тест запису та читання пройдено.')
                    messagebox.showinfo('Strider', 'Підключення R2 підтверджено. Стан першої копії показаний у лаунчері.')
                elif kind == 'crm-readonly':
                    self.status.set('Bitrix24: читання перевірено; запис вимкнено.')
                    messagebox.showinfo('Bitrix24','Зчитування поля й пошук по ньому пройшли. Право створення ліда та доступ до фото ще не перевіряли.')
                elif kind == 'portable-restore':
                    folder=Path(val['path'])
                    self.status.set('Копію відновлено окремо. Робоча база не змінена.')
                    self.info.set(str(folder))
                    if messagebox.askyesno('Strider',f'Профіль: {folder}\n\nВідкрити його зараз? Створіть у ньому нового адміністратора.'):
                        subprocess.Popen([sys.executable,str(folder/'launcher'/'bootstrap.py'),'--root',str(folder)])
                elif kind == 'restore-list':
                    self.status.set('Історію хмарних копій отримано')
                    self.choose_restore(val)
                elif kind == 'restore-download':
                    self.status.set('Копію завантажено; контрольні суми і SQLite перевірені')
                    self.info.set(str(val))
                    if messagebox.askyesno('Strider — відновлення', 'Перевірену копію збережено окремо.\n\nЗробити її робочою базою? Поточну базу буде зарезервовано, сервер перезапущено, потрібен повторний вхід.'):
                        self.submit('restore-adopt', lambda val=val: self.runtime.adopt_backup(val))
                elif kind == 'restore-adopt':
                    self.status.set('Відновлену базу встановлено')
                    self.info.set('Попередня база: ' + str(val or 'не існувала'))
                    messagebox.showinfo('Strider', 'Відновлення завершено. Відкрийте Strider та увійдіть.')
                elif kind == 'demo':
                    self.refresh_version()
                    self.demo_btn.configure(text='Робоча база' if self.demo else 'Демо-режим')
                    self.status.set('Сервер запущено')
                elif kind == 'admin':
                    self.status.set('Адміністратора створено')
                    messagebox.showinfo('Strider', 'Адміністратора створено. Відкрийте Strider та увійдіть.')
                else:
                    self.status.set('Сервер запущено · перевірка вручну')
                    self.cloud_status(read_json(self.home / 'state' / 'backup.json', {}))
                if not self.busy:
                    self.update_btn.configure(state='normal' if self.pending else 'disabled')
        except queue.Empty:
            pass
        if not self.closing:
            self.root.after(200, self.drain)

    def probe(self, backup=True):
        commit, err, state = None, None, None
        try:
            from public_updates import PublicReleaseSource
            source=PublicReleaseSource(self.home)
            current=read_json(self.runtime.folder()/'version.json')['version']
            remote=source.fetch(current) or self.runtime.current
            if remote != self.runtime.current:
                if remote == self.rejected_commit:
                    raise RuntimeError(self.rejected_reason)
                try:
                    folder=source.stage(remote)  # stage and test while old server is still running
                    def ver(p):return tuple(int(n) for n in read_json(p/'version.json')['version'].split('.'))
                    if ver(folder)<ver(self.runtime.folder()):raise RuntimeError('Канал пропонує старішу версію. Локальна версія не буде знижена.')
                except Exception as e:
                    self.rejected_commit, self.rejected_reason = remote, str(e)
                    raise
            commit = remote
        except Exception as e:
            err = str(e)
        if backup and not self.demo:
            state = run_once(self.home)
        return commit, err, state

    def check(self):
        self.rejected_commit = None  # allow an explicit retry of a rejected release
        self.submit('check', lambda: self.probe(False))

    def start_local(self):
        self.runtime.start()
        if not self.demo: return run_once(self.home)

    def startup_check(self):
        self.runtime.start()
        return self.probe(True)

    def worker_tick(self):
        if self.closing or self.close_requested:
            return
        if not self.busy and not self.demo:
            self.runtime.supervise_worker()
        self.root.after(3000,self.worker_tick)

    def backup_tick(self):
        if not self.demo:
            self.submit('backup', lambda: run_once(self.home))
        self.root.after(6*60*60*1000, self.backup_tick)

    def apply(self):
        if not self.pending:
            return
        commit = self.pending
        if messagebox.askyesno('Strider', 'Збережіть введені дані в браузері. Сервер буде коротко перезапущено. Встановити ' + commit[:12] + '?'):
            self.submit('apply', lambda: self.runtime.apply(commit, self.demo))

    def open_releases(self):
        webbrowser.open('https://github.com/lyesm1th/strider/releases/latest')

    def switch_demo(self):
        if self.busy:
            return
        if not messagebox.askyesno('Strider', 'Перезапустити сервер в іншому середовищі? Збережіть незавершені зміни.'):
            return
        target = not self.demo
        def task():
            self.runtime.stop()
            self.runtime.start(demo=target)
            self.demo = target
        self.submit('demo', task)

    def admin(self):
        if self.busy or self.demo:
            return
        name = simpledialog.askstring('Перший адміністратор', 'Ім’я користувача:', initialvalue='admin', parent=self.root)
        if not name:
            return
        pw = simpledialog.askstring('Перший адміністратор', 'Пароль (від 12 символів):', show='*', parent=self.root)
        if not pw:
            return
        if len(pw) < 12:
            messagebox.showerror('Strider', 'Пароль надто короткий')
            return
        pw2 = simpledialog.askstring('Перший адміністратор', 'Повторіть пароль:', show='*', parent=self.root)
        if pw != pw2:
            messagebox.showerror('Strider', 'Паролі не збігаються')
            return
        def task():
            script = "import json,sys;from core import connect,init,password;c=connect();init(c);u,p=json.load(sys.stdin);c.execute('BEGIN IMMEDIATE');assert not c.execute(\"SELECT 1 FROM users WHERE role='admin'\").fetchone(),'Administrator already exists';c.execute(\"INSERT INTO users(name,password,role) VALUES(?,?,'admin')\",(u,password(p)));c.commit();c.close()"
            p = subprocess.run([console_python(), '-c', script], input=json.dumps([name, pw]).encode(), cwd=self.runtime.folder(), env=self.runtime.env(), capture_output=True, timeout=30, creationflags=getattr(subprocess, 'CREATE_NO_WINDOW', 0))
            if p.returncode:
                raise RuntimeError('Адміністратор вже існує або не вдалося створити користувача')
        self.submit('admin', task)

    def configure_cloud(self):
        if self.busy:
            return
        if os.name != 'nt':
            messagebox.showinfo('Strider', 'Захищене введення ключів доступне у Windows.')
            return
        cfg = read_json(self.home / 'config' / 'cloud.json', {})
        dlg = tk.Toplevel(self.root)
        dlg.title('Cloudflare R2 · Strider')
        dlg.transient(self.root)
        dlg.grab_set()
        f = ttk.Frame(dlg, padding=20)
        f.pack(fill='both', expand=True)
        ttk.Label(f, text='Приватне сховище strider-backups', font=('Segoe UI', 12, 'bold')).grid(row=0, column=0, columnspan=2, sticky='w', pady=(0, 12))
        endpoint = tk.StringVar(value=cfg.get('endpoint_url', ''))
        access, secret = tk.StringVar(), tk.StringVar()
        for i, (label, var, hidden) in enumerate([('S3 API Endpoint', endpoint, False), ('Access Key ID', access, True), ('Secret Access Key', secret, True)], 1):
            ttk.Label(f, text=label).grid(row=i, column=0, sticky='w', padx=(0, 8), pady=5)
            ttk.Entry(f, textvariable=var, width=60, show='*' if hidden else '').grid(row=i, column=1, sticky='ew', pady=5)
        ttk.Label(f, text='Ключі зберігаються тільки на цьому ПК через Windows DPAPI.\nКлючі не додаються до GitHub та резервної копії.', wraplength=500).grid(row=4, column=0, columnspan=2, sticky='w', pady=8)
        def save():
            pair = (access.get().strip(), secret.get().strip())
            new_cfg = dict(cfg, provider='s3', endpoint_url=endpoint.get().strip(), bucket='strider-backups', profile='')
            try:
                validated_endpoint(new_cfg)
                if not all(pair):
                    raise ValueError('Введіть обидва ключі')
            except ValueError as e:
                messagebox.showerror('Strider', str(e), parent=dlg)
                return
            access.set('')
            secret.set('')
            dlg.destroy()
            def task():
                try:
                    import boto3
                except ImportError:
                    raise RuntimeError('У збірці відсутній вбудований клієнт R2. Перевстановіть повний Strider Setup; база даних збережеться.') from None
                test_connection(new_cfg, key_pair=pair)
                from credentials import save as store_credentials
                store_credentials(self.home, *pair)
                atomic_json(self.home / 'config' / 'cloud.json', new_cfg)
                return run_once(self.home, True)
            self.submit('cloud-setup', task)
        ttk.Button(f, text='Перевірити та зберегти', command=save).grid(row=5, column=1, sticky='e', pady=6)

    def restore(self):
        if self.busy or self.demo:
            return
        cfg = read_json(self.home / 'config' / 'cloud.json', {})
        if cfg.get('provider') != 's3':
            messagebox.showinfo('Strider', 'Спочатку налаштуйте R2.')
            return
        self.submit('restore-list', lambda: list_backups(cfg, root=self.home))

    def choose_restore(self, copies):
        if not copies:
            messagebox.showinfo('Strider', 'У хмарному сховищі немає резервних копій Strider.')
            return
        dlg = tk.Toplevel(self.root)
        dlg.title('Хмарні резервні копії')
        dlg.geometry('810x420')
        dlg.transient(self.root)
        dlg.grab_set()
        f = ttk.Frame(dlg, padding=15)
        f.pack(fill='both', expand=True)
        table=ttk.Frame(f);table.pack(side='top',fill='both',expand=True)
        tree = ttk.Treeview(table, columns=('date', 'pc', 'size'), show='headings', selectmode='browse')
        for key, title, width in [('date', 'Дата UTC', 250), ('pc', 'Ідентифікатор ПК', 220), ('size', 'Розмір', 110)]:
            tree.heading(key, text=title)
            tree.column(key, width=width)
        scroll = ttk.Scrollbar(table, orient='vertical', command=tree.yview)
        tree.configure(yscrollcommand=scroll.set)
        tree.pack(side='left',fill='both',expand=True)
        scroll.pack(side='right',fill='y')
        for i, row in enumerate(copies):
            tree.insert('', 'end', iid=str(i), values=(row['date'][:19], row['key'].split('/')[2], f"{row['bytes']/1024**2:.2f} МБ"))
        tree.selection_set('0')
        def load():
            selection = tree.selection()
            if not selection:
                return
            key = copies[int(selection[0])]['key']
            cfg = read_json(self.home / 'config' / 'cloud.json')
            out = self.home / 'backups' / 'restore-test' / ('restored-' + uuid.uuid4().hex + '.sqlite3')
            dlg.destroy()
            self.submit('restore-download', lambda: download(cfg, key, out, root=self.home))
        ttk.Button(f, text='Завантажити та перевірити', command=load).pack(pady=10, anchor='e')

    def close(self):
        if self.closing or self.close_requested:
            return
        if not self.restart and not messagebox.askyesno(
            'Strider', 'Закрити Strider? Пошук і доступ до робочого вікна зупиняться.'
        ):
            return
        self.close_requested = True
        if self.busy:
            self.status.set('Завершую поточну операцію, після неї Strider закриється…')
            return
        self.begin_shutdown()

    def begin_shutdown(self):
        self.closing = True
        self.status.set('Зупиняю Strider…')
        for btn in [*self.actions, self.update_btn, self.open_btn]:
            btn.configure(state='disabled')
        future = self.pool.submit(self.runtime.stop)

        def finish():
            if not future.done():
                self.root.after(100, finish)
                return
            try:
                future.result()
            except Exception:
                self.closing = self.close_requested = self.restart = False
                for btn in self.actions:
                    btn.configure(state='normal')
                self.status.set('Не вдалося зупинити Strider. Спробуйте закрити ще раз.')
                self.root.after(200, self.drain)
                return
            self.pool.shutdown(wait=False)
            self.root.destroy()

        self.root.after(0, finish)


def main(home=None, minimized=False):
    home = Path(home or DEFAULT_ROOT)
    restart = False
    try:
        with singleton(home):
            root = tk.Tk()
            w = Window(root, home, minimized=minimized)
            root.mainloop()
            restart = w.restart
    except Exception as e:
        try:
            messagebox.showerror('Strider Launcher', str(e))
        except Exception:
            print(e, file=sys.stderr)
    if restart:
        subprocess.Popen([sys.executable, str(home / 'launcher' / 'bootstrap.py'), '--root', str(home)])


if __name__ == '__main__':
    p = argparse.ArgumentParser()
    p.add_argument('--root', type=Path, default=DEFAULT_ROOT)
    p.add_argument('--minimized', action='store_true')
    a = p.parse_args()
    main(a.root, minimized=a.minimized)
