#!/usr/bin/env python3
"""
Manhwa Recap Automático — protótipo
====================================
Entrada: pasta com imagens de um capítulo (jpg/png) + arquivo de roteiro
         em JSON (lista de {texto, imagem?}) OU roteiro em .txt com
         trechos separados por uma linha "---".
Saída:   vídeo MP4 1920x1080 pronto para o YouTube + narração MP3
         + legenda .srt + título/descrição .txt

Pipeline 100% automático (depois de ter as imagens do capítulo):
  1. corta tiras verticais longas (webtoon) em quadros, detectando
     faixas brancas entre os quadros (camada 1) e faixas de cor
     uniforme entre os quadros (camada 2, para manhwa colorido onde
     a calha não é branca), em ordem de leitura;
  2. gera o roteiro/narração a partir dos trechos (ou usa o roteiro
     passado em --script);
  3. narra cada trecho com TTS e mede a duração real de cada áudio
     (ou reutiliza os áudios já gerados com --reuse-audio, sem
     gastar cota de TTS de novo);
  4. monta cada quadro em 1920x1080 com efeito Ken Burns (zoom/pan);
  5. concatena, cola o áudio e queima a legenda (.srt) — legenda
     pequena e discreta (fonte 14, sem destaque), para não roubar
     a atenção do vídeo;
  6. gera thumbnail.jpg 1280x720 de verdade (painel mais impactante
     + título em texto grande) e roda um QA gate (qa.txt) antes de
     dizer PRONTO.

Uso:
  python3 recap.py --images ./capitulo1 --script roteiro.json \
      --out ./saida --titulo "Solo Leveling Cap. 1 - Recap"
  python3 recap.py --images ./capitulo1 --script roteiro.txt --out ./saida
  python3 recap.py --images ./capitulo1 --script roteiro.txt --out ./saida \
      --reuse-audio   # re-renderiza sem gastar TTS de novo

O roteiro .txt é dividido por linhas "---". Cada trecho vira um
quadro, na ordem. Se houver mais quadros que trechos, os quadros
extras são distribuídos; se houver mais trechos, quadros são
reaproveitados em ordem.

AVISO DE DIREITO AUTORAL: usar imagens originais de um manhwa em
vídeo de recap no YouTube pode gerar strike / bloqueio, mesmo com
narração por cima. O recomendado é: recortar, dar zoom, comentar e
resumir (uso transformativo), não exibir a página inteira parada,
e preferir obras / prévias oficiais quando possível. Este protótipo
não posta nada no YouTube e não garante monetização.
"""
import argparse, json, math, os, re, shutil, subprocess, sys
from pathlib import Path

TTS = "/opt/hatch/bin/tts"
# NUNCA usar Gojo=default (voz carioca, rejeitada por Felipe em 2026-12-08).
# Voz aprovada: Helio / avocado_v2:MAI_03
SPEAKER = "Gojo=avocado_v2:MAI_03"

def run(cmd, **kw):
    r = subprocess.run(cmd, capture_output=True, text=True, **kw)
    if r.returncode != 0:
        print("ERRO:", " ".join(map(str, cmd)), "\n", r.stdout, r.stderr, file=sys.stderr)
        raise SystemExit(1)
    return r

def ffprobe_duration(p):
    r = subprocess.run(["ffprobe", "-v", "quiet", "-show_entries", "format=duration",
                        "-of", "csv=p=0", str(p)], capture_output=True, text=True)
    return float(r.stdout.strip())

