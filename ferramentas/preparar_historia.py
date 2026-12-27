#!/usr/bin/env python3
"""Prepara uma história para dormir (série "Bíblia para dormir") para o app,
a partir da pasta FINAL do episódio — versão 9 do app, Task 3.

A pasta do episódio (…\\YOUTUBE LONGO\\_series\\Biblia para dormir\\NN - <título>)
é só LIDA: nada é escrito, renderizado ou gerado nela, e o motor do vídeo
(motor/longo.py, que pode chamar a ElevenLabs) nunca é importado.

1. CONFERE, antes de ouvir qualquer coisa (ao falhar, lista tudo e sai com 1):
   - `_audio_eleven_pt.m4a` (a mixagem final, voz do Bispo e trilha própria,
     com a duração do vídeo) e `_feito_pt_eleven.txt` existem — o episódio
     só com a voz gratuita (o ep 01) é recusado;
   - cada vídeo "(FINAL voz do Bispo)" que estiver na pasta tem a duração do
     áudio a 0,5 s;
   - `cenas.py` carrega (é executado num dicionário à parte, sem gravar
     .pyc); a ÚLTIMA cena tem a chamada (`sábado que vem|outra história`);
     nenhuma OUTRA cena pede algo do canal
     (`inscrev|sininho|canal|YouTube|curtir|like`) — casou, lista as cenas e
     para: cortar no meio da história é decisão de gente;
   - o número e o título saem do nome da pasta ("02 - Samuel, …"), ou de
     --n e --titulo.

2. ACHA O CORTE nos últimos 240 s (--janela). O Whisper local (o `Whisper`
   de conferir_stt.py, modelos do cache do HyperFrames; o `medium`, com
   tempo por palavra) acha o último «Fecha os olhos» (o começo da cena da
   chamada) e o último «Amém» antes dele, sem nenhuma palavra no meio. O
   silêncio entre os dois é MEDIDO no nível do áudio (quadros de 50 ms; o
   limiar é o meio entre o nível da voz e o da trilha naquele trecho):
   o tempo por palavra do Whisper erra mais de 1 s (no ep 02, em 30/11, ele
   pôs o fim do «Amém» 1,2 s antes da hora e o «Fecha» 1,7 s antes, e o
   meio dos tempos dele cortaria o próprio Amém). O silêncio é o trecho
   quieto mais longo entre 2 s antes do fim do «Amém» e 2 s depois do
   começo do «Fecha», segundo o ouvido. Corte = o meio do silêncio. Menos
   de 1,0 s de silêncio: para e mostra os tempos.

3. CODIFICA até o corte, com a saída descendo no fim (1,5 s, ou menos se o
   silêncio antes do corte for mais curto: a descida nunca entra na voz):
   AAC-LC mono 48 kbps 44,1 kHz, +faststart, sem os metadados da fonte.
   Sem loudnorm.

4. PROVA no arquivo PRONTO: o Whisper ouve os últimos 60 s; o texto tem de
   TERMINAR em «Amém» (a marca de som do ouvido, como «[Música]», não é
   fala e não conta) e não pode ter
   `sábado|outra história|inscrev|YouTube|canal|Manhã de Fé TV`. Falhou:
   apaga a saída e sai com 1.

5. ESCREVE ferramentas/historias/preparadas/h<NN>-<sha8>.m4a (--saida; a
   pasta ganha um .gitignore com "*": os .m4a nunca vão ao git) e imprime a
   linha do índice, com a duração real do ffprobe, os bytes e o sha256.
   Sem --publicar, termina aqui: nada vai ao R2 e o índice não muda.

6. --publicar (SÓ depois do "pode" do Gregory): com a trava da publicação
   (a mesma de publicar_temporada.py, <midia>/.publicando.trava, tomada
   antes de tudo), confere o índice FINAL inteiro (<midia>/historias/
   indice.json, a história no lugar da de mesmo id, em ordem de n
   decrescente, as outras como estavam) pelas regras do app (Task 5);
   sobe ao R2 (balde manhadefe-video, chave historias/h<NN>-<sha8>.m4a,
   ContentType audio/mp4 e o sha256 nos metadados) — NUNCA sobrescreve nem
   apaga: a chave com outro conteúdo é recusada; com este, "já estava";
   confere o Content-Length pela URL pública (<audios><chave>); e só então
   escreve o índice. Nunca faz commit nem push. As chaves do R2 são lidas
   do arquivo (--r2) e nunca impressas; todo erro do R2 passa pela limpeza
   de publicar_temporada.py.

--simular: os passos 1 a 5 e o 6 sem o R2 — exige --midia numa pasta
temporária (nunca o repositório real nem um repositório git), não lê as
chaves, não sobe, não consulta a URL pública; escreve o índice nela.

O índice (historias/indice.json, publicado pelo GitHub Pages, FORA do
manifesto.json):
  {"versao": 1, "audios": "https://video.manhadefe.com.br/",
   "historias": [{"id": "h03", "n": 3, "titulo": "...", "duracaoS": 1895,
     "tradicoes": ["catolico"], "arquivo": "historias/h03-1a2b3c4d.m4a",
     "bytes": 11370000, "sha256": "<64 hex>"}]}

Uso:
  python ferramentas/preparar_historia.py "<pasta do episódio>"
  python ferramentas/preparar_historia.py "<pasta>" --simular --midia <pasta temporária>
  python ferramentas/preparar_historia.py "<pasta>" --publicar          # só com o "pode"

O MODO ES (--es <narração>, versão 10 do app, Task 5) — a história em
espanhol na voz do senhor A, a do app em espanhol:
  python ferramentas/preparar_historia.py "<pasta>" --es <kaggle/historias/h02.flac>
A narração vem do Kaggle (no repositório do app:
espanhol/ferramentas/kaggle/rodar_historias.py), só a voz, já com as pausas
e terminando no «Amén» (a chamada do sábado nem é narrada: não há corte a
achar). O `_audio_gratis_es.m4a` da pasta do episódio é a voz da Microsoft,
SEM licença comercial: NUNCA entra — a narração que mora na pasta do
episódio ou que tem "gratis" no nome é recusada antes de tudo.
1. CONFERE: a narração existe e não é a voz gratuita; o número sai do nome
   da pasta e o título em espanhol do `_titulos_es.json` ("episodio"), ou de
   --titulo; a trilha é a MESMA do português — a lista
   META["trilha_propria"] do `cenas.py`, só faixas `propria-*` (composição
   própria, sem Content ID), que têm de existir na pasta das músicas
   (--musicas; padrão: assets/musicas_catolicas do Padre).
2. MIXA como o motor do vídeo mixou o português (motor/longo.py,
   render_audio): as faixas em sequência (entrada de 2 s, saída de 3 s),
   em laço, a META["volume_trilha"] (0,12 na série), entrando em 3 s; a voz
   levada a -16,5 LUFS (o nível da voz do Bispo ao entrar na mixagem, medido
   em 27/12 nos trechos dos eps 02 e 05) por ganho fixo; tudo a -14 LUFS
   (loudnorm, como o motor). Depois do «Amén» a trilha segue 1,5 s, já
   descendo (o fim do português). AAC-LC mono 48 kbps 44,1 kHz, +faststart.
3. PROVA no arquivo pronto: o formato, a duração (voz + 1,5 s, a 0,1 s), o
   nível (-14 LUFS, a 3 LU) e o fim — o Whisper ouve os últimos 60 s em
   espanhol: termina em «Amén», sem
   `sábado|otra historia|suscri|YouTube|canal|Mañana de Fe TV`.
4. ESCREVE ferramentas/historias/preparadas/es/h<NN>-<sha8>.m4a e imprime a
   linha do índice (arquivo: es/historias/h<NN>-<sha8>.m4a). --simular e
   --publicar como no português, com o índice em es/historias/indice.json
   (o do português não é tocado) e a chave do R2 em es/historias/.
"""
import argparse
import hashlib
import json
import math
import re
import subprocess
import sys
import tempfile
import unicodedata
import wave
from array import array
from dataclasses import dataclass
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import publicar_temporada as pt  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
SAIDA_PADRAO = RAIZ / 'ferramentas' / 'historias' / 'preparadas'
INDICE = Path('historias') / 'indice.json'
# Por língua: onde fica o índice na raiz de mídia e a pasta dos áudios no
# servidor (a que o app exige no começo de cada "arquivo": lib/historias/
# historia.dart, Sabor.pastaDasHistorias).
INDICES = {'pt': INDICE, 'es': Path('es') / 'historias' / 'indice.json'}
PASTAS_NO_SERVIDOR = {'pt': 'historias/', 'es': 'es/historias/'}
AUDIOS_PADRAO = 'https://video.manhadefe.com.br/'
# O único host de onde o app aceita o áudio das histórias (Task 5, rodada 1):
# um índice com outro (o r2.dev do mesmo balde, um --audios-base errado)
# levaria todos os aparelhos a um endereço que a política não cita.
HOST_DOS_AUDIOS = 'video.manhadefe.com.br'
TRADICOES = ('catolico', 'evangelico')

