#!/usr/bin/env python3
"""A voz do Bispo na primeira abertura do app (versão 9, Task 7): a mensagem
que emociona (9 trechos) e as 8 frases da vitrine — gravar, conferir e
embutir.

1. LÊ os 17 textos rodando `dart run tool/primeira_abertura/textos.dart` na
   raiz do app (Task 6, passo 1: imprime `textosNarrados()` em JSON —
   `mensagem-1`…`mensagem-9` e as 8 frases pelo id do quadro). Os textos
   são os aprovados pelo Gregory em 30/11; nada aqui os muda. Total acima de
   1.500 caracteres: recusa. --so-contar mostra o total, o que falta pedir,
   o gasto até aqui e o saldo da ElevenLabs, e para (não grava nada).

2. GRAVA cada texto UMA vez na voz do Bispo (narrar.py: `sintetizar`,
   `MODELO`, `VOZES['catolico']` — «Padre Católico»), em
   <trabalho>/bruto/<id>.mp3, com o <id>.origem ao lado (o sha256 do texto,
   da voz, dos ajustes e do modelo). O que já tem o .origem igual não é
   pedido de novo. TETO DE GASTO: 3.000 caracteres no total, contando as
   regravações (o registro é <trabalho>/gasto.jsonl, uma linha por pedido
   que voltou com áudio). Passou do teto: para antes de pedir e pede nova
   autorização — o teto só sobe mudando TETO neste arquivo, com o "pode" do
   Gregory. O primeiro pedido que falha para o lote (o que já voltou fica).
   Uma tomada regravada guarda a anterior em <id>.anterior.mp3.

3. CONFERE cada mp3 pelo Whisper local (conferir_stt.Whisper: o `small`
   ouve, o `medium` confere o que ele reprova; `comparar` contra o texto).
   O veredito fica em <trabalho>/conferencia.json (pelo sha256 do mp3 e o
   .origem): o que não mudou não é ouvido de novo. O reprovado é listado e
   NADA vai ao app; ele só é regravado com --refazer <id> (gasta). Um
   reprovado que alguém ouviu e achou certo (o viés é do ouvido) passa com
   --aceitar <id>.

4. MONTA a mensagem: 1,0 s de música, os 9 trechos com 0,6 s de silêncio
   entre eles (0,9 s antes do 9º), a música por baixo
   (<app>/assets/audio/musica/aguas-tranquilas-instrumental.m4a, emendada
   em laço com 2 s de cruzamento, volume 0,14), saindo em 3 s depois da
   última palavra; `alimiter` (-1 dBFS, sem nivelar), sem loudnorm; AAC
   mono 64 kbps 44,1 kHz. As marcas (mensagem.json, {"trechos": [ms, …]},
   os 9 inícios) são a soma das durações medidas pelo ffprobe de cada peça
   (os trechos decodificados e os silêncios), não reconhecimento de fala.

5. A VITRINE: cada frase com 0,2 s de silêncio antes e depois, sem música,
   AAC mono 40 kbps 44,1 kHz (vitrine-<id>.m4a).

6. CONFERE e ESCREVE em <app>/assets/primeira_abertura/ (só os 10
   arquivos; nada mais da pasta é tocado): 9 marcas crescentes, a última
   antes do fim do áudio, os 9 áudios somando no máximo 1,0 MB (1.000.000
   bytes). Falhou: nada vai ao app. Depois de escrever, confere de novo
   lendo do app. Nunca faz commit.

A chave da ElevenLabs é lida por narrar.chave_api() só quando há o que
pedir (ou no --so-contar, para o saldo) e nunca é impressa. A pasta de
trabalho ganha um .gitignore com "*": os mp3, os .origem e os registros
nunca vão ao git.

Uso:
  python ferramentas/primeira_abertura.py --app <raiz do app> --so-contar
  python ferramentas/primeira_abertura.py --app <raiz do app>
  python ferramentas/primeira_abertura.py --app <raiz do app> --refazer mensagem-4,santo
  python ferramentas/primeira_abertura.py --app <raiz do app> --aceitar hino
"""
import argparse
import hashlib
import json
import math
import re
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import conferir_stt  # noqa: E402
import narrar  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
TRABALHO_PADRAO = RAIZ / 'ferramentas' / 'primeira-abertura'
SCRIPT_DOS_TEXTOS = 'tool/primeira_abertura/textos.dart'
DART_PADRAO = Path('C:/Users/robot/flutter-sdk/bin/dart.bat')
MUSICA = Path('assets/audio/musica/aguas-tranquilas-instrumental.m4a')
SAIDA = Path('assets/primeira_abertura')

