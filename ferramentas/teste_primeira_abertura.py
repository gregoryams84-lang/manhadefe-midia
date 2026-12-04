#!/usr/bin/env python3
"""Testes de primeira_abertura.py. Nenhum teste chama a ElevenLabs, lê a
chave ou roda o Whisper: a voz é um dublê que devolve um tom em mp3 (feito
pelo ffmpeg, com a duração que o texto pede), o ouvido é um dublê que
aprova ou reprova pelo id, a chave e o saldo são dublês, e a saída do
`dart run tool/primeira_abertura/textos.dart` é escrita aqui. O app e a
pasta de trabalho são temporários (cada teste tem os seus); a música do
app é um tom de 6 s, para o laço com cruzamento ser posto à prova numa
mensagem de ~15 s. O ffmpeg e o ffprobe são os de verdade.

  python ferramentas/teste_primeira_abertura.py          # sem pytest
  python -m pytest ferramentas/teste_primeira_abertura.py
"""
import contextlib
import io
import json
import re
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import primeira_abertura as pa  # noqa: E402

CHAVE = 'sk_SEGREDO_DE_TESTE_123'
VITRINE = ('mensagem', 'novela', 'historias', 'santo', 'hino', 'terco', 'oracoes', 'enviar')
TRECHOS = tuple(f'mensagem-{n}' for n in range(1, 10))
MUSICA_DE_TESTE = 6.0


def textos_de_teste():
    t = {i: f'Trecho número {i[-1]} da mensagem, dito devagar.' for i in TRECHOS}
    t.update({q: f'A frase do quadro {q}, na voz do Bispo.' for q in VITRINE})
    return t


def saida_do_dart(textos, antes='Resolving dependencies...\nGot dependencies!\n'):
    """O que o textos.dart imprime: o JSON (com indentação, para provar que
    a leitura não depende de uma linha só), às vezes depois das linhas do
    pub."""
    return (antes + json.dumps(textos, ensure_ascii=False, indent=2) + '\n').encode('utf-8')


def segundos_do_texto(texto):
    return round(0.5 + len(texto) / 100, 2)


_MP3 = {}


def mp3_de_tom(segundos, frequencia=440):
    """Um tom em mp3 128 kbps, como os da ElevenLabs (cache por duração)."""
    chave = (segundos, frequencia)
    if chave not in _MP3:
        r = subprocess.run(
            ['ffmpeg', '-v', 'error', '-f', 'lavfi', '-i',
             f'sine=frequency={frequencia}:sample_rate=44100:duration={segundos}',
             '-af', 'volume=4', '-c:a', 'libmp3lame', '-b:a', '128k', '-f', 'mp3', 'pipe:1'],
            capture_output=True, check=True)
        _MP3[chave] = r.stdout
    return _MP3[chave]


class VozFalsa:
    """O dublê do narrar.sintetizar: mesma assinatura, guarda os pedidos."""

    def __init__(self, falhar_no=None):
        self.pedidos = []
        self.falhar_no = falhar_no

    def __call__(self, chave, item, normalizacao):
        assert chave == CHAVE
        assert item['tradicao'] == 'catolico', item
        self.pedidos.append(item['texto'])
        if self.falhar_no and len(self.pedidos) == self.falhar_no:
            raise RuntimeError('HTTP 500: a voz caiu')
        return mp3_de_tom(segundos_do_texto(item['texto'])), f'pedido-{len(self.pedidos)}'


class OuvidoFalso:
    """O dublê do Whisper de conferir_stt: `avaliar(arquivo, esperado)`."""
    nome = 'falso'

    def __init__(self, reprovar=()):
        self.reprovar = set(reprovar)
        self.ouvidos = []

    def avaliar(self, arquivo, esperado):
        id_ = Path(arquivo).stem
        self.ouvidos.append(id_)
        ruim = id_ in self.reprovar
        return {'semelhanca': 0.5 if ruim else 1.0,
                'diferencas': [{'op': 'delete', 'esperado': 'devagar', 'ouvido': ''}] if ruim else [],
                'toleradas': [], 'aprovado': not ruim, 'ouvido': 'o que o ouvido ouviu'}