FONTE = '_audio_eleven_pt.m4a'
FEITO = '_feito_pt_eleven.txt'
MARCA_DO_VIDEO_FINAL = '(FINAL voz do Bispo)'
FOLGA_DO_VIDEO = 0.5

JANELA = 240.0            # os últimos segundos ouvidos para achar o corte
SILENCIO_MINIMO = 1.0
DESCIDA = 1.5             # a saída desce nos últimos 1,5 s
PROVA = 60.0              # os últimos segundos do pronto, ouvidos de novo
DESLIZE_DO_OUVIDO = 2.0   # quanto o tempo por palavra do Whisper pode errar
QUADRO = 0.05             # 50 ms
CONTRASTE_MINIMO = 10.0   # dB entre a voz e a trilha para haver silêncio
FOLGA_DA_DURACAO = 0.1    # o pronto x o corte
THREADS = 4               # de dia: leve

# O modo ES.
MUSICAS_PADRAO = Path('C:/Users/robot/OneDrive/Área de Trabalho/Padre e Conteúdo Diário/'
                      'Padre - Conteudo Diario/assets/musicas_catolicas')
TITULOS_ES = '_titulos_es.json'
VOZ_GRATUITA = re.compile(r'gratis|edge|microsoft', re.IGNORECASE)
VOLUME_DA_TRILHA = 0.11   # o padrão do motor; a série põe 0,12 no META
VOZ_LUFS = -16.5          # a voz do Bispo ao entrar na mixagem (medido em 27/12)
MIX_LUFS = -14.0          # o loudnorm do motor
FOLGA_DO_NIVEL = 3.0      # LU entre o pronto e o MIX_LUFS
# A trilha depois da voz: o mesmo fim do português, que é cortado ~1,5 s
# depois do «Amém» já descendo. Mais que isso, o loudnorm do motor (que
# levanta a trilha quando a voz se cala) faria a música crescer no fim.
CAUDA_ES = 1.5
ENTRADA_DA_TRILHA = 3.0

CHAMADA = re.compile(r'sabado que vem|outra historia')
PEDIDO_DO_CANAL = re.compile(r'inscrev|sininho|canal|youtube|curtir|like')
PROIBIDAS_NO_FIM = re.compile(r'sabado|outra historia|inscrev|youtube|canal|manha de fe tv')
PROIBIDAS_NO_FIM_ES = re.compile(r'sabado|otra historia|suscri|youtube|canal|manana de fe tv')
# A marca de som do whisper.cpp ("[Música]", "(música)", ♪): não é fala.
MARCA_DE_SOM = re.compile(r'\[[^\]]*\]|\([^)]*\)|[♪♫]')
_NOME_DA_PASTA = re.compile(r'(\d+)\s*-\s*(.+?)\s*')
_ID = re.compile(r'h\d{2,}', re.ASCII)
_SHA256 = re.compile(r'[0-9a-f]{64}', re.ASCII)

NOVO, JA_ESTAVA = 'novo (subiu)', 'já estava'


def normalizar(texto):
    """Minúsculas e sem acento ("Amém" -> "amem")."""
    return ''.join(c for c in unicodedata.normalize('NFD', texto.lower())
                   if unicodedata.category(c) != 'Mn')


def _s(segundos):
    """12.5 -> '12,50'."""
    return f'{segundos:.2f}'.replace('.', ',')


def _milhar(n):
    return f'{n:,}'.replace(',', '.')


class Recusa(Exception):
    """Uma recusa com o motivo para a tela (nada foi tocado)."""


# ---------------------------------------------------------------------------
# 1. A conferência do episódio
# ---------------------------------------------------------------------------

@dataclass
class Episodio:
    pasta: Path
    fonte: Path
    duracao: float
    n: int
    titulo: str
    tradicoes: tuple

    @property
    def id(self):
        return f'h{self.n:02d}'


def sondar_duracao(arquivo):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of',
                        'default=nw=1:nk=1', str(arquivo)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f'o ffprobe não leu {Path(arquivo).name}: {r.stderr.strip()[:200]}')
    return float(r.stdout.strip())


def sondar_audio(arquivo):
    """(codec, perfil, canais, taxa) do primeiro fluxo de áudio."""
    r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'a:0', '-show_entries',
                        'stream=codec_name,profile,channels,sample_rate', '-of', 'json',
                        str(arquivo)], capture_output=True, text=True, check=True)
    fluxo = (json.loads(r.stdout).get('streams') or [{}])[0]
    return (fluxo.get('codec_name'), fluxo.get('profile'), fluxo.get('channels'),
            int(fluxo.get('sample_rate') or 0))


def _executar_cenas(pasta):
    """O cenas.py executado num dicionário à parte (sem gravar .pyc, sem
    importar nada da pasta)."""
    caminho = Path(pasta) / 'cenas.py'
    codigo = compile(caminho.read_text(encoding='utf-8'), str(caminho), 'exec',
                     dont_inherit=True)
    espaco = {'__name__': 'cenas_do_episodio', '__file__': str(caminho)}
    exec(codigo, espaco)  # noqa: S102 — o cenas.py da série é só dados
    return espaco


def ler_meta(pasta):
    """O dicionário META do cenas.py (a trilha própria e o volume dela)."""
    meta = _executar_cenas(pasta).get('META')
    if not isinstance(meta, dict):
        raise ValueError('não tem o dicionário META')
    return meta


