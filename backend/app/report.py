"""Tek sayfa HTML raporlar (tez ekleri ve demo için).

Dış kaynak (yazı tipi, betik, stil dosyası) kullanılmaz; dosya tek başına
açılır, e-postayla gönderilebilir. Tarayıcıdan "PDF olarak yazdır" ile PDF'e
çevrilir; yazdırma stilleri sayfa bölünmelerini ayarlar.
"""

from __future__ import annotations

from datetime import datetime
from html import escape

MAX_ROWS = 100

RISK_LABEL = {"high": "Yüksek", "medium": "Orta", "low": "Düşük"}
CHANGE_LABEL = {"added": "eklendi", "modified": "değişti", "deleted": "silindi"}
CONTRACT_LABEL = {"removed": "kaldırıldı", "signature": "imza değişti"}

STYLE = """
* { box-sizing: border-box; }
body { margin: 0; font: 13px/1.5 system-ui, -apple-system, 'Segoe UI', sans-serif;
  color: #101828; background: #f6f7f9; }
main { max-width: 1040px; margin: 0 auto; padding: 32px 28px 48px; background: #fff; }
h1 { margin: 0 0 4px; font-size: 22px; }
h2 { margin: 28px 0 10px; padding-bottom: 6px; font-size: 15px; border-bottom: 1px solid #e4e7ec; }
.meta { color: #667085; }
.cards { display: grid; grid-template-columns: repeat(auto-fill, minmax(150px, 1fr));
  gap: 8px; margin-top: 18px; }
.card { padding: 10px 12px; border: 1px solid #e4e7ec; border-radius: 8px; }
.card b { display: block; font-size: 20px; font-variant-numeric: tabular-nums; }
.card span { color: #667085; font-size: 12px; }
.card.warn { border-color: #fecdca; background: #fff6f5; }
.card.warn b { color: #d92d20; }
table { width: 100%; border-collapse: collapse; font-size: 12px; }
th, td { padding: 5px 8px; text-align: left; vertical-align: top; border-bottom: 1px solid #f2f4f7; }
th { color: #667085; font-weight: 600; background: #f9fafb; }
td.num, th.num { text-align: right; font-variant-numeric: tabular-nums; white-space: nowrap; }
code { font: 11.5px ui-monospace, 'Cascadia Code', Consolas, monospace; overflow-wrap: anywhere; }
.risk { display: inline-block; padding: 0 7px; border-radius: 99px; font-size: 11px; font-weight: 600; }
.risk.high { color: #912018; background: #fee4e2; }
.risk.medium { color: #93370d; background: #fef0c7; }
.risk.low { color: #854a0e; background: #fef9c3; }
.note { color: #667085; font-size: 12px; }
.chain { color: #475467; font-size: 11px; }
footer { margin-top: 32px; color: #98a2b3; font-size: 11px; }
@media print {
  body { background: #fff; }
  main { padding: 0; max-width: none; }
  h2 { break-after: avoid; }
  tr, .card { break-inside: avoid; }
}
"""


def _e(value) -> str:
    return escape("" if value is None else str(value))


def _num(value) -> str:
    if isinstance(value, float):
        return f"{value:.2f}".replace(".", ",")
    if isinstance(value, int):
        return f"{value:,}".replace(",", ".")
    return _e(value if value is not None else "–")


def _page(title: str, subtitle: str, body: str) -> str:
    stamp = datetime.now().strftime("%d.%m.%Y %H:%M")
    return (
        "<!DOCTYPE html><html lang='tr'><head><meta charset='utf-8'>"
        f"<meta name='viewport' content='width=device-width, initial-scale=1'><title>{_e(title)}</title>"
        f"<style>{STYLE}</style></head><body><main>"
        f"<h1>{_e(title)}</h1><div class='meta'>{subtitle}</div>{body}"
        f"<footer>CodeMap Engine &amp; API ImpactGuard · {stamp}</footer></main></body></html>"
    )


def _cards(items: list[tuple[str, object, bool]]) -> str:
    cells = "".join(
        f"<div class='card{' warn' if warn else ''}'><b>{_num(value)}</b><span>{_e(label)}</span></div>"
        for label, value, warn in items
    )
    return f"<div class='cards'>{cells}</div>"