def saldo_falso(chave, restam=99000):
    assert chave == CHAVE
    return {'plano': 'creator', 'usados': 100000 - restam, 'limite': 100000, 'restam': restam}


def _ffmpeg(*args):
    subprocess.run(['ffmpeg', '-y', '-v', 'error', *args], check=True)


def app_de_teste(tmp):
    app = Path(tmp) / 'app'
    musica = app / pa.MUSICA
    musica.parent.mkdir(parents=True)
    (app / 'pubspec.yaml').write_text('name: teste\n', encoding='utf-8')
    # A música do app é AAC estéreo; aqui, um tom grave de 6 s.
    _ffmpeg('-f', 'lavfi', '-i', f'sine=frequency=220:sample_rate=44100:duration={MUSICA_DE_TESTE}',
            '-af', 'volume=4', '-ac', '2', '-c:a', 'aac', '-b:a', '96k', str(musica))
    return app


class Rodada:
    """Um main() com os dublês; guarda o código, a saída e os dublês."""

    def __init__(self, tmp, *extra, textos=None, voz=None, ouvido=None, saldo=saldo_falso,
                 app=None):
        self.tmp = Path(tmp)
        self.app = app or (self.tmp / 'app' if (self.tmp / 'app').exists() else app_de_teste(tmp))
        self.trabalho = self.tmp / 'trabalho'
        self.textos = textos_de_teste() if textos is None else textos
        self.voz = voz or VozFalsa()
        self.ouvido = ouvido or OuvidoFalso()
        self.chaves_lidas = 0

        def ler_chave():
            self.chaves_lidas += 1
            return CHAVE

        argv = ['--app', str(self.app), '--trabalho', str(self.trabalho), *extra]
        saida = io.StringIO()
        with contextlib.redirect_stdout(saida):
            try:
                self.codigo = pa.main(argv, sintetizador=self.voz, ouvido=self.ouvido,
                                      rodar=lambda app: saida_do_dart(self.textos),
                                      ler_chave=ler_chave, consultar_saldo=saldo)
            except SystemExit as e:
                self.codigo = e.code if isinstance(e.code, int) else 1
                if not isinstance(e.code, int):
                    print(e.code)
        self.texto = saida.getvalue()
        assert CHAVE not in self.texto, 'a chave apareceu na saída'

    @property
    def pasta_no_app(self):
        return self.app / pa.SAIDA

    def gasto(self):
        return pa.ler_gasto(self.trabalho)


def deve_parar(funcao, *trechos):
    try:
        funcao()
    except SystemExit as e:
        mensagem = str(e.code)
        assert e.code != 0, e.code
        for t in trechos:
            assert t in mensagem, (t, mensagem)
        return mensagem
    raise AssertionError(f'deveria ter parado ({trechos})')


def sondar(arquivo):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries',
                        'stream=codec_name,channels,sample_rate,bit_rate:format=duration',
                        '-of', 'json', str(arquivo)], capture_output=True, text=True, check=True)
    d = json.loads(r.stdout)
    s = d['streams'][0]
    return {'codec': s['codec_name'], 'canais': s['channels'], 'taxa': int(s['sample_rate']),
            'bits': int(s.get('bit_rate') or 0), 'duracao': float(d['format']['duration'])}


def pico_db(arquivo, de, ate):
    """O max_volume (dB) do trecho [de, ate) — -inf vira -200."""
    r = subprocess.run(['ffmpeg', '-v', 'info', '-ss', f'{de}', '-t', f'{ate - de}', '-i', str(arquivo),
                        '-af', 'volumedetect', '-f', 'null', '-'], capture_output=True, text=True)
    m = re.search(r'max_volume: (-?[\d.]+|-inf) dB', r.stderr)
    assert m, r.stderr[-400:]
    return -200.0 if m.group(1) == '-inf' else float(m.group(1))