def ler_cenas(pasta):
    """A lista CENAS do cenas.py."""
    cenas = _executar_cenas(pasta).get('CENAS')
    if not isinstance(cenas, list) or not cenas:
        raise ValueError('não tem a lista CENAS')
    for i, cena in enumerate(cenas, 1):
        if not isinstance(cena, dict) or not isinstance(cena.get('texto'), str):
            raise ValueError(f'a cena {i} não tem "texto"')
    return cenas


def _trecho(texto, limite=200):
    texto = re.sub(r'\s+', ' ', texto).strip()
    return texto if len(texto) <= limite else texto[:limite - 1] + '…'


def conferir_cenas(cenas):
    problemas = []
    if not CHAMADA.search(normalizar(cenas[-1]['texto'])):
        problemas.append(f'a última cena (cena {len(cenas)}) não tem a chamada do sábado '
                         f'(«sábado que vem» ou «outra história»): «{_trecho(cenas[-1]["texto"])}» '
                         '— sem saber onde a chamada começa, a ferramenta não corta')
    pedidos = [(i, c['texto']) for i, c in enumerate(cenas[:-1], 1)
               if PEDIDO_DO_CANAL.search(normalizar(c['texto']))]
    if pedidos:
        lista = '\n'.join(f'      cena {i}: «{_trecho(t)}»' for i, t in pedidos)
        problemas.append('estas cenas, fora a última, pedem algo do canal (inscrever, sininho, '
                         'canal, YouTube, curtir, like); cortar no meio da história é decisão de '
                         f'gente — a ferramenta para:\n{lista}')
    return problemas


def conferir_episodio(pasta, n=None, titulo=None, tradicoes=('catolico',)):
    """(Episodio ou None, [problemas])."""
    pasta = Path(pasta)
    if not pasta.is_dir():
        return None, [f'a pasta do episódio não existe: {pasta}']
    problemas = []
    fonte = pasta / FONTE
    for arquivo in (FONTE, FEITO):
        if not (pasta / arquivo).exists():
            problemas.append(f'sem {arquivo}: o episódio não tem a voz do Bispo pronta (só se '
                             'prepara episódio com a voz do Bispo; o ep 01 só tem a voz gratuita)')
    m = _NOME_DA_PASTA.fullmatch(pasta.name)
    if n is None:
        n = int(m.group(1)) if m else None
    if titulo is None:
        titulo = m.group(2) if m else None
    if n is None or n < 1:
        problemas.append(f'o número do episódio não sai do nome da pasta ("{pasta.name}"): use --n')
    if not titulo or not titulo.strip():
        problemas.append(f'o título não sai do nome da pasta ("{pasta.name}"): use --titulo')
    if not tradicoes or any(t not in TRADICOES for t in tradicoes) or \
            len(set(tradicoes)) != len(tradicoes):
        problemas.append(f'--tradicoes: só {", ".join(TRADICOES)}, sem repetir (veio '
                         f'{",".join(tradicoes) or "nada"})')
    duracao = None
    if fonte.exists():
        try:
            duracao = sondar_duracao(fonte)
        except RuntimeError as e:
            problemas.append(str(e))
    if duracao is not None:
        for video in sorted(pasta.glob('*.mp4')):
            if MARCA_DO_VIDEO_FINAL not in video.name:
                continue
            try:
                d = sondar_duracao(video)
            except RuntimeError as e:
                problemas.append(str(e))
                continue
            if abs(d - duracao) > FOLGA_DO_VIDEO:
                problemas.append(f'o vídeo "{video.name}" tem {_s(d)} s e o {FONTE} tem '
                                 f'{_s(duracao)} s: mais de 0,5 s de diferença — o áudio não é '
                                 'o do vídeo final')
    try:
        problemas += conferir_cenas(ler_cenas(pasta))
    except FileNotFoundError:
        problemas.append('sem cenas.py na pasta do episódio')
    except Exception as e:  # noqa: BLE001 — o cenas.py que não carrega, por qualquer motivo
        problemas.append(f'o cenas.py não carrega: {type(e).__name__}: {e}')
    if problemas:
        return None, problemas
    return Episodio(pasta, fonte, duracao, n, titulo.strip(), tuple(tradicoes)), []


@dataclass
class EpisodioEs:
    """O episódio em espanhol: a `fonte` é a narração do Kaggle (só a voz)."""
    pasta: Path
    fonte: Path
    duracao: float
    n: int
    titulo: str
    tradicoes: tuple
    faixas: tuple
    volume: float

    @property
    def id(self):
        return f'h{self.n:02d}'


def conferir_episodio_es(pasta, narracao, musicas, n=None, titulo=None, tradicoes=('catolico',)):
    """(EpisodioEs ou None, [problemas]). A pasta do episódio é só lida."""
    pasta, narracao, musicas = Path(pasta), Path(narracao), Path(musicas)
    if not pasta.is_dir():
        return None, [f'a pasta do episódio não existe: {pasta}']
    problemas = []
    # A voz gratuita da Microsoft (edge-tts) não tem licença comercial: o
    # que mora na pasta do episódio, ou tem a marca no nome, não é a narração.
    if not narracao.is_file():
        problemas.append(f'a narração não existe: {narracao} (--es)')
    elif pasta.resolve() in narracao.resolve().parents:
        problemas.append(f'--es aponta para dentro da pasta do episódio ({narracao.name}): ali só há a '
                         'voz gratuita da Microsoft, sem licença comercial, que NUNCA entra — a '
                         'narração é a do Kaggle (rodar_historias.py), fora da pasta do episódio')
    elif VOZ_GRATUITA.search(narracao.name):
        problemas.append(f'--es {narracao.name}: pelo nome, é a voz gratuita da Microsoft, sem licença '
                         'comercial, que NUNCA entra')
    m = _NOME_DA_PASTA.fullmatch(pasta.name)
    if n is None:
        n = int(m.group(1)) if m else None
    if n is None or n < 1:
        problemas.append(f'o número do episódio não sai do nome da pasta ("{pasta.name}"): use --n')
    if titulo is None:
        try:
            titulo = json.loads((pasta / TITULOS_ES).read_text(encoding='utf-8')).get('episodio')
        except (OSError, ValueError, AttributeError):
            titulo = None
    if not isinstance(titulo, str) or not titulo.strip():
        problemas.append(f'o título em espanhol não sai do {TITULOS_ES} ("episodio"): use --titulo')
    if not tradicoes or any(t not in TRADICOES for t in tradicoes) or \
            len(set(tradicoes)) != len(tradicoes):
        problemas.append(f'--tradicoes: só {", ".join(TRADICOES)}, sem repetir (veio '
                         f'{",".join(tradicoes) or "nada"})')
    faixas, volume = (), VOLUME_DA_TRILHA
    try:
        meta = ler_meta(pasta)
    except FileNotFoundError:
        problemas.append('sem cenas.py na pasta do episódio (é dele que sai a trilha do português)')
    except Exception as e:  # noqa: BLE001 — o cenas.py que não carrega, por qualquer motivo
        problemas.append(f'o cenas.py não carrega: {type(e).__name__}: {e}')
    else:
        nomes = meta.get('trilha_propria')
        volume = meta.get('volume_trilha', VOLUME_DA_TRILHA)
        if not isinstance(nomes, (list, tuple)) or not nomes or \
                any(not isinstance(f, str) for f in nomes):
            problemas.append('o META do cenas.py não tem a lista trilha_propria: sem ela não se sabe '
                             'qual é a trilha do português')
        else:
            alheias = [f for f in nomes if not f.startswith('propria-') or Path(f).name != f]
            if alheias:
                problemas.append(f'a trilha só leva faixa própria (propria-*, sem Content ID); o META '
                                 f'cita: {", ".join(alheias)}')
            faltam = [f for f in nomes if f not in alheias and not (musicas / f).is_file()]
            if faltam:
                problemas.append(f'faixa da trilha que não está em {musicas} (--musicas): '
                                 f'{", ".join(faltam)}')
            faixas = tuple(musicas / f for f in nomes)
        if not isinstance(volume, (int, float)) or isinstance(volume, bool) or not 0 < volume <= 0.5:
            problemas.append(f'volume_trilha do META fora de 0 a 0,5: {volume!r}')
    duracao = None
    if not problemas:
        try:
            duracao = sondar_duracao(narracao)
        except RuntimeError as e:
            problemas.append(str(e))
    if problemas:
        return None, problemas
    return EpisodioEs(pasta, narracao, duracao, n, titulo.strip(), tuple(tradicoes), faixas,
                      float(volume)), []


