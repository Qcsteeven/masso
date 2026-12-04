"""Графический запуск проверки и просмотр отчёта в браузере."""
import ctypes
from pathlib import Path
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk
import webbrowser

from reporting import save_report


def launch():
    if os.name == "nt" and getattr(sys, "frozen", False):
        kernel = ctypes.windll.kernel32
        processes = (ctypes.c_ulong * 4)()
        if kernel.GetConsoleProcessList(processes, 4) <= 2:
            hwnd = kernel.GetConsoleWindow()
            if hwnd:
                ctypes.windll.user32.ShowWindow(hwnd, 0)
    root = tk.Tk()
    root.title("Проверка курсовой · СТО ИРНИТУ")
    root.geometry("790x485")
    root.minsize(670, 450)
    frame = ttk.Frame(root, padding=24)
    frame.pack(fill="both", expand=True)
    frame.columnconfigure(0, weight=1)
    style = ttk.Style(root)
    if "vista" in style.theme_names():
        style.theme_use("vista")
    ttk.Label(frame, text="Проверка оформления курсовой", font=("Segoe UI", 18, "bold")).grid(
        row=0, column=0, columnspan=2, sticky="w")
    ttk.Label(frame, text="Выберите DOCX. Для проверки переносов можно указать PDF, который вы сдаёте.").grid(
        row=1, column=0, columnspan=2, sticky="w", pady=(2,14))
    source = tk.StringVar()
    rendered = tk.StringVar()
    output = tk.StringVar()
    profile = tk.StringVar(value="МАССО · ИСИб-23-1")
    figure_rule = tk.BooleanVar(value=False)
    status = tk.StringVar(value="Готово к выбору документа")
    events = queue.Queue()
    last_result = [None]
    widgets = []

    def browse(kind):
        if kind == "source":
            value = filedialog.askopenfilename(title="Курсовая работа",
                        filetypes=[("Word или PDF","*.docx *.pdf"), ("Документ Word","*.docx"), ("PDF","*.pdf")])
            if value:
                p = Path(value)
                source.set(value)
                pair = p.with_suffix(".pdf")
                rendered.set(str(pair) if p.suffix.lower()==".docx" and pair.is_file() else "")
                output.set(str(p.with_suffix(".sto.html")))
        elif kind == "pdf":
            value = filedialog.askopenfilename(title="Печатная версия", filetypes=[("PDF","*.pdf")])
            if value:
                rendered.set(value)
        else:
            value = filedialog.asksaveasfilename(title="Сохранить отчёт", defaultextension=".html",
                         initialfile=Path(output.get() or "Проверка СТО.html").name,
                         filetypes=[("HTML","*.html")])
            if value:
                output.set(value)

    def row(index, title, variable, kind):
        ttk.Label(frame, text=title).grid(row=index, column=0, sticky="w", pady=(6,1))
        entry = ttk.Entry(frame, textvariable=variable)
        entry.grid(row=index+1, column=0, sticky="ew", padx=(0,7))
        button = ttk.Button(frame,text="Выбрать…",command=lambda: browse(kind))
        button.grid(row=index+1,column=1,sticky="ew")
        widgets.extend([entry,button])

    row(2, "Пояснительная записка", source, "source")
    row(4, "PDF для сверки с DOCX (можно оставить пустым)", rendered, "pdf")
    row(6, "Файл отчёта", output, "output")
    options=ttk.Frame(frame)
    options.grid(row=8,column=0,columnspan=2,sticky="w",pady=(16,0))
    ttk.Label(options,text="Правила").pack(side="left",padx=(0,9))
    menu = ttk.Combobox(options, state="readonly", width=28, textvariable=profile,
                        values=("МАССО · ИСИб-23-1","Общие · ПЗ по ГОСТ 7.32"))
    menu.pack(side="left")
    toggle = ttk.Checkbutton(frame, text="Подписи многолистовых рисунков строго по ГОСТ Р 2.105, п. 6.9.7",
                             variable=figure_rule)
    toggle.grid(row=9, column=0, columnspan=2, sticky="w", pady=(6,12))
    widgets.append(toggle)
    actions = ttk.Frame(frame)
    actions.grid(row=10,column=0,columnspan=2,sticky="w")
    def busy(on):
        for widget in widgets + [run_button]:
            widget.state(["disabled" if on else "!disabled"])
        menu.configure(state="disabled" if on else "readonly")

    def start():
        from check_coursework import paths_ok, verify
        try:
            if not source.get().strip():
                raise ValueError("Выберите курсовую работу.")
            path = Path(source.get().strip())
            pdf = Path(rendered.get().strip()) if rendered.get().strip() else None
            if path.suffix.lower()==".pdf" and pdf:
                raise ValueError("Для отдельного PDF оставьте второе поле пустым.")
            dest = Path(output.get().strip()) if output.get().strip() else path.with_suffix(".sto.html")
            paths_ok(path,pdf,dest,None)
            selected = "masso" if profile.get().startswith("МАССО") else "sto"
            strict = figure_rule.get()
        except (ValueError,OSError) as exc:
            messagebox.showerror("Проверка курсовой",str(exc),parent=root)
            return
        busy(True)
        open_button.state(["disabled"])
        status.set("Чтение документа…")
        progressbar.start(12)
        def work():
            try:
                report=verify(path,pdf,selected,strict,progress=lambda v:events.put(("progress",v)))
                save_report(dest,report.as_html())
                events.put(("done",(dest.resolve(),report.verdict)))
            except Exception as exc:
                events.put(("error",str(exc)))
        threading.Thread(target=work,daemon=True).start()

    def open_report():
        if last_result[0]:
            webbrowser.open(last_result[0].as_uri())

    run_button = ttk.Button(actions,text="Проверить документ",command=start)
    run_button.pack(side="left")
    open_button=ttk.Button(actions,text="Открыть отчёт",command=open_report)
    open_button.pack(side="left",padx=8)
    open_button.state(["disabled"])
    progressbar=ttk.Progressbar(frame,mode="indeterminate")
    progressbar.grid(row=11,column=0,columnspan=2,sticky="ew",pady=(12,4))
    ttk.Label(frame,textvariable=status,wraplength=680).grid(row=12,column=0,columnspan=2,sticky="w")

    def poll():
        while not events.empty():
            kind,value=events.get_nowait()
            if kind=="progress":
                status.set(value)
            else:
                busy(False)
                progressbar.stop()
                if kind=="done":
                    last_result[0],verdict=value
                    status.set(verdict)
                    open_button.state(["!disabled"])
                    open_report()
                else:
                    status.set("Проверка не завершилась")
                    messagebox.showerror("Проверка курсовой",value,parent=root)
        root.after(150,poll)
    root.after(150,poll)
    root.mainloop()
    return 0
