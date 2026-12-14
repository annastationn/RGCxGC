#!/usr/bin/env python3
"""Локальное русскоязычное приложение для RGCxGC и GCxGC-MS."""

from __future__ import annotations

import csv
import os
import shutil
import subprocess
import sys
import threading
import traceback
from pathlib import Path
import tkinter as tk
from tkinter import BOTH, END, LEFT, RIGHT, X, Y, filedialog, messagebox, ttk


IS_FROZEN = bool(getattr(sys, "frozen", False))
ROOT = Path(sys.executable).resolve().parent if IS_FROZEN else Path(__file__).resolve().parents[1]
SCRIPTS = ROOT / "scripts"
USER_RESULTS = (
    Path(os.environ.get("USERPROFILE", str(Path.home()))) / "Documents" / "GCxGC Лаборатория"
    if IS_FROZEN and os.name == "nt"
    else ROOT / "output"
)


def rscript_executable() -> str | None:
    bundled = ROOT / "runtime" / "R" / "bin" / ("Rscript.exe" if os.name == "nt" else "Rscript")
    if bundled.exists():
        return str(bundled)
    return shutil.which("Rscript")


def comparison_command() -> list[str]:
    if IS_FROZEN:
        worker = ROOT / ("GCxGC_Worker.exe" if os.name == "nt" else "GCxGC_Worker")
        if not worker.exists():
            raise FileNotFoundError(f"Не найден встроенный вычислительный модуль: {worker}")
        return [str(worker)]
    return [sys.executable, str(SCRIPTS / "gcxgc_app_compare.py")]


def open_with_system(path: Path) -> None:
    path = path.resolve()
    if sys.platform == "darwin":
        subprocess.Popen(["open", str(path)])
    elif os.name == "nt":
        os.startfile(str(path))  # type: ignore[attr-defined]
    else:
        subprocess.Popen(["xdg-open", str(path)])


