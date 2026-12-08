#!/usr/bin/env python3
"""Publica uma temporada da novela "A Palavra em Capítulos" (versão 5 do app,
D1-D12 da spec de 19/10/2026) a partir da ENTREGA do chat da novela.

A entrega é uma pasta (formato fechado com o chat da novela):
  temporada.json   {id, titulo, inicio, versoes?, capitulos: [{n, data,
                    titulo, gancho, referenciaBiblica, versiculo, reflexao,
                    oracao, duracaoS}]}
  NN-catolico.mp4, NN-evangelico.mp4   os dois vídeos de cada capítulo —
                   ou só um deles, quando "versoes" é ["catolico"] ou
                   ["evangelico"]: nas novelas um vídeo (a voz do Bispo)
                   serve às duas tradições (Ruling 23, Gregory 22/10);
                   "versoes" ausente = as duas
  NN.webp          a capa (1080x1350)
  NN.srt           a legenda (opcional)
com NN de 2 dígitos (01, 02...). Outros arquivos da pasta (um LEIA, notas)
são ignorados.

1. CONFERE tudo antes de escrever qualquer coisa; ao falhar, lista TODOS os
   problemas e sai com 1:
   - id `t<número>`; capítulos numerados de 1 a N em ordem; datas que
     existem e consecutivas a partir de `inicio`; duracaoS inteiro;
   - vídeos: os dois de cada capítulo — ou só o da versão de "versoes",
     e aí o da outra versão sobrando na pasta é recusado (não se publica
     um vídeo por engano) —, h264 yuv420p (o 4:2:0 de 8 bits que todo
     Android toca; o yuvj420p, o mesmo com a faixa cheia de cor, passa
     com um AVISO que sugere exportar em yuv420p; 10 bits, 4:2:2 e 4:4:4
     são erro), 720x1280, até 25 MB (D4), a duração a 2 s de
     duracaoS e, com as duas versões, uma a 0,5 s da outra (no limite
     passa) e as duas diferentes — o mesmo sha256 nas duas é entrega
     trocada (o bispo na católica, o pastor na evangélica);
   - capa WebP 1080x1350;
   - legenda: SRT que o parser do app lê inteiro, UMA linha por fala, até
     42 caracteres (cabe inteira com a letra no máximo, Ruling 9), cada fala
     com pelo menos 1,5 s, dentro da duração do vídeo e sem sobrepor a
     anterior. A fala com mais de 42 caracteres é DIVIDIDA em pedaços de
     até 42 (entre palavras, de preferência depois de pontuação), com a
     duração repartida na proporção dos caracteres e cada pedaço com pelo
     menos 1,5 s — sai como AVISO (fala, pedaços e tempos), e o SRT que vai
     para novela/ é o dividido (o da entrega não muda). A fala que dura
     menos do que precisa (1,5 s; ou k × 1,5 s, quando vai ser dividida
     em k pedaços) é ESTENDIDA até isso quando há espaço — para a frente
     até a fala seguinte ou o fim do vídeo, para trás no vazio depois da
     anterior, ou encurtando a anterior no que ela tem acima do mínimo
     dela —, também como AVISO; sem espaço, é erro como antes;
   - textos: versículo até 180 caracteres, reflexão de 40 a 100 palavras
     e no máximo 2 travessões (as réguas do lint do app, contadas do mesmo
     jeito: no texto aparado, como o app o lê), oração terminando em
     "Amém.", referência "Livro C,V" ou "Livro C,V-V" (a palavra final é do
     lint, que roda no fim);
   - índice: o novela/temporadas.json FINAL — as temporadas que já estavam,
     com esta no lugar da versão anterior dela (o mesmo id) — passa pelas
     regras do app, que o recusa inteiro por qualquer uma: base terminada
     em /, ids únicos, fim = início + capítulos − 1 e nenhuma sobreposição
     de datas (nem entre as que já estavam); e a temporada em curso HOJE
     segundo o índice do último commit tem de continuar citada, com o
     novela/<id>.json dela na raiz (o índice que sai do manifesto apaga a
     novela de todo aparelho no meio da temporada);
   - no caminho real, também as ferramentas: as chaves do R2, o boto3, o
     dart, as ferramentas do app e as da voz na raiz de mídia.

2. ESCREVE (tudo conferido):
   - R2 (balde manhadefe-video, as chaves com o --r2-prefixo): NUNCA
     sobrescreve um objeto com outro conteúdo, com ou sem opção, e nunca
     apaga nada. A chave de cada vídeo sai só de consultas (HEAD): a que o
     novela/<t>.json já publicado dá, se o objeto lá é este (já estava);
     senão a fixa video/<t>/<NN>-<tradicao>.mp4 — ausente, sobe (novo);
     com este conteúdo, já estava; com OUTRO sha256 (trocado), a
     publicação recusa antes de subir ou escrever qualquer coisa, listando
     chave, capítulo e data — e, quando nenhum novela/<t>.json (nem o da
     pasta, nem o do último commit dela) aponta o vídeo, explica que o
     objeto é provavelmente sobra de uma rodada interrompida, que nenhum
     aparelho o usa e que --substituir-videos é seguro (nem a sobra é
     sobrescrita). Com --substituir-videos, o trocado sobe na
     chave versionada video/<t>/<NN>-<tradicao>-<sha8>.mp4 (sha8 = os 8
     primeiros hex do sha256) e o objeto velho fica: o aparelho com o JSON
     velho baixa o velho, o com o novo baixa o novo, sem janela. O sha256
     vai nos metadados e o que sobe é conferido depois. Vem PRIMEIRO: se o
     envio falhar, nenhum JSON local aponta para um vídeo que não está lá.
     Uma publicação real por vez: a trava <midia>/.publicando.trava (criada
     com O_EXCL, com a data/hora e o PID) vem antes de qualquer conferência,
     HEAD ou envio e sai no fim, também na falha; presente, a publicação
     recusa na hora — se nenhuma estiver rodando, apague o arquivo. O HEAD
     de logo antes de cada envio só estreita a janela; quem impede a
     corrida é a trava (que vale para a mesma --midia: duas raízes de mídia
     diferentes publicando o mesmo prefixo ao mesmo tempo não se veem);
   - a URL pública: cada vídeo (o que subiu e o que já estava) por um HEAD
     em <base><chave>, a URL que o app vai pedir — o Content-Length tem de
     ser o tamanho do arquivo, senão para antes de escrever. Em produção
     (sem --r2-prefixo), a base com "teste/" é recusada e a *.r2.dev só
     avisa (é a base real até o domínio próprio entrar);
   - <midia>/novela/<t>.json: a temporada no formato do app (Temporada.fromJson
     em lib/content/novela.dart) — por capítulo, `id` <t>c<n>, `capa`,
     `legenda` (só com SRT) e `video` com arquivo (a chave escolhida
     acima), bytes e sha256; com uma versão só, as DUAS tradições apontam
     para o mesmo arquivo (o app aceita o vídeo compartilhado, NV-1);
   - capas em <midia>/imagens/<t>c<n>.webp, legendas em
     <midia>/novela/<t>c<n>.srt (sem o BOM, se vier com um); as sobras de
     uma versão anterior da MESMA temporada (capítulo que sumiu, legenda
     que saiu) são apagadas;
   - <midia>/novela/temporadas.json: {versao, videos, temporadas}, em ordem
     de início, as outras mantidas. A base `videos` vem de --videos-base,
     senão do índice existente, senão da "Public Development URL" do
     arquivo de chaves (+ --r2-prefixo), sempre terminando em /;
   - o manifesto (gerar_manifesto.dart), conferido: tem de listar os
     arquivos da temporada (um app anterior à Task 7 não conhece novela/ e
     a temporada não chegaria a ninguém); e o lint (lint_conteudo.dart, 0
     erros, senão sai com 1). Os dois rodam ANTES da voz — o lint é a
     palavra final sobre os textos, e um texto que ele recusa não gasta um
     crédito de voz (a narração ausente é só pendência da regra 2) — e DE
     NOVO depois dela, com a voz dentro;
   - a voz dos cartões dos dias de capítulo (sem --sem-voz), SÓ o que
     mudou: texto_narrado.dart --temporadas dá o texto de cada narração;
     ao lado de cada .m4a fica o registro <arquivo>.origem (sha256 do
     texto narrado, motor, voz e os ajustes dela — velocidade,
     estabilidade...), e só a narração sem registro ou com registro
     diferente passa pelo narrar.py (--refazer gera tudo); um
     narrar.py que falha numa narração ainda registra as que o
     narrar.log.jsonl diz que ficaram prontas nesta rodada. O
     conferir_stt.py --stt whisper roda só no que foi gerado agora ou que
     o stt.log.jsonl ainda não aprovou com estes bytes. Reprovado, para e
     lista SÓ os ids reprovados e manda rodar a publicação de novo, que
     gera só esses (o último registro deles no stt.log.jsonl reprova); o
     que alguém ouviu e aceitou à mão em ferramentas/narracao/
     stt-aceitos.txt conta como aprovado e não é gerado de novo. Rodar
     duas vezes a mesma publicação não gera nenhum .m4a novo e deixa o
     manifesto igual. Os dois .py rodam a cópia de DENTRO de --midia: eles
     gravam na raiz do repositório em que estão. Os .origem vão no commit
     junto dos .m4a.
   Parar DEPOIS de escrever (a voz reprovada, o manifesto, o lint — e
   também um Ctrl+C ou uma exceção imprevista, que seguem subindo depois
   do bloco) lista o que esta rodada escreveu e removeu, diz em destaque
   "NÃO rode o gerar_manifesto nem faça commit" e dá os comandos exatos
   para desfazer: git checkout -- <os versionados> e git clean -f -- <os
   novos>. Nada vai para quarentena.
   No fim, o resumo. NUNCA faz commit nem push: commit por caminho, e o
   push só com o OK do Gregory.

--sabor es (Task 18 do plano de 30/11): a temporada do app em ESPANHOL
(Mañana de Fe, só católico). A pasta es/ vem de UM lugar (ESPANHOL.pasta):
  - escreve <midia>/es/novela/<t>.json, es/novela/temporadas.json, as capas
    em es/imagens/<t>c<n>.webp e as legendas em es/novela/<t>c<n>.srt, com
    os caminhos que o app em espanhol cita: no índice, "arquivo":
    "es/novela/<t>.json"; no capítulo, "capa":
    "assets/images/es/cartoes/<t>c<n>.webp" e "legenda":
    "es/novela/<t>c<n>.srt"; o "video" das duas tradições aponta o MESMO
    video/<t>/<NN>-catolico.mp4 (sem es/: o es/ está na base). Nada fora de
    es/ e do manifesto-es.json muda — nem o manifesto.json, nem novela/;
  - no R2, os vídeos sobem em <--r2-prefixo>es/video/<t>/... — nenhuma
    chave do português é consultada nem enviada; as regras de sempre (nunca
    sobrescrever, --substituir-videos na chave versionada, a trava, o HEAD
    pela URL pública) valem iguais;
  - a base "videos": --videos-base, senão a do índice espanhol, senão a do
    índice do português + es/, senão a Public Development URL + prefixo +
    es/; termina no prefixo do R2 do espanhol (es/), e igual à do português
    é recusada;
  - a entrega: "versoes" exatamente ["catolico"] (o app em espanhol é só
    católico: um vídeo por capítulo); a oração termina em "Amén."; o
    versículo até 173 caracteres e a reflexão de 40 a 110 palavras (o lint
    do espanhol, Ruling 45); o «?» e o «!» com o «¿» e o «¡» que os abrem;
    o resto, as réguas de sempre. --inicio AAAA-MM-DD (só com --sabor es)
    refaz o inicio e as datas dos capítulos, consecutivas, sem mexer na
    pasta da entrega;
  - a voz dos capítulos NÃO é gerada aqui (nem texto_narrado.dart, nem
    narrar.py, nem conferir_stt.py; --motor e --refazer são erro de uso):
    o resumo lista as es/narracao/catolico/<t>c<n>.m4a que faltam e dá o
    comando do texto delas (narracao_es.py --temporadas, no app);
  - o manifesto e o lint são os do espanhol (gerar_manifesto.dart --sabor=es
    e lint_conteudo.dart --sabor=es --manifesto=<midia>/manifesto-es.json),
    e as guardas do índice leem es/novela/temporadas.json (a temporada do
    português em curso não conta).

--simular: exige --midia numa pasta temporária — nunca o repositório real,
o repositório do app ou qualquer pasta com .git (ela ou uma acima dela);
escreve os JSONs, as capas e as legendas nela; não sobe ao R2, não gera
voz, não roda o Dart e nunca lê o arquivo de chaves (sem --videos-base e
sem índice, a base é o marcador "<Public Development URL>/" + prefixo) —
imprime o que faria. O estado do R2 (novo, já estava, trocado) sai do
novela/<t>.json publicado na pasta, sem consultar o balde.

As chaves do R2 são lidas do arquivo (--r2) pelos rótulos ("Access Key ID",
"Secret Access Key", a URL https://<conta>.r2.cloudflarestorage.com e a
"Public Development URL") e só usadas dentro do processo: nunca impressas
nem gravadas. Erro do R2, do botocore ou da rede nunca vai cru à tela:
passa por descrever_erro — o tipo (o Error.Code, num ClientError) e a
mensagem limpa por limpar_mensagem (o endpoint, o host dele, o id da conta
e as chaves viram "<endpoint do R2>", "<conta>" e "<chave>").

Uso:
  python ferramentas/publicar_temporada.py "<entrega>" --simular --midia <pasta temporária>
  python ferramentas/publicar_temporada.py "<entrega>" --motor microsoft
  python ferramentas/publicar_temporada.py "<entrega>" --midia <cópia do repo> --r2-prefixo teste/midia/ --motor microsoft
  python ferramentas/publicar_temporada.py "<entrega>" --motor microsoft --substituir-videos   # vídeo já publicado trocado
  python ferramentas/publicar_temporada.py "<entrega>" --sabor es --simular --midia <pasta temporária>
  python ferramentas/publicar_temporada.py "<entrega>" --sabor es [--inicio AAAA-MM-DD]   # o app em espanhol
"""
import argparse
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import unicodedata
import urllib.request
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from urllib.parse import urlparse

RAIZ = Path(__file__).resolve().parents[1]
# A raiz de mídia padrão é este repositório; --simular nunca a aceita.
MIDIA_PADRAO = RAIZ
# O repo do app: a pasta-irmã deste, ou onde MANHA_DE_FE_APP apontar.
APP_PADRAO = (Path(os.environ['MANHA_DE_FE_APP']) if os.environ.get('MANHA_DE_FE_APP')
              else RAIZ.parent / 'manha-de-fe-app')
CHAVES_R2_PADRAO = Path('C:/Users/robot/OneDrive/Área de Trabalho/NUVEM GREGORY/'
                        'Cloudflare R2/R2.txt')
# O repositório do app do Gregory, onde quer que este script esteja: rodando
# de uma CÓPIA do repo de mídia, a pasta-irmã (APP_PADRAO) não é ele, e a
# trava do --simular tem de reconhecê-lo mesmo assim.
REPOSITORIO_DO_APP = Path('C:/Users/robot/dev/manha-de-fe-app')
# A base dos vídeos na simulação, que nunca lê o arquivo de chaves: a rodada
# real põe aqui a "Public Development URL" do R2.
MARCADOR_DA_URL_PUBLICA = '<Public Development URL>'
DART_PADRAO = Path('C:/Users/robot/flutter-sdk/bin') / ('dart.bat' if os.name == 'nt' else 'dart')
BALDE = 'manhadefe-video'
MOTORES = ('elevenlabs', 'microsoft')
TRADICOES = ('catolico', 'evangelico')

# As réguas da entrega.
LIMITE_DE_BYTES = 25 * 1024 * 1024          # D4: vídeo até 25 MB
TAMANHO_DO_VIDEO = (720, 1280)
PIX_FMT_DO_VIDEO = 'yuv420p'
# R8-M: o mesmo 4:2:0 de 8 bits, só com a faixa cheia de cor (comum em
# exportação de imagem/IA) — toca nos Android: passa, com um AVISO.
PIX_FMT_FAIXA_CHEIA = 'yuvj420p'
EXPORTAR_EM_YUV420P = 'exporte em yuv420p: -vf scale=out_range=tv -pix_fmt yuv420p'
TAMANHO_DA_CAPA = (1080, 1350)
FOLGA_DA_DURACAO = 2.0                       # vídeo x duracaoS
FOLGA_ENTRE_VERSOES = 0.5                    # católico x evangélico
MAXIMO_DE_CARACTERES_DA_FALA = 42            # Ruling 9
MINIMO_DE_MS_DA_FALA = 1500
# As do lint do app (tool/lint_conteudo.dart, regras 7, 10 e 13).
MAXIMO_DE_CARACTERES_DO_VERSICULO = 180
PALAVRAS_DA_REFLEXAO = (40, 100)
MAXIMO_DE_TRAVESSOES = 2

CAMPOS_DE_TEXTO = ('titulo', 'gancho', 'referenciaBiblica', 'versiculo', 'reflexao', 'oracao')
# re.ASCII: o \d do Dart (regex de JavaScript) \u00e9 s\u00f3 0-9; o do Python aceitaria
# d\u00edgitos de outras escritas que o app recusa.
ID_DE_TEMPORADA = re.compile(r't\d+', re.ASCII)
_DATA = re.compile(r'\d{4}-\d{2}-\d{2}', re.ASCII)
_ESPACOS = re.compile(r'\s+')
_TRAVESSAO = re.compile('[\u2014\u2013]')
_CAPITULO_E_VERSICULO = re.compile(r'\d+,\d+(-\d+)?', re.ASCII)
_ARQUIVO_DA_ENTREGA = re.compile(r'(\d{2})(-catolico\.mp4|-evangelico\.mp4|\.webp|\.srt)', re.ASCII)
_TEMPO_SRT = re.compile(r'(\d\d):(\d\d):(\d\d),(\d\d\d) --> (\d\d):(\d\d):(\d\d),(\d\d\d)', re.ASCII)


