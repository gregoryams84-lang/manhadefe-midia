#!/usr/bin/env python3
"""Os áudios de tudo o que tem voz na versão 11 do app: a Oração para a Hora
Difícil (30 situações), a Voz na Madrugada (16 temas), a Novena, a Companhia no
Luto, a Bíblia Sem Óculos (Marcos), o Terço Acompanhado e o Culto em casa.

A única fonte dos textos são os JSON do app (--app): assets/content/agora/
{catolico,evangelico}/ e, no espanhol, espanhol/conteudo/agora/catolico/. O
repositório do app é só LIDO. O arquivo que a variante não tem (o culto é só do
evangélico; o terço, do católico) é pulado, e a tela diz qual.

As três variantes:
  pt-catolico    a voz do Bispo na ElevenLabs (narrar.VOZES['catolico']). PAGA:
                 só gera com --gastar, e só depois do "pode" do Gregory.
  pt-evangelico  o Antonio, no motor grátis da Microsoft (voz_microsoft.py). Ele
                 não lê <break>: cada passagem é um pedido e as pausas entram
                 como silêncio exato. Nunca consulta chave nem saldo.
  es             a voz do senhor A, gravada no Kaggle (no repositório do app:
                 espanhol/ferramentas/kaggle/rodar_historias.py --textos). Aqui só
                 se normaliza, confere e indexa os FLAC de --es-audios.

O TEXTO FALADO: entre parágrafos, 0,8 s; as reticências viram pausa de 1,5 s, e
de 2,5 s na Madrugada (a Madrugada e o Luto também são lidos mais devagar). O
parágrafo «## …» é um subtítulo da tela: não é falado, vira pausa de 2 s.
Cada texto vai em TRECHOS de até 1.200 caracteres, cortados só entre
parágrafos: o trecho que o ouvido reprova é refeito sozinho, a ElevenLabs não
recebe 40 pausas num pedido só (muitas deixam a voz instável), e o Whisper
confere melhor um áudio curto.

A MONTAGEM: o texto com "fala" (o culto e o terço) não vem dos parágrafos da
tela, e sim dessa lista, na ordem: cada fala é um trecho, com a mesma conferência
dos outros; {"pausaS"} é silêncio; {"hino"} é o hinos/<id>.m4a deste repositório,
2 dB abaixo da voz, que não passa pelo Whisper; {"oracao"} é uma das "fixas" do
terço, gravada uma vez e reaproveitada pelos quatro conjuntos. A que se repete tem
mais de uma leitura (LEITURAS), alternadas: 53 Ave-Marias iguais soam a máquina.

O CORO: em português, três vozes grátis da Microsoft (VOZES_DO_CORO), cada uma
gravada e conferida sozinha, levadas ao mesmo andamento e somadas com 40 ms entre
uma e outra. Só o guia é a voz do Bispo. Em espanhol o coro é o próprio senhor A,
e o Kaggle entrega um FLAC por fala (nome_da_fala; os nomes são os que o
narracao_es.py --agora dá). --amostra-do-terco grava e monta só uma dezena, em
<trabalho>/amostra, para o dono ouvir antes do lote; o terço aproveita o que ela
gravou.

A RODADA, na ordem: tudo o que é grátis, de todos os tipos; depois o resto, por
tipo (na ordem de TIPOS) e por número. --tipos e --ids escolhem uma parte. Para
cada trecho:
  1. (voz paga) consulta o saldo e o teto da rodada (--teto); antes de começar
     um texto, ele tem de caber inteiro; não coube: para limpo, com 3;
  2. gera, guarda o áudio no disco e só então confere — o que foi pago não se
     perde se a máquina cair (na voz paga, o MP3 bruto, antes de decodificar);
  3. confere a duração (o fim cortado sem aviso, a voz que travou) e as palavras
     (os dois ouvidos do Whisper local de conferir_stt.py, por janelas cortadas
     no silêncio: no áudio longo o Whisper pula e repete pedaços);
  4. reprovado: refaz até 2 vezes, cada uma passando pelo saldo. Sobrou: o texto
     fica FORA do índice e não gasta de novo sozinho (só --refazer-reprovados,
     que nunca grava por cima das tentativas anteriores). Na voz paga, reprovar
     de novo na MESMA palavra para o texto: é caso de ouvido humano, não de
     pagar a terceira.

A VOZ PAGA NUNCA É PEDIDA DUAS VEZES ÀS CEGAS: um só POST por tentativa. Só se
repete o que com certeza não foi cobrado (HTTP 429, conexão que não abriu). Com a
resposta incerta (tempo esgotado, queda no meio, HTTP 5xx) a rodada PARA e diz
«pode ter sido cobrado». O trecho fica «pedido» no estado, gravado ANTES do POST,
e só --repetir-incertos o pede de novo (confira antes o histórico da ElevenLabs).

O ACEITE À MÃO (--aceites, padrão ferramentas/narracao/agora-aceitos.txt), para o
trecho que o Whisper insiste em ouvir errado: uma linha
  chave do trecho | sha256 do áudio ouvido | motivo
A ferramenta mostra a linha pronta ao reprovar. Vale só para aquele áudio e aquele
texto, dispensa só o Whisper, nunca a duração, e serve também ao espanhol (lá, a
chave é a do texto e o sha é o do FLAC).
Com todos os trechos aprovados, junta, leva a -17 LUFS e codifica em AAC mono
32 kbps 44,1 kHz. O estado fica em <trabalho>/estado.json (escrita atômica):
rodar de novo continua de onde parou; o texto ou a voz que mudou é refeito.

Em <trabalho> (padrão: ferramentas/agora/<variante>, com um .gitignore "*"):
  estado.json, trechos/*.wav, prontos/<id>-<sha8>.m4a e indice.json — a PRÉVIA
  do índice, só com o que está pronto. Os áudios vão ao R2, nunca ao git.

--simular (o padrão): mostra o que subiria; não sobe nada nem toca no índice do
repositório. ATENÇÃO: simular é sobre publicar; com --gastar, a voz paga gasta
(até --teto N caracteres por rodada, contando as refações).
--publicar (SÓ com o "pode" do Gregory): não gera nada; mostra a lista, sobe ao
R2 o que está pronto (nunca sobrescreve), confere cada um pela URL pública e só
então escreve agora/indice.json (es/agora/indice.json no espanhol), mantendo as
entradas das outras vozes. Antes, baixa o índice que está no ar e recusa se o
local perderia alguma entrada dele. Nunca faz commit nem push.

O texto que mudou depois de publicado sai no aviso «no ar com o texto antigo».

O índice tem o formato do das histórias (chave "historias"; id, n, titulo,
duracaoS, tradicoes, arquivo, bytes, sha256), com id `hd-c-05`, `md-e-01`,
`hd-c-m1`: as regras de ColecaoDeAudios.oracaoAgora (lib/historias/historia.dart).

Uso:
  python ferramentas/oracao_agora.py --app <repo> --variante pt-catolico --so-contar [--sem-saldo]
  python ferramentas/oracao_agora.py --app <repo> --variante pt-catolico --ids hora-dificil-05 --gastar --teto 5000
  python ferramentas/oracao_agora.py --app <repo> --variante pt-evangelico [--tipos novena,luto,biblia,culto]
  python ferramentas/oracao_agora.py --app <repo> --variante pt-catolico --amostra-do-terco --gastar --teto 3000
  python ferramentas/oracao_agora.py --app <repo> --variante es --es-audios <saida>/kaggle/historias
  python ferramentas/oracao_agora.py --app <repo> --variante pt-evangelico --publicar    # só com o "pode"

Sai com 0 (tudo feito), 3 (parou limpo por saldo ou teto, sobrou reprovado ou
falta áudio) ou 1 (erro).
"""
import argparse
import hashlib
import http.client
import json
import os
import re
import subprocess
import sys
import tempfile
import time
import urllib.error
import wave
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import conferir_servidor  # noqa: E402
import conferir_stt  # noqa: E402
import narrar  # noqa: E402
import preparar_historia as ph  # noqa: E402
import publicar_temporada as pt  # noqa: E402
import voz_microsoft as vm  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
TRABALHO_PADRAO = RAIZ / 'ferramentas' / 'agora'
ACEITES_PADRAO = RAIZ / 'ferramentas' / 'narracao' / 'agora-aceitos.txt'

# Cada tipo é o nome do JSON e o começo do id do texto; a ordem é a de gravar.
HORA_DIFICIL, MADRUGADA, NOVENA, LUTO = 'hora-dificil', 'madrugada', 'novena', 'luto'
BIBLIA, TERCO, CULTO = 'marcos', 'terco', 'culto'
TIPOS = {HORA_DIFICIL: 'hd', MADRUGADA: 'md', NOVENA: 'nv', LUTO: 'lt', BIBLIA: 'mc', TERCO: 'tc', CULTO: 'cu'}
NOMES = {HORA_DIFICIL: 'Hora Difícil', MADRUGADA: 'Madrugada', NOVENA: 'Novena', LUTO: 'Luto',
         BIBLIA: 'Bíblia', TERCO: 'Terço', CULTO: 'Culto'}
SEMPRE_HA = (HORA_DIFICIL, MADRUGADA)     # sem um destes, a pasta do app é que está errada
SO_NA_TRADICAO = {'tc': 'c', 'cu': 'e'}

PAUSA_DO_PARAGRAFO = 0.8
PAUSA_DO_SUBTITULO = 2.0
PAUSA_DAS_RETICENCIAS = {**dict.fromkeys(TIPOS, 1.5), MADRUGADA: 2.5}
TETO_DO_TRECHO = 1200          # caracteres, com as tags de pausa
# Todos falam no ritmo dos cartões (0,85 na voz do Bispo), menos a Madrugada e o
# Luto, mais devagar (a ElevenLabs aceita speed de 0,7 a 1,2). O 0,80 do Luto é o
# que corresponde aos -18% do Antonio; o 0,9 do plano seria mais RÁPIDO que 0,85.
# As orações do terço vão mais ligeiras do que as falas dele: no ritmo dos cartões,
# 53 Ave-Marias passariam de meia hora.
ORACAO = 'oracao'              # o ritmo delas (não é um tipo de texto)
SPEED_DO_BISPO = {MADRUGADA: 0.78, LUTO: 0.80, ORACAO: 1.0}
VELOCIDADE_MICROSOFT = {**dict.fromkeys(TIPOS, vm.VELOCIDADE), MADRUGADA: '-20%', LUTO: '-18%'}

# O coro do terço. Em espanhol não há outra voz com licença: é o próprio guia.
VOZES_DO_CORO = {'pt': ('pt-BR-AntonioNeural', 'pt-BR-FranciscaNeural', 'pt-BR-ThalitaMultilingualNeural')}
ATRASO_DO_CORO = 0.04          # segundos entre uma voz e a seguinte
# A Microsoft devolve sempre o mesmo áudio para o mesmo pedido: as leituras do
# coro só são diferentes porque o andamento muda.
VELOCIDADES_DO_CORO = ('+0%', '-4%', '+4%', '-2%')
LEITURAS = {'ave-maria': 4, 'pai-nosso': 2, 'padre-nuestro': 2, 'gloria': 2, 'fatima': 2}     # as outras, uma
PAUSA_ENTRE_ORACOES = 0.4      # dentro da oração, o coro entra logo depois do guia