TRECHOS = tuple(f'mensagem-{n}' for n in range(1, 10))
QUADROS_DA_VITRINE = 8
LIMITE_DE_CARACTERES = 1500
TETO = 3000               # caracteres pedidos à ElevenLabs no total, com as regravações
TRADICAO = 'catolico'     # a voz do Bispo no app
NORMALIZACAO = 'auto'

MUSICA_ANTES = 1.0
PAUSA = 0.6
PAUSA_ANTES_DO_ULTIMO = 0.9
SAIDA_DA_MUSICA = 3.0
CRUZAMENTO = 2.0
VOLUME_DA_MUSICA = 0.14
LIMITE_DO_LIMITADOR = 0.891   # -1 dBFS
SILENCIO_DA_VITRINE = 0.2
LIMITE_DE_BYTES = 1_000_000   # os 9 áudios somados

TAXA = 44100
AAC_DA_MENSAGEM = ['-c:a', 'aac', '-b:a', '48k', '-ac', '1', '-ar', str(TAXA),
                   '-movflags', '+faststart', '-map_metadata', '-1']
AAC_DA_VITRINE = ['-c:a', 'aac', '-b:a', '40k', '-ac', '1', '-ar', str(TAXA),
                  '-movflags', '+faststart', '-map_metadata', '-1']
ID_VALIDO = re.compile(r'[a-z0-9]+(?:-[a-z0-9]+)*')


def milhar(n):
    return f'{n:,}'.replace(',', '.')


def _s(segundos):
    return f'{segundos:.2f}'.replace('.', ',')


def _console_tolerante():
    for fluxo in (sys.stdout, sys.stderr):
        try:
            fluxo.reconfigure(errors='replace')
        except (AttributeError, ValueError):
            pass


# ---------------------------------------------------------------------------
# 1. Os textos
# ---------------------------------------------------------------------------

def rodar_dart(app):
    """A saída (bytes) de `dart run tool/primeira_abertura/textos.dart`,
    rodado na raiz do app."""
    script = Path(app) / SCRIPT_DOS_TEXTOS
    if not script.exists():
        sys.exit(f'{SCRIPT_DOS_TEXTOS} ainda não existe em {app} (Task 6, passo 1)')
    dart = shutil.which('dart') or str(DART_PADRAO)
    r = subprocess.run([dart, 'run', SCRIPT_DOS_TEXTOS], cwd=str(app), capture_output=True,
                       timeout=900)
    if r.returncode != 0:
        erro = r.stderr.decode('utf-8', 'replace').strip()[-600:]
        sys.exit(f'dart run {SCRIPT_DOS_TEXTOS} falhou (código {r.returncode}): {erro}')
    return r.stdout


