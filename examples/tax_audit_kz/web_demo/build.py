"""Собрать веб-демо: python web_demo/build.py [папка Pyodide] → web_demo/dist/

Берёт интерфейс static/index.html без изменений и добавляет к нему:
исходники Python (их выполняет Pyodide в браузере), подмену fetch (shim.js),
экран загрузки и окно отчёта.
"""

import base64
import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).parent
APP = HERE.parent
PY_FILES = [APP / "taxaudit.py", APP / "kgd.py", APP / "notices.py", APP / "llm.py", APP / "report.py",
            HERE / "webdemo.py"]

HEAD_EXTRA = """<meta name="claude:search" content="Интерактивное демо программы самопроверки налоговых рисков для ТОО и ИП Казахстана. Загружаете банковскую выписку или смотрите демо-компанию: программа находит риски (порог НДС, расхождение с декларацией, пеня, дробление платежей, выплаты физлицам) и сверяет банк с ЭСФ и лицевым счётом кабинета налогоплательщика и показывает их списком. ИИ-аудитор пишет заключение и отвечает на вопросы. Похоже на панель налогового аудита.">
<style>
  #pyLoading { position:fixed; inset:0; background:var(--bg); z-index:20; display:flex; flex-direction:column; align-items:center; justify-content:center; gap:14px; padding:24px; text-align:center; }
  #pyLoading .spin { width:38px; height:38px; border:4px solid var(--line); border-top-color:var(--acc); border-radius:50%; animation:spin 1s linear infinite; }
  @keyframes spin { to { transform:rotate(360deg); } }
  @media (prefers-reduced-motion: reduce) { #pyLoading .spin { animation:none; } }
  .demo-banner { background:#fffaeb; border-bottom:1px solid #fedf89; padding:8px 20px; font-size:13px; }
  #reportModal { position:fixed; inset:0; background:rgba(15,23,42,.55); z-index:15; overflow:auto; padding:24px 12px; }
  #reportModal .sheet { background:#fff; color:#1d2433; max-width:960px; margin:0 auto; border-radius:10px; padding:20px; }
  #reportModal .bar { display:flex; gap:8px; justify-content:flex-end; margin-bottom:8px; }
</style>
"""

BODY_START = """<div id="pyLoading"><div class="spin"></div><b>Налоговый аудит РК — демо</b><div id="pyLoadingText" class="muted">Загрузка…</div></div>
<div class="demo-banner" data-i18n="demo_banner"><b>Демо.</b> Программа работает прямо в браузере. Данные хранятся только в этой вкладке и пропадут после её закрытия. Можно загрузить и свою выписку: она никуда не отправляется, а ИИ получает данные со скрытыми названиями и БИН/ИИН.</div>
"""

BEFORE_MAIN = """<div id="reportModal" class="hidden"><div class="sheet"><style id="reportCss"></style>
<div class="bar"><button id="reportSave" class="primary">Скачать отчёт (HTML)</button><button id="reportClose">Закрыть</button></div>
<div id="reportBody"></div></div></div>
<script type="application/json" id="py-sources">{sources}</script>
<script>
{shim}
</script>
"""


PYODIDE_CDN = "https://cdn.jsdelivr.net/pyodide/v0.27.7/full/"
# Файлы Pyodide, которые кладутся рядом со страницей (просмотрщик артефактов
# может не пускать к внешним CDN): ядро из npm-пакета pyodide@0.27.7 и пакет
# sqlite3 из полного выпуска Pyodide 0.27.7.
PYODIDE_FILES = ["pyodide.js", "pyodide.asm.js", "pyodide.asm.wasm", "python_stdlib.zip",
                 "pyodide-lock.json", "sqlite3-1.0.0-cp312-cp312-pyodide_2024_0_wasm32.whl"]


def build(pyodide_dir: str | None = None) -> Path:
    html = (APP / "static" / "index.html").read_text(encoding="utf-8")
    sources = {p.name: p.read_text(encoding="utf-8") for p in PY_FILES}
    sources_json = json.dumps(sources, ensure_ascii=False).replace("<", "\\u003c")
    html = html.replace("<title>Налоговый аудит РК — самопроверка с ИИ</title>",
                        "<title>Налоговый аудит РК — демо</title>\n" + HEAD_EXTRA, 1)
    html = html.replace("<body>\n", "<body>\n" + BODY_START, 1)
    main = html.rindex("<script>")
    url = "pyodide/" if pyodide_dir else PYODIDE_CDN
    shim = (HERE / "shim.js").read_text(encoding="utf-8").replace("__PYODIDE_URL__", url)
    html = html[:main] + BEFORE_MAIN.format(
        sources=sources_json, shim=shim) + html[main:]
    i18n = (APP / "static" / "i18n_kk.js").read_text(encoding="utf-8").replace("</", "<\\/")
    html = html.replace('<script src="i18n_kk.js"></script>', "<script>\n" + i18n + "\n</script>", 1)
    out = HERE / "dist" / "index.html"
    if out.parent.exists():
        shutil.rmtree(out.parent)
    out.parent.mkdir()
    if pyodide_dir:
        (out.parent / "pyodide").mkdir()
        for name in PYODIDE_FILES:
            src, dst = Path(pyodide_dir) / name, out.parent / "pyodide" / name
            if name.endswith((".zip", ".whl")):
                # Артефакты не отдают архивы: кладём их текстом (base64),
                # а shim.js разворачивает обратно, когда Pyodide их запросит.
                dst.with_name(name + ".b64.txt").write_bytes(base64.b64encode(src.read_bytes()))
            else:
                shutil.copy(src, dst)
    out.write_text(html, encoding="utf-8")
    return out


if __name__ == "__main__":
    # python web_demo/build.py [папка с файлами Pyodide]
    print(build(sys.argv[1] if len(sys.argv) > 1 else None))