# ---------------------------------------------------------------------------
# 2. O corte
# ---------------------------------------------------------------------------

@dataclass(frozen=True)
class Palavra:
    """Uma palavra do ouvido, em segundos desde o começo do que ele ouviu."""
    inicio: float
    fim: float
    texto: str


@dataclass(frozen=True)
class Corte:
    """Tempos absolutos (desde o começo do áudio): os do ouvido e os do
    silêncio medido no nível."""
    fim_do_amem: float
    inicio_do_fecha: float
    inicio_do_silencio: float
    fim_do_silencio: float

    @property
    def segundos(self):
        return round((self.inicio_do_silencio + self.fim_do_silencio) / 2, 3)

    @property
    def silencio(self):
        return round(self.fim_do_silencio - self.inicio_do_silencio, 3)

    @property
    def descida(self):
        """1,5 s, ou o que houver de silêncio antes do corte: a descida nunca
        começa na voz."""
        return round(min(DESCIDA, self.segundos - self.inicio_do_silencio), 3)


def _tokens(palavras):
    """[(palavra normalizada, Palavra)] — uma Palavra do ouvido pode ter mais
    de uma palavra, ou só pontuação."""
    return [(t, p) for p in palavras for t in re.findall(r'[a-z0-9]+', normalizar(p.texto))]


def _percentil(valores, fracao):
    ordenados = sorted(valores)
    return ordenados[min(len(ordenados) - 1, int(fracao * len(ordenados)))]


def achar_silencio(niveis, de, ate):
    """(início, fim) do trecho quieto mais longo entre `de` e `ate` — quadros
    abaixo do meio entre o nível da voz (percentil 90) e o da trilha
    (percentil 10) —, ou None se não há contraste de 10 dB entre os dois."""
    quadros = [(t, db) for t, db in niveis if de <= t and t + QUADRO <= ate + 1e-9]
    if not quadros:
        return None
    dbs = [db for _, db in quadros]
    alto, baixo = _percentil(dbs, 0.9), _percentil(dbs, 0.1)
    if alto - baixo < CONTRASTE_MINIMO:
        return None
    limiar = (alto + baixo) / 2
    melhor, atual = None, None
    for t, db in quadros:
        if db < limiar:
            atual = (atual[0], t + QUADRO) if atual else (t, t + QUADRO)
            if melhor is None or atual[1] - atual[0] > melhor[1] - melhor[0] + 1e-9:
                melhor = atual
        else:
            atual = None
    return None if melhor is None else (round(melhor[0], 3), round(melhor[1], 3))


def achar_corte(palavras, niveis, desde=0.0):
    """(Corte ou None, problema ou None). `palavras` (do ouvido) e `niveis`
    ([(início do quadro, dB)]) são relativos ao começo da janela, que
    começa em `desde` segundos do áudio."""
    toks = _tokens(palavras)
    nomes = [t for t, _ in toks]
    fechas = [i for i in range(len(nomes) - 2)
              if nomes[i] in ('fecha', 'feche') and nomes[i + 1] == 'os' and nomes[i + 2] == 'olhos']
    ouvido = ' '.join(p.texto for p in palavras[-40:])
    if not fechas:
        return None, f'não ouvi «Fecha os olhos» (o começo da cena da chamada) no fim do áudio; ouvi: «{ouvido}»'
    i = fechas[-1]
    amens = [j for j in range(i) if nomes[j] == 'amem']
    if not amens:
        return None, f'não ouvi «Amém» antes de «Fecha os olhos»; ouvi: «{ouvido}»'
    j = amens[-1]
    p_amem, p_fecha = toks[j][1], toks[i][1]
    fim_do_amem, inicio_do_fecha = desde + p_amem.fim, desde + p_fecha.inicio
    no_meio = [toks[k][1].texto for k in range(j + 1, i)]
    if no_meio:
        return None, (f'entre o «Amém» ({_s(fim_do_amem)} s) e «Fecha os olhos» '
                      f'({_s(inicio_do_fecha)} s) o ouvido ouviu: «{" ".join(dict.fromkeys(no_meio))}» '
                      '— não dá para saber onde está o silêncio; o corte é decisão de gente')
    quieto = achar_silencio(niveis, p_amem.fim - DESLIZE_DO_OUVIDO, p_fecha.inicio + DESLIZE_DO_OUVIDO)
    if quieto is None:
        return None, (f'não achei silêncio no nível do áudio entre o «Amém» ({_s(fim_do_amem)} s) e '
                      f'«Fecha os olhos» ({_s(inicio_do_fecha)} s, tempos do ouvido): a voz e a '
                      'trilha não se separam — o corte é decisão de gente')
    corte = Corte(round(fim_do_amem, 3), round(inicio_do_fecha, 3),
                  round(desde + quieto[0], 3), round(desde + quieto[1], 3))
    if corte.silencio < SILENCIO_MINIMO:
        return None, (f'o silêncio entre o «Amém» e «Fecha os olhos» vai de '
                      f'{_s(corte.inicio_do_silencio)} s a {_s(corte.fim_do_silencio)} s '
                      f'({_s(corte.silencio)} s): menos de 1,0 s. O ouvido pôs o fim do «Amém» em '
                      f'{_s(fim_do_amem)} s e o começo de «Fecha os olhos» em '
                      f'{_s(inicio_do_fecha)} s. O corte é decisão de gente')
    return corte, None