def ler_textos(app, rodar):
    """{id: texto} na ordem mensagem-1…mensagem-9 e depois as 8 frases da
    vitrine (na ordem da saída). Saída que não é a esperada: para e diz o
    que houve (nunca adivinha a codificação nem completa o que falta)."""
    bruto = rodar(app)
    try:
        saida = bruto.decode('utf-8')
    except UnicodeDecodeError:
        sys.exit(f'a saída de {SCRIPT_DOS_TEXTOS} não é UTF-8 (no main do Dart, '
                 '`stdout.encoding = utf8;`, como em tool/midia/texto_narrado.dart)')
    inicio, fim = saida.find('{'), saida.rfind('}')
    if inicio < 0 or fim < inicio:
        sys.exit(f'a saída de {SCRIPT_DOS_TEXTOS} não tem JSON: {saida[:300]!r}')
    try:
        dados = json.loads(saida[inicio:fim + 1])
    except json.JSONDecodeError as e:
        sys.exit(f'a saída de {SCRIPT_DOS_TEXTOS} não é um JSON válido ({e}): {saida[:300]!r}')
    if not isinstance(dados, dict):
        sys.exit(f'a saída de {SCRIPT_DOS_TEXTOS} não é um objeto JSON {{id: texto}}')
    problemas = []
    esperado = len(TRECHOS) + QUADROS_DA_VITRINE
    if len(dados) != esperado:
        problemas.append(f'{len(dados)} textos, e não {esperado}')
    faltam = [t for t in TRECHOS if t not in dados]
    if faltam:
        problemas.append(f'faltam {", ".join(faltam)}')
    vitrine = [k for k in dados if k not in TRECHOS]
    if len(vitrine) != QUADROS_DA_VITRINE:
        problemas.append(f'{len(vitrine)} frases da vitrine, e não {QUADROS_DA_VITRINE}')
    for k, v in dados.items():
        if not ID_VALIDO.fullmatch(k):
            problemas.append(f'id inválido {k!r} (vira nome de arquivo: vitrine-<id>.m4a)')
        if not isinstance(v, str) or not v.strip():
            problemas.append(f'{k}: texto vazio')
    if problemas:
        sys.exit(f'{SCRIPT_DOS_TEXTOS}: ' + '; '.join(problemas))
    return {**{t: dados[t] for t in TRECHOS}, **{k: dados[k] for k in vitrine}}


def contar(textos):
    return sum(len(t) for t in textos.values())


# ---------------------------------------------------------------------------
# 2. Gravar uma vez, com o .origem e o teto
# ---------------------------------------------------------------------------

def origem(texto):
    """O sha256 do texto, da voz, dos ajustes e do modelo (lidos de narrar
    na hora: mudou qualquer um, a tomada não vale mais)."""
    voz = narrar.VOZES[TRADICAO]
    chave = {'texto': texto, 'voice_id': voz['voice_id'],
             'voice_settings': voz['voice_settings'], 'modelo': narrar.MODELO}
    return hashlib.sha256(json.dumps(chave, sort_keys=True, ensure_ascii=False)
                          .encode('utf-8')).hexdigest()


def _bruto(trabalho):
    return Path(trabalho) / 'bruto'


def mp3_de(trabalho, id_):
    return _bruto(trabalho) / f'{id_}.mp3'


def origem_de(trabalho, id_):
    return _bruto(trabalho) / f'{id_}.origem'


def _garantir_trabalho(trabalho):
    trabalho = Path(trabalho)
    _bruto(trabalho).mkdir(parents=True, exist_ok=True)
    ignorar = trabalho / '.gitignore'
    if not ignorar.exists():
        ignorar.write_text('*\n', encoding='utf-8', newline='\n')


def _registro_de_gasto(trabalho):
    return Path(trabalho) / 'gasto.jsonl'


def ler_gasto(trabalho):
    registro = _registro_de_gasto(trabalho)
    if not registro.exists():
        return 0
    return sum(json.loads(linha)['caracteres']
               for linha in registro.read_text(encoding='utf-8').splitlines() if linha.strip())


def registrar_gasto(trabalho, id_, caracteres, pedido):
    _garantir_trabalho(trabalho)
    linha = {'id': id_, 'caracteres': caracteres, 'pedido': pedido,
             'quando': time.strftime('%Y-%m-%dT%H:%M:%S')}
    with open(_registro_de_gasto(trabalho), 'a', encoding='utf-8', newline='\n') as f:
        f.write(json.dumps(linha, ensure_ascii=False) + '\n')


def a_gravar(textos, trabalho, refazer=()):
    """Os ids sem mp3, com o .origem diferente, ou pedidos em --refazer."""
    ids = []
    for id_, texto in textos.items():
        mp3, org = mp3_de(trabalho, id_), origem_de(trabalho, id_)
        igual = (mp3.exists() and org.exists()
                 and org.read_text(encoding='utf-8').strip() == origem(texto))
        if id_ in refazer or not igual:
            ids.append(id_)
    return ids


