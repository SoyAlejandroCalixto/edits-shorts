"""Renderiza un short 1080x1920@30 a salida/short-N.mp4 (H.264 High + AAC 320k, faststart: listo para YouTube y Windows).

Uso: python motor/render.py trabajo/<nombre> [--salida ruta.mp4]

Lee trabajo/<nombre>/decisiones.json y subs.json:
{
  "video": "brutos/x.mp4",
  "pantalla": [{"desde": 0, "centro": [640, 520], "ancho": 1000}, ...],   recorte de pantalla por tramo (s del bruto,
                 píxeles del bruto 1920x1080); se mantiene hasta el siguiente "desde". ancho <= ANCHO_MAX
                 (≈ 930 con la cámara actual: la capa de abajo, alto ≈ 1,16 × ancho, no puede pasar de 1080)
                 Nunca enseña las pestañas ni la barra de direcciones del navegador de arriba ni la barra de tareas
                 de abajo: limitar_pantalla encoge el ancho y mueve el centro para quedarse entre
                 config.json → pantalla_limites (arriba/abajo, en px del bruto); "sin_limites": true para no tocarlo
                 "seguir": [[t, x, y], ...] opcional: el centro va en línea recta de punto a punto (jugadas: seguir
                 al que lleva el balón)
                 "forzar": true opcional: el cambio va justo en ese "desde" aunque caiga dentro de un plano (solo
                 cuando el usuario pide enfocar algo en un momento concreto, p. ej. con el reel en marcha)
                 "centro_zoom": [x, y] opcional: centro durante el mini-zoom (la capa baja 128 px y la cámara tapa sus
                 128 px de arriba); puede quedar por encima del bruto para que lo de arriba (caras) no quede tapado
                 "seguir_zoom": [[t, x, y], ...] opcional: centro_zoom que va de punto a punto (compensa el zoom lento
                 de todo el fotograma, que empuja hacia abajo lo de la parte baja de la pantalla)
  "imagenes": [{"t": "L5:3", "archivo": "imagenes/x.jpg"}, ...],          con cam shot; "dur" o "hasta" opcional;
                 "modo": "abajo" (debajo de la cara, sin deformar; por defecto, config "imagen_modo") o "estirar"
                 (solo memes: deformada a toda la pantalla 1080x1920); "plano": "normal" = sin mini-zoom mientras está
                 (nunca hay cambio de plano dentro de una imagen: empieza y acaba con el mismo);
                 "cam_shot": false = sin cam shot al entrar; "recorte": [x, y, w, h] = trozo de la imagen (px)
                 que se usa antes de escalar (p. ej. centrar a un personaje en un meme estirado);
                 "archivo" puede ser un clip de vídeo (.mp4, .mov…, sin su audio) con "clip_desde": s del clip
                 donde empieza; "zoom_por_segundo" = zoom lento de esa imagen (por defecto zoom_imagen_por_segundo);
                 sus bordes se pegan al corte del bruto a <= cortes["alinear"] s; "exacto": true = no
                 "barra": {"de": 33, "a": 66, "anim": [t0, t1]} en vez de "archivo" = animación de barra que se
                 rellena (fondo #232323, relleno de rojo a verde, número dorado; ver motor/barra.py)
  "cam_shot_inicio": true                                                opcional: cam shot al empezar el short
  "completa": [{"desde": 2.67, "hasta": 4.53, "modo": "estirar"}, ...],   tramos del propio bruto a pantalla completa
                 (tapan cámara y pantalla; los subtítulos siguen encima). "estirar" = el fotograma 16:9 deformado a
                 9:16 (memes); "proporcion" = recorte 9:16 sin deformar centrado en "centro": [x, y] del bruto;
                 "caja" = solo la caja "caja": [x, y, w, h] del bruto (el vídeo de un reel) llenando toda la
                 pantalla sin deformar ni bandas (cover, centrado; "centro": [x, y] opcional para mover el recorte):
                 para el inicio sin la cara del usuario (su voz en off sobre el reel), solo cuando él lo pide
  "zooms": [[2.0, 5.5], ...]                                              opcional: fuerza los tramos de mini-zoom ([] = ninguno)
  "reaccion": [["L2", "L4"], ...]                                         opcional: tramos en que solo reacciona sin hablar
                 (suena el reel): plano normal, sin mini-zoom, todo el tramo; al volver a hablar entra el zoom
  "reel_caja": [x, y, w, h]                                              opcional: caja del vídeo al que reacciona en el
                 bruto; mientras está en marcha (se mueve), plano normal y sin cambios de plano (regla del canal: solo
                 se cambia de plano con el vídeo pausado); tras pausar, el zoom entra en el siguiente inicio de frase
  "zooms_desde": "L3"                                               opcional: sin mini-zoom antes de ese tiempo; el
                 plano que empieza ahí también es normal, el primer zoom entra en la frase siguiente
  "zoom_retraso": {"L4": 4}                                               opcional: retrasa N fotogramas el cambio de zoom
                 más cercano a ese tiempo (≤ 0,5 s)
  "cara_encima": [x, y, w, h]                                             opcional: tapa esa caja del bruto (la cámara de
                 otro que reacciona dentro del vídeo) con la cámara del usuario, rellenándola sin deformar
  "reel": [x, y, w, h]                                                    opcional: el short es solo esa caja del bruto (un
                 reel vertical) a pantalla completa, sin la cámara de arriba; el mini-zoom acerca hacia
                 "centro_zoom": [x, y] (por defecto el centro de cara_encima). Sin imágenes ni "completa"
  "titulos": [{"desde": 0, "hasta": 1.565, "texto": "¿VENDER A\\NMBAPPÉ?"}]  título grande en el centro (\\N = salto
                 de línea); "y": su centro vertical en px de la salida (por defecto titulo.y, el centro); con emojis
                 se pinta como imagen (motor/texto.py: emojis con fuentes/AppleColorEmoji.ttf, el resto con la del canal)
}
Tiempos "t": "L5" = inicio de la línea, "L5:3" = inicio de su palabra 3 (0 = primera), o segundos.
"""
import argparse
import json
import math
import re
import subprocess
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
from comun import CONFIG, RAIZ, cargar_palabras, lineas  # noqa: E402
from texto import render as render_texto, secuencia, tiene_emoji  # noqa: E402

W, H, FPS = CONFIG["salida"]["ancho"], CONFIG["salida"]["alto"], CONFIG["salida"]["fps"]
CAM, Z, SUB = CONFIG["camara"], CONFIG["zoom"], CONFIG["subtitulos"]
CAM_H = round(W * CAM["h"] / CAM["w"] / 2) * 2          # altura de la cámara en reposo (764)
CAM_HZ = round(CAM_H * Z["factor"] / 2) * 2             # altura de la cámara en mini-zoom (902)
BOT = H - CAM_H                                          # alto de la capa de abajo (1156)
# Ancho máximo del recorte de abajo: escalado, el bruto debe cubrir los BOT + 2 px de alto del recorte (si no, crop
# se sale del fotograma y ffmpeg se cae con 0xc0000005 sin decir nada)
ANCHO_MAX = min(1040, math.floor(1080 * W / (BOT + 3)))
PAD = round(CAM["h"] * CAM_HZ / CAM_H / 2) * 2 + 4       # alto de la cámara con relleno transparente debajo


