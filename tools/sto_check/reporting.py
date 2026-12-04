"""Отчёт с основаниями, местами проверки и раздельными выводами."""
from collections import Counter, defaultdict
from dataclasses import asdict, dataclass
from datetime import datetime
from html import escape
import json
import os
from pathlib import Path
import tempfile

LABELS = {
    "fail": "Нарушение",
    "review": "Проверить вручную",
    "pass": "Проверено",
    "na": "Не применяется",
}
SOURCES = {
    "СТО 005–2026 ИРНИТУ": "https://www.istu.edu/local/modules/doc/download/41649",
    "ГОСТ Р 2.105–2019": "https://protect.gost.ru/gost/details/0dd3cdfa-c15a-47b3-9e3b-4a90a43005c8",
}


@dataclass(frozen=True)
class Finding:
    rule: str
    status: str
    where: str
    detail: str
    fix: str


class Report:
    def __init__(self, masso=True, eskd=False):
        self.masso = masso
        self.eskd = eskd
        self.findings = []
        self.inputs = {}
        self.time = datetime.now().astimezone().isoformat(timespec="seconds")

    def add(self, rule, status, where, detail, fix=""):
        if status not in LABELS:
            raise ValueError(f"Неизвестный статус {status}")
        self.findings.append(Finding(str(rule), status, str(where), str(detail), str(fix or "")))

    def grouped(self):
        groups = defaultdict(list)
        for entry in self.findings:
            groups[entry.rule].append(entry)
        return groups

    def summary(self):
        result = Counter()
        for group in self.grouped().values():
            statuses = {entry.status for entry in group}
            result[next(state for state in LABELS if state in statuses)] += 1
        return {key: result[key] for key in LABELS}

    @property
    def verdict(self):
        counts = self.summary()
        if counts["fail"]:
            return "Есть нарушения оформления"
        if counts["review"]:
            return "Автоматические проверки завершены. Требуется сверка"
        return "В выполненных проверках нарушений не обнаружено"

    def as_json(self):
        data = dict(version=1, created=self.time, inputs=self.inputs,
                    profile="masso" if self.masso else "sto", eskd_figure_labels=self.eskd,
                    verdict=self.verdict, rule_counts=self.summary(),
                    findings=[asdict(f) for f in self.findings])
        return json.dumps(data, ensure_ascii=False, indent=2) + "\n"

    def as_html(self):
        esc = lambda value: escape(str(value), quote=True)
        totals = self.summary()
        panel = "".join(f'<div class="stat {code}"><b>{totals[code]}</b>{label}</div>'
                        for code, label in LABELS.items())
        sections = []
        for state, label in LABELS.items():
            rules = []
            for name, findings in self.grouped().items():
                states = {f.status for f in findings}
                if next(key for key in LABELS if key in states) != state:
                    continue
                entries = []
                for item in findings:
                    if item.status == "pass" and state != "pass":
                        continue
                    fix = f'<div class="fix">{esc(item.fix)}</div>' if item.fix else ''
                    marker = f'<small>{esc(LABELS[item.status])}</small> ' if item.status != state else ''
                    entries.append(f'<li>{marker}<b>{esc(item.where)}</b> {esc(item.detail)}{fix}</li>')
                rules.append(f'<details class="rule {state}"><summary>{esc(name)}'
                             f'<span>{len(entries)}</span></summary><ul>{"".join(entries)}</ul></details>')
            if rules:
                sections.append(f'<section id="{state}"><h2>{label} <small>{totals[state]}</small></h2>'
                                + "".join(rules) + "</section>")
        inputs = "".join(f'<dt>{esc(key)}</dt><dd>{esc(val)}</dd>' for key, val in self.inputs.items())
        sources = " · ".join(f'<a href="{esc(link)}">{esc(title)}</a>' for title, link in SOURCES.items())
        profile = "МАССО, пояснительная записка" if self.masso else "СТО, пояснительная записка по ГОСТ 7.32"
        return f'''<!doctype html><html lang="ru"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Проверка оформления курсовой</title><style>
*{{box-sizing:border-box}}body{{background:#f5f6f7;color:#222f37;font:16px/1.5 "Segoe UI",Arial,sans-serif;margin:0}}
main{{max-width:1020px;margin:auto;padding:32px 20px 70px}}header,section{{background:white;padding:20px 26px;margin-bottom:16px;border:1px solid #d7dfe1;border-radius:8px}}
h1,h2,p{{margin:0 0 12px}}h2{{font-size:21px}}h1{{font-size:29px}}small,.muted{{color:#505f68}}
.stats{{display:flex;flex-wrap:wrap;gap:10px;margin:16px 0}}.stat{{border-left:4px solid #697984;padding:3px 12px;background:#f6f8f8}}.stat b{{display:block;font-size:22px}}
.fail{{border-color:#ae2928}}.review{{border-color:#aa6507}}.pass{{border-color:#197250}}.na{{border-color:#697984}}
dl{{display:grid;grid-template-columns:max-content 1fr;gap:5px 14px}}dt{{font-weight:bold}}dd{{margin:0;overflow-wrap:anywhere}}
.rule{{border-left-width:3px;border-left-style:solid;padding:6px 10px;margin:4px 0}}summary{{cursor:pointer;font-weight:600}}summary span{{float:right;color:#596a71}}
li{{margin:8px 0;overflow-wrap:anywhere}}.fix{{color:#394f5d}}a{{color:#175475}}button{{padding:5px 12px;margin-right:6px;cursor:pointer}}
@media print{{main{{max-width:none;padding:0}}section,header{{border:0}}button{{display:none}}summary{{break-after:avoid}}li{{break-inside:avoid}}}}
</style><main><header><h1>{esc(self.verdict)}</h1><p>{esc(profile)}</p><div class="stats">{panel}</div>
<p class="muted">Счётчики показывают число правил. Раскройте правило, чтобы увидеть все места и пояснения.</p>
<dl>{inputs}</dl><p class="muted">{esc(self.time)} · {sources}</p>
<button type="button" onclick="toggleRules(true)">Развернуть всё</button><button type="button" onclick="toggleRules(false)">Свернуть всё</button>
</header>{"".join(sections)}</main><script>function toggleRules(b){{document.querySelectorAll('details').forEach(d=>d.open=b)}};window.addEventListener('beforeprint',()=>toggleRules(true));</script></html>'''


def save_report(path: Path, content: str):
    path.parent.mkdir(parents=True, exist_ok=True)
    with tempfile.NamedTemporaryFile(mode="w", encoding="utf-8", dir=path.parent,
                                     prefix=".sto-", suffix=".tmp", delete=False) as dest:
        stage = Path(dest.name)
        try:
            dest.write(content)
        except BaseException:
            dest.close()
            stage.unlink(missing_ok=True)
            raise
    try:
        os.replace(stage, path)
    finally:
        stage.unlink(missing_ok=True)