# ---------------------------------------------------------------------------
# 1. Os textos
# ---------------------------------------------------------------------------

def teste_le_os_17_textos_com_os_trechos_primeiro_e_as_linhas_do_pub_antes():
    textos = textos_de_teste()
    fora_de_ordem = {q: textos[q] for q in VITRINE}
    fora_de_ordem.update({i: textos[i] for i in reversed(TRECHOS)})
    lidos = pa.ler_textos(Path('app'), lambda app: saida_do_dart(fora_de_ordem))
    assert list(lidos) == list(TRECHOS) + list(VITRINE), list(lidos)
    assert lidos == textos


def teste_saida_do_dart_errada_para_e_diz_o_que_houve():
    textos = textos_de_teste()

    def ler(bruto):
        return lambda: pa.ler_textos(Path('app'), lambda app: bruto)

    sem_um = dict(textos)
    del sem_um['enviar']
    deve_parar(ler(saida_do_dart(sem_um)), '17', '16')
    sem_trecho = dict(textos)
    del sem_trecho['mensagem-4']
    sem_trecho['outro'] = 'Uma frase a mais.'
    deve_parar(ler(saida_do_dart(sem_trecho)), 'mensagem-4')
    vazio = dict(textos, santo='  ')
    deve_parar(ler(saida_do_dart(vazio)), 'santo')
    deve_parar(ler(json.dumps(textos, ensure_ascii=False).encode('cp1252')), 'UTF-8')
    deve_parar(ler(b'Error: Could not find tool/primeira_abertura/textos.dart\n'), 'JSON')
    deve_parar(ler(saida_do_dart(dict(textos, **{'Quadro Novo': 'x.'}))), 'Quadro Novo')


def teste_total_acima_de_1500_recusa_antes_de_ler_a_chave_ou_gravar():
    with tempfile.TemporaryDirectory() as tmp:
        textos = textos_de_teste()
        resto = sum(len(v) for k, v in textos.items() if k != 'enviar')
        textos['enviar'] = 'x' * (1501 - resto)
        r = Rodada(tmp, textos=textos)
        assert r.codigo != 0
        assert '1.501' in r.texto and '1.500' in r.texto, r.texto
        assert r.voz.pedidos == [] and r.chaves_lidas == 0
        assert not r.trabalho.exists() and not r.pasta_no_app.exists()
        # 1.500 em ponto passa.
        textos['enviar'] = 'x' * (1500 - resto)
        r = Rodada(tmp, '--so-contar', textos=textos)
        assert r.codigo == 0, r.texto
        assert '1.500' in r.texto


def teste_so_contar_mostra_o_total_e_o_saldo_e_nao_grava_nada():
    with tempfile.TemporaryDirectory() as tmp:
        r = Rodada(tmp, '--so-contar')
        total = sum(len(t) for t in textos_de_teste().values())
        assert r.codigo == 0, r.texto
        assert pa.milhar(total) in r.texto and '99.000' in r.texto, r.texto
        assert '3.000' in r.texto, 'o teto aparece'
        assert r.voz.pedidos == [] and r.ouvido.ouvidos == []
        assert not r.trabalho.exists() and not r.pasta_no_app.exists()


# ---------------------------------------------------------------------------
# 2. Gravar uma vez, com o .origem e o teto
# ---------------------------------------------------------------------------

