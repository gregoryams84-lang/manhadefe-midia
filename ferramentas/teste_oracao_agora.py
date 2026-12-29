#!/usr/bin/env python3
"""Testes de oracao_agora.py. Nada vai à rede: a ElevenLabs, a Microsoft, o
saldo, a chave, o ouvido, o R2 e a URL pública são dublês, e os que não são
esperados estouram. O ffmpeg e o ffprobe são os de verdade (a voz é um tom).

  python ferramentas/teste_oracao_agora.py          # sem pytest
  python -m pytest ferramentas/teste_oracao_agora.py

Cada teste tem a sua pasta temporária, com um "repo do app" de mentira.
"""
import array
import contextlib
import hashlib
import http.client
import io
import json
import math
import re
import sys
import tempfile
import traceback
import urllib.request
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
import conferir_stt  # noqa: E402
import narrar  # noqa: E402
import oracao_agora as oa  # noqa: E402
import preparar_historia as ph  # noqa: E402
import publicar_temporada as pt  # noqa: E402
import voz_microsoft as vm  # noqa: E402

_CICLO = array.array('h', [int(6000 * math.sin(2 * math.pi * i / 100)) for i in range(100)]).tobytes()


def tom(segundos):
    """PCM de um tom de 441 Hz, com 0,3 s de silêncio de cada lado (a borda
    que as vozes deixam)."""
    borda = vm.silencio(0.3)
    return borda + _CICLO * max(1, int(segundos * vm.TAXA / 100)) + borda


def fala_de(texto):
    """O áudio que uma voz de verdade daria: ~12 caracteres por segundo."""
    pausas = sum(float(x) for x in re.findall(r'time="([\d.]+)s"', texto))
    return tom(len(vm.texto_sem_tags(texto)) / 12 + pausas)


def oracao(id_, n, gratis=False, texto=None):
    o = {'id': id_, 'n': n, 'titulo': f'Título da {id_}', 'gratis': gratis,
         'texto': texto or [f'Primeira frase da oração {id_}.', 'Senhor, fica comigo. Amém.']}
    if id_.startswith('hora'):
        o.update(versiculo='Não temas.', versiculoRef='Isaías 41,10')
    return o


HORAS = [oracao('hora-dificil-01', 1), oracao('hora-dificil-05', 5, True), oracao('hora-dificil-17', 17, True)]
MADRUGADAS = [oracao('madrugada-01', 1, True, ['Respire. O ar entra… e o ar sai.', 'Boa noite.']),
              oracao('madrugada-02', 2)]


NOVENAS = {'versao': 1, 'novenas': [
    {'causa': 1, 'titulo': 'Novena por um emprego', 'cartao': 'x',
     'dias': [oracao('novena-11', 11, True), oracao('novena-12', 12)]},
    {'causa': 2, 'titulo': 'Novena pela saúde', 'cartao': 'x', 'dias': [oracao('novena-21', 21, True)]}]}
LUTO = {'versao': 1, 'oracoes': [oracao('luto-01', 1, True), oracao('luto-04', 4)]}
MARCOS = {'versao': 1, 'oracoes': [oracao('marcos-03', 3, texto=[
    '## Leitura', 'Jesus foi à beira do mar.', '## O que isso quer dizer', 'Deus chama. Amém.'])]}


def guia(texto):
    return {'voz': 'guia', 'texto': texto}


CULTO = {'versao': 1, 'dias': [{'dia': 1, 'gratis': True, 'oracao': 'culto-02'}], 'oracoes': [
    dict(oracao('culto-02', 2, True, ['## Acolhida', 'Boa segunda-feira para você.', 'Letra do hino']),
         fala=[guia('Boa segunda-feira para você.'), guia('Vamos orar com calma agora.'), {'pausaS': 4},
               guia('Vamos ouvir um hino.'), {'hino': 'domingo', 'vezes': 2},
               guia('Em nome de Jesus. Amém.')])]}
TIPOS_NOVOS = {'novena': NOVENAS, 'luto': LUTO, 'marcos': MARCOS}


def app_de_mentira(raiz, variante='pt-catolico', horas=None, madrugadas=None, **outros):
    """`outros`: o conteúdo dos outros JSON pelo nome (novena, luto, marcos, terco, culto)."""
    pasta = Path(raiz) / 'app' / oa.VARIANTES[variante].textos
    pasta.mkdir(parents=True, exist_ok=True)
    horas = HORAS if horas is None else horas
    madrugadas = MADRUGADAS if madrugadas is None else madrugadas
    (pasta / 'hora-dificil.json').write_text(json.dumps({'versao': 1, 'grupos': [
        {'titulo': 'Grupo A', 'oracoes': horas[:1]}, {'titulo': 'Grupo B', 'oracoes': horas[1:]}]}),
        encoding='utf-8')
    (pasta / 'madrugada.json').write_text(json.dumps({'versao': 1, 'oracoes': madrugadas}), encoding='utf-8')
    for nome, dados in outros.items():
        (pasta / f'{nome}.json').write_text(json.dumps(dados), encoding='utf-8')
    return Path(raiz) / 'app'


class Resposta:
    def __init__(self, status, corpo):
        self.status, self._corpo = status, corpo

    def read(self):
        if isinstance(self._corpo, BaseException):
            raise self._corpo
        return self._corpo


class Conta:
    """A ElevenLabs de mentira, na altura da conexão HTTP: a conta desce a cada
    pedido atendido. `falhas`, uma por conexão, na ordem: None (atende),
    ('abrir', erro), ('enviar', erro), ('resposta', erro), ('corpo', erro) ou
    (código HTTP, corpo)."""

    def __init__(self, restam=10 ** 6, falhas=(), audio=None):
        self.restam, self.pedidos, self.consultas = restam, [], 0
        self.falhas, self.posts, self.conexoes = list(falhas), 0, 0
        self.audio = audio or (lambda texto: vm.wav_de(fala_de(texto)))
        self.antes_do_post = lambda: None

    def saldo(self, chave):
        self.consultas += 1
        return {'plano': 'x', 'usados': 0, 'limite': self.restam, 'restam': self.restam}

    def conexao(self, host, **_):
        assert host == 'api.elevenlabs.io', host
        return Conexao(self)


class Conexao:
    def __init__(self, conta):
        self.conta, self.falha = conta, None

    def connect(self):
        self.conta.conexoes += 1
        self.falha = self.conta.falhas.pop(0) if self.conta.falhas else None
        if self.falha and self.falha[0] == 'abrir':
            raise self.falha[1]

    def request(self, metodo, caminho, body=None, headers=None):
        self.conta.antes_do_post()
        assert metodo == 'POST' and headers['xi-api-key'] == 'chave-falsa'
        self.conta.posts += 1
        self.caminho, self.corpo = caminho, json.loads(body)
        if self.falha and self.falha[0] == 'enviar':
            raise self.falha[1]

    def getresponse(self):
        if self.falha:
            tipo, valor = self.falha
            if tipo == 'resposta':
                raise valor
            return Resposta(200 if tipo == 'corpo' else tipo, valor)
        texto = self.corpo['text']
        assert len(texto) <= self.conta.restam, 'pediu mais do que o saldo'
        self.conta.restam -= len(texto)
        voz = re.fullmatch(r'/v1/text-to-speech/(\w+)\?output_format=mp3_44100_128', self.caminho).group(1)
        self.conta.pedidos.append((texto, voz, self.corpo['voice_settings']['speed']))
        return Resposta(200, self.conta.audio(texto))

    def close(self):
        pass


class Ouvido:
    """Aprova tudo, menos os textos que têm um dos `ruins`, e estes só as
    primeiras `vezes`. Reprova sempre na mesma palavra, ou (`mudando`) cada vez
    numa diferente."""

    def __init__(self, ruins=(), vezes=99, mudando=False):
        self.ruins, self.vezes, self.ouvidas, self.mudando = ruins, vezes, [], mudando

    def avaliar(self, arquivo, esperado):
        assert Path(arquivo).stat().st_size > 1000
        self.ouvidas.append(esperado)
        ruim = any(r in esperado for r in self.ruins) and self.ouvidas.count(esperado) <= self.vezes
        palavra = f'palavra{len(self.ouvidas)}' if self.mudando else 'fica comigo'
        return {'aprovado': not ruim, 'semelhanca': 0.5 if ruim else 1.0,
                'diferencas': [{'op': 'delete', 'esperado': palavra, 'ouvido': ''}] if ruim else []}


def proibido(nome):
    def _(*a, **k):
        raise AssertionError(f'{nome} não podia ser chamado')
    return _


def finalizar_rapido(pcm, destino):
    """No lugar do ffmpeg (5 processos por áudio) nos testes que não são do
    arquivo: o de verdade roda com `ffmpeg=True`."""
    Path(destino).write_bytes(pcm)
    return vm.segundos_de(pcm)


@contextlib.contextmanager
def bancada(conta=None, edge=None, ffmpeg=False):
    """Troca todas as portas para fora. Sem `conta` e sem `edge`, chamar a
    voz (ou o saldo, ou a chave) é erro."""
    with contextlib.ExitStack() as pilha:
        for modulo, nome, falso in (
                (narrar, 'chave_api', (lambda: 'chave-falsa') if conta else proibido('chave_api')),
                (narrar, 'saldo', conta.saldo if conta else proibido('saldo')),
                (narrar, 'sintetizar', proibido('narrar.sintetizar')),      # ele repete o pedido sozinho
                (http.client, 'HTTPSConnection', conta.conexao if conta else proibido('HTTPSConnection')),
                (urllib.request, 'urlopen', proibido('urlopen')),
                (oa.time, 'sleep', lambda s: None),
                (oa, 'baixar_indice_publico', proibido('baixar_indice_publico')),
                (vm, 'sintetizar_pcm', edge or proibido('voz_microsoft.sintetizar_pcm')),
                (oa, 'finalizar', oa.finalizar if ffmpeg else finalizar_rapido),
                (pt, 'ler_chaves_r2', proibido('ler_chaves_r2')),
                (pt, 'criar_cliente_r2', proibido('criar_cliente_r2')),
                (pt, 'consultar_url_publica', proibido('consultar_url_publica'))):
            pilha.enter_context(mock.patch.object(modulo, nome, falso))
        yield


def rodar(args, **portas):
    tela = io.StringIO()
    with contextlib.redirect_stdout(tela):
        codigo = oa.main([str(a) for a in args], **portas)
    return codigo, tela.getvalue()


def comando(tmp, variante='pt-catolico', *mais, gastar=True):
    return ['--app', Path(tmp) / 'app', '--variante', variante, '--midia', Path(tmp) / 'midia',
            '--trabalho', Path(tmp) / 'trabalho', '--aceites', Path(tmp) / 'aceites.txt',
            *(['--gastar'] if gastar and variante == 'pt-catolico' else []),
            *(['--teto', 10 ** 6] if gastar and variante == 'pt-catolico' and '--teto' not in mais else []), *mais]


def estado(tmp):
    return json.loads((tmp / 'trabalho' / 'estado.json').read_text(encoding='utf-8'))


def aceite(tela):
    """(chave, sha) da linha de aceite que a ferramenta mostra."""
    return re.search(r'([0-9a-f]{16}) \| ([0-9a-f]{64}) \| ', tela).groups()


def recusa(funcao, *args):
    """O texto do SystemExit."""
    with contextlib.redirect_stderr(io.StringIO()) as erro, contextlib.redirect_stdout(io.StringIO()):
        try:
            funcao(*args)
        except SystemExit as e:
            return f'{e.code} {erro.getvalue()}'
    raise AssertionError('devia ter recusado')


@contextlib.contextmanager
def pasta():
    with tempfile.TemporaryDirectory(prefix='oracao-agora-') as tmp:
        (Path(tmp) / 'midia').mkdir()
        yield Path(tmp)


def previa(tmp):
    return json.loads((tmp / 'trabalho' / 'indice.json').read_text(encoding='utf-8'))


# ---------- o texto falado ----------