def _recusa_do_teto(gasto, a_pedir):
    return (f'RECUSADO: o teto de gasto é de {milhar(TETO)} caracteres no total, contando as '
            f'regravações; já foram {milhar(gasto)} e este lote pede {milhar(a_pedir)} '
            f'({milhar(gasto + a_pedir)}). Nada foi pedido. Pare e peça nova autorização ao '
            'Gregory (o teto só sobe mudando TETO em primeira_abertura.py, com o "pode" dele).')


def gravar(textos, ids, trabalho, chave, sintetizador):
    """Pede cada id à voz, um por vez; devolve os ids gravados e se tudo
    deu certo. O gasto é registrado assim que o áudio volta."""
    _garantir_trabalho(trabalho)
    gravados = []
    for n, id_ in enumerate(ids, 1):
        texto = textos[id_]
        gasto = ler_gasto(trabalho)
        if gasto + len(texto) > TETO:
            print(_recusa_do_teto(gasto, len(texto)))
            return gravados, False
        try:
            mp3, pedido = sintetizador(chave, {'id': id_, 'tradicao': TRADICAO, 'texto': texto},
                                       NORMALIZACAO)
        except Exception as e:  # noqa: BLE001
            print(f'[{n}/{len(ids)}] ERRO {id_}: {str(e)[:300]} — o lote parou aqui')
            return gravados, False
        registrar_gasto(trabalho, id_, len(texto), pedido)
        destino = mp3_de(trabalho, id_)
        if destino.exists():
            destino.replace(destino.with_name(f'{id_}.anterior.mp3'))
        parte = destino.with_name(f'{id_}.mp3.parte')
        parte.write_bytes(mp3)
        parte.replace(destino)
        origem_de(trabalho, id_).write_text(origem(texto) + '\n', encoding='utf-8', newline='\n')
        gravados.append(id_)
        print(f'[{n}/{len(ids)}] gravado {id_}: {len(texto)} caracteres, '
              f'{len(mp3) // 1024} KB', flush=True)
    return gravados, True


# ---------------------------------------------------------------------------
# 3. O ouvido
# ---------------------------------------------------------------------------

def _sha256(arquivo):
    return hashlib.sha256(Path(arquivo).read_bytes()).hexdigest()


def conferir(textos, trabalho, obter_ouvido, refeitos=()):
    """{id: resultado do ouvido}. `obter_ouvido()` devolve o ouvido (com
    `avaliar`) e só é chamada se houver o que ouvir: o Whisper carrega os
    modelos ao ser criado."""
    arquivo = Path(trabalho) / 'conferencia.json'
    cache = json.loads(arquivo.read_text(encoding='utf-8')) if arquivo.exists() else {}
    resultados = {}
    ouvido = None
    for id_, texto in textos.items():
        mp3 = mp3_de(trabalho, id_)
        sha, org = _sha256(mp3), origem(texto)
        visto = cache.get(id_)
        if visto and visto['mp3'] == sha and visto['origem'] == org and id_ not in refeitos:
            resultados[id_] = visto['resultado']
            continue
        if ouvido is None:
            ouvido = obter_ouvido()
        print(f'ouvindo {id_}...', flush=True)
        resultado = ouvido.avaliar(mp3, texto)
        cache[id_] = {'mp3': sha, 'origem': org, 'resultado': resultado,
                      'quando': time.strftime('%Y-%m-%dT%H:%M:%S')}
        arquivo.write_text(json.dumps(cache, ensure_ascii=False, indent=1) + '\n',
                           encoding='utf-8', newline='\n')
        resultados[id_] = resultado
    return resultados


def _diferencas(resultado):
    return '; '.join(f'esperado «{d["esperado"]}», ouvido «{d["ouvido"]}»'
                     for d in resultado.get('diferencas') or [])


# ---------------------------------------------------------------------------
# 4 e 5. A montagem
# ---------------------------------------------------------------------------

def _ffmpeg(*args):
    r = subprocess.run(['ffmpeg', '-y', '-v', 'error', *map(str, args)],
                       capture_output=True, text=True, encoding='utf-8', errors='replace')
    if r.returncode != 0:
        raise RuntimeError(f'ffmpeg falhou: {r.stderr.strip()[-600:]}')


