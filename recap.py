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
     faixas brancas entre os quadros, em ordem de leitura;
  2. gera o roteiro/narração a partir dos trechos (ou usa o roteiro
     passado em --script);
  3. narra cada trecho com TTS e mede a duração real de cada áudio;
  4. monta cada quadro em 1920x1080 com efeito Ken Burns (zoom/pan);
  5. concatena, cola o áudio e queima a legenda (.srt) — legenda
     pequena e discreta (fonte 14, sem destaque), para não roubar
     a atenção do vídeo.

Uso:
  python3 recap.py --images ./capitulo1 --script roteiro.json \
      --out ./saida --titulo "Solo Leveling Cap. 1 - Recap"
  python3 recap.py --images ./capitulo1 --script roteiro.txt --out ./saida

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
def is_white_row(img, y, thresh=0.92):
    """Uma linha é 'branca' se >=92% dos pixels forem quase brancos."""
    from PIL import Image
    px = img.load()
    w = img.width
    step = max(1, w // 200)
    white = total = 0
    for x in range(0, w, step):
        r, g, b = px[x, y][:3]
        total += 1
        if r > 235 and g > 235 and b > 235:
            white += 1
    return total and white / total >= thresh

def slice_strip(path, outdir, min_h=120):
    """Corta uma tira vertical longa em quadros nas faixas brancas."""
    from PIL import Image
    img = Image.open(path).convert("RGB")
    w, h = img.size
    if h < 2 * w:  # não é tira longa: é um quadro só
        out = outdir / path.name
        img.save(out)
        return [out]
    # encontra faixas brancas contínuas com >= 8 px de altura
    gaps, start = [], None
    for y in range(h):
        if is_white_row(img, y):
            if start is None:
                start = y
        else:
            if start is not None and y - start >= 8:
                gaps.append((start, y))
            start = None
    cuts = [0] + [ (a+b)//2 for a, b in gaps ] + [h]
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
    panels = []
    files = sorted(Path(images_dir).glob("*"))
    files = [f for f in files if f.suffix.lower() in (".jpg", ".jpeg", ".png", ".webp")]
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
    fps = 25
    frames = max(25, int(duration * fps))
    z = "min(zoom+0.0012,1.28)" if zoom_in else "max(1.28-0.0012*on,1.0)"
    vf = (f"scale=3840:-2,zoompan=z='{z}':x='iw/2-(iw/zoom/2)':"
          f"y='ih/2-(ih/zoom/2)':d={frames}:s=1920x1080:fps={fps},format=yuv420p")
    run(["ffmpeg", "-y", "-v", "error", "-loop", "1", "-i", str(panel),
         "-vf", vf, "-t", str(duration), "-c:v", "libx264", "-pix_fmt", "yuv420p",
         str(out_mp4)])

def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--images", required=True, help="pasta com as imagens do capítulo")
    ap.add_argument("--script", required=True, help="roteiro .txt (trechos separados por ---) ou .json")
    ap.add_argument("--out", required=True, help="pasta de saída")
    ap.add_argument("--titulo", default="Recap de Manhwa - Capítulo 1")
    ap.add_argument("--speaker", default=SPEAKER)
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
    print(f"PRONTO: {video} | duração {t:.1f}s | {video.stat().st_size/1e6:.1f} MB")

def fmt_srt(s):
    h, m = int(s // 3600), int(s // 60 % 60)
    sec, ms = int(s % 60), int((s % 1) * 1000)
    return f"{h:02d}:{m:02d}:{sec:02d},{ms:03d}"

if __name__ == "__main__":
    main()