VIDEOS = {".mp4", ".mov", ".webm", ".mkv", ".m4v"}   # "archivo" de imagen que es un clip de vídeo


def ff(args: list[str]):
    r = subprocess.run(["ffmpeg", "-v", "error", "-y", *args], cwd=RAIZ, capture_output=True, text=True)
    if r.returncode:
        raise RuntimeError(f"ffmpeg falló ({r.returncode & 0xFFFFFFFF:#x}):\n{r.stderr[-3000:]}")


def rel(p) -> str:
    """Rutas relativas a RAIZ: evitan los ':' de C:\\ dentro de los filtros de ffmpeg."""
    return Path(p).resolve().relative_to(RAIZ).as_posix()


def duracion(p: Path) -> float:
    r = subprocess.run(["ffprobe", "-v", "error", "-show_entries", "format=duration", "-of", "csv=p=0", str(p)],
                       capture_output=True, text=True, check=True)
    return float(r.stdout)


# Palabras que, en mayúscula y sin puntuación delante, marcan el inicio de una frase (Whisper a veces no pone puntos)
INICIOS = set("""y o pero que lo la el los las es fue era sea no ni han ha hay necesitan primero segundo tercero
    además entonces porque pues culpa tú te yo a en con para por si cuando como mientras luego claro""".split())


# Coletillas que van al final de una frase aunque Whisper las separe con coma: nunca abren frase
COLETILLAS = {"eh"}
# Las mismas, pero solo en pregunta ("¿no?" cierra frase; "No sé..." sí la abre)
COLETILLAS_PREGUNTA = {"no"}


def cortes_camara(video: Path) -> list[tuple[float, float]]:
    """Cortes del bruto (jump cuts) vistos en la cámara: [(t del primer fotograma nuevo, fuerza), ...].
    Fuerza = diferencia entre fotogramas / mediana local; un gesto da picos con la mediana alta, un corte no.
    También es corte un salto que dobla (cortes["vecinos"]) la diferencia de los 2 fotogramas de cada lado: así se
    ven los cortes que caen mientras gesticula (con la mediana alta no llegaban a "fuerza")."""
    import numpy as np
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=r_frame_rate",
                        "-of", "csv=p=0", str(video)], capture_output=True, text=True, check=True)
    num, _, den = r.stdout.split()[0].partition("/")
    fps = float(num) / float(den or 1)
    w, h = CAM["w"] // 2, CAM["h"] // 2
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vf",
                        f"crop={CAM['w']}:{CAM['h']}:{CAM['x']}:{CAM['y']},scale={w}:{h},format=gray",
                        "-f", "rawvideo", "-"], capture_output=True, check=True)
    f = np.frombuffer(r.stdout, np.uint8).reshape(-1, h, w).astype(np.float32)
    d = np.abs(np.diff(f, axis=0)).mean(axis=(1, 2))
    C = CONFIG["cortes"]
    out = []
    for i in range(len(d)):
        fuerza = d[i] / max(float(np.median(d[max(0, i - 15):i + 16])), 0.1)
        vecinos = max([*d[max(0, i - 2):i], *d[i + 1:i + 3]], default=0.0)
        salto = d[i] >= C["min_vecinos"] and d[i] >= C["vecinos"] * max(float(vecinos), 0.3)
        if salto or (d[i] >= C["min"] and fuerza >= C["fuerza"] and d[i] == d[max(0, i - 3):i + 4].max()):
            out.append(((i + 1) / fps, fuerza))
    return out


def reel_en_marcha(video: Path, caja) -> list[list[float]]:
    """Tramos [a, b] (s) en que el vídeo al que reacciona está en marcha: hay movimiento dentro de su caja del bruto
    (fracción de píxeles que cambian > umbral; el cursor solo no llega). Movimientos separados por ≤ hueco s son el
    mismo tramo (el vídeo del navegador va a menos fps y repite fotogramas); los de < min s se ignoran."""
    import numpy as np
    C = CONFIG["en_marcha"]
    r = subprocess.run(["ffprobe", "-v", "error", "-select_streams", "v", "-show_entries", "stream=r_frame_rate",
                        "-of", "csv=p=0", str(video)], capture_output=True, text=True, check=True)
    num, _, den = r.stdout.split()[0].partition("/")
    fps = float(num) / float(den or 1)
    x, y, w, h = caja
    sw, sh = 150, max(2, round(150 * h / w / 2) * 2)
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vf",
                        f"crop={w}:{h}:{x}:{y},scale={sw}:{sh},format=gray", "-f", "rawvideo", "-"],
                       capture_output=True, check=True)
    f = np.frombuffer(r.stdout, np.uint8).reshape(-1, sh, sw).astype(np.int16)
    d = (np.abs(np.diff(f, axis=0)) > 6).mean(axis=(1, 2))
    segs = []
    for i in np.where(d > C["umbral"])[0]:
        if segs and i - segs[-1][1] <= C["hueco"] * fps:
            segs[-1][1] = i
        else:
            segs.append([i, i])
    # i = diferencia entre i e i + 1: el primer fotograma que se mueve es i + 1
    return [[(a + 1) / fps, (b + 1) / fps] for a, b in segs if (b - a) / fps >= C["min"]]


def niveles_voz(video: Path):
    """Nivel del audio en dB cada 10 ms (para afinar los inicios de palabra de Whisper)."""
    import numpy as np
    r = subprocess.run(["ffmpeg", "-v", "error", "-i", str(video), "-vn", "-ac", "1", "-ar", "16000",
                        "-f", "f32le", "-"], capture_output=True, check=True)
    a = np.frombuffer(r.stdout, np.float32)
    n = len(a) // 160
    return 20 * np.log10(np.sqrt((a[:n * 160].reshape(n, 160).astype(np.float64) ** 2).mean(axis=1)) + 1e-9)


def arranque_voz(db, s: float) -> float:
    """Inicio real de la palabra que Whisper da en s (llega hasta ~0,25 s tarde): tras el silencio más hondo de los
    0,4 s previos, el primer instante en que la voz sube. Sin silencio claro (≥ 20 dB por debajo), s tal cual."""
    if db is None:
        return s
    i1 = min(round(s * 100), len(db) - 1)
    i0 = max(0, i1 - 40)
    if i1 - i0 < 3:
        return s
    m = i0 + int(db[i0:i1].argmin())
    ref = float(db[m:min(i1 + 10, len(db))].max())
    if ref - db[m] < 20:
        return s
    umbral = db[m] + 0.6 * (ref - db[m])
    k = next(k for k in range(m, len(db)) if db[k] >= umbral)
    return min(s, k / 100 - 0.01)