def duracao(arquivo):
    """A duração medida pelo ffprobe (narrar.duracao_segundos)."""
    return narrar.duracao_segundos(arquivo)


def decodificar(origem_, destino):
    """PCM 16 bits mono 44,1 kHz: todas as peças no mesmo formato, para a
    emenda sem recodificar e a duração exata."""
    _ffmpeg('-i', origem_, '-vn', '-ac', '1', '-ar', TAXA, '-c:a', 'pcm_s16le', destino)
    return destino


def silencio(destino, segundos):
    _ffmpeg('-f', 'lavfi', '-i', f'anullsrc=r={TAXA}:cl=mono', '-t', f'{segundos}',
            '-c:a', 'pcm_s16le', destino)
    return destino


def calcular_marcas(duracoes, antes=MUSICA_ANTES, pausas=None):
    """(os inícios dos trechos em s, o fim da última palavra em s)."""
    if pausas is None:
        pausas = [PAUSA] * (len(duracoes) - 2) + [PAUSA_ANTES_DO_ULTIMO]
    inicios, t = [], antes
    for n, d in enumerate(duracoes):
        if n:
            t += pausas[n - 1]
        inicios.append(t)
        t += d
    return inicios, t


def _emendar(pecas, destino):
    lista = destino.with_suffix('.txt')
    lista.write_text(''.join("file '" + Path(p).resolve().as_posix().replace("'", "'\\''") + "'\n"
                             for p in pecas), encoding='utf-8', newline='\n')
    _ffmpeg('-f', 'concat', '-safe', '0', '-i', lista, '-c', 'copy', destino)
    return destino


def _filtro_da_mistura(copias, comprimento, fim_da_voz):
    partes = [f'[{n}:a]aformat=sample_fmts=fltp:sample_rates={TAXA}:channel_layouts=mono[m{n}]'
              for n in range(1, copias + 1)]
    atual = 'm1'
    for n in range(2, copias + 1):
        partes.append(f'[{atual}][m{n}]acrossfade=d={CRUZAMENTO}:c1=qsin:c2=qsin[x{n}]')
        atual = f'x{n}'
    partes.append(f'[{atual}]atrim=0:{comprimento:.6f},asetpts=PTS-STARTPTS,'
                  f'volume={VOLUME_DA_MUSICA},'
                  f'afade=t=out:st={fim_da_voz:.6f}:d={SAIDA_DA_MUSICA}[leito]')
    partes.append(f'[0:a]aformat=sample_fmts=fltp:sample_rates={TAXA}:channel_layouts=mono[voz]')
    partes.append(f'[voz][leito]amix=inputs=2:duration=first:dropout_transition=0:normalize=0,'
                  f'alimiter=limit={LIMITE_DO_LIMITADOR}:level=0:latency=1[saida]')
    return ';'.join(partes)


def montar_mensagem(trabalho, musica, pasta, destino):
    """Monta a mensagem em `destino`; devolve (marcas em ms, duração)."""
    pasta = Path(pasta)
    clipes = [decodificar(mp3_de(trabalho, t), pasta / f'{t}.wav') for t in TRECHOS]
    antes = silencio(pasta / 'antes.wav', MUSICA_ANTES)
    pausa = silencio(pasta / 'pausa.wav', PAUSA)
    pausa_do_ultimo = silencio(pasta / 'pausa-do-ultimo.wav', PAUSA_ANTES_DO_ULTIMO)
    depois = silencio(pasta / 'depois.wav', SAIDA_DA_MUSICA)
    duracoes = [duracao(c) for c in clipes]
    d_pausa, d_ultima = duracao(pausa), duracao(pausa_do_ultimo)
    inicios, fim_da_voz = calcular_marcas(
        duracoes, antes=duracao(antes),
        pausas=[d_pausa] * (len(TRECHOS) - 2) + [d_ultima])
    pecas = [antes]
    for n, clipe in enumerate(clipes):
        if n:
            pecas.append(pausa_do_ultimo if n == len(clipes) - 1 else pausa)
        pecas.append(clipe)
    pecas.append(depois)
    voz = _emendar(pecas, pasta / 'voz.wav')
    comprimento = fim_da_voz + duracao(depois)
    if abs(duracao(voz) - comprimento) > 0.01:
        raise RuntimeError(f'a voz emendada tem {_s(duracao(voz))} s, e a soma das peças dá '
                           f'{_s(comprimento)} s')
    d_musica = duracao(musica)
    if d_musica <= CRUZAMENTO:
        raise RuntimeError(f'a música tem {_s(d_musica)} s: curta demais para o laço')
    copias = max(1, math.ceil((comprimento - CRUZAMENTO) / (d_musica - CRUZAMENTO)))
    entradas = ['-i', voz]
    for _ in range(copias):
        entradas += ['-i', musica]
    _ffmpeg(*entradas, '-filter_complex', _filtro_da_mistura(copias, comprimento, fim_da_voz),
            '-map', '[saida]', *AAC_DA_MENSAGEM, destino)
    for t, d, i in zip(TRECHOS, duracoes, inicios):
        print(f'  {t}: começa em {_s(i)} s, {_s(d)} s de voz')
    print(f'  a música: {copias} volta(s) de {_s(d_musica)} s com {_s(CRUZAMENTO)} s de '
          f'cruzamento; a última palavra em {_s(fim_da_voz)} s, o fim em {_s(comprimento)} s')
    return [round(i * 1000) for i in inicios], duracao(destino)


