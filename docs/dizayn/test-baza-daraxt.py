#!/usr/bin/env python3
"""Builds a static four-screen board for the Test baza hierarchy."""

C = dict(bg="#F5F5F1", card="#FFFFFF", bd="#E1E5E2", tx="#1B2626",
         sec="#5B6868", mut="#7A8686", teal="#0F6B6B", teal2="#0F5A5A",
         tealbg="#E3F0EE", yel="#F2B12B")

P = {
    "mat": ("#E3F0EE", "#0F6B6B", "M5 8h6M8 5v6M14 8h5M5 16l4 4M9 16l-4 4M14 15h5M14 19h5"),
    "fiz": ("#E6EEFA", "#3B5FA8", "M2 12A10 4 0 1 0 22 12A10 4 0 1 0 2 12M7 3.34A10 4 60 1 0 17 20.66A10 4 60 1 0 7 3.34M17 3.34A10 4 120 1 0 7 20.66A10 4 120 1 0 17 3.34M13.6 12A1.6 1.6 0 1 0 10.4 12A1.6 1.6 0 1 0 13.6 12"),
    "tar": ("#F6EBDC", "#8A5A2B", "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 7v5l3.5 2"),
    "kim": ("#FCEBE8", "#B3352A", "M9 3h6M10 3v6L5 19a1.5 1.5 0 0 0 1.3 2h11.4a1.5 1.5 0 0 0 1.3-2L14 9V3M7.5 15h9"),
    "bio": ("#E6F3E8", "#2F6B3F", "M4 20C4 10 10 4 20 4c0 10-6 16-16 16zM5 19c4-5 7-7 11-8"),
    "geo": ("#E4F1F4", "#2E6B7A", "M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM3.5 12h17M12 3a14 14 0 0 1 0 18a14 14 0 0 1 0-18"),
    "ing": ("#F0EBF8", "#6B4E9E", "M3 6h11M8.5 4v2M10.5 6c0 5-3.5 9-7.5 9M6.5 11c2 3 4.5 4.8 7.5 6M13.5 20l4-9 4 9M15 17.5h5"),
    "ona": ("#FFF1D6", "#B36B00", "M4 5a2 2 0 0 1 2-2h12v16H6a2 2 0 0 0-2 2zM4 21V5M8 7h6M8 11h5"),
}

NAV = [("Asosiy", "M4 4h7v7H4zM13 4h7v7h-7zM4 13h7v7H4zM13 13h7v7h-7z", 0),
       ("Testlar", "M2 5.5C4.5 4 8 4 12 6c4-2 7.5-2 10-.5V19c-2.5-1.5-6-1.5-10 .5-4-2-7.5-2-10-.5zM12 6v13.5", 1),
       ("Statistika", "M4 20V10M10 20V4M16 20v-7M22 20H2", 0),
       ("Profil", "M20 21a8 8 0 0 0-16 0M12 13a5 5 0 1 0 0-10 5 5 0 0 0 0 10z", 0)]


def ico(path, stroke, size=20):
    return (f'<svg width="{size}" height="{size}" viewBox="0 0 24 24" fill="none" '
            f'stroke="{stroke}" stroke-width="2" stroke-linecap="round" '
            f'stroke-linejoin="round"><path d="{path}"/></svg>')


def header(title, tabs=False):
    h = ['<div class="hd">', '<div class="hrow">',
         f'<div class="ibtn">{ico("M19 12H5M11 6l-6 6 6 6", C["tx"])}</div>',
         f'<div class="h1">{title}</div>',
         f'<div class="mk">{ico("M12 5v14M5 12h14", "#1B1A12", 18)}Yaratish</div>', '</div>']
    if tabs:
        h.append(
            '<div class="tabs">'
            '<div class="tab">Mening testlarim<span class="pil off">5</span></div>'
            '<div class="tab on">Test baza<span class="pil">198</span></div></div>')
    return "".join(h)


def search(ph):
    return (f'<div class="srch">{ico("M11 18a7 7 0 1 0 0-14 7 7 0 0 0 0 14zM20 20l-4-4", C["mut"], 18)}'
            f'<span>{ph}</span></div></div>')


def crumb(label, count):
    chip = ""
    if label:
        chip = (f'<div class="chip">{ico("m15 6-6 6 6 6", C["teal2"], 14)}{label}</div>')
    return f'<div class="crow">{chip}<span class="cnt">{count}</span></div>'