def teste_paragrafo_vira_pausa_de_0_8():
    assert oa.texto_falado(['Um.', 'Dois.\nTrês.'], 'hora-dificil') == 'Um.<break time="0.8s"/>Dois. Três.'


def teste_reticencias_1_5_na_hora_dificil_e_2_5_na_madrugada():
    assert oa.texto_falado(['O ar entra… e o ar sai.'], 'hora-dificil') == \
        'O ar entra<break time="1.5s"/>e o ar sai.'
    assert oa.texto_falado(['O ar entra... e o ar sai.'], 'madrugada') == \
        'O ar entra<break time="2.5s"/>e o ar sai.'


def teste_nao_sobra_reticencias_nem_pausa_dobrada_nem_pontuacao_solta():
    texto = oa.texto_falado(['“Descanse…” Fique…, aqui…', '…com Deus…'], 'madrugada')
    assert '…' not in texto and '...' not in texto
    # no fim do parágrafo vale a pausa maior, uma vez só (a ElevenLabs aceita até 3 s); no fim, nenhuma
    assert texto == ('“Descanse”<break time="2.5s"/>Fique<break time="2.5s"/>aqui<break time="2.5s"/>'
                     'com Deus'), texto


def teste_ordem_todos_os_gratis_primeiro_e_depois_por_tipo_e_numero():
    ids = [('hora-dificil-m1', 31), ('madrugada-02', 2), ('hora-dificil-20', 20), ('hora-dificil-01', 1),
           ('madrugada-01', 1), ('hora-dificil-17', 17), ('hora-dificil-06', 6), ('hora-dificil-05', 5)]
    textos = [oa.Texto.do_json(oracao(i, n, n in (5, 17, 20) or i == 'madrugada-01'), 'c') for i, n in ids]
    assert [t.id for t in oa.ordem(textos)] == ['hd-c-05', 'hd-c-17', 'hd-c-20', 'md-c-01', 'hd-c-01', 'hd-c-06',
                                                'hd-c-m1', 'md-c-02']
    # os sete tipos, embaralhados: os grátis na frente e, em cada parte, a mesma ordem dos tipos
    tipos = ['culto', 'terco', 'marcos', 'luto', 'novena', 'madrugada', 'hora-dificil']
    textos = [oa.Texto.do_json(oracao(f'{t}-0{n}', n, n == 2), 'c') for t in tipos for n in (2, 1)]
    prefixos = ['hd', 'md', 'nv', 'lt', 'mc', 'tc', 'cu']
    assert [t.id for t in oa.ordem(textos)] == [f'{p}-c-02' for p in prefixos] + [f'{p}-c-01' for p in prefixos]


def teste_subtitulo_nunca_e_falado_e_vira_pausa_de_2_s():
    texto = MARCOS['oracoes'][0]['texto']
    assert oa.texto_falado(texto, 'marcos') == 'Jesus foi à beira do mar.<break time="2.0s"/>Deus chama. Amém.'
    # reticências antes do subtítulo: vale a pausa maior; subtítulo no fim não deixa pausa pendurada
    assert oa.texto_falado(['Um…', '## Dois', 'Três.', '## Quatro'], 'marcos') == 'Um<break time="2.0s"/>Três.'
    # nem quando o texto é cortado bem no subtítulo
    longo = ['## Leitura', *['a' * 280 + '.'] * 4, '## Depois', *['b' * 280 + '.'] * 4]
    trechos = oa.dividir(longo, 'marcos')
    assert len(trechos) == 2 and '#' not in str(trechos) and 'Depois' not in str(trechos)
    assert [t['pausa'] for t in trechos] == [2.0, 0] and trechos[1]['texto'].startswith('bbb')


def teste_o_luto_e_mais_lento_que_a_hora_dificil_e_os_outros_vao_no_ritmo_dela():
    bispo = oa.MotorEleven.voz('hora-dificil')['voice_settings']['speed']
    madrugada = oa.MotorEleven.voz('madrugada')['voice_settings']['speed']
    assert madrugada < oa.MotorEleven.voz('luto')['voice_settings']['speed'] < bispo
    assert oa.MotorMicrosoft.identidade('luto')[2] == '-18%'
    for tipo in ('novena', 'marcos', 'culto'):
        assert oa.MotorEleven.identidade(tipo) == oa.MotorEleven.identidade('hora-dificil')
        assert oa.MotorMicrosoft.identidade(tipo) == oa.MotorMicrosoft.identidade('hora-dificil')


def teste_le_os_formatos_do_app_e_diz_o_que_pulou():
    with pasta() as tmp:
        app_de_mentira(tmp, **TIPOS_NOVOS)
        app_de_mentira(tmp, 'pt-evangelico', culto=CULTO, novena=NOVENAS)
        tela = io.StringIO()
        with contextlib.redirect_stdout(tela):
            textos = oa.ler_textos(tmp / 'app', 'pt-catolico')
        assert [t.id for t in textos if t.tipo not in ('hora-dificil', 'madrugada')] == \
            ['nv-c-11', 'nv-c-12', 'nv-c-21', 'lt-c-01', 'lt-c-04', 'mc-c-03']
        assert 'culto.json' in tela.getvalue() and 'terco.json' in tela.getvalue(), tela.getvalue()
        assert 'luto.json' not in tela.getvalue()
        tela = io.StringIO()
        with contextlib.redirect_stdout(tela):
            textos = oa.ler_textos(tmp / 'app', 'pt-evangelico')
        assert [t.id for t in textos][-1] == 'cu-e-02' and 'nv-e-12' in [t.id for t in textos]
        assert all(f'{n}.json' in tela.getvalue() for n in ('luto', 'marcos', 'terco')), tela.getvalue()
        # sem a Hora Difícil, a pasta é que está errada: não é um item a pular
        (tmp / 'app' / oa.VARIANTES['pt-catolico'].textos / 'hora-dificil.json').unlink()
        try:
            oa.ler_textos(tmp / 'app', 'pt-catolico')
        except FileNotFoundError:
            pass
        else:
            raise AssertionError('devia ter recusado')


def teste_tipos_escolhe_e_soma_se_aos_ids():
    with pasta() as tmp, bancada():
        app_de_mentira(tmp, **TIPOS_NOVOS)

        def ids(*mais):
            _, tela = rodar(comando(tmp, 'pt-catolico', '--so-contar', '--sem-saldo', *mais, gastar=False))
            return re.findall(r'^(\w\w-c-\d\d) ', tela, re.M)

        assert ids('--tipos', 'luto,novena') == ['nv-c-11', 'nv-c-21', 'lt-c-01', 'nv-c-12', 'lt-c-04']
        assert ids('--tipos', 'biblia') == ids('--tipos', 'marcos') == ['mc-c-03']
        assert ids('--tipos', 'biblia', '--ids', 'hd-c-05') == ['hd-c-05', 'mc-c-03']
        for ruim in ('novenas', 'culto'):            # não existe; não há nesta variante
            assert ruim in recusa(rodar, comando(tmp, 'pt-catolico', '--so-contar', '--tipos', ruim, gastar=False))


def teste_so_contar_separa_gratis_e_resto_por_tipo():
    with pasta() as tmp, bancada():
        app_de_mentira(tmp, **TIPOS_NOVOS)
        _, tela = rodar(comando(tmp, 'pt-catolico', '--so-contar', '--sem-saldo', gastar=False))
        custo = {t.id: t.custo for t in oa.ler_textos(tmp / 'app', 'pt-catolico')}
        gratis = custo['nv-c-11'] + custo['nv-c-21']
        assert (f'Novena: 3 textos, {gratis + custo["nv-c-12"]} caracteres (grátis: 2 textos, {gratis}; '
                f'resto: 1 textos, {custo["nv-c-12"]})') in tela, tela
        assert 'Bíblia: 1 textos' in tela and 'grátis: 0 textos, 0' in tela and 'Culto' not in tela


def teste_fala_curta_nao_e_reprovada_por_ser_dita_devagar():
    assert oa.duracao_plausivel('Ó meu Jesus,', 2.8)          # 4 caracteres por segundo
    assert oa.duracao_plausivel('Amém.', 1.2)
    assert not oa.duracao_plausivel('Ó meu Jesus,', 0.3)      # cortou
    assert not oa.duracao_plausivel('Ó meu Jesus,', 9.0)      # travou
    assert not oa.duracao_plausivel('Ó meu Jesus, perdoai-nos.', 8.0)


# ---------- a montagem (os textos com «fala») ----------

def sinal(frequencia, segundos, volume=6000):
    """PCM de um tom puro, sem borda."""
    return array.array('h', [int(volume * math.sin(2 * math.pi * frequencia * i / vm.TAXA))
                             for i in range(int(segundos * vm.TAXA))]).tobytes()


def ouvir_sinais(pcm):
    """[(frequência aproximada ou 0 no silêncio, segundos)] de um PCM de tons."""
    amostras, passo, saida = array.array('h', pcm), vm.TAXA // 20, []
    for i in range(0, len(amostras) - passo + 1, passo):
        janela = amostras[i:i + passo]
        cruza = sum((a < 0) != (b < 0) for a, b in zip(janela, janela[1:])) * 10
        f = 0 if max(map(abs, janela)) < 60 else round(cruza / 100) * 100
        if saida and saida[-1][0] == f:
            saida[-1][1] += 0.05
        else:
            saida.append([f, 0.05])
    return [(f, round(s, 1)) for f, s in saida if s > 0.06]


def hino_de_mentira(tmp, id_='domingo', segundos=2.0, volume=20000):
    destino = tmp / 'midia' / 'hinos' / f'{id_}.m4a'
    vm.gravar_m4a(sinal(200, segundos, volume), destino, narrar.PARAMETROS_AAC)
    return destino.parent


def teste_o_culto_e_montado_na_ordem_com_as_pausas_e_o_hino_duas_vezes():
    texto = oa.Texto.do_json(CULTO['oracoes'][0], 'e')
    assert [x['texto'] for x in texto.trechos] == ['Boa segunda-feira para você.', 'Vamos orar com calma agora.',
                                                   'Vamos ouvir um hino.', 'Em nome de Jesus. Amém.']
    with pasta() as tmp:
        hinos = hino_de_mentira(tmp)
        pcm = oa.montar(texto, lambda x: sinal(1000, 1.5), hinos)
        assert [(f, round(s)) if f else (f, s) for f, s in ouvir_sinais(pcm)] == \
            [(1000, 2), (0, 0.8), (1000, 2), (0, 4.0), (1000, 2), (0, 0.8), (200, 2), (0, 0.8), (200, 2),
             (0, 0.8), (1000, 2)], ouvir_sinais(pcm)
        # o hino, que veio alto, fica 2 dB abaixo da voz
        def nivel(som):
            (tmp / 'x.wav').write_bytes(vm.wav_de(som))
            return ph.medir_lufs(tmp / 'x.wav')
        ini = int(1.5 * 3 * vm.TAXA + (0.8 + 4 + 0.8) * vm.TAXA) * 2
        assert abs(nivel(pcm[:int(1.5 * vm.TAXA) * 2]) - nivel(pcm[ini:ini + 2 * vm.TAXA * 2]) - 2) < 0.5


def teste_o_culto_inteiro_na_voz_gratis_vai_ao_indice_e_o_hino_nao_vai_ao_ouvido():
    pedidos, ouvido = [], Ouvido()

    def edge(texto, voz, velocidade):
        pedidos.append(texto)
        return fala_de(texto)

    with pasta() as tmp, bancada(edge=edge, ffmpeg=True):
        app_de_mentira(tmp, 'pt-evangelico', culto=CULTO)
        so_o_culto = comando(tmp, 'pt-evangelico', '--tipos', 'culto')
        codigo, tela = rodar(so_o_culto, ouvido=ouvido)      # sem o hino: erro, e nenhuma voz é pedida
        assert codigo == 1 and 'domingo.m4a' in tela and pedidos == [], tela
        hino_de_mentira(tmp)
        codigo, tela = rodar(so_o_culto, ouvido=ouvido)
        assert codigo == 0, tela
        h, = previa(tmp)['historias']
        assert (h['id'], h['n']) == ('cu-e-02', 2) and oa.conferir_indice(previa(tmp)) == []
        assert len(pedidos) == len(ouvido.ouvidas) == 4      # as quatro falas, e nada do hino
        assert 'Letra do hino' not in ' '.join(pedidos)
        pedidos.clear()
        assert rodar(so_o_culto, ouvido=ouvido)[0] == 0 and pedidos == []