def _table(headers: list[str], rows: list[list[str]], numeric: frozenset | set = frozenset(),
           empty: str = "") -> str:
    if not rows:
        return f"<p class='note'>{_e(empty)}</p>" if empty else ""
    head = "".join(f"<th class='num'>{_e(h)}</th>" if i in numeric else f"<th>{_e(h)}</th>"
                   for i, h in enumerate(headers))
    body = "".join(
        "<tr>" + "".join(f"<td class='num'>{c}</td>" if i in numeric else f"<td>{c}</td>"
                         for i, c in enumerate(row)) + "</tr>"
        for row in rows[:MAX_ROWS]
    )
    more = (f"<p class='note'>… ve {len(rows) - MAX_ROWS} satır daha (tamamı JSON raporunda).</p>"
            if len(rows) > MAX_ROWS else "")
    return f"<table><thead><tr>{head}</tr></thead><tbody>{body}</tbody></table>{more}"


def _code(value) -> str:
    return f"<code>{_e(value)}</code>"


def _risk(risk: str) -> str:
    return f"<span class='risk {_e(risk)}'>{_e(RISK_LABEL.get(risk, risk))}</span>"


def _violations(arch: dict | None) -> str:
    if not arch:
        return ""
    if "error" in arch:
        return f"<h2>Mimari kurallar</h2><p class='note'>architecture.yml okunamadı: {_e(arch['error'])}</p>"
    rows = [[_code(v["source"]), _code(v["target"]), _e(f"{v['from_layer']} → {v['to_layer']}"),
             _e(v["rule"]), _num(v["links"])] for v in arch.get("violations", [])]
    layers = ", ".join(f"{_e(layer['name'])} ({layer['files']} dosya)" for layer in arch.get("layers", []))
    return (
        "<h2>Mimari kurallar</h2>"
        f"<p class='note'>Katmanlar: {layers}. "
        f"Hiçbir katmana girmeyen dosya: {arch.get('unassigned_files', 0)}.</p>"
        + _table(["Kaynak", "Hedef", "Katmanlar", "Kural", "Bağlantı"], rows, {4},
                 empty="Kural ihlali yok.")
    )


def analysis_report_html(data: dict) -> str:
    snapshot = data.get("snapshot") or {}
    metrics = data.get("metrics") or {}
    summary = metrics.get("summary", {})
    api = (data.get("api") or {}).get("stats", {})
    db = (data.get("database") or {}).get("stats", {})
    arch = data.get("architecture")
    commit = (snapshot.get("commit_sha") or "")[:12]

    body = _cards([
        ("Dosya", summary.get("files"), False),
        ("Dosya bağımlılığı", summary.get("dependencies"), False),
        ("Uç nokta", api.get("endpoints"), False),
        ("Bağlanan API çağrısı", f"{api.get('matched_calls', 0)} / {api.get('client_calls', 0)}", False),
        ("Tablo", db.get("tables"), False),
        ("Döngüsel bağımlılık", summary.get("cycles"), bool(summary.get("cycles"))),
        ("God Class", summary.get("god_classes"), bool(summary.get("god_classes"))),
        ("CC > 10 fonksiyon", summary.get("complex_functions"), False),
        ("Ortalama CC", summary.get("avg_complexity"), False),
        ("Bağımlılık derinliği", summary.get("depth"), False),
        ("Modül kümesi", summary.get("modules"), False),
        ("Modülerlik (Q)", summary.get("modularity"), False),
    ] + ([("Kural ihlali", arch["summary"]["violations"], arch["summary"]["violations"] > 0)]
         if arch and "summary" in arch else []))

    body += ("<h2>Değişmesi en riskli dosyalar</h2><p class='note'>Risk = Ca (bağımlı dosya sayısı) "
             "× dosyadaki toplam çevrimsel karmaşıklık.</p>")
    body += _table(["Dosya", "Ca", "Toplam CC", "Risk"],
                   [[_code(r["id"]), _num(r["ca"]), _num(r["complexity"]), _num(r["score"])]
                    for r in metrics.get("risky_files", [])], {1, 2, 3}, empty="Yok.")

    body += "<h2>God Class</h2>"
    body += _table(["Sınıf", "WMC", "ATFD", "TCC"],
                   [[_code(c["id"]), _num(c["wmc"]), _num(c["atfd"]), _num(c["tcc"])]
                    for c in metrics.get("god_classes", [])], {1, 2, 3},
                   empty="WMC, ATFD ve TCC eşiklerinin üçünü birden aşan sınıf yok.")

    body += "<h2>Döngüsel bağımlılıklar</h2>"
    body += _table(["Dosya sayısı", "Paketler", "Üyeler (ilk 30)"],
                   [[_num(c["size"]), _e(", ".join(c["packages"])), _e(", ".join(c["members"]))]
                    for c in metrics.get("cycles", [])], {0}, empty="Döngü yok.")

    body += ("<h2>Modül kümeleri (Louvain)</h2><p class='note'>Birbirine yoğun bağlı dosya grupları; "
             "iç uyum = küme içi bağımlılıkların kümeye dokunan tüm bağımlılıklara oranı.</p>")
    body += _table(["Küme", "Dosya", "Klasör", "İç", "Dış", "İç uyum"],
                   [[_e(m["name"]), _num(m["size"]), _num(m["folders"]), _num(m["internal"]),
                     _num(m["external"]), _num(m["cohesion"])] for m in metrics.get("modules", [])],
                   {1, 2, 3, 4, 5}, empty="Küme yok.")

    body += "<h2>Paketler (ana diziden uzaklığa göre)</h2>"
    body += _table(["Paket", "Dosya", "Ca", "Ce", "I", "A", "D"],
                   [[_code(p["name"] or "kök dizin"), _num(p["files"]), _num(p["ca"]), _num(p["ce"]),
                     _num(p["instability"]), _num(p["abstractness"]), _num(p["distance"])]
                    for p in metrics.get("packages", [])[:30]], {1, 2, 3, 4, 5, 6})

    body += _violations(arch)

    endpoints = (data.get("api") or {}).get("endpoints", [])
    body += "<h2>Uç noktalar</h2>"
    body += _table(["Metot", "Yol", "Çerçeve", "İşleyici"],
                   [[_e(e.get("method")), _code(e.get("path")), _e(e.get("framework")),
                     _code(e.get("handler"))]
                    for e in endpoints], empty="Uç nokta bulunamadı.")

    tables = (data.get("database") or {}).get("tables", [])
    body += "<h2>Veritabanı tabloları</h2>"
    body += _table(["Tablo", "Kolon", "Kaynak"],
                   [[_code(t["name"]), _num(len(t["columns"])), _e(", ".join(t.get("frameworks") or []))]
                    for t in tables], {1}, empty="Tablo bulunamadı.")

    subtitle = f"{_e(snapshot.get('repo', ''))} · commit <code>{_e(commit)}</code>"
    return _page("CodeMap analiz raporu", subtitle, body)