@dataclass(frozen=True)
class Sabor:
    """O app que lê a temporada (Task 18 do plano de 30/11): o português, o
    de sempre, ou o espanhol (Mañana de Fe, só católico). `pasta` é O lugar
    do código que dá o es/: a pasta da novela, das capas e da voz na raiz de
    mídia, o começo dos caminhos que o app cita e — depois do --r2-prefixo —
    o prefixo dos vídeos no R2."""
    nome: str
    pasta: str                    # '' ou 'es/' (Sabor.pastaDaMidia, no app)
    manifesto: str                # o manifesto que o app deste sabor lê
    amem: str                     # o fecho da oração
    maximo_do_versiculo: int      # o lint do app, regra 7
    palavras_da_reflexao: tuple   # o lint do app, regra 13
    so_catolico: bool             # um vídeo por capítulo, "versoes": ["catolico"]
    voz_a_parte: bool             # a voz dos capítulos não é gerada aqui


PORTUGUES = Sabor(nome='pt', pasta='', manifesto='manifesto.json', amem='Amém.',
                  maximo_do_versiculo=MAXIMO_DE_CARACTERES_DO_VERSICULO,
                  palavras_da_reflexao=PALAVRAS_DA_REFLEXAO, so_catolico=False, voz_a_parte=False)
# As réguas do lint do espanhol (tool/lint_conteudo.dart --sabor=es):
# versículo até 173 caracteres; reflexão até 110 palavras (Ruling 45).
ESPANHOL = Sabor(nome='es', pasta='es/', manifesto='manifesto-es.json', amem='Amén.',
                 maximo_do_versiculo=173, palavras_da_reflexao=(40, 110), so_catolico=True,
                 voz_a_parte=True)
SABORES = {s.nome: s for s in (PORTUGUES, ESPANHOL)}
# Os campos em que o espanhol abre a pergunta e a exclamação («¿», «¡»).
CAMPOS_COM_PERGUNTA = ('titulo', 'gancho', 'versiculo', 'reflexao', 'oracao')


# ---------------------------------------------------------------------------
# A entrega
# ---------------------------------------------------------------------------

@dataclass
class CapituloDaEntrega:
    n: int
    dados: dict                 # o capítulo como veio no temporada.json
    videos: dict                # tradição -> Path
    capa: Path
    legenda: Path | None
    shas: dict                  # tradição -> sha256 do vídeo (medido na conferência)
    legenda_ajustada: str | None = None   # o SRT que vai para novela/, quando a conferência o ajustou

    @property
    def nn(self):
        return f'{self.n:02d}'


@dataclass
class Entrega:
    pasta: Path
    id: str
    titulo: str
    inicio: date
    capitulos: list
    versoes: tuple = TRADICOES    # as versões entregues: as duas, ou uma que serve às duas

    @property
    def fim(self):
        return self.inicio + timedelta(days=len(self.capitulos) - 1)

    def id_do_capitulo(self, capitulo):
        return f'{self.id}c{capitulo.n}'


def data_valida(texto):
    """A data AAAA-MM-DD que existe (2026-11-31 não), ou None."""
    if not isinstance(texto, str) or not _DATA.fullmatch(texto):
        return None
    try:
        return date.fromisoformat(texto)
    except ValueError:
        return None


def versoes_da_entrega(dados):
    """(as versões entregues, na ordem de TRADICOES; [problema]) pelo
    "versoes" do temporada.json: ausente = as duas; senão uma lista não
    vazia de "catolico" e/ou "evangelico", sem repetição (FM5, Ruling 23).
    Fora do formato, a conferência segue com as duas, e o problema recusa."""
    bruto = dados.get('versoes')
    if bruto is None:
        return TRADICOES, []
    if (not isinstance(bruto, list) or not bruto or not all(isinstance(v, str) for v in bruto)
            or len(set(bruto)) != len(bruto) or any(v not in TRADICOES for v in bruto)):
        return TRADICOES, [f'versoes {json.dumps(bruto, ensure_ascii=False)} — tem de ser uma lista '
                           'sem repetição com "catolico" e/ou "evangelico" (ausente = as duas)']
    return tuple(t for t in TRADICOES if t in bruto), []


def contar_palavras(reflexao):
    """Como o lint do app (regra 13): pedaços separados por espaço; um
    travessão colado entre letras separa dois. O texto é o APARADO — o app
    apara (Capitulo.fromJson) e o lint mede o aparado: espaço nas pontas
    não é palavra."""
    total = 0
    for pedaco in _ESPACOS.split(reflexao.strip()):
        lados = [s for s in _TRAVESSAO.split(pedaco) if s]
        total += len(lados) or 1
    return total


def referencia_valida(referencia):
    """Como separarReferencia (lib/content/referencia_biblica.dart): o livro
    é tudo antes do último espaço; o resto, "C,V" ou "C,V-V"."""
    aparada = referencia.strip()
    espaco = aparada.rfind(' ')
    if espaco <= 0:
        return False
    return bool(aparada[:espaco].strip()) and bool(
        _CAPITULO_E_VERSICULO.fullmatch(aparada[espaco + 1:]))


def sondar(arquivo):
    """{codec, pix_fmt, largura, altura, duracao} do primeiro fluxo de vídeo
    (a imagem WebP conta como um), pelo ffprobe; None se ele não ler."""
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries',
                        'stream=codec_type,codec_name,pix_fmt,width,height:format=duration',
                        '-of', 'json', str(arquivo)],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode != 0:
        return None
    dados = json.loads(r.stdout or '{}')
    fluxo = next((s for s in dados.get('streams', []) if s.get('codec_type') == 'video'), {})
    try:
        duracao = float(dados.get('format', {}).get('duration'))
    except (TypeError, ValueError):
        duracao = None
    return {'codec': fluxo.get('codec_name'), 'pix_fmt': fluxo.get('pix_fmt'),
            'largura': fluxo.get('width'), 'altura': fluxo.get('height'), 'duracao': duracao}


def passa_da_folga(a, b, folga):
    """|a - b| > folga, com a diferença arredondada ao microssegundo (a
    precisão do ffprobe): 4,4 - 3,9 dá 0,5000000000000004 em ponto
    flutuante, e no limite tem de passar."""
    return round(abs(a - b), 6) > folga


def _milhar(n):
    return f'{n:,}'.replace(',', '.')


def _segundos(ms):
    """1400 -> "1,4"; 1499 -> "1,499"; 2000 -> "2"."""
    return f'{ms / 1000:.3f}'.rstrip('0').rstrip('.').replace('.', ',')


def _casas(segundos):
    """87.733 -> "87,73"; 2.0 -> "2"."""
    return f'{segundos:.2f}'.rstrip('0').rstrip('.').replace('.', ',')


def _ms(segundos):
    """Até o milissegundo: 6.001 -> "6,001"; 4.4 -> "4,4"; 6.0 -> "6" — a
    recusa no limite mostra a diferença que recusou."""
    return f'{segundos:.3f}'.rstrip('0').rstrip('.').replace('.', ',')


def _tempo_srt(ms):
    h, resto = divmod(ms, 3_600_000)
    m, resto = divmod(resto, 60_000)
    s, ms = divmod(resto, 1000)
    return f'{h:02d}:{m:02d}:{s:02d},{ms:03d}'


def _linhas_como_o_app(texto):
    """As linhas como o LineSplitter do Dart: \\n, \\r\\n e \\r separam; o
    terminador do fim não cria uma linha vazia."""
    linhas = re.split(r'\r\n|\r|\n', texto)
    if linhas and linhas[-1] == '':
        linhas.pop()
    return linhas


def _blocos_como_o_app(texto):
    """Os blocos como o _readSubRipFile do video_player: as linhas não
    brancas até uma branca (ou até a última linha). Duas brancas seguidas
    fazem um bloco vazio."""
    linhas = _linhas_como_o_app(texto)
    blocos, atual = [], []
    for i, linha in enumerate(linhas):
        branca = linha.strip() == ''
        if not branca:
            atual.append(linha)
        if branca or i == len(linhas) - 1:
            blocos.append(atual)
            atual = []
    return blocos


PONTUACAO_DE_CORTE = ',;:.!?…'
# Um corte fora da pontuação custa o mesmo que uns 20 caracteres de
# desequilíbrio entre os pedaços (20², na soma dos quadrados).
CUSTO_DO_CORTE_SEM_PONTUACAO = 400


def dividir_fala(texto, maximo=MAXIMO_DE_CARACTERES_DA_FALA):
    """Os pedaços de até `maximo` caracteres de uma fala longa (FM3), ou
    None quando não dá (uma palavra maior que o máximo). Só corta entre
    palavras. Entre as partições possíveis, a de MENOS pedaços (menos
    trocas na tela, cada uma mais tempo); entre essas, a de menor custo —
    a soma dos quadrados dos comprimentos (a mais equilibrada) mais
    CUSTO_DO_CORTE_SEM_PONTUACAO por corte que não vem depois de
    pontuação: "O meu feixe se levantou, | e os vossos…" vence o corte
    pelo meio, e "Ontem: | José interpretou…" perde para ele. A fala que
    cabe volta inteira, intocada."""
    if len(texto) <= maximo:
        return [texto]
    palavras = texto.split()
    if not palavras or any(len(p) > maximo for p in palavras):
        return None
    n = len(palavras)
    melhor = [None] * (n + 1)      # (pedaços, custo, partição) das palavras [0, j)
    melhor[0] = (0, 0, [])
    for j in range(1, n + 1):
        for i in range(j - 1, -1, -1):
            pedaco = ' '.join(palavras[i:j])
            if len(pedaco) > maximo:
                break
            if melhor[i] is None:
                continue
            pedacos, custo, particao = melhor[i]
            corte = 0 if j == n or pedaco[-1] in PONTUACAO_DE_CORTE else CUSTO_DO_CORTE_SEM_PONTUACAO
            candidato = (pedacos + 1, custo + len(pedaco) ** 2 + corte, particao + [pedaco])
            if melhor[j] is None or candidato[:2] < melhor[j][:2]:
                melhor[j] = candidato
    return melhor[n][2]


def repartir_duracao(total_ms, comprimentos, minimo=MINIMO_DE_MS_DA_FALA):
    """A duração (ms, inteira) de cada pedaço de uma fala dividida (FM3):
    na proporção dos caracteres, com cada pedaço ficando com pelo menos
    `minimo` — o que falta a um pedaço curto sai dos outros, na proporção
    deles. A soma é exatamente `total_ms`. None se o total não dá para
    todos (len × minimo): a fala é curta demais para a divisão."""
    k = len(comprimentos)
    if total_ms < k * minimo:
        return None
    fixos, duracoes = {}, {}
    while True:
        livres = [i for i in range(k) if i not in fixos]
        sobra = total_ms - sum(fixos.values())
        peso = sum(comprimentos[i] for i in livres)
        duracoes = {i: sobra * comprimentos[i] / peso for i in livres} if peso else {}
        curtos = [i for i in livres if duracoes[i] < minimo]
        if not curtos:
            break
        for i in curtos:
            fixos[i] = minimo
    exatas = [fixos.get(i, duracoes.get(i, 0)) for i in range(k)]
    inteiras = [int(d) for d in exatas]
    # O que o truncamento tirou volta um ms por vez, para as maiores frações.
    resto = total_ms - sum(inteiras)
    for i in sorted(range(k), key=lambda i: exatas[i] - inteiras[i], reverse=True)[:resto]:
        inteiras[i] += 1
    return inteiras


@dataclass
class _Fala:
    """Uma fala da legenda com tempo válido, na ordem do arquivo."""
    numero: int                  # a posição (1, 2...), como as mensagens contam
    inicio: int                  # ms
    fim: int
    texto: str
    pedacos: list | None = None  # (inicio, fim, texto) de cada pedaço, quando dividida
    sem_espaco: bool = False     # precisava de mais tempo e não havia para onde estender


def _minimo_da_fala(texto):
    """Quanto a fala precisa durar: 1,5 s, ou k × 1,5 s quando vai ser
    dividida em k pedaços (dividir_fala); a que não dá para dividir conta
    como inteira (o problema dela é outro)."""
    return len(dividir_fala(texto) or [texto]) * MINIMO_DE_MS_DA_FALA


def _estender_falas(falas, fim_do_video, problemas, avisos):
    """FM4: a fala que dura menos do que precisa (_minimo_da_fala) é
    estendida até isso quando há espaço — primeiro para a frente, até a
    fala seguinte (ou o fim do vídeo); depois para trás, no vazio depois da
    anterior (ou desde o 0); por fim encurtando a anterior, no que ela tem
    acima do mínimo DELA (o caso real do 05.srt da t1-v2: a fala curta
    colada nas duas vizinhas). Quando o espaço não chega, nada muda: a
    fala curta vira problema aqui; a longa fica marcada (`sem_espaco`) e o
    problema é o da divisão que não cabe. Cada extensão sai como aviso.
    `problemas` e `avisos` recebem (número da fala, texto)."""
    for k, fala in enumerate(falas):
        precisa = _minimo_da_fala(fala.texto)
        duracao = fala.fim - fala.inicio
        falta = precisa - duracao
        if falta <= 0:
            continue
        limite = falas[k + 1].inicio if k + 1 < len(falas) else fim_do_video
        frente = falta if limite is None else max(0, min(falta, limite - fala.fim))
        piso = falas[k - 1].fim if k else 0
        tras = max(0, min(falta - frente, fala.inicio - piso))
        anterior = falas[k - 1] if k else None
        cede = 0
        if anterior is not None:
            sobra = (anterior.fim - anterior.inicio) - _minimo_da_fala(anterior.texto)
            cede = max(0, min(falta - frente - tras, sobra))
        if frente + tras + cede < falta:
            if len(fala.texto) <= MAXIMO_DE_CARACTERES_DA_FALA:
                problemas.append((fala.numero, f'fala {fala.numero} dura {_segundos(duracao)} s — o '
                                               f'mínimo é {_segundos(MINIMO_DE_MS_DA_FALA)} s, e não '
                                               'há espaço para estendê-la'))
            else:
                fala.sem_espaco = True
            continue
        fala.fim += frente
        fala.inicio -= tras + cede
        detalhe = ''
        if cede:
            anterior.fim -= cede
            detalhe = f'; a fala {anterior.numero} passa a terminar em {_tempo_srt(anterior.fim)}'
        motivo = ('' if precisa == MINIMO_DE_MS_DA_FALA
                  else f', o que a divisão em {precisa // MINIMO_DE_MS_DA_FALA} pede')
        avisos.append((fala.numero, f'fala {fala.numero} durava {_segundos(duracao)} s: estendida '
                                    f'para {_segundos(precisa)} s{motivo} ({_tempo_srt(fala.inicio)} '
                                    f'--> {_tempo_srt(fala.fim)}{detalhe})'))


def _dividir_falas_longas(falas, problemas, avisos):
    """FM3: a fala com mais de 42 caracteres vira pedaços de até 42, com a
    duração dela repartida entre eles (repartir_duracao) — cada um com
    pelo menos 1,5 s; se a divisão não cabe (ou uma palavra passa de 42),
    é problema. `problemas` e `avisos` recebem (número da fala, texto)."""
    for fala in falas:
        if len(fala.texto) <= MAXIMO_DE_CARACTERES_DA_FALA:
            continue
        pedacos = dividir_fala(fala.texto)
        duracao = fala.fim - fala.inicio
        duracoes = repartir_duracao(duracao, [len(p) for p in pedacos]) if pedacos else None
        cabecalho = f'fala {fala.numero} com {len(fala.texto)} caracteres'
        if duracoes is None:
            if pedacos is None:
                motivo = 'não dá para dividir (uma palavra maior que o máximo)'
            else:
                motivo = (f'dividida em {len(pedacos)} pedaços, cada um precisaria de '
                          f'{_segundos(MINIMO_DE_MS_DA_FALA)} s, e a fala tem {_segundos(duracao)} s')
                if fala.sem_espaco:
                    motivo += ' — e não há espaço em volta para estendê-la'
            problemas.append((fala.numero, f'{cabecalho} ("{fala.texto}") — o máximo é '
                                           f'{MAXIMO_DE_CARACTERES_DA_FALA}, e {motivo}'))
            continue
        inicio, fala.pedacos = fala.inicio, []
        for pedaco, ms in zip(pedacos, duracoes):
            fala.pedacos.append((inicio, inicio + ms, pedaco))
            inicio += ms
        avisos.append((fala.numero, f'{cabecalho} dividida em {len(pedacos)}: ' + ' | '.join(
            f'{_tempo_srt(a)} --> {_tempo_srt(b)} "{t}"' for a, b, t in fala.pedacos)))


def _srt_de(falas):
    """O SRT das falas (as divididas como falas seguidas), renumerado, uma
    linha de texto por fala, LF, sem BOM."""
    linhas, n = [], 0
    for fala in falas:
        for inicio, fim, texto in fala.pedacos or [(fala.inicio, fala.fim, fala.texto)]:
            n += 1
            linhas += [str(n), f'{_tempo_srt(inicio)} --> {_tempo_srt(fim)}', texto, '']
    return '\n'.join(linhas)