def teste_origem_muda_com_o_texto_a_voz_e_os_ajustes():
    base = pa.origem('Tem dias em que o coração pesa sem avisar.')
    assert base == pa.origem('Tem dias em que o coração pesa sem avisar.')
    assert re.fullmatch(r'[0-9a-f]{64}', base)
    assert base != pa.origem('Tem dias em que o coração pesa sem avisar')
    voz = pa.narrar.VOZES[pa.TRADICAO]
    original = json.loads(json.dumps(voz))
    modelo = pa.narrar.MODELO
    try:
        voz['voice_settings']['speed'] = 0.9
        assert pa.origem('Tem dias em que o coração pesa sem avisar.') != base
        voz['voice_settings'] = json.loads(json.dumps(original['voice_settings']))
        voz['voice_id'] = 'outra-voz'
        assert pa.origem('Tem dias em que o coração pesa sem avisar.') != base
        voz['voice_id'] = original['voice_id']
        pa.narrar.MODELO = 'outro-modelo'
        assert pa.origem('Tem dias em que o coração pesa sem avisar.') != base
    finally:
        pa.narrar.MODELO = modelo
        voz.clear()
        voz.update(original)
    assert pa.origem('Tem dias em que o coração pesa sem avisar.') == base


def teste_rodada_completa_grava_os_17_uma_vez_e_a_segunda_nao_pede_nada():
    with tempfile.TemporaryDirectory() as tmp:
        r = Rodada(tmp)
        textos = textos_de_teste()
        assert r.codigo == 0, r.texto
        assert sorted(r.voz.pedidos) == sorted(textos.values()), 'cada texto UMA vez'
        bruto = r.trabalho / 'bruto'
        assert sorted(p.stem for p in bruto.glob('*.mp3')) == sorted(textos)
        for id_, texto in textos.items():
            assert (bruto / f'{id_}.origem').read_text(encoding='utf-8').strip() == pa.origem(texto)
        assert (r.trabalho / '.gitignore').read_text(encoding='utf-8') == '*\n'
        assert r.gasto() == sum(len(t) for t in textos.values())
        assert sorted(r.ouvido.ouvidos) == sorted(textos)
        assert sorted(p.name for p in r.pasta_no_app.iterdir()) == sorted(
            ['mensagem.m4a', 'mensagem.json'] + [f'vitrine-{q}.m4a' for q in VITRINE])
        # A segunda rodada: nada pedido, nada ouvido de novo, o gasto igual.
        de_novo = Rodada(tmp)
        assert de_novo.codigo == 0, de_novo.texto
        assert de_novo.voz.pedidos == [] and de_novo.ouvido.ouvidos == []
        assert de_novo.chaves_lidas == 0, 'sem nada a pedir, a chave nem é lida'
        assert de_novo.gasto() == r.gasto()


def teste_texto_mudado_regrava_so_ele_e_soma_no_gasto():
    with tempfile.TemporaryDirectory() as tmp:
        primeira = Rodada(tmp)
        assert primeira.codigo == 0, primeira.texto
        gasto_antes = primeira.gasto()   # o registro é o mesmo: lido antes da 2ª rodada
        textos = dict(textos_de_teste(), santo='A cada dia, a vida de um santo para inspirar a sua.')
        r = Rodada(tmp, textos=textos)
        assert r.codigo == 0, r.texto
        assert r.voz.pedidos == [textos['santo']]
        assert r.ouvido.ouvidos == ['santo']
        assert r.gasto() == gasto_antes + len(textos['santo'])


def teste_refazer_regrava_mesmo_com_origem_igual_e_guarda_a_anterior():
    with tempfile.TemporaryDirectory() as tmp:
        primeira = Rodada(tmp)
        assert primeira.codigo == 0, primeira.texto
        gasto_antes = primeira.gasto()   # o registro é o mesmo: lido antes da 2ª rodada
        bruto = primeira.trabalho / 'bruto'
        antes = (bruto / 'mensagem-3.mp3').read_bytes()
        r = Rodada(tmp, '--refazer', 'mensagem-3')
        assert r.codigo == 0, r.texto
        assert r.voz.pedidos == [textos_de_teste()['mensagem-3']]
        assert (bruto / 'mensagem-3.anterior.mp3').read_bytes() == antes
        assert r.gasto() == gasto_antes + len(textos_de_teste()['mensagem-3'])
        # Um id que não existe: para antes de pedir qualquer coisa.
        errado = Rodada(tmp, '--refazer', 'mensagem-30')
        assert errado.codigo != 0 and 'mensagem-30' in errado.texto
        assert errado.voz.pedidos == []