def section(name, note):
    return f'<div class="sec"><span class="sn">{name}</span><i></i><span class="sx">{note}</span></div>'


def row(name, sub, key=None, num=None, pill=None, play=False):
    bg, fg, path = P[key] if key else P["mat"]
    badge = (f'<span class="bd" style="background:{bg};color:{fg}">{num}</span>' if num
             else f'<span class="bd" style="background:{bg}">{ico(path, fg)}</span>')
    right = ""
    if pill:
        right = f'<span class="tag" style="background:{bg};color:{fg}">{pill}</span>'
    right += ('<span class="play"><svg width="13" height="13" viewBox="0 0 24 24" fill="#fff">'
              '<path d="M7 4.5v15l12-7.5z"/></svg></span>' if play
              else ico("m9 6 6 6-6 6", C["mut"], 18))
    return (f'<div class="row">{badge}<span class="txt"><b>{name}</b>'
            f'<span>{sub}</span></span>{right}</div>')


def nav():
    out = ['<div class="nav">']
    for label, path, on in NAV:
        fg = C["teal2"] if on else C["mut"]
        bg = C["tealbg"] if on else "transparent"
        out.append(f'<div class="nv" style="color:{fg};font-weight:{800 if on else 600}">'
                   f'<span class="nb" style="background:{bg}">{ico(path, fg)}</span>{label}</div>')
    return "".join(out) + "</div>"


def screen(label, body):
    return f'<div class="col"><div class="lbl">{label}</div><div class="ph">{body}{nav()}</div></div>'


# ---- screen 1: fanlar -------------------------------------------------------
s1 = header("Test baza", tabs=True) + search("Fan yoki test nomi…")
s1 += '<div class="list">' + crumb(None, "8 ta fan · 198 ta test")
for nm, n, k in [("Matematika", 88, "mat"), ("Fizika", 81, "fiz"), ("Tarix", 14, "tar"),
                 ("Kimyo", 3, "kim"), ("Biologiya", 3, "bio"), ("Geografiya", 3, "geo"),
                 ("Ingliz tili", 3, "ing"), ("Ona tili va adabiyoti", 3, "ona")]:
    s1 += row(nm, f"{n} ta test", key=k)
s1 += "</div>"

# ---- screen 2: matematika ---------------------------------------------------
s2 = header("Matematika") + search("Bob yoki test nomidan izlash…")
s2 += '<div class="list">' + crumb("Fanlar", "88 ta test")
s2 += section("GEOMETRIYA", "40 bob · 85 ta test")
for i, (nm, n) in enumerate([("Burchaklar va masofalar", 2),
                             ("Parallel to‘g‘ri chiziqlarda burchaklar", 2),
                             ("Uchburchakda burchaklar", 3),
                             ("Uchburchak tengsizligi", 2),
                             ("To‘g‘ri burchakli uchburchak", 3),
                             ("Sinuslar va kosinuslar teoremasi", 3)], 1):
    s2 += row(nm, f"{n} ta test", key="mat", num=i)
s2 += section("ARALASH", "3 ta test")
s2 += row("Matematika: asosiy bilimlar testi", "30 savol · ~30 daqiqa", key="mat", play=True)
s2 += "</div>"

# ---- screen 3: bob ----------------------------------------------------------
s3 = header("Geometriya") + search("Shu bob testlaridan izlash…")
s3 += '<div class="list">' + crumb("Matematika", "4 ta test")
s3 += ('<div class="bob"><span class="bn">6</span><span class="bt">'
       '<b>Sinuslar va kosinuslar teoremasi</b>'
       '<span>6-bob · har bir testda 20 savol</span></span></div>')
for i in range(1, 5):
    s3 += row(f"{i}-test", "20 savol · ~20 daqiqa", key="mat", num=i, play=True)
s3 += ('<div class="nxt"><span>Keyingi bob<b>7 · Uchburchak yuzi. 1-qism</b></span>'
       + ico("m9 6 6 6-6 6", "#0F5A5A", 18) + "</div>")
s3 += "</div>"