def ajustar_legenda(texto, duracao_do_video):
    """(problemas, avisos, o SRT ajustado — ou None quando nada mudou) de
    uma legenda. O app lê o SRT pelo SubRipCaptionFile do video_player
    2.14: ele PARA no primeiro bloco com menos de 3 linhas (uma linha em
    branco a mais no meio basta), lança no bloco que não começa por número
    (o app então toca sem legenda) e pula em silêncio a fala de tempo fora
    do formato. A tela mostra uma fala por vez, numa linha só: até 42
    caracteres, pelo menos 1,5 s, dentro do vídeo e sem sobrepor a
    anterior. O que dá para ajustar sem mexer no sentido é ajustado e sai
    como aviso: a fala que dura menos do que precisa é estendida (FM4,
    _estender_falas) e a fala longa é dividida (FM3,
    _dividir_falas_longas). O resto é problema (lista vazia = passa)."""
    if texto.startswith('﻿'):
        texto = texto[1:]
    blocos = _blocos_como_o_app(texto)
    problemas, falas = [], []
    contagem = fim_anterior = 0
    for i, bloco in enumerate(blocos):
        if not bloco:
            if any(blocos[i + 1:]):
                onde = f'a mais depois da fala {contagem}' if contagem else 'antes da primeira fala'
                problemas.append(f'linha em branco {onde} — o app para de ler a legenda ali')
            continue
        contagem += 1
        if len(bloco) < 3:
            problemas.append(f'fala {contagem} com {len(bloco)} linha(s) — cada fala tem número, '
                             'tempo e uma linha de texto; o app para de ler a legenda ali')
            continue
        numero, tempo, texto_da_fala = bloco[0].strip(), bloco[1].strip(), bloco[2:]
        if not re.fullmatch(r'[0-9]+', numero):
            problemas.append(f'fala {contagem}: o bloco não começa por número ("{numero}") — o app '
                             'não abre a legenda')
        if len(texto_da_fala) != 1:
            problemas.append(f'fala {contagem} com {len(texto_da_fala)} linhas — uma linha só por '
                             'fala')
        linha = ' '.join(t.strip() for t in texto_da_fala)
        m = _TEMPO_SRT.fullmatch(tempo)
        if not m:
            problemas.append(f'fala {contagem}: tempo "{tempo}" fora do formato '
                             'HH:MM:SS,mmm --> HH:MM:SS,mmm — o app pula a fala')
            continue
        g = [int(x) for x in m.groups()]
        inicio = ((g[0] * 60 + g[1]) * 60 + g[2]) * 1000 + g[3]
        fim = ((g[4] * 60 + g[5]) * 60 + g[6]) * 1000 + g[7]
        if duracao_do_video is not None and fim > round(duracao_do_video * 1000):
            problemas.append(f'fala {contagem} termina em {_tempo_srt(fim)}, depois do fim do vídeo '
                             f'({_tempo_srt(round(duracao_do_video * 1000))})')
        if inicio < fim_anterior:
            problemas.append(f'fala {contagem} começa em {_tempo_srt(inicio)}, antes do fim da fala '
                             f'anterior ({_tempo_srt(fim_anterior)})')
        fim_anterior = max(fim_anterior, fim)
        falas.append(_Fala(contagem, inicio, fim, linha))
    if not contagem:
        problemas.append('nenhuma fala')
    # Os ajustes, fala a fala: primeiro o tempo (FM4), depois a divisão
    # (FM3), que reparte o tempo já estendido. As mensagens saem na ordem
    # das falas. O SRT ajustado só sai quando não há problema (com
    # problema, nada vai ser escrito).
    das_falas, avisos = [], []
    fim_do_video = round(duracao_do_video * 1000) if duracao_do_video is not None else None
    _estender_falas(falas, fim_do_video, das_falas, avisos)
    _dividir_falas_longas(falas, das_falas, avisos)
    problemas += [p for _, p in sorted(das_falas, key=lambda par: par[0])]
    avisos = [a for _, a in sorted(avisos, key=lambda par: par[0])]
    return problemas, avisos, _srt_de(falas) if avisos and not problemas else None


def conferir_legenda(texto, duracao_do_video, avisos=None):
    """Só os problemas da legenda (ajustar_legenda); os avisos vão para a
    lista `avisos`, se vier uma."""
    problemas, novos, _ = ajustar_legenda(texto, duracao_do_video)
    if avisos is not None:
        avisos.extend(novos)
    return problemas


def fecho_sem_abertura(texto):
    """Como o lint do espanhol (regra 16): o primeiro «?» sem o «¿» que o
    abre, ou «!» sem o «¡» — (o fecho, a abertura que faltou) —, ou None.
    Cada abertura vale para UM fecho, o próximo do mesmo tipo."""
    perguntas = exclamacoes = 0
    for letra in texto:
        if letra == '¿':
            perguntas += 1
        elif letra == '?':
            if perguntas == 0:
                return '?', '¿'
            perguntas -= 1
        elif letra == '¡':
            exclamacoes += 1
        elif letra == '!':
            if exclamacoes == 0:
                return '!', '¡'
            exclamacoes -= 1
    return None


def _conferir_textos(rotulo, cap, sabor=PORTUGUES):
    problemas = []
    for campo in CAMPOS_DE_TEXTO:
        valor = cap.get(campo)
        if not isinstance(valor, str) or not valor.strip():
            problemas.append(f'{rotulo}: sem "{campo}"')
    # Medidos aparados, como o app (que apara) e o lint (que mede o aparado).
    versiculo = cap.get('versiculo')
    maximo_do_versiculo = sabor.maximo_do_versiculo
    if isinstance(versiculo, str) and len(versiculo.strip()) > maximo_do_versiculo:
        problemas.append(f'{rotulo}: versículo com {len(versiculo.strip())} caracteres — o máximo '
                         f'é {maximo_do_versiculo} (cabe na imagem de partilha)')
    reflexao = cap.get('reflexao')
    if isinstance(reflexao, str) and reflexao.strip():
        palavras = contar_palavras(reflexao)
        minimo, maximo = sabor.palavras_da_reflexao
        if not minimo <= palavras <= maximo:
            problemas.append(f'{rotulo}: reflexão com {palavras} palavras — a medida é '
                             f'{minimo} a {maximo}')
        travessoes = len(_TRAVESSAO.findall(reflexao))
        if travessoes > MAXIMO_DE_TRAVESSOES:
            problemas.append(f'{rotulo}: reflexão com {travessoes} travessões — o máximo é '
                             f'{MAXIMO_DE_TRAVESSOES}')
    oracao = cap.get('oracao')
    if isinstance(oracao, str) and oracao.strip() and \
            not unicodedata.normalize('NFC', oracao.strip()).endswith(sabor.amem):
        problemas.append(f'{rotulo}: a oração tem de terminar em "{sabor.amem}"')
    referencia = cap.get('referenciaBiblica')
    if isinstance(referencia, str) and referencia.strip() and not referencia_valida(referencia):
        problemas.append(f'{rotulo}: referência "{referencia}" fora do formato "Livro C,V" ou '
                         '"Livro C,V-V"')
    if sabor == ESPANHOL:
        # O espanhol abre a pergunta e a exclamação (o lint do espanhol, regra 16).
        for campo in CAMPOS_COM_PERGUNTA:
            valor = cap.get(campo)
            falta = fecho_sem_abertura(valor) if isinstance(valor, str) else None
            if falta:
                problemas.append(f'{rotulo}: "{campo}" tem «{falta[0]}» sem o «{falta[1]}» que o abre '
                                 '— no espanhol a pergunta e a exclamação abrem com «¿» e «¡»')
    return problemas


def conferir_entrega(pasta, limite_de_bytes=LIMITE_DE_BYTES, avisos=None, sabor=PORTUGUES,
                     inicio=None):
    """(Entrega ou None, [problemas]). A Entrega vem sempre que o id, o
    início e os capítulos dão para ler — mesmo com problemas, para as outras
    conferências (o índice) também listarem os delas. `limite_de_bytes` é
    parâmetro para o teste não precisar de um vídeo de 25 MB. O que passa
    mas merece aviso (o yuvj420p, R8-M; a fala dividida, FM3; a fala
    estendida, FM4) vai para a lista `avisos`, se vier uma — nunca para os
    problemas. `sabor`: o do app que lê (padrão: o português); o ESPANHOL
    exige "versoes": ["catolico"] e tem as réguas de texto dele. `inicio`
    (o --inicio do espanhol, uma date): o inicio e as datas dos capítulos,
    consecutivas a partir dele, no lugar das da entrega — só na memória: a
    pasta não muda."""
    pasta = Path(pasta)
    arquivo = pasta / 'temporada.json'
    if not pasta.is_dir():
        return None, [f'a entrega {pasta} não é uma pasta']
    if not arquivo.exists():
        return None, [f'falta temporada.json em {pasta}']
    try:
        dados = json.loads(arquivo.read_text(encoding='utf-8-sig'))
    except (ValueError, UnicodeDecodeError) as e:
        return None, [f'temporada.json não é um JSON válido: {e}']
    if not isinstance(dados, dict):
        return None, ['temporada.json não é um objeto']
    if inicio is not None:
        dados['inicio'] = inicio.isoformat()
        if isinstance(dados.get('capitulos'), list):
            for i, cap in enumerate(dados['capitulos']):
                if isinstance(cap, dict):
                    cap['data'] = (inicio + timedelta(days=i)).isoformat()
    problemas = []
    id_ = dados.get('id')
    id_ok = isinstance(id_, str) and bool(ID_DE_TEMPORADA.fullmatch(id_))
    if not id_ok:
        problemas.append(f'id "{id_}" fora do formato t<número> (t1, t2...): os ids são neutros')
    titulo = dados.get('titulo')
    if not isinstance(titulo, str) or not titulo.strip():
        problemas.append('a temporada não tem "titulo"')
    inicio = data_valida(dados.get('inicio'))
    if inicio is None:
        problemas.append(f'inicio "{dados.get("inicio")}" não é uma data AAAA-MM-DD que exista')
    capitulos = dados.get('capitulos')
    if not isinstance(capitulos, list) or not capitulos:
        problemas.append('a temporada não tem "capitulos"')
        return None, problemas
    versoes, p = versoes_da_entrega(dados)
    if sabor.so_catolico:
        bruto = dados.get('versoes')
        if bruto != ['catolico']:
            dito = ('sem "versoes"' if bruto is None
                    else f'"versoes" {json.dumps(bruto, ensure_ascii=False)}')
            p = [f'{dito} — o app em espanhol é só católico: um vídeo por capítulo ("versoes": '
                 '["catolico"] e só os NN-catolico.mp4)']
        versoes = ('catolico',)
    problemas += p

    lista = []
    for i, cap in enumerate(capitulos, 1):
        rotulo = f'cap. {i}'
        if not isinstance(cap, dict):
            problemas.append(f'{rotulo}: não é um objeto')
            continue
        n = cap.get('n')
        if isinstance(n, bool) or n != i:
            problemas.append(f'{rotulo}: veio com n={n} — os capítulos vão de 1 a '
                             f'{len(capitulos)}, em ordem')
        data = data_valida(cap.get('data'))
        if data is None:
            problemas.append(f'{rotulo}: data "{cap.get("data")}" não é uma data AAAA-MM-DD '
                             'que exista')
        elif inicio is not None and data != inicio + timedelta(days=i - 1):
            problemas.append(f'{rotulo}: data {data} — esperada {inicio + timedelta(days=i - 1)} '
                             f'(datas consecutivas a partir do inicio, {inicio})')
        problemas += _conferir_textos(rotulo, cap, sabor)
        duracao = cap.get('duracaoS')
        duracao_ok = isinstance(duracao, int) and not isinstance(duracao, bool) and duracao > 0
        if not duracao_ok:
            problemas.append(f'{rotulo}: duracaoS "{duracao}" tem de ser um número inteiro de '
                             'segundos')

        nn = f'{i:02d}'
        videos, duracoes, shas = {}, {}, {}
        for tradicao in TRADICOES:
            video = pasta / f'{nn}-{tradicao}.mp4'
            if tradicao not in versoes:
                # Uma versão só: o vídeo da outra sobrando não é ignorado
                # em silêncio nem publicado por engano.
                if video.exists() and sabor.so_catolico:
                    problemas.append(f'{rotulo}: {video.name} sobra — o app em espanhol é só '
                                     'católico: tire o arquivo da pasta')
                elif video.exists():
                    problemas.append(f'{rotulo}: {video.name} sobra — "versoes" diz que a temporada '
                                     f'tem só a versão {versoes[0]}: para publicar as duas, ponha '
                                     f'"{tradicao}" em versoes; para uma só, tire o arquivo da pasta')
                continue
            if not video.exists():
                problemas.append(f'{rotulo}: falta {video.name}')
                continue
            videos[tradicao] = video
            shas[tradicao] = sha256_de(video)
            tamanho = video.stat().st_size
            if tamanho > limite_de_bytes:
                problemas.append(f'{rotulo} ({video.name}): {_milhar(tamanho)} bytes — o máximo é '
                                 f'{_milhar(limite_de_bytes)} bytes (D4)')
            medida = sondar(video)
            if medida is None:
                problemas.append(f'{rotulo} ({video.name}): o ffprobe não leu o arquivo')
                continue
            if medida['codec'] != 'h264':
                problemas.append(f'{rotulo} ({video.name}): vídeo '
                                 f'{medida["codec"] or "(sem fluxo de vídeo)"} — tem de ser h264')
            if medida['pix_fmt'] == PIX_FMT_FAIXA_CHEIA:
                if avisos is not None:
                    avisos.append(f'{rotulo} ({video.name}): pix_fmt {PIX_FMT_FAIXA_CHEIA} — o 4:2:0 '
                                  'de 8 bits com a faixa cheia de cor: passa (a cor pode variar um '
                                  f'pouco num aparelho que ignore a faixa); {EXPORTAR_EM_YUV420P}')
            elif medida['pix_fmt'] != PIX_FMT_DO_VIDEO:
                problemas.append(f'{rotulo} ({video.name}): pix_fmt {medida["pix_fmt"] or "(nenhum)"}'
                                 f' — tem de ser {PIX_FMT_DO_VIDEO} (ou {PIX_FMT_FAIXA_CHEIA}): o h264 '
                                 'de 8 bits 4:2:0 que todo Android toca; 10 bits, 4:2:2 e 4:4:4 não')
            if (medida['largura'], medida['altura']) != TAMANHO_DO_VIDEO:
                problemas.append(f'{rotulo} ({video.name}): {medida["largura"]}x{medida["altura"]}'
                                 f' — tem de ser {TAMANHO_DO_VIDEO[0]}x{TAMANHO_DO_VIDEO[1]}')
            if medida['duracao'] is None:
                problemas.append(f'{rotulo} ({video.name}): o ffprobe não deu a duração')
                continue
            duracoes[tradicao] = medida['duracao']
            if duracao_ok and passa_da_folga(medida['duracao'], duracao, FOLGA_DA_DURACAO):
                problemas.append(f'{rotulo} ({video.name}): {_ms(medida["duracao"])} s, mas '
                                 f'duracaoS = {duracao} (folga de {_casas(FOLGA_DA_DURACAO)} s)')
        # R8-J, só com as duas versões entregues (com uma, o mesmo vídeo
        # serve às duas de propósito).
        if len(versoes) == 2 and len(shas) == 2 and shas['catolico'] == shas['evangelico']:
            problemas.append(f'{rotulo}: {nn}-catolico.mp4 e {nn}-evangelico.mp4 são o mesmo arquivo '
                             '(mesmo sha256) — a versão católica é do bispo e a evangélica do '
                             'pastor: entrega trocada')
        if len(duracoes) == len(TRADICOES):
            a, b = duracoes['catolico'], duracoes['evangelico']
            if passa_da_folga(a, b, FOLGA_ENTRE_VERSOES):
                problemas.append(f'{rotulo}: as versões têm {_ms(a)} s (católica) e {_ms(b)} s '
                                 f'(evangélica) — diferem {_ms(abs(a - b))} s; o máximo é '
                                 f'{_casas(FOLGA_ENTRE_VERSOES)} s')

        capa = pasta / f'{nn}.webp'
        if not capa.exists():
            problemas.append(f'{rotulo}: falta {capa.name}')
        else:
            medida = sondar(capa)
            if medida is None or medida['codec'] != 'webp':
                problemas.append(f'{rotulo} ({capa.name}): não é uma imagem WebP')
            elif (medida['largura'], medida['altura']) != TAMANHO_DA_CAPA:
                problemas.append(f'{rotulo} ({capa.name}): {medida["largura"]}x{medida["altura"]} — '
                                 f'tem de ser {TAMANHO_DA_CAPA[0]}x{TAMANHO_DA_CAPA[1]}')

        legenda = pasta / f'{nn}.srt'
        legenda_ajustada = None
        if legenda.exists():
            try:
                texto = legenda.read_bytes().decode('utf-8')
            except UnicodeDecodeError:
                problemas.append(f'{rotulo} ({legenda.name}): não está em UTF-8')
            else:
                p, a, legenda_ajustada = ajustar_legenda(
                    texto, min(duracoes.values()) if duracoes else None)
                problemas += [f'{rotulo} ({legenda.name}): {x}' for x in p]
                if avisos is not None:
                    avisos += [f'{rotulo} ({legenda.name}): {x}' for x in a]
        else:
            legenda = None
        lista.append(CapituloDaEntrega(n=i, dados=cap, videos=videos, capa=capa, legenda=legenda,
                                       shas=shas, legenda_ajustada=legenda_ajustada))

    for arquivo_da_pasta in sorted(pasta.iterdir()):
        m = _ARQUIVO_DA_ENTREGA.fullmatch(arquivo_da_pasta.name)
        if m and not 1 <= int(m.group(1)) <= len(capitulos):
            problemas.append(f'sobra {arquivo_da_pasta.name}: a temporada tem {len(capitulos)} '
                             'capítulo(s)')
    if not (id_ok and inicio is not None and len(lista) == len(capitulos)):
        return None, problemas
    return Entrega(pasta=pasta, id=id_, titulo=titulo.strip() if isinstance(titulo, str) else '',
                   inicio=inicio, capitulos=lista, versoes=versoes), problemas


# ---------------------------------------------------------------------------
# O índice (novela/temporadas.json) e a base dos vídeos
# ---------------------------------------------------------------------------