def teste_teto_conta_as_regravacoes_e_para_antes_de_pedir():
    with tempfile.TemporaryDirectory() as tmp:
        textos = textos_de_teste()
        total = sum(len(t) for t in textos.values())
        um, dois = len(textos['mensagem-1']), len(textos['mensagem-2'])
        teto = pa.TETO
        try:
            pa.TETO = total + um + dois - 1
            assert Rodada(tmp).codigo == 0
            assert Rodada(tmp, '--refazer', 'mensagem-1').codigo == 0
            r = Rodada(tmp, '--refazer', 'mensagem-2')
        finally:
            pa.TETO = teto
        assert r.codigo != 0
        assert r.voz.pedidos == [], 'nada pedido'
        assert 'autorização' in r.texto and pa.milhar(total + um + dois - 1) in r.texto, r.texto
        assert r.gasto() == total + um
    # O gasto vem do registro, de rodadas de antes (o teto é de 3.000).
    with tempfile.TemporaryDirectory() as tmp:
        trabalho = Path(tmp) / 'trabalho'
        pa.registrar_gasto(trabalho, 'leva-de-antes', 3000 - total + 1, 'pedido-0')
        r = Rodada(tmp)
        assert r.codigo != 0 and r.voz.pedidos == [] and r.chaves_lidas == 0
        assert '3.000' in r.texto and 'autorização' in r.texto, r.texto
        assert r.gasto() == 3000 - total + 1


def teste_saldo_que_nao_cobre_o_lote_para_antes_de_pedir():
    with tempfile.TemporaryDirectory() as tmp:
        r = Rodada(tmp, saldo=lambda chave: saldo_falso(chave, restam=100))
        assert r.codigo != 0 and r.voz.pedidos == []
        assert 'saldo' in r.texto
        r = Rodada(tmp, saldo=lambda chave: None)
        assert r.codigo != 0 and r.voz.pedidos == []


def teste_falha_da_voz_para_o_lote_e_so_conta_o_que_voltou():
    with tempfile.TemporaryDirectory() as tmp:
        r = Rodada(tmp, voz=VozFalsa(falhar_no=3))
        assert r.codigo != 0
        assert len(r.voz.pedidos) == 3 and 'HTTP 500' in r.texto
        assert len(list((r.trabalho / 'bruto').glob('*.mp3'))) == 2
        assert r.gasto() == sum(len(t) for t in r.voz.pedidos[:2])
        assert not r.pasta_no_app.exists()
        # A rodada seguinte pede só os 15 que faltam.
        de_novo = Rodada(tmp)
        assert de_novo.codigo == 0, de_novo.texto
        assert len(de_novo.voz.pedidos) == 15


# ---------------------------------------------------------------------------
# 3. O ouvido
# ---------------------------------------------------------------------------

def teste_reprovado_no_ouvido_e_listado_nao_monta_e_so_regrava_com_refazer():
    with tempfile.TemporaryDirectory() as tmp:
        r = Rodada(tmp, ouvido=OuvidoFalso(reprovar={'santo'}))
        assert r.codigo != 0
        assert 'santo' in r.texto and '--refazer santo' in r.texto, r.texto
        assert not r.pasta_no_app.exists(), 'com um reprovado, nada vai ao app'
        # Sem --refazer: nada é regravado nem ouvido de novo (o veredito fica).
        r = Rodada(tmp, ouvido=OuvidoFalso(reprovar={'santo'}))
        assert r.codigo != 0 and r.voz.pedidos == [] and r.ouvido.ouvidos == []
        assert not r.pasta_no_app.exists()
        # Com --refazer santo: um pedido, o ouvido ouve só ele, e monta.
        r = Rodada(tmp, '--refazer', 'santo')
        assert r.codigo == 0, r.texto
        assert r.voz.pedidos == [textos_de_teste()['santo']] and r.ouvido.ouvidos == ['santo']
        assert (r.pasta_no_app / 'vitrine-santo.m4a').exists()