# ---- screen 4: tarix --------------------------------------------------------
s4 = header("Tarix") + search("To‘plam yoki test nomidan izlash…")
s4 += '<div class="list">' + crumb("Fanlar", "14 ta test")
s4 += ('<div class="note">'
       + ico("M12 21a9 9 0 1 0 0-18 9 9 0 0 0 0 18zM12 8h.01M11 12h1v4h1", "#8A5A2B", 18)
       + '<span>Bu fanda bob darajasi yo‘q: testlar katta va aralash mavzuli. '
         'Shuning uchun to‘plamdan to‘g‘ridan-to‘g‘ri testga o‘tiladi.</span></div>')
s4 += section("SINF BO‘YICHA", "5 ta test")
for nm, sub, n in [("6-sinf", "Qadimgi dunyo tarixi", 1),
                   ("7-sinf", "Jahon va O‘zbekiston tarixi", 2),
                   ("8-sinf", "Jahon va O‘zbekiston tarixi", 2)]:
    s4 += row(nm, sub, key="tar", pill=f"{n} ta test")
s4 += section("DTM VARIANTLARI", "6 ta test")
s4 += row("Tarix, 11-variant (DTM 2023)", "30 savol · ~30 daqiqa", key="tar", play=True)
s4 += section("ARALASH", "3 ta test")
s4 += row("Tarix: asosiy bilimlar testi", "10 savol · ~10 daqiqa", key="tar", play=True)
s4 += "</div>"