def fronteras_frase(palabras: list[dict], cortes=(), db=None) -> list[float]:
    """Inicios de frase: tras coma, punto, etc. o en una palabra en mayúscula que suele abrir frase.
    Si hay un corte del bruto entre la palabra anterior y la que abre frase, la frontera es el corte (Whisper da el
    inicio de palabra hasta ~0,25 s tarde y el zoom quedaba desfasado del corte). Un corte fuerte en una pausa también
    abre frase aunque el texto no lo marque. Sin corte, la frontera es el arranque real de la voz (arranque_voz), no el
    inicio de Whisper, para no cambiar de plano a mitad de la palabra.
    Regla del canal: una coma no abre frase ("De hecho, los hinchas…": el cambio iba en "los"), salvo con una pausa
    real de >= zoom["pausa_coma"] s; ni un punto de Whisper con la palabra siguiente en minúscula. El corte elegido
    nunca puede caer dentro de una palabra (mientras dice "risa" salía el cambio de plano)."""
    C = CONFIG["cortes"]
    out = []
    for a, b in zip(palabras, palabras[1:]):
        w = b["w"].strip("¿¡\"'")
        limpia = w.lower().strip(",.;:?!…")
        if limpia in COLETILLAS or (limpia in COLETILLAS_PREGUNTA and "?" in b["w"]):
            continue   # "¿eh?" y "¿no?" cierran la frase anterior, nunca abren una (regla del canal)
        fuerte = bool(re.search(r"[.;:?!…]$", a["w"])) and w[:1].isupper()
        coma = a["w"].endswith(",") and b["s"] - a["e"] >= Z.get("pausa_coma", 0.6)
        texto = fuerte or coma or bool(re.search(r"[.;:?!…,]$", a["w"]) is None and w[:1].isupper()
                                       and w.lower().strip(",.") in INICIOS)
        m = C["margen"] if texto else 0.1   # sin puntuación, solo si el corte cae en la pausa entre palabras
        cerca = [(t, f) for t, f in cortes if a["e"] - m <= t <= b["s"] + m and (texto or f >= C["fuerza_sola"])
                 and not dentro_de_palabra(t, palabras)]
        if cerca:
            t = min(cerca, key=lambda c: abs(c[0] - b["s"]))[0]   # el corte suele caer justo antes de hablar
            if not out or t - 0.002 > out[-1]:
                # Un pelo antes del fotograma del corte: con 3 decimales (1.567 > 1.5667) se perdía el primero
                out.append(t - 0.002)
            continue
        if texto:
            t = max(arranque_voz(db, b["s"]), a["e"] - 0.1)
            if not out or t > out[-1]:
                out.append(t)
    return out


def dentro_de_palabra(t: float, palabras, holgura: float = 0.06) -> bool:
    """t cae mientras dice una palabra (con holgura en sus bordes, que Whisper da a ojo)."""
    return any(w["s"] + holgura < t < w["e"] - holgura for w in palabras)


def alinear_a_cortes(zooms, cortes, imagenes, palabras=()) -> list[list[float]]:
    """Regla del canal: todo cambio de plano a <= cortes["alinear"] s de un corte del bruto va justo en el corte
    (un cambio a 2 fotogramas del corte queda rarísimo). Los bordes de imagen no se tocan aquí: ya van pegados
    a los cortes al leer las imágenes (salvo "exacto"). Nunca a un corte que cae dentro de una palabra: el cambio
    de plano quedaba a mitad de la palabra anterior, antes de que empezara la frase."""
    lim = CONFIG["cortes"]["alinear"]
    bordes_img = [t for im in imagenes for t in (im["a"], im["b"])]
    out = []
    for z in zooms:
        z = list(z)
        for j, v in enumerate(z):
            if any(abs(v - t) < 1e-3 for t in bordes_img):
                continue
            cerca = [t for t, _ in cortes if abs(t - v) <= lim and not dentro_de_palabra(t, palabras)]
            if cerca:
                z[j] = min(cerca, key=lambda t: abs(t - v)) - 0.002
        out.append(z)
    return out


def tramos_zoom(fronteras: list[float], dur: float, ini: float = 0.0, reaccion=()) -> list[list[float]]:
    """Alterna normal / mini-zoom solo en inicios de frase; las frases cortas se juntan hasta durar frase_min.
    El primer plano es siempre normal (regla del canal: nunca se empieza con zoom), también el que empieza en ini.
    reaccion = tramos [a, b] en que el usuario solo reacciona sin hablar (suena el reel): plano normal todo el tramo
    (regla del canal: su cara siempre sin zoom mientras escucha). El zoom en curso se cierra en a (si duraba menos de
    frase_min se quita) y al volver a hablar en b entra el mini-zoom."""
    reac = sorted(reaccion)
    inicios, finales = {a for a, _ in reac}, {b for _, b in reac}
    fr = sorted({t for t in fronteras if not any(a - 1e-3 <= t <= b + 1e-3 for a, b in reac)}
                | {t for r in reac for t in r if t > ini})
    zoom, out = False, []
    for t in fr:
        if t in inicios:
            if zoom and t - ini >= Z["frase_min"]:
                out.append([ini, t])
            zoom, ini = False, t
            continue
        if t in finales:
            zoom, ini = dur - t >= Z["frase_min"], t
            continue
        if t - ini >= Z["frase_min"] and dur - t >= Z["frase_min"]:
            if zoom:
                out.append([ini, t])
            zoom, ini = not zoom, t
    if zoom:
        out.append([ini, dur])
    return out


def en_zoom(zooms) -> str:
    return "+".join(f"(gte(t,{a:.3f})*lt(t,{b:.3f}))" for a, b in zooms) or "0"


def factor_camara(zooms, f1=W / CAM["w"] + 1e-5, lento=True) -> str:   # + 1e-5: con 5 decimales a veces no llega a 1080
    """Escala de la cámara: reposo = cabe a 1080 de ancho (o f1); mini-zoom = x factor, con zoom lento desde su
    inicio si lento (en el short normal el zoom lento va en todo el fotograma, ver zoom_lento)."""
    f2 = f1 * Z["factor"]
    expr = f"{f1:.5f}"
    for a, b in zooms:
        f = f"{f2:.5f}*(1+{Z['lento_por_segundo']}*(t-{a:.3f}))" if lento else f"{f2:.5f}"
        expr = f"if(gte(t,{a:.3f})*lt(t,{b:.3f}),{f},{expr})"
    return expr


def zoom_lento(zooms, cx: float, cy: float) -> str:
    """Zoom lento de todo el fotograma durante cada mini-zoom, hacia (cx, cy) (la cámara): la cámara crece y la
    pantalla con ella, nunca la cámara sola como ventana aislada. Con perspective (subpíxel, sin vibrar), como las
    imágenes; t = (in - 1) / FPS porque perspective no tiene t y su in empieza en 1 (con in / FPS iba un fotograma
    por delante de la cámara y cada salida del zoom salía en dos fotogramas)."""
    t = f"((in-1)/{FPS})"
    s = "+".join(f"gte({t},{a:.3f})*lt({t},{b:.3f})*{Z['lento_por_segundo']}*({t}-{a:.3f})"
                 for a, b in zooms) or "0"
    k = f"(1-1/(1+{s}))"   # fracción recortada: x0 = cx * k, x1 = x0 + W / escala
    x0, y0 = f"{cx}*{k}", f"{cy}*{k}"
    x1, y1 = f"(W-(W-{cx})*{k})", f"(H-(H-{cy})*{k})"
    return (f"format=gbrp,perspective=x0='{x0}':y0='{y0}':x1='{x1}':y1='{y0}':x2='{x0}':y2='{y1}':"
            f"x3='{x1}':y3='{y1}':interpolation=cubic:eval=frame")


def alinear_pantalla(tramos: list[dict], fronteras: list[float]) -> list[dict]:
    """Mueve cada cambio de recorte al inicio de frase más cercano a ≤ 3 s (salvo "exacto": true) y quita los que se
    pisan."""
    out = []
    for p in sorted(tramos, key=lambda p: p["desde"]):
        cerca = [f for f in fronteras if abs(f - p["desde"]) <= 3.0]
        if p["desde"] > 0 and not (p.get("exacto") or p.get("forzar")) and cerca:
            p = {**p, "desde": min(cerca, key=lambda f: abs(f - p["desde"]))}
        if out and p["desde"] <= out[-1]["desde"]:
            out[-1] = p
        else:
            out.append(p)
    return out


