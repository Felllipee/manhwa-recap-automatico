# Ferramenta de Recap de Manhwa — Automática (protótipo)

## O que ela faz
Você entrega as imagens de um capítulo e o roteiro (ou só as imagens,
e escreve o roteiro depois). A ferramenta faz o resto sozinha:

1. **Recorta os quadros** — tiras verticais longas de webtoon são
   cortadas em duas camadas: faixa branca entre os quadros (camada 1)
   e faixa de cor uniforme (camada 2, para manhwa colorido onde a
   calha não é branca — só vale quando o conteúdo muda dos dois
   lados, para não cortar o meio de um céu ou fundo sólido).
   Imagem comum vira um quadro só. Também aceita o capítulo em
   arquivo `.zip` (extrai sozinho).
2. **Narra cada trecho** — gera áudio em pt-BR com a voz Helio
   (`avocado_v2:MAI_03`, a voz aprovada por Felipe — nunca a voz
   carioca `Gojo=default` / `vdc_2561`). Com `--reuse-audio` (ou
   `--skip-narration`) reutiliza os áudios já gerados em
   `<saída>/_work/audio_*.mp3` e não gasta cota de TTS de novo —
   ideal para re-testar o vídeo.
3. **Monta o vídeo** — 1920x1080, fundo desfocado da própria imagem
   (nunca preto), efeito de câmera com pan lento em cada quadro,
   duração de cada cena igual à duração da narração.
4. **Legenda** — gera `legenda.srt` e queima a legenda no vídeo.
5. **Thumbnail de verdade** — gera `thumbnail.jpg` 1280x720: painel
   mais impactante do capítulo (maior área × contraste, empate fica
   com o do meio) em destaque, fundo desfocado do próprio painel e
   título em texto grande legível. Nada de imagem externa.
6. **QA automático** — no fim roda um QA gate e salva `qa.txt`:
   vídeo 1920x1080, duração batendo com a narração, áudio presente,
   legenda existente e não vazia, thumbnail 1280x720 abrindo, e
   detecção de frames pretos (`ffmpeg blackdetect`). Se algum item
   falhar, a ferramenta avisa claramente e **não** diz PRONTO.
7. **Título/descrição** — gera `titulo-descricao.txt` com sugestão
   de título, descrição e ideia de thumbnail.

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
  `legenda.srt`, `titulo-descricao.txt`, `thumbnail.jpg` e `qa.txt`.
- `--speaker`: voz do TTS. Padrão `Gojo=avocado_v2:MAI_03` (Helio).
- `--reuse-audio` / `--skip-narration`: reutiliza os áudios de
  `<saída>/_work/audio_*.mp3` em vez de narrar de novo. Se algum
  áudio estiver faltando, só aquele trecho é narrado de novo.

Exemplo de re-render sem gastar TTS:
```bash
python3 recap.py --images ./copiando-tudo-cap1 \
    --script roteiro-copiando-tudo-cap1.txt \
    --out ~/workspace/your_files/manhwa-recap-copiando-tudo-cap1 \
    --titulo "Copiando Tudo com Magia de Cura Cap. 1 - O Curandeiro que Copia Tudo | Recap" \
    --reuse-audio
```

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

## Vídeo real (capítulo enviado por Felipe)
`~/workspace/your_files/manhwa-recap-copiando-tudo-cap1/video.mp4`
— “Copiando Tudo com Magia de Cura” cap. 1, 17 painéis, 7 trechos,
~78s, 1920x1080, com `thumbnail.jpg` 1280x720 e `qa.txt` (QA gate).
Re-renderizado com `--reuse-audio`, sem gastar TTS de novo.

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
