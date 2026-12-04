"""Запуск: python check_coursework.py [работа.docx] [--pdf работа.pdf]."""
import argparse
from dataclasses import replace
import re
from pathlib import Path
import sys
import tempfile
from zipfile import BadZipFile, ZipFile

from lxml import etree as ET

import pdf_only
import print_layout
import special
import structure
import typography
from render_pdf import export_copy
from reporting import Report, save_report


def paths_ok(source, pdf, html, json_file):
    if source.suffix.lower() not in {".docx", ".pdf"} or not source.is_file():
        raise ValueError("Выберите существующий DOCX или PDF.")
    if pdf and (pdf.suffix.lower() != ".pdf" or not pdf.is_file()):
        raise ValueError("Указанный PDF не найден.")
    targets = {source.resolve()}
    if pdf:
        targets.add(pdf.resolve())
    for path, extension in ((html, ".html"), (json_file, ".json")):
        if path is None:
            continue
        if path.suffix.lower() != extension or path.resolve() in targets:
            raise ValueError(f"Для отчёта выберите отдельный файл с расширением {extension}.")
        targets.add(path.resolve())


def verify(source, pdf=None, profile="masso", eskd=False, mode="auto", progress=None):
    source = Path(source).resolve()
    report = Report(masso=profile=="masso", eskd=eskd)
    report.inputs["Документ"] = source.name
    progress = progress or (lambda message: None)
    if source.suffix.lower() == ".pdf":
        if pdf or mode != "auto":
            raise ValueError("При проверке отдельного PDF не указывайте параметры DOCX.")
        progress("Проверка печатных листов PDF")
        try:
            pdf_only.check(source, report)
        except Exception as exc:
            raise ValueError(f"Не удалось прочитать PDF: {exc}") from exc
        return report
    try:
        with ZipFile(source) as package:
            root = ET.fromstring(package.read("word/document.xml"), ET.XMLParser(resolve_entities=False, no_network=True))
            if root.find("{http://schemas.openxmlformats.org/wordprocessingml/2006/main}body") is None:
                raise ValueError("В DOCX не найден текст в поддерживаемом формате WordprocessingML.")
    except (BadZipFile, KeyError, ET.XMLSyntaxError) as e:
        raise ValueError("Не удалось прочитать DOCX. Проверьте, что это открываемый документ Word без пароля.") from e
    with tempfile.TemporaryDirectory(prefix="sto-check-") as working:
        if mode == "auto" and pdf is None:
            for candidate in (source.with_suffix(".pdf"), source.with_suffix(".PDF")):
                if candidate.is_file():
                    pdf = candidate
                    break
        if pdf:
            pdf = Path(pdf).resolve()
            report.inputs["Печатная версия"] = pdf.name
        elif mode == "docx":
            report.inputs["Печатная версия"] = "Проверка только DOCX"
        else:
            progress("Подготовка временного PDF")
            pdf, description = export_copy(source, Path(working))
            report.inputs["Печатная версия"] = description
        modules = [(typography, "Шрифты, абзацы и поля"), (structure, "Структура и перекрёстные ссылки"),
                   (special, "Специальные требования"), (print_layout, "Печатные листы и переносы")]
        for module, name in modules:
            progress(name)
            try:
                module.check(source, pdf, report)
            except Exception as exc:
                report.add(f"Полнота проверки · {name}", "review", "Проверка не завершилась",
                           f"{type(exc).__name__}: {exc}", "Проверьте исходный файл и повторите проверку.")
    for index, finding in enumerate(report.findings):
        match = re.search(r"Рисунок ([А-Я\d.]+) \(лист (\d+) из \d+\)", finding.detail, re.I)
        if not match or not finding.where.startswith("DOCX"):
            continue
        page = getattr(report, "figure_pages", {}).get((match[1], int(match[2])))
        if page:
            report.findings[index] = replace(finding, where=f"{finding.where} · PDF, с. {page}")
    return report


def parser():
    args = argparse.ArgumentParser(description="Проверка курсовой по СТО 005–2026 ИРНИТУ.")
    args.add_argument("source", nargs="?", type=Path, help="Курсовая в DOCX или PDF")
    modes = args.add_mutually_exclusive_group()
    modes.add_argument("--pdf", type=Path, help="Печатная версия именно этого DOCX")
    modes.add_argument("--docx-only", action="store_true", help="Без экспорта и проверки PDF")
    modes.add_argument("--render", action="store_true", help="Заново экспортировать временный PDF")
    args.add_argument("--profile", choices=("masso","sto"), default="masso", help="МАССО или общие правила СТО для ПЗ по ГОСТ 7.32")
    args.add_argument("--eskd-figures", action="store_true", help="Считать п. 6.9.7 ГОСТ Р 2.105 обязательным для подписей многостраничных рисунков")
    args.add_argument("--html", type=Path, help="Файл HTML-отчёта (по умолчанию рядом с документом)")
    args.add_argument("--json", type=Path, help="Дополнительно записать подробный отчёт в JSON")
    return args


def main(argv=None):
    args = parser().parse_args(argv)
    if not args.source:
        if argv or sys.argv[1:]:
            parser().error("Укажите файл для проверки.")
        from desktop import launch
        return launch()
    try:
        html = args.html or args.source.with_suffix(".sto.html")
        paths_ok(args.source, args.pdf, html, args.json)
        mode = "docx" if args.docx_only else "render" if args.render else "auto"
        report = verify(args.source, args.pdf, args.profile, args.eskd_figures, mode)
        save_report(html, report.as_html())
        if args.json:
            save_report(args.json, report.as_json())
        if sys.stdout:
            print(report.verdict, "\n", html.resolve())
        if any(f.rule.startswith("Полнота проверки") and f.where=="Проверка не завершилась" for f in report.findings):
            return 2
        return 1 if report.summary()["fail"] else 3 if report.summary()["review"] else 0
    except (ValueError, OSError, RuntimeError, BadZipFile) as exc:
        if sys.stderr:
            print(f"Ошибка: {exc}", file=sys.stderr)
        return 2


if __name__ == "__main__":
    raise SystemExit(main())