def teste_hino_trocado_ou_versao_nova_da_montagem_monta_de_novo_sem_pedir_nenhuma_fala():
    pedidos, ouvido = [], Ouvido()

    def edge(texto, voz, velocidade):
        pedidos.append(texto)
        return fala_de(texto)

    with pasta() as tmp, bancada(edge=edge):
        app_de_mentira(tmp, 'pt-evangelico', culto=CULTO)
        so_o_culto = comando(tmp, 'pt-evangelico', '--tipos', 'culto')
        hino_de_mentira(tmp)
        assert rodar(so_o_culto, ouvido=ouvido)[0] == 0 and len(pedidos) == len(ouvido.ouvidas) == 4
        antes = previa(tmp)['historias'][0]
        assert '1 já prontos' in rodar(so_o_culto, ouvido=ouvido)[1]
        hino_de_mentira(tmp, segundos=3.0)
        codigo, tela = rodar(so_o_culto, ouvido=ouvido)
        depois = previa(tmp)['historias'][0]
        assert codigo == 0 and '0 já prontos' in tela and 'cu-e-02: pronto' in tela, tela
        assert depois['duracaoS'] == antes['duracaoS'] + 2 and depois['sha256'] != antes['sha256']
        with mock.patch.object(oa, 'VERSAO_DA_MONTAGEM', 'outra'):
            codigo, tela = rodar(so_o_culto, ouvido=ouvido)
            assert codigo == 0 and 'cu-e-02: pronto' in tela, tela
        assert len(pedidos) == len(ouvido.ouvidas) == 4          # nem a voz nem o ouvido outra vez


def teste_fala_torta_no_json_recusa():
    for ruim in ({'voz': 'padre', 'texto': 'Oi.'}, {'texto': 'Oi.'}, {'voz': 'guia', 'texto': ' '}, {'pausaS': -1},
                 {'pausaS': True}, {'hino': '../x', 'vezes': 1}, {'hino': 'domingo', 'vezes': 0}, 'Oi.', {}):
        try:
            oa.Texto.do_json(dict(CULTO['oracoes'][0], fala=[guia('Oi.'), ruim]), 'e')
        except ValueError as e:
            assert 'culto-02' in str(e), e
        else:
            raise AssertionError(ruim)


def teste_cabe_no_saldo():
    assert oa.cabe_no_saldo('abcde', 5) and not oa.cabe_no_saldo('abcde', 4)
    assert not oa.cabe_no_saldo('abcde', None)


def teste_dividir_so_no_paragrafo_e_o_texto_inteiro_continua_la():
    paragrafos = [f'Parágrafo {i} ' + 'a' * 280 + '.' for i in range(9)] + ['Um… dois…', 'Fim.']
    trechos = oa.dividir(paragrafos, 'madrugada')
    assert len(trechos) >= 3
    assert all(len(t['texto']) <= oa.TETO_DO_TRECHO for t in trechos)
    junto = ''.join(t['texto'] + (f'<break time="{t["pausa"]}s"/>' if t['pausa'] else '') for t in trechos)
    assert junto == oa.texto_falado(paragrafos, 'madrugada')
    assert trechos[-1]['pausa'] == 0
    # o fim curto não vira um pedido de uma frase só
    parelhos = [len(t['texto']) for t in oa.dividir(['a' * 280 + '.'] * 8 + ['Boa noite.'], 'madrugada')]
    assert len(parelhos) == 3 and min(parelhos) > 500, parelhos


def teste_duracao_plausivel_acusa_o_fim_cortado():
    texto = 'a' * 120 + '<break time="2.5s"/>' + 'b' * 120
    assert oa.duracao_plausivel(texto, 240 / 12 + 2.5)
    assert not oa.duracao_plausivel(texto, 6.0)       # cortou
    assert not oa.duracao_plausivel(texto, 90.0)      # repetiu ou travou


# ---------- as vozes ----------

def teste_a_voz_do_bispo_e_a_de_narrar_e_a_madrugada_e_mais_lenta():
    conta = Conta()
    with bancada(conta):
        motor = oa.MotorEleven(100)
        motor.pedir('Oi.', 'hora-dificil')
        motor.pedir('Oi.', 'madrugada')
    bispo = narrar.VOZES['catolico']
    assert [p[1] for p in conta.pedidos] == [bispo['voice_id']] * 2
    assert conta.pedidos[0][2] == bispo['voice_settings']['speed'] == 0.85
    assert 0.7 <= conta.pedidos[1][2] < 0.85        # 0,7 é o mínimo da ElevenLabs
    assert set(narrar.VOZES) == {'catolico', 'evangelico'}      # a tabela dos cartões não muda


def teste_microsoft_junta_o_silencio_entre_pedidos_separados_e_nunca_ve_a_tag():
    pedidos = []

    def edge(texto, voz, velocidade):
        pedidos.append((texto, voz, velocidade))
        return tom(1.0)

    with bancada(edge=edge):
        pcm = oa.MotorMicrosoft().gerar('O ar entra<break time="2.5s"/>e o ar sai.<break time="0.8s"/>Fim.',
                                        'madrugada')
        oa.MotorMicrosoft().gerar('Oi.', 'hora-dificil')
    assert [p[0] for p in pedidos] == ['O ar entra', 'e o ar sai.', 'Fim.', 'Oi.']
    assert {p[1] for p in pedidos} == {'pt-BR-AntonioNeural'}
    lento, normal = int(pedidos[0][2].rstrip('%')), int(pedidos[3][2].rstrip('%'))
    assert lento < normal < 0
    # 3 falas de 1 s com as margens (0,1 + 0,2) e as pausas exatas
    assert abs(vm.segundos_de(pcm) - (3 * 1.3 + 2.5 + 0.8)) < 0.02, vm.segundos_de(pcm)
    meio = pcm[int((1.3 + 0.1) * vm.TAXA) * 2:int((1.3 + 2.4) * vm.TAXA) * 2]
    assert meio.count(0) == len(meio)


def teste_evangelico_usa_a_microsoft_e_nunca_a_chave_nem_o_saldo():
    with pasta() as tmp, bancada(edge=lambda t, v, r: fala_de(t)):
        app_de_mentira(tmp, 'pt-evangelico')
        assert rodar(comando(tmp, 'pt-evangelico', '--so-contar'))[0] == 0
        codigo, tela = rodar(comando(tmp, 'pt-evangelico', '--ids', 'madrugada-01'), ouvido=Ouvido())
        assert codigo == 0, tela
        h, = previa(tmp)['historias']
        assert (h['id'], h['tradicoes']) == ('md-e-01', ['evangelico'])


# ---------- contar ----------

def teste_so_contar_diz_caracteres_total_saldo_e_quantos_cabem_sem_gerar():
    conta = Conta(150)
    with pasta() as tmp, bancada(conta):
        app_de_mentira(tmp)
        codigo, tela = rodar(comando(tmp, 'pt-catolico', '--so-contar', gastar=False))
        assert codigo == 0 and conta.pedidos == [] and not (tmp / 'trabalho').exists()
        custo = len('Primeira frase da oração hora-dificil-05.<break time="0.8s"/>Senhor, fica comigo. Amém.')
        assert re.search(rf'hd-c-05\s+{custo}\b', tela), tela
        assert 'Hora Difícil: 3 textos' in tela and 'Madrugada: 2 textos' in tela
        assert re.search(r'total: 5 textos, \d+ caracteres', tela)
        assert 'restam 150' in tela and 'o saldo cobre 1 de 5' in tela, tela


def teste_so_contar_sem_saldo_nao_toca_na_conta():
    with pasta() as tmp, bancada():
        app_de_mentira(tmp)
        codigo, tela = rodar(comando(tmp, 'pt-catolico', '--so-contar', '--sem-saldo', gastar=False))
        assert codigo == 0 and 'total: 5 textos' in tela


# ---------- a rodada ----------

def teste_voz_paga_sem_gastar_nao_gera():
    with pasta() as tmp, bancada():
        app_de_mentira(tmp)
        codigo, tela = rodar(comando(tmp, gastar=False), ouvido=Ouvido())
        assert codigo == 1 and '--gastar' in tela


