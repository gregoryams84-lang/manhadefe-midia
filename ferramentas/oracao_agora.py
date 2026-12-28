#!/usr/bin/env python3
"""Os áudios de «Preciso de uma oração agora» (versão 11.0 do app, Task 8): a
Oração para a Hora Difícil (30 situações) e a Voz na Madrugada (16 temas).

A única fonte dos textos são os JSON do app (--app): assets/content/agora/
{catolico,evangelico}/ e, no espanhol, espanhol/conteudo/agora/catolico/. O
repositório do app é só LIDO.

As três variantes:
  pt-catolico    a voz do Bispo na ElevenLabs (narrar.VOZES['catolico']). PAGA:
                 só gera com --gastar, e só depois do "pode" do Gregory.
  pt-evangelico  o Antonio, no motor grátis da Microsoft (voz_microsoft.py). Ele
                 não lê <break>: cada passagem é um pedido e as pausas entram
                 como silêncio exato. Nunca consulta chave nem saldo.
  es             a voz do senhor A, gravada no Kaggle (no repositório do app:
                 espanhol/ferramentas/kaggle/rodar_historias.py --textos). Aqui só
                 se normaliza, confere e indexa os FLAC de --es-audios.

O TEXTO FALADO: entre parágrafos, 0,8 s; as reticências viram pausa de 1,5 s na
Hora Difícil e 2,5 s na Madrugada (a Madrugada também é lida mais devagar).
Cada texto vai em TRECHOS de até 1.200 caracteres, cortados só entre
parágrafos: o trecho que o ouvido reprova é refeito sozinho, a ElevenLabs não
recebe 40 pausas num pedido só (muitas deixam a voz instável), e o Whisper
confere melhor um áudio curto.

A RODADA, na ordem: Hora Difícil grátis (5, 17, 20), o resto dela, Madrugada
1 a 16. Para cada trecho:
  1. (voz paga) consulta o saldo; antes de começar um texto, ele tem de caber
     inteiro; não coube: para limpo, com 3;
  2. gera, guarda o áudio no disco e só então confere — o que foi pago não se
     perde se a máquina cair;
  3. confere a duração (o fim cortado sem aviso, a voz que travou) e as palavras
     (os dois ouvidos do Whisper local de conferir_stt.py, por janelas cortadas
     no silêncio: no áudio longo o Whisper pula e repete pedaços);
  4. reprovado: refaz até 2 vezes, cada uma passando pelo saldo. Sobrou: o texto
     fica FORA do índice e não gasta de novo sozinho (só --refazer-reprovados).
Com todos os trechos aprovados, junta, leva a -17 LUFS e codifica em AAC mono
32 kbps 44,1 kHz. O estado fica em <trabalho>/estado.json (escrita atômica):
rodar de novo continua de onde parou; o texto ou a voz que mudou é refeito.

Em <trabalho> (padrão: ferramentas/agora/<variante>, com um .gitignore "*"):
  estado.json, trechos/*.wav, prontos/<id>-<sha8>.m4a e indice.json — a PRÉVIA
  do índice, só com o que está pronto. Os áudios vão ao R2, nunca ao git.

--simular (o padrão): mostra o que subiria; não sobe nada nem toca no índice do
repositório. ATENÇÃO: simular é sobre publicar; com --gastar, a voz paga gasta.
--publicar (SÓ com o "pode" do Gregory): não gera nada; mostra a lista, sobe ao
R2 o que está pronto (nunca sobrescreve), confere cada um pela URL pública e só
então escreve agora/indice.json (es/agora/indice.json no espanhol), mantendo as
entradas das outras vozes. Nunca faz commit nem push.

O índice tem o formato do das histórias (chave "historias"; id, n, titulo,
duracaoS, tradicoes, arquivo, bytes, sha256), com id `hd-c-05`, `md-e-01`,
`hd-c-m1`: as regras de ColecaoDeAudios.oracaoAgora (lib/historias/historia.dart).

Uso:
  python ferramentas/oracao_agora.py --app <repo> --variante pt-catolico --so-contar [--sem-saldo]
  python ferramentas/oracao_agora.py --app <repo> --variante pt-catolico --ids hora-dificil-05 --gastar
  python ferramentas/oracao_agora.py --app <repo> --variante pt-evangelico
  python ferramentas/oracao_agora.py --app <repo> --variante es --es-audios <saida>/kaggle/historias
  python ferramentas/oracao_agora.py --app <repo> --variante pt-evangelico --publicar    # só com o "pode"

Sai com 0 (tudo feito), 3 (parou limpo por saldo, sobrou reprovado ou falta
áudio) ou 1 (erro).
"""
import argparse
import hashlib
import json
import re
import subprocess
import sys
import tempfile
import wave
from dataclasses import dataclass
from functools import cached_property
from pathlib import Path
from urllib.parse import urlsplit

