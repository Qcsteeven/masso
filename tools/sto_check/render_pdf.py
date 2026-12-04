"""Локальный экспорт копии документа для проверки печатной разбивки."""
import os
from pathlib import Path
import shutil
import subprocess
from xml.etree import ElementTree as ET


def run(args):
    flags = getattr(subprocess, "CREATE_NO_WINDOW", 0)
    return subprocess.run(args, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                          timeout=120, creationflags=flags, check=False)


def export_copy(docx: Path, directory: Path):
    source = directory / "coursework.docx"
    shutil.copyfile(docx, source)
    output = source.with_suffix(".pdf")
    attempts = []
    candidates = []
    if os.name == "nt":
        for root in ("ProgramFiles", "LOCALAPPDATA"):
            if os.environ.get(root):
                candidates.append(Path(os.environ[root]) / "ONLYOFFICE/DesktopEditors")
    for install in candidates:
        converter = install / "converter/x2t.exe"
        if not converter.is_file():
            continue
        fonts = Path(os.environ["LOCALAPPDATA"]) / "ONLYOFFICE/DesktopEditors/data/fonts"
        if not (fonts / "AllFonts.js").is_file():
            attempts.append("Не найден каталог шрифтов ONLYOFFICE")
            continue
        work = directory / "converter"
        work.mkdir(exist_ok=True)
        task = ET.Element("TaskQueueDataConvert")
        values = {"m_sFileFrom": source, "m_sFileTo": output, "m_nFormatTo": 513,
                  "m_sFontDir": fonts, "m_sAllFontsPath": fonts / "AllFonts.js",
                  "m_sTempDir": work, "m_bIsNoBase64": "true",
                  "m_sThemeDir": install / "editors/sdkjs/slide/themes"}
        for name, value in values.items():
            ET.SubElement(task, name).text = str(value)
        config = directory / "export.xml"
        ET.ElementTree(task).write(config, encoding="utf-8", xml_declaration=True)
        try:
            result = run([str(converter), str(config)])
        except (OSError, subprocess.TimeoutExpired) as exc:
            attempts.append(f"ONLYOFFICE: {exc}")
            continue
        if result.returncode == 0 and output.is_file() and output.stat().st_size:
            return output, "Временный экспорт из ONLYOFFICE"
        attempts.append(f"ONLYOFFICE завершил работу с кодом {result.returncode}")
    soffice = shutil.which("soffice") or shutil.which("libreoffice")
    if not soffice and os.name == "nt":
        p = Path(os.environ.get("ProgramFiles", "C:/Program Files")) / "LibreOffice/program/soffice.com"
        if p.exists():
            soffice = str(p)
    if soffice:
        output.unlink(missing_ok=True)
        try:
            profile = (directory / "office-profile").as_uri()
            result = run([soffice, f"-env:UserInstallation={profile}", "--headless", "--convert-to",
                          "pdf", "--outdir", str(directory), str(source)])
            if result.returncode == 0 and output.is_file() and output.stat().st_size:
                return output, "Временный экспорт из LibreOffice"
            attempts.append(f"LibreOffice завершил работу с кодом {result.returncode}")
        except (OSError, subprocess.TimeoutExpired) as exc:
            attempts.append(f"LibreOffice: {exc}")
    return None, ". ".join(attempts) or "Локальный редактор для экспорта в PDF не найден"