def ler_indice(midia, sabor=PORTUGUES):
    """(o índice existente ou None, [problemas]) — conferido como o app o lê
    (IndiceDeTemporadas.fromJson): um índice quebrado não é regravado por
    cima em silêncio. O do `sabor`: <midia>/<pasta>novela/temporadas.json."""
    caminho = Path(midia) / f'{sabor.pasta}novela' / 'temporadas.json'
    if not caminho.exists():
        return None, []
    try:
        dados = json.loads(caminho.read_text(encoding='utf-8-sig'))
    except (ValueError, UnicodeDecodeError) as e:
        return None, [f'{caminho}: não é um JSON válido ({e}) — conserte antes de publicar']
    if not isinstance(dados, dict) or not isinstance(dados.get('temporadas'), list):
        return None, [f'{caminho}: sem a lista "temporadas" — conserte antes de publicar']
    problemas = []
    for r in dados['temporadas']:
        if not isinstance(r, dict):
            problemas.append(f'{caminho}: uma temporada não é um objeto')
            continue
        id_, capitulos = r.get('id'), r.get('capitulos')
        inicio, fim = data_valida(r.get('inicio')), data_valida(r.get('fim'))
        if (not isinstance(id_, str) or not ID_DE_TEMPORADA.fullmatch(id_)
                or r.get('arquivo') != f'{sabor.pasta}novela/{id_}.json'
                or not isinstance(capitulos, int) or isinstance(capitulos, bool) or capitulos < 1
                or inicio is None or fim is None
                or fim != inicio + timedelta(days=capitulos - 1)):
            problemas.append(f'{caminho}: a temporada "{id_}" está fora do formato do app — '
                             'conserte antes de publicar')
    return (None if problemas else dados), problemas


def conferir_indice(indice, sabor=PORTUGUES):
    """Os problemas do índice FINAL (o que vai ser gravado: as temporadas que
    já estavam, com a nova no lugar da versão anterior dela) pelas regras do
    app (IndiceDeTemporadas.fromJson), que recusa o índice INTEIRO por
    qualquer uma: a base "videos" terminada em /; cada temporada com id
    t<número>, arquivo <pasta>novela/<id>.json (a pasta do `sabor`: o
    espanhol cita es/novela/<id>.json), capítulos ≥ 1 e fim = início +
    capítulos − 1; os ids únicos; nenhuma sobreposição de datas."""
    problemas = []
    base = indice.get('videos')
    if not isinstance(base, str) or not base.endswith('/') or not urlparse(base).path.endswith('/'):
        problemas.append(f'índice final: a base "videos" ({base}) não termina em /')
    temporadas = indice.get('temporadas')
    if not isinstance(temporadas, list):
        return problemas + ['índice final: sem a lista "temporadas"']
    ids = [r.get('id') if isinstance(r, dict) else None for r in temporadas]
    for id_ in sorted({i for i in ids if ids.count(i) > 1}, key=str):
        problemas.append(f'índice final: o id {id_} aparece {ids.count(id_)} vezes — cada temporada '
                         'tem um id só (todas apontariam o mesmo novela/<id>.json)')
    vistas = []
    for r in temporadas:
        if not isinstance(r, dict):
            problemas.append('índice final: uma temporada não é um objeto')
            continue
        id_, capitulos = r.get('id'), r.get('capitulos')
        inicio, fim = data_valida(r.get('inicio')), data_valida(r.get('fim'))
        if not isinstance(id_, str) or not ID_DE_TEMPORADA.fullmatch(id_):
            problemas.append(f'índice final: id "{id_}" fora do formato t<número>')
            continue
        if r.get('arquivo') != f'{sabor.pasta}novela/{id_}.json':
            problemas.append(f'índice final: {id_} com arquivo "{r.get("arquivo")}" — tem de ser '
                             f'{sabor.pasta}novela/{id_}.json')
        if not isinstance(capitulos, int) or isinstance(capitulos, bool) or capitulos < 1:
            problemas.append(f'índice final: {id_} com capitulos "{capitulos}" — um inteiro ≥ 1')
            continue
        if inicio is None or fim is None:
            problemas.append(f'índice final: {id_} com início "{r.get("inicio")}" e fim '
                             f'"{r.get("fim")}" — datas AAAA-MM-DD que existam')
            continue
        esperado = inicio + timedelta(days=capitulos - 1)
        if fim != esperado:
            problemas.append(f'índice final: {id_} termina em {fim}, mas {capitulos} capítulo(s) a '
                             f'partir de {inicio} terminam em {esperado}')
        for outro, o_inicio, o_fim in vistas:
            if not (inicio > o_fim or fim < o_inicio):
                problemas.append(f'índice final: as datas de {outro} ({o_inicio} a {o_fim}) '
                                 f'sobrepõem as de {id_} ({inicio} a {fim}) — o app recusaria o '
                                 'índice inteiro')
        vistas.append((id_, inicio, fim))
    return problemas


def hoje():
    """A data de hoje (o teste a troca)."""
    return date.today()


def indice_no_ultimo_commit(midia, sabor=PORTUGUES):
    """O novela/temporadas.json do ÚLTIMO COMMIT da raiz de mídia (git show
    HEAD:./novela/temporadas.json; no espanhol, o es/novela/temporadas.json)
    — o que os aparelhos podem ter —, ou None fora de um repositório git,
    sem commit, sem o arquivo nele ou com ele ilegível."""
    try:
        r = subprocess.run(['git', '-C', str(midia), 'show',
                            f'HEAD:./{sabor.pasta}novela/temporadas.json'], capture_output=True)
    except OSError:
        return None
    if r.returncode != 0:
        return None
    try:
        dados = json.loads(r.stdout.decode('utf-8-sig'))
    except (ValueError, UnicodeDecodeError):
        return None
    return dados if isinstance(dados, dict) and isinstance(dados.get('temporadas'), list) else None


def temporada_em_curso(indice, dia):
    """O resumo da temporada de `indice` em curso em `dia` (início ≤ dia ≤
    fim), ou None."""
    for r in indice.get('temporadas') or []:
        if not isinstance(r, dict) or not isinstance(r.get('id'), str):
            continue
        inicio, fim = data_valida(r.get('inicio')), data_valida(r.get('fim'))
        if inicio is not None and fim is not None and inicio <= dia <= fim:
            return r
    return None


def conferir_temporada_em_curso(midia, indice_final, dia, sabor=PORTUGUES):
    """[problemas] (FM2, N-8): o índice que sai do manifesto apaga a novela
    de todo aparelho — vídeos, capas, voz e o botão NOVELA. Se o
    novela/temporadas.json do último commit tem uma temporada em curso em
    `dia`, o índice FINAL tem de citá-la e o novela/<id>.json dela tem de
    estar na raiz (senão o manifesto não a listaria): um índice local
    perdido num checkout ou clean não pode tirar a temporada do ar no meio
    dela. O índice e a temporada são os do `sabor` (no espanhol, os de
    es/novela/: a temporada do português em curso não conta)."""
    novela = f'{sabor.pasta}novela'
    anterior = indice_no_ultimo_commit(midia, sabor)
    if anterior is None:
        return []
    em_curso = temporada_em_curso(anterior, dia)
    if em_curso is None:
        return []
    id_, quando = em_curso['id'], f'{em_curso.get("inicio")} a {em_curso.get("fim")}'
    citada = any(isinstance(r, dict) and r.get('id') == id_
                 for r in indice_final.get('temporadas') or [])
    if not citada:
        return [f'a temporada {id_} está em curso hoje ({quando}) segundo o último commit de '
                f'{novela}/temporadas.json, e o índice final não a cita — publicar assim tiraria a '
                'novela de todo aparelho no meio da temporada (o índice que sai do manifesto apaga '
                'as temporadas, os vídeos e o botão NOVELA); restaure o índice (git checkout -- '
                f'{novela}/temporadas.json) e publique de novo']
    if not (Path(midia) / novela / f'{id_}.json').exists():
        return [f'a temporada {id_} está em curso hoje ({quando}) segundo o último commit, e '
                f'{novela}/{id_}.json não está na raiz de mídia — o manifesto não a listaria e a '
                'novela sairia de todo aparelho no meio da temporada; restaure-o (git checkout -- '
                f'{novela}/{id_}.json) e publique de novo']
    return []


def normalizar_prefixo(prefixo):
    """'teste/midia' -> 'teste/midia/'; '' fica ''."""
    prefixo = (prefixo or '').strip().strip('/')
    return prefixo + '/' if prefixo else ''


@dataclass(frozen=True, repr=False)
class ChavesR2:
    """As chaves do R2 — só dentro do processo. repr/str nunca as mostram."""
    endpoint: str
    access_key_id: str
    secret_access_key: str
    url_publica: str | None

    def __repr__(self):
        return 'ChavesR2(<valores ocultos>)'

    __str__ = __repr__


def _valor_depois_do_rotulo(linhas, rotulo):
    for i, linha in enumerate(linhas):
        if linha.strip().lower() == rotulo.lower():
            for seguinte in linhas[i + 1:]:
                valor = seguinte.strip()
                if not valor or valor.lower() == 'click to copy':
                    continue
                return valor if re.fullmatch(r'[A-Za-z0-9]+', valor) else None
            return None
    return None


def url_publica_de(texto):
    """A "Public Development URL" (na mesma linha do rótulo ou logo abaixo),
    sem a barra final; ou None."""
    linhas = texto.splitlines()
    for i, linha in enumerate(linhas):
        if 'public development url' in linha.lower():
            for candidata in [linha] + linhas[i + 1:i + 3]:
                m = re.search(r'https://\S+', candidata)
                if m:
                    return m.group(0).rstrip('/')
            return None
    return None


def ler_chaves_r2(caminho):
    """As chaves do arquivo do Gregory, pelos rótulos (o valor na linha
    seguinte). OSError se o arquivo não existe; ValueError, dizendo só o
    RÓTULO que faltou, se ele não tem o que precisa."""
    caminho = Path(caminho)
    texto = caminho.read_text(encoding='utf-8-sig')
    linhas = texto.splitlines()
    acesso = _valor_depois_do_rotulo(linhas, 'Access Key ID')
    segredo = _valor_depois_do_rotulo(linhas, 'Secret Access Key')
    endpoint = re.search(r'https://[A-Za-z0-9]+\.r2\.cloudflarestorage\.com', texto)
    faltam = [rotulo for rotulo, valor in (('Access Key ID', acesso), ('Secret Access Key', segredo),
                                           ('a URL https://<conta>.r2.cloudflarestorage.com',
                                            endpoint)) if not valor]
    if faltam:
        raise ValueError(f'{caminho.name}: não achei {", ".join(faltam)} (o rótulo numa linha, o '
                         'valor na seguinte)')
    return ChavesR2(endpoint=endpoint.group(0), access_key_id=acesso, secret_access_key=segredo,
                    url_publica=url_publica_de(texto))


def resolver_base(videos_base, indice, url_publica, prefixo, de_producao=None,
                  base_do_portugues=None):
    """(a base `videos` terminada em /, [problemas]): --videos-base, senão a
    do índice existente, senão a Public Development URL (a das chaves do R2,
    já lidas; na simulação, que nunca lê o arquivo de chaves, o marcador
    MARCADOR_DA_URL_PUBLICA) mais o prefixo. Uma base que não termina no
    prefixo do R2 mandaria o app pedir os vídeos fora de onde eles sobem.
    `prefixo`: onde os vídeos sobem no R2 (o --r2-prefixo e, no espanhol, o
    es/ depois dele). `de_producao` (padrão: sem prefixo): a publicação sem
    --r2-prefixo, que recusa a base de teste. `base_do_portugues` (só no
    espanhol): a base do índice do português — sem --videos-base e sem o
    índice espanhol, a base é ela + es/; e a base IGUAL a ela é recusada."""
    if de_producao is None:
        de_producao = not prefixo
    if videos_base:
        base, origem = videos_base, '--videos-base'
    elif indice and indice.get('videos'):
        base, origem = indice['videos'], 'o índice existente'
    elif base_do_portugues:
        base = base_do_portugues.rstrip('/') + '/' + ESPANHOL.pasta
        origem = 'a base do índice do português + ' + ESPANHOL.pasta
    elif url_publica == MARCADOR_DA_URL_PUBLICA:
        return f'{MARCADOR_DA_URL_PUBLICA}/{prefixo}', []
    elif url_publica:
        base, origem = f'{url_publica.rstrip("/")}/{prefixo}', 'a Public Development URL do R2'
    else:
        return None, ['sem a base "videos": não veio --videos-base, o índice ainda não existe e o '
                      'arquivo de chaves do R2 (--r2) não deu a "Public Development URL"']
    if not base.endswith('/'):
        base += '/'
    partes = urlparse(base)
    if partes.scheme not in ('http', 'https') or not partes.netloc:
        return None, [f'a base "videos" ({base}, de {origem}) não é uma URL http(s)']
    if prefixo and not partes.path.endswith('/' + prefixo):
        return None, [f'a base "videos" ({base}, de {origem}) não termina no prefixo do R2 '
                      f'({prefixo}): o app pediria os vídeos fora de onde eles sobem']
    if de_producao and 'teste/' in base.lower():
        return None, [f'a base "videos" ({base}, de {origem}) é de teste (tem "teste/"), mas a '
                      'publicação é de produção (sem --r2-prefixo): o app pediria os vídeos na '
                      'pasta de teste do balde']
    if base_do_portugues and base == base_do_portugues.rstrip('/') + '/':
        return None, [f'a base "videos" do espanhol ({base}, de {origem}) é a mesma do português: '
                      'o app em espanhol pediria os vídeos do português — a dele termina em '
                      f'{ESPANHOL.pasta} (onde os vídeos do espanhol sobem)']
    return base, []


def base_do_indice_do_portugues(midia):
    """A base "videos" do novela/temporadas.json do português, ou None (sem
    ele, ilegível ou sem a base) — só LIDA, para o espanhol (que nunca o
    escreve) derivar a dele e nunca a repetir."""
    try:
        dados = json.loads((Path(midia) / f'{PORTUGUES.pasta}novela' / 'temporadas.json')
                           .read_text(encoding='utf-8-sig'))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    base = dados.get('videos') if isinstance(dados, dict) else None
    return base.strip() if isinstance(base, str) and base.strip() else None


def avisos_da_base(base, prefixo):
    """O que não recusa, mas o Gregory precisa ver: em produção (sem
    prefixo), a base *.r2.dev — a Public Development URL, que a Cloudflare
    limita. Hoje ela ainda é a base real, até o DNS do domínio próprio
    (video.manhadefe.com.br) ir para a Cloudflare."""
    host = (urlparse(base).hostname or '').lower()
    if not prefixo and (host == 'r2.dev' or host.endswith('.r2.dev')):
        return [f'a base "videos" ({base}) é a Public Development URL do R2 (*.r2.dev), que a '
                'Cloudflare limita — serve até o domínio próprio (video.manhadefe.com.br) estar no '
                'ar; aí, publique com --videos-base apontando para ele']
    return []


def conferir_raiz_da_simulacao(midia, app=None):
    """--simular escreve de verdade (JSONs, capas, legendas): exige --midia
    numa pasta temporária — nunca o repositório real, o repositório do app
    (REPOSITORIO_DO_APP, a pasta-irmã ou o --app) nem qualquer pasta com
    .git (ela ou uma acima dela): rodando o script de uma cópia, o
    "repositório real" dele é a cópia, e um gerar_manifesto ou um commit
    depois levaria a temporada simulada ao app. Roda antes de qualquer outra
    conferência e de qualquer escrita."""
    if not midia:
        sys.exit('--simular exige --midia apontando uma pasta temporária: a simulação escreve '
                 'os JSONs, as capas e as legendas de verdade, e nunca no repositório real')
    if _dentro_de(midia, MIDIA_PADRAO):
        sys.exit(f'--simular com --midia no repositório real ({MIDIA_PADRAO}): aponte uma pasta '
                 'temporária fora dele — a simulação escreve os JSONs, as capas e as legendas')
    for repositorio in (REPOSITORIO_DO_APP, APP_PADRAO, app):
        if repositorio and _dentro_de(midia, repositorio):
            sys.exit(f'--simular com --midia no repositório do app ({repositorio}): aponte uma '
                     'pasta temporária — a simulação escreve os JSONs, as capas e as legendas')
    repositorio = _repositorio_git_de(midia)
    if repositorio is not None:
        sys.exit(f'--simular com --midia dentro de um repositório git ({repositorio} tem .git): '
                 'aponte uma pasta temporária fora de qualquer repositório — a simulação escreve '
                 'os JSONs, as capas e as legendas')


def _dentro_de(pasta, raiz):
    a = os.path.normcase(str(Path(pasta).resolve()))
    b = os.path.normcase(str(Path(raiz).resolve()))
    return a == b or a.startswith(b.rstrip(os.sep) + os.sep)


TRAVA = '.publicando.trava'