sys.path.insert(0, str(Path(__file__).resolve().parent))
import conferir_stt  # noqa: E402
import narrar  # noqa: E402
import preparar_historia as ph  # noqa: E402
import publicar_temporada as pt  # noqa: E402
import voz_microsoft as vm  # noqa: E402

RAIZ = Path(__file__).resolve().parents[1]
TRABALHO_PADRAO = RAIZ / 'ferramentas' / 'agora'

HORA_DIFICIL, MADRUGADA = 'hora-dificil', 'madrugada'
TIPOS = {HORA_DIFICIL: 'hd', MADRUGADA: 'md'}
NOMES = {HORA_DIFICIL: 'Hora Difícil', MADRUGADA: 'Madrugada'}

PAUSA_DO_PARAGRAFO = 0.8
PAUSA_DAS_RETICENCIAS = {HORA_DIFICIL: 1.5, MADRUGADA: 2.5}
TETO_DO_TRECHO = 1200          # caracteres, com as tags de pausa
# A Hora Difícil fala no ritmo dos cartões; a Madrugada, mais devagar (a
# ElevenLabs aceita speed de 0,7 a 1,2).
SPEED_DA_MADRUGADA = 0.78
VELOCIDADE_MICROSOFT = {HORA_DIFICIL: vm.VELOCIDADE, MADRUGADA: '-20%'}

REFAZER = 2                    # novas tentativas de um trecho reprovado
CARACTERES_POR_SEGUNDO = (6.0, 24.0)   # da fala, sem as pausas
ERROS_SEGUIDOS = 2             # da voz: depois disso, a rodada para
LUFS = -17.0
FOLGA_DO_NIVEL = 1.0
FOLGA_DA_DURACAO = 0.1

JANELA_DO_OUVIDO = 28.0        # segundos (o Whisper ouve de 30 em 30)
SILENCIO_DO_CORTE = 0.4
QUIETO_DB = -45.0

CAMPOS = {'id', 'n', 'titulo', 'duracaoS', 'tradicoes', 'arquivo', 'bytes', 'sha256'}
_ID = re.compile(r'(hd|md)-(c|e)-(\d{2}|m\d)', re.ASCII)
_ID_DO_TEXTO = re.compile(r'(hora-dificil|madrugada)-(\d{2}|m\d)', re.ASCII)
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

def _passagens(paragrafos, tipo):
    """[[fala, pausa depois em segundos]]; a última com 0. Reticências no fim (ou no
    começo) de um parágrafo não somam com a pausa dele: vale a maior — a
    ElevenLabs só aceita até 3 s por pausa."""
    saida = []
    for paragrafo in paragrafos:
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
    tamanhos = [len(texto_falado([p], tipo)) + tag for p in paragrafos]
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