def teste_aceitar_a_mao_monta_com_o_reprovado_e_diz_que_foi_aceito():
    with tempfile.TemporaryDirectory() as tmp:
        r = Rodada(tmp, '--aceitar', 'hino', ouvido=OuvidoFalso(reprovar={'hino'}))
        assert r.codigo == 0, r.texto
        assert 'aceito' in r.texto and 'hino' in r.texto
        assert (r.pasta_no_app / 'vitrine-hino.m4a').exists()


# ---------------------------------------------------------------------------
# 4 a 6. A montagem, a vitrine e a conferência da saída
# ---------------------------------------------------------------------------

def teste_marcas_sao_a_soma_das_duracoes_com_as_pausas():
    duracoes = [1.5, 2.25, 3.0, 1.0, 2.0, 4.5, 3.25, 1.75, 2.5]
    inicios, fim_da_voz = pa.calcular_marcas(duracoes)
    esperado, t = [], pa.MUSICA_ANTES
    for n, d in enumerate(duracoes):
        if n:
            t += pa.PAUSA_ANTES_DO_ULTIMO if n == 8 else pa.PAUSA
        esperado.append(t)
        t += d
    assert all(abs(a - b) < 1e-9 for a, b in zip(inicios, esperado)), (inicios, esperado)
    assert abs(fim_da_voz - t) < 1e-9
    assert inicios[0] == 1.0
    assert abs(inicios[8] - (inicios[7] + 1.75 + 0.9)) < 1e-9
    assert abs(inicios[7] - (inicios[6] + 3.25 + 0.6)) < 1e-9


_MONTADA = {}


def montada():
    """Uma rodada completa, feita uma vez e só lida pelos testes da saída."""
    if 'r' not in _MONTADA:
        tmp = tempfile.mkdtemp(prefix='primeira-abertura-')
        import atexit
        import shutil
        atexit.register(shutil.rmtree, tmp, True)
        r = Rodada(tmp)
        assert r.codigo == 0, r.texto
        _MONTADA['r'] = r
    return _MONTADA['r']


def teste_mensagem_tem_as_9_marcas_da_soma_e_o_formato_pedido():
    r = montada()
    textos = textos_de_teste()
    bruto = (r.pasta_no_app / 'mensagem.json').read_bytes()
    assert not bruto.startswith(b'\xef\xbb\xbf') and b'\r' not in bruto and bruto.endswith(b'}\n')
    marcas = json.loads(bruto)['trechos']
    assert list(json.loads(bruto)) == ['trechos']
    assert len(marcas) == 9 and all(isinstance(m, int) for m in marcas)
    assert marcas[0] == 1000
    for n in range(8):
        pausa = 0.9 if n == 7 else 0.6
        previsto = segundos_do_texto(textos[TRECHOS[n]]) + pausa
        assert abs((marcas[n + 1] - marcas[n]) / 1000 - previsto) < 0.06, (n, marcas)
    s = sondar(r.pasta_no_app / 'mensagem.m4a')
    assert (s['codec'], s['canais'], s['taxa']) == ('aac', 1, 44100), s
    assert s['bits'] <= 70000, s
    fim_da_voz = marcas[8] / 1000 + segundos_do_texto(textos['mensagem-9'])
    assert abs(s['duracao'] - (fim_da_voz + pa.SAIDA_DA_MUSICA)) < 0.12, (s, fim_da_voz)