CSS = f"""
*{{margin:0;padding:0;box-sizing:border-box}}
body{{width:1860px;height:1180px;background:#E8E8E1;font-family:'Inter',system-ui,sans-serif;
 color:{C['tx']};overflow:hidden;padding:46px 64px 64px}}
.ttl{{font-family:'Fraunces',Georgia,serif;font-size:36px;font-weight:700;letter-spacing:-.6px}}
.sub{{margin-top:9px;font-size:18px;font-weight:500;color:#59625C;letter-spacing:.1px}}
.board{{margin-top:30px;display:flex;gap:56px}}
.col{{width:390px}}
.lbl{{height:34px;display:flex;align-items:center;gap:9px;font-size:15px;font-weight:800;color:#44504A}}
.lbl b{{width:23px;height:23px;border-radius:7px;background:{C['teal']};color:#fff;font-size:12px;
 display:flex;align-items:center;justify-content:center}}
.ph{{width:390px;height:844px;border-radius:36px;background:{C['bg']};overflow:hidden;
 display:flex;flex-direction:column;box-shadow:0 18px 44px rgba(27,38,38,.14)}}
.hd{{flex:none;display:flex;flex-direction:column;gap:10px;padding:16px 18px 8px}}
.hrow{{display:flex;align-items:center;gap:10px}}
.ibtn{{width:44px;height:44px;flex:none;border-radius:14px;border:1px solid {C['bd']};
 background:#fff;display:flex;align-items:center;justify-content:center}}
.h1{{flex:1;min-width:0;font-family:'Fraunces',Georgia,serif;font-size:23px;font-weight:700;
 white-space:nowrap;overflow:hidden;text-overflow:ellipsis}}
.mk{{height:44px;padding:0 14px 0 10px;border-radius:14px;background:{C['yel']};color:#1B1A12;
 font-size:14px;font-weight:800;display:flex;align-items:center;gap:6px;flex:none}}
.tabs{{display:grid;grid-template-columns:1fr 1fr;gap:4px;padding:4px;border-radius:16px;background:#E9EEEC}}
.tab{{height:40px;border-radius:12px;font-size:14px;font-weight:800;color:{C['sec']};
 display:flex;align-items:center;justify-content:center;gap:7px}}
.tab.on{{background:#fff;color:{C['teal2']};box-shadow:0 2px 6px rgba(27,38,38,.08)}}
.pil{{font-size:12px;font-weight:800;color:{C['teal2']};background:{C['tealbg']};padding:1px 7px;border-radius:999px}}
.pil.off{{background:transparent;color:{C['mut']}}}
.srch{{display:flex;align-items:center;gap:10px;height:44px;padding:0 14px;border:1px solid {C['bd']};
 border-radius:14px;background:#fff;color:{C['mut']};font-size:14px;margin:0 18px}}
.list{{flex:1;min-height:0;overflow:hidden;display:flex;flex-direction:column;gap:7px;padding:10px 18px 10px}}
.crow{{display:flex;align-items:center;gap:8px;min-height:28px}}
.chip{{height:28px;padding:0 10px 0 7px;border-radius:999px;background:{C['tealbg']};color:{C['teal2']};
 font-size:12px;font-weight:800;display:flex;align-items:center;gap:3px}}
.cnt{{flex:1;font-size:12px;font-weight:700;color:{C['sec']};text-align:right}}
.sec{{display:flex;align-items:baseline;gap:8px;padding:8px 2px 0}}
.sn{{font-size:11px;font-weight:800;letter-spacing:1.1px;color:{C['sec']}}}
.sec i{{flex:1;height:1px;background:#DFE4E1}}
.sx{{font-size:11px;font-weight:700;color:{C['mut']}}}
.row{{display:flex;align-items:center;gap:11px;padding:8px 11px;border-radius:17px;background:#fff;
 border:1px solid {C['bd']}}}
.bd{{width:40px;height:40px;flex:none;border-radius:13px;font-size:14px;font-weight:800;
 display:flex;align-items:center;justify-content:center}}
.txt{{flex:1;min-width:0;display:flex;flex-direction:column;gap:3px}}
.txt b{{font-size:14px;font-weight:800;line-height:1.3;display:-webkit-box;-webkit-line-clamp:2;
 -webkit-box-orient:vertical;overflow:hidden}}
.txt span{{font-size:12px;color:{C['sec']}}}
.tag{{font-size:12px;font-weight:800;padding:4px 9px;border-radius:999px;white-space:nowrap}}
.play{{width:38px;height:38px;flex:none;border-radius:12px;background:{C['teal']};
 display:flex;align-items:center;justify-content:center}}
.bob{{display:flex;align-items:center;gap:12px;padding:13px 14px;border-radius:18px;
 background:{C['teal']};color:#fff}}
.bn{{width:42px;height:42px;flex:none;border-radius:13px;background:rgba(255,255,255,.16);
 font-size:15px;font-weight:800;display:flex;align-items:center;justify-content:center}}
.bt{{flex:1;min-width:0;display:flex;flex-direction:column;gap:3px}}
.bt b{{font-size:15px;font-weight:800;line-height:1.25}}
.bt span{{font-size:12px;font-weight:600;color:#BFE0DE}}
.note{{display:flex;gap:10px;padding:12px 13px;border-radius:16px;background:#F6EBDC;border:1px solid #E6D3B8}}
.nxt{{display:flex;align-items:center;gap:10px;margin-top:3px;padding:12px 13px;border-radius:16px;
 background:transparent;border:1.5px dashed #BFD4D1}}
.nxt span{{flex:1;display:flex;flex-direction:column;gap:2px;font-size:11px;font-weight:700;
 letter-spacing:.6px;color:{C['mut']};text-transform:uppercase}}
.nxt b{{font-size:14px;font-weight:800;letter-spacing:0;text-transform:none;color:{C['teal2']}}}
.note svg{{flex:none;margin-top:1px}}
.note span{{font-size:12px;font-weight:600;line-height:1.45;color:#6B4620}}
.nav{{flex:none;display:grid;grid-template-columns:repeat(4,1fr);padding:8px 10px 22px;
 border-top:1px solid {C['bd']};background:#fff}}
.nv{{display:flex;flex-direction:column;align-items:center;gap:4px;padding:6px 0;font-size:11px}}
.nb{{width:52px;height:30px;border-radius:12px;display:flex;align-items:center;justify-content:center}}
"""

HTML = f"""<!doctype html><html lang="uz"><head><meta charset="utf-8">
<link rel="preconnect" href="https://fonts.googleapis.com">
<link href="https://fonts.googleapis.com/css2?family=Fraunces:opsz,wght@9..144,600;9..144,700&family=Inter:wght@400;500;600;700;800&display=swap" rel="stylesheet">
<style>{CSS}</style></head><body>
<div class="ttl">Test baza — fan, to‘plam, bob</div>
<div class="sub">Haqiqiy ma‘lumot: 198 ta tizim testi, 8 ta fan, 7 ta to‘plam · raqamlar bazadan olingan</div>
<div class="board">
{screen('<b>1</b>Fanlar', s1)}
{screen('<b>2</b>Fan → to‘plam va boblar', s2)}
{screen('<b>3</b>Bob → testlar', s3)}
{screen('<b>4</b>Boblarsiz fan', s4)}
</div></body></html>"""

open("/tmp/claude-1000/s/159514457282/scratchpad/canvas/board.html", "w").write(HTML)
print("ok")
