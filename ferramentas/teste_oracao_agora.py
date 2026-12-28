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
import io
import json
import math
import re
import sys
import tempfile
import traceback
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


def app_de_mentira(raiz, variante='pt-catolico', horas=None, madrugadas=None):
    pasta = Path(raiz) / 'app' / oa.VARIANTES[variante].textos
    pasta.mkdir(parents=True, exist_ok=True)
    horas = HORAS if horas is None else horas
    madrugadas = MADRUGADAS if madrugadas is None else madrugadas
    (pasta / 'hora-dificil.json').write_text(json.dumps({'versao': 1, 'grupos': [
        {'titulo': 'Grupo A', 'oracoes': horas[:1]}, {'titulo': 'Grupo B', 'oracoes': horas[1:]}]}),
        encoding='utf-8')
    (pasta / 'madrugada.json').write_text(json.dumps({'versao': 1, 'oracoes': madrugadas}), encoding='utf-8')
    return Path(raiz) / 'app'


class Conta:
    """A ElevenLabs de mentira: a conta desce a cada pedido."""

    def __init__(self, restam=10 ** 6):
        self.restam, self.pedidos, self.consultas = restam, [], 0

    def saldo(self, chave):
        self.consultas += 1
        return {'plano': 'x', 'usados': 0, 'limite': self.restam, 'restam': self.restam}

    def sintetizar(self, chave, item, normalizacao):
        assert len(item['texto']) <= self.restam, 'pediu mais do que o saldo'
        self.restam -= len(item['texto'])
        voz = narrar.VOZES[item['tradicao']]
        self.pedidos.append((item['texto'], voz['voice_id'], voz['voice_settings']['speed']))
        return vm.wav_de(fala_de(item['texto'])), 'pedido-x'


class Ouvido:
    """Aprova tudo, menos os textos que têm um dos `ruins`, e estes só as
    primeiras `vezes`."""

    def __init__(self, ruins=(), vezes=99):
        self.ruins, self.vezes, self.ouvidas = ruins, vezes, []

    def avaliar(self, arquivo, esperado):
        assert Path(arquivo).stat().st_size > 1000
        self.ouvidas.append(esperado)
        ruim = any(r in esperado for r in self.ruins) and self.ouvidas.count(esperado) <= self.vezes
        return {'aprovado': not ruim, 'semelhanca': 0.5 if ruim else 1.0,
                'diferencas': [{'op': 'delete', 'esperado': 'fica comigo', 'ouvido': ''}] if ruim else []}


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
                (narrar, 'sintetizar', conta.sintetizar if conta else proibido('narrar.sintetizar')),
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
            '--trabalho', Path(tmp) / 'trabalho', *(['--gastar'] if gastar and variante == 'pt-catolico' else []),
            *mais]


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


def teste_ordem_gratis_primeiro_depois_a_hora_dificil_e_a_madrugada():
    ids = [('hora-dificil-m1', 31), ('madrugada-02', 2), ('hora-dificil-20', 20), ('hora-dificil-01', 1),
           ('madrugada-01', 1), ('hora-dificil-17', 17), ('hora-dificil-06', 6), ('hora-dificil-05', 5)]
    textos = [oa.Texto.do_json(oracao(i, n, n in (5, 17, 20) or i == 'madrugada-01'), 'c') for i, n in ids]
    assert [t.id for t in oa.ordem(textos)] == ['hd-c-05', 'hd-c-17', 'hd-c-20', 'hd-c-01', 'hd-c-06',
                                                'hd-c-m1', 'md-c-01', 'md-c-02']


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
        motor = oa.MotorEleven()
        motor.gerar('Oi.', 'hora-dificil')
        motor.gerar('Oi.', 'madrugada')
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
    conta, ouvido = Conta(), Ouvido(ruins=['dificil-05'], vezes=2)
    with pasta() as tmp, bancada(conta):
        app_de_mentira(tmp)
        codigo, tela = rodar(comando(tmp, 'pt-catolico', '--ids', 'hd-c-05'), ouvido=ouvido)
        assert codigo == 0 and len(conta.pedidos) == 3, tela
        assert '<break' not in ouvido.ouvidas[0]


def teste_o_que_sobra_reprovado_fica_fora_do_indice_e_nao_gasta_de_novo():
    conta = Conta()
    with pasta() as tmp, bancada(conta):
        app_de_mentira(tmp)
        ouvido = Ouvido(ruins=['dificil-05'])
        codigo, tela = rodar(comando(tmp, 'pt-catolico', '--limite', '2'), ouvido=ouvido)
        assert codigo == 3 and len(conta.pedidos) == 3 + 1, tela
        assert [h['id'] for h in previa(tmp)['historias']] == ['hd-c-17']
        assert 'reprovado' in tela and 'fica comigo' in tela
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
                                 ouvido=Ouvido(ruins=['dificil-05']))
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
    conta = Conta()
    with pasta() as tmp, bancada(conta):
        app_de_mentira(tmp)
        with mock.patch.object(narrar, 'sintetizar', lambda c, i, n: (vm.wav_de(tom(0.5)), 'x')):
            codigo, tela = rodar(comando(tmp, 'pt-catolico', '--ids', 'hd-c-05'), ouvido=Ouvido())
        assert codigo == 3 and previa(tmp)['historias'] == [] and 'duração' in tela


def teste_erro_da_voz_sai_com_1_e_a_chave_recusada_tambem():
    conta = Conta()

    def quebra(*a):
        raise RuntimeError('HTTP 401: x')

    with pasta() as tmp, bancada(conta):
        app_de_mentira(tmp)
        with mock.patch.object(narrar, 'sintetizar', quebra):
            codigo, tela = rodar(comando(tmp), ouvido=Ouvido())
        assert codigo == 1 and 'HTTP 401' in tela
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


def portas(r2, tamanho=None):
    def consultar(url):
        assert url.startswith(ph.AUDIOS_PADRAO), url
        return tamanho or r2.objetos[url[len(ph.AUDIOS_PADRAO):]]['ContentLength']
    return dict(ler_chaves=lambda caminho: pt.ChavesR2('e', 'i', 's', 'u'), criar_cliente=lambda chaves: r2,
                consultar=consultar)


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
            oa.publicar(argparse_sem_publicar(), None, None, [], None, None, None)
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
        assert len(textos) == 46 and [t.n for t in textos[:3]] == [5, 17, 20]
        for t in textos:
            assert re.fullmatch(r'(hd|md)-(c|e)-(\d{2}|m\d)', t.id) and t.letra == sabor.letra
            falado = oa.texto_falado(t.paragrafos, t.tipo)
            assert '…' not in falado and '...' not in falado and '\n' not in falado
            assert all(len(x['texto']) <= oa.TETO_DO_TRECHO for x in t.trechos)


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