REFAZER = 2                    # novas tentativas de um trecho reprovado
CARACTERES_POR_SEGUNDO = (6.0, 24.0)   # da fala, sem as pausas
FALA_CURTA = 20                # caracteres: abaixo disto a conta por segundo engana («Amém.»),
FALA_CURTA_MAXIMO = 5.0        # e o que reprova por lenta é passar destes segundos
ERROS_SEGUIDOS = 2             # da voz: depois disso, a rodada para
TENTATIVAS_SEM_CUSTO = 5       # HTTP 429 ou conexão que não abriu
TEMPO_DA_RESPOSTA = 300        # segundos
# As recusas da ElevenLabs que não geram áudio nenhum (nem cobrança).
RECUSADO_SEM_COBRAR = {400, 401, 402, 403, 404, 405, 413, 415, 422, 429}
LUFS = -17.0
# Na montagem, a voz e o hino se acertam num nível baixo, sem estourar; o
# finalizar leva o conjunto a -17, e o hino fica em -19.
LUFS_DA_MONTAGEM = -23.0
HINO_ABAIXO_DA_VOZ = 2.0
# Some 1 ao mudar a mistura (somar, nivelar, montar, ATRASO_DO_CORO, os níveis): o
# culto e o terço são montados de novo, com as falas que já existem.
VERSAO_DA_MONTAGEM = 1
FOLGA_DO_NIVEL = 1.0
FOLGA_DA_DURACAO = 0.1

JANELA_DO_OUVIDO = 28.0        # segundos (o Whisper ouve de 30 em 30)
SILENCIO_DO_CORTE = 0.4
QUIETO_DB = -45.0

CAMPOS = {'id', 'n', 'titulo', 'duracaoS', 'tradicoes', 'arquivo', 'bytes', 'sha256'}
_ID = re.compile(rf'({"|".join(TIPOS.values())})-(c|e)-(\d{{2}}|m\d)', re.ASCII)
_ID_DO_TEXTO = re.compile(rf'({"|".join(TIPOS)})-(\d{{2}}|m\d)', re.ASCII)
_ID_DO_HINO = re.compile(r'[a-z0-9-]+', re.ASCII)
_SHA256 = re.compile(r'[0-9a-f]{64}', re.ASCII)
_RETICENCIAS = re.compile(r'\s*(?:…|\.{3,})+([”"»]?)[.,;:]*\s*')


@dataclass(frozen=True)
class Variante:
    nome: str
    lingua: str
    tradicao: str
    textos: str               # a pasta dos JSON no repositório do app

    @property
    def letra(self):
        return self.tradicao[0]

    @property
    def pasta(self):
        """A pasta no servidor e no repositório de mídia."""
        return 'es/agora/' if self.lingua == 'es' else 'agora/'

    @property
    def indice(self):
        return Path(self.pasta) / 'indice.json'


VARIANTES = {v.nome: v for v in (
    Variante('pt-catolico', 'pt', 'catolico', 'assets/content/agora/catolico'),
    Variante('pt-evangelico', 'pt', 'evangelico', 'assets/content/agora/evangelico'),
    Variante('es', 'es', 'catolico', 'espanhol/conteudo/agora/catolico'))}


# ---------------------------------------------------------------------------
# O texto
# ---------------------------------------------------------------------------

def _subtitulo(paragrafo):
    return paragrafo.lstrip().startswith('## ')


def _passagens(paragrafos, tipo):
    """[[fala, pausa depois em segundos]]; a última com 0. Reticências no fim (ou no
    começo) de um parágrafo não somam com a pausa dele: vale a maior — a
    ElevenLabs só aceita até 3 s por pausa. O subtítulo («## …») é só a pausa."""
    saida = []
    for paragrafo in paragrafos:
        if _subtitulo(paragrafo):
            if saida:
                saida[-1][1] = max(saida[-1][1], PAUSA_DO_SUBTITULO)
            continue
        partes = _RETICENCIAS.split(re.sub(r'\s+', ' ', paragrafo).strip())
        # split com um grupo: fala, aspa que fecha, fala, aspa que fecha, …, fala
        for k in range(0, len(partes), 2):
            ultima = k + 1 >= len(partes)
            fala = (partes[k] + ('' if ultima else partes[k + 1])).strip()
            pausa = PAUSA_DO_PARAGRAFO if ultima else PAUSA_DAS_RETICENCIAS[tipo]
            if fala:
                saida.append([fala, pausa])
            elif saida:
                saida[-1][1] = max(saida[-1][1], pausa)
    if saida:
        saida[-1][1] = 0
    return saida


def _com_tags(passagens):
    return ''.join(fala + (f'<break time="{pausa}s"/>' if pausa else '') for fala, pausa in passagens)


def texto_falado(paragrafos, tipo):
    """O texto como a voz o recebe, com as pausas em <break time="…"/>."""
    return _com_tags(_passagens(paragrafos, tipo))


def dividir(paragrafos, tipo, teto=TETO_DO_TRECHO):
    """[{"texto" (com as tags), "pausa" (o silêncio depois dele)}]: trechos de até
    `teto` caracteres e tamanho parecido, cortados só entre parágrafos."""
    tag = len(f'<break time="{PAUSA_DO_PARAGRAFO}s"/>')
    tamanhos = [0 if _subtitulo(p) else len(texto_falado([p], tipo)) + tag for p in paragrafos]
    # A melhor divisão dos parágrafos até o j: o menor número de trechos e, entre
    # essas, a mais parelha (um resto de uma frase só sairia com outra entonação).
    melhor = [(0, 0, [])]
    for j in range(1, len(paragrafos) + 1):
        opcoes, soma = [], -tag
        for i in range(j - 1, -1, -1):
            soma += tamanhos[i]
            if soma > teto and i < j - 1:
                break
            n, quadrados, cortes = melhor[i]
            opcoes.append((n + 1, quadrados + soma * soma, cortes + [(i, j)]))
        melhor.append(min(opcoes))
    grupos = [paragrafos[i:j] for i, j in melhor[-1][2]]
    # A pausa entre dois trechos é a que o texto inteiro teria ali.
    todas, trechos, i = _passagens(paragrafos, tipo), [], 0
    for grupo in grupos:
        n = len(_passagens(grupo, tipo))
        if not n:
            continue
        fatia = todas[i:i + n]
        i += n
        trechos.append({'texto': _com_tags(fatia[:-1] + [[fatia[-1][0], 0]]), 'pausa': fatia[-1][1]})
    return trechos


def _partes(partes, tipo, coro, leitura=1, **mais):
    """Os passos de uma lista de {"voz", "texto"}. O coro é um trecho por voz de `coro`
    (sem nenhuma, é a voz do guia)."""
    passos = []
    for p in partes if isinstance(partes, list) else []:
        if not isinstance(p, dict) or set(p) != {'voz', 'texto'} or p['voz'] not in ('guia', 'coro') or \
                not isinstance(p['texto'], str) or not p['texto'].strip():
            raise ValueError(f'"fala": não sei falar {json.dumps(p, ensure_ascii=False)[:120]}')
        x = {'texto': texto_falado([p['texto']], tipo), 'pausa': 0, **mais}
        if leitura > 1:
            x['leitura'] = leitura
        vozes = coro if p['voz'] == 'coro' else ()
        passos.append({'falas': [dict(x, voz=v) for v in vozes] or [x], 'pausa': 0})
    if not passos:
        raise ValueError('"fala": uma parte sem nada para falar')
    return passos


def _ler_fala(fala, tipo, fixas=None, coro=()):
    """Os passos da montagem, da lista "fala" do JSON: {"falas": [os trechos que soam
    juntos] ou "hino": id, "pausa": o silêncio depois}. Entre dois passos, a pausa do
    parágrafo; {"pausaS"} fica no lugar dela, se for maior. `fixas`: as orações do
    terço, {nome: [{"voz", "texto"}]}."""
    passos, vezes_de = [], {}

    def vezes(p):
        if not ph._inteiro(p['vezes']) or p['vezes'] <= 0:
            raise ValueError(f'"fala": "vezes" tem de ser inteiro > 0 em {json.dumps(p, ensure_ascii=False)[:120]}')
        return range(p['vezes'])

    for p in fala:
        campos = set(p) if isinstance(p, dict) else set()
        if passos and (campos == {'voz', 'texto'} or 'hino' in campos):
            passos[-1]['pausa'] = max(passos[-1]['pausa'], PAUSA_DO_PARAGRAFO)
        if campos == {'voz', 'texto'}:
            passos += _partes([p], tipo, coro)
            passos[-1]['pausa'] = PAUSA_DO_PARAGRAFO
        elif campos == {'pausaS'} and ph._inteiro(p['pausaS']) and p['pausaS'] > 0:
            if passos:
                passos[-1]['pausa'] = max(passos[-1]['pausa'], p['pausaS'])
        elif campos == {'hino', 'vezes'} and _ID_DO_HINO.fullmatch(str(p['hino'])):
            passos += [{'hino': p['hino'], 'pausa': PAUSA_DO_PARAGRAFO} for _ in vezes(p)]
        elif campos == {'oracao', 'vezes'} and p['oracao'] in (fixas or {}):
            nome = p['oracao']
            for _ in vezes(p):
                leitura = vezes_de.get(nome, 0) % LEITURAS.get(nome, 1) + 1
                vezes_de[nome] = vezes_de.get(nome, 0) + 1
                passos += _partes(fixas[nome], tipo, coro, leitura, ritmo=ORACAO)
                passos[-1]['pausa'] = PAUSA_ENTRE_ORACOES
        else:
            raise ValueError(f'"fala": não sei montar {json.dumps(p, ensure_ascii=False)[:120]}')
    if not any('falas' in p for p in passos):
        raise ValueError('"fala": não há nada para falar')
    passos[-1]['pausa'] = 0
    return tuple(passos)


def _quem(trecho):
    """O que faz de um trecho da montagem outra gravação."""
    return trecho.get('voz'), trecho.get('ritmo'), trecho['texto'], trecho.get('leitura', 1)


def nome_da_fala(trecho):
    """O FLAC de uma fala do terço em espanhol, sem o .flac. Só as letras do texto contam:
    é a mesma conta de narracao_es.py (no repositório do app)."""
    letras = ''.join(c for c in vm.texto_sem_tags(trecho['texto']).lower() if c.isalnum())
    return f'tc-c-{hashlib.sha256(letras.encode("utf-8")).hexdigest()[:10]}-{trecho.get("leitura", 1)}'


@dataclass(frozen=True)
class Texto:
    origem: str               # hora-dificil-05
    letra: str
    tipo: str
    n: int
    titulo: str
    gratis: bool
    paragrafos: tuple
    passos: tuple = ()        # a montagem, nos textos com "fala"

    @classmethod
    def do_json(cls, o, letra, fixas=None, coro=()):
        m = _ID_DO_TEXTO.fullmatch(str(o.get('id')))
        if not m:
            raise ValueError(f'id de oração fora do formato: {o.get("id")!r}')
        paragrafos = o.get('texto')
        if not isinstance(paragrafos, list) or not paragrafos or \
                any(not isinstance(p, str) or not p.strip() for p in paragrafos):
            raise ValueError(f'{o["id"]}: "texto" tem de ser uma lista de parágrafos')
        if not ph._inteiro(o.get('n')) or not isinstance(o.get('titulo'), str) or not o['titulo'].strip():
            raise ValueError(f'{o["id"]}: sem "n" ou sem "titulo"')
        try:
            passos = _ler_fala(o['fala'], m.group(1), fixas, coro) if 'fala' in o else ()
        except ValueError as e:
            raise ValueError(f'{o["id"]}: {e}') from None
        return cls(o['id'], letra, m.group(1), o['n'], o['titulo'].strip(), o.get('gratis') is True,
                   tuple(paragrafos), passos)

    @property
    def id(self):
        """O id do áudio (OracaoAgora.idDoAudio, no app)."""
        return f'{TIPOS[self.tipo]}-{self.letra}-{self.origem.rsplit("-", 1)[1]}'

    @cached_property
    def trechos(self):
        """O que se grava, cada coisa uma vez."""
        if not self.passos:
            return dividir(self.paragrafos, self.tipo)
        vistos = {}
        for passo in self.passos:
            for x in passo.get('falas', ()):
                vistos.setdefault(_quem(x), x)
        return list(vistos.values())

    @property
    def custo(self):
        """Os caracteres que a voz recebe (as tags de pausa também contam). O coro é
        sempre grátis: não entra."""
        return sum(len(t['texto']) for t in self.trechos if not t.get('voz'))

    @property
    def fala(self):
        if self.passos:
            return ' '.join(vm.texto_sem_tags(x['texto']) for x in self.trechos if not x.get('voz'))
        return vm.texto_sem_tags(texto_falado(self.paragrafos, self.tipo))

    @property
    def hinos(self):
        return sorted({p['hino'] for p in self.passos if 'hino' in p})