def limitar_pantalla(tramos: list[dict]) -> list[dict]:
    """Regla del canal: abajo nunca salen las pestañas del navegador (ni la barra de direcciones) ni la barra de
    tareas de Windows. Encoge el ancho si el recorte es más alto que la zona útil y mueve el centro (y los puntos de
    "seguir") para que el recorte quede entre pantalla_limites.arriba y pantalla_limites.abajo."""
    lim = CONFIG.get("pantalla_limites")
    if not lim:
        return tramos
    arriba, abajo = lim["arriba"], lim["abajo"]
    out = []
    for p in tramos:
        if p.get("sin_limites"):
            out.append(p)
            continue
        p = dict(p)
        ancho = min(p["ancho"], ANCHO_MAX, math.floor((abajo - arriba) * W / BOT))
        p["ancho"] = ancho
        media = ancho * BOT / W / 2
        fija = lambda y: min(max(y, arriba + media), abajo - media)
        if p.get("centro"):
            p["centro"] = [p["centro"][0], fija(p["centro"][1])]
        if p.get("seguir"):
            p["seguir"] = [[t, x, fija(y)] for t, x, y in p["seguir"]]
        out.append(p)
    return out


def pantalla_a_planos(tramos: list[dict], zooms, imagenes) -> list[dict]:
    """Regla del canal: el recorte de abajo solo cambia cuando cambia el plano (borde de mini-zoom o de imagen), nunca
    a mitad de un plano ni un fotograma antes o después del zoom (salía un fotograma suelto con el zoom ya cambiado y
    el recorte viejo). Cada "desde" va al borde de plano más cercano (≤ 3 s), también los "exacto" (que solo evitan
    alinear_pantalla); si dos tramos caen en el mismo plano, manda el último. "forzar": true (solo si el usuario pide
    enfocar algo en un momento concreto dentro de un plano, p. ej. con el reel en marcha) deja el "desde" donde está,
    a medio fotograma para que el cambio caiga entero en un fotograma."""
    bordes = sorted({v for z in zooms for v in z} | {t for im in imagenes for t in (im["a"], im["b"])})
    out = []
    for p in sorted(tramos, key=lambda p: p["desde"]):
        cerca = [b for b in bordes if abs(b - p["desde"]) <= 3.0]
        if p.get("forzar"):
            p = {**p, "desde": (math.ceil(p["desde"] * FPS - 1e-6) - 0.5) / FPS}
        elif p["desde"] > 0 and cerca:
            p = {**p, "desde": min(cerca, key=lambda b: abs(b - p["desde"]))}
        if out and p["desde"] <= out[-1]["desde"]:
            out[-1] = p
        else:
            out.append(p)
    return out


def seguir_expr(puntos: list, i: int) -> str:
    """Centro que se mueve en línea recta entre los puntos [t, x, y] de "seguir" (coordenada i: 1 = x, 2 = y)."""
    puntos = sorted(puntos)
    expr = f"{puntos[-1][i]:.3f}"
    for (t0, *a), (t1, *b) in reversed(list(zip(puntos, puntos[1:]))):
        v0, v1 = a[i - 1], b[i - 1]
        expr = f"if(lt(t,{t1:.3f}),{v0:.3f}+({v1 - v0:.3f})*(t-{t0:.3f})/{t1 - t0:.3f},{expr})"
    return f"if(lt(t,{puntos[0][0]:.3f}),{puntos[0][i]:.3f},{expr})"


def pantalla_expr(tramos: list[dict], clave) -> str:
    """Valor por tramos de pantalla (escala, centro x o centro y) en función de t; clave puede devolver una expresión."""
    tramos = sorted(tramos, key=lambda p: p["desde"])
    num = lambda v: v if isinstance(v, str) else f"{v:.5f}"
    expr = num(clave(tramos[0]))
    for p in tramos[1:]:
        expr = f"if(gte(t,{p['desde']:.3f}),{num(clave(p))},{expr})"
    return expr


def ajustar_a_imagenes(fronteras: list[float], imagenes: list[dict]) -> list[float]:
    """Un cambio de plano a pocos fotogramas de donde empieza o acaba una imagen se mueve justo a ese borde: si no,
    queda un fotograma suelto con la imagen ya quitada y el plano todavía sin cambiar (o al revés)."""
    bordes = [t for im in imagenes for t in (im["a"], im["b"])]
    out = []
    for f in fronteras:
        if any(im["a"] < f < im["b"] for im in imagenes):
            continue   # una imagen empieza y acaba con el mismo plano (regla del canal)
        cerca = [t for t in bordes if abs(t - f) <= CONFIG["ajuste_imagen"]]
        out.append(min(cerca, key=lambda t: abs(t - f)) if cerca else f)
    return sorted(set(out))


def zooms_con_imagenes(zooms: list, imagenes: list[dict]) -> list[list[float]]:
    """Ningún cambio de zoom dentro de una imagen: el borde se lleva al inicio o fin de la imagen más cercano (también
    en los "zooms" forzados). Con "plano": "normal" en la imagen, se quita el zoom durante toda ella."""
    out = [list(z) for z in zooms]
    for im in imagenes:
        a, b = im["a"], im["b"]
        nuevo = []
        for z0, z1 in out:
            if im.get("plano") == "normal":
                if z0 < a:
                    nuevo.append([z0, min(z1, a)])
                if z1 > b:
                    nuevo.append([max(z0, b), z1])
                continue
            if a < z0 < b:
                z0 = a if z0 - a < b - z0 else b
            if a < z1 < b:
                z1 = a if z1 - a < b - z1 else b
            nuevo.append([z0, z1])
        out = [z for z in nuevo if z[1] - z[0] > 1e-3]
    return out