def montar_frase(trabalho, id_, pasta, destino):
    wav = decodificar(mp3_de(trabalho, id_), Path(pasta) / f'{id_}.wav')
    ms = round(SILENCIO_DA_VITRINE * 1000)
    _ffmpeg('-i', wav, '-af', f'adelay=delays={ms}:all=1,apad=pad_dur={SILENCIO_DA_VITRINE}',
            *AAC_DA_VITRINE, destino)
    return destino


# ---------------------------------------------------------------------------
# 6. A conferência da saída e a escrita no app
# ---------------------------------------------------------------------------

def conferir_saida(marcas_ms, duracao_s, tamanhos):
    problemas = []
    if len(marcas_ms) != len(TRECHOS):
        problemas.append(f'a mensagem tem {len(marcas_ms)} marcas, e não {len(TRECHOS)}')
    if any(b <= a for a, b in zip(marcas_ms, marcas_ms[1:])):
        problemas.append(f'as marcas não são crescentes: {marcas_ms}')
    if marcas_ms and marcas_ms[-1] / 1000 >= duracao_s:
        problemas.append(f'a última marca ({_s(marcas_ms[-1] / 1000)} s) não fica antes do fim '
                         f'do áudio ({_s(duracao_s)} s)')
    total = sum(tamanhos)
    if total > LIMITE_DE_BYTES:
        problemas.append(f'os áudios somam {milhar(total)} bytes, acima de 1,0 MB '
                         f'({milhar(LIMITE_DE_BYTES)} bytes)')
    return problemas


def _json_das_marcas(marcas_ms):
    return json.dumps({'trechos': marcas_ms}) + '\n'


def _ler_saida_no_app(app, vitrine):
    pasta = Path(app) / SAIDA
    marcas = json.loads((pasta / 'mensagem.json').read_text(encoding='utf-8'))['trechos']
    audios = [pasta / 'mensagem.m4a'] + [pasta / f'vitrine-{q}.m4a' for q in vitrine]
    return marcas, duracao(pasta / 'mensagem.m4a'), [a.stat().st_size for a in audios]