def ordem(textos):
    """Tudo o que é grátis e depois o resto; em cada parte, por tipo e por número."""
    tipos = list(TIPOS)
    return sorted(textos, key=lambda t: (not t.gratis, tipos.index(t.tipo), t.n))


def _oracoes(dados):
    """As orações de um JSON do app: em grupos (Hora Difícil), em novenas ou soltas."""
    if 'grupos' in dados:
        return [o for g in dados['grupos'] for o in g['oracoes']]
    if 'novenas' in dados:
        return [o for n in dados['novenas'] for o in n['dias']]
    return dados['oracoes']


def ler_textos(app, variante):
    v = VARIANTES[variante]
    textos = []
    for tipo in TIPOS:
        arquivo = Path(app) / v.textos / f'{tipo}.json'
        if tipo not in SEMPRE_HA and not arquivo.exists():
            print(f'{v.nome} não tem {arquivo.name}: pulei')
            continue
        dados = json.loads(arquivo.read_text(encoding='utf-8'))
        textos += [Texto.do_json(o, v.letra, dados.get('fixas'), VOZES_DO_CORO.get(v.lingua, ()))
                   for o in _oracoes(dados)]
    ids = [t.id for t in textos]
    if len(set(ids)) != len(ids):
        raise ValueError('há id repetido nos textos do app')
    return textos


def amostra_do_terco(app, variante):
    """O primeiro mistério do conjunto grátis, do anúncio à jaculatória."""
    v = VARIANTES[variante]
    arquivo = Path(app) / v.textos / f'{TERCO}.json'
    if not arquivo.exists():
        sys.exit(f'--amostra-do-terco: não há terço em {variante}')
    dados = json.loads(arquivo.read_text(encoding='utf-8'))
    o = next(o for o in dados['oracoes'] if o.get('gratis') is True)
    fala = o['fala']
    ini = fim = next(i for i, p in enumerate(fala) if 'oracao' in p and p.get('vezes') == 10)
    while ini and 'oracao' in fala[ini - 1]:           # o Pai-Nosso
        ini -= 1
    while ini and 'oracao' not in fala[ini - 1]:       # o anúncio, a contemplação e a intenção
        ini -= 1
    while fim < len(fala) and 'oracao' in fala[fim]:   # o Glória e a jaculatória
        fim += 1
    return Texto.do_json(dict(o, fala=fala[ini:fim]), v.letra, dados.get('fixas'), VOZES_DO_CORO.get(v.lingua, ()))


def cabe_no_saldo(texto, restam):
    return restam is not None and len(texto) <= restam


def duracao_plausivel(texto, segundos):
    """A fala (sem as pausas) entre 6 e 24 caracteres por segundo: fora disso a
    voz cortou o fim, repetiu ou travou. Na fala de menos de 20 caracteres o mínimo
    não vale («Ó meu Jesus,» dito com calma): ali conta o tempo."""
    pausas = sum(p for _, p in vm.segmentar(texto))
    fala, caracteres = max(segundos - pausas, 0.01), len(vm.texto_sem_tags(texto))
    if caracteres / fala > CARACTERES_POR_SEGUNDO[1]:
        return False
    return fala <= FALA_CURTA_MAXIMO if caracteres < FALA_CURTA else caracteres / fala >= CARACTERES_POR_SEGUNDO[0]


# ---------------------------------------------------------------------------
# As vozes
# ---------------------------------------------------------------------------

class SemSaldo(Exception):
    """O que falta não cabe no saldo: a parada limpa."""


class TetoDaRodada(SemSaldo):
    """O que falta não cabe no --teto da rodada: também é uma parada limpa."""


class NaoCobrado(RuntimeError):
    """O pedido com certeza não foi atendido: nada foi cobrado."""


class RespostaIncerta(Exception):
    """O pedido saiu e não se sabe se foi cobrado: a rodada para na hora."""


class SaldoDesconhecido(RuntimeError):
    """A ElevenLabs não disse o saldo: sem ele, nada se gera."""


class MotorEleven:
    """A voz do Bispo (a de narrar.py), com o saldo e o teto conferidos antes de
    cada pedido. Não usa narrar.sintetizar, que repete sozinho o pedido sem
    resposta: aqui isso poderia pagar o mesmo trecho até cinco vezes."""
    paga = True

    def __init__(self, teto):
        self._chave = narrar.chave_api()
        self._restam = None
        self._teto, self.gastos = teto, 0

    @staticmethod
    def voz(tipo):
        bispo = narrar.VOZES['catolico']
        if tipo not in SPEED_DO_BISPO:
            return bispo
        return dict(bispo, voice_settings=dict(bispo['voice_settings'], speed=SPEED_DO_BISPO[tipo]))

    @classmethod
    def identidade(cls, tipo):
        return ['elevenlabs', narrar.MODELO, cls.voz(tipo)]

    def restam(self):
        """O saldo de agora: o da conta ou o da última consulta menos o que esta
        rodada gastou desde então, o que for menor (a conta pode demorar a
        registrar)."""
        try:
            s = narrar.saldo(self._chave)
        except (OSError, http.client.HTTPException, ValueError) as e:
            raise SaldoDesconhecido(f'não deu para consultar o saldo ({type(e).__name__})') from None
        if s is None:
            raise SaldoDesconhecido('a ElevenLabs não informou o saldo (chave recusada?)')
        self._restam = s['restam'] if self._restam is None else min(s['restam'], self._restam)
        return self._restam

    def _exigir_teto(self, texto):
        if self.gastos + len(texto) > self._teto:
            raise TetoDaRodada(f'pede {len(texto)} caracteres, e a rodada já usou {self.gastos} do teto '
                               f'de {self._teto}')

    def exigir(self, texto):
        self._exigir_teto(texto)
        restam = self.restam()
        if not cabe_no_saldo(texto, restam):
            raise SemSaldo(f'pede {len(texto)} caracteres e restam {restam}')

    def pedir(self, texto, tipo):
        """O MP3 bruto. NaoCobrado: nada foi gerado. RespostaIncerta: pode ter sido
        cobrado, e quem chama não repete."""
        self._exigir_teto(texto)
        voz, api = self.voz(tipo), urlsplit(narrar.API)
        caminho = f'{api.path}/text-to-speech/{voz["voice_id"]}?output_format=mp3_44100_128'
        corpo = json.dumps({'text': texto, 'model_id': narrar.MODELO, 'voice_settings': voz['voice_settings'],
                            'apply_text_normalization': 'auto'}).encode('utf-8')
        cabecalhos = {'xi-api-key': self._chave, 'Content-Type': 'application/json', 'Accept': 'audio/mpeg'}
        motivo = ''
        for tentativa in range(1, TENTATIVAS_SEM_CUSTO + 1):
            conexao = http.client.HTTPSConnection(api.netloc, timeout=TEMPO_DA_RESPOSTA)
            try:
                try:
                    conexao.connect()
                except OSError as e:           # nada saiu daqui: pode repetir
                    motivo = f'a conexão não abriu ({type(e).__name__}: {e})'
                else:
                    codigo, resposta = self._post(conexao, caminho, corpo, cabecalhos, len(texto))
                    if codigo == 200:
                        self._contar(texto)
                        return resposta
                    motivo = f'HTTP {codigo}: {resposta[:300].decode("utf-8", "replace")}'
                    if codigo != 429:
                        raise NaoCobrado(f'{motivo} (não foi cobrado)')
            finally:
                conexao.close()
            if tentativa < TENTATIVAS_SEM_CUSTO:
                time.sleep(15 * tentativa)
        raise NaoCobrado(f'{motivo} (não foi cobrado)')

    def _contar(self, texto):
        self.gastos += len(texto)
        if self._restam is not None:
            self._restam -= len(texto)

    @staticmethod
    def _post(conexao, caminho, corpo, cabecalhos, caracteres):
        """(código, corpo) de UM pedido. Tudo o que der errado depois que ele começa a
        sair é incerto."""
        try:
            conexao.request('POST', caminho, body=corpo, headers=cabecalhos)
            r = conexao.getresponse()
            codigo = r.status
            if codigo in RECUSADO_SEM_COBRAR:
                try:
                    return codigo, r.read()
                except (OSError, http.client.HTTPException):
                    return codigo, b''
            dados = r.read()
            if codigo == 200 and dados:
                return codigo, dados
            motivo = f'HTTP {codigo}' if codigo != 200 else 'resposta vazia'
        except (OSError, http.client.HTTPException) as e:
            motivo = f'{type(e).__name__}: {e}'
        except Exception as e:  # noqa: BLE001 — só o tipo: a mensagem poderia levar o cabeçalho com a chave
            motivo = type(e).__name__
        raise RespostaIncerta(f'resposta incerta da ElevenLabs ({motivo}): o pedido de {caracteres} caracteres '
                              'pode ter sido cobrado')

    @staticmethod
    def decodificar(audio):
        pcm = vm.aparar(vm.pcm_de_audio(audio))
        if not pcm:
            raise RuntimeError('a voz voltou só silêncio')
        return pcm


# O Antonio engole o «alguém» no fim destas frases («odin», «ao vim»), em qualquer velocidade. A vírgula vai só
# na fala: o texto da tela, a chave do trecho e o que o ouvido espera não mudam. Conferido com o Whisper em 29/12.
FALA_DO_ANTONIO = {'Você perdeu alguém.': 'Você perdeu, alguém.',
                   'que ele fale com alguém.': 'que ele fale, com alguém.'}


def fala_do_antonio(texto):
    for escrito, falado in FALA_DO_ANTONIO.items():
        texto = texto.replace(escrito, falado)
    return texto


class MotorMicrosoft:
    """O Antonio (voz_microsoft.py): grátis, sem chave, sem saldo e sem teto."""
    paga = False

    def __init__(self, teto=None):
        pass

    @staticmethod
    def identidade(tipo):
        return [vm.MOTOR, vm.VOZES['evangelico'], VELOCIDADE_MICROSOFT[tipo]]

    def exigir(self, texto):
        pass

    def gerar(self, texto, tipo):
        pcm, _ = vm.narrar(fala_do_antonio(texto), 'evangelico', velocidade=VELOCIDADE_MICROSOFT[tipo], silencio_final=0,
                           sintetizar=vm.sintetizar_pcm)
        return pcm