def escribir_ass(subs: list[dict], dst: Path, titulos=()):
    def ts(s):
        return f"{int(s // 3600)}:{int(s % 3600 // 60):02d}:{s % 60:05.2f}"
    cab = f"""[Script Info]
ScriptType: v4.00+
PlayResX: {W}
PlayResY: {H}
ScaledBorderAndShadow: yes
WrapStyle: 2

[V4+ Styles]
Format: Name, Fontname, Fontsize, PrimaryColour, SecondaryColour, OutlineColour, BackColour, Bold, Italic, Underline, StrikeOut, ScaleX, ScaleY, Spacing, Angle, BorderStyle, Outline, Shadow, Alignment, MarginL, MarginR, MarginV, Encoding
Style: S,Sofia Sans Black,{SUB['tam']},{SUB['color']},{SUB['color']},&H00000000,&H00000000,0,-1,0,0,100,100,0,0,1,0,{SUB['sombra']},5,40,40,0,1

[Events]
Format: Layer, Start, End, Style, Name, MarginL, MarginR, MarginV, Effect, Text
"""
    pos = f"\\an5\\pos({W // 2},{SUB['y']})"
    d = SUB["difusa"]   # halo negro difuminado y semitransparente, sin desplazamiento, detrás del texto
    halo = f"{pos}\\1a&HFF&\\3c&H000000&\\3a{d['alfa']}\\bord{d['borde']}\\blur{d['blur']}\\shad0"
    # Entrada de cada subtítulo: zoom-in de 0 a 100 % en entrada_ms con curva ease (ease-in-out: acelera la primera
    # mitad y frena la segunda; \t solo admite una curva potencial, así que van dos); la salida es de golpe. El texto
    # entra desenfocado (entrada_blur) y se enfoca a la vez que el zoom, como un desenfoque de movimiento.
    e = SUB["entrada_ms"]
    m = e // 2
    zoom = f"\\fscx0\\fscy0\\t(0,{m},2,\\fscx50\\fscy50)\\t({m},{e},0.5,\\fscx100\\fscy100)"
    filas = []
    for s in subs:
        filas.append(f"Dialogue: 0,{ts(s['s'])},{ts(s['e'])},S,,0,0,0,,{{{halo}{zoom}}}{s['texto']}")
        filas.append(f"Dialogue: 1,{ts(s['s'])},{ts(s['e'])},S,,0,0,0,,"
                     f"{{{pos}\\blur{SUB['entrada_blur']}{zoom}\\t(0,{e},\\blur0)}}{s['texto']}")
    # Títulos: mismo estilo que los subtítulos pero más grandes, en el centro y blancos (o el "color" "#RRGGBB" que
    # se pida). Cada línea va en su propio Dialogue para controlar el interlineado (libass no lo permite). Entran con
    # zoom-in rápido con ease-in (de menos a más rápido, 0 -> 100 % en entrada_ms; un evento por fotograma, porque
    # \move es lineal) y luego crecen despacio hasta zoom_final, sin transición de salida; las líneas se separan con
    # el mismo zoom para no pisarse.
    T = CONFIG["titulo"]
    for t in titulos:
        if tiene_emoji(t["texto"]):
            continue   # con emojis va como imagen (titulo_emoji): libass no pinta emojis en color
        ty = t.get("y", T["y"])
        c = t.get("color", T["color"]).lstrip("#")
        color = f"\\1c&H{c[4:6]}{c[2:4]}{c[0:2]}&"
        n = max(1, round(T["entrada_ms"] / 1000 * FPS))
        medio = 0.5 / FPS   # cada evento cubre su fotograma de centro a centro (los tiempos ASS van en centésimas)
        zf = round(T["zoom_final"] * 100)
        partes = t["texto"].split("\\N")
        for i, linea in enumerate(partes):
            off = (i - (len(partes) - 1) / 2) * T["tam"] * T["interlineado"]
            # (inicio, fin, y inicial, y final, escala inicial, escala final): fotogramas de entrada y zoom lento
            tramos = []
            for k in range(n):
                z = ((k + 1) / (n + 1)) ** T["aceleracion"]
                tramos.append((t["a"] + max(0, k - 0.5) / FPS, t["a"] + k / FPS + medio, off * z, off * z,
                               z * 100, z * 100))
            tramos.append((t["a"] + n / FPS - medio, t["b"], off, off * T["zoom_final"], 100, zf))
            for a, b, y0, y1, z0, z1 in tramos:
                ms = round((b - a) * 1000)
                tag = (f"\\an5\\move({W // 2},{ty + y0:.0f},{W // 2},{ty + y1:.0f},0,{ms})\\fs{T['tam']}"
                       f"\\fscx{z0:.1f}\\fscy{z0:.1f}\\t(0,{ms},\\fscx{z1:.1f}\\fscy{z1:.1f})")
                filas.append(f"Dialogue: 2,{ts(a)},{ts(b)},S,,0,0,0,,{{{halo.replace(pos, tag)}}}{linea}")
                filas.append(f"Dialogue: 3,{ts(a)},{ts(b)},S,,0,0,0,,"
                             f"{{{tag}{color}\\shad{T['sombra']}\\blur0}}{linea}")
    dst.write_text(cab + "\n".join(filas) + "\n", encoding="utf-8")


def titulo_emoji(t: dict, carpeta: Path) -> tuple[str, int, int, int]:
    """Título con emojis como secuencia PNG con la misma animación que los de libass (motor/texto.py).
    Devuelve (patrón de los PNG, primer fotograma, x, y) para superponerlo."""
    T = CONFIG["titulo"]
    k0 = math.ceil(t["a"] * FPS - 1e-6)
    # Hasta el primer fotograma en o tras "hasta", sin incluirlo (como los tramos "completa"; 0,05 de tolerancia por
    # los cortes redondeados a 3 decimales: 2,667 por 2,6667 metía el primer fotograma con la cara)
    n = max(1, math.ceil(t["b"] * FPS - 0.05) - k0)
    d = SUB["difusa"]
    img = render_texto(t["texto"], T["tam"], t.get("color", T["color"]), T["interlineado"], T["sombra"],
                       d["borde"], d["blur"], 1 - int(d["alfa"].strip("&H"), 16) / 255)
    w, h = secuencia(img, carpeta, n, FPS, T["entrada_ms"], T["aceleracion"], T["zoom_final"])
    return rel(carpeta) + "/%03d.png", k0, W // 2 - w // 2, round(t.get("y", T["y"]) - h / 2)