def teste_musica_por_baixo_desde_o_inicio_em_laco_e_saindo_no_fim():
    r = montada()
    m4a = r.pasta_no_app / 'mensagem.m4a'
    marcas = json.loads((r.pasta_no_app / 'mensagem.json').read_text(encoding='utf-8'))['trechos']
    duracao = sondar(m4a)['duracao']
    so_musica = pico_db(m4a, 0.1, 0.85)
    assert -40 < so_musica < -12, so_musica   # a música, a 0,14, antes da voz
    # Na pausa antes do 9º trecho (bem depois dos 6 s da música de teste) a
    # música continua: o laço.
    nono = marcas[8] / 1000
    assert nono > MUSICA_DE_TESTE + pa.CRUZAMENTO
    na_pausa = pico_db(m4a, nono - 0.75, nono - 0.15)
    assert abs(na_pausa - so_musica) < 6, (na_pausa, so_musica)
    voz = pico_db(m4a, marcas[4] / 1000 + 0.2, marcas[4] / 1000 + 0.6)
    assert voz > so_musica + 8, (voz, so_musica)
    assert voz <= 0.0
    # Saindo: no último quarto de segundo, bem abaixo da música.
    assert pico_db(m4a, duracao - 0.25, duracao) < so_musica - 12


def teste_vitrine_tem_0_2_s_de_silencio_antes_e_depois_sem_musica():
    r = montada()
    for q in VITRINE:
        arquivo = r.pasta_no_app / f'vitrine-{q}.m4a'
        s = sondar(arquivo)
        assert (s['codec'], s['canais'], s['taxa']) == ('aac', 1, 44100), (q, s)
        assert s['bits'] <= 45000, (q, s)
        previsto = segundos_do_texto(textos_de_teste()[q]) + 2 * pa.SILENCIO_DA_VITRINE
        assert abs(s['duracao'] - previsto) < 0.1, (q, s['duracao'], previsto)
    arquivo = r.pasta_no_app / 'vitrine-santo.m4a'
    duracao = sondar(arquivo)['duracao']
    assert pico_db(arquivo, 0.0, 0.15) < -50
    assert pico_db(arquivo, duracao - 0.12, duracao) < -50
    assert pico_db(arquivo, 0.4, 0.8) > -30


def teste_conferencia_da_saida():
    boas = [1000, 3000, 5000, 7000, 9000, 11000, 13000, 15000, 17000]
    assert pa.conferir_saida(boas, 20.0, [600_000, 300_000]) == []
    assert any('crescentes' in p for p in pa.conferir_saida(
        boas[:3] + [boas[2]] + boas[4:], 20.0, [1]))
    assert any('9' in p for p in pa.conferir_saida(boas[:8], 20.0, [1]))
    assert any('fim' in p for p in pa.conferir_saida(boas, 17.0, [1]))
    assert any('1,0 MB' in p for p in pa.conferir_saida(boas, 20.0, [600_000, 400_001]))


def teste_audio_grande_demais_nao_vai_ao_app():
    with tempfile.TemporaryDirectory() as tmp:
        limite = pa.LIMITE_DE_BYTES
        try:
            pa.LIMITE_DE_BYTES = 1000
            r = Rodada(tmp)
        finally:
            pa.LIMITE_DE_BYTES = limite
        assert r.codigo != 0 and '1,0 MB' in r.texto, r.texto
        assert not r.pasta_no_app.exists()


def teste_app_sem_a_musica_para_antes_de_gravar():
    with tempfile.TemporaryDirectory() as tmp:
        app = app_de_teste(tmp)
        (app / pa.MUSICA).unlink()
        r = Rodada(tmp, app=app)
        assert r.codigo != 0 and 'aguas-tranquilas' in r.texto
        assert r.voz.pedidos == [] and r.chaves_lidas == 0


# ---------------------------------------------------------------------------

def main():
    """Roda tudo sem pytest."""
    testes = [(nome, obj) for nome, obj in sorted(globals().items())
              if nome.startswith('teste_') and callable(obj)]
    falhas = 0
    for nome, teste in testes:
        try:
            teste()
            print(f'ok    {nome}')
        except Exception:  # noqa: BLE001
            falhas += 1
            print(f'FALHA {nome}')
            traceback.print_exc()
    print(f'{chr(10)}{len(testes) - falhas} ok, {falhas} falha(s)')
    return 1 if falhas else 0


if __name__ == '__main__':
    sys.exit(main())