class VozDoCoro:
    """Uma das vozes do coro, também da Microsoft: grátis mesmo quando o guia é pago."""
    paga = False

    def __init__(self, trecho):
        self._voz = trecho['voz']
        self._velocidade = VELOCIDADES_DO_CORO[trecho.get('leitura', 1) - 1]

    def identidade(self, tipo):
        return [vm.MOTOR, self._voz, self._velocidade]

    def gerar(self, texto, tipo):
        pcm, _ = vm.narrar(texto, 'catolico', velocidade=self._velocidade, silencio_final=0,
                           sintetizar=lambda fala, _, velocidade: vm.sintetizar_pcm(fala, self._voz, velocidade))
        return pcm


MOTORES = {'pt-catolico': MotorEleven, 'pt-evangelico': MotorMicrosoft}
SENHOR_A = ['kaggle', 'senhor A']


def motor_do_trecho(trecho, motor):
    return VozDoCoro(trecho) if trecho.get('voz') else motor


def _custos(textos, paga):
    """{id: (os caracteres que a voz recebe, só os da fala)}. O que a montagem reaproveita
    de um texto anterior da lista não conta de novo."""
    custos, vistos = {}, set()
    for t in textos:
        if not t.passos:
            fala = len(t.fala)
            custos[t.id] = (t.custo if paga else fala, fala)
            continue
        novos = [x for x in t.trechos if not x.get('voz') and _quem(x) not in vistos]
        vistos.update(map(_quem, novos))
        fala = sum(len(vm.texto_sem_tags(x['texto'])) for x in novos)
        custos[t.id] = (sum(len(x['texto']) for x in novos) if paga else fala, fala)
    return custos


# ---------------------------------------------------------------------------
# O ouvido
# ---------------------------------------------------------------------------

def janelas_do_ouvido(niveis, total, janela=JANELA_DO_OUVIDO):
    """[(início, fim)] em segundos, cortando só no meio de um silêncio; onde não
    há silêncio a janela cresce (nunca corta uma palavra)."""
    cortes, desde = [], None
    for t, db in [*niveis, (total, 0.0)]:
        if db < QUIETO_DB:
            desde = t if desde is None else desde
        elif desde is not None:
            if t - desde >= SILENCIO_DO_CORTE:
                cortes.append(round((desde + t) / 2, 3))
            desde = None
    janelas, inicio = [], 0.0
    while total - inicio > janela:
        depois = [c for c in cortes if inicio < c < total]
        if not depois:
            break
        cabem = [c for c in depois if c <= inicio + janela]
        corte = cabem[-1] if cabem else depois[0]
        janelas.append((inicio, corte))
        inicio = corte
    return [*janelas, (inicio, total)]


# O Whisper escreve número em algarismo («Salmo 23»); o conferir_stt.py só sabe
# os do português, e o texto em espanhol vem por extenso.
_ATE_29_ES = ('cero uno dos tres cuatro cinco seis siete ocho nueve diez once doce trece catorce quince dieciséis '
              'diecisiete dieciocho diecinueve veinte veintiuno veintidós veintitrés veinticuatro veinticinco '
              'veintiséis veintisiete veintiocho veintinueve').split()
_DEZENAS_ES = 'treinta cuarenta cincuenta sesenta setenta ochenta noventa'.split()