def montar_e_escrever(textos, trabalho, app, musica):
    vitrine = [k for k in textos if k not in TRECHOS]
    with tempfile.TemporaryDirectory(prefix='primeira-abertura-') as tmp:
        tmp = Path(tmp)
        prontos = tmp / 'prontos'
        prontos.mkdir()
        print('montando a mensagem...', flush=True)
        marcas, d_mensagem = montar_mensagem(trabalho, musica, tmp, prontos / 'mensagem.m4a')
        (prontos / 'mensagem.json').write_text(_json_das_marcas(marcas), encoding='utf-8',
                                               newline='\n')
        print('montando a vitrine...', flush=True)
        for q in vitrine:
            montar_frase(trabalho, q, tmp, prontos / f'vitrine-{q}.m4a')
        audios = [prontos / 'mensagem.m4a'] + [prontos / f'vitrine-{q}.m4a' for q in vitrine]
        problemas = conferir_saida(marcas, d_mensagem, [a.stat().st_size for a in audios])
        if problemas:
            print('a saída NÃO passou na conferência — nada foi escrito no app:')
            for p in problemas:
                print(f'  - {p}')
            return 1
        destino = Path(app) / SAIDA
        destino.mkdir(parents=True, exist_ok=True)
        for arquivo in audios + [prontos / 'mensagem.json']:
            parte = destino / f'{arquivo.name}.parte'
            shutil.copyfile(arquivo, parte)
            parte.replace(destino / arquivo.name)
    marcas, d_mensagem, tamanhos = _ler_saida_no_app(app, vitrine)
    problemas = conferir_saida(marcas, d_mensagem, tamanhos)
    if problemas:
        print(f'os arquivos escritos em {destino} NÃO passaram na conferência:')
        for p in problemas:
            print(f'  - {p}')
        return 1
    print(f'escrito em {destino}:')
    nomes = ['mensagem.m4a'] + [f'vitrine-{q}.m4a' for q in vitrine]
    for nome, tamanho in zip(nomes, tamanhos):
        extra = f', {_s(d_mensagem)} s' if nome == 'mensagem.m4a' else \
            f', {_s(duracao(destino / nome))} s'
        print(f'  {nome}: {milhar(tamanho)} bytes{extra}')
    print(f'  mensagem.json: {{"trechos": {marcas}}}')
    print(f'áudio no total: {milhar(sum(tamanhos))} bytes (limite {milhar(LIMITE_DE_BYTES)}); '
          f'9 marcas crescentes, a última em {_s(marcas[-1] / 1000)} s, o áudio termina em '
          f'{_s(d_mensagem)} s')
    return 0


# ---------------------------------------------------------------------------

def _ids(valor):
    return [i.strip() for i in (valor or '').split(',') if i.strip()]


def _argumentos(argv):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0])
    ap.add_argument('--app', required=True, help='a raiz do app (onde roda o textos.dart)')
    ap.add_argument('--so-contar', action='store_true',
                    help='mostra o total, o gasto e o saldo, e para (não grava nada)')
    ap.add_argument('--refazer', help='ids a regravar mesmo com o .origem igual (gasta)')
    ap.add_argument('--aceitar', help='ids reprovados pelo ouvido que alguém ouviu e aceitou')
    ap.add_argument('--trabalho', default=str(TRABALHO_PADRAO),
                    help='a pasta dos mp3 brutos, dos .origem e dos registros')
    return ap.parse_args(argv)


def _mostrar_saldo(s, prefixo='saldo da ElevenLabs'):
    if s:
        print(f'{prefixo}: plano {s["plano"]}, {milhar(s["usados"] or 0)} usados de '
              f'{milhar(s["limite"] or 0)}, restam {milhar(s["restam"])}')
    else:
        print(f'{prefixo}: a ElevenLabs não respondeu com a chave (veja o aviso acima)')