@dataclass(frozen=True)
class Texto:
    origem: str               # hora-dificil-05
    letra: str
    tipo: str
    n: int
    titulo: str
    gratis: bool
    paragrafos: tuple

    @classmethod
    def do_json(cls, o, letra):
        m = _ID_DO_TEXTO.fullmatch(str(o.get('id')))
        if not m:
            raise ValueError(f'id de oração fora do formato: {o.get("id")!r}')
        paragrafos = o.get('texto')
        if not isinstance(paragrafos, list) or not paragrafos or \
                any(not isinstance(p, str) or not p.strip() for p in paragrafos):
            raise ValueError(f'{o["id"]}: "texto" tem de ser uma lista de parágrafos')
        if not ph._inteiro(o.get('n')) or not isinstance(o.get('titulo'), str) or not o['titulo'].strip():
            raise ValueError(f'{o["id"]}: sem "n" ou sem "titulo"')
        return cls(o['id'], letra, m.group(1), o['n'], o['titulo'].strip(), o.get('gratis') is True,
                   tuple(paragrafos))

    @property
    def id(self):
        """O id do áudio (OracaoAgora.idDoAudio, no app)."""
        return f'{TIPOS[self.tipo]}-{self.letra}-{self.origem.rsplit("-", 1)[1]}'

    @cached_property
    def trechos(self):
        return dividir(self.paragrafos, self.tipo)

    @property
    def custo(self):
        """Os caracteres que a voz recebe (as tags de pausa também contam)."""
        return sum(len(t['texto']) for t in self.trechos)

    @property
    def fala(self):
        return vm.texto_sem_tags(texto_falado(self.paragrafos, self.tipo))


def ordem(textos):
    """Hora Difícil grátis, o resto dela por número, Madrugada por número."""
    return sorted(textos, key=lambda t: (t.tipo != HORA_DIFICIL,
                                         t.tipo == HORA_DIFICIL and not t.gratis, t.n))


def ler_textos(app, variante):
    v = VARIANTES[variante]
    textos = []
    for tipo in TIPOS:
        dados = json.loads((Path(app) / v.textos / f'{tipo}.json').read_text(encoding='utf-8'))
        oracoes = [o for g in dados['grupos'] for o in g['oracoes']] if 'grupos' in dados else dados['oracoes']
        textos += [Texto.do_json(o, v.letra) for o in oracoes]
    ids = [t.id for t in textos]
    if len(set(ids)) != len(ids):
        raise ValueError('há id repetido nos textos do app')
    return textos


def cabe_no_saldo(texto, restam):
    return restam is not None and len(texto) <= restam


def duracao_plausivel(texto, segundos):
    """A fala (sem as pausas) entre 6 e 24 caracteres por segundo: fora disso a
    voz cortou o fim, repetiu ou travou."""
    pausas = sum(p for _, p in vm.segmentar(texto))
    fala = max(segundos - pausas, 0.01)
    return CARACTERES_POR_SEGUNDO[0] <= len(vm.texto_sem_tags(texto)) / fala <= CARACTERES_POR_SEGUNDO[1]


# ---------------------------------------------------------------------------
# As vozes
# ---------------------------------------------------------------------------

class SemSaldo(Exception):
    """O que falta não cabe no saldo: a parada limpa."""


class SaldoDesconhecido(RuntimeError):
    """A ElevenLabs não disse o saldo: sem ele, nada se gera."""