def extenso_es(n):
    """0 a 199 por extenso em espanhol (capítulos, versículos, idades)."""
    if n < 30:
        return _ATE_29_ES[n]
    if n < 100:
        return _DEZENAS_ES[n // 10 - 3] + (f' y {_ATE_29_ES[n % 10]}' if n % 10 else '')
    return 'cien' if n == 100 else f'ciento {extenso_es(n - 100)}'


class OuvidoAgora(conferir_stt.Whisper):
    """Os dois ouvidos do Whisper local de conferir_stt.py, na língua do texto
    e por janelas de até 28 s cortadas no silêncio."""

    def __init__(self, lingua, modelos=True):
        if modelos:            # os modelos e o pacote, antes de gastar qualquer coisa
            super().__init__()
            import pywhispercpp.model  # noqa: F401, PLC0415
        else:
            self.rapido, self.fino = conferir_stt.WHISPER_RAPIDO, conferir_stt.WHISPER_FINO
        self.lingua = lingua

    def transcrever(self, nome, arquivo):
        with tempfile.TemporaryDirectory(prefix='oracao-agora-ouvido-') as tmp:
            wav = ph.extrair_wav(arquivo, 0, ph.sondar_duracao(arquivo), Path(tmp) / 'tudo.wav')
            with wave.open(str(wav), 'rb') as w:
                taxa, amostras = w.getframerate(), w.readframes(w.getnframes())
            total = len(amostras) / 2 / taxa
            falas = []
            for k, (inicio, fim) in enumerate(janelas_do_ouvido(ph.niveis_do_wav(wav), total)):
                pedaco = Path(tmp) / f'{k}.wav'
                with wave.open(str(pedaco), 'wb') as w:
                    w.setnchannels(1)
                    w.setsampwidth(2)
                    w.setframerate(taxa)
                    w.writeframes(amostras[int(inicio * taxa) * 2:int(fim * taxa) * 2])
                falas += [s.text.strip() for s in self.modelo(nome).transcribe(str(pedaco), language=self.lingua)]
        texto = ' '.join(f for f in falas if f)
        if self.lingua == 'es':
            texto = re.sub(r'\b\d{1,3}\b', lambda m: extenso_es(int(m.group(0))) if int(m.group(0)) < 200
                           else m.group(0), texto)
        return texto


DURACAO_IMPLAUSIVEL = 'duração implausível'


def conferir_audio(ouvido, arquivo, texto, segundos, aceito=None):
    """([motivos] para reprovar — vazio = aprovado —, {palavras em que o ouvido
    reprovou}). A duração primeiro: é de graça, e o aceite à mão (`aceito`, o motivo
    dele) não a dispensa; dispensa só o ouvido."""
    if not duracao_plausivel(texto, segundos):
        return [f'{DURACAO_IMPLAUSIVEL}: {segundos:.1f} s para {len(vm.texto_sem_tags(texto))} caracteres'
                + (' (o aceite à mão não dispensa a duração)' if aceito else '')], set()
    if aceito:
        print(f'  aceito à mão: {aceito}', flush=True)
        return [], set()
    r = ouvido.avaliar(arquivo, vm.texto_sem_tags(texto))
    if r['aprovado']:
        return [], set()
    diferencas = r.get('diferencas') or []
    palavras = {p for d in diferencas for p in (d.get('esperado') or d.get('ouvido') or '').split()}
    return ([f'esperado «{d.get("esperado")}», ouvido «{d.get("ouvido")}»' for d in diferencas]
            or [f'semelhança de {r.get("semelhanca")}']), palavras


_ACEITE = re.compile(r'([0-9a-f]{16}) \| ([0-9a-f]{64}) \| (.+)', re.ASCII)
MOTIVO_POR_ESCREVER = '<motivo>'


class Aceites:
    """Os áudios que alguém ouviu e aceitou: {(chave do trecho, sha): motivo}."""

    def __init__(self, arquivo):
        self.arquivo, self._motivos = Path(arquivo), {}
        linhas = self.arquivo.read_text(encoding='utf-8-sig').splitlines() if self.arquivo.exists() else []
        for n, linha in enumerate(map(str.strip, linhas), 1):
            if not linha or linha.startswith('#'):
                continue
            m = _ACEITE.fullmatch(linha)
            if not m or m.group(3).strip() == MOTIVO_POR_ESCREVER:
                raise ph.Recusa(f'{self.arquivo}:{n}: esperado "chave do trecho | sha256 do áudio ouvido | motivo"')
            self._motivos[m.group(1), m.group(2)] = m.group(3).strip()

    def motivo(self, chave, arquivo):
        """O motivo do aceite deste áudio para este trecho, ou None."""
        if not any(c == chave for c, _ in self._motivos):
            return None
        return self._motivos.get((chave, ph.sha256_de(arquivo)))

    def como_aceitar(self, chave, arquivo, motivos):
        """O que dizer do reprovado; vazio se o aceite não resolve."""
        if any(m.startswith(DURACAO_IMPLAUSIVEL) for m in motivos):
            return ''
        return (f'\n  se, ouvindo, o áudio está certo, acrescente a {self.arquivo} (com o motivo):\n'
                f'  {chave} | {ph.sha256_de(arquivo)} | {MOTIVO_POR_ESCREVER}')


# ---------------------------------------------------------------------------
# O estado e o arquivo pronto
# ---------------------------------------------------------------------------

def _hash(*partes):
    return hashlib.sha256(json.dumps(partes, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()


def chave_do_trecho(identidade, texto, leitura=1):
    """Muda com a voz ou com o texto (as tags de pausa incluídas): mudar esta conta
    regravaria, e pagaria, tudo o que já existe. A leitura (a mesma oração gravada
    mais de uma vez) só entra a partir da segunda."""
    return _hash(identidade, texto, *([leitura] if leitura > 1 else []))[:16]


def _gravar_firme(destino, dados):
    """Atômico e no disco de verdade (fsync): o que diz «pedido» ou o que foi pago
    não pode sumir numa queda de energia."""
    parcial = destino.with_name(destino.name + '.parte')
    with open(parcial, 'wb') as f:
        f.write(dados)
        f.flush()
        os.fsync(f.fileno())
    parcial.replace(destino)


class Trabalho:
    """A pasta de trabalho de uma variante e o estado dela."""

    def __init__(self, pasta, variante, hinos=RAIZ / 'hinos'):
        self.pasta, self.variante, self.hinos = Path(pasta), variante, Path(hinos)
        self.arquivo = self.pasta / 'estado.json'
        self.estado = {'versao': 1, 'variante': variante.nome, 'trechos': {}, 'textos': {}}
        if self.arquivo.exists():
            self.estado = json.loads(self.arquivo.read_text(encoding='utf-8'))
            if self.estado.get('variante') != variante.nome:
                raise ValueError(f'{self.arquivo} é da variante {self.estado.get("variante")}: use outra --trabalho')

    def abrir(self):
        for sub in ('trechos', 'prontos'):
            (self.pasta / sub).mkdir(parents=True, exist_ok=True)
        ph._garantir_gitignore(self.pasta)

    def salvar(self):
        """O formato de pt.escrever_json, com fsync."""
        self.arquivo.parent.mkdir(parents=True, exist_ok=True)
        _gravar_firme(self.arquivo, (json.dumps(self.estado, ensure_ascii=False, indent=2) + '\n').encode('utf-8'))

    def assinatura(self, t):
        """Muda com o texto ou com a voz (e, na montagem, com a versão dela ou o hino): o
        áudio guardado deixa de valer."""
        motor = MOTORES.get(self.variante.nome)
        voz = motor.identidade(t.tipo) if motor else SENHOR_A
        if t.passos:
            outras = [motor_do_trecho(x, motor).identidade(x.get('ritmo', t.tipo)) for x in t.trechos
                      if x.get('voz') or x.get('ritmo')] if motor else []
            hinos = [[h, ph.sha256_de(a) if (a := self.hinos / f'{h}.m4a').is_file() else None] for h in t.hinos]
            return _hash('montagem', VERSAO_DA_MONTAGEM, hinos, voz, t.passos, *outras)
        return _hash(voz, [[x['texto'], x['pausa']] for x in t.trechos])

    def registro(self, t):
        """O registro do texto, se é deste texto e desta voz."""
        r = self.estado['textos'].get(t.id)
        return r if r and r['assinatura'] == self.assinatura(t) else None

    def local(self, entrada):
        return self.pasta / 'prontos' / Path(entrada['arquivo']).name

    def entrada(self, t):
        """A entrada do índice do texto pronto, ou None."""
        r = self.registro(t)
        if not r or r['estado'] != 'pronto':
            return None
        arquivo = self.local(r['entrada'])
        if not arquivo.exists() or arquivo.stat().st_size != r['entrada']['bytes']:
            return None
        return dict(r['entrada'], titulo=t.titulo, n=t.n)     # o título pode mudar sem mudar o áudio

    def marcar(self, t, estado, **mais):
        novo = {'assinatura': self.assinatura(t), 'estado': estado, **mais}
        audios = self.audios_de(t.id)
        if 'entrada' in mais:
            audios[mais['entrada']['sha256']] = novo['assinatura']
        self.estado['textos'][t.id] = {**novo, **({'audios': audios} if audios else {})}
        self.salvar()

    def audios_de(self, id_):
        """{sha256 do áudio que já ficou pronto: a assinatura do texto dele}."""
        r = self.estado['textos'].get(id_) or {}
        audios = dict(r.get('audios') or {})
        if r.get('entrada'):
            audios.setdefault(r['entrada']['sha256'], r['assinatura'])
        return audios


class Trava:
    """Uma rodada por pasta de trabalho (duas gastariam em dobro). É a trava do
    sistema operacional: some sozinha se o processo cair."""

    def __init__(self, pasta):
        self._f = open(Path(pasta) / '.rodando', 'a+b')
        try:
            self._f.seek(0)
            if sys.platform == 'win32':
                import msvcrt  # noqa: PLC0415
                msvcrt.locking(self._f.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl  # noqa: PLC0415
                fcntl.flock(self._f, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            self._f.close()
            raise ph.Recusa(f'outra rodada está usando {pasta}') from None

    def soltar(self):
        self._f.close()


def nivelar(sons, lufs):
    """Os PCM com o mesmo ganho, o que leva o conjunto deles a `lufs`. Um a um não
    serve: o medidor não sabe medir um «Amém» sozinho."""
    junto = b''.join(sons)
    with tempfile.TemporaryDirectory(prefix='oracao-agora-') as tmp:
        wav = Path(tmp) / 'x.wav'
        wav.write_bytes(vm.wav_de(junto))
        ganho = lufs - ph.medir_lufs(wav)
    cru = ['-f', 's16le', '-ac', '1', '-ar', str(vm.TAXA)]
    novo = vm._ffmpeg([*cru, '-i', '-', '-af', f'volume={ganho:.2f}dB', *cru, '-'], junto)
    if len(novo) != len(junto):
        raise RuntimeError('o ffmpeg mudou o tamanho do áudio ao acertar o volume')
    saida, i = [], 0
    for som in sons:
        saida.append(novo[i:i + len(som)])
        i += len(som)
    return saida


def somar(vozes):
    """O coro: as vozes levadas ao mesmo andamento (senão a mais rápida acabaria a frase
    antes das outras) e somadas, cada uma ATRASO_DO_CORO depois da anterior."""
    if len(vozes) == 1:
        return vozes[0]
    alvo = sum(map(len, vozes)) / len(vozes)
    cru = ['-f', 's16le', '-ac', '1', '-ar', str(vm.TAXA)]
    with tempfile.TemporaryDirectory(prefix='oracao-agora-') as tmp:
        entradas, filtro = [], ''
        for k, pcm in enumerate(vozes):
            arquivo = Path(tmp) / f'{k}.pcm'
            arquivo.write_bytes(pcm)
            entradas += [*cru, '-i', str(arquivo)]
            filtro += f'[{k}]atempo={len(pcm) / alvo:.4f},adelay={round(1000 * ATRASO_DO_CORO * k)}[v{k}];'
        filtro += ''.join(f'[v{k}]' for k in range(len(vozes)))
        # O normalize divide pelo número de vozes: a soma nunca estoura.
        filtro += f'amix=inputs={len(vozes)}:duration=longest:dropout_transition=0:normalize=1'
        return vm._ffmpeg([*entradas, '-filter_complex', filtro, *cru, '-'], b'')


def montar(texto, gravar, hinos=RAIZ / 'hinos'):
    """O PCM do texto inteiro, sem o silêncio do fim. `gravar(trecho) -> pcm` dá cada
    trecho; `hinos` é a pasta dos <id>.m4a."""
    if not texto.passos:
        return b''.join(gravar(x) + vm.silencio(x['pausa']) for x in texto.trechos)
    pcms = {_quem(x): gravar(x) for x in texto.trechos}
    # O guia e o coro, cada um acertado no mesmo nível: {as gravações que soam juntas: PCM}.
    vozes = {}
    for do_coro in (False, True):
        grupo = {}
        for passo in texto.passos:
            quem = tuple(map(_quem, passo.get('falas', ())))
            if quem and bool(quem[0][0]) == do_coro and quem not in grupo:
                grupo[quem] = somar([pcms[q] for q in quem])
        if grupo:
            vozes.update(zip(grupo, nivelar(list(grupo.values()), LUFS_DA_MONTAGEM)))
    musicas = {h: nivelar([vm._ffmpeg(['-i', str(Path(hinos) / f'{h}.m4a'), '-f', 's16le', '-ac', '1', '-ar',
                                       str(vm.TAXA), '-'], b'')], LUFS_DA_MONTAGEM - HINO_ABAIXO_DA_VOZ)[0]
               for h in texto.hinos}
    sons = [musicas[p['hino']] if 'hino' in p else vozes[tuple(map(_quem, p['falas']))] for p in texto.passos]
    return b''.join(som + vm.silencio(p['pausa']) for som, p in zip(sons, texto.passos))


def finalizar(pcm, destino):
    """-17 LUFS por ganho fixo (o loudnorm de uma passada levantaria o ruído nas
    pausas longas) com um limitador, em AAC mono 32 kbps 44,1 kHz. Devolve a
    duração; o que sair fora do combinado é erro, e o arquivo é apagado."""
    with tempfile.TemporaryDirectory(prefix='oracao-agora-') as tmp:
        wav = Path(tmp) / 'voz.wav'
        wav.write_bytes(vm.wav_de(pcm))
        ganho = LUFS - ph.medir_lufs(wav)
        r = subprocess.run(
            ['ffmpeg', '-y', '-v', 'error', '-nostdin', '-i', str(wav), '-af',
             f'aformat=sample_fmts=fltp,volume={ganho:.2f}dB,alimiter=limit=0.84:level=disabled',
             *narrar.PARAMETROS_AAC, '-map_metadata', '-1', str(destino)],
            capture_output=True, text=True, encoding='utf-8', errors='replace')
    try:
        if r.returncode != 0:
            raise RuntimeError(f'o ffmpeg não codificou: {r.stderr.strip()[:300]}')
        formato, nivel, duracao = ph.sondar_audio(destino), ph.medir_lufs(destino), ph.sondar_duracao(destino)
        if formato != ('aac', 'LC', 1, 44100):
            raise RuntimeError(f'o arquivo saiu {formato}, e não AAC-LC mono 44,1 kHz')
        if abs(nivel - LUFS) > FOLGA_DO_NIVEL:
            raise RuntimeError(f'o arquivo saiu a {nivel:.1f} LUFS, e não a {LUFS:.0f}')
        if abs(duracao - vm.segundos_de(pcm)) > FOLGA_DA_DURACAO:
            raise RuntimeError(f'o arquivo tem {duracao:.2f} s, e a voz {vm.segundos_de(pcm):.2f} s')
    except BaseException:
        Path(destino).unlink(missing_ok=True)
        raise
    return duracao


def entrada_do_indice(texto, variante, duracao, tamanho, sha):
    return {'id': texto.id, 'n': texto.n, 'titulo': texto.titulo, 'duracaoS': int(round(duracao)),
            'tradicoes': [variante.tradicao], 'arquivo': f'{variante.pasta}{texto.id}-{sha[:8]}.m4a',
            'bytes': tamanho, 'sha256': sha}


def guardar_pronto(trabalho, t, pcm, **mais):
    provisorio = trabalho.pasta / 'prontos' / f'{t.id}-preparando.m4a'
    duracao = finalizar(pcm, provisorio)
    entrada = entrada_do_indice(t, trabalho.variante, duracao, provisorio.stat().st_size,
                                ph.sha256_de(provisorio))
    provisorio.replace(trabalho.local(entrada))
    trabalho.marcar(t, 'pronto', entrada=entrada, **mais)
    print(f'{t.id}: pronto, {entrada["duracaoS"]} s, {entrada["bytes"] // 1024} KB', flush=True)


# ---------------------------------------------------------------------------
# A rodada
# ---------------------------------------------------------------------------

def _pcm_do_wav(arquivo):
    with wave.open(str(arquivo), 'rb') as w:
        return w.readframes(w.getnframes())


class Gravador:
    """Os textos em português, trecho a trecho. Os estados de um trecho: novo,
    pedido (só na voz paga: o POST ia sair ou saiu; com o MP3 no disco, falta só
    decodificar), gerado (falta ouvir), aprovado e reprovado."""

    def __init__(self, trabalho, motor, ouvido, aceites, refazer_reprovados, repetir_incertos):
        self.trabalho, self.motor, self.ouvido, self.aceites = trabalho, motor, ouvido, aceites
        self.hinos = trabalho.hinos
        self.refazer_reprovados, self.repetir_incertos = refazer_reprovados, repetir_incertos
        self.trechos = trabalho.pasta / 'trechos'
        self._pagos = set()        # as chaves pedidas nesta rodada

    def _mp3(self, r):
        return self.trechos / f'{r["pedido"]}.mp3'

    def _aceito(self, chave):
        """O nome do WAV deste trecho, de qualquer tentativa, que alguém aceitou."""
        return next((w.name for w in sorted(self.trechos.glob(f'*-{chave[:8]}-t*.wav'))
                     if self.aceites.motivo(chave, w)), None)

    def _olhar(self, t, trecho):
        """(chave, o registro como esta rodada o vê), sem mudar o estado."""
        voz = motor_do_trecho(trecho, self.motor).identidade(trecho.get('ritmo', t.tipo))
        chave = chave_do_trecho(voz, trecho['texto'], trecho.get('leitura', 1))
        r = dict(self.trabalho.estado['trechos'].get(chave)
                 or {'texto': t.id, 'estado': 'novo', 'tentativas': 0})
        if r['estado'] in ('gerado', 'aprovado') and not (self.trechos / r['arquivo']).exists():
            r['pedido'] = Path(r['arquivo']).stem
            if self._mp3(r).exists():          # o WAV sumiu, o que foi pago não
                r.update(estado='pedido', tentativas=max(0, r['tentativas'] - 1))
            else:
                del r['pedido']
                r.update(estado='novo', tentativas=0)
        if r['estado'] != 'aprovado':
            aceito = self._aceito(chave)
            if aceito:
                r.update(estado='gerado', arquivo=aceito)
        if r['estado'] == 'reprovado' and self.refazer_reprovados:
            r.update(estado='novo', tentativas=0)
        if r['estado'] == 'pedido' and self.repetir_incertos and not self._mp3(r).exists():
            r['estado'] = 'novo'
        return chave, r

    def _parado(self, r):
        """Não será tentado nesta rodada: espera uma decisão de gente."""
        return r['estado'] == 'reprovado' or r['estado'] == 'pedido' and not self._mp3(r).exists()

    def tenta(self, t):
        return not any(self._parado(self._olhar(t, x)[1]) for x in t.trechos)

    def _registro(self, t, trecho):
        chave, r = self._olhar(t, trecho)
        self.trabalho.estado['trechos'][chave] = r
        return chave, r

    def _nome_livre(self, base):
        """<base>-t<N>, com N depois de toda tentativa que está no disco: nenhuma é
        gravada por cima."""
        usados = [int(m.group(1)) for a in self.trechos.glob(f'{base}-t*')
                  if (m := re.fullmatch(r'.*-t(\d+)\.(?:wav|mp3)', a.name))]
        return f'{base}-t{max(usados, default=0) + 1}'

    def _pedir(self, t, trecho, chave, r, base):
        """Paga um pedido e deixa o MP3 bruto no disco."""
        r.update(estado='pedido', pedido=self._nome_livre(base))
        try:
            self.trabalho.salvar()              # ANTES do POST
        except OSError:
            r['estado'] = 'novo'
            raise
        try:
            mp3 = self.motor.pedir(trecho['texto'], trecho.get('ritmo', t.tipo))
        except (NaoCobrado, SemSaldo):
            r['estado'] = 'novo'
            del r['pedido']
            self.trabalho.salvar()
            raise
        self._pagos.add(chave)
        try:
            _gravar_firme(self._mp3(r), mp3)
        except OSError as e:
            raise RespostaIncerta(f'o áudio pago não pôde ser gravado ({e}): o pedido de {len(trecho["texto"])} '
                                  'caracteres pode ter sido cobrado') from None

    def _decodificar(self, chave, r):
        """O PCM do MP3 pago, ou None para pedir de novo (só com --repetir-incertos)."""
        mp3 = self._mp3(r)
        try:
            return self.motor.decodificar(mp3.read_bytes())
        except RuntimeError as e:
            if self.repetir_incertos and chave not in self._pagos:
                return None
            raise RuntimeError(f'{e} — o áudio pago está em {mp3} e será reaproveitado; se ele não presta, '
                               '--repetir-incertos paga outro') from None

    def _trecho(self, t, k, trecho):
        """O PCM aprovado do trecho, ou None se ele ficou parado."""
        chave, r = self._registro(t, trecho)
        motor = motor_do_trecho(trecho, self.motor)
        rotulo, base = f'{t.id} trecho {k}/{len(t.trechos)}', f'{t.id}-{k}-{chave[:8]}'
        while r['estado'] != 'aprovado':
            if r['estado'] == 'reprovado':
                wav = self.trechos / r['arquivo']
                print(f'{rotulo}: reprovado — {"; ".join(r["motivos"])[:400]}\n  para ouvir: {wav}'
                      + (self.aceites.como_aceitar(chave, wav, r['motivos']) if wav.exists() else ''), flush=True)
                return None
            if self._parado(r):
                print(f'{rotulo}: pedido antes e sem resposta: pode ter sido cobrado, e não repito sozinho. Confira '
                      'o histórico da ElevenLabs; para pagar de novo, --repetir-incertos', flush=True)
                return None
            if r['estado'] in ('novo', 'pedido'):
                pcm = None
                if not motor.paga:
                    pcm, nome = motor.gerar(trecho['texto'], trecho.get('ritmo', t.tipo)), self._nome_livre(base)
                elif r['estado'] == 'novo':
                    self.motor.exigir(trecho['texto'])
                    self._pedir(t, trecho, chave, r, base)
                if motor.paga:
                    nome, pcm = r['pedido'], self._decodificar(chave, r)
                    if pcm is None:
                        r['estado'] = 'novo'
                        continue
                    del r['pedido']
                _gravar_firme(self.trechos / f'{nome}.wav', vm.wav_de(pcm))
                r.update(estado='gerado', arquivo=f'{nome}.wav', tentativas=r['tentativas'] + 1)
                self.trabalho.salvar()          # antes de ouvir: o que foi pago não se perde
            self._ouvir(rotulo, trecho, chave, r, motor.paga)
            self.trabalho.salvar()
        return _pcm_do_wav(self.trechos / r['arquivo'])

    def _ouvir(self, rotulo, trecho, chave, r, paga):
        """gerado -> aprovado, reprovado ou novo (tentar outra vez)."""
        wav = self.trechos / r['arquivo']
        segundos, aceito = vm.segundos_de(_pcm_do_wav(wav)), self.aceites.motivo(chave, wav)
        motivos, palavras = conferir_audio(self.ouvido, wav, trecho['texto'], segundos, aceito)
        if not motivos:
            r.update(estado='aprovado', motivos=[])
            print(f'{rotulo}: ok ({segundos:.1f} s, tentativa {r["tentativas"]})', flush=True)
            return
        antes = set(r.get('palavras') or [])
        repetida = sorted(palavras & antes) if paga else []
        if repetida:
            motivos.append(f'a mesma palavra de novo ({", ".join(repetida)}): não pago outra, '
                           'precisa de ouvido humano')
        fim = aceito or repetida or r['tentativas'] > REFAZER
        r.update(estado='reprovado' if fim else 'novo', motivos=motivos, palavras=sorted(antes | palavras))
        if not fim:
            print(f'{rotulo}: tentativa {r["tentativas"]} não passou, refaço — '
                  f'{"; ".join(motivos)[:300]}', flush=True)

    def gravar(self, t):
        """O PCM do texto montado, ou None (reprovado, ou pedido sem resposta). SemSaldo
        antes de começar um texto que não cabe inteiro."""
        for hino in t.hinos:                    # antes de gerar qualquer voz
            if not (self.hinos / f'{hino}.m4a').is_file():
                raise RuntimeError(f'falta o hino {self.hinos / f"{hino}.m4a"}')
        registros = [self._registro(t, x)[1] for x in t.trechos]
        # Com um trecho parado o texto não fica pronto: não se paga o resto dele.
        parados = [self._parado(r) for r in registros]
        por_gerar = ''.join(x['texto'] for x, r in zip(t.trechos, registros)
                             if r['estado'] == 'novo' and not x.get('voz'))
        if por_gerar and not any(parados):
            self.motor.exigir(por_gerar)
        pcms = {}
        for k, trecho in sorted(enumerate(t.trechos, 1),
                                key=lambda par: not parados[par[0] - 1]):
            pcm = self._trecho(t, k, trecho)
            if pcm is None:
                return None
            pcms[_quem(trecho)] = pcm
        return montar(t, lambda x: pcms[_quem(x)], self.hinos)

    def fazer(self, t):
        """True (pronto) ou False (ficou parado)."""
        pcm = self.gravar(t)
        if pcm is None:
            self.trabalho.marcar(t, 'reprovado')
            return False
        guardar_pronto(self.trabalho, t, pcm + vm.silencio(vm.SILENCIO_FINAL))
        return True


class Kaggle:
    """Os FLAC do senhor A: normaliza, confere e indexa. Nada é gerado aqui. O texto é um
    FLAC só; o terço é um por fala, montado como em português."""

    def __init__(self, trabalho, ouvido, aceites, pasta, refazer_reprovados):
        self.trabalho, self.ouvido, self.aceites, self.pasta = trabalho, ouvido, aceites, Path(pasta)
        self.refazer_reprovados = refazer_reprovados

    def _flacs(self, t):
        return [self.pasta / f'{nome}.flac' for nome in (map(nome_da_fala, t.trechos) if t.passos else [t.id])]

    def _faltam(self, t):
        return [f.name for f in self._flacs(t) if not f.exists()]

    def _sha(self, t):
        """O sha do FLAC; no terço, o do conjunto deles."""
        shas = [ph.sha256_de(f) for f in self._flacs(t)]
        return _hash(shas) if t.passos else shas[0]

    def _aceite(self, t, flac):
        """(a chave, o motivo do aceite ou None). O texto inteiro é um áudio só."""
        chave = self.trabalho.assinatura(t)[:16]
        return chave, self.aceites.motivo(chave, flac)

    def tenta(self, t):
        if self._faltam(t):
            return False
        if t.passos:                           # cada fala diz se ainda vale a pena ouvi-la
            return True
        flac, r = self.pasta / f'{t.id}.flac', self.trabalho.registro(t)
        return not (r and r['estado'] == 'reprovado' and r.get('flac') == ph.sha256_de(flac)
                    and not self.refazer_reprovados and not self._aceite(t, flac)[1])

    def ja_resolvido(self, t):
        """O áudio pronto vale enquanto o FLAC é o mesmo (ou não está na pasta)."""
        r = self.trabalho.registro(t)
        return bool(r and (self._faltam(t) or r.get('flac') == self._sha(t)))

    def _fala(self, t, k, x, flac):
        """O PCM de uma fala do terço, ou None. A que já passou não é ouvida de novo."""
        rotulo, chave = f'{t.id} fala {k}/{len(t.trechos)}', chave_do_trecho(SENHOR_A, x['texto'], x.get('leitura', 1))
        pcm = vm.aparar(vm.pcm_de_audio(flac.read_bytes()))
        sha, aceito = ph.sha256_de(flac), self.aceites.motivo(chave, flac)
        r = self.trabalho.estado['trechos'].get(chave) or {}
        if r.get('flac') != sha or (r['estado'] == 'reprovado' and (aceito or self.refazer_reprovados)):
            motivos, _ = conferir_audio(self.ouvido, flac, x['texto'], vm.segundos_de(pcm), aceito)
            r = {'texto': t.id, 'estado': 'reprovado' if motivos else 'aprovado', 'flac': sha, 'motivos': motivos}
            self.trabalho.estado['trechos'][chave] = r
            self.trabalho.salvar()
        if r['estado'] == 'aprovado':
            return pcm
        print(f'{rotulo}: reprovado — «{vm.texto_sem_tags(x["texto"])[:80]}»: {"; ".join(r["motivos"])[:400]}\n'
              f'  para ouvir: {flac}' + self.aceites.como_aceitar(chave, flac, r['motivos']), flush=True)
        return None

    def gravar(self, t):
        """O PCM do terço montado com os FLAC das falas, ou None (falta ou sobrou alguma)."""
        faltam = self._faltam(t)
        if faltam:
            print(f'{t.id}: sem {", ".join(faltam)} em {self.pasta}', flush=True)
            return None
        # Todas são ouvidas, mesmo com uma reprovada: o complemento do Kaggle sai de uma vez.
        pcms = {_quem(x): self._fala(t, k, x, f) for k, (x, f) in enumerate(zip(t.trechos, self._flacs(t)), 1)}
        return None if None in pcms.values() else montar(t, lambda x: pcms[_quem(x)])

    def _fazer_montagem(self, t):
        pcm = self.gravar(t)
        if pcm is None:
            if not self._faltam(t):
                self.trabalho.marcar(t, 'reprovado', flac=self._sha(t), motivos=['há fala reprovada'])
            return False
        guardar_pronto(self.trabalho, t, pcm + vm.silencio(vm.SILENCIO_FINAL), flac=self._sha(t))
        return True

    def fazer(self, t):
        if t.passos:
            return self._fazer_montagem(t)
        flac = self.pasta / f'{t.id}.flac'
        if not flac.exists():
            print(f'{t.id}: sem {flac.name} em {self.pasta}', flush=True)
            return False
        sha, (chave, aceito) = ph.sha256_de(flac), self._aceite(t, flac)
        if not self.tenta(t):
            motivos = self.trabalho.registro(t)['motivos']
            print(f'{t.id}: reprovado (o mesmo FLAC) — {"; ".join(motivos)[:400]}'
                  + self.aceites.como_aceitar(chave, flac, motivos), flush=True)
            return False
        pcm = vm.pcm_de_audio(flac.read_bytes())
        motivos, _ = conferir_audio(self.ouvido, flac, texto_falado(t.paragrafos, t.tipo), vm.segundos_de(pcm), aceito)
        if motivos:
            print(f'{t.id}: reprovado — {"; ".join(motivos)[:400]}\n  o conserto é no Kaggle: o complemento '
                  '(rodar_historias.py --so) e o remontar_historia.py'
                  + self.aceites.como_aceitar(chave, flac, motivos), flush=True)
            self.trabalho.marcar(t, 'reprovado', flac=sha, motivos=motivos)
            return False
        guardar_pronto(self.trabalho, t, pcm, flac=sha)
        return True


def limitar(fila, n, tenta):
    """O começo da fila até o n-ésimo texto que será tentado (os parados no caminho
    vão junto, para aparecerem na tela, mas não contam)."""
    if not n:
        return fila
    saida = []
    for t in fila:
        if n <= 0:
            break
        saida.append(t)
        n -= tenta(t)
    return saida


def rodar_textos(textos, fazer):
    """(ids por fazer, houve erro). Para no saldo, no teto e na resposta incerta; o
    erro de um texto não derruba os outros, dois erros seguidos param a rodada."""
    por_fazer, erro, seguidos = [], False, 0
    for i, t in enumerate(textos):
        try:
            if not fazer(t):
                por_fazer.append(t.id)
            seguidos = 0
        except SemSaldo as e:
            print(f'{t.id}: parei antes, {"pelo teto" if isinstance(e, TetoDaRodada) else "por saldo"} — {e}',
                  flush=True)
            return por_fazer + [x.id for x in textos[i:]], erro
        except RespostaIncerta as e:
            print(f'{t.id}: PAREI A RODADA — {e}. Confira o histórico da ElevenLabs; nada é repetido sozinho, '
                  'só com --repetir-incertos', flush=True)
            return por_fazer + [x.id for x in textos[i:]], True
        except (RuntimeError, OSError, subprocess.SubprocessError) as e:
            print(f'{t.id}: ERRO {e}', flush=True)
            por_fazer.append(t.id)
            erro, seguidos = True, seguidos + 1
            if seguidos >= ERROS_SEGUIDOS or isinstance(e, SaldoDesconhecido):
                return por_fazer + [x.id for x in textos[i + 1:]], True
    return por_fazer, erro


# ---------------------------------------------------------------------------
# O índice e a publicação
# ---------------------------------------------------------------------------

def _numero(id_):
    """hd-c-05 -> 5; hd-c-m1 -> 31 (as situações do México)."""
    fim = id_.rsplit('-', 1)[1]
    return 30 + int(fim[1:]) if fim.startswith('m') else int(fim)


def conferir_indice(indice, lingua='pt'):
    """[problemas] pelas regras do app (ColecaoDeAudios.oracaoAgora) — e mais: o id
    casa com o n e com a tradição, e o arquivo leva o id e o sha."""
    pasta = 'es/agora/' if lingua == 'es' else 'agora/'
    if not isinstance(indice, dict):
        return ['o índice não é um objeto JSON']
    problemas = []
    if indice.get('versao') != 1:
        problemas.append(f'versao: tem de ser 1 (é {indice.get("versao")!r})')
    audios = indice.get('audios')
    partes = urlsplit(audios) if isinstance(audios, str) else None
    if partes is None or partes.scheme != 'https' or partes.hostname != ph.HOST_DOS_AUDIOS or \
            not audios.endswith('/') or '?' in audios or '#' in audios:
        problemas.append(f'audios: uma URL https de {ph.HOST_DOS_AUDIOS} terminada em / (é {audios!r})')
    historias = indice.get('historias')
    if not isinstance(historias, list):
        return problemas + ['historias: tem de ser uma lista']
    vistos = set()
    for k, h in enumerate(historias, 1):
        if not isinstance(h, dict) or set(h) != CAMPOS:
            problemas.append(f'entrada {k}: os campos têm de ser {", ".join(sorted(CAMPOS))}')
            continue
        rotulo = f'entrada {k} ({h["id"]})'
        m = _ID.fullmatch(h['id']) if isinstance(h['id'], str) else None
        if not m or (lingua == 'es' and m.group(2) != 'c') or \
                m.group(2) != SO_NA_TRADICAO.get(m.group(1), m.group(2)):
            problemas.append(f'{rotulo}: id fora do formato <{"|".join(TIPOS.values())}>-<c|e>-<NN ou mN> '
                             '(terço só -c-, culto só -e-)')
            continue
        if h['id'] in vistos:
            problemas.append(f'{rotulo}: id repetido')
        vistos.add(h['id'])
        if not ph._inteiro(h['n']) or h['n'] < 1 or h['n'] != _numero(h['id']):
            problemas.append(f'{rotulo}: n não casa com o id ({h["n"]!r})')
        if not isinstance(h['titulo'], str) or not h['titulo'].strip():
            problemas.append(f'{rotulo}: titulo vazio')
        for campo in ('duracaoS', 'bytes'):
            if not ph._inteiro(h[campo]) or h[campo] <= 0:
                problemas.append(f'{rotulo}: {campo} tem de ser inteiro > 0')
        if h['tradicoes'] != [{'c': 'catolico', 'e': 'evangelico'}[m.group(2)]]:
            problemas.append(f'{rotulo}: tradicoes não casa com o id ({h["tradicoes"]!r})')
        if not isinstance(h['sha256'], str) or not _SHA256.fullmatch(h['sha256']):
            problemas.append(f'{rotulo}: sha256 tem de ter 64 hex minúsculos')
        elif h['arquivo'] != f'{pasta}{h["id"]}-{h["sha256"][:8]}.m4a':
            problemas.append(f'{rotulo}: arquivo tem de ser {pasta}<id>-<sha8>.m4a (é {h["arquivo"]!r})')
    return problemas


def indice_com(antes, entradas):
    """O índice com `entradas` no lugar das de mesmo id e as outras como estavam: por
    tipo (na ordem de TIPOS), tradição e número."""
    novas = {e['id'] for e in entradas}
    outras = [h for h in (antes or {}).get('historias') or []
              if not (isinstance(h, dict) and h.get('id') in novas)]

    def chave(h):
        id_ = h.get('id') if isinstance(h, dict) else None
        if not isinstance(id_, str) or not _ID.fullmatch(id_):
            return (len(TIPOS), '', 0)          # o conferir_indice acusa
        prefixo, letra, _ = id_.split('-')
        return (list(TIPOS.values()).index(prefixo), letra, _numero(id_))

    return {'versao': 1, 'audios': (antes or {}).get('audios') or ph.AUDIOS_PADRAO,
            'historias': sorted(outras + entradas, key=chave)}


def url_do_indice(variante):
    """Onde o app lê o índice publicado."""
    return conferir_servidor.BASE_PADRAO + variante.indice.as_posix()


def baixar_indice_publico(url):
    """Os bytes do índice que está no ar, ou None se ainda não há nenhum (404).
    Qualquer outro erro sobe. O ?t= evita a cópia guardada na borda."""
    try:
        return conferir_servidor.baixar(f'{url}?t={int(time.time())}')
    except urllib.error.HTTPError as e:
        if e.code == 404:
            return None
        raise


def perdidas_do_ar(bruto, final):
    """Os ids que estão no índice do ar (`bruto`) e não no `final`."""
    if bruto is None:
        return []
    no_ar = json.loads(bruto.decode('utf-8-sig'))
    historias = no_ar.get('historias') if isinstance(no_ar, dict) else None
    if not isinstance(historias, list) or not all(isinstance(h, dict) and h.get('id') for h in historias):
        raise ph.Recusa('o índice que está no ar não tem o formato esperado')
    return sorted({str(h['id']) for h in historias} - {h['id'] for h in final['historias']})


def avisar_textos_antigos(midia, pasta, variante, textos):
    """Só avisa: o que o índice deste repositório leva ao ar com um áudio de antes da
    última mudança do texto."""
    try:
        indice = json.loads((Path(midia) / variante.indice).read_text(encoding='utf-8-sig'))
        no_ar = {h['id']: h['sha256'] for h in indice['historias']}
        trabalho = Trabalho(pasta, variante, Path(midia) / 'hinos')
    except (OSError, ValueError, KeyError, TypeError):
        return
    antigos, sem_registro = [], []
    for t in textos:
        if t.id not in no_ar:
            continue
        do_audio = trabalho.audios_de(t.id).get(no_ar[t.id])
        if do_audio is None:
            sem_registro.append(t.id)
        elif do_audio != trabalho.assinatura(t):
            antigos.append(t.id)
    if antigos:
        print(f'AVISO: no ar com o texto antigo: {", ".join(antigos)} (o texto ou a voz mudou depois de publicado)')
    if sem_registro:
        print(f'AVISO: no ar, mas sem registro em {trabalho.pasta} para dizer se o texto mudou: '
              f'{", ".join(sem_registro)}')


def mostrar_lista(verbo, trabalho, prontos):
    total = sum(e['bytes'] for e in prontos)
    print(f'{verbo} ao R2 ({pt.BALDE}): {len(prontos)} arquivo(s), {total / 1e6:.1f} MB')
    for e in prontos:
        print(f'  {e["arquivo"]}  {e["bytes"]} bytes, {e["duracaoS"]} s  <- {trabalho.local(e)}')


def publicar(args, trabalho, midia, prontos, ler_chaves, criar_cliente, consultar, baixar):
    """Sobe os prontos e escreve o índice. Qualquer falha: o índice não muda (os que
    já subiram são reconhecidos na próxima vez). Devolve o código."""
    if getattr(args, 'publicar', False) is not True:
        raise ph.Recusa('publicar só com --publicar escrito no comando')
    if not prontos:
        print('nada pronto para publicar')
        return 0
    lingua, caminho = trabalho.variante.lingua, Path(midia) / trabalho.variante.indice
    trava, recusa = pt.tomar_trava(midia)
    if trava is None:
        print(f'trava: {recusa}')
        return 1
    chaves = None
    try:
        antes = json.loads(caminho.read_text(encoding='utf-8')) if caminho.exists() else None
        final = indice_com(antes, prontos)
        problemas = conferir_indice(final, lingua)
        problemas += [f'{e["id"]}: o arquivo local não é o que foi conferido' for e in prontos
                      if ph.sha256_de(trabalho.local(e)) != e['sha256']]
        if problemas:
            print('índice: nada foi enviado nem escrito:\n' + '\n'.join(f'  - {p}' for p in problemas))
            return 1
        perdidas = perdidas_do_ar(baixar(url_do_indice(trabalho.variante)), final)
        if perdidas:
            print(f'índice: nada foi enviado nem escrito: estão no ar e não estão em {caminho}: '
                  f'{", ".join(perdidas)}. Atualize este repositório (git pull) antes de publicar')
            return 1
        mostrar_lista('vão subir', trabalho, prontos)
        chaves = ler_chaves(args.r2)
        cliente = criar_cliente(chaves)
        for e in prontos:
            estado = ph.subir(cliente, trabalho.local(e), e['arquivo'], e['bytes'], e['sha256'])
            tamanho = consultar(final['audios'] + e['arquivo'])
            if tamanho != e['bytes']:
                raise ph.Recusa(f'{e["arquivo"]}: pela URL pública vieram {tamanho} bytes, e não {e["bytes"]}')
            print(f'R2: {e["arquivo"]} — {estado}, URL pública ok', flush=True)
        pt.escrever_json(caminho, final)
    except Exception as e:  # noqa: BLE001 — erro do R2 ou da rede: limpo, nunca cru
        print(f'publicação: {pt.descrever_erro(e, chaves)} — o índice não mudou')
        return 1
    finally:
        pt.soltar_trava(trava)
    print(f'índice escrito: {caminho} ({len(final["historias"])} áudios). Falta o commit por caminho '
          f'({trabalho.variante.indice.as_posix()}) e o push, só com o "pode" do Gregory')
    return 0


# ---------------------------------------------------------------------------
# A linha de comando
# ---------------------------------------------------------------------------

def contar(variante, textos, trabalho, com_saldo):
    paga = variante.nome == 'pt-catolico'
    contas = _custos(textos, paga)
    custos = {id_: conta for id_, (conta, _) in contas.items()}
    for t in textos:
        print(f'{t.id}  {custos[t.id]}  {"pronto  " if trabalho.entrada(t) else ""}{t.titulo}')

    def soma(quais):
        return f'{len(quais)} textos, {sum(custos[t.id] for t in quais)}'

    def partes(quais):
        return (f'(grátis: {soma([t for t in quais if t.gratis])}; '
                f'resto: {soma([t for t in quais if not t.gratis])})')

    for tipo, nome in NOMES.items():
        deste = [t for t in textos if t.tipo == tipo]
        if deste:
            print(f'{nome}: {soma(deste)} caracteres {partes(deste)}')
    print(f'total: {len(textos)} textos, {sum(custos.values())} caracteres'
          + (f' (com as tags de pausa; só a fala: {sum(fala for _, fala in contas.values())})' if paga else '')
          + f' {partes(textos)}')
    faltam = [t for t in textos if not trabalho.entrada(t)]
    if len(faltam) < len(textos):
        print(f'por fazer: {len(faltam)} textos, {sum(custos[t.id] for t in faltam)} caracteres')
    if not paga:
        print('voz sem custo: não há saldo a consultar')
    elif com_saldo:
        s = narrar.saldo(narrar.chave_api())
        if s is None:
            print('saldo: a ElevenLabs não informou')
            return 1
        acumulado = cobre = 0
        for t in faltam:
            acumulado += custos[t.id]
            if acumulado > s['restam']:
                break
            cobre += 1
        print(f'saldo: restam {s["restam"]}; o saldo cobre {cobre} de {len(faltam)} textos por fazer')
    return 0


def _argumentos(argv):
    ap = argparse.ArgumentParser(description=__doc__.split('\n')[0], allow_abbrev=False)
    ap.add_argument('--app', required=True, help='o repositório do app (só lido)')
    ap.add_argument('--variante', required=True, choices=list(VARIANTES))
    ap.add_argument('--so-contar', action='store_true', help='caracteres por texto, total e saldo; não gera')
    ap.add_argument('--sem-saldo', action='store_true', help='com --so-contar: não consulta a conta')
    ap.add_argument('--ids', help='hora-dificil-05,madrugada-01 (ou os ids dos áudios: hd-c-05,md-c-01)')
    ap.add_argument('--tipos', help='novena,luto,biblia,terco,culto,hora-dificil,madrugada: os textos inteiros desses '
                                    'tipos (com --ids, soma os dois)')
    ap.add_argument('--amostra-do-terco', action='store_true',
                    help='grava e monta só uma dezena, em <trabalho>/amostra, para ouvir antes do lote (com '
                         '--so-contar, diz quanto custa)')
    ap.add_argument('--limite', type=int, default=0, metavar='N',
                    help='só os N primeiros textos por fazer (os reprovados que não serão tentados não contam)')
    ap.add_argument('--es-audios', metavar='PASTA', help='variante es: a pasta dos FLAC do Kaggle (<id>.flac)')
    ap.add_argument('--gastar', action='store_true',
                    help='pt-catolico: autoriza gastar o saldo da ElevenLabs (só com o "pode" do Gregory)')
    ap.add_argument('--teto', type=int, metavar='N',
                    help='obrigatório com --gastar: o máximo de caracteres pagos na rodada, com as refações')
    ap.add_argument('--repetir-incertos', action='store_true',
                    help='pede (e paga) de novo o trecho que ficou sem resposta ou com áudio que não abre')
    ap.add_argument('--aceites', default=str(ACEITES_PADRAO),
                    help='o arquivo dos aceites à mão: chave do trecho | sha do áudio ouvido | motivo')
    ap.add_argument('--refazer-reprovados', action='store_true',
                    help='tenta de novo o que ficou reprovado (na voz paga, gasta de novo)')
    modo = ap.add_mutually_exclusive_group()
    modo.add_argument('--simular', action='store_true', help='o padrão: não sobe nada')
    modo.add_argument('--publicar', action='store_true',
                      help='sobe o que está pronto e escreve o índice; não gera — só com o "pode"')
    ap.add_argument('--midia', default=str(RAIZ), help='raiz de mídia (padrão: este repositório)')
    ap.add_argument('--trabalho', help='pasta de trabalho (padrão: ferramentas/agora/<variante>)')
    ap.add_argument('--r2', default=str(pt.CHAVES_R2_PADRAO), help='o arquivo das chaves do R2')
    args = ap.parse_args(argv)
    if args.so_contar and args.publicar:
        ap.error('--so-contar e --publicar: escolha um')
    if args.amostra_do_terco and (args.publicar or args.ids or args.tipos):
        ap.error('--amostra-do-terco não combina com --publicar, --ids nem --tipos')
    if args.gastar and (args.teto is None or args.teto <= 0):
        ap.error('--gastar pede --teto N (N > 0): o máximo de caracteres pagos nesta rodada')
    if args.variante == 'es' and not (args.es_audios or args.so_contar or args.publicar):
        ap.error('a variante es pede --es-audios <pasta dos FLAC do Kaggle>')
    if args.es_audios and not Path(args.es_audios).is_dir():
        ap.error(f'--es-audios: a pasta não existe: {args.es_audios}')
    return args


def _escolher(textos, ids, tipos=None):
    if not ids and not tipos:
        return textos
    quero = [i.strip() for i in (ids or '').split(',') if i.strip()]
    fora = [i for i in quero if not any(i in (t.id, t.origem) for t in textos)]
    if fora:
        sys.exit(f'--ids: não há {", ".join(fora)} nesta variante')
    pedidos = {i.strip(): {'biblia': BIBLIA}.get(i.strip(), i.strip()) for i in (tipos or '').split(',') if i.strip()}
    fora = [p for p, tipo in pedidos.items() if not any(t.tipo == tipo for t in textos)]
    if fora:
        sys.exit(f'--tipos: não há {", ".join(fora)} nesta variante')
    return [t for t in textos if t.id in quero or t.origem in quero or t.tipo in pedidos.values()]


def _gravar_amostra(trabalho, fonte, amostra):
    """Fora do índice e do estado dos textos; os trechos ficam, e o terço os aproveita."""
    destino = trabalho.pasta / 'amostra' / 'terco-uma-dezena.m4a'

    def fazer(t):
        pcm = fonte.gravar(t)
        if pcm is None:
            return False
        destino.parent.mkdir(exist_ok=True)
        provisorio = destino.with_name('preparando.m4a')
        duracao = finalizar(pcm + vm.silencio(vm.SILENCIO_FINAL), provisorio)
        provisorio.replace(destino)
        print(f'amostra do terço, uma dezena: {duracao:.0f} s\n  para ouvir: {destino}', flush=True)
        return True

    faltam, erro = rodar_textos(amostra, fazer)
    return 1 if erro else (3 if faltam else 0)


def _gravar(args, variante, trabalho, escolhidos, todos, ouvido):
    """Gera (ou, no espanhol, confere) e escreve a prévia do índice — ou só a amostra do terço."""
    if variante.nome == 'pt-catolico' and not args.gastar:
        print('a voz do Bispo é paga: para gerar, acrescente --gastar --teto N (só com o "pode" do Gregory); '
              'para ver quanto custa, --so-contar')
        return 1
    aceites = Aceites(args.aceites)
    trabalho.abrir()
    trava = Trava(trabalho.pasta)
    try:
        # Relido com a trava na mão: outra rodada pode ter acabado agora.
        trabalho = Trabalho(trabalho.pasta, variante, trabalho.hinos)
        ouvido = ouvido or OuvidoAgora(variante.lingua)
        if variante.lingua == 'es':
            fonte = Kaggle(trabalho, ouvido, aceites, args.es_audios, args.refazer_reprovados)
            fila = [t for t in escolhidos if not (trabalho.entrada(t) and fonte.ja_resolvido(t))]
        else:
            fila = [t for t in escolhidos if not trabalho.entrada(t)]
            fonte = Gravador(trabalho, MOTORES[variante.nome](args.teto), ouvido, aceites, args.refazer_reprovados,
                             args.repetir_incertos) if fila else None
        if args.amostra_do_terco:
            return _gravar_amostra(trabalho, fonte, escolhidos)
        print(f'{len(escolhidos)} textos, {len(escolhidos) - len(fila)} já prontos')
        fila = limitar(fila, args.limite, fonte.tenta) if fila else fila
        faltam, erro = rodar_textos(fila, fonte.fazer) if fila else ([], False)
        previa = indice_com(None, [e for e in map(trabalho.entrada, todos) if e])
        problemas = conferir_indice(previa, variante.lingua)
        if problemas:
            print('índice com problema (não foi escrito):\n' + '\n'.join(f'  - {p}' for p in problemas))
            return 1
        pt.escrever_json(trabalho.pasta / 'indice.json', previa)
    finally:
        trava.soltar()
    prontos = [e for e in map(trabalho.entrada, escolhidos) if e]
    print(f'prévia do índice: {trabalho.pasta / "indice.json"} ({len(previa["historias"])} áudios)')
    if prontos:
        mostrar_lista('simulação — com --publicar, subiria', trabalho, prontos)
    if faltam:
        print(f'faltam {len(faltam)}: {", ".join(faltam)}')
    return 1 if erro else (3 if faltam else 0)


def main(argv=None, ouvido=None, ler_chaves=None, criar_cliente=None, consultar=None, baixar=None):
    pt._console_tolerante()
    args = _argumentos(argv)
    variante = VARIANTES[args.variante]
    try:
        todos = ordem(ler_textos(args.app, args.variante))
        trabalho = Trabalho(args.trabalho or TRABALHO_PADRAO / variante.nome, variante, Path(args.midia) / 'hinos')
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f'textos: {type(e).__name__}: {e}')
        return 1
    escolhidos = ([amostra_do_terco(args.app, args.variante)] if args.amostra_do_terco
                  else _escolher(todos, args.ids, args.tipos))
    if args.so_contar:
        codigo = contar(variante, escolhidos, trabalho, not args.sem_saldo)
    elif args.publicar:
        prontos = [e for e in map(trabalho.entrada, escolhidos) if e]
        faltam = [t.id for t in escolhidos if not trabalho.entrada(t)]
        prontos = prontos[:args.limite] if args.limite else prontos
        codigo = publicar(args, trabalho, args.midia, prontos, ler_chaves or pt.ler_chaves_r2,
                          criar_cliente or pt.criar_cliente_r2, consultar or pt.consultar_url_publica,
                          baixar or baixar_indice_publico)
        if faltam:
            print(f'faltam {len(faltam)} (sem áudio pronto deste texto): {", ".join(faltam)}')
        codigo = codigo or (3 if faltam else 0)
    else:
        try:
            codigo = _gravar(args, variante, trabalho, escolhidos, todos, ouvido)
        except ph.Recusa as e:
            print(e)
            return 1
    avisar_textos_antigos(args.midia, trabalho.pasta, variante, todos)
    return codigo


if __name__ == '__main__':
    sys.exit(main())