def main(argv=None, sintetizador=None, ouvido=None, rodar=None, ler_chave=None,
         consultar_saldo=None):
    _console_tolerante()
    args = _argumentos(argv)
    sintetizador = sintetizador or narrar.sintetizar
    ler_chave = ler_chave or narrar.chave_api
    consultar_saldo = consultar_saldo or narrar.saldo
    obter_ouvido = (lambda: ouvido) if ouvido is not None else conferir_stt.Whisper
    app = Path(args.app).absolute()
    trabalho = Path(args.trabalho).absolute()
    musica = app / MUSICA
    if not (app / 'pubspec.yaml').exists():
        print(f'{app} não é a raiz do app (falta o pubspec.yaml)')
        return 1
    if not musica.exists():
        print(f'falta a música do app: {musica}')
        return 1

    textos = ler_textos(app, rodar or rodar_dart)
    total = contar(textos)
    print(f'textos: {len(textos)} ({len(TRECHOS)} trechos da mensagem e '
          f'{len(textos) - len(TRECHOS)} frases da vitrine), {milhar(total)} caracteres '
          f'(limite {milhar(LIMITE_DE_CARACTERES)})')
    if total > LIMITE_DE_CARACTERES:
        print(f'RECUSADO: {milhar(total)} caracteres passam do limite de '
              f'{milhar(LIMITE_DE_CARACTERES)}. Nada foi pedido.')
        return 1
    refazer, aceitar = _ids(args.refazer), _ids(args.aceitar)
    desconhecidos = [i for i in refazer + aceitar if i not in textos]
    if desconhecidos:
        print(f'ids que não estão nos textos: {", ".join(desconhecidos)} (os ids: '
              f'{", ".join(textos)})')
        return 1

    pedir = a_gravar(textos, trabalho, refazer)
    a_pedir = sum(len(textos[i]) for i in pedir)
    gasto = ler_gasto(trabalho)
    print(f'a pedir agora: {len(pedir)} texto(s), {milhar(a_pedir)} caracteres'
          + (f' ({", ".join(pedir)})' if pedir and len(pedir) < len(textos) else '')
          + f'; gasto até aqui: {milhar(gasto)} de {milhar(TETO)} (o teto, contando regravações)')
    if args.so_contar:
        _mostrar_saldo(consultar_saldo(ler_chave()))
        return 0

    refeitos = []
    if pedir:
        if gasto + a_pedir > TETO:
            print(_recusa_do_teto(gasto, a_pedir))
            return 1
        chave = ler_chave()
        s = consultar_saldo(chave)
        _mostrar_saldo(s)
        if s is None:
            print('sem chave válida: troque a chave e rode de novo. Nada foi pedido.')
            return 1
        if a_pedir > s['restam']:
            print(f'o saldo ({milhar(s["restam"])}) não cobre este lote ({milhar(a_pedir)}). '
                  'Nada foi pedido.')
            return 1
        refeitos, tudo_certo = gravar(textos, pedir, trabalho, chave, sintetizador)
        gasto_agora = ler_gasto(trabalho)
        print(f'gasto nesta rodada: {milhar(gasto_agora - gasto)} caracteres; no total: '
              f'{milhar(gasto_agora)} de {milhar(TETO)}')
        _mostrar_saldo(consultar_saldo(chave), 'saldo depois')
        if not tudo_certo:
            print('nada foi montado nem escrito no app.')
            return 1

    print('conferindo pelo ouvido (Whisper local)...', flush=True)
    resultados = conferir(textos, trabalho, obter_ouvido, refeitos)
    reprovados = []
    for id_, r in resultados.items():
        if r.get('aprovado'):
            marca = 'ok       '
        elif id_ in aceitar:
            marca = 'aceito   '
        else:
            marca = 'REPROVADO'
            reprovados.append(id_)
        modelo = f' ({r["modelo"]})' if r.get('modelo') else ''
        leves = f', {len(r["toleradas"])} tolerada(s)' if r.get('toleradas') else ''
        duvidas = f', {len(r["duvidas"])} dúvida(s)' if r.get('duvidas') else ''
        print(f'  {marca} {id_}: semelhança {r.get("semelhanca")}{modelo}{leves}{duvidas}')
        if not r.get('aprovado'):
            print(f'            {_diferencas(r)}')
            if r.get('ouvido'):
                print(f'            ouvido: «{r["ouvido"]}»')
    aceitos = [i for i in aceitar if not resultados[i].get('aprovado')]
    for i in aceitos:
        print(f'  {i}: reprovado pelo ouvido e aceito à mão (--aceitar)')
    if reprovados:
        custo = sum(len(textos[i]) for i in reprovados)
        print(f'{len(reprovados)} reprovado(s): {", ".join(reprovados)} — nada foi montado nem '
              'escrito no app.')
        print(f'regravar ({milhar(custo)} caracteres, dentro do teto): python '
              f'ferramentas/primeira_abertura.py --app "{app}" --refazer {",".join(reprovados)}')
        print('ou, se alguém ouviu e está certo: --aceitar ' + ','.join(reprovados))
        return 1

    return montar_e_escrever(textos, trabalho, app, musica)


if __name__ == '__main__':
    sys.exit(main())