def tomar_trava(midia):
    """A trava da publicação REAL: <midia>/.publicando.trava, criada com
    O_EXCL, com a data/hora e o PID dentro (R8-N). Uma publicação por vez
    nesta raiz de mídia: o HEAD logo antes de cada envio só estreita a
    janela (o objeto só aparece no R2 quando o PUT termina), não impede
    duas publicações ao mesmo tempo — quem impede é a trava. Devolve (o
    caminho, None) ou (None, por que recusou); recusar não toca em nada."""
    caminho = Path(midia) / TRAVA
    if not Path(midia).is_dir():
        return None, f'a raiz de mídia {midia} não existe (--midia)'
    try:
        descritor = os.open(caminho, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        try:
            de_quando = caminho.read_text(encoding='utf-8').strip()
        except OSError:
            de_quando = ''
        if not de_quando:
            try:
                de_quando = f'{datetime.fromtimestamp(caminho.stat().st_mtime):%Y-%m-%d %H:%M:%S}'
            except OSError:
                de_quando = 'quando não se sabe'
        return None, (f'outra publicação está rodando nesta raiz de mídia — a trava {caminho} é de '
                      f'{de_quando}. Se nenhuma publicação estiver rodando (uma que caiu sem limpar), '
                      'basta apagar esse arquivo e rodar de novo; nada foi tocado')
    except OSError as e:
        return None, f'não deu para criar a trava {caminho} ({type(e).__name__}: {e})'
    # Daqui em diante a trava existe e é desta publicação: toda saída que
    # não a devolve a apaga (F15) — uma trava vazia, de ninguém, faria a
    # rodada seguinte recusar e mandar apagar à mão.
    try:
        escrever_trava(descritor, f'{datetime.now():%Y-%m-%d %H:%M:%S} PID {os.getpid()}' + chr(10))
    except OSError as e:
        soltar_trava(caminho)
        return None, (f'não deu para escrever a trava {caminho} ({type(e).__name__}: {e}); ela foi '
                      'apagada e nada foi tocado')
    except BaseException:
        # Um Ctrl+C entre a criação e a devolução: a trava não pode ficar.
        soltar_trava(caminho)
        raise
    return caminho, None


def escrever_trava(descritor, texto):
    """O conteúdo da trava, pelo descritor que o O_EXCL deu (fechado aqui,
    também na falha). É o ponto que o teste troca por uma escrita que falha
    ou é interrompida."""
    with os.fdopen(descritor, 'w', encoding='utf-8', newline='') as f:
        f.write(texto)


def soltar_trava(caminho):
    """Apaga a trava desta publicação (no finally: também na falha)."""
    try:
        caminho.unlink()
    except FileNotFoundError:
        pass


def _repositorio_git_de(pasta):
    """A pasta que tem .git (o diretório, ou o arquivo de um worktree) e
    contém `pasta` — ela mesma ou uma acima dela —, ou None."""
    atual = Path(pasta).resolve()
    for candidata in (atual, *atual.parents):
        if (candidata / '.git').exists():
            return candidata
    return None


# ---------------------------------------------------------------------------
# O caminho real: R2, Dart e a voz (os pontos que os testes trocam por dublês)
# ---------------------------------------------------------------------------

def rodar(cmd, cwd=None):
    """Roda um comando com a saída direto no terminal; devolve o código."""
    sys.stdout.flush()
    return subprocess.run([str(c) for c in cmd],
                          cwd=None if cwd is None else str(cwd)).returncode


def criar_cliente_r2(chaves):
    """O cliente S3 do R2 como na documentação da Cloudflare (region_name
    'auto'). Os checksums opcionais que o boto3 manda por padrão desde a
    1.36 ficam só para quando a operação os exige: serviços compatíveis com
    S3 já recusaram esses cabeçalhos, e este envio não tem como ser provado
    contra o R2 antes do primeiro uso real."""
    import boto3  # noqa: PLC0415 — só no caminho real
    from botocore.config import Config  # noqa: PLC0415
    return boto3.client(service_name='s3', endpoint_url=chaves.endpoint,
                        aws_access_key_id=chaves.access_key_id,
                        aws_secret_access_key=chaves.secret_access_key,
                        region_name='auto',
                        config=Config(request_checksum_calculation='when_required',
                                      response_checksum_validation='when_required'))


def localizar_dart():
    for candidato in (os.environ.get('DART'), shutil.which('dart'), str(DART_PADRAO)):
        if candidato and Path(candidato).exists():
            return candidato
    return None


MARCA_DO_ENDPOINT = '<endpoint do R2>'
# Qualquer host da API S3 do R2 (o id da conta é o subdomínio), mesmo de
# outra conta ou com o balde na frente.
_HOST_DO_R2 = re.compile(r'[A-Za-z0-9.-]*\.r2\.cloudflarestorage\.com', re.IGNORECASE)
LIMITE_DA_MENSAGEM = 300


def limpar_mensagem(texto, chaves):
    """O texto sem nada que identifique a conta do R2: o endpoint inteiro, o
    host dele, o id da conta e as chaves de acesso viram marcadores
    ("<endpoint do R2>", "<conta>", "<chave>"), em qualquer caixa; e
    qualquer outro host *.r2.cloudflarestorage.com que sobrar também. Toda
    mensagem que vem do R2, do botocore ou da rede passa por aqui antes de
    ir à tela (R8-A) — `chaves` None: só a troca genérica."""
    trocas = []
    if chaves is not None:
        endpoint = (chaves.endpoint or '').rstrip('/')
        host = urlparse(endpoint).hostname or ''
        trocas = [(endpoint, MARCA_DO_ENDPOINT), (host, MARCA_DO_ENDPOINT),
                  (host.split('.')[0], '<conta>'),
                  (chaves.access_key_id, '<chave>'), (chaves.secret_access_key, '<chave>')]
    for valor, marcador in trocas:
        if valor:
            texto = re.sub(re.escape(valor), marcador, texto, flags=re.IGNORECASE)
    return _HOST_DO_R2.sub(MARCA_DO_ENDPOINT, texto)


def _codigo_do_erro(erro):
    """O Error.Code de um ClientError do botocore ('404', 'AccessDenied'),
    ou None — só o do próprio erro."""
    resposta = getattr(erro, 'response', None)
    if not isinstance(resposta, dict) or not isinstance(resposta.get('Error'), dict):
        return None
    codigo = resposta['Error'].get('Code')
    return str(codigo) if codigo else None


def _codigo_na_cadeia(erro):
    """O Error.Code do erro ou de um que ele embrulha: o boto3 lança o erro
    do envio como S3UploadFailedError ("Failed to upload <caminho local> to
    <balde>/<chave>: ..."), com o ClientError no __context__ — e, com o
    caminho da entrega longo, o código do texto cairia depois do corte."""
    vistos = set()
    while erro is not None and id(erro) not in vistos:
        vistos.add(id(erro))
        codigo = _codigo_do_erro(erro)
        if codigo:
            return codigo
        erro = erro.__cause__ or erro.__context__
    return None


def descrever_erro(erro, chaves):
    """O que vai à tela de um erro do R2, do botocore ou da rede: o tipo (e o
    Error.Code do ClientError, dele ou do que ele embrulha) e a mensagem
    LIMPA — limpa antes de cortada, para nenhum pedaço do endpoint escapar
    do corte."""
    codigo = _codigo_na_cadeia(erro)
    nome = type(erro).__name__ + (f' ({codigo})' if codigo else '')
    return limpar_mensagem(f'{nome}: {erro}', chaves)[:LIMITE_DA_MENSAGEM]


def _nao_existe(erro):
    # Só o código do PRÓPRIO erro do HEAD: um 404 no meio da cadeia não é
    # "o objeto não existe".
    return _codigo_do_erro(erro) in ('404', 'NoSuchKey', 'NotFound')


def _cabeca(cliente, balde, chave):
    try:
        return cliente.head_object(Bucket=balde, Key=chave)
    except Exception as e:  # noqa: BLE001 — o 404 é resposta, o resto sobe
        if _nao_existe(e):
            return None
        raise


def _estado_no_r2(cliente, chave, balde=BALDE):
    """(bytes, sha256 dos metadados) do objeto no balde, ou None se ele não
    existe. Objeto sem o sha256 nos metadados volta com None no lugar dele —
    e nunca é "o mesmo conteúdo"."""
    cabeca = _cabeca(cliente, balde, chave)
    if cabeca is None:
        return None
    return cabeca.get('ContentLength'), (cabeca.get('Metadata') or {}).get('sha256')


# ---------------------------------------------------------------------------
# A chave de cada vídeo no R2: nunca sobrescrever conteúdo diferente (R8-B)
# ---------------------------------------------------------------------------

NOVO, JA_ESTAVA, TROCADO = 'novo', 'já estava', 'trocado (chave nova)'
_CHAVE_DE_VIDEO = re.compile(r'video/(t\d+)/(\d{2})-(catolico|evangelico)(?:-([0-9a-f]{8}))?\.mp4',
                             re.ASCII)


@dataclass
class Video:
    """Um vídeo da entrega e o destino dele: `chave` é a chave de mídia (o
    `arquivo` do JSON; no R2, prefixo + chave); `sobe` diz se ela precisa
    subir; no TROCADO, `velha` é a chave fixa, que fica intocada."""
    capitulo: CapituloDaEntrega
    tradicao: str
    arquivo: Path
    bytes: int
    sha256: str
    chave: str = ''
    estado: str = ''
    sobe: bool = False
    velha: str = ''
    recusada: str = ''     # a chave fixa com OUTRO conteúdo, quando o plano recusa


def videos_da_entrega(entrega):
    """Os vídeos entregues, na ordem dos capítulos (católico, evangélico —
    ou só a versão entregue), com o tamanho e o sha256 medidos na
    conferência."""
    return [Video(capitulo=c, tradicao=t, arquivo=c.videos[t], bytes=c.videos[t].stat().st_size,
                  sha256=c.shas[t]) for c in entrega.capitulos for t in entrega.versoes]


def chave_do_video(entrega, capitulo, tradicao):
    """A chave FIXA do vídeo: video/<t>/<nn>-<tradicao>.mp4."""
    return f'video/{entrega.id}/{capitulo.nn}-{tradicao}.mp4'


def chave_versionada(entrega, capitulo, tradicao, sha256):
    """A chave do vídeo TROCADO: video/<t>/<nn>-<tradicao>-<sha8>.mp4, com
    sha8 = os 8 primeiros caracteres hex minúsculos do sha256 do arquivo (o
    app confere que batem com o sha256 que o próprio JSON declara)."""
    return f'video/{entrega.id}/{capitulo.nn}-{tradicao}-{sha256[:8].lower()}.mp4'


def videos_publicados(midia, id_, sabor=PORTUGUES):
    """{(n, tradição): {arquivo, bytes, sha256}} do novela/<t>.json JÁ
    publicado na raiz de mídia (no espanhol, o es/novela/<t>.json) — só as
    chaves de vídeo do capítulo e da tradição certos (a fixa ou uma
    versionada); {} se ele não existe ou não dá para ler (ele vai ser
    regravado de qualquer jeito)."""
    try:
        dados = json.loads((Path(midia) / f'{sabor.pasta}novela' / f'{id_}.json')
                           .read_text(encoding='utf-8-sig'))
    except (OSError, ValueError, UnicodeDecodeError):
        return {}
    return _videos_do_json(dados, id_)


def videos_no_ultimo_commit(midia, id_, sabor=PORTUGUES):
    """O mesmo de videos_publicados, do novela/<t>.json do ÚLTIMO COMMIT da
    raiz de mídia (git show HEAD:./novela/<t>.json; no espanhol, o
    es/novela/<t>.json) — o que os aparelhos podem ter, mesmo que a pasta
    já não o tenha; {} fora de um repositório git, sem commit ou sem o
    arquivo nele."""
    try:
        r = subprocess.run(['git', '-C', str(midia), 'show',
                            f'HEAD:./{sabor.pasta}novela/{id_}.json'], capture_output=True)
    except OSError:
        return {}
    if r.returncode != 0:
        return {}
    try:
        dados = json.loads(r.stdout.decode('utf-8-sig'))
    except (ValueError, UnicodeDecodeError):
        return {}
    return _videos_do_json(dados, id_)


def _videos_do_json(dados, id_):
    """{(n, tradição): {arquivo, bytes, sha256}} de um novela/<t>.json já
    lido: só as chaves de vídeo do capítulo e da tradição certos."""
    capitulos = dados.get('capitulos') if isinstance(dados, dict) else None
    publicados = {}
    for cap in capitulos if isinstance(capitulos, list) else []:
        if not isinstance(cap, dict) or not isinstance(cap.get('video'), dict):
            continue
        n = cap.get('n')
        for tradicao in TRADICOES:
            video = cap['video'].get(tradicao)
            arquivo = video.get('arquivo') if isinstance(video, dict) else None
            m = _CHAVE_DE_VIDEO.fullmatch(arquivo) if isinstance(arquivo, str) else None
            if (m and m.group(1) == id_ and isinstance(n, int) and not isinstance(n, bool)
                    and int(m.group(2)) == n and m.group(3) == tradicao):
                publicados[n, tradicao] = {'arquivo': arquivo, 'bytes': video.get('bytes'),
                                           'sha256': video.get('sha256')}
    return publicados


def r2_segundo_o_json_publicado(publicados):
    """O `consultar` da simulação, que não toca o R2: o que o novela/<t>.json
    publicado diz que está lá — cada chave com o tamanho e o sha256 dele; e
    a chave fixa de um vídeo que ele já dá numa versionada existe com OUTRO
    conteúdo (foi por isso que a versionada nasceu)."""
    conhecidos = {}
    for video in publicados.values():
        conhecidos[video['arquivo']] = (video.get('bytes'), video.get('sha256'))
    for video in publicados.values():
        m = _CHAVE_DE_VIDEO.fullmatch(video['arquivo'])
        if m.group(4):
            conhecidos.setdefault(f'video/{m.group(1)}/{m.group(2)}-{m.group(3)}.mp4', (None, None))
    return conhecidos.get


def planejar_videos(entrega, videos, publicados, consultar, substituir, prefixo=''):
    """Escolhe a chave de cada vídeo SEM nunca sobrescrever no R2 um objeto
    com outro conteúdo, com ou sem opção — só consultando:
      1. a chave que o novela/<t>.json já publicado dá para o capítulo e a
         tradição, se o objeto lá é este (mesmo tamanho e sha256): já estava;
      2. senão a chave fixa video/<t>/<nn>-<tradicao>.mp4 — ausente: novo;
         com este conteúdo: já estava;
      3. senão (a fixa tem outro conteúdo): trocado. Sem `substituir`, é uma
         RECUSA (chave, capítulo e data); com ele, a chave versionada
         ...-<sha8>.mp4 — ausente: sobe; com este conteúdo: reusa; com
         outro: problema. O objeto velho fica intocado: o aparelho com o
         JSON velho baixa o velho, o com o novo baixa o novo, sem depender
         de cache da borda.
    `consultar(chave)` -> (bytes, sha256) do objeto em prefixo + chave, ou
    None se ele não existe. Preenche os `videos` e devolve (problemas,
    recusas)."""
    vistos = {}

    def no_r2(chave):
        if chave not in vistos:
            vistos[chave] = consultar(chave)
        return vistos[chave]

    problemas, recusas = [], []
    for v in videos:
        este = (v.bytes, v.sha256)
        anterior = (publicados.get((v.capitulo.n, v.tradicao)) or {}).get('arquivo')
        if anterior and no_r2(anterior) == este:
            v.chave, v.estado, v.sobe = anterior, JA_ESTAVA, False
            continue
        fixa = chave_do_video(entrega, v.capitulo, v.tradicao)
        la = no_r2(fixa)
        if la is None:
            v.chave, v.estado, v.sobe = fixa, NOVO, True
        elif la == este:
            v.chave, v.estado, v.sobe = fixa, JA_ESTAVA, False
        elif not substituir:
            v.recusada = fixa
            recusas.append(f'{prefixo}{fixa} (cap. {v.capitulo.n}, '
                           f'{entrega.id_do_capitulo(v.capitulo)}, {v.capitulo.dados["data"]})')
        else:
            nova = chave_versionada(entrega, v.capitulo, v.tradicao, v.sha256)
            la_nova = no_r2(nova)
            if la_nova is not None and la_nova != este:
                problemas.append(f'{prefixo}{nova}: já está no R2 com outro conteúdo — nada é '
                                 'sobrescrito; confira o objeto à mão antes de publicar')
                continue
            v.chave, v.estado, v.sobe, v.velha = nova, TROCADO, la_nova is None, fixa
    return problemas, recusas


def consultar_url_publica(url, tempo=20):
    """O Content-Length que a URL PÚBLICA dá num HEAD (None se ela não dá
    nenhum); erro HTTP ou de rede sobe. É o ponto que os testes trocam por
    dublê."""
    pedido = urllib.request.Request(url, method='HEAD',
                                    headers={'User-Agent': 'manhadefe-publicar-temporada'})
    with urllib.request.urlopen(pedido, timeout=tempo) as resposta:  # noqa: S310 — só http(s)
        tamanho = resposta.headers.get('Content-Length')
    return int(tamanho) if tamanho is not None and tamanho.strip().isdigit() else None


def conferir_pela_url_publica(videos, base, chaves):
    """[problemas] de cada vídeo — o que subiu e o que já estava — pela URL
    que o app vai pedir, <base><chave>: o HEAD tem de dar o Content-Length =
    bytes. Pega a base que não serve o objeto (outro prefixo, outro
    domínio, o balde sem acesso público). O erro sai limpo (R8-A)."""
    problemas = []
    for v in videos:
        url = base + v.chave
        try:
            tamanho = consultar_url_publica(url)
        except Exception as e:  # noqa: BLE001 — erro de rede: limpo, nunca cru
            problemas.append(limpar_mensagem(f'{url}: {descrever_erro(e, chaves)}', chaves))
            continue
        if tamanho != v.bytes:
            dado = 'nenhum' if tamanho is None else _milhar(tamanho)
            problemas.append(limpar_mensagem(f'{url}: o HEAD deu Content-Length {dado} — o vídeo '
                                             f'tem {_milhar(v.bytes)} bytes', chaves))
    return problemas


def subir_videos(cliente, videos, prefixo='', balde=BALDE):
    """Sobe os vídeos que o plano manda subir (`sobe`), com o sha256 nos
    metadados, e confere cada um depois (HEAD: o mesmo tamanho e sha256).
    O plano só manda subir para chave ausente, e a ausência é conferida de
    novo logo antes do envio — isso ESTREITA a janela, não impede a
    corrida: o objeto só aparece no R2 quando o PUT termina. Quem impede
    duas publicações ao mesmo tempo é a trava (tomar_trava). Nada é apagado
    (esta ferramenta não apaga no R2)."""
    for v in videos:
        if not v.sobe:
            continue
        chave = prefixo + v.chave
        if _estado_no_r2(cliente, chave, balde) is not None:
            raise RuntimeError(f'{chave}: apareceu no R2 durante a publicação — nada foi '
                               'sobrescrito; rode de novo')
        cliente.upload_file(str(v.arquivo), balde, chave,
                            ExtraArgs={'ContentType': 'video/mp4', 'Metadata': {'sha256': v.sha256}})
        if _estado_no_r2(cliente, chave, balde) != (v.bytes, v.sha256):
            raise RuntimeError(f'{chave}: depois do envio, o R2 não mostra o mesmo tamanho e sha256')


def roda_a_voz_do_portugues(args, sabor):
    """Se esta rodada gera e confere a voz do português (texto_narrado.dart,
    narrar.py, conferir_stt.py). Nunca no espanhol, mesmo que o `sem_voz` não
    tenha sido ligado pelo _argumentos (Ruling 49, defesa em profundidade): os
    ids do espanhol são os mesmos (t1c1…), e a voz iria para a narracao/ do
    português, a do app da loja."""
    return not args.sem_voz and not sabor.voz_a_parte


def conferir_o_caminho_real(args, midia, app):
    """(chaves, dart, [problemas]) do que o caminho real precisa — antes de
    qualquer envio ou escrita."""
    problemas = []
    chaves = None
    try:
        chaves = ler_chaves_r2(args.r2)
    except OSError:
        problemas.append(f'arquivo de chaves do R2 não encontrado: {args.r2} (--r2)')
    except ValueError as e:
        problemas.append(str(e))
    try:
        import boto3  # noqa: F401, PLC0415
    except ImportError:
        problemas.append('o boto3 não está instalado (pip install boto3)')
    dart = localizar_dart()
    if dart is None:
        problemas.append(f'dart não encontrado (no PATH, em DART ou em {DART_PADRAO})')
    ferramentas_do_app = ['pubspec.yaml', 'tool/midia/gerar_manifesto.dart', 'tool/lint_conteudo.dart']
    com_a_voz = roda_a_voz_do_portugues(args, SABORES[args.sabor])
    if com_a_voz:
        ferramentas_do_app.append('tool/midia/texto_narrado.dart')
    for relativo in ferramentas_do_app:
        if not (app / relativo).exists():
            problemas.append(f'o app em {app} não tem {relativo} (aponte com --app)')
    if com_a_voz:
        for script in ('narrar.py', 'conferir_stt.py'):
            if not (midia / 'ferramentas' / script).exists():
                problemas.append(f'a voz roda {midia / "ferramentas" / script}, que grava na raiz '
                                 'de mídia em que está: copie o repositório de mídia inteiro para '
                                 '--midia, ou use --sem-voz')
    return chaves, dart, problemas


# ---------------------------------------------------------------------------
# A escrita
# ---------------------------------------------------------------------------

def sha256_de(arquivo):
    h = hashlib.sha256()
    with open(arquivo, 'rb') as f:
        for bloco in iter(lambda: f.read(1 << 20), b''):
            h.update(bloco)
    return h.hexdigest()


def escrever_json(caminho, dados):
    """UTF-8 sem BOM, indentação de 2 espaços, LF, por um .parte."""
    caminho.parent.mkdir(parents=True, exist_ok=True)
    parcial = caminho.with_name(caminho.name + '.parte')
    with open(parcial, 'w', encoding='utf-8', newline='') as f:
        f.write(json.dumps(dados, ensure_ascii=False, indent=2) + '\n')
    parcial.replace(caminho)


def temporada_no_formato_do_app(entrega, videos, sabor=PORTUGUES):
    """O <t>.json que Temporada.fromJson lê. `videos`: {(n, tradição):
    Video}, com a chave que o plano escolheu (a fixa ou a versionada); com
    uma versão só, as duas tradições apontam para o mesmo Video (NV-1). A
    capa e a legenda com a pasta do `sabor` (o app em espanhol cita
    assets/images/es/cartoes/ e es/novela/); o vídeo, nunca: a pasta dele
    está na base "videos"."""
    capitulos = []
    for c in entrega.capitulos:
        id_ = entrega.id_do_capitulo(c)
        saida = {'id': id_, 'n': c.n, 'data': c.dados['data']}
        for campo in (*CAMPOS_DE_TEXTO, 'duracaoS'):
            saida[campo] = c.dados[campo]
        saida['capa'] = f'assets/images/{sabor.pasta}cartoes/{id_}.webp'
        if c.legenda is not None:
            saida['legenda'] = f'{sabor.pasta}novela/{id_}.srt'
        saida['video'] = {}
        for t in TRADICOES:
            v = videos.get((c.n, t)) or videos[c.n, entrega.versoes[0]]
            saida['video'][t] = {'arquivo': v.chave, 'bytes': v.bytes, 'sha256': v.sha256}
        capitulos.append(saida)
    return {'id': entrega.id, 'titulo': entrega.titulo, 'inicio': entrega.inicio.isoformat(),
            'capitulos': capitulos}


def indice_atualizado(indice, entrega, base, sabor=PORTUGUES):
    """O temporadas.json com esta temporada (no lugar da versão anterior
    dela, se houver), as outras como estavam, tudo em ordem de início."""
    outras = [r for r in (indice or {}).get('temporadas', []) if r['id'] != entrega.id]
    nova = {'id': entrega.id, 'titulo': entrega.titulo, 'inicio': entrega.inicio.isoformat(),
            'fim': entrega.fim.isoformat(), 'capitulos': len(entrega.capitulos),
            'arquivo': f'{sabor.pasta}novela/{entrega.id}.json'}
    return {'versao': 1, 'videos': base,
            'temporadas': sorted(outras + [nova], key=lambda r: r['inicio'])}


_DO_CAPITULO = re.compile(r'(t\d+)c(\d+)\.(webp|srt|m4a|m4a\.origem)')


def limpar_sobras(midia, entrega, sabor=PORTUGUES):
    """Apaga o que uma versão anterior DESTA temporada deixou e a nova não
    tem: capa e voz (com o registro .origem dela) de capítulo que sumiu,
    legenda que saiu. Nada de outra temporada nem de outro conteúdo é
    tocado — nem de outro sabor: só a pasta do `sabor` (no espanhol, es/,
    com a voz só na católica)."""
    com_legenda = {c.n for c in entrega.capitulos if c.legenda is not None}
    total = len(entrega.capitulos)
    raiz = midia / sabor.pasta if sabor.pasta else midia
    tradicoes = ('catolico',) if sabor.so_catolico else TRADICOES
    candidatos = [*(raiz / 'imagens').glob(f'{entrega.id}c*.webp'),
                  *(raiz / 'novela').glob(f'{entrega.id}c*.srt'),
                  *(p for t in tradicoes for p in (raiz / 'narracao' / t).glob(f'{entrega.id}c*.m4a')),
                  *(p for t in tradicoes
                    for p in (raiz / 'narracao' / t).glob(f'{entrega.id}c*.m4a.origem'))]
    removidos = []
    for caminho in sorted(candidatos):
        m = _DO_CAPITULO.fullmatch(caminho.name)
        if not m or m.group(1) != entrega.id:
            continue
        n = int(m.group(2))
        fica = n in com_legenda if m.group(3) == 'srt' else 1 <= n <= total
        if not fica:
            caminho.unlink()
            removidos.append(caminho.relative_to(midia).as_posix())
    return removidos


def escrever(midia, entrega, videos, base, indice, sabor=PORTUGUES):
    """Os JSONs, as capas e as legendas; o índice por último. `videos`:
    {(n, tradição): Video}. Devolve os caminhos escritos e os removidos
    (relativos a `midia`). Tudo na pasta do `sabor` (no espanhol, es/)."""
    escritos = []
    novela, imagens = f'{sabor.pasta}novela', f'{sabor.pasta}imagens'
    escrever_json(midia / novela / f'{entrega.id}.json',
                  temporada_no_formato_do_app(entrega, videos, sabor))
    escritos.append(f'{novela}/{entrega.id}.json')
    for c in entrega.capitulos:
        id_ = entrega.id_do_capitulo(c)
        destino = midia / imagens / f'{id_}.webp'
        destino.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(c.capa, destino)
        escritos.append(f'{imagens}/{id_}.webp')
        if c.legenda is not None:
            if c.legenda_ajustada is not None:
                # A conferência dividiu falas (FM3): vai o SRT ajustado; o
                # da entrega não muda.
                bruto = c.legenda_ajustada.encode('utf-8')
            else:
                bruto = c.legenda.read_bytes()
                if bruto.startswith(b'\xef\xbb\xbf'):
                    bruto = bruto[3:]
            (midia / novela / f'{id_}.srt').write_bytes(bruto)
            escritos.append(f'{novela}/{id_}.srt')
    removidos = limpar_sobras(midia, entrega, sabor)
    escrever_json(midia / novela / 'temporadas.json', indice_atualizado(indice, entrega, base, sabor))
    escritos.append(f'{novela}/temporadas.json')
    return escritos, removidos


# ---------------------------------------------------------------------------
# Voz, manifesto e lint
# ---------------------------------------------------------------------------

def comandos_do_manifesto(dart, midia, app, sabor=PORTUGUES):
    """O gerar_manifesto e o lint do app do `sabor` (no espanhol, com
    --sabor=es e o manifesto-es.json; o manifesto.json não é refeito)."""
    if sabor == PORTUGUES:
        return [([dart, 'run', 'tool/midia/gerar_manifesto.dart', str(midia)], app),
                ([dart, 'run', 'tool/lint_conteudo.dart', f'--manifesto={midia / "manifesto.json"}'],
                 app)]
    return [([dart, 'run', 'tool/midia/gerar_manifesto.dart', str(midia), f'--sabor={sabor.nome}'],
             app),
            ([dart, 'run', 'tool/lint_conteudo.dart', f'--sabor={sabor.nome}',
              f'--manifesto={midia / sabor.manifesto}'], app)]


def _caminhos_da_voz(ids):
    return {f'narracao/{t}/{id_}.m4a' for id_ in ids for t in TRADICOES}


def fora_do_manifesto(midia, entrega, com_voz, sabor=PORTUGUES):
    """As chaves da temporada que o manifesto recém-gerado NÃO lista. O app
    só baixa o que está nele: o gerar_manifesto de um app anterior à Task 7
    ignora novela/ (e o lint antigo nem olharia), e a temporada não chegaria
    a ninguém. No espanhol, o manifesto-es.json e as chaves de es/."""
    try:
        arquivos = json.loads((midia / sabor.manifesto).read_text(encoding='utf-8'))['arquivos']
        if not isinstance(arquivos, dict):
            raise TypeError
    except (OSError, ValueError, KeyError, TypeError):
        return [f'{sabor.manifesto} (não deu para ler)']
    novela = f'{sabor.pasta}novela'
    esperados = [f'{novela}/temporadas.json', f'{novela}/{entrega.id}.json']
    for c in entrega.capitulos:
        id_ = entrega.id_do_capitulo(c)
        esperados.append(f'{sabor.pasta}imagens/{id_}.webp')
        if c.legenda is not None:
            esperados.append(f'{novela}/{id_}.srt')
    if com_voz:
        esperados += sorted(_caminhos_da_voz([entrega.id_do_capitulo(c) for c in entrega.capitulos]))
    return [chave for chave in esperados if chave not in arquivos]


def comandos_da_voz(dart, midia, app, ids, motor):
    """Os três comandos da voz na forma geral — texto_narrado, narrar (todos
    os ids) e conferir_stt (todos os ids) —, o que o --simular mostra. A
    rodada real monta cada um só com o que precisa (gerar_voz)."""
    return [comando_do_texto_narrado(dart, midia, app), comando_do_narrar(midia, ids, motor),
            comando_do_stt(midia, ids)]


def comando_do_texto_narrado(dart, midia, app):
    return ([dart, 'run', 'tool/midia/texto_narrado.dart',
             f'--saida={midia / "ferramentas" / "narracao" / "narracoes.jsonl"}',
             f'--temporadas={midia / "novela"}', str(app)], app)


def comando_do_narrar(midia, ids, motor, tradicao=None):
    """O narrar.py da cópia de DENTRO de --midia (ele grava na raiz em que
    está), com --refazer: ele próprio só pularia o arquivo que existe; quem
    decide o que gerar é o registro .origem, aqui. Só a `tradicao`, quando
    vem uma (a outra já está certa)."""
    cmd = [sys.executable, str(midia / 'ferramentas' / 'narrar.py'), '--motor', motor,
           '--ids', ','.join(ids)]
    if tradicao:
        cmd += ['--tradicao', tradicao]
    return cmd + ['--refazer'], midia


def comando_do_stt(midia, ids):
    return ([sys.executable, str(midia / 'ferramentas' / 'conferir_stt.py'), '--stt', 'whisper',
             '--ids', ','.join(ids)], midia)


# ---------------------------------------------------------------------------
# O registro de origem de cada narração: narrar só o que mudou (M-I2)
# ---------------------------------------------------------------------------

SUFIXO_DA_ORIGEM = '.origem'


def identificar_voz(motor, tradicao):
    """O identificador da voz que lê a `tradicao` neste `motor` — a voice_id
    da ElevenLabs, o nome da voz da Microsoft —, pelo narrar.py ao lado
    deste script (o mesmo código da cópia em --midia). É a parte "voz" do
    registro .origem: trocar a voz no narrar.py regenera a narração."""
    pasta = str(RAIZ / 'ferramentas')
    if pasta not in sys.path:
        sys.path.insert(0, pasta)
    import narrar  # noqa: PLC0415 — só na rodada real; nada de rede
    return narrar.voz_de({'tradicao': tradicao}, motor)


def ajustes_da_voz(motor, tradicao):
    """Os ajustes com que o `motor` lê a `tradicao`, pelo narrar.py ao lado
    deste script: na ElevenLabs o model_id e os voice_settings
    (estabilidade, velocidade...), na Microsoft a velocidade. Vão no
    registro .origem: mudar um ajuste regenera a narração (A-m4)."""
    pasta = str(RAIZ / 'ferramentas')
    if pasta not in sys.path:
        sys.path.insert(0, pasta)
    import narrar  # noqa: PLC0415 — só na rodada real; nada de rede
    if motor == narrar.voz_microsoft.MOTOR:
        return {'velocidade': narrar.voz_microsoft.VELOCIDADE}
    return {'modelo': narrar.MODELO,
            'voice_settings': dict(narrar.VOZES[tradicao]['voice_settings'])}


def assinatura_da_narracao(texto, motor, tradicao):
    """O registro <arquivo>.origem de uma narração: o sha256 do texto
    narrado (com as pausas), o motor, a voz e os ajustes dela. Igual = a
    mesma narração, não precisa gerar de novo."""
    return {'texto_sha256': hashlib.sha256(texto.encode('utf-8')).hexdigest(),
            'motor': motor, 'voz': identificar_voz(motor, tradicao),
            'ajustes': ajustes_da_voz(motor, tradicao)}


def ler_origem(arquivo):
    """O registro ao lado de `arquivo` (um .m4a), ou None se não há ou não lê."""
    try:
        dados = json.loads(Path(f'{arquivo}{SUFIXO_DA_ORIGEM}').read_text(encoding='utf-8'))
    except (OSError, ValueError, UnicodeDecodeError):
        return None
    return dados if isinstance(dados, dict) else None


def escrever_origem(arquivo, assinatura):
    """Grava o registro ao lado do .m4a (UTF-8, LF). Não é mídia: o
    gerar_manifesto só pega .m4a, e o lint não o vê; vai no commit junto do
    .m4a, para a cópia seguinte do repositório também saber a origem."""
    Path(f'{arquivo}{SUFIXO_DA_ORIGEM}').write_text(
        json.dumps(assinatura, ensure_ascii=False, indent=2) + '\n', encoding='utf-8', newline='')


def _narracoes_dos_capitulos(midia, ids):
    """{caminho: item} do narracoes.jsonl para os `ids` — o que o
    texto_narrado.dart emitiu para a temporada."""
    jsonl = midia / 'ferramentas' / 'narracao' / 'narracoes.jsonl'
    itens = {}
    for linha in jsonl.read_text(encoding='utf-8').splitlines():
        if linha.strip():
            item = json.loads(linha)
            if item.get('id') in ids and isinstance(item.get('caminho'), str):
                itens[item['caminho']] = item
    return itens


def _aceitos_a_mao(midia):
    """{caminho: motivo} de ferramentas/narracao/stt-aceitos.txt da raiz de
    mídia — as reprovações do STT que alguém ouviu e aceitou, pelo leitor do
    próprio conferir_stt.py (ao lado deste script). Devolve (aceitos, None);
    uma linha fora do formato "caminho | motivo" é (None, a mensagem): um
    aceite sem motivo não é um aceite, e a publicação para antes da voz."""
    pasta = str(RAIZ / 'ferramentas')
    if pasta not in sys.path:
        sys.path.insert(0, pasta)
    import conferir_stt  # noqa: PLC0415 — só constantes ao importar; nada de rede
    try:
        return conferir_stt.aceitos_a_mao(midia / 'ferramentas' / 'narracao' / 'stt-aceitos.txt'), None
    except SystemExit as e:
        return None, str(e.code)


def _pendentes_no_stt(midia, ids, aceitos=()):
    """As vozes dos `ids` que o stt.log.jsonl ainda não aprovou com os bytes
    de hoje: sem registro, reprovadas, ou com outro tamanho (o arquivo mudou
    depois da conferência). A reprovada que está em `aceitos` (aceita à mão
    em stt-aceitos.txt: alguém ouviu) conta como aprovada (A-m1)."""
    registros = _registros_do_stt(midia, ids)
    pendentes = []
    for caminho in sorted(_caminhos_da_voz(ids)):
        arquivo, r = midia / caminho, registros.get(caminho)
        if (not arquivo.exists() or r is None or (not r.get('aprovado') and caminho not in aceitos)
                or r.get('bytes') != arquivo.stat().st_size):
            pendentes.append(caminho)
    return pendentes


def _reprovadas_a_refazer(midia, ids, aceitos):
    """As vozes dos `ids` que a rodada tem de gerar de novo por causa do STT:
    o último registro do stt.log.jsonl reprova, o arquivo no disco é o que
    ele ouviu (os bytes batem) e ninguém a aceitou à mão. É o que faz a
    rodada seguinte à reprova gerar só o reprovado, sem apagar registro
    .origem nenhum (M-I2 c, A-m1)."""
    registros = _registros_do_stt(midia, ids)
    return {c for c in _reprovados_no_log(midia, ids, aceitos)
            if (midia / c).exists() and registros[c].get('bytes') == (midia / c).stat().st_size}


def _comandos_do_narrar(midia, caminhos, itens, ids, motor):
    """Um narrar.py por tradição que precisa — ou um só, sem --tradicao,
    quando as duas precisam dos mesmos ids (o motor da Microsoft então gera
    o texto igual uma vez e copia)."""
    por_tradicao = {}
    for t in TRADICOES:
        lista = sorted({itens[c]['id'] for c in caminhos if itens[c]['tradicao'] == t},
                       key=ids.index)
        if lista:
            por_tradicao[t] = lista
    if len(por_tradicao) == len(TRADICOES) and len({tuple(v) for v in por_tradicao.values()}) == 1:
        return [comando_do_narrar(midia, next(iter(por_tradicao.values())), motor)]
    return [comando_do_narrar(midia, lista, motor, tradicao=t) for t, lista in por_tradicao.items()]


@dataclass
class Voz:
    """O que a etapa da voz fez — ou onde parou (`falha`)."""
    falha: str | None = None
    geradas: list = field(default_factory=list)      # os caminhos narrados nesta rodada
    puladas: int = 0                                 # já estavam com este texto, motor e voz
    conferidas: list = field(default_factory=list)   # os caminhos que passaram pelo STT agora


def gerar_voz(dart, midia, app, ids, motor, refazer, tocados):
    """texto_narrado -> narrar (só o que mudou) -> conferir_stt (só o que
    ainda não foi aprovado). `tocados` recebe cada caminho gravado (os .m4a
    e os .origem), para o bloco de como desfazer. Devolve a Voz."""
    voz = Voz()
    texto, cwd_texto = comando_do_texto_narrado(dart, midia, app)
    if rodar(texto, cwd=cwd_texto) != 0:
        voz.falha = ('o texto_narrado.dart falhou (a opção --temporadas é da Task 7 do app: o app '
                     'apontado já a tem?)')
        return voz
    itens = _narracoes_dos_capitulos(midia, ids)
    faltam = sorted(_caminhos_da_voz(ids) - set(itens))
    if faltam:
        voz.falha = (f'o texto_narrado.dart não emitiu a voz dos capítulos ({", ".join(faltam)}): a '
                     'opção --temporadas é da Task 7 do app — o app apontado já a tem?')
        return voz
    # (A-m1) O que alguém ouviu e aceitou à mão conta como aprovado pelo STT.
    aceitos, erro = _aceitos_a_mao(midia)
    if erro:
        voz.falha = f'{erro} — corrija o aceite e publique de novo'
        return voz
    # (M-I2 b) Só o que mudou: o registro .origem ao lado de cada .m4a diz
    # com que texto, motor e voz ele foi gerado. E o que o STT reprovou por
    # último (com estes bytes, sem aceite à mão) é gerado de novo.
    assinaturas = {c: assinatura_da_narracao(item['texto'], motor, item['tradicao'])
                   for c, item in itens.items()}
    reprovadas = _reprovadas_a_refazer(midia, ids, aceitos)
    a_gerar = sorted(c for c in itens
                     if refazer or not (midia / c).exists() or (midia / c).stat().st_size == 0
                     or ler_origem(midia / c) != assinaturas[c] or c in reprovadas)
    voz.puladas = len(itens) - len(a_gerar)
    if not a_gerar:
        print(f'voz: nada a gerar — as {len(itens)} narrações já estão com este texto, motor, voz e '
              'ajustes (registro .origem)')
    else:
        pelo_stt = (f'; reprovada(s) pelo STT: {", ".join(sorted(reprovadas & set(a_gerar)))}'
                    if reprovadas & set(a_gerar) else '')
        print(f'voz: {len(a_gerar)} narração(ões) a gerar ({motor}): {", ".join(a_gerar)}; '
              f'{voz.puladas} já estava(m) com este texto, motor, voz e ajustes{pelo_stt}')
        inicio = datetime.now().strftime('%Y-%m-%dT%H:%M:%S')  # o `quando` do narrar.log.jsonl
        existiam = {c for c in a_gerar if (midia / c).exists()}
        codigo = 0
        for cmd, cwd in _comandos_do_narrar(midia, a_gerar, itens, ids, motor):
            codigo = rodar(cmd, cwd=cwd)
            if codigo != 0:
                break
        # (A-I1) O narrar.py devolve 1 quando QUALQUER item do lote falha,
        # mas os outros ficam no disco: o que o narrar.log.jsonl diz que
        # ficou pronto nesta rodada ganha o registro .origem já, com
        # qualquer código de saída — a rodada seguinte gera só o que faltou.
        prontas = _prontas_no_log_do_narrar(midia, a_gerar, inicio)
        tocados += [c for c in a_gerar if c not in tocados
                    and (c in prontas or (c not in existiam and (midia / c).exists()))]
        for c in sorted(prontas):
            escrever_origem(midia / c, assinaturas[c])
            tocados.append(f'{c}{SUFIXO_DA_ORIGEM}')
        faltaram = sorted(set(a_gerar) - prontas)
        if refazer:
            # O arquivo velho da que falhou fica no lugar, mas o registro
            # dele não vale mais: sem isto a rodada seguinte (sem --refazer)
            # a pularia como se tivesse sido refeita.
            for c in faltaram:
                Path(midia / f'{c}{SUFIXO_DA_ORIGEM}').unlink(missing_ok=True)
        if codigo != 0:
            voz.falha = (f'o narrar.py falhou (a saída está acima); {len(prontas)} narração(ões) '
                         f'ficaram prontas e registradas (.origem) — rode a publicação de novo: '
                         f'ela gera só o que faltou ({", ".join(faltaram) or "nada"})')
            return voz
        if faltaram:
            voz.falha = (f'o narrar.py não gravou {", ".join(faltaram)} (sem registro ok desta '
                         'rodada no narrar.log.jsonl com os bytes do disco)')
            return voz
        voz.geradas = a_gerar
    # O STT: o que foi gerado agora e o que o log ainda não aprovou (o
    # aceito à mão conta como aprovado).
    pendentes = sorted(set(voz.geradas) | set(_pendentes_no_stt(midia, ids, aceitos)))
    if not pendentes:
        print(f'STT: nada a conferir — as {len(itens)} narrações já foram aprovadas (stt.log.jsonl'
              f'{" ou stt-aceitos.txt" if aceitos else ""})')
        return voz
    ids_do_stt = sorted({itens[c]['id'] for c in pendentes}, key=ids.index)
    voz.conferidas = pendentes
    stt, cwd_stt = comando_do_stt(midia, ids_do_stt)
    if rodar(stt, cwd=cwd_stt) != 0:
        # (M-I2 c) A mensagem lista SÓ os reprovados. O registro .origem
        # deles fica (diz de que texto, motor e voz o áudio veio): é o
        # stt.log.jsonl que faz a rodada seguinte gerar só eles — e, aceito
        # à mão, o áudio que a pessoa ouviu é o que fica (A-m1).
        reprovados = _reprovados_no_log(midia, ids_do_stt, aceitos)
        ids_reprovados = sorted({itens[c]['id'] for c in reprovados if c in itens}, key=ids.index)
        lista = (f' de {", ".join(ids_reprovados)} ({", ".join(reprovados)})' if reprovados
                 else ' (a lista está acima)')
        voz.falha = (f'a conferência por STT reprovou a voz{lista} — rode a publicação de novo: ela '
                     'pula as narrações aprovadas e gera só essa(s) (pelo stt.log.jsonl); se '
                     'reprovar outra vez, ouça o arquivo e, se estiver bom, aceite à mão em '
                     'ferramentas/narracao/stt-aceitos.txt (caminho | motivo): aí ela conta como '
                     'conferida e não é gerada de novo')
        return voz
    return voz


def _versionados_no_git(midia, caminhos):
    """Os caminhos (relativos a `midia`, com /) que o git dela versiona —
    também os apagados do disco; None se ela não é um repositório git (ou o
    git não roda)."""
    try:
        r = subprocess.run(['git', '-C', str(midia), 'ls-files', '-z', '--', *caminhos],
                           capture_output=True)
    except OSError:
        return None
    if r.returncode != 0:
        return None
    return set(r.stdout.decode('utf-8', errors='replace').split('\0')) - {''}


def como_desfazer(midia, escritos, removidos):
    """O que vai à tela quando a publicação para DEPOIS de escrever na raiz
    de mídia (a voz reprovada, o manifesto, o lint): em destaque, que NÃO se
    roda o gerar_manifesto nem se faz commit; cada caminho escrito e
    removido nesta rodada; e os comandos exatos para desfazer — git
    checkout -- <os versionados> (voltam como estão no commit) e git clean
    -f -- <os novos> (saem). Nada é movido para quarentena."""
    faixa = '=' * 76
    linhas = ['', faixa,
              'NÃO rode o gerar_manifesto nem faça commit: a publicação parou no meio, e a raiz',
              f'de mídia ({midia}) ficou com o que esta rodada escreveu:', faixa]
    linhas += [f'  escrito:  {caminho}' for caminho in escritos]
    linhas += [f'  removido: {caminho}' for caminho in removidos]
    versionados = _versionados_no_git(midia, escritos + removidos)
    if versionados is None:
        linhas.append('a raiz de mídia não é um repositório git: restaure ou apague à mão os '
                      'caminhos acima')
        return linhas
    a_restaurar = [c for c in escritos + removidos if c in versionados]
    a_apagar = [c for c in escritos if c not in versionados and (midia / c).exists()]
    linhas.append(f'para desfazer (na pasta {midia}):')
    if a_restaurar:
        linhas.append('  git checkout -- ' + ' '.join(a_restaurar))
    if a_apagar:
        linhas.append('  git clean -f -- ' + ' '.join(a_apagar))
    return linhas


def _ultimos_registros(log, caminhos):
    """{caminho: o ÚLTIMO registro de `log` (jsonl, um por tentativa)} dos
    `caminhos`. Uma linha truncada (uma ferramenta morta no meio da escrita,
    numa rodada anterior) é pulada, não derruba a publicação (M-m2)."""
    if not log.exists():
        return {}
    caminhos = set(caminhos)
    ultimo = {}
    for linha in log.read_text(encoding='utf-8').splitlines():
        if not linha.strip():
            continue
        try:
            r = json.loads(linha)
        except ValueError:
            continue
        if isinstance(r, dict) and r.get('caminho') in caminhos:
            ultimo[r['caminho']] = r
    return ultimo


def _registros_do_stt(midia, ids):
    """{caminho: o ÚLTIMO registro do stt.log.jsonl} das vozes dos `ids`."""
    return _ultimos_registros(midia / 'ferramentas' / 'narracao' / 'stt.log.jsonl',
                              _caminhos_da_voz(ids))


def _prontas_no_log_do_narrar(midia, caminhos, desde):
    """Os `caminhos` que o narrar.log.jsonl (narrar.py: uma linha por
    tentativa, com caminho, ok, bytes e quando) diz que ficaram prontos
    NESTA rodada: o último registro de cada um é ok, de `desde` em diante
    (o mesmo formato do `quando`, AAAA-MM-DDTHH:MM:SS) e com `bytes` igual
    ao tamanho no disco. "Existe e não está vazio" não serve: com --refazer,
    o arquivo VELHO de uma narração que falhou continua no lugar (A-I1)."""
    log = midia / 'ferramentas' / 'narracao' / 'narrar.log.jsonl'
    prontas = set()
    for c, r in _ultimos_registros(log, caminhos).items():
        arquivo = midia / c
        if (r.get('ok') is True and isinstance(r.get('quando'), str) and r['quando'] >= desde
                and arquivo.exists() and arquivo.stat().st_size > 0
                and r.get('bytes') == arquivo.stat().st_size):
            prontas.add(c)
    return prontas


def _reprovados_no_log(midia, ids, aceitos=()):
    """Os caminhos cujo ÚLTIMO registro do stt.log.jsonl não aprova — fora
    os de `aceitos` (aceitos à mão em stt-aceitos.txt), que o conferir_stt.py
    também não conta na saída dele (A-m1)."""
    return sorted(c for c, r in _registros_do_stt(midia, ids).items()
                  if not r.get('aprovado') and c not in aceitos)


# ---------------------------------------------------------------------------

def _console_tolerante():
    """Título e texto da entrega vão ao terminal: um caractere fora da
    página de código do Windows não pode derrubar a publicação."""
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(errors='replace')
        except (AttributeError, ValueError):
            pass


def _argumentos(argv):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('entrega', help='a pasta da entrega (temporada.json, NN-*.mp4, NN.webp, NN.srt)')
    ap.add_argument('--midia', help='raiz de mídia (padrão: este repositório; com --simular é '
                                    'obrigatória e tem de ser uma pasta temporária)')
    ap.add_argument('--app', help='raiz do repo manha-de-fe-app (padrão: pasta-irmã, ou '
                                  'MANHA_DE_FE_APP)')
    ap.add_argument('--r2', default=str(CHAVES_R2_PADRAO), help='o arquivo das chaves do R2')
    ap.add_argument('--r2-prefixo', default='',
                    help='prefixo das chaves no balde (teste/midia/ num ensaio)')
    ap.add_argument('--videos-base', help='a base "videos" do índice (padrão: a do índice '
                                          'existente, senão a Public Development URL + prefixo)')
    ap.add_argument('--motor', choices=MOTORES,
                    help='a voz dos cartões dos capítulos (padrão: microsoft, a fase atual); não '
                         'vale com --sabor es')
    ap.add_argument('--sem-voz', action='store_true', help='não gera a voz dos capítulos')
    ap.add_argument('--refazer', action='store_true',
                    help='gera de novo TODA a voz dos capítulos, mesmo a que o registro .origem diz '
                         'que não mudou (texto, motor, voz e ajustes da voz iguais)')
    ap.add_argument('--substituir-videos', action='store_true',
                    help='o vídeo já publicado com OUTRO conteúdo sobe numa chave nova '
                         '(video/<t>/<nn>-<tradicao>-<sha8>.mp4) e o JSON aponta para ela; o objeto '
                         'velho fica intocado. Sem ela, a publicação recusa antes de subir ou '
                         'escrever qualquer coisa')
    ap.add_argument('--simular', action='store_true',
                    help='escreve só os JSONs, as capas e as legendas em --midia (temporária); '
                         'não sobe, não gera voz, não roda o Dart')
    ap.add_argument('--sabor', choices=tuple(SABORES), default=PORTUGUES.nome,
                    help='o app que lê a temporada: pt (padrão) ou es — o app em espanhol, só '
                         'católico: es/novela/, es/imagens/, es/video/ no R2 e o manifesto-es.json')
    ap.add_argument('--inicio', type=_data_do_argumento,
                    help='(só com --sabor es) a data do capítulo 1, AAAA-MM-DD: o inicio e as datas '
                         'dos capítulos, consecutivas, no lugar das da entrega (a pasta não muda)')
    args = ap.parse_args(argv)
    if args.inicio is not None and args.sabor != ESPANHOL.nome:
        ap.error('--inicio só vale com --sabor es (a temporada do app em espanhol)')
    if args.sabor == ESPANHOL.nome:
        # A voz dos capítulos do espanhol é gravada à parte (narracao_es.py
        # --temporadas, no app): nada da voz do português roda aqui.
        for opcao, dada in (('--motor', args.motor is not None), ('--refazer', args.refazer)):
            if dada:
                ap.error(f'{opcao} é da voz do português, que o publicar gera; no espanhol '
                         '(--sabor es) a voz dos capítulos é gravada à parte (narracao_es.py '
                         '--temporadas, no app)')
        args.sem_voz = True
    elif args.motor is None:
        args.motor = 'microsoft'
    return args


def _data_do_argumento(texto):
    data = data_valida(texto)
    if data is None:
        raise argparse.ArgumentTypeError(f'"{texto}" não é uma data AAAA-MM-DD que exista')
    return data


def _mostrar(cmd, cwd):
    texto = ' '.join(f'"{c}"' if ' ' in str(c) else str(c) for c in cmd)
    return f'    {texto}    (em {cwd})'


def main(argv=None):
    _console_tolerante()
    args = _argumentos(argv)
    # Antes de tudo: a simulação nunca escreve num repositório.
    if args.simular:
        conferir_raiz_da_simulacao(args.midia, args.app)
    midia = Path(args.midia).absolute() if args.midia else MIDIA_PADRAO
    app = Path(args.app).absolute() if args.app else APP_PADRAO
    prefixo = normalizar_prefixo(args.r2_prefixo)
    if args.simular:
        return _publicar(args, midia, app, prefixo)
    # A rodada real: uma por vez nesta raiz de mídia (R8-N). A trava vem
    # antes de qualquer conferência, HEAD ou envio, e sai no finally —
    # também na falha e numa interrupção. O tomar_trava fica DENTRO do try
    # (F15): um Ctrl+C entre a criação dela e o try não a deixaria; o
    # finally só apaga a trava desta publicação (a de outra, tomar_trava
    # nem devolve).
    trava = None
    try:
        trava, recusa = tomar_trava(midia)
        if trava is None:
            print(f'trava: {recusa}')
            return 1
        return _publicar(args, midia, app, prefixo)
    finally:
        if trava is not None:
            soltar_trava(trava)


def _publicar(args, midia, app, prefixo):
    """A publicação, da conferência ao resumo (na rodada real, com a trava
    já tomada)."""
    # O app que lê (Task 18): no espanhol, tudo na pasta es/ — da mídia e,
    # depois do --r2-prefixo, dos vídeos no R2 (ESPANHOL.pasta, UM lugar).
    sabor = SABORES[args.sabor]
    no_r2 = prefixo + sabor.pasta
    com_a_voz = roda_a_voz_do_portugues(args, sabor)

    # 1. Conferência: tudo, antes de qualquer envio ou escrita.
    avisos_da_entrega = []
    entrega, problemas = conferir_entrega(Path(args.entrega), avisos=avisos_da_entrega, sabor=sabor,
                                          inicio=args.inicio)
    indice, problemas_do_indice = ler_indice(midia, sabor)
    problemas += problemas_do_indice
    chaves = dart = None
    if not args.simular:
        chaves, dart, p = conferir_o_caminho_real(args, midia, app)
        problemas += p
    # A simulação nunca lê o arquivo de chaves: a base sem --videos-base e
    # sem índice é o marcador.
    publica = MARCADOR_DA_URL_PUBLICA if args.simular else (chaves.url_publica if chaves else None)
    base, p = resolver_base(args.videos_base, indice, publica, no_r2, de_producao=not prefixo,
                            base_do_portugues=(None if sabor == PORTUGUES
                                               else base_do_indice_do_portugues(midia)))
    problemas += p
    # O índice FINAL, inteiro, pelas regras do app (que o recusa inteiro) —
    # e a temporada em curso hoje segundo o último commit tem de seguir
    # nele (FM2).
    if entrega is not None and base is not None and not problemas_do_indice:
        final = indice_atualizado(indice, entrega, base, sabor)
        problemas += conferir_indice(final, sabor)
        problemas += conferir_temporada_em_curso(midia, final, hoje(), sabor)
    if problemas:
        print(f'conferência: {len(problemas)} problema(s) — nada foi enviado nem escrito:')
        for problema in problemas:
            print(f'  - {problema}')
        # O aviso não recusa, mas a entrega volta para ser refeita: vai junto.
        for aviso in avisos_da_entrega:
            print(f'aviso (não recusa): {aviso}')
        return 1
    ids = [entrega.id_do_capitulo(c) for c in entrega.capitulos]
    print(f'conferência ok: {entrega.id}, {len(ids)} capítulo(s), de {entrega.inicio} a {entrega.fim}')
    avisos = avisos_da_base(base, prefixo)
    for aviso in avisos_da_entrega + avisos:
        print(f'aviso: {aviso}')

    # 2. O R2, antes de qualquer escrita local (nenhum JSON aponta para um
    #    vídeo que não está lá): a chave de cada vídeo, só consultando — o
    #    que trocaria um vídeo publicado é recusado aqui, antes de subir
    #    qualquer coisa —, e depois o envio do que falta.
    videos = videos_da_entrega(entrega)
    publicados = videos_publicados(midia, entrega.id, sabor)
    if args.simular:
        problemas, recusas = planejar_videos(entrega, videos, publicados,
                                             r2_segundo_o_json_publicado(publicados),
                                             args.substituir_videos, no_r2)
    else:
        try:
            cliente = criar_cliente_r2(chaves)
            problemas, recusas = planejar_videos(
                entrega, videos, publicados,
                lambda chave: _estado_no_r2(cliente, no_r2 + chave),
                args.substituir_videos, no_r2)
        except Exception as e:  # noqa: BLE001 — qualquer erro do R2: limpo, nunca cru
            print(f'R2: a consulta falhou ({descrever_erro(e, chaves)}); nada foi enviado nem '
                  'escrito')
            return 1
    if recusas or problemas:
        simulado = ' (simulado, pelo novela/<t>.json publicado)' if args.simular else ''
        # A regra não muda: nada no R2 é sobrescrito. Muda a explicação
        # (R8-O): o vídeo que nenhum novela/<t>.json aponta — nem o da pasta
        # nem o do último commit dela — é provavelmente sobra de uma rodada
        # interrompida, que subiu e parou antes de gravar o JSON.
        apontados = set(publicados) | set(videos_no_ultimo_commit(midia, entrega.id, sabor))
        recusados = list(zip((v for v in videos if v.recusada), recusas))
        no_ar = [r for v, r in recusados if (v.capitulo.n, v.tradicao) in apontados]
        sobras = [r for v, r in recusados if (v.capitulo.n, v.tradicao) not in apontados]
        if no_ar:
            print(f'R2{simulado}: {len(no_ar)} vídeo(s) já publicado(s) com OUTRO conteúdo — '
                  'nada foi enviado nem escrito:')
            for recusa in no_ar:
                print(f'  - {recusa}')
            print('  sobrescrever quebraria o capítulo em todo aparelho que ainda tem o JSON velho '
                  '(o sha256 não bate e o vídeo é recusado). Para publicar a versão nova numa chave '
                  'nova (video/<t>/<nn>-<tradicao>-<sha8>.mp4), com o objeto velho intocado, rode '
                  'de novo com --substituir-videos')
        if sobras:
            print(f'R2{simulado}: {len(sobras)} vídeo(s) no R2 com OUTRO conteúdo, que nenhum '
                  f'{sabor.pasta}novela/{entrega.id}.json aponta (nem o da pasta, nem o do último '
                  'commit) — nada '
                  'foi enviado nem escrito:')
            for recusa in sobras:
                print(f'  - {recusa}')
            print('  é provavelmente sobra de uma rodada interrompida (que subiu o vídeo e parou '
                  'antes de gravar o JSON): nenhum aparelho o usa, e publicar com '
                  '--substituir-videos é seguro — a chave nova vai no JSON, e a fixa fica como '
                  'sobra (centavos). Nem a sobra é sobrescrita: o HEAD público daquela rodada pode '
                  'tê-la posto no cache da borda')
        for problema in problemas:
            print(f'R2{simulado}: {problema}')
        return 1
    if args.simular:
        print(f'R2 (simulado): subiria ao balde {BALDE}:')
        for v in videos:
            if v.sobe:
                print(f'    {no_r2}{v.chave}  {_milhar(v.bytes)} bytes  sha256 {v.sha256}')
        if not any(v.sobe for v in videos):
            print('    (nada: todos já estão lá, segundo o novela/<t>.json publicado)')
    else:
        try:
            subir_videos(cliente, videos, no_r2)
        except Exception as e:  # noqa: BLE001 — qualquer erro do R2: limpo, nunca cru
            print(f'R2: o envio falhou ({descrever_erro(e, chaves)}); nada foi escrito — '
                  'rode de novo (o que já subiu com o mesmo sha256 não sobe outra vez)')
            return 1
        # Cada vídeo pela URL que o app vai pedir (também o que já estava).
        problemas = conferir_pela_url_publica(videos, base, chaves)
        if problemas:
            print(f'URL pública: {len(problemas)} vídeo(s) não conferem pela base "videos" — '
                  'nada foi escrito:')
            for problema in problemas:
                print(f'  - {problema}')
            print('  o app pediria os vídeos ali: confira a base (--videos-base ou a do índice) e o '
                  'acesso público do balde; o que subiu fica no R2 e não sobe de novo')
            return 1
    por_capitulo = {(v.capitulo.n, v.tradicao): v for v in videos}

    # 3. Os JSONs, as capas e as legendas.
    escritos, removidos = escrever(midia, entrega, por_capitulo, base, indice, sabor)

    # 4. Voz, manifesto e lint.
    if args.simular:
        if sabor.voz_a_parte:
            print('voz (simulado): não roda no espanhol — a voz dos capítulos é gravada à parte '
                  '(o resumo lista a que falta)')
        elif args.sem_voz:
            print('voz (simulado): pulada (--sem-voz)')
        else:
            print('voz (simulado): rodaria — na forma geral; a rodada real gera só a narração cujo '
                  'registro .origem não bate e confere só a que o stt.log.jsonl ainda não aprovou')
            for cmd, cwd in comandos_da_voz('dart', midia, app, ids, args.motor):
                print(_mostrar(cmd, cwd))
        print('manifesto e lint (simulado): rodaria')
        for cmd, cwd in comandos_do_manifesto('dart', midia, app, sabor):
            print(_mostrar(cmd, cwd))
    else:
        # Daqui em diante a raiz de mídia já tem o que esta rodada escreveu:
        # parar é dizer o quê e como desfazer (R8-H) — também quando a
        # rodada morre por um Ctrl+C ou por uma exceção imprevista (M-m2):
        # o mesmo bloco sai, e a exceção segue subindo. `tocados` é o que o
        # passo 4 vai gravando além de `escritos`.
        tocados = []

        def parar(mensagem):
            print(mensagem)
            for linha in como_desfazer(midia, escritos + tocados, removidos):
                print(linha)
            return 1

        def voz_no_disco():
            return [c for c in sorted(_caminhos_da_voz(ids)) if (midia / c).exists()]

        voz = Voz()
        try:
            (manifesto, cwd_manifesto), (lint, cwd_lint) = comandos_do_manifesto(dart, midia, app,
                                                                                  sabor)

            def manifesto_e_lint(com_voz):
                """None se passou; senão o código da parada (com o bloco)."""
                # Começou a ser refeito: conta como tocado, mesmo que falhe no meio.
                if sabor.manifesto not in tocados:
                    tocados.append(sabor.manifesto)
                if rodar(manifesto, cwd=cwd_manifesto) != 0:
                    return parar('manifesto: o gerar_manifesto.dart falhou (a saída está acima)')
                faltam = fora_do_manifesto(midia, entrega, com_voz=com_voz, sabor=sabor)
                if faltam and sabor != PORTUGUES:
                    return parar(f'manifesto: o {sabor.manifesto} não lista {", ".join(faltam)} — o '
                                 'gerar_manifesto.dart do app apontado (com --sabor=es) conhece a '
                                 'pasta es/novela/ (Task 18)? Sem isso o app em espanhol não baixa '
                                 'a temporada')
                if faltam:
                    return parar(f'manifesto: não lista {", ".join(faltam)} — o gerar_manifesto.dart '
                                 'do app apontado conhece a pasta novela/ (Task 7)? Sem isso o app '
                                 'não baixa a temporada')
                if rodar(lint, cwd=cwd_lint) != 0:
                    antes_da_voz = '' if com_voz or not com_a_voz else ' (nenhuma voz foi gerada)'
                    return parar('lint: o lint_conteudo.dart achou erro (a saída está acima) — '
                                 f'corrija e publique de novo{antes_da_voz}')
                return None

            # (M-I2 a) O manifesto e o lint ANTES da voz: o lint é a palavra
            # final sobre os textos, e um texto que ele recusa não gasta um
            # crédito de voz (a narração ausente é pendência da regra 2,
            # não erro). Depois da voz, os dois de novo, com ela dentro.
            codigo = manifesto_e_lint(com_voz=False)
            if codigo is not None:
                return codigo
            if com_a_voz:
                voz = gerar_voz(dart, midia, app, ids, args.motor, args.refazer, tocados)
                if voz.falha:
                    return parar(f'voz: {voz.falha}')
                codigo = manifesto_e_lint(com_voz=True)
                if codigo is not None:
                    return codigo
        except BaseException as e:  # noqa: BLE001 — o Ctrl+C não é Exception; tudo sobe depois do bloco
            # A voz pode ter sido gravada antes de o gerar_voz devolver (o
            # Ctrl+C no whisper): o que está no disco entra na lista.
            if com_a_voz and not any(c.startswith('narracao/') for c in tocados):
                tocados += voz_no_disco()
            detalhe = f': {e}' if str(e) else ''
            parar(f'a publicação foi interrompida depois da escrita ({type(e).__name__}{detalhe})')
            raise

    # 5. O resumo.
    print()
    print(f'== resumo{" (SIMULADO)" if args.simular else ""} ==')
    print(f'temporada {entrega.id} ("{entrega.titulo}"): {len(ids)} capítulo(s), de '
          f'{entrega.inicio} a {entrega.fim}')
    if sabor.so_catolico:
        print(f'  versões: só {entrega.versoes[0]} — o app em espanhol é só católico: um vídeo por '
              'capítulo; o JSON aponta o mesmo arquivo nas duas tradições')
    elif len(entrega.versoes) == 1:
        print(f'  versões: só {entrega.versoes[0]} — um vídeo por capítulo serve às duas tradições '
              '(Ruling 23); o JSON aponta o mesmo arquivo nas duas')
    for c in entrega.capitulos:
        tamanhos = '  '.join(f'{c.nn}-{t}.mp4 {_milhar(por_capitulo[c.n, t].bytes)} bytes'
                             for t in entrega.versoes)
        print(f'  {entrega.id_do_capitulo(c)}  {c.dados["data"]}  {tamanhos}  '
              f'legenda: {"sim" if c.legenda else "não"}')
    for aviso in avisos_da_entrega:
        print(f'  aviso: {aviso}')
    contagem = ', '.join(f'{estado}: {sum(1 for v in videos if v.estado == estado)}'
                         for estado in (NOVO, JA_ESTAVA, TROCADO))
    nota = (f'; simulado: o R2 não foi consultado — o estado vem do {sabor.pasta}novela/<t>.json '
            'publicado' if args.simular else '')
    print(f'R2 (balde {BALDE}{nota}): {contagem}')
    for v in videos:
        if args.simular:
            acao = 'subiria' if v.sobe else 'não subiria'
        else:
            acao = 'subiu' if v.sobe else 'não subiu'
        velha = (f' — {no_r2}{v.velha} fica intocado (o JSON velho ainda aponta para ele)'
                 if v.estado == TROCADO else '')
        print(f'  {no_r2}{v.chave}  {_milhar(v.bytes)} bytes  {v.estado}: {acao}{velha}')
    if args.simular:
        print('URL pública: não conferida (simulado)')
    else:
        print(f'URL pública: os {len(videos)} vídeos conferidos por HEAD em {base} (Content-Length '
              '= bytes)')
    print(f'base "videos": {base}')
    if base.startswith(MARCADOR_DA_URL_PUBLICA):
        print('  (simulado: o arquivo de chaves não é lido — a rodada real põe aqui a Public '
              'Development URL do R2)')
    for aviso in avisos:
        print(f'  aviso: {aviso}')
    if indice and indice.get('videos') and indice['videos'] != base:
        print(f'  (era {indice["videos"]}: o vídeo que já está no aparelho não baixa de novo — o '
              'app o reconhece pelo sha256)')
    print(f'escrito em {midia}: {", ".join(escritos)}')
    if removidos:
        print(f'removido (sobra da versão anterior): {", ".join(removidos)}')
    if args.simular:
        print('voz, manifesto e lint: não rodaram (simulado)')
    elif sabor.voz_a_parte:
        print(f'voz: não roda aqui (a do espanhol é gravada à parte); {sabor.manifesto} refeito; '
              'lint sem erro')
    else:
        da_voz = ('pulada (--sem-voz)' if args.sem_voz
                  else f'{args.motor}: {len(voz.geradas)} narração(ões) gerada(s), {voz.puladas} já '
                       f'estava(m) (registro .origem); STT: {len(voz.conferidas)} conferida(s), ok')
        print(f'voz: {da_voz}; manifesto refeito; lint sem erro')
    if sabor.voz_a_parte:
        for linha in voz_que_falta_no_espanhol(midia, app, ids, sabor):
            print(linha)
        print('lembrete: commit por caminho (git add -- <novos>; git commit -- <caminhos>) + push SÓ '
              'com OK do Gregory. Depois do push e dos ~10 min do CDN: python '
              f'ferramentas/conferir_servidor.py --midia . --manifesto {sabor.manifesto} (ou com '
              '--so-novela; --paralelo 4 se o Pages limitar)')
        return 0
    print('lembrete: commit por caminho (git add -- <novos>; git commit -- <caminhos>), com cada '
          '.origem junto do .m4a dele + push SÓ com OK do Gregory. Depois do push e dos ~10 min do '
          'CDN: python ferramentas/conferir_servidor.py --midia . (ou --so-novela; --paralelo 4 se '
          'o Pages limitar)')
    return 0


def voz_que_falta_no_espanhol(midia, app, ids, sabor=ESPANHOL):
    """As linhas do resumo sobre a voz dos capítulos do espanhol, que esta
    ferramenta não gera: cada <pasta>narracao/catolico/<id>.m4a que ainda
    não está na raiz de mídia e o comando do texto dela (o passo 8 da Task
    18, no app: narracao_es.py --temporadas, que lê o es/novela/ e dá os
    trechos de cada capítulo com as pausas dos cartões)."""
    caminhos = [f'{sabor.pasta}narracao/catolico/{id_}.m4a' for id_ in ids]
    faltam = [c for c in caminhos if not (Path(midia) / c).exists()]
    if not faltam:
        return [f'voz dos capítulos: as {len(caminhos)} narrações já estão em {midia}']
    linhas = [f'voz dos capítulos: {len(faltam)} de {len(caminhos)} ainda sem o arquivo em {midia} '
              '(o lint as dá como pendência da regra 2; o app toca o capítulo sem a voz):']
    linhas += [f'    {c}' for c in faltam]
    comando = ['python', '-I', 'espanhol/ferramentas/narracao_es.py', '--temporadas',
               str(Path(midia) / f'{sabor.pasta}novela'), '<saida.json>']
    linhas += ['  o texto de cada uma (os trechos e as pausas dos cartões) sai do app:',
               _mostrar(comando, app),
               '  grave com a voz do espanhol e leve ao clone com o preparar_midia_es.dart (que '
               'copia a voz dos capítulos citados no es/novela/temporadas.json)']
    return linhas


if __name__ == '__main__':
    sys.exit(main())
