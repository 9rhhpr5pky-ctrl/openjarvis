"""Собрать веб-демо в один HTML-файл: python web_demo/build.py → web_demo/dist/index.html

Берёт интерфейс static/index.html без изменений и добавляет к нему:
исходники Python (их выполняет Pyodide в браузере), подмену fetch (shim.js),
экран загрузки и окно отчёта.
"""

import json
from pathlib import Path

HERE = Path(__file__).parent
APP = HERE.parent
PY_FILES = [APP / "taxaudit.py", APP / "llm.py", APP / "report.py", HERE / "webdemo.py"]

HEAD_EXTRA = """<meta name="claude:search" content="Интерактивное демо программы самопроверки налоговых рисков для ТОО и ИП Казахстана. Загружаете банковскую выписку или смотрите демо-компанию: программа находит риски (порог НДС, расхождение с декларацией, пеня, дробление платежей, выплаты физлицам) и показывает их списком. ИИ-аудитор пишет заключение и отвечает на вопросы. Похоже на панель налогового аудита.">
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
<div class="demo-banner"><b>Демо.</b> Программа работает прямо в браузере. Данные хранятся только в этой вкладке и пропадут после её закрытия. Можно загрузить и свою выписку: она никуда не отправляется, а ИИ получает данные со скрытыми названиями и БИН/ИИН.</div>
"""

BEFORE_MAIN = """<div id="reportModal" class="hidden"><div class="sheet"><style id="reportCss"></style>
<div class="bar"><button id="reportSave" class="primary">Скачать отчёт (HTML)</button><button id="reportClose">Закрыть</button></div>
<div id="reportBody"></div></div></div>
<script type="application/json" id="py-sources">{sources}</script>
<script src="https://cdn.jsdelivr.net/pyodide/v0.27.7/full/pyodide.js"></script>
<script>
{shim}
</script>
"""


def build() -> Path:
    html = (APP / "static" / "index.html").read_text(encoding="utf-8")
    sources = {p.name: p.read_text(encoding="utf-8") for p in PY_FILES}
    sources_json = json.dumps(sources, ensure_ascii=False).replace("<", "\\u003c")
    html = html.replace("<title>Налоговый аудит РК — самопроверка с ИИ</title>",
                        "<title>Налоговый аудит РК — демо</title>\n" + HEAD_EXTRA, 1)
    html = html.replace("<body>\n", "<body>\n" + BODY_START, 1)
    main = html.rindex("<script>")
    html = html[:main] + BEFORE_MAIN.format(
        sources=sources_json, shim=(HERE / "shim.js").read_text(encoding="utf-8")) + html[main:]
    out = HERE / "dist" / "index.html"
    out.parent.mkdir(exist_ok=True)
    out.write_text(html, encoding="utf-8")
    return out


if __name__ == "__main__":
    print(build())