class MotorEleven:
    """A voz do Bispo (narrar.py), com o saldo conferido antes de cada pedido."""
    _NA_TABELA = 'agora'       # a chave provisória em narrar.VOZES

    def __init__(self):
        self._chave = narrar.chave_api()
        self._restam = None

    @staticmethod
    def voz(tipo):
        bispo = narrar.VOZES['catolico']
        if tipo != MADRUGADA:
            return bispo
        return dict(bispo, voice_settings=dict(bispo['voice_settings'], speed=SPEED_DA_MADRUGADA))

    @classmethod
    def identidade(cls, tipo):
        return ['elevenlabs', narrar.MODELO, cls.voz(tipo)]

    def restam(self):
        """O saldo de agora: o da conta ou o da última consulta menos o que esta
        rodada gastou desde então, o que for menor (a conta pode demorar a
        registrar)."""
        s = narrar.saldo(self._chave)
        if s is None:
            raise SaldoDesconhecido('a ElevenLabs não informou o saldo (chave recusada?)')
        self._restam = s['restam'] if self._restam is None else min(s['restam'], self._restam)
        return self._restam

    def exigir(self, texto):
        restam = self.restam()
        if not cabe_no_saldo(texto, restam):
            raise SemSaldo(f'pede {len(texto)} caracteres e restam {restam}')

    def gerar(self, texto, tipo):
        # narrar.sintetizar acha a voz em narrar.VOZES pela tradição: a voz desta
        # leitura entra na tabela só durante o pedido.
        narrar.VOZES[self._NA_TABELA] = self.voz(tipo)
        try:
            audio, _ = narrar.sintetizar(self._chave, {'texto': texto, 'tradicao': self._NA_TABELA}, 'auto')
        finally:
            del narrar.VOZES[self._NA_TABELA]
        if self._restam is not None:
            self._restam -= len(texto)
        pcm = vm.aparar(vm.pcm_de_audio(audio))
        if not pcm:
            raise RuntimeError('a voz voltou só silêncio')
        return pcm


class MotorMicrosoft:
    """O Antonio (voz_microsoft.py): grátis, sem chave e sem saldo."""

    @staticmethod
    def identidade(tipo):
        return [vm.MOTOR, vm.VOZES['evangelico'], VELOCIDADE_MICROSOFT[tipo]]

    def exigir(self, texto):
        pass

    def gerar(self, texto, tipo):
        pcm, _ = vm.narrar(texto, 'evangelico', velocidade=VELOCIDADE_MICROSOFT[tipo], silencio_final=0,
                           sintetizar=vm.sintetizar_pcm)
        return pcm


MOTORES = {'pt-catolico': MotorEleven, 'pt-evangelico': MotorMicrosoft}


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


def conferir_audio(ouvido, arquivo, texto, segundos):
    """[motivos] para reprovar; vazio = aprovado. A duração primeiro: é de graça."""
    if not duracao_plausivel(texto, segundos):
        return [f'duração implausível: {segundos:.1f} s para {len(vm.texto_sem_tags(texto))} caracteres']
    r = ouvido.avaliar(arquivo, vm.texto_sem_tags(texto))
    if r['aprovado']:
        return []
    return [f'esperado «{d.get("esperado")}», ouvido «{d.get("ouvido")}»' for d in r.get('diferencas') or []] \
        or [f'semelhança de {r.get("semelhanca")}']


# ---------------------------------------------------------------------------
# O estado e o arquivo pronto
# ---------------------------------------------------------------------------

def _hash(*partes):
    return hashlib.sha256(json.dumps(partes, ensure_ascii=False, sort_keys=True).encode('utf-8')).hexdigest()


class Trabalho:
    """A pasta de trabalho de uma variante e o estado dela."""

    def __init__(self, pasta, variante):
        self.pasta, self.variante = Path(pasta), variante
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
        pt.escrever_json(self.arquivo, self.estado)

    def assinatura(self, t):
        """Muda com o texto ou com a voz: o áudio guardado deixa de valer."""
        motor = MOTORES.get(self.variante.nome)
        voz = motor.identidade(t.tipo) if motor else ['kaggle', 'senhor A']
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
        self.estado['textos'][t.id] = {'assinatura': self.assinatura(t), 'estado': estado, **mais}
        self.salvar()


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