def impact_report_html(data: dict) -> str:
    summary = data.get("summary", {})
    risk = summary.get("risk", {})
    source = f"PR #{data['pr']}" if data.get("pr") is not None else "commit karşılaştırması"
    subtitle = (f"{_e(data.get('repo', ''))} · {source} · <code>{_e((data.get('base') or '')[:12])}</code> → "
                f"<code>{_e((data.get('head') or '')[:12])}</code>")

    body = _cards([
        ("Değişen dosya", summary.get("changed_files"), False),
        ("Değişen sembol", summary.get("changed_symbols"), False),
        ("Etkilenen yapı", summary.get("affected"), False),
        ("Yüksek risk", risk.get("high"), bool(risk.get("high"))),
        ("Orta risk", risk.get("medium"), False),
        ("Düşük risk", risk.get("low"), False),
        ("Etkilenen uç nokta", summary.get("endpoints"), False),
        ("Kırılan API sözleşmesi", summary.get("breaking_contracts"),
         bool(summary.get("breaking_contracts"))),
        ("Çalıştırılacak test", summary.get("tests"), False),
    ])

    contracts = data.get("contracts", [])
    if contracts:
        body += "<h2>Kırılan API sözleşmeleri</h2>"
        body += _table(["Değişiklik", "Uç nokta", "Ayrıntı", "Etkilenen istemciler"],
                       [[_e(CONTRACT_LABEL.get(c["change"], c["change"])),
                         _code(f"{c['method']} {c['path']}"), _e(c["detail"]),
                         "<br>".join(_code(x) for x in c["clients"])] for c in contracts])

    body += "<h2>Değişen semboller</h2>"
    body += _table(["Sembol", "Tür", "Değişiklik"],
                   [[_code(c["id"]), _e(c.get("node_type")), _e(CHANGE_LABEL.get(c["change"], c["change"]))]
                    for c in data.get("changed", [])], empty="Kod sembolü değişmedi.")

    model = data.get("model") or {}
    body += ("<h2>Etkilenen yapılar</h2><p class='note'>Skor: yol boyunca kenar türü ağırlıklarının ve "
             f"her adımda λ = {_num(model.get('decay', 0.85))} sönümlenmesinin çarpımı; en güçlü yol.</p>")
    body += _table(["Yapı", "Risk", "Skor", "Uzaklık", "İlişki", "Neden"],
                   [[_code(a["id"]) + (" <b>kırılır</b>" if a.get("breaking") else ""), _risk(a["risk"]),
                     _num(a["score"]), _num(a["distance"]), _e(a.get("relation")),
                     f"<span class='chain'>{' → '.join(_e(x) for x in a.get('chain', [])[1:])}</span>"]
                    for a in data.get("affected", [])], {2, 3}, empty="Başka yapı etkilenmiyor.")

    body += "<h2>Etkilenen uç noktalar</h2>"
    body += _table(["Uç nokta", "Risk", "Skor"],
                   [[_code(e["id"].split("::")[-1]), _risk(e["risk"]), _num(e["score"])]
                    for e in data.get("endpoints", [])], {2}, empty="Yok.")

    body += "<h2>Değişen kodun dokunduğu tablolar</h2>"
    body += _table(["Tablo", "Erişim", "Kod"],
                   [[_code(t["table"].removeprefix("db:")), _e("yazma" if t["mode"] == "write" else "okuma"),
                     _code(t["by"])] for t in data.get("touched_tables", [])], empty="Yok.")

    body += "<h2>Çalıştırılması gereken testler</h2>"
    body += _table(["Test"], [[_code(t)] for t in data.get("tests", [])], empty="Etkilenen test bulunamadı.")

    drift = data.get("architecture_drift")
    if drift and "summary" in drift:
        s = drift["summary"]
        body += (f"<h2>Mimari sapma</h2><p>İhlal sayısı {s['before']} → {s['after']} "
                 f"({s['introduced']} yeni, {s['resolved']} giderilen).</p>")
        body += _table(["Yeni ihlal", "Hedef", "Kural"],
                       [[_code(v["source"]), _code(v["target"]), _e(v["rule"])]
                        for v in drift.get("introduced", [])])

    body += "<h2>Değişen dosyalar</h2>"
    body += _table(["Dosya", "Durum"],
                   [[_code(f["new_path"] or f["old_path"]), _e(f["status"])] for f in data.get("files", [])])
    return _page("CodeMap değişiklik etkisi raporu", subtitle, body)