def siguiente_salida() -> Path:
    n = 1
    while (RAIZ / "salida" / f"short-{n}.mp4").exists():
        n += 1
    return RAIZ / "salida" / f"short-{n}.mp4"


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("trabajo")
    ap.add_argument("--salida")
    args = ap.parse_args()

    trabajo = Path(args.trabajo).resolve()
    dec = json.loads((trabajo / "decisiones.json").read_text(encoding="utf-8"))
    subs = json.loads((trabajo / "subs.json").read_text(encoding="utf-8"))
    palabras = cargar_palabras(trabajo)
    lin = {l["id"]: l for l in lineas(palabras)}
    video = RAIZ / dec["video"]
    dur = duracion(video)

    def tiempo(t) -> float:
        if isinstance(t, (int, float)):
            return float(t)
        lid, _, k = t.partition(":")
        l = lin[lid]
        return palabras[min(l["i0"] + int(k or 0), l["i1"])]["s"]

    # Imágenes: desde su palabra hasta el fin de frase que deje al menos imagen_min_dur
    fins = sorted(l["e"] for l in lin.values())
    imagenes = []
    for im in dec.get("imagenes", []):
        a = tiempo(im["t"])
        if im.get("hasta") is not None:
            b = tiempo(im["hasta"]) - 0.1
        elif im.get("dur"):
            b = a + im["dur"]
        else:
            b = next((e for e in fins if e - a >= CONFIG["imagen_min_dur"]), dur)
        imagenes.append({"archivo": im.get("archivo"), "barra": im.get("barra"), "a": a, "b": min(b + 0.1, dur),
                         "modo": im.get("modo", CONFIG.get("imagen_modo", "abajo")), "plano": im.get("plano"),
                         "cam_shot": im.get("cam_shot", True), "recorte": im.get("recorte"),
                         "clip_desde": float(im.get("clip_desde", 0)),
                         "zoom": im.get("zoom_por_segundo", CONFIG["zoom_imagen_por_segundo"]),
                         "exacto": im.get("exacto", False)})
    # Regla del canal: todo cambio de plano a <= cortes["alinear"] s de un corte del bruto va justo en el corte,
    # también los bordes de imagen (la palabra de Whisper o un "hasta" a ojo caían 1-3 fotogramas antes o después
    # del corte: salto en la cara y, un fotograma después, el cambio de plano). "exacto": true = no se mueve
    cortes = cortes_camara(video)
    for im in imagenes:
        if im["exacto"]:
            continue
        for k in ("a", "b"):
            cerca = [t for t, _ in cortes if abs(t - im[k]) <= CONFIG["cortes"]["alinear"]]
            if cerca and im[k] < dur:
                im[k] = min(cerca, key=lambda t: abs(t - im[k]))
    imagenes.sort(key=lambda i: i["a"])
    for x, y in zip(imagenes, imagenes[1:]):
        x["b"] = min(x["b"], y["a"])
    # Bordes de imagen a medio fotograma (los mismos fotogramas que muestra el overlay): así el borde de zoom que se
    # lleva a la imagen cae en el mismo fotograma y el zoom nunca cambia un fotograma antes de que se quite la imagen
    for im in imagenes:
        im["a"], im["b"] = ((math.ceil(im[k] * FPS - 1e-6) - 0.5) / FPS for k in ("a", "b"))
        im["a"] = max(0.0, im["a"])   # una imagen en 0 quedaba en -0,017 s y adelay negativo rompía el audio
    # "barra": animación de barra rellenándose (motor/barra.py), generada como clip para la capa de abajo
    for k, im in enumerate(i for i in imagenes if i["barra"]):
        from barra import generar
        bar = im["barra"]
        anim = [tiempo(x) - im["a"] for x in bar["anim"]] if bar.get("anim") else None
        clip = trabajo / f"barra-{k}.mp4"
        generar(clip, im["b"] - im["a"] + 2 / FPS, W, BOT, FPS, bar.get("de", 33), bar.get("a", 66), anim,
                **{c: bar[c] for c in ("sufijo", "fondo", "color_numero", "desenfoque", "oscurecer") if c in bar})
        im["archivo"], im["modo"] = rel(clip), "abajo"

    fronteras = ajustar_a_imagenes(fronteras_frase(palabras, cortes, niveles_voz(video)), imagenes)
    # "reaccion": tramos en que solo escucha el reel; cada borde va a la frontera de frase más cercana (≤ 0,5 s)
    reaccion = []
    for a, b in dec.get("reaccion", []):
        r = [tiempo(a), tiempo(b)]
        r = [min(fronteras, key=lambda f: abs(f - v)) if fronteras and min(abs(f - v) for f in fronteras) <= 0.5
             else v for v in r]
        reaccion.append(r)
    # "reel_caja": regla del canal, mientras el vídeo al que reacciona está en marcha el plano es normal y no hay
    # cambios de plano; solo se cambia con el vídeo pausado. Cada tramo en marcha cuenta como "reaccion": el zoom se
    # cierra al arrancar el vídeo y, tras pausarlo, entra en el primer inicio de frase (no a mitad de frase); si ese
    # inicio cae ya en el siguiente tramo en marcha, la pausa no tiene cambio de plano (se juntan)
    if dec.get("reel_caja"):
        marcha = reel_en_marcha(video, dec["reel_caja"])
        print("reel en marcha:", " ".join(f"{a:.2f}-{b:.2f}" for a, b in marcha))
        juntos = []
        for a, b in marcha:
            if juntos and juntos[-1][1] >= a:
                juntos[-1][1] = max(juntos[-1][1], b)
            else:
                juntos.append([a, b])
            sig = next((f for f in fronteras if f >= juntos[-1][1] - 0.1), dur)   # 0,1: la frontera (pegada al corte) puede ir un pelo antes
            juntos[-1][1] = sig
        # Bordes al corte del bruto si hay uno a <= cortes["alinear"] s (p. ej. al darle al play)
        for r in juntos:
            cerca = [t - 0.002 for t, _ in cortes if abs(t - r[0]) <= CONFIG["cortes"]["alinear"]]
            r[0] = min(cerca, key=lambda t: abs(t - r[0])) if cerca else r[0]
        reaccion += [r for r in juntos if r[1] - r[0] > 1e-3]
    if "zooms" in dec:
        zooms = dec["zooms"]   # [] = sin mini-zoom
    elif dec.get("zooms_desde") is not None:
        # Desde ahí (p. ej. al volver a hablar tras un reel), y ese primer plano también normal
        fr = [f for f in fronteras if f >= tiempo(dec["zooms_desde"]) - 0.5]
        zooms = tramos_zoom(fr[1:], dur, fr[0], reaccion) if fr else []
    else:
        zooms = tramos_zoom(fronteras, dur, 0.0, reaccion)
    zooms = alinear_a_cortes(zooms_con_imagenes(zooms, imagenes), cortes, imagenes, palabras)
    # "zoom_retraso": {"L4": 4} mueve N fotogramas (negativo = antes) el cambio de zoom más cercano a ese tiempo
    for t, n in dec.get("zoom_retraso", {}).items():
        t = tiempo(t)
        bordes = [(abs(v - t), i, j) for i, z in enumerate(zooms) for j, v in enumerate(z)]
        if bordes and min(bordes)[0] <= 0.5:
            _, i, j = min(bordes)
            zooms[i][j] += n / FPS
    # Bordes de zoom a medio fotograma: con un borde entre dos fotogramas, los filtros que usan t y los que usan
    # in/FPS lo redondeaban distinto y el cambio de plano salía en dos fotogramas (medio zoom y luego el resto)
    # (redondeo hacia arriba en el medio: un borde que ya está a medio fotograma, como los de imagen, no se mueve)
    # Siempre hacia arriba, al primer fotograma de salida en o tras el borde: un corte del bruto de 60 fps en
    # fotograma impar (15,083 s) cae entre dos de 30 fps y, al más cercano, el zoom entraba 1 fotograma antes del corte
    zooms = [[(math.ceil(v * FPS - 1e-6) - 0.5) / FPS for v in z] for z in zooms]
    pant = dec.get("pantalla") or [{"desde": 0, **CONFIG["pantalla_por_defecto"]}]
    pant = alinear_pantalla(pant, fronteras)
    pant = pantalla_a_planos(pant, zooms, imagenes)
    pant = limitar_pantalla(pant)
    esc = pantalla_expr(pant, lambda p: W / min(p["ancho"], ANCHO_MAX))
    cx = pantalla_expr(pant, lambda p: seguir_expr(p["seguir"], 1) if p.get("seguir") else p["centro"][0])
    cy = pantalla_expr(pant, lambda p: seguir_expr(p["seguir"], 2) if p.get("seguir") else p["centro"][1])
    fcam = factor_camara(zooms, lento=False)
    zz = en_zoom(zooms)
    # "centro_zoom": centro durante el mini-zoom (la capa de abajo baja (CAM_HZ - CAM_H) / 2 y la cámara tapa otro
    # tanto de arriba); puede subir por encima del bruto: ese relleno negro queda escondido bajo la cámara
    # "seguir_zoom": [[t, x, y], ...] = centro_zoom que se mueve en línea recta (compensa el zoom lento de todo el
    # fotograma, que empuja hacia abajo lo de abajo: p. ej. para que lo de la parte baja del reel no se salga)
    cxz = pantalla_expr(pant, lambda p: seguir_expr(p["seguir_zoom"], 1) if p.get("seguir_zoom")
                        else p.get("centro_zoom", [None])[0] or 0)
    cyz = pantalla_expr(pant, lambda p: seguir_expr(p["seguir_zoom"], 2) if p.get("seguir_zoom")
                        else p.get("centro_zoom", [0, 0])[1])
    hay_cz = pantalla_expr(pant, lambda p: 1 if p.get("centro_zoom") or p.get("seguir_zoom") else 0)
    cz = f"(({zz})*{hay_cz})"
    cx = f"if({cz},{cxz},{cx})"
    cy = f"if({cz},{cyz},{cy})"
    tapa = (CAM_HZ - CAM_H) // 2
    escalas = [W / min(p["ancho"], ANCHO_MAX) for p in pant]
    pw = max(math.trunc(1920 * e / 2) * 2 for e in escalas)
    ph = max(math.trunc(1080 * e / 2) * 2 for e in escalas) + tapa
    # Esquina del recorte de abajo (2 px de margen para el desplazamiento subpíxel) y su parte fraccionaria, con t
    # pasado a fotogramas para perspective, que no tiene t (su in empieza en 1, como en zoom_lento)
    px = f"max(0,min(trunc(1920*{esc}/2)*2-{W}-2,{cx}*{esc}-{W // 2}))"
    py = f"max({tapa}*(1-{cz}),min(trunc(1080*{esc}/2)*2+{tapa}-{BOT}-2,{cy}*{esc}-{BOT // 2}+{tapa}))"
    en_in = lambda e: re.sub(r"\bt\b", f"((in-1)/{FPS})", e)
    fx, fy = f"({en_in(px)}-floor({en_in(px)}))", f"({en_in(py)}-floor({en_in(py)}))"

    # Al primer fotograma de salida en o tras el corte (como los bordes de zoom): con "medio fotograma antes" un corte
    # de 60 fps en fotograma impar (30,75) metía el fotograma anterior al corte y salía la cámara estirada antes del
    # meme. La tolerancia (0,05 fotogramas) es para los cortes redondeados a 3 decimales (2,667 por 2,6667): sin ella
    # se perdía el primer fotograma del meme
    borde = lambda v: (math.ceil(v * FPS - 0.05) - 0.5) / FPS
    completa = [{**c, "a": max(0.0, borde(tiempo(c["desde"]))), "b": borde(tiempo(c["hasta"]))}
                for c in dec.get("completa", [])]
    ass = trabajo / "subs.ass"
    titulos = [{**t, "a": tiempo(t["desde"]), "b": tiempo(t["hasta"])} for t in dec.get("titulos", [])]
    escribir_ass(subs, ass, titulos)

    cara = dec.get("cara_encima")
    entradas = ["-i", rel(video)]
    fc = [f"color=c=black:s={W}x{H}:r={FPS}:d={dur:.3f}[lienzo]",
          f"[0:v]fps={FPS},split={2 + len(completa) + bool(cara)}[vc][{'vs0' if cara else 'vs'}]"
          f"{''.join(f'[vf{k}]' for k in range(len(completa)))}{'[vcara]' if cara else ''}",
          # Cámara: recorte del bruto con relleno transparente debajo, escala por fotograma, centrada arriba
          f"[vc]crop={CAM['w']}:{CAM['h']}:{CAM['x']}:{CAM['y']},format=yuva420p,"
          f"pad={CAM['w']}:{PAD}:0:0:color=black@0,"
          f"scale=w='trunc({CAM['w']}*{fcam}/2)*2':h='trunc({PAD}*{fcam}/2)*2':eval=frame,"
          # Centrado con el tamaño real de cada fotograma: iw/ih de crop se fijan con el primero (plano normal) y
          # el mini-zoom salía recortado desde la izquierda
          f"crop={W}:{CAM_HZ}:x='(trunc({CAM['w']}*{fcam}/2)*2-{W})/2':"
          f"y='max(0,(trunc({PAD}*{fcam}/2)*2*{CAM['h']}/{PAD}-{CAM_HZ})/2)'[cam]",
          # Pantalla: recorte por tramo escalado a la capa de abajo
          f"[vs]scale=w='trunc(1920*{esc}/2)*2':h='trunc(1080*{esc}/2)*2':eval=frame,"
          # A tamaño fijo (el mayor de todos los tramos): crop limita x/y con el tamaño del primer fotograma y, si un
          # tramo posterior tenía más zoom que el primero, su recorte se quedaba subido (no llegaba a lo de abajo)
          f"pad=w={pw}:h={ph}:x=0:y={tapa}:color=black:eval=frame,"
          # Límites con el tamaño escalado de cada tramo: iw/ih de crop se quedan con los del primer fotograma.
          # Recorte subpíxel: crop en RGB al píxel entero (en yuv420p solo se mueve de 2 en 2 y un pan lento, como
          # "seguir_zoom", vibraba: 2 px un fotograma, 0 el siguiente) y el resto con perspective (cubic)
          f"format=gbrp,crop={W + 2}:{BOT + 2}:x='floor({px})':y='floor({py})',"
          f"perspective=x0='{fx}':y0='{fy}':x1='{W + 2}+{fx}':y1='{fy}':x2='{fx}':y2='{BOT + 2}+{fy}':"
          f"x3='{W + 2}+{fx}':y3='{BOT + 2}+{fy}':interpolation=cubic:eval=frame,crop={W}:{BOT}:0:0[p0]"]
    if cara:
        # La cámara del usuario encima de la del otro reactor, en el bruto antes de recortar la pantalla
        x, y, w, h = cara
        fc.append(f"[vcara]crop={CAM['w']}:{CAM['h']}:{CAM['x']}:{CAM['y']},"
                  f"scale={w}:{h}:force_original_aspect_ratio=increase,crop={w}:{h},setsar=1[cara]")
        fc.append(f"[vs0][cara]overlay={x}:{y}[vs]")
    reel = dec.get("reel")
    if reel:
        # Solo el reel a pantalla completa (con cara_encima ya puesta), sin la cámara de arriba; el mini-zoom
        # acerca hacia su "centro_zoom" (por defecto el centro de cara_encima), que se queda quieto en pantalla
        rx, ry, rw, rh = reel
        x, y, w, h = cara or reel
        zx, zy = dec.get("centro_zoom") or [x + w / 2, y + h / 2]
        fx, fy = (zx - rx) / rw, (zy - ry) / rh
        fr = factor_camara(zooms, max(W / rw, H / rh) + 1e-4)   # sin el pelo, trunc deja 1918 de alto
        sw, sh = f"trunc({rw}*{fr}/2)*2", f"trunc({rh}*{fr}/2)*2"
        if imagenes or completa or any(tiene_emoji(t["texto"]) for t in titulos):
            sys.exit("reel: sin imágenes, tramos a pantalla completa ni títulos con emojis")
        fc_reel = [f"[0:v]fps={FPS},split=2[vs0][vcara]", *fc[-2:],
              f"[vs]crop={rw}:{rh}:{rx}:{ry},scale=w='{sw}':h='{sh}':eval=frame,"
              f"crop={W}:{H}:x='({sw}-{W})*{fx:.4f}':y='({sh}-{H})*{fy:.4f}',setsar=1,"
              f"subtitles={rel(ass)}:fontsdir=fuentes,format=yuv420p[vout]"]
    ult = "p0"
    encima = []   # capas a pantalla completa por encima de la cámara: (etiqueta, a, b)
    for k, im in enumerate(imagenes, start=1):
        largo = f"{im['b'] - im['a'] + 1 / FPS:.3f}"
        if Path(im["archivo"]).suffix.lower() in VIDEOS:
            # Clip de vídeo (sin su audio): desde "clip_desde" s del clip, a FPS
            entradas += ["-ss", f"{im['clip_desde']:.3f}", "-t", largo, "-i", im["archivo"]]
            ajuste = f"fps={FPS},"
        else:
            entradas += ["-loop", "1", "-framerate", str(FPS), "-t", largo, "-i", im["archivo"]]
            ajuste = ""
        r = im["recorte"]
        ajuste += f"crop={r[2]}:{r[3]}:{r[0]}:{r[1]}," if r else ""
        ajuste += f"scale={W}:{H}" if im["modo"] == "estirar" else             f"scale={W}:{BOT}:force_original_aspect_ratio=increase,crop={W}:{BOT}"
        # Aparece y desaparece de golpe; mientras está, zoom lento constante (como los títulos) desde el centro.
        # Con perspective (remuestreo subpíxel): con scale+crop el tamaño y el recorte van a píxeles enteros
        # y la imagen vibra. m = margen recortado a cada lado, en fracción del tamaño.
        m = f"((1-1/(1+{im['zoom']}*in/{FPS}))/2)"
        ajuste += (f",format=gbrp,perspective=x0='W*{m}':y0='H*{m}':x1='W*(1-{m})':y1='H*{m}':"
                   f"x2='W*{m}':y2='H*(1-{m})':x3='W*(1-{m})':y3='H*(1-{m})':interpolation=cubic:eval=frame")
        fc.append(f"[{k}:v]{ajuste},setsar=1,format=yuv420p,setpts=PTS-STARTPTS+{im['a']:.3f}/TB[i{k}]")
        if im["modo"] == "estirar":
            encima.append((f"i{k}", im["a"], im["b"]))
            continue
        fc.append(f"[{ult}][i{k}]overlay=eof_action=pass:enable='gte(t,{im['a']:.3f})*lt(t,{im['b']:.3f})'[p{k}]")
        ult = f"p{k}"
    for k, c in enumerate(completa):
        if c.get("modo", "estirar") == "estirar":
            ajuste = f"scale={W}:{H}"
        elif c["modo"] == "caja":
            # Cover de la caja: llena 1080x1920 sin deformar ni bandas, recortando lo que sobra
            x, y, w, h = c["caja"]
            e = max(W / w, H / h)
            cx, cy = c.get("centro") or [x + w / 2, y + h / 2]
            ox = max(0, min(w * e - W, (cx - x) * e - W / 2))
            oy = max(0, min(h * e - H, (cy - y) * e - H / 2))
            ajuste = (f"crop={w}:{h}:{x}:{y},scale={math.ceil(w * e / 2) * 2}:{math.ceil(h * e / 2) * 2},"
                      f"crop={W}:{H}:{ox:.0f}:{oy:.0f}")
        else:
            cw = round(1080 * W / H / 2) * 2
            x = max(0, min(1920 - cw, c["centro"][0] - cw // 2))
            ajuste = f"crop={cw}:1080:{x}:0,scale={W}:{H}"
        # Un fotograma de más: overlay descarta el último fotograma de la capa al llegar a su fin (el "enable" corta)
        fc.append(f"[vf{k}]trim={c['a']:.3f}:{c['b'] + 1 / FPS:.3f},{ajuste},setsar=1,format=yuv420p[c{k}]")
        encima.append((f"c{k}", c["a"], c["b"]))
    # La capa de abajo baja con la cámara en mini-zoom y se centra en el hueco que queda
    # 2 px más arriba, bajo la cámara: su última fila sale semitransparente al escalar (mezcla con el relleno) y
    # dejaba ver el lienzo negro como una raya entre cámara y pantalla
    fc.append(f"[lienzo][{ult}]overlay=x=0:y='{CAM_H - 2}+({CAM_HZ}-{CAM_H})/2*({zz})':eval=frame[l1]")
    fc.append("[l1][cam]overlay=0:0[e0]")
    for j, (et, a, b) in enumerate(encima, start=1):
        fc.append(f"[e{j - 1}][{et}]overlay=0:0:eof_action=pass:enable='gte(t,{a:.3f})*lt(t,{b:.3f})'[e{j}]")
    # Títulos con emojis: secuencia PNG encima de todo (tras el zoom lento, como los de libass), bajo los subtítulos
    fc.append(f"[e{len(encima)}]{zoom_lento(zooms, W / 2, CAM_HZ / 2)},format=yuv420p[t0]")
    ult = "t0"
    for k, t in enumerate(t for t in titulos if tiene_emoji(t["texto"])):
        patron, k0, x, y = titulo_emoji(t, trabajo / f"titulo-{k}")
        n_in = entradas.count("-i")
        entradas += ["-framerate", str(FPS), "-i", patron]
        fc.append(f"[{n_in}:v]format=rgba,setpts=PTS-STARTPTS+{k0}/{FPS}/TB[te{k}]")
        fc.append(f"[{ult}][te{k}]overlay={x}:{y}:eof_action=pass:format=auto[tt{k}]")
        ult = f"tt{k}"
    fc.append(f"[{ult}]subtitles={rel(ass)}:fontsdir=fuentes,format=yuv420p[vout]")

    if reel:
        fc = fc_reel
    amix = ["[0:a]"]
    base = entradas.count("-i")
    # Cam shot al entrar cada imagen y swoosh al zoom-in de cada título
    sonidos = [(im["a"], "recursos/cam shot.wav") for im in imagenes if im["cam_shot"]] + \
              ([(0.0, "recursos/cam shot.wav")] if dec.get("cam_shot_inicio") else []) + \
              [(t["a"], "recursos/swoosh.wav") for t in titulos]
    for j, (a, wav) in enumerate(sonidos):
        entradas += ["-i", wav]
        fc.append(f"[{base + j}:a]aresample=48000,aformat=channel_layouts=stereo,adelay={round(a * 1000)}:all=1[s{j}]")
        amix.append(f"[s{j}]")
    fc.append(f"{''.join(amix)}amix=inputs={len(amix)}:normalize=0:duration=first,alimiter=limit=0.97[aout]"
              if len(amix) > 1 else "[0:a]anull[aout]")

    script = trabajo / "filtro.txt"
    script.write_text(";\n".join(fc), encoding="utf-8")
    salida = Path(args.salida).resolve() if args.salida else siguiente_salida()
    salida.parent.mkdir(parents=True, exist_ok=True)
    ff([*entradas, "-/filter_complex", rel(script), "-map", "[vout]", "-map", "[aout]", "-t", f"{dur:.3f}",
        "-r", str(FPS), *CONFIG["encoder"], "-pix_fmt", "yuv420p", "-c:a", "aac", "-b:a", "320k", "-ar", "48000",
        "-movflags", "+faststart", rel(salida)])
    print(f"{len(zooms)} mini-zooms, {len(pant)} tramos de pantalla, {len(imagenes)} imágenes, "
          f"{len(completa)} tramos a pantalla completa -> {salida}")
    # Planos (bordes de mini-zoom e imagen): el recorte de abajo solo cambia en estos tiempos
    planos = sorted({0.0} | {v for z in zooms for v in z} | {t for im in imagenes for t in (im["a"], im["b"])})
    print("planos:", " ".join(f"{v:.3f}" for v in planos))


if __name__ == "__main__":
    main()