def teste_saldo_para_dois_textos_e_meio_grava_dois_e_para_limpo():
    with pasta() as tmp:
        app_de_mentira(tmp)
        custos = [t.custo for t in oa.ordem(oa.ler_textos(tmp / 'app', 'pt-catolico'))]
        conta = Conta(custos[0] + custos[1] + custos[2] // 2)
        with bancada(conta):
            codigo, tela = rodar(comando(tmp), ouvido=Ouvido())
            assert codigo == 3, tela
            assert len(conta.pedidos) == 2 and conta.restam == custos[2] // 2
            assert [h['id'] for h in previa(tmp)['historias']] == ['hd-c-05', 'hd-c-17']
            faltam = tela[tela.index('faltam'):]
            assert all(i in faltam for i in ('hd-c-01', 'md-c-01', 'md-c-02')) and 'hd-c-05' not in faltam
            # rodar de novo, com saldo: só o que falta
            conta.restam = 10 ** 6
            conta.pedidos.clear()
            codigo, tela = rodar(comando(tmp), ouvido=Ouvido())
            assert codigo == 0 and len(conta.pedidos) == 3, tela
            conta.pedidos.clear()
            assert rodar(comando(tmp), ouvido=Ouvido())[0] == 0 and conta.pedidos == []
            assert conta.consultas > 0


def teste_texto_mudado_e_gerado_de_novo():
    conta = Conta()
    with pasta() as tmp, bancada(conta):
        app_de_mentira(tmp)
        assert rodar(comando(tmp, 'pt-catolico', '--ids', 'hora-dificil-05'), ouvido=Ouvido())[0] == 0
        antes = previa(tmp)['historias'][0]['sha256']
        app_de_mentira(tmp, horas=[HORAS[0], oracao('hora-dificil-05', 5, True, ['Outro texto. Amém.'])])
        codigo, _ = rodar(comando(tmp, 'pt-catolico', '--ids', 'hd-c-05'), ouvido=Ouvido())
        assert codigo == 0 and len(conta.pedidos) == 2 and previa(tmp)['historias'][0]['sha256'] != antes


def teste_trecho_reprovado_e_refeito_ate_passar():
    conta, ouvido = Conta(), Ouvido(ruins=['dificil-05'], vezes=2, mudando=True)
    with pasta() as tmp, bancada(conta):
        app_de_mentira(tmp)
        codigo, tela = rodar(comando(tmp, 'pt-catolico', '--ids', 'hd-c-05'), ouvido=ouvido)
        assert codigo == 0 and len(conta.pedidos) == 3, tela
        assert '<break' not in ouvido.ouvidas[0]


def teste_o_que_sobra_reprovado_fica_fora_do_indice_e_nao_gasta_de_novo():
    conta = Conta()
    with pasta() as tmp, bancada(conta):
        app_de_mentira(tmp)
        ouvido = Ouvido(ruins=['dificil-05'], mudando=True)
        codigo, tela = rodar(comando(tmp, 'pt-catolico', '--limite', '2'), ouvido=ouvido)
        assert codigo == 3 and len(conta.pedidos) == 3 + 1, tela
        assert [h['id'] for h in previa(tmp)['historias']] == ['hd-c-17']
        assert 'reprovado' in tela and 'palavra3' in tela
        conta.pedidos.clear()
        assert rodar(comando(tmp, 'pt-catolico', '--ids', 'hd-c-05'), ouvido=ouvido)[0] == 3
        assert conta.pedidos == []
        codigo, _ = rodar(comando(tmp, 'pt-catolico', '--ids', 'hd-c-05', '--refazer-reprovados'),
                          ouvido=Ouvido())
        assert codigo == 0 and len(conta.pedidos) == 1


def teste_cada_nova_tentativa_passa_pelo_saldo():
    with pasta() as tmp:
        app_de_mentira(tmp)
        custo = next(t for t in oa.ler_textos(tmp / 'app', 'pt-catolico') if t.id == 'hd-c-05').custo
        conta = Conta(2 * custo + 5)
        with bancada(conta):
            codigo, tela = rodar(comando(tmp, 'pt-catolico', '--ids', 'hd-c-05'),
                                 ouvido=Ouvido(ruins=['dificil-05'], mudando=True))
        assert codigo == 3 and len(conta.pedidos) == 2 and conta.restam == 5, tela
        assert previa(tmp)['historias'] == []


def teste_audio_pago_nao_se_perde_se_o_ouvido_cair():
    class Cai:
        def avaliar(self, arquivo, esperado):
            raise KeyboardInterrupt

    conta = Conta()
    with pasta() as tmp, bancada(conta):
        app_de_mentira(tmp)
        try:
            rodar(comando(tmp, 'pt-catolico', '--ids', 'hd-c-05'), ouvido=Cai())
        except KeyboardInterrupt:
            pass
        json.loads((tmp / 'trabalho' / 'estado.json').read_text(encoding='utf-8'))
        codigo, _ = rodar(comando(tmp, 'pt-catolico', '--ids', 'hd-c-05'), ouvido=Ouvido())
        assert codigo == 0 and len(conta.pedidos) == 1


def teste_audio_cortado_reprova_mesmo_com_o_ouvido_dizendo_sim():
    conta = Conta(audio=lambda texto: vm.wav_de(tom(0.5)))
    with pasta() as tmp, bancada(conta):
        app_de_mentira(tmp)
        codigo, tela = rodar(comando(tmp, 'pt-catolico', '--ids', 'hd-c-05'), ouvido=Ouvido())
        assert codigo == 3 and previa(tmp)['historias'] == [] and 'duração' in tela
        assert len(conta.pedidos) == 3 and not re.search(r'[0-9a-f]{64} \| ', tela)     # não há aceite para isso


def teste_erro_da_voz_sai_com_1_e_a_chave_recusada_tambem():
    conta = Conta(falhas=[(401, b'x')] * 2)
    with pasta() as tmp, bancada(conta):
        app_de_mentira(tmp)
        codigo, tela = rodar(comando(tmp), ouvido=Ouvido())
        assert codigo == 1 and 'HTTP 401' in tela and conta.posts == 2
        assert {r['estado'] for r in estado(tmp)['trechos'].values()} == {'novo'}     # recusado: não foi cobrado
        with mock.patch.object(narrar, 'saldo', lambda c: None):
            codigo, tela = rodar(comando(tmp), ouvido=Ouvido())
        assert codigo == 1 and conta.pedidos == [], tela


def teste_id_que_nao_existe_recusa():
    with pasta() as tmp, bancada():
        app_de_mentira(tmp)
        assert 'hd-c-99' in recusa(rodar, comando(tmp, 'pt-catolico', '--so-contar', '--ids', 'hd-c-99'))


# ---------- o arquivo pronto e o índice ----------

def teste_arquivo_aac_mono_44100_em_menos_17_lufs_e_entrada_completa():
    with pasta() as tmp, bancada(Conta(), ffmpeg=True):
        app_de_mentira(tmp)
        assert rodar(comando(tmp, 'pt-catolico', '--ids', 'madrugada-01'), ouvido=Ouvido())[0] == 0
        h, = previa(tmp)['historias']
        assert set(h) == {'id', 'n', 'titulo', 'duracaoS', 'tradicoes', 'arquivo', 'bytes', 'sha256'}
        assert (h['id'], h['n'], h['titulo'], h['tradicoes']) == \
            ('md-c-01', 1, 'Título da madrugada-01', ['catolico'])
        arquivo = tmp / 'trabalho' / 'prontos' / Path(h['arquivo']).name
        dados = arquivo.read_bytes()
        assert h['sha256'] == hashlib.sha256(dados).hexdigest() and h['bytes'] == len(dados)
        assert h['arquivo'] == f'agora/md-c-01-{h["sha256"][:8]}.m4a'
        assert ph.sondar_audio(arquivo) == ('aac', 'LC', 1, 44100)
        assert abs(ph.medir_lufs(arquivo) + 17) <= 1
        assert h['duracaoS'] == round(ph.sondar_duracao(arquivo))
        assert (tmp / 'trabalho' / '.gitignore').read_text(encoding='utf-8') == '*\n'


def teste_conferir_indice_tem_as_regras_do_app():
    boa = {'id': 'hd-c-05', 'n': 5, 'titulo': 'Estou com medo', 'duracaoS': 120, 'tradicoes': ['catolico'],
           'arquivo': 'agora/hd-c-05-1a2b3c4d.m4a', 'bytes': 10, 'sha256': '1a2b3c4d' + '0' * 56}

    def indice(*hs, **mais):
        return {'versao': 1, 'audios': ph.AUDIOS_PADRAO, 'historias': list(hs), **mais}

    assert oa.conferir_indice(indice(boa), 'pt') == []
    es = dict(boa, id='hd-c-m1', n=31, arquivo='es/agora/hd-c-m1-1a2b3c4d.m4a')
    assert oa.conferir_indice(indice(es), 'es') == []
    evangelica = dict(boa, id='hd-e-05', tradicoes=['evangelico'], arquivo='agora/hd-e-05-1a2b3c4d.m4a')
    assert oa.conferir_indice(indice(boa, evangelica), 'pt') == []
    for ruim in (dict(boa, id='h05'), dict(boa, id='hd-c-5'), dict(boa, id='hd-x-05'), dict(boa, n=0),
                 dict(boa, n=6), dict(boa, n=True), dict(boa, titulo=' '), dict(boa, duracaoS=0),
                 dict(boa, duracaoS=1.5), dict(boa, tradicoes=[]), dict(boa, tradicoes=['evangelico']),
                 dict(boa, arquivo='historias/hd-c-05-1a2b3c4d.m4a'), dict(boa, arquivo='agora/../x.m4a'),
                 dict(boa, arquivo='agora/hd-c-05.mp3'), dict(boa, bytes=0), dict(boa, sha256='A' * 64),
                 {k: v for k, v in boa.items() if k != 'titulo'}, 'texto'):
        assert oa.conferir_indice(indice(ruim), 'pt'), ruim
    assert oa.conferir_indice(indice(boa, boa), 'pt')

    def outra(id_, n, letra):
        return dict(boa, id=id_, n=n, arquivo=f'agora/{id_}-1a2b3c4d.m4a',
                    tradicoes=[{'c': 'catolico', 'e': 'evangelico'}[letra]])

    for id_, n, letra in (('nv-c-14', 14, 'c'), ('nv-e-14', 14, 'e'), ('lt-e-31', 31, 'e'), ('mc-c-03', 3, 'c'),
                          ('cu-e-02', 2, 'e'), ('tc-c-01', 1, 'c')):
        assert oa.conferir_indice(indice(outra(id_, n, letra)), 'pt') == [], id_
    # não há culto católico nem terço evangélico; e só os sete prefixos
    for id_, n, letra in (('cu-c-02', 2, 'c'), ('tc-e-01', 1, 'e'), ('xx-c-01', 1, 'c')):
        assert oa.conferir_indice(indice(outra(id_, n, letra)), 'pt'), id_
    assert oa.conferir_indice(indice(boa), 'es')                                  # a pasta da outra língua
    assert oa.conferir_indice(indice(dict(evangelica, arquivo='es/' + evangelica['arquivo'])), 'es')
    assert oa.conferir_indice(indice(boa, versao=2), 'pt')
    for base in ('http://video.manhadefe.com.br/', 'https://outro.com/', 'https://video.manhadefe.com.br',
                 'https://video.manhadefe.com.br/?a=/', None):
        assert oa.conferir_indice(indice(boa, audios=base), 'pt'), base
    assert oa.conferir_indice([], 'pt') and oa.conferir_indice({'versao': 1}, 'pt')


# ---------- simular e publicar ----------

class R2Falso:
    def __init__(self):
        self.objetos, self.envios = {}, []

    def head_object(self, Bucket, Key):
        if Key not in self.objetos:
            erro = Exception('404')
            erro.response = {'Error': {'Code': '404'}, 'ResponseMetadata': {'HTTPStatusCode': 404}}
            raise erro
        return self.objetos[Key]

    def upload_file(self, arquivo, balde, chave, ExtraArgs=None):
        self.envios.append(chave)
        self.objetos[chave] = {'ContentLength': Path(arquivo).stat().st_size,
                               'Metadata': ExtraArgs['Metadata']}


def portas(r2, tamanho=None, no_ar=None):
    def consultar(url):
        assert url.startswith(ph.AUDIOS_PADRAO), url
        return tamanho or r2.objetos[url[len(ph.AUDIOS_PADRAO):]]['ContentLength']
    return dict(ler_chaves=lambda caminho: pt.ChavesR2('e', 'i', 's', 'u'), criar_cliente=lambda chaves: r2,
                consultar=consultar, baixar=lambda url: no_ar)


def teste_simular_e_o_padrao_e_nada_sobe_nem_muda_o_indice_do_repositorio():
    with pasta() as tmp, bancada(Conta()):
        app_de_mentira(tmp)
        for mais in ((), ('--simular',)):
            codigo, tela = rodar(comando(tmp, 'pt-catolico', '--ids', 'hd-c-05', *mais), ouvido=Ouvido())
            assert codigo == 0 and 'subiria' in tela and 'agora/hd-c-05-' in tela, tela
        assert list((tmp / 'midia').iterdir()) == []


def teste_publicar_tem_de_ser_escrito_inteiro_e_nao_combina_com_simular():
    with pasta() as tmp, bancada():
        app_de_mentira(tmp)
        assert '--pub' in recusa(rodar, comando(tmp, 'pt-catolico', '--pub'))
        assert 'not allowed' in recusa(rodar, comando(tmp, 'pt-catolico', '--publicar', '--simular'))
        try:
            oa.publicar(argparse_sem_publicar(), None, None, [], None, None, None, None)
        except ph.Recusa:
            pass
        else:
            raise AssertionError('publicar() sem --publicar devia recusar')


def argparse_sem_publicar():
    return type('Args', (), {'publicar': False})()


def teste_publicar_mostra_a_lista_sobe_e_escreve_o_indice_sem_gerar_nada():
    r2 = R2Falso()
    with pasta() as tmp:
        app_de_mentira(tmp)
        with bancada(Conta()):
            rodar(comando(tmp, 'pt-catolico', '--limite', '2'), ouvido=Ouvido())
        outra = {'id': 'hd-e-05', 'n': 5, 'titulo': 'x', 'duracaoS': 9, 'tradicoes': ['evangelico'],
                 'arquivo': 'agora/hd-e-05-1a2b3c4d.m4a', 'bytes': 9, 'sha256': '1a2b3c4d' + '0' * 56}
        pt.escrever_json(tmp / 'midia' / 'agora' / 'indice.json',
                         {'versao': 1, 'audios': ph.AUDIOS_PADRAO, 'historias': [outra]})
        with bancada():      # nem voz, nem saldo, nem chave da ElevenLabs
            codigo, tela = rodar(comando(tmp, 'pt-catolico', '--publicar', gastar=False), **portas(r2))
        assert codigo == 3, tela                # três textos ainda sem áudio
        assert len(r2.envios) == 2 and all(tela.index(c) < tela.index('R2:') for c in r2.envios), tela
        final = json.loads((tmp / 'midia' / 'agora' / 'indice.json').read_text(encoding='utf-8'))
        assert [h['id'] for h in final['historias']] == ['hd-c-05', 'hd-c-17', 'hd-e-05']
        assert final['historias'][2] == outra and oa.conferir_indice(final, 'pt') == []
        assert not (tmp / 'midia' / pt.TRAVA).exists()
        with bancada():      # de novo: já estava
            codigo, tela = rodar(comando(tmp, 'pt-catolico', '--publicar', '--ids', 'hd-c-05', gastar=False),
                                 **portas(r2))
        assert codigo == 0 and len(r2.envios) == 2 and 'já estava' in tela


def teste_publicar_com_a_url_publica_errada_nao_muda_o_indice():
    with pasta() as tmp:
        app_de_mentira(tmp)
        with bancada(Conta()):
            rodar(comando(tmp, 'pt-catolico', '--limite', '1'), ouvido=Ouvido())
        with bancada():
            codigo, _ = rodar(comando(tmp, 'pt-catolico', '--publicar', gastar=False), **portas(R2Falso(), 7))
        assert codigo == 1 and not (tmp / 'midia' / 'agora').exists()


def teste_publicar_nao_leva_audio_de_texto_que_mudou():
    r2 = R2Falso()
    with pasta() as tmp:
        app_de_mentira(tmp)
        with bancada(Conta()):
            rodar(comando(tmp, 'pt-catolico', '--ids', 'hd-c-05'), ouvido=Ouvido())
        app_de_mentira(tmp, horas=[HORAS[0], oracao('hora-dificil-05', 5, True, ['Outro texto. Amém.'])])
        with bancada():
            codigo, _ = rodar(comando(tmp, 'pt-catolico', '--publicar', '--ids', 'hd-c-05', gastar=False),
                              **portas(r2))
        assert codigo == 3 and r2.envios == []


# ---------- o terço com o coro ----------

def coro(texto):
    return {'voz': 'coro', 'texto': texto}


FIXAS = {'pai-nosso': [guia('Pai nosso que estais nos céus.'), coro('O pão nosso de cada dia nos dai hoje. Amém.')],
         'ave-maria': [guia('Ave Maria, cheia de graça.'), coro('Santa Maria, Mãe de Deus. Amém.')],
         'gloria': [guia('Glória ao Pai, e ao Filho.'), coro('Como era no princípio. Amém.')],
         'fatima': [guia('Ó meu Jesus,'), coro('perdoai-nos, livrai-nos do fogo do inferno.')]}
DEZENA = [{'oracao': 'pai-nosso', 'vezes': 1}, {'oracao': 'ave-maria', 'vezes': 10}, {'oracao': 'gloria', 'vezes': 1},
          {'oracao': 'fatima', 'vezes': 1}]


def conjunto(n):
    return dict(oracao(f'terco-0{n}', n, n == 1), fala=[
        guia(f'Que bom rezar com você no conjunto {n}.'), {'oracao': 'ave-maria', 'vezes': 3},
        {'oracao': 'gloria', 'vezes': 1}, guia(f'Primeiro mistério do conjunto {n}.'), {'pausaS': 3}, *DEZENA,
        guia(f'Segundo mistério do conjunto {n}.'), {'pausaS': 3}, *DEZENA])


TERCOS = {'versao': 1, 'dias': [], 'fixas': FIXAS, 'oracoes': [conjunto(1), conjunto(2)]}
FRASES = [p['texto'] for partes in FIXAS.values() for p in partes]


def ler_terco(variante='pt-catolico', dados=TERCOS):
    with pasta() as tmp, contextlib.redirect_stdout(io.StringIO()):
        app_de_mentira(tmp, variante, terco=dados)
        return [t for t in oa.ler_textos(tmp / 'app', variante) if t.tipo == 'terco']


@contextlib.contextmanager
def bancada_do_terco(conta, dados=TERCOS):
    """(a pasta, os pedidos à Microsoft); o ffmpeg de verdade só na montagem."""
    pedidos = []

    def edge(texto, voz, velocidade):
        pedidos.append((texto, voz, velocidade))
        return fala_de(texto)

    with pasta() as tmp, bancada(conta, edge=edge):
        app_de_mentira(tmp, terco=dados)
        yield tmp, pedidos


SO_O_TERCO = ('pt-catolico', '--tipos', 'terco')


def teste_o_terco_curto_sai_na_ordem_guia_coro_pausa_e_hino():
    dados = dict(TERCOS, oracoes=[dict(conjunto(1), fala=[
        guia('Que bom rezar com você hoje.'), {'pausaS': 3}, {'oracao': 'ave-maria', 'vezes': 2},
        {'hino': 'domingo', 'vezes': 1}, guia('Que Deus abençoe a sua casa.')])])
    texto, = ler_terco(dados=dados)
    pedidos = []

    def gravar(x):
        pedidos.append(x)
        return sinal(1500 if x.get('voz') else 1000, 2.0)

    with pasta() as tmp:
        ouvido = ouvir_sinais(oa.montar(texto, gravar, hino_de_mentira(tmp)))
    assert [f for f, _ in ouvido] == [1000, 0, 1000, 1500, 0, 1000, 1500, 0, 200, 0, 1000], ouvido
    pausas = [s for f, s in ouvido if not f]
    # depois da fala, a do JSON; entre as orações, a curta; antes do hino e depois dele, a do parágrafo
    assert abs(pausas[0] - 3) < 0.11 and all(abs(p - q) < 0.11 for p, q in zip(pausas[1:], (0.4, 0.8, 0.8))), ouvido
    # cada gravação é pedida uma vez: 2 falas, e a Ave-Maria com 2 leituras do guia e de cada voz do coro
    assert len(pedidos) == 2 + 2 + 2 * 3


def teste_as_leituras_se_alternam_e_o_que_se_repete_e_gravado_uma_vez():
    texto = ler_terco()[0]
    ave = [p['falas'] for p in texto.passos if p.get('falas') and 'Ave Maria' in p['falas'][0]['texto']]
    assert [f[0].get('leitura', 1) for f in ave] == [k % 4 + 1 for k in range(23)]
    de_cada = {}
    for x in texto.trechos:
        if x['texto'] in FRASES:
            de_cada.setdefault((x.get('voz'), x['texto']), []).append(x.get('leitura', 1))
    assert de_cada[None, 'Ave Maria, cheia de graça.'] == [1, 2, 3, 4]
    assert len([k for k in de_cada if k[1].startswith('Santa Maria')]) == 3      # as três vozes
    assert all(v == ([1, 2, 3, 4] if 'Maria' in texto_ else [1, 2]) for (_, texto_), v in de_cada.items()), de_cada


def teste_o_coro_soma_as_tres_vozes_no_mesmo_andamento():
    # três vozes com andamentos diferentes: acabam juntas (mais o atraso), sem estourar
    vozes = [sinal(1000, 2.0, 30000), sinal(1000, 2.4, 30000), sinal(1000, 2.2, 30000)]
    soma = oa.somar(vozes)
    assert abs(vm.segundos_de(soma) - (2.2 + 0.08)) < 0.06, vm.segundos_de(soma)
    amostras = array.array('h', soma)
    assert max(map(abs, amostras)) < 32000
    # no começo só a primeira voz soa: as outras entram 40 e 80 ms depois
    comeco, meio = (max(map(abs, amostras[int(i * vm.TAXA):int(f * vm.TAXA)])) for i, f in ((0, 0.035), (0.5, 1.5)))
    assert 0 < comeco < meio * 0.6, (comeco, meio)
    assert oa.somar(vozes[:1]) == vozes[0]


def teste_as_vozes_do_coro_sao_as_tres_da_microsoft_e_o_guia_e_o_bispo():
    conta, ouvido = Conta(), Ouvido()
    with bancada_do_terco(conta) as (tmp, pedidos):
        codigo, tela = rodar(comando(tmp, *SO_O_TERCO), ouvido=ouvido)
        assert codigo == 0, tela
        assert [h['id'] for h in previa(tmp)['historias']] == ['tc-c-01', 'tc-c-02']
        santa = [p for p in pedidos if p[0].startswith('Santa Maria')]
        assert {v: sum(p[1] == v for p in santa) for v in {p[1] for p in santa}} == dict.fromkeys(
            ('pt-BR-AntonioNeural', 'pt-BR-FranciscaNeural', 'pt-BR-ThalitaMultilingualNeural'), 4)
        # a Microsoft repete o mesmo áudio para o mesmo pedido: as leituras mudam no andamento
        assert len({p[2] for p in santa}) == 4
        guia_ = [p[0] for p in conta.pedidos]
        assert guia_.count('Ave Maria, cheia de graça.') == 4 and guia_.count('Ó meu Jesus,') == 2
        assert not any(t.startswith('Santa Maria') for t in guia_)       # o coro nunca é pago
        assert len(guia_) == (4 + 2 * 3) + 2 * 3                         # as fixas uma vez, e 3 falas por conjunto
        # cada gravação passou pelo ouvido, uma vez
        assert len(ouvido.ouvidas) == len(conta.pedidos) + len(pedidos)
        # as orações vão mais ligeiras do que as falas
        assert {p[2] for p in conta.pedidos if p[0].startswith('Ave')} == {1.0}
        assert {p[2] for p in conta.pedidos if p[0].startswith('Que bom')} == {0.85}


def teste_saldo_que_acaba_no_meio_do_terco_para_limpo_e_nao_paga_de_novo():
    so_o_1 = ('pt-catolico', '--ids', 'terco-01')
    conta = Conta()
    with bancada_do_terco(conta) as (tmp, pedidos):
        def saldo(chave):                 # cobria o terço inteiro; a meio, outra tarefa gastou o resto
            conta.restam = 3 if conta.posts == 5 else 10 ** 6
            return {'restam': conta.restam}

        with mock.patch.object(narrar, 'saldo', saldo):
            codigo, tela = rodar(comando(tmp, *so_o_1), ouvido=Ouvido())
        assert codigo == 3 and 'por saldo' in tela and conta.posts == 5, tela
        assert previa(tmp)['historias'] == []
        conta.restam, antes = 10 ** 6, len(pedidos)
        assert rodar(comando(tmp, *so_o_1), ouvido=Ouvido())[0] == 0
        esperado = [x for x in ler_terco()[0].trechos]
        assert conta.posts == sum(not x.get('voz') for x in esperado)
        assert len(pedidos) == sum(bool(x.get('voz')) for x in esperado) and antes < len(pedidos)


def teste_terco_no_so_contar_nao_conta_o_coro_nem_as_fixas_duas_vezes():
    conta = Conta()
    with bancada_do_terco(conta) as (tmp, _):
        _, tela = rodar(comando(tmp, *SO_O_TERCO, '--so-contar', '--sem-saldo', gastar=False))
        total = int(re.search(r'Terço: 2 textos, (\d+) caracteres', tela).group(1))
        assert rodar(comando(tmp, *SO_O_TERCO), ouvido=Ouvido())[0] == 0
        assert total == sum(len(p[0]) for p in conta.pedidos), tela


def teste_amostra_do_terco_e_uma_dezena_e_o_terco_aproveita_o_que_ela_gravou():
    conta = Conta()
    with bancada_do_terco(conta) as (tmp, pedidos):
        amostra = (*SO_O_TERCO[:1], '--amostra-do-terco')
        assert '--gastar' in rodar(comando(tmp, *amostra, gastar=False), ouvido=Ouvido())[1] and conta.posts == 0
        codigo, tela = rodar(comando(tmp, *amostra, '--so-contar', '--sem-saldo', gastar=False))
        custo = int(re.search(r'total: 1 textos, (\d+) caracteres', tela).group(1))
        codigo, tela = rodar(comando(tmp, *amostra), ouvido=Ouvido())
        assert codigo == 0, tela
        arquivo, = (tmp / 'trabalho' / 'amostra').iterdir()
        assert arquivo.suffix == '.m4a' and str(arquivo) in tela
        falas = [p[0] for p in conta.pedidos]
        assert custo == sum(map(len, falas))
        assert falas[0] == 'Primeiro mistério do conjunto 1.' and not any('Segundo' in f for f in falas)
        assert falas.count('Ave Maria, cheia de graça.') == 4 and falas.count('Pai nosso que estais nos céus.') == 1
        # não entra no estado como terço pronto, nem no índice
        assert estado(tmp)['textos'] == {} and not (tmp / 'trabalho' / 'indice.json').exists()
        assert rodar(comando(tmp, 'pt-catolico', '--ids', 'terco-01'), ouvido=Ouvido())[0] == 0
        falas = [p[0] for p in conta.pedidos]
        assert falas.count('Ave Maria, cheia de graça.') == 4 and falas.count('Primeiro mistério do conjunto 1.') == 1
        assert '--amostra-do-terco' in recusa(rodar, comando(tmp, *amostra, '--publicar', gastar=False))
    with pasta() as tmp, bancada():
        app_de_mentira(tmp, 'pt-evangelico')
        assert 'terço' in recusa(rodar, comando(tmp, 'pt-evangelico', '--amostra-do-terco'))


def teste_terco_torto_no_json_recusa():
    for dados in (dict(TERCOS, fixas={}), dict(TERCOS, fixas=dict(FIXAS, gloria=[])),
                  dict(TERCOS, fixas=dict(FIXAS, gloria=[{'voz': 'padre', 'texto': 'x'}])),
                  dict(TERCOS, oracoes=[dict(conjunto(1), fala=[guia('Oi.'), {'oracao': 'gloria', 'vezes': 0}])])):
        try:
            ler_terco(dados=dados)
        except ValueError as e:
            assert 'terco-01' in str(e), e
        else:
            raise AssertionError(dados)


def teste_es_o_terco_e_um_flac_por_fala_na_voz_do_senhor_a():
    with pasta() as tmp, bancada():
        app_de_mentira(tmp, 'es', terco=TERCOS)
        kaggle = tmp / 'historias'
        kaggle.mkdir()
        t = ler_terco('es')[0]
        assert not any(x.get('voz') for x in t.trechos) and len(t.trechos) == 3 + 2 * 4 + 6 * 2
        nomes = [oa.nome_da_fala(x) for x in t.trechos]
        assert len(set(nomes)) == len(nomes) and all(re.fullmatch(r'tc-c-[0-9a-f]{10}-[1-4]', n) for n in nomes)

        # o mesmo nome que o narracao_es.py dá (o teste de lá tem a mesma conta)
        assert oa.nome_da_fala({'texto': '¡Dios te salve, María!'}) == 'tc-c-2f1ceaf741-1'

        def gravar(x, borda=0.4):
            som = vm.silencio(borda) + fala_de(x['texto']) + vm.silencio(borda)
            vm._ffmpeg(['-y', '-f', 's16le', '-ac', '1', '-ar', str(vm.TAXA), '-i', '-',
                        str(kaggle / f'{oa.nome_da_fala(x)}.flac')], som)

        for x in t.trechos[1:]:
            gravar(x)
        so_o_1 = comando(tmp, 'es', '--es-audios', kaggle, '--ids', 'terco-01')
        ouvido = Ouvido(ruins=['Segundo mistério'])
        codigo, tela = rodar(so_o_1, ouvido=ouvido)
        assert codigo == 3 and f'{nomes[0]}.flac' in tela and ouvido.ouvidas == [], tela     # falta um: nem ouve
        gravar(t.trechos[0])
        codigo, tela = rodar(so_o_1, ouvido=ouvido)
        assert codigo == 3 and 'Segundo mistério' in tela and len(ouvido.ouvidas) == len(nomes), tela
        # de novo: o que já passou não é ouvido outra vez, nem o reprovado com o mesmo FLAC
        assert rodar(so_o_1, ouvido=ouvido)[0] == 3 and len(ouvido.ouvidas) == len(nomes)
        aceitar(tmp, *aceite(tela))
        codigo, tela = rodar(so_o_1, ouvido=ouvido)
        assert codigo == 0 and len(ouvido.ouvidas) == len(nomes), tela
        h, = previa(tmp)['historias']
        assert h['id'] == 'tc-c-01' and oa.conferir_indice(previa(tmp), 'es') == []
        # pronto: não refaz, até uma das falas mudar
        n = len(ouvido.ouvidas)
        assert '1 já prontos' in rodar(so_o_1, ouvido=ouvido)[1]
        gravar(t.trechos[0], 0.7)
        assert rodar(so_o_1, ouvido=ouvido)[0] == 0 and len(ouvido.ouvidas) == n + 1


# ---------- a voz paga: nunca pagar duas vezes sem saber ----------

SO_O_05 = ('pt-catolico', '--ids', 'hd-c-05')


def teste_o_pedido_e_o_mesmo_de_narrar_sintetizar():
    visto = {}

    class Conexao_:
        def __init__(self, host, **k):
            visto['host'] = host

        def connect(self):
            pass

        def request(self, metodo, caminho, body=None, headers=None):
            visto.update(metodo=metodo, caminho=caminho, corpo=json.loads(body), headers=headers)

        def getresponse(self):
            return Resposta(200, b'mp3')

        def close(self):
            pass

    pedidos = []

    @contextlib.contextmanager
    def urlopen(req, timeout):
        pedidos.append(req)
        yield type('R', (), {'read': lambda s: b'mp3', 'headers': {}})()

    with mock.patch.object(narrar, 'chave_api', lambda: 'chave-falsa'), \
            mock.patch.object(http.client, 'HTTPSConnection', Conexao_), \
            mock.patch.object(urllib.request, 'urlopen', urlopen):
        assert oa.MotorEleven(100).pedir('Olá.', 'hora-dificil') == b'mp3'
        narrar.sintetizar('chave-falsa', {'texto': 'Olá.', 'tradicao': 'catolico'}, 'auto')
    req, = pedidos
    assert f'https://{visto["host"]}{visto["caminho"]}' == req.full_url and visto['metodo'] == req.method
    assert visto['corpo'] == json.loads(req.data)
    assert {k.lower(): v for k, v in visto['headers'].items()} == {k.lower(): v for k, v in req.header_items()}


def teste_a_chave_do_trecho_nao_mudou():
    # os valores de 28/12, antes desta correção: outra chave regravaria o que já existe
    esperado = {('MotorEleven', 'hora-dificil'): '8dc8e7019fc0f4c8', ('MotorEleven', 'madrugada'): '0fcaa0b4666daa93',
                ('MotorMicrosoft', 'hora-dificil'): '2251d00b2ff7b5d4',
                ('MotorMicrosoft', 'madrugada'): '41b5cfab442b1406'}
    for (motor, tipo), chave in esperado.items():
        texto = oa.dividir(['O ar entra… e o ar sai.', 'Amém.'], tipo)[0]['texto']
        assert oa.chave_do_trecho(getattr(oa, motor).identidade(tipo), texto) == chave


def teste_o_que_ja_foi_pago_continua_valendo():
    # os valores de 28/12, antes dos sete tipos: as chaves dos trechos e a assinatura do texto inteiro
    paragrafos = ['O ar entra… e o ar sai.', 'Senhor, fica comigo. ' * 40, 'Tu sabes o meu nome. ' * 40, 'Amém.']
    esperado = {
        ('hora-dificil-05', 'pt-catolico'): ('27003dac5581db33', 'e8a8f067be5685cf', 'bcd1136daeb3b051'),
        ('hora-dificil-05', 'pt-evangelico'): ('2ff3d7f2fe22bed7', '2dd628ca9fd6443c', 'd840e3ce7ef674e0'),
        ('hora-dificil-05', 'es'): ('b62908c0a3a7d4bc',),
        ('madrugada-01', 'pt-catolico'): ('842daf0fc6fd5980', '6d38bc73c7a6d511', '44133aac9e6c4aa3'),
        ('madrugada-01', 'pt-evangelico'): ('9d31b7aa96a67bff', '5c4263b96cb4a3a5', 'e2749c04a2b75c3f'),
        ('madrugada-01', 'es'): ('852c4cc1d58511f4',)}
    for (origem, variante), valores in esperado.items():
        t = oa.Texto.do_json(oracao(origem, int(origem[-2:]), texto=paragrafos), 'c')
        motor, trabalho = oa.MOTORES.get(variante), oa.Trabalho('nao-existe', oa.VARIANTES[variante])
        chaves = [oa.chave_do_trecho(motor.identidade(t.tipo), x['texto']) for x in t.trechos] if motor else []
        assert (*chaves, trabalho.assinatura(t)[:16]) == valores, (origem, variante)


def teste_a_leitura_so_entra_na_chave_a_partir_da_segunda():
    voz = oa.MotorEleven.identidade('hora-dificil')
    chaves = [oa.chave_do_trecho(voz, 'Ave Maria.', n) for n in (1, 2, 3, 4)]
    assert chaves[0] == oa.chave_do_trecho(voz, 'Ave Maria.') and len(set(chaves)) == 4


def teste_resposta_incerta_para_a_rodada_sem_repetir_e_sem_traceback():
    for falha in (('resposta', TimeoutError('timed out')), ('enviar', ConnectionResetError('caiu')),
                  ('corpo', http.client.IncompleteRead(b'abc', 900)), ('corpo', ConnectionResetError('caiu')),
                  ('resposta', http.client.RemoteDisconnected('fechou')), ('resposta', http.client.HTTPException('x')),
                  (500, b'erro'), (503, b'erro'), (200, b'')):
        conta = Conta(falhas=[falha])
        with pasta() as tmp, bancada(conta):
            app_de_mentira(tmp)
            codigo, tela = rodar(comando(tmp), ouvido=Ouvido())
            assert codigo == 1 and conta.posts == 1, (falha, tela)
            assert 'pode ter sido cobrado' in tela and 'Traceback' not in tela, tela
            assert [r['estado'] for r in estado(tmp)['trechos'].values()] == ['pedido'], falha


def teste_so_429_e_conexao_que_nao_abriu_sao_repetidos():
    conta = Conta(falhas=[(429, b'devagar'), ('abrir', ConnectionRefusedError('x')), ('abrir', TimeoutError('x'))])
    with pasta() as tmp, bancada(conta):
        app_de_mentira(tmp)
        codigo, tela = rodar(comando(tmp, *SO_O_05), ouvido=Ouvido())
        assert codigo == 0 and conta.conexoes == 4 and conta.posts == 2 and len(conta.pedidos) == 1, tela
    # não abriu nunca: erro comum, nada cobrado, o trecho volta a «novo»
    conta = Conta(falhas=[('abrir', OSError('sem rede'))] * 99)
    with pasta() as tmp, bancada(conta):
        app_de_mentira(tmp)
        codigo, tela = rodar(comando(tmp, *SO_O_05), ouvido=Ouvido())
        assert codigo == 1 and conta.posts == 0 and 'cobrado' not in tela.replace('não foi cobrado', ''), tela
        assert [r['estado'] for r in estado(tmp)['trechos'].values()] == ['novo']


def teste_pedido_vai_ao_estado_antes_do_post_e_nao_se_repete_sozinho():
    conta = Conta()
    with pasta() as tmp, bancada(conta):
        app_de_mentira(tmp)

        def morre():
            assert [r['estado'] for r in estado(tmp)['trechos'].values()] == ['pedido']
            raise KeyboardInterrupt

        conta.antes_do_post = morre
        try:
            rodar(comando(tmp, *SO_O_05), ouvido=Ouvido())
        except KeyboardInterrupt:
            pass
        conta.antes_do_post = lambda: None
        codigo, tela = rodar(comando(tmp, *SO_O_05), ouvido=Ouvido())
        assert codigo == 3 and conta.posts == 0 and '--repetir-incertos' in tela, tela
        # nem --refazer-reprovados o repete
        assert rodar(comando(tmp, *SO_O_05, '--refazer-reprovados'), ouvido=Ouvido())[0] == 3 and conta.posts == 0
        codigo, tela = rodar(comando(tmp, *SO_O_05, '--repetir-incertos'), ouvido=Ouvido())
        assert codigo == 0 and conta.posts == 1, tela


def teste_mp3_bruto_vai_ao_disco_antes_de_decodificar_e_e_reaproveitado():
    conta = Conta()
    with pasta() as tmp, bancada(conta):
        app_de_mentira(tmp)

        def quebra(audio):
            bruto, = (tmp / 'trabalho' / 'trechos').glob('*.mp3')
            assert bruto.read_bytes() == audio
            raise RuntimeError('ffmpeg falhou')

        with mock.patch.object(vm, 'pcm_de_audio', quebra):
            codigo, tela = rodar(comando(tmp, *SO_O_05), ouvido=Ouvido())
        assert codigo == 1 and conta.posts == 1 and '.mp3' in tela, tela
        codigo, tela = rodar(comando(tmp, *SO_O_05), ouvido=Ouvido())
        assert codigo == 0 and conta.posts == 1, tela
        # o WAV sumiu e o texto não está pronto: sai do MP3, sem pagar
        for a in [*(tmp / 'trabalho' / 'trechos').glob('*.wav'), *(tmp / 'trabalho' / 'prontos').glob('*.m4a')]:
            a.unlink()
        assert rodar(comando(tmp, *SO_O_05), ouvido=Ouvido())[0] == 0 and conta.posts == 1


def teste_mp3_que_nunca_decodifica_so_e_pago_de_novo_com_a_opcao():
    conta = Conta(falhas=[(200, b'isto nao e audio')])
    with pasta() as tmp, bancada(conta):
        app_de_mentira(tmp)
        for _ in range(2):
            codigo, tela = rodar(comando(tmp, *SO_O_05), ouvido=Ouvido())
            assert codigo == 1 and conta.posts == 1 and '--repetir-incertos' in tela, tela
        conta.falhas = [(200, b'de novo nao e audio')]
        assert rodar(comando(tmp, *SO_O_05, '--repetir-incertos'), ouvido=Ouvido())[0] == 1 and conta.posts == 2
        assert rodar(comando(tmp, *SO_O_05, '--repetir-incertos'), ouvido=Ouvido())[0] == 0 and conta.posts == 3
        assert len(list((tmp / 'trabalho' / 'trechos').glob('*.mp3'))) == 3


def teste_erro_de_rede_no_saldo_para_sem_traceback_e_sem_pedir():
    conta = Conta()
    with pasta() as tmp, bancada(conta):
        app_de_mentira(tmp)
        for erro in (TimeoutError('x'), http.client.IncompleteRead(b''), ValueError('json')):
            with mock.patch.object(narrar, 'saldo', mock.Mock(side_effect=erro)):
                codigo, tela = rodar(comando(tmp), ouvido=Ouvido())
            assert codigo == 1 and conta.posts == 0 and 'saldo' in tela, tela


# ---------- o aceite à mão ----------

def aceitar(tmp, chave, sha, motivo='ouvi: a palavra está lá'):
    with open(tmp / 'aceites.txt', 'a', encoding='utf-8') as f:
        f.write(f'# comentário\n\n{chave} | {sha} | {motivo}\n')


def teste_mesma_palavra_na_segunda_paga_para_o_texto_e_o_aceite_resolve_sem_gastar():
    conta, ouvido = Conta(), Ouvido(ruins=['dificil-05'])
    with pasta() as tmp, bancada(conta):
        app_de_mentira(tmp)
        codigo, tela = rodar(comando(tmp, *SO_O_05), ouvido=ouvido)
        assert codigo == 3 and conta.posts == 2 and 'mesma palavra' in tela, tela
        chave, sha = aceite(tela)
        wav = tmp / 'trabalho' / 'trechos' / estado(tmp)['trechos'][chave]['arquivo']
        assert ph.sha256_de(wav) == sha and str(wav) in tela
        # outro sha não vale
        aceitar(tmp, chave, '0' * 64)
        assert rodar(comando(tmp, *SO_O_05), ouvido=ouvido)[0] == 3
        aceitar(tmp, chave, sha)
        n = len(ouvido.ouvidas)
        codigo, tela = rodar(comando(tmp, *SO_O_05), ouvido=ouvido)
        assert codigo == 0 and conta.posts == 2 and len(ouvido.ouvidas) == n and 'aceito à mão' in tela, tela


def teste_o_aceite_vale_para_uma_tentativa_anterior():
    conta = Conta(audio=lambda texto: vm.wav_de(fala_de(texto) + vm.silencio(0.1) + tom(0.1 * (1 + conta.posts))))
    with pasta() as tmp, bancada(conta):
        app_de_mentira(tmp)
        _, tela = rodar(comando(tmp, *SO_O_05), ouvido=Ouvido(ruins=['dificil-05']))
        chave, sha = aceite(tela)
        primeira, = (tmp / 'trabalho' / 'trechos').glob('*-t1.wav')
        assert ph.sha256_de(primeira) != sha
        aceitar(tmp, chave, ph.sha256_de(primeira))
        assert rodar(comando(tmp, *SO_O_05), ouvido=Ouvido(ruins=['dificil-05']))[0] == 0 and conta.posts == 2
        r, = estado(tmp)['trechos'].values()
        assert r['arquivo'] == primeira.name


def teste_o_aceite_nunca_dispensa_a_duracao_nem_faz_pagar_de_novo():
    conta = Conta(audio=lambda texto: vm.wav_de(tom(0.5)))
    with pasta() as tmp, bancada(conta):
        app_de_mentira(tmp)
        rodar(comando(tmp, *SO_O_05), ouvido=Ouvido())
        assert conta.posts == 3
        chave, = estado(tmp)['trechos']
        wav = next((tmp / 'trabalho' / 'trechos').glob('*-t1.wav'))
        aceitar(tmp, chave, ph.sha256_de(wav))
        codigo, tela = rodar(comando(tmp, *SO_O_05), ouvido=Ouvido())
        assert codigo == 3 and conta.posts == 3 and 'duração' in tela and previa(tmp)['historias'] == [], tela


def teste_arquivo_de_aceites_fora_do_formato_recusa_antes_de_gastar():
    conta = Conta()
    for linha in ('abc', f'{"a" * 16} | {"b" * 64} |', f'{"a" * 16} | {"b" * 63} | x',
                  f'{"a" * 16} | {"b" * 64} | <motivo>'):
        with pasta() as tmp, bancada(conta):
            app_de_mentira(tmp)
            (tmp / 'aceites.txt').write_text(linha + '\n', encoding='utf-8')
            codigo, tela = rodar(comando(tmp, *SO_O_05), ouvido=Ouvido())
            assert codigo == 1 and conta.posts == 0 and 'aceites.txt:1' in tela, tela


def teste_voz_gratis_continua_com_as_tres_tentativas():
    pedidos = []

    def edge(texto, voz, velocidade):
        pedidos.append(texto)
        return fala_de(texto)

    with pasta() as tmp, bancada(edge=edge):
        app_de_mentira(tmp, 'pt-evangelico')
        codigo, tela = rodar(comando(tmp, 'pt-evangelico', '--ids', 'hd-e-05'), ouvido=Ouvido(ruins=['dificil-05']))
        assert codigo == 3 and pedidos.count('Senhor, fica comigo. Amém.') == 3
        aceitar(tmp, *aceite(tela))
        assert rodar(comando(tmp, 'pt-evangelico', '--ids', 'hd-e-05'), ouvido=Ouvido(ruins=['dificil-05']))[0] == 0


# ---------- o teto, o limite e o refazer ----------

def teste_gastar_exige_teto():
    with pasta() as tmp, bancada():
        app_de_mentira(tmp)
        sem = comando(tmp, gastar=False)
        assert '--teto' in recusa(rodar, [*sem, '--gastar'])
        assert '--teto' in recusa(rodar, [*sem, '--gastar', '--teto', '0'])


def teste_a_rodada_nunca_passa_do_teto_contando_refacoes():
    with pasta() as tmp:
        app_de_mentira(tmp)
        custo = next(t for t in oa.ler_textos(tmp / 'app', 'pt-catolico') if t.id == 'hd-c-05').custo
        for teto, posts in ((custo - 1, 0), (2 * custo, 2), (3 * custo - 1, 2)):
            conta = Conta()
            with pasta() as outra, bancada(conta):
                app_de_mentira(outra)
                codigo, tela = rodar(comando(outra, *SO_O_05, '--teto', teto),
                                     ouvido=Ouvido(ruins=['dificil-05'], mudando=True))
                assert codigo == 3 and conta.posts == posts and 'teto' in tela, tela
                assert 10 ** 6 - conta.restam <= teto
        # o motor recusa sozinho, mesmo se ninguém perguntou antes
        conta = Conta()
        with bancada(conta):
            motor = oa.MotorEleven(5)
            motor.pedir('Oi.', 'hora-dificil')
            try:
                motor.pedir('Oi.', 'hora-dificil')
            except oa.SemSaldo:
                pass
            else:
                raise AssertionError('passou do teto')
            assert conta.posts == 1


def teste_refazer_reprovados_nao_grava_por_cima():
    conta = Conta()
    with pasta() as tmp, bancada(conta):
        app_de_mentira(tmp)
        rodar(comando(tmp, *SO_O_05), ouvido=Ouvido(ruins=['dificil-05'], mudando=True))
        trechos = tmp / 'trabalho' / 'trechos'
        antes = {a.name: (a.read_bytes(), a.stat().st_mtime_ns) for a in trechos.iterdir()}
        assert len(antes) == 6                    # 3 MP3 e 3 WAV
        conta.audio = lambda texto: vm.wav_de(fala_de(texto) + tom(0.2))
        assert rodar(comando(tmp, *SO_O_05, '--refazer-reprovados'), ouvido=Ouvido())[0] == 0
        assert all((trechos / n).read_bytes() == b and (trechos / n).stat().st_mtime_ns == m
                   for n, (b, m) in antes.items())
        assert len(list(trechos.iterdir())) == 8 and list(trechos.glob('*-t4.wav'))


def teste_limite_nao_conta_o_reprovado_que_nao_sera_tentado():
    conta = Conta()
    with pasta() as tmp, bancada(conta):
        app_de_mentira(tmp)
        rodar(comando(tmp, *SO_O_05), ouvido=Ouvido(ruins=['dificil-05']))
        conta.pedidos.clear()
        codigo, tela = rodar(comando(tmp, 'pt-catolico', '--limite', '1'), ouvido=Ouvido())
        assert codigo == 3 and [h['id'] for h in previa(tmp)['historias']] == ['hd-c-17'], tela
        assert len(conta.pedidos) == 1 and 'hd-c-05' in tela[tela.index('faltam'):]
        # com --refazer-reprovados ele volta a contar
        rodar(comando(tmp, 'pt-catolico', '--limite', '1', '--refazer-reprovados'), ouvido=Ouvido())
        assert [h['id'] for h in previa(tmp)['historias']] == ['hd-c-05', 'hd-c-17']


def teste_estado_e_gravado_com_fsync_e_no_mesmo_formato():
    ordem_, fsync, replace = [], oa.os.fsync, Path.replace
    with pasta() as tmp:
        trabalho = oa.Trabalho(tmp, oa.VARIANTES['pt-catolico'])
        with mock.patch.object(oa.os, 'fsync', lambda fd: (ordem_.append('fsync'), fsync(fd))), \
                mock.patch.object(Path, 'replace', lambda s, d: (ordem_.append('replace'), replace(s, d))[1]):
            trabalho.salvar()
        assert ordem_ == ['fsync', 'replace']
        pt.escrever_json(tmp / 'outro.json', trabalho.estado)
        assert trabalho.arquivo.read_bytes() == (tmp / 'outro.json').read_bytes()


# ---------- o que está no ar ----------

def teste_avisa_quando_o_texto_mudou_depois_de_publicado():
    r2, frase = R2Falso(), 'no ar com o texto antigo: hd-c-05'
    novo = [HORAS[0], oracao('hora-dificil-05', 5, True, ['Outro texto dificil-05. Amém.']), HORAS[2]]
    with pasta() as tmp, bancada(Conta()):
        app_de_mentira(tmp)
        rodar(comando(tmp, 'pt-catolico', '--ids', 'hd-c-05,hd-c-17'), ouvido=Ouvido())
        _, tela = rodar(comando(tmp, 'pt-catolico', '--publicar', gastar=False), **portas(r2))
        assert 'texto antigo' not in tela, tela
        app_de_mentira(tmp, horas=novo)
        codigo, tela = rodar(comando(tmp, 'pt-catolico', '--so-contar', '--sem-saldo', gastar=False))
        assert codigo == 0 and frase in tela and 'hd-c-17' not in tela[tela.index(frase):], tela
        # reprovado ou já regravado, o que está no ar continua sendo o antigo
        assert frase in rodar(comando(tmp, *SO_O_05), ouvido=Ouvido(ruins=['dificil-05']))[1]
        assert frase in rodar(comando(tmp, *SO_O_05, '--refazer-reprovados'), ouvido=Ouvido())[1]
        _, tela = rodar(comando(tmp, *SO_O_05, '--publicar', gastar=False), **portas(r2))
        assert 'texto antigo' not in tela, tela


def teste_publicar_recusa_se_o_local_perderia_o_que_esta_no_ar():
    def entrada(id_):
        return {'id': id_, 'n': 5, 'titulo': 'x', 'duracaoS': 9, 'tradicoes': ['evangelico'],
                'arquivo': f'agora/{id_}-1a2b3c4d.m4a', 'bytes': 9, 'sha256': '1a2b3c4d' + '0' * 56}

    no_ar = json.dumps({'versao': 1, 'audios': ph.AUDIOS_PADRAO, 'historias': [entrada('hd-e-05')]}).encode()
    with pasta() as tmp:
        app_de_mentira(tmp)
        with bancada(Conta()):
            rodar(comando(tmp, *SO_O_05), ouvido=Ouvido())
        publicar = comando(tmp, *SO_O_05, '--publicar', gastar=False)
        with bancada():
            r2 = R2Falso()
            codigo, tela = rodar(publicar, **portas(r2, no_ar=no_ar))
            assert codigo == 1 and 'hd-e-05' in tela and r2.envios == [], tela
            # não deu para ler o que está no ar: também recusa
            for ruim in (b'<html>', b'[]', b'{"historias": 1}'):
                assert rodar(publicar, **portas(r2, no_ar=ruim))[0] == 1 and r2.envios == []

            def cai(url):
                raise TimeoutError('x')
            codigo, tela = rodar(publicar, **dict(portas(r2), baixar=cai))
            assert codigo == 1 and r2.envios == [] and not (tmp / 'midia' / 'agora').exists(), tela
            # com a entrada no índice local, publica
            pt.escrever_json(tmp / 'midia' / 'agora' / 'indice.json', json.loads(no_ar))
            codigo, tela = rodar(publicar, **portas(r2, no_ar=no_ar))
            assert codigo == 0 and len(r2.envios) == 1, tela


def teste_indice_publico_404_e_nada_no_ar_e_outro_erro_sobe():
    def erro(codigo):
        def _(url):
            assert url.startswith('https://midia.manhadefe.com.br/es/agora/indice.json'), url
            raise oa.urllib.error.HTTPError(url, codigo, 'x', {}, None)
        return _

    url = oa.url_do_indice(oa.VARIANTES['es'])
    with mock.patch.object(oa.conferir_servidor, 'baixar', erro(404)):
        assert oa.baixar_indice_publico(url) is None
    with mock.patch.object(oa.conferir_servidor, 'baixar', erro(503)):
        try:
            oa.baixar_indice_publico(url)
        except oa.urllib.error.HTTPError:
            pass
        else:
            raise AssertionError('503 não é «nada no ar»')


# ---------- o espanhol ----------

def teste_es_so_normaliza_confere_e_indexa_os_flac_do_kaggle():
    horas = [oracao('hora-dificil-05', 5, True), oracao('hora-dificil-m1', 31)]
    with pasta() as tmp, bancada(ffmpeg=True):
        app_de_mentira(tmp, 'es', horas, MADRUGADAS[:1])
        kaggle = tmp / 'historias'
        kaggle.mkdir()

        def gravar(t, sobra=b''):
            vm._ffmpeg(['-y', '-f', 's16le', '-ac', '1', '-ar', str(vm.TAXA), '-i', '-',
                        str(kaggle / f'{t.id}.flac')], fala_de(oa.texto_falado(t.paragrafos, t.tipo)) + sobra)

        textos = {t.id: t for t in oa.ler_textos(tmp / 'app', 'es')}
        gravar(textos['hd-c-05'])
        gravar(textos['hd-c-m1'])
        ouvido = Ouvido(ruins=['dificil-05'])
        codigo, tela = rodar(comando(tmp, 'es', '--es-audios', kaggle), ouvido=ouvido)
        assert codigo == 3, tela
        h, = previa(tmp)['historias']
        assert (h['id'], h['n'], h['arquivo']) == ('hd-c-m1', 31, f'es/agora/hd-c-m1-{h["sha256"][:8]}.m4a')
        assert oa.conferir_indice(previa(tmp), 'es') == []
        assert 'md-c-01.flac' in tela and 'hd-c-05' in tela[tela.index('faltam'):]
        # o mesmo arquivo reprovado não é ouvido de novo; um FLAC novo é
        n = len(ouvido.ouvidas)
        rodar(comando(tmp, 'es', '--es-audios', kaggle), ouvido=ouvido)
        assert len(ouvido.ouvidas) == n
        # aceito à mão: a chave é a do texto, o sha é o do FLAC
        aceitar(tmp, *aceite(tela))
        codigo, tela = rodar(comando(tmp, 'es', '--es-audios', kaggle, '--ids', 'hd-c-05'), ouvido=ouvido)
        assert codigo == 0 and len(ouvido.ouvidas) == n and 'aceito à mão' in tela, tela
        # o texto mudou e o FLAC é o mesmo: o aceite não vale mais
        app_de_mentira(tmp, 'es', [oracao('hora-dificil-05', 5, True, ['Primera frase de la dificil-05, otra.',
                                                                       'Señor, quédate conmigo.']), horas[1]],
                       MADRUGADAS[:1])
        assert rodar(comando(tmp, 'es', '--es-audios', kaggle, '--ids', 'hd-c-05'), ouvido=ouvido)[0] == 3
        app_de_mentira(tmp, 'es', horas, MADRUGADAS[:1])
        gravar(textos['hd-c-05'], vm.silencio(0.5))
        rodar(comando(tmp, 'es', '--es-audios', kaggle), ouvido=Ouvido())
        assert [x['id'] for x in previa(tmp)['historias']] == ['hd-c-05', 'hd-c-m1']


def teste_es_sem_a_pasta_dos_flac_recusa_e_so_contar_nao_precisa_dela():
    with pasta() as tmp, bancada():
        app_de_mentira(tmp, 'es')
        assert '--es-audios' in recusa(rodar, comando(tmp, 'es'))
        assert rodar(comando(tmp, 'es', '--so-contar'))[0] == 0


# ---------- o ouvido ----------

def teste_as_janelas_do_ouvido_cortam_no_silencio():
    # voz em blocos de 10 s com 1 s de silêncio entre eles, 66 s no total
    niveis = [(round(k * 0.05, 3), -90.0 if (k * 0.05) % 11 >= 10 else -20.0) for k in range(1320)]
    janelas = oa.janelas_do_ouvido(niveis, 66.0)
    assert janelas[0][0] == 0 and janelas[-1][1] == 66.0
    assert all(a[1] == b[0] for a, b in zip(janelas, janelas[1:]))
    assert all(f - i <= oa.JANELA_DO_OUVIDO for i, f in janelas)
    assert all(10 <= f % 11 <= 11 for _, f in janelas[:-1]), janelas
    # sem silêncio nenhum, fica inteiro (nunca corta uma palavra)
    assert oa.janelas_do_ouvido([(0.0, -20.0)], 66.0) == [(0.0, 66.0)]


def teste_numero_em_algarismo_no_ouvido_espanhol():
    # 28/12, num áudio de verdade: «Salmo veintitrés» ouvido como «Salmo 23» reprovava
    assert [oa.extenso_es(n) for n in (2, 23, 31, 90, 100, 121)] == \
        ['dos', 'veintitrés', 'treinta y uno', 'noventa', 'cien', 'ciento veintiuno']


def teste_o_ouvido_ouve_por_janelas_na_lingua_certa_e_com_os_dois_modelos():
    chamadas = []

    class Modelo:
        def transcribe(self, wav, language, **_):
            chamadas.append((language, round(ph.sondar_duracao(wav))))
            return [type('S', (), {'text': ' tengo 2 hijos'})()]

    with pasta() as tmp:
        wav = tmp / 'a.wav'
        wav.write_bytes(vm.wav_de(tom(20) + vm.silencio(1) + tom(20)))
        ouvido = oa.OuvidoAgora('es', modelos=False)
        with mock.patch.object(ouvido, 'modelo', lambda nome: Modelo()):
            r = ouvido.avaliar(wav, 'Tengo dos hijos. Tengo dos hijos.')
    assert r['aprovado'], r
    assert [c[0] for c in chamadas] == ['es', 'es'] and sum(c[1] for c in chamadas) in (41, 42, 43), chamadas
    assert issubclass(oa.OuvidoAgora, conferir_stt.Whisper)


# ---------- os textos de verdade ----------

def teste_os_textos_de_verdade_do_app():
    app = Path('C:/Users/robot/dev/manha-de-fe-app-v11')
    if not (app / 'assets/content/agora').is_dir():
        return
    for variante, sabor in oa.VARIANTES.items():
        textos = oa.ordem(oa.ler_textos(app, variante))
        assert [t.n for t in textos[:3]] == [5, 17, 20]
        quantos = {tipo: sum(t.tipo == tipo for t in textos) for tipo in oa.TIPOS}
        assert (quantos['hora-dificil'], quantos['madrugada'], quantos['luto']) == (30, 16, 33), quantos
        assert quantos['novena'] == (42 if sabor.letra == 'e' else 54), quantos
        assert (quantos['culto'], quantos['terco']) == ((7, 0) if sabor.letra == 'e' else (0, 4)), quantos
        for t in textos:
            if t.tipo == 'terco':
                ave = [p for p in t.passos if p.get('falas') and p['falas'][0]['texto'].startswith(
                    'Ave Maria' if sabor.lingua == 'pt' else 'Dios te salve, María')]
                assert len(ave) == 53, t.id
        for t in textos:
            assert oa._ID.fullmatch(t.id) and t.letra == sabor.letra and oa._numero(t.id) == t.n
            falado = ' '.join(x['texto'] for x in t.trechos)
            assert '…' not in falado and '...' not in falado and '\n' not in falado and '#' not in falado
            assert all(len(x['texto']) <= oa.TETO_DO_TRECHO for x in t.trechos)


def teste_o_antonio_fala_alguem_com_virgula_e_o_texto_nao_muda():
    pedidos, original = [], oa.vm.narrar
    oa.vm.narrar = lambda texto, *a, **k: (pedidos.append(texto), (b'', None))[1]
    try:
        for texto in ('Oi. Você perdeu alguém. Fica.', 'E que ele fale com alguém.', 'Ligue para alguém.'):
            oa.MotorMicrosoft().gerar(texto, oa.LUTO)
    finally:
        oa.vm.narrar = original
    assert pedidos == ['Oi. Você perdeu, alguém. Fica.', 'E que ele fale, com alguém.', 'Ligue para alguém.'], pedidos


def main():
    """Roda tudo sem pytest."""
    testes = [(nome, obj) for nome, obj in sorted(globals().items())
              if nome.startswith('teste_') and callable(obj)]
    falhas = 0
    for nome, teste in testes:
        try:
            teste()
            print(f'ok    {nome}')
        except (Exception, SystemExit):  # noqa: BLE001
            falhas += 1
            print(f'FALHA {nome}')
            traceback.print_exc()
    print(f'{chr(10)}{len(testes) - falhas} ok, {falhas} falha(s)')
    return 1 if falhas else 0


if __name__ == '__main__':
    sys.exit(main())