class GCxGCRussianApp(tk.Tk):
    def __init__(self) -> None:
        super().__init__()
        self.title("GC×GC Лаборатория — обработка хроматограмм и масс-спектров")
        self.geometry("1180x820")
        self.minsize(1000, 700)
        self._running = False
        self._last_output: Path | None = None
        self._batch_rows: list[tuple[str, str, str]] = []
        self.status = tk.StringVar(value="Готово к работе")
        self._build_style()
        self._build()

    def _build_style(self) -> None:
        style = ttk.Style(self)
        if "clam" in style.theme_names():
            style.theme_use("clam")
        style.configure("Title.TLabel", font=("Arial", 19, "bold"))
        style.configure("Heading.TLabel", font=("Arial", 12, "bold"))
        style.configure("Run.TButton", font=("Arial", 11, "bold"), padding=(12, 8))

    def _build(self) -> None:
        header = ttk.Frame(self, padding=(18, 14, 18, 8))
        header.pack(fill=X)
        ttk.Label(header, text="GC×GC Лаборатория", style="Title.TLabel").pack(side=LEFT)
        ttk.Label(header, text="RGCxGC + локальная обработка Agilent", foreground="#555").pack(side=LEFT, padx=16, pady=(8, 0))

        self.notebook = ttk.Notebook(self)
        self.notebook.pack(fill=BOTH, expand=True, padx=14, pady=8)
        self.home_tab = ttk.Frame(self.notebook, padding=18)
        self.single_tab = ttk.Frame(self.notebook, padding=18)
        self.compare_tab = ttk.Frame(self.notebook, padding=18)
        self.batch_tab = ttk.Frame(self.notebook, padding=18)
        self.results_tab = ttk.Frame(self.notebook, padding=18)
        self.peaks_tab = ttk.Frame(self.notebook, padding=18)
        self.log_tab = ttk.Frame(self.notebook, padding=12)
        for frame, title in (
            (self.home_tab, "Главная"),
            (self.single_tab, "Один образец · RGCxGC"),
            (self.compare_tab, "Сравнение двух образцов"),
            (self.batch_tab, "Выравнивание и MPCA"),
            (self.results_tab, "Результаты"),
            (self.peaks_tab, "Пики и спектры"),
            (self.log_tab, "Журнал"),
        ):
            self.notebook.add(frame, text=title)
        self._build_home()
        self._build_single()
        self._build_compare()
        self._build_batch()
        self._build_results()
        self._build_peaks()
        self._build_log()

        footer = ttk.Frame(self, padding=(16, 5, 16, 12))
        footer.pack(fill=X)
        self.progress = ttk.Progressbar(footer, mode="indeterminate", length=180)
        self.progress.pack(side=LEFT)
        ttk.Label(footer, textvariable=self.status).pack(side=LEFT, padx=12)

    def _build_home(self) -> None:
        ttk.Label(self.home_tab, text="Обработка без командной строки", style="Title.TLabel").pack(anchor="w")
        ttk.Label(
            self.home_tab,
            text=(
                "Выберите нужный раздел: штатная предобработка RGCxGC для NetCDF/CDF, "
                "сравнение двух Agilent .D/.D.zip или пакетное выравнивание и MPCA. "
                "Все исходные данные обрабатываются локально и никуда не отправляются."
            ),
            wraplength=950,
            justify="left",
        ).pack(anchor="w", pady=(8, 12))
        cards = ttk.Frame(self.home_tab)
        cards.pack(fill=X)
        descriptions = [
            ("Один образец", "Импорт NetCDF/CDF, фазовый сдвиг, коррекция базовой линии и Whittaker-сглаживание.", 1),
            ("Два образца", "TIC-карты, четыре способа нормирования, карта разности, топ областей и масс-спектры.", 2),
            ("Серия образцов", "Штатное 2D-COW-выравнивание RGCxGC, объединение, разворачивание и MPCA.", 3),
        ]
        for col, (title, text, tab_index) in enumerate(descriptions):
            box = ttk.LabelFrame(cards, text=title, padding=12)
            box.grid(row=0, column=col, padx=6, sticky="nsew")
            ttk.Label(box, text=text, wraplength=275, justify="left").pack(anchor="w", pady=(0, 9))
            ttk.Button(box, text="Открыть раздел", command=lambda i=tab_index: self.notebook.select(i)).pack(anchor="w")
            cards.columnconfigure(col, weight=1)
        checks = ttk.LabelFrame(self.home_tab, text="Готовность компьютера", padding=14)
        checks.pack(fill=X, pady=(12, 8))
        ttk.Label(checks, text="Проверка покажет наличие Python-модулей, R, RGCxGC и его зависимостей.").pack(side=LEFT)
        ttk.Button(checks, text="Проверить компоненты", command=self.check_environment).pack(side=RIGHT)
        install_text = "Компоненты встроены" if IS_FROZEN else "Установить компоненты"
        self.install_button = ttk.Button(checks, text=install_text, command=self.install_components)
        self.install_button.pack(side=RIGHT, padx=7)
        if IS_FROZEN:
            self.install_button.state(["disabled"])

        guide = ttk.Notebook(self.home_tab)
        guide.pack(fill=BOTH, expand=True, pady=(4, 0))
        workflow_help = ttk.Frame(guide, padding=8)
        parameters_help = ttk.Frame(guide, padding=8)
        experiments_help = ttk.Frame(guide, padding=8)
        guide.add(workflow_help, text="Что можно сделать")
        guide.add(parameters_help, text="Что означают параметры")
        guide.add(experiments_help, text="Что попробовать")

        self._readonly_help(
            workflow_help,
            """ОДИН ОБРАЗЕЦ · RGCxGC
Загрузить NetCDF/CDF → построить исходную 2D-карту → при необходимости сдвинуть фазу → убрать базовую линию → сгладить шум. Программа сохраняет изображение каждого этапа, поэтому изменения можно сравнить.

СРАВНЕНИЕ ДВУХ ОБРАЗЦОВ
Загрузить два Agilent .D или .D.zip → выбрать нормирование → при желании включить одинаковое сглаживание → получить две TIC-карты и карту «образец 1 − образец 2». Затем посмотреть области максимального различия, RT1, RT2, основные m/z и парные масс-спектры.

СЕРИЯ ОБРАЗЦОВ
Добавить несколько CDF → назначить названия и группы → выбрать опорную карту → выполнить 2D-COW-выравнивание → объединить данные → провести MPCA. Scores показывают различия между образцами, loadings — области карты, сильнее всего влияющие на разделение.

РЕЗУЛЬТАТЫ
PNG — карты и графики; CSV — численные значения; JSON/CSV parameters — параметры расчёта; RDS — объекты R для продолжения анализа.""",
        )
        self._readonly_help(
            parameters_help,
            """ПЕРИОД МОДУЛЯЦИИ — длительность одного цикла GC×GC. Определяет, как одномерный сигнал сворачивается в 2D-карту. Неверное значение сдвигает и искажает всю карту.

ФАЗОВЫЙ СДВИГ, % — циклически передвигает карту по RT2. Используется, если один пик разрезан между верхней и нижней границами. Если такой проблемы нет, оставьте 0.

КОРРЕКЦИЯ БАЗОВОЙ ЛИНИИ (ALS) — оценивает медленно меняющийся фон и вычитает его. Полезна при дрейфе и «подъёме» фона, но может менять слабые широкие сигналы.

WHITTAKER-СГЛАЖИВАНИЕ — уменьшает мелкий шум вдоль сигнала. Lambda задаёт силу: 1 — слабее, 10 — умеренно, 100 и выше — заметно сильнее. Порядок штрафа 1 лучше сохраняет резкие изменения, 2 даёт более плавную форму. Минимальная интенсивность обнуляет значения ниже порога.

СГЛАЖИВАНИЕ σ В СРАВНЕНИИ — отдельное двумерное Gaussian-сглаживание уже построенной карты. 0 — выключено; 0.5–1 — лёгкое; 1–2 — заметное. Оно делает изображение ровнее, но может объединить близкие пики. Для количественного результата начинайте с 0.

ЦВЕТОВЫЕ УРОВНИ — меняют только детализацию изображения, а не сами данные.

НОРМИРОВАНИЕ — «без» сохраняет абсолютный TIC; «по массе» сравнивает сигнал на 1 мг; «по максимуму» принимает самый большой TIC каждого образца за 100%; «по группе пиков» использует медиану нескольких сильных максимумов и меньше зависит от одного выброса.

ТОП ОБЛАСТЕЙ — сколько пространственно разнесённых различий показать и для скольких точек извлечь спектры.

2D-COW: СЕГМЕНТЫ делят карту на участки, МАКС. ДЕФОРМАЦИЯ ограничивает сдвиг. Большие значения дают больше свободы, но повышают риск искусственного совмещения.

MPCA: ЦЕНТРИРОВАНИЕ убирает общее среднее; МАСШТАБИРОВАНИЕ приравнивает вклад переменных разного масштаба; ЧИСЛО КОМПОНЕНТ задаёт, сколько направлений различий сохранить.""",
        )

        experiment_text = tk.Text(experiments_help, wrap="word", height=8, borderwidth=0, background="#f4f4f4", padx=10, pady=8)
        experiment_text.pack(fill=BOTH, expand=True)
        experiment_text.insert(
            "1.0",
            """Меняйте только один параметр за один запуск и сохраняйте результат в новую папку. Так будет понятно, что именно повлияло на карту.

• Сначала постройте вариант без сглаживания и коррекции фона.
• Затем включите только коррекцию базовой линии и сравните фон и слабые области.
• После этого включите Whittaker с lambda 10; отдельно попробуйте 1 и 100.
• Для двух образцов сравните σ = 0 и σ = 1. Не используйте сглаженную карту как единственное количественное доказательство.
• Сравните нормирование по максимуму и по группе 10 пиков. Если вывод меняется сильно, один максимальный пик, вероятно, неустойчив как опора.
• Всегда проверяйте исходные карты до карты разности: разность корректна только при совпадающих RT1/RT2-сетках.""",
        )
        experiment_text.configure(state="disabled")
        presets = ttk.Frame(experiments_help)
        presets.pack(fill=X, pady=(8, 0))
        ttk.Button(presets, text="Исходные данные без обработки", command=lambda: self.apply_preset("raw")).pack(side=LEFT)
        ttk.Button(presets, text="Бережная предобработка", command=lambda: self.apply_preset("gentle")).pack(side=LEFT, padx=7)
        ttk.Button(presets, text="Визуально сгладить сравнение", command=lambda: self.apply_preset("visual")).pack(side=LEFT)
        ttk.Button(presets, text="Подставить демонстрационный CDF", command=self.load_demo_cdf).pack(side=RIGHT)

    @staticmethod
    def _readonly_help(parent: ttk.Frame, content: str) -> None:
        text = tk.Text(parent, wrap="word", height=13, borderwidth=0, background="#f4f4f4", padx=10, pady=8)
        scroll = ttk.Scrollbar(parent, orient="vertical", command=text.yview)
        text.configure(yscrollcommand=scroll.set)
        text.pack(side=LEFT, fill=BOTH, expand=True)
        scroll.pack(side=RIGHT, fill=Y)
        text.insert("1.0", content)
        text.configure(state="disabled")

    def apply_preset(self, preset: str) -> None:
        if preset == "raw":
            self.do_baseline.set(False)
            self.do_smooth.set(False)
            self.dephase.set("0")
            self.sigma.set("0")
            message = "Выключены коррекция фона и оба сглаживания. Нормирование сравнения не изменено."
        elif preset == "gentle":
            self.do_baseline.set(True)
            self.do_smooth.set(True)
            self.penalty.set("2")
            self.smooth_lambda.set("10")
            self.min_int.set("0")
            self.dephase.set("0")
            self.sigma.set("0")
            message = "Включены ALS и умеренное Whittaker-сглаживание; двумерное сглаживание сравнения выключено."
        elif preset == "visual":
            self.sigma.set("1.0")
            message = "Для сравнения установлено лёгкое двумерное сглаживание σ = 1.0."
        else:
            return
        self.status.set(message)
        messagebox.showinfo("Параметры установлены", message + "\n\nРасчёт автоматически не запускался.")

    def load_demo_cdf(self) -> None:
        demo = ROOT / "inst" / "extdata" / "08GB.cdf"
        if not demo.exists():
            messagebox.showerror("Демо не найдено", f"Не найден файл: {demo}")
            return
        self.single_input.set(str(demo))
        self.single_output.set(str(USER_RESULTS / "demo_single"))
        self.mod_time.set("5")
        self.apply_preset("gentle")
        self.notebook.select(self.single_tab)

    def _path_row(self, parent, row: int, label: str, variable: tk.StringVar, mode: str = "file") -> None:
        ttk.Label(parent, text=label).grid(row=row, column=0, sticky="w", pady=5)
        ttk.Entry(parent, textvariable=variable).grid(row=row, column=1, sticky="ew", padx=8)
        if mode == "directory":
            command = lambda: self._choose_directory(variable)
        elif mode == "run":
            command = lambda: self._choose_run(variable)
        else:
            command = lambda: self._choose_file(variable, [("NetCDF/CDF", "*.cdf *.CDF *.nc *.NC"), ("Все файлы", "*")])
        ttk.Button(parent, text="Выбрать…", command=command).grid(row=row, column=2)
        parent.columnconfigure(1, weight=1)

    def _build_single(self) -> None:
        ttk.Label(self.single_tab, text="Предобработка одного образца средствами RGCxGC", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(self.single_tab, text="Входной формат: NetCDF/CDF. Каждый включённый этап сохраняется отдельной картинкой.", foreground="#555").pack(anchor="w", pady=(3, 12))
        paths = ttk.LabelFrame(self.single_tab, text="Данные", padding=12)
        paths.pack(fill=X)
        self.single_input = tk.StringVar()
        self.single_output = tk.StringVar(value=str(USER_RESULTS / "один_образец"))
        self._path_row(paths, 0, "Файл NetCDF/CDF", self.single_input)
        self._path_row(paths, 1, "Папка результатов", self.single_output, "directory")

        options = ttk.LabelFrame(self.single_tab, text="Параметры", padding=12)
        options.pack(fill=X, pady=12)
        self.mod_time = tk.StringVar(value="5")
        self.dephase = tk.StringVar(value="0")
        self.levels = tk.StringVar(value="100")
        self.do_baseline = tk.BooleanVar(value=True)
        self.do_smooth = tk.BooleanVar(value=True)
        self.penalty = tk.StringVar(value="2")
        self.smooth_lambda = tk.StringVar(value="10")
        self.min_int = tk.StringVar(value="0")
        fields = [
            ("Период модуляции, с", self.mod_time, "Нужен для сворачивания одномерного TIC в двумерную карту"),
            ("Фазовый сдвиг, %", self.dephase, "0 — не выполнять; допустимо 0–100"),
            ("Число цветовых уровней", self.levels, "Больше уровней — подробнее отображение"),
            ("Порядок штрафа", self.penalty, "Whittaker: 1 или 2"),
            ("Lambda", self.smooth_lambda, "Чем больше, тем сильнее сглаживание"),
            ("Минимальная интенсивность", self.min_int, "Значения ниже порога после сглаживания станут нулём"),
        ]
        for index, (label, variable, help_text) in enumerate(fields):
            row, col = divmod(index, 2)
            base = col * 3
            ttk.Label(options, text=label).grid(row=row, column=base, sticky="w", padx=(0, 4), pady=5)
            ttk.Entry(options, textvariable=variable, width=12).grid(row=row, column=base + 1, sticky="w", pady=5)
            ttk.Label(options, text=help_text, foreground="#666", wraplength=270).grid(row=row, column=base + 2, sticky="w", padx=(7, 18))
        toggles = ttk.Frame(options)
        toggles.grid(row=3, column=0, columnspan=6, sticky="w", pady=(10, 0))
        ttk.Checkbutton(toggles, text="Коррекция базовой линии (ALS)", variable=self.do_baseline).pack(side=LEFT, padx=(0, 20))
        ttk.Checkbutton(toggles, text="Whittaker-сглаживание", variable=self.do_smooth).pack(side=LEFT)
        ttk.Button(self.single_tab, text="Запустить предобработку", style="Run.TButton", command=self.run_single).pack(anchor="w", pady=8)

    def _build_compare(self) -> None:
        ttk.Label(self.compare_tab, text="Сравнение двух GC×GC–MS образцов", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(self.compare_tab, text="Можно выбрать распакованный каталог Agilent .D или архив .D.zip.", foreground="#555").pack(anchor="w", pady=(3, 12))
        paths = ttk.LabelFrame(self.compare_tab, text="Образцы", padding=12)
        paths.pack(fill=X)
        self.sample1 = tk.StringVar()
        self.sample2 = tk.StringVar()
        self.label1 = tk.StringVar(value="Образец 1")
        self.label2 = tk.StringVar(value="Образец 2")
        self.mass1 = tk.StringVar(value="1.0")
        self.mass2 = tk.StringVar(value="1.0")
        self.compare_output = tk.StringVar(value=str(USER_RESULTS / "сравнение"))
        for row, (title, path_var, label_var, mass_var) in enumerate((
            ("Образец 1", self.sample1, self.label1, self.mass1),
            ("Образец 2", self.sample2, self.label2, self.mass2),
        )):
            ttk.Label(paths, text=title).grid(row=row, column=0, sticky="w", pady=5)
            ttk.Entry(paths, textvariable=path_var).grid(row=row, column=1, sticky="ew", padx=7)
            ttk.Button(paths, text="Выбрать…", command=lambda v=path_var: self._choose_run(v)).grid(row=row, column=2)
            ttk.Label(paths, text="Название").grid(row=row, column=3, padx=(12, 3))
            ttk.Entry(paths, textvariable=label_var, width=16).grid(row=row, column=4)
            ttk.Label(paths, text="Масса, мг").grid(row=row, column=5, padx=(12, 3))
            ttk.Entry(paths, textvariable=mass_var, width=8).grid(row=row, column=6)
        ttk.Label(paths, text="Папка результатов").grid(row=2, column=0, sticky="w", pady=5)
        ttk.Entry(paths, textvariable=self.compare_output).grid(row=2, column=1, columnspan=4, sticky="ew", padx=7)
        ttk.Button(paths, text="Выбрать…", command=lambda: self._choose_directory(self.compare_output)).grid(row=2, column=5, columnspan=2)
        paths.columnconfigure(1, weight=1)

        options = ttk.LabelFrame(self.compare_tab, text="Как обрабатывать", padding=12)
        options.pack(fill=X, pady=12)
        self.normalization_ru = tk.StringVar(value="По максимальному TIC")
        self.sigma = tk.StringVar(value="0")
        self.top_peaks = tk.StringVar(value="10")
        self.top_count = tk.StringVar(value="10")
        self.compare_period = tk.StringVar()
        self.compare_origin = tk.StringVar()
        ttk.Label(options, text="Нормирование").grid(row=0, column=0, sticky="w")
        combo = ttk.Combobox(options, textvariable=self.normalization_ru, state="readonly", width=34)
        combo["values"] = ("Без нормирования", "По массе навески", "По максимальному TIC", "По группе крупнейших пиков")
        combo.grid(row=0, column=1, padx=7, sticky="w")
        ttk.Label(options, text="Сглаживание σ").grid(row=0, column=2, padx=(24, 3))
        ttk.Entry(options, textvariable=self.sigma, width=8).grid(row=0, column=3)
        ttk.Label(options, text="0 — без сглаживания", foreground="#666").grid(row=0, column=4, padx=5)
        ttk.Label(options, text="Пиков для опоры").grid(row=1, column=0, sticky="w", pady=8)
        ttk.Entry(options, textvariable=self.top_peaks, width=8).grid(row=1, column=1, sticky="w", padx=7)
        ttk.Label(options, text="Областей различия").grid(row=1, column=2, padx=(24, 3))
        ttk.Entry(options, textvariable=self.top_count, width=8).grid(row=1, column=3)
        ttk.Label(options, text="Период модуляции, с").grid(row=2, column=0, sticky="w")
        ttk.Entry(options, textvariable=self.compare_period, width=8).grid(row=2, column=1, sticky="w", padx=7)
        ttk.Label(options, text="Начало модуляции, с").grid(row=2, column=2, padx=(24, 3))
        ttk.Entry(options, textvariable=self.compare_origin, width=8).grid(row=2, column=3)
        ttk.Label(options, text="оставьте пустым для чтения из метода", foreground="#666").grid(row=2, column=4, padx=5)
        ttk.Label(options, text="Красное — выше в образце 1; синее — в образце 2", foreground="#666").grid(row=3, column=0, columnspan=5, sticky="w", pady=(6, 0))
        ttk.Button(self.compare_tab, text="Построить карты и спектры", style="Run.TButton", command=self.run_compare).pack(anchor="w", pady=8)

    def _build_batch(self) -> None:
        ttk.Label(self.batch_tab, text="Пакетное выравнивание и MPCA средствами RGCxGC", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(self.batch_tab, text="Добавьте минимум два NetCDF/CDF-файла. Первый образец по умолчанию используется как опорный.", foreground="#555").pack(anchor="w", pady=(3, 10))
        table_frame = ttk.Frame(self.batch_tab)
        table_frame.pack(fill=BOTH, expand=True)
        self.batch_tree = ttk.Treeview(table_frame, columns=("name", "group", "path"), show="headings", height=8)
        self.batch_tree.heading("name", text="Название")
        self.batch_tree.heading("group", text="Группа")
        self.batch_tree.heading("path", text="Файл")
        self.batch_tree.column("name", width=160)
        self.batch_tree.column("group", width=130)
        self.batch_tree.column("path", width=620)
        self.batch_tree.pack(side=LEFT, fill=BOTH, expand=True)
        scroll = ttk.Scrollbar(table_frame, orient="vertical", command=self.batch_tree.yview)
        scroll.pack(side=RIGHT, fill=Y)
        self.batch_tree.configure(yscrollcommand=scroll.set)
        buttons = ttk.Frame(self.batch_tab)
        buttons.pack(fill=X, pady=7)
        ttk.Button(buttons, text="Добавить CDF…", command=self.add_batch_files).pack(side=LEFT)
        ttk.Button(buttons, text="Изменить название/группу", command=self.edit_batch_row).pack(side=LEFT, padx=7)
        ttk.Button(buttons, text="Удалить", command=self.remove_batch_rows).pack(side=LEFT)

        options = ttk.LabelFrame(self.batch_tab, text="Параметры", padding=10)
        options.pack(fill=X)
        self.batch_output = tk.StringVar(value=str(USER_RESULTS / "серия_MPCA"))
        self.batch_align = tk.BooleanVar(value=True)
        self.batch_mpca = tk.BooleanVar(value=True)
        self.batch_center = tk.BooleanVar(value=True)
        self.batch_scale = tk.BooleanVar(value=False)
        self.segments = tk.StringVar(value="10,40")
        self.max_warp = tk.StringVar(value="1,8")
        self.npcs = tk.StringVar(value="3")
        self.reference_mode = tk.StringVar(value="Первый образец")
        ttk.Label(options, text="Папка результатов").grid(row=0, column=0, sticky="w")
        ttk.Entry(options, textvariable=self.batch_output).grid(row=0, column=1, columnspan=4, sticky="ew", padx=7)
        ttk.Button(options, text="Выбрать…", command=lambda: self._choose_directory(self.batch_output)).grid(row=0, column=5)
        ttk.Checkbutton(options, text="2D-COW-выравнивание", variable=self.batch_align).grid(row=1, column=0, sticky="w", pady=8)
        ttk.Label(options, text="Опорная карта").grid(row=1, column=1, sticky="e")
        reference_combo = ttk.Combobox(options, textvariable=self.reference_mode, state="readonly", width=18)
        reference_combo["values"] = ("Первый образец", "Средняя карта", "Максимальная карта", "Минимальная карта")
        reference_combo.grid(row=1, column=2, sticky="w", padx=5)
        ttk.Label(options, text="Сегменты").grid(row=1, column=3, sticky="e")
        ttk.Entry(options, textvariable=self.segments, width=10).grid(row=1, column=4, sticky="w", padx=5)
        ttk.Label(options, text="Макс. деформация").grid(row=1, column=5, sticky="e")
        ttk.Entry(options, textvariable=self.max_warp, width=10).grid(row=1, column=6, sticky="w", padx=5)
        ttk.Checkbutton(options, text="Выполнить MPCA", variable=self.batch_mpca).grid(row=2, column=0, sticky="w")
        ttk.Checkbutton(options, text="Центрировать", variable=self.batch_center).grid(row=2, column=1, sticky="e")
        ttk.Checkbutton(options, text="Масштабировать", variable=self.batch_scale).grid(row=2, column=2, sticky="w", padx=5)
        ttk.Label(options, text="Число компонент").grid(row=2, column=3, sticky="e")
        ttk.Entry(options, textvariable=self.npcs, width=10).grid(row=2, column=4, sticky="w", padx=5)
        ttk.Label(options, text="Предобработка серии использует параметры из вкладки «Один образец · RGCxGC».", foreground="#666").grid(row=3, column=0, columnspan=7, sticky="w", pady=(7, 0))
        options.columnconfigure(1, weight=1)
        ttk.Button(self.batch_tab, text="Запустить пакетный анализ", style="Run.TButton", command=self.run_batch).pack(anchor="w", pady=9)

    def _build_results(self) -> None:
        top = ttk.Frame(self.results_tab)
        top.pack(fill=X, pady=(0, 8))
        ttk.Label(top, text="Файлы последнего расчёта", style="Heading.TLabel").pack(side=LEFT)
        ttk.Button(top, text="Выбрать другую папку…", command=self.select_results_directory).pack(side=RIGHT)
        ttk.Button(top, text="Обновить", command=self.refresh_results).pack(side=RIGHT, padx=7)
        self.results_path = tk.StringVar(value="Расчёт ещё не запускался")
        ttk.Label(self.results_tab, textvariable=self.results_path, foreground="#555").pack(anchor="w", pady=(0, 8))
        self.results_tree = ttk.Treeview(self.results_tab, columns=("type", "size", "path"), show="headings")
        self.results_tree.heading("type", text="Тип")
        self.results_tree.heading("size", text="Размер")
        self.results_tree.heading("path", text="Файл")
        self.results_tree.column("type", width=100)
        self.results_tree.column("size", width=100)
        self.results_tree.column("path", width=760)
        self.results_tree.pack(fill=BOTH, expand=True)
        self.results_tree.bind("<Double-1>", lambda _event: self.open_selected_result())
        actions = ttk.Frame(self.results_tab)
        actions.pack(fill=X, pady=8)
        ttk.Button(actions, text="Открыть выбранный файл", command=self.open_selected_result).pack(side=LEFT)
        ttk.Button(actions, text="Открыть папку результатов", command=self.open_results_folder).pack(side=LEFT, padx=7)

    def _build_peaks(self) -> None:
        ttk.Label(self.peaks_tab, text="Области наибольшего различия", style="Heading.TLabel").pack(anchor="w")
        ttk.Label(
            self.peaks_tab,
            text="Таблица заполняется после сравнения двух образцов. Она показывает координаты, времена удерживания, знак разности и основные ионы.",
            foreground="#555",
            wraplength=950,
        ).pack(anchor="w", pady=(3, 10))
        columns = ("rank", "rt1", "rt2", "delta", "higher", "mz1", "mz2")
        self.peaks_tree = ttk.Treeview(self.peaks_tab, columns=columns, show="headings")
        headings = {
            "rank": "№", "rt1": "RT1, мин", "rt2": "RT2, с", "delta": "ΔTIC",
            "higher": "Выше в", "mz1": "Основные m/z образца 1", "mz2": "Основные m/z образца 2",
        }
        widths = {"rank": 45, "rt1": 90, "rt2": 80, "delta": 95, "higher": 130, "mz1": 280, "mz2": 280}
        for column in columns:
            self.peaks_tree.heading(column, text=headings[column])
            self.peaks_tree.column(column, width=widths[column], anchor="w")
        self.peaks_tree.pack(fill=BOTH, expand=True)
        actions = ttk.Frame(self.peaks_tab)
        actions.pack(fill=X, pady=8)
        ttk.Button(actions, text="Открыть изображение масс-спектров", command=self.open_spectra_image).pack(side=LEFT)
        ttk.Button(actions, text="Обновить таблицу", command=self.refresh_peak_table).pack(side=LEFT, padx=7)

    def _build_log(self) -> None:
        self.log = tk.Text(self.log_tab, wrap="word", font=("Menlo" if sys.platform == "darwin" else "Consolas", 10))
        self.log.pack(fill=BOTH, expand=True)
        self._log("Приложение запущено. Данные обрабатываются только локально.")

    def _choose_file(self, variable: tk.StringVar, filetypes) -> None:
        value = filedialog.askopenfilename(filetypes=filetypes)
        if value:
            variable.set(value)

    def _choose_directory(self, variable: tk.StringVar) -> None:
        value = filedialog.askdirectory()
        if value:
            variable.set(value)

    def _choose_run(self, variable: tk.StringVar) -> None:
        value = filedialog.askopenfilename(title="Выберите архив .D.zip", filetypes=[("Архивы .D.zip", "*.zip"), ("Все файлы", "*")])
        if not value:
            value = filedialog.askdirectory(title="Или выберите каталог .D")
        if value:
            variable.set(value)

    def _log(self, message: str) -> None:
        self.log.insert(END, message.rstrip() + "\n")
        self.log.see(END)

    def _set_running(self, running: bool, text: str) -> None:
        self._running = running
        self.status.set(text)
        if running:
            self.progress.start(12)
        else:
            self.progress.stop()

    def _run_process(self, title: str, command: list[str], output: Path | None = None) -> None:
        if self._running:
            messagebox.showwarning("Расчёт уже выполняется", "Дождитесь окончания текущей операции.")
            return
        self._log("\n" + "=" * 70)
        self._log(title)
        self._log("Команда: " + " ".join(command))
        self._set_running(True, title)
        self.notebook.select(self.log_tab)

        def worker() -> None:
            try:
                env = os.environ.copy()
                cache_root = Path(os.environ.get("LOCALAPPDATA", str(Path.home()))) / "GCxGC_Lab" / "cache" if IS_FROZEN else ROOT / ".matplotlib-cache"
                cache_root.mkdir(parents=True, exist_ok=True)
                env.setdefault("MPLCONFIGDIR", str(cache_root))
                bundled_r = ROOT / "runtime" / "R"
                bundled_library = ROOT / "r-library"
                if bundled_r.exists():
                    env["R_HOME"] = str(bundled_r)
                    env["PATH"] = str(bundled_r / "bin") + os.pathsep + env.get("PATH", "")
                if bundled_library.exists():
                    env["R_LIBS_USER"] = str(bundled_library)
                if sys.platform == "darwin":
                    env.update({"LANG": "en_US.UTF-8", "LC_ALL": "en_US.UTF-8", "LC_CTYPE": "en_US.UTF-8"})
                process = subprocess.Popen(command, cwd=ROOT, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, bufsize=1)
                assert process.stdout is not None
                for line in process.stdout:
                    self.after(0, self._log, line.rstrip())
                code = process.wait()
                if code != 0:
                    raise RuntimeError(f"Процесс завершился с кодом {code}. Подробности находятся в журнале.")
                self.after(0, self._process_done, output)
            except Exception as exc:
                details = traceback.format_exc()
                self.after(0, self._process_failed, exc, details)

        threading.Thread(target=worker, daemon=True).start()

    def _process_done(self, output: Path | None) -> None:
        self._set_running(False, "Расчёт успешно завершён")
        if output is not None:
            self._last_output = output
            self.refresh_results()
            self.notebook.select(self.results_tab)
            message = "Обработка успешно завершена. Результаты можно открыть во вкладке «Результаты»."
        else:
            message = "Операция успешно завершена."
        messagebox.showinfo("Готово", message)

    def _process_failed(self, exc: Exception, details: str) -> None:
        self._set_running(False, "Ошибка обработки")
        self._log(details)
        messagebox.showerror("Ошибка", str(exc))

    def check_environment(self) -> None:
        if IS_FROZEN:
            python_ok = (ROOT / "GCxGC_Worker.exe").exists() if os.name == "nt" else (ROOT / "GCxGC_Worker").exists()
            python_label = "встроен в приложение"
        else:
            command = [sys.executable, "-c", "import numpy,pandas,matplotlib,scipy,rainbow; print('Python-модули: OK')"]
            python_result = subprocess.run(command, cwd=ROOT, capture_output=True, text=True)
            python_ok = python_result.returncode == 0
            python_label = sys.version.split()[0]
        rscript = rscript_executable()
        lines = [f"Python: {python_label}", "Вычислительный модуль GC×GC–MS: " + ("готов" if python_ok else "не найден")]
        if rscript:
            library = ROOT / ("r-library" if IS_FROZEN else ".r-library")
            r_expression = f".libPaths(c(normalizePath('{str(library).replace('\\', '/')}'),.libPaths())); cat(requireNamespace('RGCxGC',quietly=TRUE), requireNamespace('RNetCDF',quietly=TRUE), requireNamespace('ptw',quietly=TRUE))"
            env = os.environ.copy()
            bundled_r = ROOT / "runtime" / "R"
            if bundled_r.exists():
                env["R_HOME"] = str(bundled_r)
                env["R_LIBS_USER"] = str(library)
            check = subprocess.run([rscript, "-e", r_expression], cwd=ROOT, env=env, capture_output=True, text=True)
            flags = check.stdout.strip().split()
            lines.append("R: найден")
            lines.append("RGCxGC / RNetCDF / ptw: " + (" / ".join(flags) if flags else "проверка не удалась"))
        else:
            lines.append("R: не найден")
        lines.append("\nЕсли компонент нет, откройте README_APP_RU.md с инструкцией установки.")
        messagebox.showinfo("Проверка компонентов", "\n".join(lines))
        self._log("Проверка компонентов:\n" + "\n".join(lines))

    def install_components(self) -> None:
        if IS_FROZEN:
            messagebox.showinfo("Компоненты встроены", "В установленной Windows-версии Python, R и RGCxGC уже включены.")
            return
        self._run_process(
            "Установка компонентов приложения",
            [sys.executable, str(SCRIPTS / "setup_app.py")],
        )

    def _require_path(self, text: str, label: str) -> Path:
        path = Path(text).expanduser()
        if not path.exists():
            raise ValueError(f"Не найдено: {label}: {path}")
        return path

    def run_single(self) -> None:
        try:
            input_path = self._require_path(self.single_input.get(), "файл NetCDF/CDF")
            output = Path(self.single_output.get()).expanduser()
            output.mkdir(parents=True, exist_ok=True)
            rscript = rscript_executable()
            if not rscript:
                raise ValueError("Rscript не найден. Установите R и пакет RGCxGC.")
            command = [rscript, str(SCRIPTS / "rgcxgc_app_backend.R"), "--mode", "single", "--input", str(input_path), "--output", str(output), "--mod-time", self.mod_time.get(), "--levels", self.levels.get(), "--dephase", self.dephase.get(), "--baseline", str(self.do_baseline.get()).lower(), "--smooth", str(self.do_smooth.get()).lower(), "--penalty", self.penalty.get(), "--lambda", self.smooth_lambda.get(), "--min-int", self.min_int.get()]
            self._run_process("Предобработка одного образца средствами RGCxGC", command, output)
        except Exception as exc:
            messagebox.showerror("Проверьте параметры", str(exc))

    def run_compare(self) -> None:
        normalization = {
            "Без нормирования": "raw",
            "По массе навески": "mass",
            "По максимальному TIC": "maximum",
            "По группе крупнейших пиков": "top-peaks",
        }[self.normalization_ru.get()]
        try:
            sample1 = self._require_path(self.sample1.get(), "образец 1")
            sample2 = self._require_path(self.sample2.get(), "образец 2")
            output = Path(self.compare_output.get()).expanduser()
            output.mkdir(parents=True, exist_ok=True)
            command = comparison_command() + [str(sample1), str(sample2), "--label1", self.label1.get(), "--label2", self.label2.get(), "--mass1", self.mass1.get(), "--mass2", self.mass2.get(), "--normalization", normalization, "--top-peaks", self.top_peaks.get(), "--smooth-sigma", self.sigma.get(), "--top-count", self.top_count.get(), "--output", str(output)]
            if self.compare_period.get().strip():
                command.extend(("--period-seconds", self.compare_period.get().strip()))
            if self.compare_origin.get().strip():
                command.extend(("--origin-seconds", self.compare_origin.get().strip()))
            self._run_process("Сравнение двух GC×GC–MS образцов", command, output)
        except Exception as exc:
            messagebox.showerror("Проверьте параметры", str(exc))

    def add_batch_files(self) -> None:
        files = filedialog.askopenfilenames(filetypes=[("NetCDF/CDF", "*.cdf *.CDF *.nc *.NC"), ("Все файлы", "*")])
        for filename in files:
            path = Path(filename)
            row = (path.stem, "Группа 1", str(path))
            self._batch_rows.append(row)
            self.batch_tree.insert("", END, values=row)

    def edit_batch_row(self) -> None:
        selected = self.batch_tree.selection()
        if len(selected) != 1:
            messagebox.showinfo("Выбор образца", "Выберите одну строку.")
            return
        item = selected[0]
        values = list(self.batch_tree.item(item, "values"))
        dialog = tk.Toplevel(self)
        dialog.title("Параметры образца")
        dialog.transient(self)
        dialog.grab_set()
        name = tk.StringVar(value=values[0])
        group = tk.StringVar(value=values[1])
        ttk.Label(dialog, text="Название").grid(row=0, column=0, padx=10, pady=8, sticky="w")
        ttk.Entry(dialog, textvariable=name, width=32).grid(row=0, column=1, padx=10, pady=8)
        ttk.Label(dialog, text="Группа").grid(row=1, column=0, padx=10, pady=8, sticky="w")
        ttk.Entry(dialog, textvariable=group, width=32).grid(row=1, column=1, padx=10, pady=8)
        def save() -> None:
            new_values = (name.get().strip() or Path(values[2]).stem, group.get().strip() or "Без группы", values[2])
            self.batch_tree.item(item, values=new_values)
            dialog.destroy()
        ttk.Button(dialog, text="Сохранить", command=save).grid(row=2, column=0, columnspan=2, pady=12)

    def remove_batch_rows(self) -> None:
        for item in self.batch_tree.selection():
            self.batch_tree.delete(item)

    def run_batch(self) -> None:
        try:
            rows = [self.batch_tree.item(item, "values") for item in self.batch_tree.get_children()]
            if len(rows) < 2:
                raise ValueError("Добавьте минимум два NetCDF/CDF-файла")
            output = Path(self.batch_output.get()).expanduser()
            output.mkdir(parents=True, exist_ok=True)
            manifest = output / "input_manifest.csv"
            with manifest.open("w", newline="", encoding="utf-8") as handle:
                writer = csv.writer(handle)
                writer.writerow(("name", "group", "path"))
                writer.writerows(rows)
            rscript = rscript_executable()
            if not rscript:
                raise ValueError("Rscript не найден. Установите R и пакет RGCxGC.")
            reference_mode = {"Первый образец": "first", "Средняя карта": "mean", "Максимальная карта": "max", "Минимальная карта": "min"}[self.reference_mode.get()]
            command = [rscript, str(SCRIPTS / "rgcxgc_app_backend.R"), "--mode", "batch", "--manifest", str(manifest), "--output", str(output), "--mod-time", self.mod_time.get(), "--baseline", str(self.do_baseline.get()).lower(), "--smooth", str(self.do_smooth.get()).lower(), "--penalty", self.penalty.get(), "--lambda", self.smooth_lambda.get(), "--min-int", self.min_int.get(), "--dephase", self.dephase.get(), "--levels", self.levels.get(), "--align", str(self.batch_align.get()).lower(), "--reference-mode", reference_mode, "--segments", self.segments.get(), "--max-warp", self.max_warp.get(), "--mpca", str(self.batch_mpca.get()).lower(), "--center", str(self.batch_center.get()).lower(), "--scale", str(self.batch_scale.get()).lower(), "--npcs", self.npcs.get()]
            self._run_process("Пакетное выравнивание и MPCA", command, output)
        except Exception as exc:
            messagebox.showerror("Проверьте параметры", str(exc))

    def select_results_directory(self) -> None:
        value = filedialog.askdirectory()
        if value:
            self._last_output = Path(value)
            self.refresh_results()

    def refresh_results(self) -> None:
        for item in self.results_tree.get_children():
            self.results_tree.delete(item)
        if self._last_output is None or not self._last_output.exists():
            self.results_path.set("Расчёт ещё не запускался")
            return
        self.results_path.set(str(self._last_output.resolve()))
        extensions = {".png": "Изображение", ".csv": "Таблица", ".json": "Параметры", ".txt": "Отчёт", ".rds": "Объект R"}
        for path in sorted(p for p in self._last_output.rglob("*") if p.is_file()):
            size = path.stat().st_size
            size_text = f"{size / 1024:.1f} КБ" if size < 1024 * 1024 else f"{size / 1024 / 1024:.1f} МБ"
            self.results_tree.insert("", END, values=(extensions.get(path.suffix.lower(), path.suffix or "Файл"), size_text, str(path)))
        self.refresh_peak_table()

    def refresh_peak_table(self) -> None:
        for item in self.peaks_tree.get_children():
            self.peaks_tree.delete(item)
        if self._last_output is None:
            return
        table = self._last_output / "top_delta_points_and_spectra.csv"
        if not table.exists():
            return
        with table.open(encoding="utf-8-sig", newline="") as handle:
            for row in csv.DictReader(handle):
                self.peaks_tree.insert(
                    "", END,
                    values=(
                        row.get("номер", ""), row.get("RT1_мин", ""), row.get("RT2_с", ""),
                        row.get("дельта_TIC", ""), row.get("выше_в", ""),
                        row.get("основные_mz_образец_1", ""), row.get("основные_mz_образец_2", ""),
                    ),
                )

    def open_spectra_image(self) -> None:
        if self._last_output is None:
            messagebox.showinfo("Нет результатов", "Сначала выполните сравнение двух образцов.")
            return
        image = self._last_output / "04_top_delta_mass_spectra.png"
        if not image.exists():
            messagebox.showinfo("Нет спектров", "В выбранной папке не найдено изображение масс-спектров.")
            return
        open_with_system(image)

    def open_selected_result(self) -> None:
        selected = self.results_tree.selection()
        if not selected:
            messagebox.showinfo("Файл не выбран", "Выберите файл в таблице.")
            return
        path = Path(self.results_tree.item(selected[0], "values")[2])
        try:
            open_with_system(path)
        except Exception as exc:
            messagebox.showerror("Не удалось открыть", str(exc))

    def open_results_folder(self) -> None:
        if self._last_output is None or not self._last_output.exists():
            messagebox.showinfo("Нет результатов", "Сначала выполните расчёт или выберите папку.")
            return
        open_with_system(self._last_output)


def main() -> None:
    app = GCxGCRussianApp()
    app.mainloop()


if __name__ == "__main__":
    main()
