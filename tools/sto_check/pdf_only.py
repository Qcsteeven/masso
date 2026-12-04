"""Ограниченная проверка PDF, когда редактируемый оригинал не предоставлен."""
import re

import pdfplumber


def check(path, report):
    checked = 0
    unreadable = []
    last_numbers = []
    with pdfplumber.open(path) as doc:
        if not doc.pages:
            raise ValueError("PDF без страниц")
        report.inputs["Страниц"] = len(doc.pages)
        for index, page in enumerate(doc.pages, 1):
            width, height = sorted((page.width * 25.4 / 72, page.height * 25.4 / 72))
            if max(abs(width-210), abs(height-297)) > 1.5:
                a3 = max(abs(width-297), abs(height-420)) < 1.5
                status = "review" if a3 and not report.masso else "fail"
                report.add("СТО 5.4.1.2 · Формат PDF", status, f"Стр. {index}",
                           f"Размер листа {width:.1f} × {height:.1f} мм.",
                           "Проверьте допустимость формата листа для данного материала.")
            else:
                checked += 1
            chars = [c for c in page.chars if c.get("text", "").strip()]
            if not chars:
                unreadable.append(index)
                page.close()
                continue
            footer = page.crop((0, page.height-64, page.width, page.height)).extract_words()
            nums = [word for word in footer if re.fullmatch(r"\d+", word["text"]) and
                    abs((word["x0"]+word["x1"])/2-page.width/2) <= 12]
            if index == 1 and any(w["text"]=="1" for w in nums):
                report.add("СТО 5.4.3.2 · Номера страниц PDF", "review", "Стр. 1",
                           "Внизу по центру распознана цифра 1. Проверьте, является ли она номером страницы.")
            if index>1 and not any(w["text"]==str(index) for w in nums):
                last_numbers.append(index)
            page.close()
    if checked:
        report.add("СТО 5.4.1.2 · Формат PDF", "pass", "Печатные листы", f"А4 на {checked} стр.")
    if unreadable:
        report.add("PDF · Текстовый слой", "review", "Страницы " + ", ".join(map(str,unreadable)),
                   "Нет извлекаемого текста. Сверьте страницы визуально.")
    if last_numbers:
        report.add("СТО 5.4.3.2 · Номера страниц PDF", "review", "Страницы " + ", ".join(map(str,last_numbers)),
                   "Внизу по центру не удалось подтвердить ожидаемый номер.")
    elif not unreadable:
        report.add("СТО 5.4.3.2 · Номера страниц PDF", "pass", "Нижняя часть страниц",
                   "Видимые номера со второго листа соответствуют физическим страницам.")
    report.add("Полнота проверки · Требуется DOCX", "review", "Предоставлен только PDF",
               "Доступна предварительная проверка формата листов и нумерации.",
               "Для проверки стилей, содержания, подписей, переносов, источников и остальных правил выберите DOCX и этот PDF.")