def _escrever_wav(pcm, destino):
    parcial = destino.with_suffix('.parte')
    parcial.write_bytes(vm.wav_de(pcm))
    parcial.replace(destino)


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
    """Os textos em português, trecho a trecho."""

    def __init__(self, trabalho, motor, ouvido, refazer_reprovados):
        self.trabalho, self.motor, self.ouvido = trabalho, motor, ouvido
        self.refazer_reprovados = refazer_reprovados

    def _registro(self, t, trecho):
        chave = _hash(self.motor.identidade(t.tipo), trecho['texto'])[:16]
        r = self.trabalho.estado['trechos'].setdefault(chave, {'texto': t.id, 'estado': 'novo', 'tentativas': 0})
        if r['estado'] in ('gerado', 'aprovado') and not (self.trabalho.pasta / 'trechos' / r['arquivo']).exists():
            r.update(estado='novo', tentativas=0)
        if r['estado'] == 'reprovado' and self.refazer_reprovados:
            r.update(estado='novo', tentativas=0)
        return chave, r

    def _trecho(self, t, k, trecho):
        """O PCM aprovado do trecho, ou None se ele ficou reprovado."""
        chave, r = self._registro(t, trecho)
        rotulo = f'{t.id} trecho {k}/{len(t.trechos)}'
        while r['estado'] != 'aprovado':
            if r['estado'] == 'reprovado':
                print(f'{rotulo}: reprovado — {"; ".join(r["motivos"])[:400]}\n'
                      f'  para ouvir: {self.trabalho.pasta / "trechos" / r["arquivo"]}', flush=True)
                return None
            if r['estado'] == 'novo':
                self.motor.exigir(trecho['texto'])
                pcm = self.motor.gerar(trecho['texto'], t.tipo)
                nome = f'{t.id}-{k}-{chave[:8]}-t{r["tentativas"] + 1}.wav'
                _escrever_wav(pcm, self.trabalho.pasta / 'trechos' / nome)
                r.update(estado='gerado', arquivo=nome, tentativas=r['tentativas'] + 1)
                self.trabalho.salvar()          # antes de ouvir: o que foi pago não se perde
            wav = self.trabalho.pasta / 'trechos' / r['arquivo']
            segundos = vm.segundos_de(_pcm_do_wav(wav))
            motivos = conferir_audio(self.ouvido, wav, trecho['texto'], segundos)
            if not motivos:
                r.update(estado='aprovado', motivos=[])
                print(f'{rotulo}: ok ({segundos:.1f} s, tentativa {r["tentativas"]})', flush=True)
            else:
                r.update(estado='reprovado' if r['tentativas'] > REFAZER else 'novo', motivos=motivos)
                if r['estado'] == 'novo':
                    print(f'{rotulo}: tentativa {r["tentativas"]} não passou, refaço — '
                          f'{"; ".join(motivos)[:300]}', flush=True)
            self.trabalho.salvar()
        return _pcm_do_wav(self.trabalho.pasta / 'trechos' / r['arquivo'])

    def fazer(self, t):
        """True (pronto) ou False (reprovado). SemSaldo antes de começar um texto que
        não cabe inteiro."""
        registros = [self._registro(t, x)[1] for x in t.trechos]
        # Com um trecho reprovado o texto não fica pronto: não se paga o resto dele.
        if not any(r['estado'] == 'reprovado' for r in registros):
            self.motor.exigir(''.join(x['texto'] for x, r in zip(t.trechos, registros) if r['estado'] == 'novo'))
        pedacos = []
        for k, trecho in sorted(enumerate(t.trechos, 1),
                                key=lambda par: registros[par[0] - 1]['estado'] != 'reprovado'):
            pcm = self._trecho(t, k, trecho)
            if pcm is None:
                self.trabalho.marcar(t, 'reprovado')
                return False
            pedacos.append((k, pcm + vm.silencio(trecho['pausa'])))
        pedacos.sort(key=lambda par: par[0])
        guardar_pronto(self.trabalho, t, b''.join(p for _, p in pedacos) + vm.silencio(vm.SILENCIO_FINAL))
        return True