def extrair_wav(fonte, inicio, duracao, destino):
    """O trecho em WAV 16 kHz mono (o que o Whisper ouve e o nível mede)."""
    r = subprocess.run(['ffmpeg', '-y', '-v', 'error', '-ss', f'{inicio:.3f}', '-t', f'{duracao:.3f}',
                        '-i', str(fonte), '-vn', '-ac', '1', '-ar', '16000', '-c:a', 'pcm_s16le',
                        str(destino)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f'o ffmpeg não extraiu o trecho: {r.stderr.strip()[:300]}')
    return destino


def niveis_do_wav(wav, quadro=QUADRO):
    """[(início do quadro em s, dB RMS)] de um WAV mono de 16 bits."""
    with wave.open(str(wav), 'rb') as w:
        taxa = w.getframerate()
        amostras = array('h', w.readframes(w.getnframes()))
    if sys.byteorder == 'big':
        amostras.byteswap()
    passo = max(1, int(round(taxa * quadro)))
    niveis = []
    for k, i in enumerate(range(0, len(amostras) - passo + 1, passo)):
        bloco = amostras[i:i + passo]
        rms = math.sqrt(sum(a * a for a in bloco) / passo) / 32768
        niveis.append((round(k * quadro, 3), 20 * math.log10(max(rms, 1e-7))))
    return niveis


# ---------------------------------------------------------------------------
# 3-5. Codificar, provar, escrever
# ---------------------------------------------------------------------------

def codificar(fonte, corte, destino):
    """AAC-LC mono 48 kbps 44,1 kHz até o corte, descendo no fim, +faststart."""
    inicio_da_descida = corte.segundos - corte.descida
    r = subprocess.run(['ffmpeg', '-y', '-v', 'error', '-i', str(fonte), '-map', '0:a:0', '-vn',
                        '-t', f'{corte.segundos:.3f}',
                        '-af', f'afade=t=out:st={inicio_da_descida:.3f}:d={corte.descida:.3f}',
                        '-ac', '1', '-ar', '44100', '-c:a', 'aac', '-profile:a', 'aac_low',
                        '-b:a', '48k', '-map_metadata', '-1', '-map_chapters', '-1',
                        '-movflags', '+faststart', str(destino)], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f'o ffmpeg não codificou: {r.stderr.strip()[:300]}')


def conferir_prova(texto, lingua='pt'):
    """[problemas] do texto ouvido no fim do pronto. As palavras proibidas
    são procuradas no texto inteiro; o «Amém» no fim, só na FALA: a marca de
    som que o whisper.cpp escreve na música ("[Música]", "(música)", ♪) não
    é palavra (ep 03, 04/12: «… Espírito Santo. Amém. [Música]»). Em
    espanhol, «Amén» e as proibidas de lá."""
    problemas = []
    normal = normalizar(texto)
    amem, escrito, proibidas_da_lingua = (('amen', 'Amén', PROIBIDAS_NO_FIM_ES) if lingua == 'es'
                                          else ('amem', 'Amém', PROIBIDAS_NO_FIM))
    proibidas = sorted({m.group(0) for m in proibidas_da_lingua.finditer(normal)})
    if proibidas:
        problemas.append(f'o fim do arquivo pronto ainda tem: {", ".join(proibidas)}')
    palavras = re.findall(r'[a-z0-9]+', MARCA_DE_SOM.sub(' ', normal))
    if amem not in palavras:
        problemas.append(f'o fim do arquivo pronto não tem «{escrito}»')
    elif palavras[-1] != amem:
        problemas.append(f'o arquivo pronto não termina no «{escrito}» (a última palavra ouvida é '
                         f'«{palavras[-1]}»)')
    return problemas


def sha256_de(arquivo):
    return pt.sha256_de(arquivo)


def entrada_do_indice(ep, arquivo, duracao, tamanho, sha, lingua='pt'):
    return {'id': ep.id, 'n': ep.n, 'titulo': ep.titulo, 'duracaoS': int(round(duracao)),
            'tradicoes': list(ep.tradicoes),
            'arquivo': f'{PASTAS_NO_SERVIDOR[lingua]}{Path(arquivo).name}',
            'bytes': tamanho, 'sha256': sha}


@dataclass
class Preparada:
    arquivo: Path
    duracao: float
    bytes: int
    sha256: str
    corte: Corte
    entrada: dict


def _garantir_gitignore(saida):
    ignorar = Path(saida) / '.gitignore'
    if not ignorar.exists():
        ignorar.write_text('*\n', encoding='utf-8', newline='\n')


def preparar(ep, saida, ouvido, janela=JANELA):
    """Os passos 2 a 5; devolve a Preparada, ou None (já explicou na tela)."""
    saida = Path(saida)
    saida.mkdir(parents=True, exist_ok=True)
    _garantir_gitignore(saida)
    with tempfile.TemporaryDirectory(prefix='preparar-historia-') as tmp:
        desde = max(0.0, ep.duracao - janela)
        wav = extrair_wav(ep.fonte, desde, ep.duracao - desde, Path(tmp) / 'janela.wav')
        print(f'ouvindo os últimos {_s(ep.duracao - desde)} s do áudio (desde {_s(desde)} s; o '
              f'áudio tem {_s(ep.duracao)} s)...', flush=True)
        corte, problema = achar_corte(ouvido.palavras(wav), niveis_do_wav(wav), desde)
        if problema:
            print(f'corte: {problema}')
            print('nada foi escrito.')
            return None
        print(f'corte em {_s(corte.segundos)} s: o silêncio de {_s(corte.inicio_do_silencio)} s a '
              f'{_s(corte.fim_do_silencio)} s ({_s(corte.silencio)} s) entre o «Amém» e «Fecha os '
              f'olhos» (o ouvido os pôs em {_s(corte.fim_do_amem)} s e '
              f'{_s(corte.inicio_do_fecha)} s); a descida começa em '
              f'{_s(corte.segundos - corte.descida)} s ({_s(corte.descida)} s)', flush=True)
        provisorio = saida / f'{ep.id}-preparando.m4a'
        try:
            codificar(ep.fonte, corte, provisorio)
            duracao = sondar_duracao(provisorio)
            formato = sondar_audio(provisorio)
            problemas = []
            if formato != ('aac', 'LC', 1, 44100):
                problemas.append(f'o arquivo pronto saiu {formato}, e não AAC-LC mono 44,1 kHz')
            if abs(duracao - corte.segundos) > FOLGA_DA_DURACAO:
                problemas.append(f'o arquivo pronto tem {_s(duracao)} s, e o corte é em '
                                 f'{_s(corte.segundos)} s')
            texto = ''
            if not problemas:
                inicio = max(0.0, duracao - PROVA)
                fim = extrair_wav(provisorio, inicio, duracao - inicio, Path(tmp) / 'fim.wav')
                print(f'prova: ouvindo os últimos {_s(duracao - inicio)} s do arquivo pronto...',
                      flush=True)
                texto = ouvido.texto(fim)
                problemas = conferir_prova(texto)
            if problemas:
                print('prova do fim REPROVADA — o arquivo pronto foi apagado:')
                for p in problemas:
                    print(f'  - {p}')
                if texto:
                    print(f'  ouvido: «{texto}»')
                provisorio.unlink(missing_ok=True)
                return None
            print(f'prova do fim: ok — ouvido: «{texto}»')
            sha = sha256_de(provisorio)
            final = saida / f'{ep.id}-{sha[:8]}.m4a'
            provisorio.replace(final)
        except BaseException:
            provisorio.unlink(missing_ok=True)
            raise
    tamanho = final.stat().st_size
    return Preparada(final, duracao, tamanho, sha, corte,
                     entrada_do_indice(ep, final, duracao, tamanho, sha))


# ---------------------------------------------------------------------------
# O modo ES: a voz do senhor A + a trilha própria do português
# ---------------------------------------------------------------------------

def _rodar_ffmpeg(args, o_que):
    r = subprocess.run(['ffmpeg', '-y', '-v', 'error', '-nostdin', *args], capture_output=True,
                       text=True, encoding='utf-8', errors='replace')
    if r.returncode != 0:
        raise RuntimeError(f'o ffmpeg não {o_que}: {r.stderr.strip()[:300]}')


def medir_lufs(arquivo):
    """O volume integrado (LUFS, EBU R128) do arquivo inteiro."""
    r = subprocess.run(['ffmpeg', '-hide_banner', '-nostdin', '-i', str(arquivo), '-map', '0:a:0',
                        '-af', 'ebur128', '-f', 'null', '-'], capture_output=True, text=True,
                       encoding='utf-8', errors='replace')
    medidas = re.findall(r'^\s*I:\s*(-?\d+(?:\.\d+)?) LUFS', r.stderr, re.MULTILINE)
    if r.returncode != 0 or not medidas:
        raise RuntimeError(f'o ffmpeg não mediu o volume de {Path(arquivo).name}: '
                           f'{r.stderr.strip()[-200:]}')
    return float(medidas[-1])


def trilha_base(faixas, destino):
    """As faixas em sequência, cada uma entrando em 2 s e saindo em 3 s, num
    WAV 48 kHz estéreo (depois entra em laço) — como o motor do vídeo."""
    entradas, filtro = [], ''
    for i, faixa in enumerate(faixas):
        entradas += ['-i', str(faixa)]
        filtro += (f'[{i}:a]aresample=48000,aformat=channel_layouts=stereo,afade=t=in:d=2,'
                   f'afade=t=out:st={max(0.0, sondar_duracao(faixa) - 3):.2f}:d=3[m{i}];')
    filtro += ''.join(f'[m{i}]' for i in range(len(faixas))) + f'concat=n={len(faixas)}:v=0:a=1[t]'
    _rodar_ffmpeg([*entradas, '-filter_complex', filtro, '-map', '[t]', '-c:a', 'pcm_s16le',
                   str(destino)], 'montou a trilha')
    return destino


def mixar_es(ep, base, ganho_db, destino):
    """A voz (com o ganho fixo que a leva a VOZ_LUFS) sobre a trilha em laço
    a `ep.volume`, tudo a -14 LUFS como o motor; a trilha segue CAUDA_ES
    depois da voz e a saída desce nos últimos DESCIDA segundos."""
    total = ep.duracao + CAUDA_ES
    filtro = (f'[0:a]aresample=48000,aformat=channel_layouts=stereo,volume={ganho_db:.2f}dB,'
              f'apad=whole_dur={total:.3f}[v];'
              f'[1:a]atrim=0:{total:.3f},volume={ep.volume},afade=t=in:d={ENTRADA_DA_TRILHA}[t];'
              f'[v][t]amix=inputs=2:normalize=0:duration=first,atrim=0:{total:.3f},'
              f'loudnorm=I={MIX_LUFS}:TP=-1.5:LRA=11,aresample=48000,'
              f'afade=t=out:st={total - DESCIDA:.3f}:d={DESCIDA}[a]')
    _rodar_ffmpeg(['-i', str(ep.fonte), '-stream_loop', '-1', '-i', str(base), '-filter_complex', filtro,
                   '-map', '[a]', '-t', f'{total:.3f}', '-ac', '1', '-ar', '44100', '-c:a', 'aac',
                   '-profile:a', 'aac_low', '-b:a', '48k', '-map_metadata', '-1', '-map_chapters', '-1',
                   '-movflags', '+faststart', str(destino)], 'mixou')
    return total


def preparar_es(ep, saida, ouvido):
    """Os passos 2 a 4 do modo ES; devolve a Preparada, ou None (já explicou
    na tela)."""
    saida = Path(saida)
    saida.mkdir(parents=True, exist_ok=True)
    _garantir_gitignore(saida)
    with tempfile.TemporaryDirectory(prefix='preparar-historia-es-') as tmp:
        voz = medir_lufs(ep.fonte)
        ganho = VOZ_LUFS - voz
        print(f'voz: {_s(ep.duracao)} s a {voz:.1f} LUFS; ganho de {ganho:+.1f} dB para os '
              f'{VOZ_LUFS} LUFS da voz do português', flush=True)
        print(f'trilha: {", ".join(f.name for f in ep.faixas)} em laço, a {ep.volume}', flush=True)
        base = trilha_base(ep.faixas, Path(tmp) / 'trilha.wav')
        provisorio = saida / f'{ep.id}-preparando.m4a'
        try:
            total = mixar_es(ep, base, ganho, provisorio)
            duracao = sondar_duracao(provisorio)
            formato = sondar_audio(provisorio)
            nivel = medir_lufs(provisorio)
            problemas = []
            if formato != ('aac', 'LC', 1, 44100):
                problemas.append(f'o arquivo pronto saiu {formato}, e não AAC-LC mono 44,1 kHz')
            if abs(duracao - total) > FOLGA_DA_DURACAO:
                problemas.append(f'o arquivo pronto tem {_s(duracao)} s, e a voz mais a cauda dão '
                                 f'{_s(total)} s')
            if abs(nivel - MIX_LUFS) > FOLGA_DO_NIVEL:
                problemas.append(f'o arquivo pronto saiu a {nivel:.1f} LUFS, a mais de '
                                 f'{FOLGA_DO_NIVEL:.0f} LU dos {MIX_LUFS:.0f} do português')
            texto = ''
            if not problemas:
                inicio = max(0.0, duracao - PROVA)
                fim = extrair_wav(provisorio, inicio, duracao - inicio, Path(tmp) / 'fim.wav')
                print(f'prova: ouvindo os últimos {_s(duracao - inicio)} s do arquivo pronto...',
                      flush=True)
                texto = ouvido.texto(fim)
                problemas = conferir_prova(texto, 'es')
            if problemas:
                print('prova do fim REPROVADA — o arquivo pronto foi apagado:')
                for p in problemas:
                    print(f'  - {p}')
                if texto:
                    print(f'  ouvido: «{texto}»')
                provisorio.unlink(missing_ok=True)
                return None
            print(f'nível: {nivel:.1f} LUFS; prova do fim: ok — ouvido: «{texto}»')
            sha = sha256_de(provisorio)
            final = saida / f'{ep.id}-{sha[:8]}.m4a'
            provisorio.replace(final)
        except BaseException:
            provisorio.unlink(missing_ok=True)
            raise
    tamanho = final.stat().st_size
    return Preparada(final, duracao, tamanho, sha, None,
                     entrada_do_indice(ep, final, duracao, tamanho, sha, 'es'))


class OuvidoWhisper:
    """O Whisper local de conferir_stt.py (whisper.cpp, modelos ggml do cache
    do HyperFrames), um processo, poucas threads."""

    def __init__(self, modelo=None, threads=THREADS, lingua='pt'):
        import conferir_stt  # noqa: PLC0415 — só no caminho real
        self._whisper = conferir_stt.Whisper()
        self.nome = modelo or conferir_stt.WHISPER_FINO
        self.threads = threads
        self.lingua = lingua

    def _transcrever(self, wav, **params):
        # Os parâmetros do pywhispercpp ficam no modelo entre chamadas: os
        # dois usos dizem os seus, sempre.
        return self._whisper.modelo(self.nome).transcribe(str(wav), language=self.lingua,
                                                          n_threads=self.threads, **params)

    def palavras(self, wav):
        segmentos = self._transcrever(wav, token_timestamps=True, max_len=1, split_on_word=True)
        return [Palavra(s.t0 / 100, s.t1 / 100, s.text.strip()) for s in segmentos
                if s.text.strip()]

    def texto(self, wav):
        segmentos = self._transcrever(wav, token_timestamps=False, max_len=0, split_on_word=False)
        return ' '.join(s.text.strip() for s in segmentos if s.text.strip())


# ---------------------------------------------------------------------------
# 6. O índice e a publicação
# ---------------------------------------------------------------------------

def _inteiro(valor):
    return isinstance(valor, int) and not isinstance(valor, bool)


def conferir_indice(indice, lingua='pt'):
    """[problemas] do índice inteiro pelas regras do app (Task 5) — e o id
    que casa com o n (h<NN>). Cada língua tem a sua pasta de áudios."""
    pasta = PASTAS_NO_SERVIDOR[lingua]
    if not isinstance(indice, dict):
        return ['o índice não é um objeto JSON']
    problemas = []
    if indice.get('versao') != 1:
        problemas.append(f'versao: tem de ser 1 (é {indice.get("versao")!r})')
    audios = indice.get('audios')
    if not isinstance(audios, str) or not audios.startswith('https://') or not audios.endswith('/') \
            or len(audios) <= len('https://'):
        problemas.append(f'audios: uma URL https terminada em / (é {audios!r})')
    elif urlsplit(audios).hostname != HOST_DOS_AUDIOS:
        problemas.append(f'audios: o host tem de ser {HOST_DOS_AUDIOS}, o único que o app '
                         f'aceita (é {audios!r})')
    historias = indice.get('historias')
    if not isinstance(historias, list):
        return problemas + ['historias: tem de ser uma lista']
    vistos = set()
    for k, h in enumerate(historias, 1):
        rotulo = f'história {k}'
        if not isinstance(h, dict):
            problemas.append(f'{rotulo}: não é um objeto')
            continue
        id_ = h.get('id')
        rotulo = f'história {k} ({id_})'
        if not isinstance(id_, str) or not _ID.fullmatch(id_):
            problemas.append(f'{rotulo}: id fora do formato h<NN>')
        elif id_ in vistos:
            problemas.append(f'{rotulo}: id repetido')
        vistos.add(id_)
        n = h.get('n')
        if not _inteiro(n) or n < 1:
            problemas.append(f'{rotulo}: n tem de ser inteiro ≥ 1')
        elif isinstance(id_, str) and id_ != f'h{n:02d}':
            problemas.append(f'{rotulo}: o id não casa com o n ({n})')
        if not isinstance(h.get('titulo'), str) or not h['titulo'].strip():
            problemas.append(f'{rotulo}: titulo vazio')
        if not _inteiro(h.get('duracaoS')) or h['duracaoS'] <= 0:
            problemas.append(f'{rotulo}: duracaoS tem de ser inteiro > 0')
        tradicoes = h.get('tradicoes')
        if not isinstance(tradicoes, list) or not tradicoes or \
                any(t not in TRADICOES for t in tradicoes):
            problemas.append(f'{rotulo}: tradicoes não vazia, só {" e ".join(TRADICOES)}')
        arquivo = h.get('arquivo')
        if not isinstance(arquivo, str) or not arquivo.startswith(pasta) or \
                not arquivo.endswith('.m4a') or '..' in arquivo:
            problemas.append(f'{rotulo}: arquivo tem de começar por {pasta}, terminar em .m4a '
                             f'e não ter .. (é {arquivo!r})')
        if not _inteiro(h.get('bytes')) or h['bytes'] <= 0:
            problemas.append(f'{rotulo}: bytes tem de ser inteiro > 0')
        if not isinstance(h.get('sha256'), str) or not _SHA256.fullmatch(h['sha256']):
            problemas.append(f'{rotulo}: sha256 tem de ter 64 hex minúsculos')
    return problemas


def indice_com(antes, entrada, audios=None):
    """O índice final: `entrada` no lugar da história de mesmo id, as outras
    como estavam, em ordem de n decrescente. A base: --audios-base, senão a
    do índice existente, senão a padrão."""
    base = audios or (antes or {}).get('audios') or AUDIOS_PADRAO
    if not base.endswith('/'):
        base += '/'
    outras = [h for h in (antes or {}).get('historias') or []
              if not (isinstance(h, dict) and h.get('id') == entrada['id'])]

    def chave(h):
        n = h.get('n') if isinstance(h, dict) else None
        return -n if _inteiro(n) else 0

    return {'versao': 1, 'audios': base, 'historias': sorted(outras + [entrada], key=chave)}


def ler_indice_de_historias(midia, lingua='pt'):
    """(o índice existente ou None, [problemas])."""
    caminho = Path(midia) / INDICES[lingua]
    if not caminho.exists():
        return None, []
    try:
        return json.loads(caminho.read_text(encoding='utf-8')), []
    except (OSError, ValueError) as e:
        return None, [f'{INDICES[lingua].as_posix()} não é um JSON legível ({type(e).__name__}): '
                      'conserte à mão antes de publicar']


def subir(cliente, arquivo, chave, tamanho, sha):
    """Sobe à chave AUSENTE, com o sha256 nos metadados, e confere depois.
    Com este conteúdo lá: já estava. Com outro: Recusa (nada é sobrescrito
    nem apagado)."""
    estado = pt._estado_no_r2(cliente, chave)
    if estado == (tamanho, sha):
        return JA_ESTAVA
    if estado is not None:
        raise Recusa(f'{chave} já existe no R2 com outro conteúdo ({_milhar(estado[0] or 0)} '
                     f'bytes, sha256 {estado[1] or "sem registro"}): nada foi sobrescrito nem '
                     'apagado, e o índice não mudou')
    cliente.upload_file(str(arquivo), pt.BALDE, chave,
                        ExtraArgs={'ContentType': 'audio/mp4', 'Metadata': {'sha256': sha}})
    if pt._estado_no_r2(cliente, chave) != (tamanho, sha):
        raise RuntimeError(f'{chave}: depois do envio, o R2 não mostra o mesmo tamanho e sha256')
    return NOVO


def publicar(midia, preparada, args, chaves, criar_cliente, consultar, simular, lingua='pt'):
    """O passo 6 (na rodada real, com a trava já tomada). Devolve o código."""
    indice = INDICES[lingua]
    antes, problemas = ler_indice_de_historias(midia, lingua)
    final = None
    if not problemas:
        final = indice_com(antes, preparada.entrada, args.audios_base)
        problemas = conferir_indice(final, lingua)
    if problemas:
        print(f'índice: {len(problemas)} problema(s) — nada foi enviado nem escrito:')
        for p in problemas:
            print(f'  - {p}')
        return 1
    chave = preparada.entrada['arquivo']
    url = final['audios'] + chave
    if simular:
        ja = any(isinstance(h, dict) and h.get('arquivo') == chave
                 for h in (antes or {}).get('historias') or [])
        print(f'R2 (simulado, nada sobe): {chave} — {"já estava no índice" if ja else "subiria"}')
    else:
        try:
            estado = subir(criar_cliente(chaves), preparada.arquivo, chave, preparada.bytes,
                           preparada.sha256)
        except Recusa as e:
            print(f'R2: {e}')
            return 1
        except Exception as e:  # noqa: BLE001 — erro do R2: limpo, nunca cru
            print(f'R2: {pt.descrever_erro(e, chaves)} — o índice não mudou')
            return 1
        print(f'R2: {chave} — {estado}')
        try:
            tamanho = consultar(url)
        except Exception as e:  # noqa: BLE001
            print(pt.limpar_mensagem(f'URL pública {url}: {pt.descrever_erro(e, chaves)} — o '
                                     'índice não mudou', chaves))
            return 1
        if tamanho != preparada.bytes:
            dado = 'nenhum' if tamanho is None else _milhar(tamanho)
            print(pt.limpar_mensagem(f'URL pública {url}: o HEAD deu Content-Length {dado}, e o '
                                     f'arquivo tem {_milhar(preparada.bytes)} bytes — o índice '
                                     'não mudou', chaves))
            return 1
        print(f'URL pública: ok ({_milhar(tamanho)} bytes)')
    pt.escrever_json(Path(midia) / indice, final)
    print(f'índice escrito: {Path(midia) / indice} ({len(final["historias"])} história(s))')
    if not simular:
        print(f'falta: o commit por caminho (git add -- {indice.as_posix()} && git commit -- '
              f'{indice.as_posix()}) e o push — só com o "pode" do Gregory')
    return 0


def conferir_o_caminho_real(args, ler_chaves, criar_cliente):
    """(chaves, [problemas]) do que o --publicar precisa, antes de ouvir."""
    problemas, chaves = [], None
    try:
        chaves = ler_chaves(args.r2)
    except OSError:
        problemas.append(f'arquivo de chaves do R2 não encontrado: {args.r2} (--r2)')
    except ValueError as e:
        problemas.append(str(e))
    if criar_cliente is pt.criar_cliente_r2:
        try:
            import boto3  # noqa: F401, PLC0415
        except ImportError:
            problemas.append('o boto3 não está instalado (pip install boto3)')
    return chaves, problemas


# ---------------------------------------------------------------------------

def _argumentos(argv):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('episodio', help='a pasta do episódio ("NN - <título>")')
    ap.add_argument('--n', type=int, help='o número (padrão: o do nome da pasta)')
    ap.add_argument('--titulo', help='o título (padrão: o do nome da pasta)')
    ap.add_argument('--tradicoes', default='catolico',
                    help='separadas por vírgula (padrão: catolico)')
    ap.add_argument('--publicar', action='store_true',
                    help='sobe ao R2 e escreve historias/indice.json — SÓ com o "pode" do Gregory')
    ap.add_argument('--simular', action='store_true',
                    help='o --publicar sem o R2, com --midia numa pasta temporária')
    ap.add_argument('--midia', help='raiz de mídia (padrão: este repositório; com --simular, '
                                    'obrigatória e temporária)')
    ap.add_argument('--r2', default=str(pt.CHAVES_R2_PADRAO), help='o arquivo das chaves do R2')
    ap.add_argument('--audios-base', help=f'a base "audios" do índice (padrão: a do índice '
                                          f'existente, senão {AUDIOS_PADRAO}; só no host {HOST_DOS_AUDIOS})')
    ap.add_argument('--es', metavar='NARRACAO',
                    help='o modo ES: a narração do Kaggle (só a voz do senhor A, FLAC ou WAV); a '
                         'trilha é a própria do português')
    ap.add_argument('--musicas', default=str(MUSICAS_PADRAO),
                    help='modo ES: a pasta das faixas próprias (propria-*.mp3)')
    ap.add_argument('--saida', help='onde fica o .m4a preparado (padrão: ferramentas/historias/'
                                    'preparadas; no modo ES, a pasta es/ dentro dela)')
    ap.add_argument('--janela', type=float, default=JANELA,
                    help='os últimos segundos ouvidos para achar o corte (padrão: 240)')
    ap.add_argument('--modelo', help='o modelo do Whisper (padrão: medium)')
    ap.add_argument('--threads', type=int, default=THREADS,
                    help=f'threads do Whisper (padrão: {THREADS})')
    return ap.parse_args(argv)


def main(argv=None, ouvido=None, ler_chaves=None, criar_cliente=None, consultar=None):
    pt._console_tolerante()
    args = _argumentos(argv)
    if args.simular and args.publicar:
        sys.exit('--simular e --publicar: escolha um')
    # Antes de tudo: a simulação nunca escreve num repositório.
    if args.simular:
        pt.conferir_raiz_da_simulacao(args.midia)
    ler_chaves = ler_chaves or pt.ler_chaves_r2
    criar_cliente = criar_cliente or pt.criar_cliente_r2
    consultar = consultar or pt.consultar_url_publica
    midia = Path(args.midia).absolute() if args.midia else RAIZ
    if not args.publicar:
        return _rodar(args, midia, ouvido, None, ler_chaves, criar_cliente, consultar)
    # A rodada real: uma publicação por vez nesta raiz de mídia, a mesma
    # trava de publicar_temporada.py, tomada antes de tudo e solta no fim.
    trava = None
    try:
        trava, recusa = pt.tomar_trava(midia)
        if trava is None:
            print(f'trava: {recusa}')
            return 1
        return _rodar(args, midia, ouvido, trava, ler_chaves, criar_cliente, consultar)
    finally:
        if trava is not None:
            pt.soltar_trava(trava)


def _rodar(args, midia, ouvido, trava, ler_chaves, criar_cliente, consultar):
    tradicoes = tuple(t.strip() for t in args.tradicoes.split(',') if t.strip())
    lingua = 'es' if args.es else 'pt'
    saida = Path(args.saida) if args.saida else (SAIDA_PADRAO / 'es' if args.es else SAIDA_PADRAO)
    if args.es:
        ep, problemas = conferir_episodio_es(Path(args.episodio), args.es, args.musicas, args.n,
                                             args.titulo, tradicoes)
    else:
        ep, problemas = conferir_episodio(Path(args.episodio), args.n, args.titulo, tradicoes)
    chaves = None
    if args.publicar:
        chaves, p = conferir_o_caminho_real(args, ler_chaves, criar_cliente)
        problemas += p
    if args.publicar or args.simular:
        problemas += ler_indice_de_historias(midia, lingua)[1]
    if problemas:
        print(f'conferência: {len(problemas)} problema(s) — nada foi ouvido nem escrito:')
        for p in problemas:
            print(f'  - {p}')
        return 1
    print(f'conferência ok: {ep.id} «{ep.titulo}», {_s(ep.duracao)} s, {", ".join(ep.tradicoes)}')
    if ouvido is None:
        ouvido = OuvidoWhisper(args.modelo, args.threads, lingua)
    if args.es:
        preparada = preparar_es(ep, saida, ouvido)
    else:
        preparada = preparar(ep, saida, ouvido, args.janela)
    if preparada is None:
        return 1
    print(f'pronto: {preparada.arquivo} ({_milhar(preparada.bytes)} bytes, '
          f'{_s(preparada.duracao)} s)')
    print('a linha do índice:')
    print(json.dumps(preparada.entrada, ensure_ascii=False))
    if not (args.publicar or args.simular):
        print('sem --publicar: nada foi enviado ao R2 e o índice não mudou (publicar só com o '
              '"pode" do Gregory)')
        return 0
    return publicar(midia, preparada, args, chaves, criar_cliente, consultar, args.simular, lingua)


if __name__ == '__main__':
    sys.exit(main())
