"""Regression tests for direct formatting, style inheritance and scope exceptions."""
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase, main
from zipfile import ZipFile

try:
    from . import typography as ty
    from .reporting import Report
except ImportError:
    import typography as ty
    from reporting import Report


NS = ty.W[1:-1]
STYLES = f"""<w:styles xmlns:w="{NS}">
<w:docDefaults><w:rPrDefault><w:rPr><w:rFonts w:ascii="Times New Roman" w:hAnsi="Times New Roman"/>
<w:sz w:val="28"/></w:rPr></w:rPrDefault></w:docDefaults>
<w:style w:styleId="Base" w:type="paragraph" w:default="1"><w:pPr>
<w:ind w:firstLine="709"/><w:jc w:val="both"/><w:spacing w:line="240" w:lineRule="auto"/>
</w:pPr></w:style>
<w:style w:styleId="Text" w:type="paragraph"><w:basedOn w:val="Base"/></w:style>
<w:style w:styleId="Foreign" w:type="character"><w:rPr><w:rFonts w:hAnsi="Arial"/>
<w:sz w:val="24"/></w:rPr></w:style>
<w:style w:styleId="DerivedForeign" w:type="character"><w:basedOn w:val="Foreign"/></w:style>
<w:style w:type="table" w:styleId="Gray"><w:tblStylePr w:type="firstRow"><w:tcPr>
<w:shd w:val="clear" w:fill="888888"/></w:tcPr></w:tblStylePr></w:style>
</w:styles>"""
SECTION = '<w:sectPr><w:pgSz w:w="11906" w:h="16838"/><w:pgMar w:top="850" w:bottom="1134" w:left="1701" w:right="567"/></w:sectPr>'


def para(text, pp="", rp=""):
    return f'<w:p><w:pPr>{pp}</w:pPr><w:r><w:rPr>{rp}</w:rPr><w:t>{text}</w:t></w:r></w:p>'


def run_check(content, masso=True, section=SECTION, settings="", styles=STYLES):
    with TemporaryDirectory() as temp:
        docx = Path(temp) / "input.docx"
        with ZipFile(docx, "w") as z:
            z.writestr("word/document.xml", f'<w:document xmlns:w="{NS}"><w:body>{content}{section}</w:body></w:document>')
            z.writestr("word/styles.xml", styles)
            z.writestr("word/settings.xml", f'<w:settings xmlns:w="{NS}">{settings}</w:settings>')
        report = Report(masso=masso)
        ty.check(docx, None, report)
        return {rule: {item.status for item in items} for rule, items in report.grouped().items()}


class TypographyTests(TestCase):
    def test_defaults_based_on_and_direct_overrides(self):
        style = '<w:pStyle w:val="Text"/>'
        foreign = '<w:rStyle w:val="DerivedForeign"/>'
        reset = foreign + '<w:rFonts w:hAnsi="Times New Roman"/><w:sz w:val="28"/>'
        mark = '<w:rPr><w:sz w:val="6"/><w:rFonts w:hAnsi="Wingdings"/></w:rPr>'
        clean = run_check(para("Текст", style + mark, reset))
        for rule in (ty.FONT, ty.SIZE, ty.BODY, ty.LINE):
            self.assertEqual(clean[rule], {"pass"})
        damaged = run_check(para("Текст", style + '<w:ind w:hanging="200"/><w:spacing w:line="360"/>', foreign))
        for rule in (ty.FONT, ty.SIZE, ty.BODY, ty.LINE):
            self.assertEqual(damaged[rule], {"fail"})

    def test_continuation_caption_is_centered_without_body_indent(self):
        caption = "Рисунок 16 (лист 2 из 3)"
        center = '<w:jc w:val="center"/><w:ind w:firstLine="0"/>'
        checked = run_check(para(caption, center))
        self.assertEqual(checked[ty.FIG_CAP], {"pass"})
        self.assertEqual(checked[ty.BODY], {"na"})
        self.assertEqual(run_check(para(caption))[ty.FIG_CAP], {"fail"})
        ordinary = run_check(para(caption + " показывает подготовку среды."))
        self.assertEqual(ordinary[ty.BODY], {"pass"})

    def test_character_font_only_applies_to_its_script(self):
        foreign = '<w:rFonts w:hAnsi="Arial"/>'
        self.assertEqual(run_check(para("Latin", rp=foreign))[ty.FONT], {"pass"})
        self.assertEqual(run_check(para("Кириллица", rp=foreign))[ty.FONT], {"fail"})

    def test_table_conditional_shading_and_profile_sizes(self):
        table = ('<w:tbl><w:tblPr><w:tblStyle w:val="Gray"/><w:tblLook w:firstRow="1"/></w:tblPr>'
                 '<w:tr><w:tc><w:tcPr><w:vAlign w:val="center"/></w:tcPr>' +
                 para("Название", '<w:jc w:val="center"/>', '<w:sz w:val="24"/>') + '</w:tc></w:tr></w:tbl>')
        local = run_check(table)
        self.assertEqual(local[ty.WHITE], {"fail"})
        self.assertEqual(local[ty.CELL_SIZE], {"fail"})
        self.assertEqual(run_check(table, masso=False)[ty.SIZE], {"pass"})
        direct_white = table.replace('<w:vAlign', '<w:shd w:val="clear" w:fill="FFFFFF"/><w:vAlign')
        self.assertEqual(run_check(direct_white)[ty.WHITE], {"pass"})

    def test_geometry_in_all_sections(self):
        first = SECTION.replace('w:left="1701"', 'w:left="567"').replace('11906', '23811')
        doc = '<w:p><w:pPr>' + first + '</w:pPr></w:p>' + para("Текст")
        got = run_check(doc, settings='<w:mirrorMargins/>')
        for rule in (ty.PAPER, ty.MARGINS, ty.MIRROR):
            self.assertEqual(got[rule], {"fail"})
        a3 = SECTION.replace('11906', '16838').replace('w:h="16838"', 'w:h="23811"')
        self.assertEqual(run_check("", section=a3)[ty.PAPER], {"fail"})
        self.assertEqual(run_check("", masso=False, section=a3)[ty.PAPER], {"review"})

    def test_unknown_theme_and_missing_geometry_require_review(self):
        doc = para("Текст", rp='<w:rFonts w:hAnsiTheme="majorHAnsi"/>')
        got = run_check(doc, section='<w:sectPr/>')
        for rule in (ty.FONT, ty.PAPER, ty.MARGINS):
            self.assertEqual(got[rule], {"review"})

    def test_heading_and_list_overrides(self):
        h = para("1.2 Заголовок", '<w:outlineLvl w:val="2"/><w:jc w:val="left"/>',
                 '<w:b w:val="0"/><w:u w:val="single"/>')
        items = para("Пункты") + para("– Первый;") + para("- второй;")
        result = run_check(h + items)
        for rule in (ty.HEAD, ty.HEAD_LEVEL, ty.LIST):
            self.assertEqual(result[rule], {"fail"})


if __name__ == "__main__":
    main()