class Kaggle:
    """Os FLAC do senhor A: normaliza, confere e indexa. Nada é gerado aqui."""

    def __init__(self, trabalho, ouvido, pasta, refazer_reprovados):
        self.trabalho, self.ouvido, self.pasta = trabalho, ouvido, Path(pasta)
        self.refazer_reprovados = refazer_reprovados

    def ja_resolvido(self, t):
        """O áudio pronto vale enquanto o FLAC é o mesmo (ou não está na pasta)."""
        r, flac = self.trabalho.registro(t), self.pasta / f'{t.id}.flac'
        return bool(r and (not flac.exists() or r.get('flac') == ph.sha256_de(flac)))

    def fazer(self, t):
        flac = self.pasta / f'{t.id}.flac'
        if not flac.exists():
            print(f'{t.id}: sem {flac.name} em {self.pasta}', flush=True)
            return False
        sha, r = ph.sha256_de(flac), self.trabalho.registro(t)
        if r and r['estado'] == 'reprovado' and r.get('flac') == sha and not self.refazer_reprovados:
            print(f'{t.id}: reprovado (o mesmo FLAC) — {"; ".join(r["motivos"])[:400]}', flush=True)
            return False
        pcm = vm.pcm_de_audio(flac.read_bytes())
        motivos = conferir_audio(self.ouvido, flac, texto_falado(t.paragrafos, t.tipo), vm.segundos_de(pcm))
        if motivos:
            print(f'{t.id}: reprovado — {"; ".join(motivos)[:400]}\n  o conserto é no Kaggle: o complemento '
                  '(rodar_historias.py --so) e o remontar_historia.py', flush=True)
            self.trabalho.marcar(t, 'reprovado', flac=sha, motivos=motivos)
            return False
        guardar_pronto(self.trabalho, t, pcm, flac=sha)
        return True


def rodar_textos(textos, fazer):
    """(ids por fazer, houve erro). Para no saldo; o erro de um texto não derruba os
    outros, dois erros seguidos param a rodada."""
    por_fazer, erro, seguidos = [], False, 0
    for i, t in enumerate(textos):
        try:
            if not fazer(t):
                por_fazer.append(t.id)
            seguidos = 0
        except SemSaldo as e:
            print(f'{t.id}: parei antes, por saldo — {e}', flush=True)
            return por_fazer + [x.id for x in textos[i:]], erro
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
        if not m or (lingua == 'es' and m.group(2) != 'c'):
            problemas.append(f'{rotulo}: id fora do formato <hd|md>-<c|e>-<NN ou mN>')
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
    """O índice com `entradas` no lugar das de mesmo id e as outras como estavam:
    Hora Difícil e depois Madrugada, por tradição e número."""
    novas = {e['id'] for e in entradas}
    outras = [h for h in (antes or {}).get('historias') or []
              if not (isinstance(h, dict) and h.get('id') in novas)]

    def chave(h):
        id_ = h.get('id') if isinstance(h, dict) else None
        if not isinstance(id_, str) or not _ID.fullmatch(id_):
            return ('~', 0)                     # o conferir_indice acusa
        return (id_[:4], _numero(id_))

    return {'versao': 1, 'audios': (antes or {}).get('audios') or ph.AUDIOS_PADRAO,
            'historias': sorted(outras + entradas, key=chave)}


def mostrar_lista(verbo, trabalho, prontos):
    total = sum(e['bytes'] for e in prontos)
    print(f'{verbo} ao R2 ({pt.BALDE}): {len(prontos)} arquivo(s), {total / 1e6:.1f} MB')
    for e in prontos:
        print(f'  {e["arquivo"]}  {e["bytes"]} bytes, {e["duracaoS"]} s  <- {trabalho.local(e)}')


def publicar(args, trabalho, midia, prontos, ler_chaves, criar_cliente, consultar):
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
    custos = {t.id: t.custo if paga else len(t.fala) for t in textos}
    for t in textos:
        print(f'{t.id}  {custos[t.id]}  {"pronto  " if trabalho.entrada(t) else ""}{t.titulo}')
    for tipo, nome in NOMES.items():
        deste = [t for t in textos if t.tipo == tipo]
        print(f'{nome}: {len(deste)} textos, {sum(custos[t.id] for t in deste)} caracteres')
    print(f'total: {len(textos)} textos, {sum(custos.values())} caracteres'
          + (f' (com as tags de pausa; só a fala: {sum(len(t.fala) for t in textos)})' if paga else ''))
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
        soma = cobre = 0
        for t in faltam:
            soma += custos[t.id]
            if soma > s['restam']:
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
    ap.add_argument('--limite', type=int, default=0, metavar='N', help='só os N primeiros textos por fazer')
    ap.add_argument('--es-audios', metavar='PASTA', help='variante es: a pasta dos FLAC do Kaggle (<id>.flac)')
    ap.add_argument('--gastar', action='store_true',
                    help='pt-catolico: autoriza gastar o saldo da ElevenLabs (só com o "pode" do Gregory)')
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
    if args.variante == 'es' and not (args.es_audios or args.so_contar or args.publicar):
        ap.error('a variante es pede --es-audios <pasta dos FLAC do Kaggle>')
    if args.es_audios and not Path(args.es_audios).is_dir():
        ap.error(f'--es-audios: a pasta não existe: {args.es_audios}')
    return args