# ---------- 1. corte de quadros ----------
def row_stats(img, y):
    """Amostra uma linha e devolve (fracao quase branca, desvio-padrao
    maximo por canal, cor media). Uma so passada serve as 2 camadas."""
    import math as _m
    px = img.load()
    w = img.width
    step = max(1, w // 200)
    n = 0
    sr = sg = sb = sr2 = sg2 = sb2 = 0
    white = 0
    for x in range(0, w, step):
        r, g, b = px[x, y][:3]
        n += 1
        sr += r; sg += g; sb += b
        sr2 += r * r; sg2 += g * g; sb2 += b * b
        if r > 235 and g > 235 and b > 235:
            white += 1
    if not n:
        return 0.0, 0.0, (0, 0, 0)
    mr, mg, mb = sr / n, sg / n, sb / n
    sd = max(_m.sqrt(max(sr2 / n - mr * mr, 0)),
             _m.sqrt(max(sg2 / n - mg * mg, 0)),
             _m.sqrt(max(sb2 / n - mb * mb, 0)))
    return white / n, sd, (mr, mg, mb)

def is_white_row(img, y, thresh=0.92):
    """Uma linha e 'branca' se >=92% dos pixels forem quase brancos."""
    frac, _, _ = row_stats(img, y)
    return frac >= thresh

def _runs(flags, min_len):
    """Faixas continuas True com pelo menos min_len px -> [(inicio, fim)]."""
    gaps, start = [], None
    for y, f in enumerate(flags):
        if f:
            if start is None:
                start = y
        else:
            if start is not None and y - start >= min_len:
                gaps.append((start, y))
            start = None
    if start is not None and len(flags) - start >= min_len:
        gaps.append((start, len(flags)))
    return gaps

def slice_strip(path, outdir, min_h=120):
    """Corta uma tira vertical longa em quadros.
    Camada 1: faixas brancas continuas >= 8 px (comportamento original).
    Camada 2: faixas de cor uniforme continuas >= 20 px (manhwa
    colorido, onde a calha nao e branca). Para nao cortar o meio de
    um quadro de cor solida (ex.: ceu), a camada 2 so vale quando o
    conteudo acima e abaixo da faixa muda de cor de forma clara.
    """
    from PIL import Image
    img = Image.open(path).convert("RGB")
    w, h = img.size
    if h < 2 * w:  # nao e tira longa: e um quadro so
        out = outdir / path.name
        img.save(out)
        return [out]
    white_flags, uniform_flags, means = [], [], []
    for y in range(h):
        frac, sd, mean = row_stats(img, y)
        white_flags.append(frac >= 0.92)
        uniform_flags.append(sd < 10)
        means.append(mean)
    gaps = _runs(white_flags, 8)
    # camada 2: faixa uniforme longa E com mudanca de conteudo dos lados
    for a, b in _runs(uniform_flags, 20):
        if any(a >= ga and b <= gb for ga, gb in gaps):
            continue  # ja coberta pela camada branca
        above = means[max(0, a - 12):a]
        below = means[b:b + 12]
        if not above or not below:
            continue
        ma = tuple(sum(c[i] for c in above) / len(above) for i in range(3))
        mb = tuple(sum(c[i] for c in below) / len(below) for i in range(3))
        dist = max(abs(ma[i] - mb[i]) for i in range(3))
        if dist > 30:
            gaps.append((a, b))
    gaps.sort()
    cuts = [0] + [(a + b) // 2 for a, b in gaps] + [h]
    panels = []
    for i in range(len(cuts) - 1):
        y0, y1 = cuts[i], cuts[i+1]
        if y1 - y0 < min_h:
            continue
        panel = img.crop((0, y0, w, y1))
        out = outdir / f"{path.stem}_q{i+1:02d}.jpg"
        panel.save(out, quality=90)
        panels.append(out)
    return panels or [path]

def collect_panels(images_dir, workdir):
    from PIL import Image
    import zipfile
    # Aceita pasta com imagens OU um arquivo .zip com o capítulo dentro.
    p = Path(images_dir)
    if p.is_file() and p.suffix.lower() == ".zip":
        zdir = workdir / "_zip"
        zdir.mkdir(parents=True, exist_ok=True)
        with zipfile.ZipFile(p) as z:
            z.extractall(zdir)
        images_dir = zdir
    panels = []
    files = sorted(Path(images_dir).glob("**/*"))
    files = [f for f in files if f.is_file() and f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")]
    if not files:
        raise SystemExit(f"Nenhuma imagem em {images_dir}")
    for f in files:
        panels.extend(slice_strip(f, workdir))
    return panels

# ---------- 2. roteiro ----------
def load_script(script_path):
    p = Path(script_path)
    if p.suffix == ".json":
        data = json.loads(p.read_text(encoding="utf-8"))
        return [s["texto"] for s in data] if isinstance(data, list) else data["trechos"]
    text = p.read_text(encoding="utf-8")
    parts = [t.strip() for t in re.split(r"^---+\s*$", text, flags=re.M) if t.strip()]
    # remove rótulo "Gojo:" se houver
    return [re.sub(r"^(Gojo|Narrador):\s*", "", t) for t in parts]

# ---------- 3. narração ----------
def narrate(text, out_mp3, speaker=SPEAKER):
    tmp = out_mp3.with_suffix(".txt")
    tmp.write_text(f"Gojo: {text}\n", encoding="utf-8")
    run([TTS, "synthesize-script", "--script", str(tmp), "--speaker", speaker,
         "--output", str(out_mp3), "--language", "pt"])
    return ffprobe_duration(out_mp3)

# ---------- 4. vídeo ----------
def panel_clip(panel, duration, out_mp4, zoom_in=True):
    # Correções de Felipe em 2026-12-08:
    # - sem zoom forte: imagem inteira, focada na cena/personagens;
    # - fundo NUNCA preto: é a própria imagem expandida e desfocada,
    #   preenchendo o 1920x1080 atrás do quadro;
    # - efeito de câmera continua: pan lento (10% de margem), alternando
    #   a direção a cada trecho, sem cortar os personagens.
    fps = 25
    n = max(25, int(duration * fps))
    # pan lento: 192 px na horizontal, 108 na vertical, ao longo do trecho
    if zoom_in:
        x, y = f"192*n/{n}", f"108*n/{n}"
    else:
        x, y = f"192-192*n/{n}", f"108-108*n/{n}"
    fc = (
        "[0:v]scale=1920:1080:force_original_aspect_ratio=increase,"
        "crop=1920:1080,boxblur=20:5[bg];"
        "[1:v]scale=2112:1188:force_original_aspect_ratio=decrease,"
        f"pad=2112:1188:(ow-iw)/2:(oh-ih)/2:black,crop=1920:1080:x='{x}':y='{y}'[fg];"
        "[bg][fg]overlay=0:0,"
        "fade=t=in:st=0:d=0.4,"
        f"fade=t=out:st={max(duration-0.4, 0.1)}:d=0.4,format=yuv420p"
    )
    run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(panel),
         "-loop", "1", "-i", str(panel),
         "-filter_complex", fc, "-t", str(duration), "-c:v", "libx264",
         "-pix_fmt", "yuv420p", str(out_mp4)])

# ---------- 5. thumbnail + QA ----------
def _font(size):
    from PIL import ImageFont
    for p in ("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf",
              "/usr/share/fonts/truetype/liberation/LiberationSans-Bold.ttf",
              "/usr/share/fonts/truetype/noto/NotoSans-Bold.ttf"):
        if os.path.exists(p):
            return ImageFont.truetype(p, size)
    return ImageFont.load_default()

def _wrap(draw, text, font, max_w):
    words, lines, cur = text.split(), [], ""
    for w in words:
        t = (cur + " " + w).strip()
        if draw.textlength(t, font=font) <= max_w:
            cur = t
        else:
            if cur:
                lines.append(cur)
            cur = w
    if cur:
        lines.append(cur)
    return lines[:3]

def pick_hero_panel(panels):
    """Painel mais impactante: maior area x contraste. Empate -> o do meio."""
    from PIL import Image, ImageStat
    best, best_score = None, -1.0
    scored = []
    for p in panels:
        im = Image.open(p).convert("L")
        w, h = im.size
        score = (w * h) * (ImageStat.Stat(im).stddev[0] + 1.0)
        scored.append((score, p))
        if score > best_score * 1.05:  # margem: empate fica com o do meio
            best, best_score = p, score
    if not scored:
        return None
    top = max(s for s, _ in scored)
    near = [p for s, p in scored if s >= top * 0.95]
    return near[len(near) // 2] if len(near) > 1 else best

def make_thumbnail(panels, titulo, out_path):
    """1280x720: fundo = proprio painel expandido e desfocado, painel
    em destaque no centro, titulo em texto grande legivel. Nada externo."""
    from PIL import Image, ImageFilter, ImageDraw, ImageEnhance
    hero = pick_hero_panel(panels)
    if hero is None:
        return None
    im = Image.open(hero).convert("RGB")
    W, H = 1280, 720
    # fundo cobre tudo: escala para cobrir e desfoca
    scale = max(W / im.width, H / im.height)
    bg = im.resize((int(im.width * scale) + 1, int(im.height * scale) + 1),
                   Image.LANCZOS)
    x = (bg.width - W) // 2; y = (bg.height - H) // 2
    bg = bg.crop((x, y, x + W, y + H)).filter(ImageFilter.GaussianBlur(25))
    bg = ImageEnhance.Brightness(bg).enhance(0.55)
    thumb = bg
    # painel em destaque: cabe em 1180x470 na parte de cima
    fg = im.copy()
    fg.thumbnail((1180, 470), Image.LANCZOS)
    fx = (W - fg.width) // 2
    thumb.paste(fg, (fx, 30))
    # faixa escura embaixo + titulo
    draw = ImageDraw.Draw(thumb)
    draw.rectangle([0, 500, W, H], fill=(0, 0, 0, 180))
    title = titulo.split("|")[0].strip()
    title = re.sub(r"\s*-\s*recap\s*$", "", title, flags=re.I)
    size = 74
    while size > 30:
        font = _font(size)
        lines = _wrap(draw, title, font, W - 80)
        if (len(lines) <= 3 and len(lines) * int(size * 1.15) <= H - 520
                and all(draw.textlength(l, font=font) <= W - 80
                         for l in lines)):
            break
        size -= 6
    font = _font(size)
    lines = _wrap(draw, title, font, W - 80)
    total_h = len(lines) * int(size * 1.15)
    ty = 508 + max(0, (H - 508 - total_h) // 2)
    for line in lines:
        lw = draw.textlength(line, font=font)
        draw.text(((W - lw) / 2, ty), line, font=font, fill="white",
                  stroke_width=3, stroke_fill="black")
        ty += int(size * 1.15)
    thumb.save(out_path, quality=90)
    return out_path

def ffprobe_json(p):
    r = subprocess.run(["ffprobe", "-v", "quiet", "-print_format", "json",
                        "-show_format", "-show_streams", str(p)],
                       capture_output=True, text=True)
    try:
        return json.loads(r.stdout)
    except Exception:
        return {}

def qa_gate(out, video, narr_total):
    """Verifica o resultado e salva qa.txt. Devolve (tudo_ok, linhas)."""
    from PIL import Image
    lines, ok_all = [], True
    def check(name, ok, detail=""):
        nonlocal ok_all
        ok_all = ok_all and ok
        lines.append(f"[{'PASS' if ok else 'FAIL'}] {name}"
                     + (f" — {detail}" if detail else ""))
    info = ffprobe_json(video) if video.exists() else {}
    vstreams = [s for s in info.get("streams", []) if s.get("codec_type") == "video"]
    astreams = [s for s in info.get("streams", []) if s.get("codec_type") == "audio"]
    vdur = float(info.get("format", {}).get("duration", 0) or 0)
    if vstreams:
        w, h = vstreams[0].get("width"), vstreams[0].get("height")
        check("video existe e tem 1920x1080", (w, h) == (1920, 1080), f"{w}x{h}")
    else:
        check("video existe e tem 1920x1080", False, "sem stream de video")
    check("duracao do video bate com a narracao (+/-1s)",
          abs(vdur - narr_total) <= 1.0, f"video {vdur:.1f}s x narracao {narr_total:.1f}s")
    check("audio presente no video", bool(astreams),
          f"{len(astreams)} stream(s) de audio" if astreams else "nenhum")
    srt = out / "legenda.srt"
    check("legenda .srt existe e nao esta vazia",
          srt.exists() and srt.stat().st_size > 0,
          f"{srt.stat().st_size} bytes" if srt.exists() else "arquivo ausente")
    th = out / "thumbnail.jpg"
    th_ok, th_detail = False, "arquivo ausente"
    if th.exists():
        try:
            with Image.open(th) as im:
                th_ok = im.size == (1280, 720)
                th_detail = f"{im.size[0]}x{im.size[1]}"
        except Exception as e:
            th_detail = f"nao abre: {e}"
    check("thumbnail 1280x720 existe e abre", th_ok, th_detail)
    # frames pretos: blackdetect com duracao minima 0.5s (fades sao 0.4s)
    black = None
    if video.exists():
        r = subprocess.run(["ffmpeg", "-v", "info", "-i", str(video),
                            "-vf", "blackdetect=d=0.5:pic_th=0.98",
                            "-an", "-f", "null", "-"],
                           capture_output=True, text=True)
        n_black = r.stderr.count("black_start")
        black = n_black
    check("sem trechos pretos (>=0.5s)", black == 0,
          f"{black} trecho(s) preto(s)" if black is not None else "video ausente")
    (out / "qa.txt").write_text("\n".join(lines) + "\n", encoding="utf-8")
    return ok_all, lines

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--images", required=True, help="pasta com as imagens do capítulo")
    ap.add_argument("--script", required=True, help="roteiro .txt (trechos separados por ---) ou .json")
    ap.add_argument("--out", required=True, help="pasta de saída")
    ap.add_argument("--titulo", default="Recap de Manhwa - Capítulo 1")
    ap.add_argument("--speaker", default=SPEAKER)
    ap.add_argument("--reuse-audio", "--skip-narration", dest="reuse_audio",
                    action="store_true",
                    help="reutiliza <out>/_work/audio_*.mp3 ja gerados, "
                         "sem chamar o TTS de novo (economiza cota)")
    args = ap.parse_args()

    out = Path(args.out); out.mkdir(parents=True, exist_ok=True)
    work = out / "_work"; work.mkdir(exist_ok=True)
    panels = collect_panels(args.images, work)
    trechos = load_script(args.script)
    print(f"Quadros detectados: {len(panels)} | Trechos de roteiro: {len(trechos)}")

    # casa trechos com quadros (cicla quadros se faltar)
    pairs = [(panels[i % len(panels)], trechos[i]) for i in range(len(trechos))]

    # narração por trecho + legenda
    audios, clips, srt, t = [], [], [], 0.0
    for i, (panel, texto) in enumerate(pairs):
        a = work / f"audio_{i+1:02d}.mp3"
        if args.reuse_audio and a.exists() and a.stat().st_size > 0:
            dur = ffprobe_duration(a)
            print(f"Reutilizando audio existente: {a.name} ({dur:.1f}s)")
        else:
            if args.reuse_audio:
                print(f"AVISO: {a.name} nao existe, narrando de novo esse trecho")
            dur = narrate(texto, a, args.speaker)
        dur = max(dur, 2.0)
        audios.append(a)
        c = work / f"clip_{i+1:02d}.mp4"
        panel_clip(panel, dur, c, zoom_in=(i % 2 == 0))
        clips.append(c)
        srt.append(f"{i+1}\n{fmt_srt(t)} --> {fmt_srt(t+dur)}\n{texto}\n")
        t += dur
    (out / "legenda.srt").write_text("\n".join(srt), encoding="utf-8")

    # concatena vídeo e áudio
    lst = work / "concat.txt"
    lst.write_text("".join(f"file '{c}'\n" for c in clips))
    audio_concat = work / "narr.mp3"
    alist = work / "aconcat.txt"
    alist.write_text("".join(f"file '{a}'\n" for a in audios))
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
         "-i", str(alist), "-c", "copy", str(audio_concat)])
    video = out / "video.mp4"
    run(["ffmpeg", "-y", "-v", "error", "-f", "concat", "-safe", "0",
         "-i", str(lst), "-i", str(audio_concat),
         "-vf", f"subtitles={out/'legenda.srt'}:force_style='FontSize=14,PrimaryColour=&HFFFFFF&,OutlineColour=&H000000&,BorderStyle=1,Outline=1,Shadow=0,MarginV=18'",
         "-c:v", "libx264", "-c:a", "aac", "-shortest", "-pix_fmt", "yuv420p", str(video)])
    shutil.copy(audio_concat, out / "narracao.mp3")

    slug = re.sub(r"[^a-z0-9]+", "-", args.titulo.lower()).strip("-")
    meta = (f"TÍTULO SUGERIDO (YouTube)\n{args.titulo}\n\n"
            f"DESCRIÇÃO SUGERIDA\nRecap do capítulo em português, com narração e "
            f"resumo da história. Duração: {t/60:.1f} min. "
            f"Obra original pertence aos seus autores/editora. "
            f"Vídeo de resumo e comentário.\n\n"
            f"IDEIA DE THUMBNAIL\nQuadro mais impactante do capítulo em close, "
            f"texto grande em amarelo/vermelho com o nome do manhwa + 'CAP. 1', "
            f"fundo escuro com brilho.\n")
    (out / "titulo-descricao.txt").write_text(meta, encoding="utf-8")

    # thumbnail de verdade + QA gate (nunca dizer PRONTO se algo falhar)
    make_thumbnail([p for p, _ in pairs], args.titulo, out / "thumbnail.jpg")
    ok, qa_lines = qa_gate(out, video, t)
    print("\n".join(qa_lines))
    if ok:
        print(f"PRONTO: {video} | duração {t:.1f}s | {video.stat().st_size/1e6:.1f} MB")
    else:
        print("ATENÇÃO: QA FALHOU — veja qa.txt, não considere o vídeo pronto "
              "até corrigir os itens FAIL acima.")

def fmt_srt(s):
    h, m = int(s // 3600), int(s // 60 % 60)
    sec, ms = int(s % 60), int((s % 1) * 1000)
    return f"{h:02d}:{m:02d}:{sec:02d},{ms:03d}"

if __name__ == "__main__":
    main()
