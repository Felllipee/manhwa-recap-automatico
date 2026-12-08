# Ferramenta de Recap de Manhwa — Automática (protótipo)

## O que ela faz
Você entrega as imagens de um capítulo e o roteiro (ou só as imagens,
e escreve o roteiro depois). A ferramenta faz o resto sozinha:

1. **Recorta os quadros** — tiras verticais longas de webtoon são
   cortadas nas faixas brancas entre os quadros, em ordem de leitura.
   Imagem comum vira um quadro só.
2. **Narra cada trecho** — gera áudio em pt-BR com a voz Helio
   (`avocado_v2:MAI_03`, a voz aprovada por Felipe — nunca a voz
   carioca `Gojo=default` / `vdc_2561`).
3. **Monta o vídeo** — 1920x1080, efeito Ken Burns (zoom/pan) em
   cada quadro, duração de cada cena igual à duração da narração.
4. **Legenda** — gera `legenda.srt` e queima a legenda no vídeo.
5. **Título/descrição/thumbnail** — gera `titulo-descricao.txt` com
   sugestão de título, descrição e ideia de thumbnail.

## Como rodar
```bash
cd ~/workspace/manhwa-recap-tool
python3 recap.py --images ./teste-capitulo \
    --script roteiro-teste.txt \
    --out ~/workspace/your_files/manhwa-recap-teste \
    --titulo "Solo Leveling Cap. 1 - O Caçador Mais Fraco | Recap"
```

- `--images`: pasta com as imagens do capítulo (`.jpg`, `.png`, `.webp`),
  em ordem alfabética = ordem de leitura.
- `--script`: roteiro `.txt` com trechos separados por uma linha `---`,
  ou `.json` com lista de `{"texto": "..."}`.
- `--out`: pasta de saída. Saem `video.mp4`, `narracao.mp3`,
  `legenda.srt` e `titulo-descricao.txt`.
- `--speaker`: voz do TTS. Padrão `Gojo=avocado_v2:MAI_03` (Helio).

Pré-requisitos: `python3`, `ffmpeg`, `ffprobe`, Pillow
(`pip install pillow`) e `/opt/hatch/bin/tts`.

## Arquivos
- `recap.py` — a ferramenta.
- `roteiro-teste.txt` — roteiro do vídeo de teste (Solo Leveling cap. 1).
- `make_test_panels.py` — gera os painéis de teste (cartões originais,
  não são arte do manhwa).
- `teste-capitulo/` — 8 painéis de teste.

## Vídeo de teste
`~/workspace/your_files/manhwa-recap-teste/solo-leveling-cap1-recap-teste.mp4`
— 1min51s, 1920x1080, 12 MB, narração Helio.

## O que ainda NÃO é automático
- **Escrever o roteiro sozinho a partir das imagens**: hoje o roteiro
  vem pronto em `.txt`/`.json`. O próximo passo é gerar o roteiro
  automaticamente (ler as imagens + resumir a história).
- **Baixar o capítulo**: não há download automático. O capítulo vem
  das imagens que o Felipe mandar (pasta) ou de leitura oficial
  (Tapas / Tappytoon / WEBTOON — os primeiros capítulos são grátis).
- **Postar no YouTube**: a ferramenta não posta nada. O vídeo sai
  pronto e o Felipe revisa e posta.

## Aviso de direito autoral — importante
Usar arte original de um manhwa num vídeo de recap pode gerar strike
ou bloqueio no YouTube, mesmo com narração por cima. Para reduzir o
risco: recortar, dar zoom, comentar e resumir (uso transformativo),
não exibir a página inteira parada por muito tempo, e preferir
prévias oficiais. Este protótipo **não garante monetização** e não
foi postado em lugar nenhum. O vídeo de teste usa painéis de teste
originais, não a arte original do Solo Leveling.