def _escolher(textos, ids):
    if not ids:
        return textos
    quero = [i.strip() for i in ids.split(',') if i.strip()]
    fora = [i for i in quero if not any(i in (t.id, t.origem) for t in textos)]
    if fora:
        sys.exit(f'--ids: não há {", ".join(fora)} nesta variante')
    return [t for t in textos if t.id in quero or t.origem in quero]


def _gravar(args, variante, trabalho, escolhidos, todos, ouvido):
    """Gera (ou, no espanhol, confere) e escreve a prévia do índice."""
    if variante.nome == 'pt-catolico' and not args.gastar:
        print('a voz do Bispo é paga: para gerar, acrescente --gastar (só com o "pode" do Gregory); '
              'para ver quanto custa, --so-contar')
        return 1
    trabalho.abrir()
    trava = Trava(trabalho.pasta)
    try:
        # Relido com a trava na mão: outra rodada pode ter acabado agora.
        trabalho = Trabalho(trabalho.pasta, variante)
        ouvido = ouvido or OuvidoAgora(variante.lingua)
        if variante.lingua == 'es':
            fonte = Kaggle(trabalho, ouvido, args.es_audios, args.refazer_reprovados)
            fila = [t for t in escolhidos if not (trabalho.entrada(t) and fonte.ja_resolvido(t))]
        else:
            fila = [t for t in escolhidos if not trabalho.entrada(t)]
            fonte = Gravador(trabalho, MOTORES[variante.nome](), ouvido, args.refazer_reprovados) if fila else None
        print(f'{len(escolhidos)} textos, {len(escolhidos) - len(fila)} já prontos')
        fila = fila[:args.limite] if args.limite else fila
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


def main(argv=None, ouvido=None, ler_chaves=None, criar_cliente=None, consultar=None):
    pt._console_tolerante()
    args = _argumentos(argv)
    variante = VARIANTES[args.variante]
    try:
        todos = ordem(ler_textos(args.app, args.variante))
        trabalho = Trabalho(args.trabalho or TRABALHO_PADRAO / variante.nome, variante)
    except (OSError, ValueError, KeyError, TypeError) as e:
        print(f'textos: {type(e).__name__}: {e}')
        return 1
    escolhidos = _escolher(todos, args.ids)
    if args.so_contar:
        return contar(variante, escolhidos, trabalho, not args.sem_saldo)
    if args.publicar:
        prontos = [e for e in map(trabalho.entrada, escolhidos) if e]
        faltam = [t.id for t in escolhidos if not trabalho.entrada(t)]
        prontos = prontos[:args.limite] if args.limite else prontos
        codigo = publicar(args, trabalho, args.midia, prontos, ler_chaves or pt.ler_chaves_r2,
                          criar_cliente or pt.criar_cliente_r2, consultar or pt.consultar_url_publica)
        if faltam:
            print(f'faltam {len(faltam)} (sem áudio pronto deste texto): {", ".join(faltam)}')
        return codigo or (3 if faltam else 0)
    try:
        return _gravar(args, variante, trabalho, escolhidos, todos, ouvido)
    except ph.Recusa as e:
        print(e)
        return 1


if __name__ == '__main__':
    sys.exit(main())