RELATION_LABEL = {
    "dependent": "Tohuma bağımlı (etki yönü)",
    "dependency": "Tohumun bağımlılığı (ters yön)",
    "sibling": "Kardeş (ortak bağımlılık / bağımlı)",
    "unrelated": "Graf bağı yok",
}


def _pct(value) -> str:
    return "—" if value is None else f"%{value * 100:.1f}"


def accuracy_report_html(data: dict) -> str:
    """Etki tahmininin geçmişle ölçülen isabeti (güven paneli)."""
    stats = data.get("commits", {})
    subtitle = (f"{_e(data.get('repo', ''))} · <code>{_e((data.get('commit_sha') or '')[:12])}</code> · "
                f"{_num(stats.get('used'))} commit, {_num(data.get('queries'))} sorgu")
    body = (
        "<p class='note'>Geçmiş commit'lerde bir dosya değiştiğinde, aynı commit'te değişen diğer "
        "dosyalar doğru cevap sayılır. Birlikte değişim gerçek etkinin alt sınırıdır: etkilenen ama "
        "değişmesi gerekmeyen dosyalar yanlış sayılır.</p>"
    )
    body += _cards([
        ("Okunan commit", stats.get("total"), False),
        ("Ölçülen commit", stats.get("used"), False),
        ("Sorgu", data.get("queries"), False),
    ])
    methods = data.get("methods", {})
    body += "<h2>Yöntemler</h2>"
    body += _table(
        ["Yöntem", "P@1", "P@5", "P@10", "R@10", "MAP", "MRR", "Kapsama"],
        [[_e(m.get("label", key)), _pct(m.get("p@1")), _pct(m.get("p@5")), _pct(m.get("p@10")),
          _pct(m.get("r@10")), _pct(m.get("map")), _pct(m.get("mrr")), _pct(m.get("recall"))]
         for key, m in methods.items()],
        numeric={1, 2, 3, 4, 5, 6, 7},
    )
    calibration = data.get("calibration")
    if calibration:
        body += "<h2>Risk sınıfına göre isabet</h2>"
        body += _table(["Risk", "Tahmin", "Birlikte değişen", "Oran"],
                       [[_e(RISK_LABEL[level]), _num(b["predicted"]), _num(b["correct"]),
                         _pct(b["precision"])] for level, b in calibration.items()], numeric={1, 2, 3})
    relations = data.get("relations") or {}
    total = sum(relations.values())
    if total:
        body += "<h2>Birlikte değişen dosyaların grafla ilişkisi</h2>"
        body += _table(["İlişki", "Çift", "Oran"],
                       [[_e(RELATION_LABEL.get(k, k)), _num(v), _pct(v / total)]
                        for k, v in relations.items()],
                       numeric={1, 2})
    return _page("CodeMap tahmin güveni raporu", subtitle, body)
