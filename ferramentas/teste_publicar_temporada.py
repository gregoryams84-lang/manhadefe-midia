#!/usr/bin/env python3
"""Testes de publicar_temporada.py. Nada sobe ao R2, nenhuma voz é gerada e
o Dart não roda: a entrega é sintética (vídeos `testsrc` 720x1280 com áudio
senoidal, capa 1080x1350 e SRT gerados aqui pelo ffmpeg, medidos pelo
ffprobe de verdade), a publicação roda com --simular numa pasta temporária,
e o caminho real (R2, voz, manifesto e lint) roda com dublês no lugar do
boto3 e dos comandos.

  python ferramentas/teste_publicar_temporada.py          # sem pytest
  python -m pytest ferramentas/teste_publicar_temporada.py

Os arquivos sintéticos são gerados uma vez por processo e copiados para
cada entrega; cada teste tem a sua pasta temporária.
"""
import atexit
import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
import traceback
import urllib.error
from datetime import date
from pathlib import Path
from urllib.parse import urlparse

sys.path.insert(0, str(Path(__file__).resolve().parent))
import publicar_temporada as pt  # noqa: E402

BASE = 'https://videos.exemplo.invalid/'

REFLEXAO = ('José guardava os sonhos no peito e esperava. Os irmãos não entendiam a túnica '
            'nem a paciência dele. Hoje, olhe para a sua casa com calma. Existe alguém '
            'esperando uma palavra boa? Diga essa palavra antes do fim do dia, sem pressa '
            'e sem medo.')  # 45 palavras

SRT_VALIDO = ('1\n00:00:00,200 --> 00:00:01,800\nNo princípio, a promessa.\n\n'
              '2\n00:00:01,800 --> 00:00:03,600\nE a esperança de José.\n')


# ---------------------------------------------------------------------------
# Mídia sintética (uma vez por processo)
# ---------------------------------------------------------------------------

_MIDIA = {}


def _ffmpeg(*args):
    r = subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', *args],
                       capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f'ffmpeg falhou: {r.stderr.strip()[:400]}')


def video(destino, largura, altura, segundos, frequencia, pix_fmt='yuv420p'):
    _ffmpeg('-f', 'lavfi', '-i', f'testsrc=size={largura}x{altura}:rate=25:duration={segundos}',
            '-f', 'lavfi', '-i', f'sine=frequency={frequencia}:sample_rate=44100:duration={segundos}',
            '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', pix_fmt,
            '-c:a', 'aac', '-b:a', '64k', '-shortest', str(destino))
    return destino


def capa(destino, largura, altura):
    _ffmpeg('-f', 'lavfi', '-i', f'testsrc2=size={largura}x{altura}:rate=1', '-frames:v', '1',
            '-c:v', 'libwebp', '-quality', '60', str(destino))
    return destino


def midia_sintetica():
    """{nome: Path} dos arquivos que as entregas dos testes copiam."""
    if not _MIDIA:
        pasta = Path(tempfile.mkdtemp(prefix='publicar-temporada-midia-'))
        atexit.register(shutil.rmtree, str(pasta), True)
        _MIDIA.update(
            catolico=video(pasta / 'catolico.mp4', 720, 1280, 4, 440),
            evangelico=video(pasta / 'evangelico.mp4', 720, 1280, 4, 660),
            estreito=video(pasta / 'estreito.mp4', 640, 1280, 4, 440),
            longo=video(pasta / 'longo.mp4', 720, 1280, 7, 440),
            cinco=video(pasta / 'cinco.mp4', 720, 1280, 5, 660),
            # O par católico do `cinco`: um capítulo de 5 s (duracaoS = 4
            # cabe na folga) para uma legenda com espaço de sobra.
            cinco_catolico=video(pasta / 'cinco-catolico.mp4', 720, 1280, 5, 440),
            # Outro vídeo válido de 4 s (outro conteúdo, outro sha256).
            outro=video(pasta / 'outro.mp4', 720, 1280, 4, 550),
            # h264 High 4:4:4, High 10 e High 4:2:2: o ffprobe diz h264, mas
            # muito Android não toca.
            yuv444=video(pasta / 'yuv444.mp4', 720, 1280, 4, 440, pix_fmt='yuv444p'),
            yuv420p10=video(pasta / 'yuv420p10.mp4', 720, 1280, 4, 440, pix_fmt='yuv420p10le'),
            yuv422=video(pasta / 'yuv422.mp4', 720, 1280, 4, 440, pix_fmt='yuv422p'),
            # O mesmo 4:2:0 de 8 bits, com a faixa cheia de cor (R8-M): passa.
            yuvj420p=video(pasta / 'yuvj420p.mp4', 720, 1280, 4, 440, pix_fmt='yuvj420p'),
            capa=capa(pasta / 'capa.webp', 1080, 1350),
            capa_errada=capa(pasta / 'capa-errada.webp', 1000, 1350))
    return _MIDIA


# ---------------------------------------------------------------------------
# A entrega
# ---------------------------------------------------------------------------

def capitulo(n, data, duracao=4):
    return {'n': n, 'data': data, 'titulo': f'O sonhador, parte {n}',
            'gancho': 'Um pai, doze filhos e uma túnica.',
            'referenciaBiblica': 'Gênesis 37,3',
            'versiculo': 'Israel amava José mais do que todos os outros filhos.',
            'reflexao': REFLEXAO,
            'oracao': 'Senhor, cuida da minha família e ensina-nos a amar. Amém.',
            'duracaoS': duracao}


def datas(inicio, quantas):
    from datetime import date, timedelta
    d = date.fromisoformat(inicio)
    return [(d + timedelta(days=i)).isoformat() for i in range(quantas)]


def entrega_valida(tmp, capitulos=2, inicio='2026-11-10', id_='t1', titulo='José do Egito',
                   nome='entrega'):
    """Uma entrega que passa: `capitulos` capítulos de 4 s a partir de
    `inicio`; só o capítulo 1 tem legenda."""
    m = midia_sintetica()
    pasta = Path(tmp) / nome
    pasta.mkdir(parents=True)
    temporada = {'id': id_, 'titulo': titulo, 'inicio': inicio,
                 'capitulos': [capitulo(n, d) for n, d in enumerate(datas(inicio, capitulos), 1)]}
    escrever_temporada(pasta, temporada)
    for n in range(1, capitulos + 1):
        shutil.copyfile(m['catolico'], pasta / f'{n:02d}-catolico.mp4')
        shutil.copyfile(m['evangelico'], pasta / f'{n:02d}-evangelico.mp4')
        shutil.copyfile(m['capa'], pasta / f'{n:02d}.webp')
    (pasta / '01.srt').write_text(SRT_VALIDO, encoding='utf-8', newline='')
    # Um arquivo que não é da entrega (como o "LEIA" do ensaio): ignorado.
    (pasta / 'LEIA.txt').write_text('não publicar', encoding='utf-8')
    return pasta


def escrever_temporada(pasta, temporada):
    (Path(pasta) / 'temporada.json').write_text(
        json.dumps(temporada, ensure_ascii=False, indent=2), encoding='utf-8')


def editar_temporada(pasta, mudar):
    temporada = json.loads((Path(pasta) / 'temporada.json').read_text(encoding='utf-8'))
    mudar(temporada)
    escrever_temporada(pasta, temporada)


def publicar(pasta, midia, *extra, videos_base=BASE):
    """main() em --simular; devolve (código, o que imprimiu)."""
    argv = [str(pasta), '--simular', '--midia', str(midia)]
    if videos_base:
        argv += ['--videos-base', videos_base]
    saida = io.StringIO()
    with contextlib.redirect_stdout(saida):
        codigo = pt.main(argv + list(extra))
    return codigo, saida.getvalue()


def deve_recusar(pasta, midia, *trechos, extra=()):
    """A publicação simulada sai com 1, lista cada trecho pedido e não
    escreve nada em `midia`."""
    antes = sorted(p.relative_to(midia).as_posix() for p in Path(midia).rglob('*')) \
        if Path(midia).exists() else None
    codigo, saida = publicar(pasta, midia, *extra)
    assert codigo == 1, (codigo, saida)
    for trecho in trechos:
        assert trecho in saida, (trecho, saida)
    depois = sorted(p.relative_to(midia).as_posix() for p in Path(midia).rglob('*')) \
        if Path(midia).exists() else None
    assert depois == antes, f'escreveu algo: {antes} -> {depois}'
    return saida


def sha256_de(caminho):
    return hashlib.sha256(Path(caminho).read_bytes()).hexdigest()


# ---------------------------------------------------------------------------
# A publicação simulada que passa
# ---------------------------------------------------------------------------

def teste_simular_escreve_a_temporada_no_formato_do_app_com_bytes_e_sha256():
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_valida(tmp)
        midia = Path(tmp) / 'midia'
        codigo, saida = publicar(pasta, midia)
        assert codigo == 0, saida
        bruto = (midia / 'novela' / 't1.json').read_bytes()
        assert not bruto.startswith(b'\xef\xbb\xbf') and b'\r' not in bruto
        assert bruto.decode('utf-8').startswith('{\n  "id": "t1",\n'), 'indentação de 2 espaços'
        temporada = json.loads(bruto.decode('utf-8'))
        assert (temporada['id'], temporada['titulo'], temporada['inicio']) == \
               ('t1', 'José do Egito', '2026-11-10')
        c1, c2 = temporada['capitulos']
        assert (c1['id'], c1['n'], c1['data']) == ('t1c1', 1, '2026-11-10')
        assert (c2['id'], c2['n'], c2['data']) == ('t1c2', 2, '2026-11-11')
        assert c1['capa'] == 'assets/images/cartoes/t1c1.webp'
        assert c2['capa'] == 'assets/images/cartoes/t1c2.webp'
        assert c1['legenda'] == 'novela/t1c1.srt'
        assert 'legenda' not in c2, 'sem SRT, sem legenda'
        for c in (c1, c2):
            for campo in ('titulo', 'gancho', 'referenciaBiblica', 'versiculo', 'reflexao',
                          'oracao', 'duracaoS'):
                assert c[campo] == capitulo(c['n'], c['data'])[campo], campo
            for tradicao in ('catolico', 'evangelico'):
                v = c['video'][tradicao]
                fonte = pasta / f'{c["n"]:02d}-{tradicao}.mp4'
                assert v == {'arquivo': f'video/t1/{c["n"]:02d}-{tradicao}.mp4',
                             'bytes': fonte.stat().st_size, 'sha256': sha256_de(fonte)}, v
        # O índice: a base dos vídeos e a temporada.
        indice = json.loads((midia / 'novela' / 'temporadas.json').read_text(encoding='utf-8'))
        assert indice == {'versao': 1, 'videos': BASE, 'temporadas': [
            {'id': 't1', 'titulo': 'José do Egito', 'inicio': '2026-11-10', 'fim': '2026-11-11',
             'capitulos': 2, 'arquivo': 'novela/t1.json'}]}
        # Capas e legendas copiadas com o nome do capítulo.
        assert (midia / 'imagens' / 't1c1.webp').read_bytes() == (pasta / '01.webp').read_bytes()
        assert (midia / 'imagens' / 't1c2.webp').read_bytes() == (pasta / '02.webp').read_bytes()
        assert (midia / 'novela' / 't1c1.srt').read_bytes() == (pasta / '01.srt').read_bytes()
        # Só isso: nada de voz, de manifesto nem de vídeo na raiz de mídia.
        escritos = sorted(p.relative_to(midia).as_posix() for p in midia.rglob('*') if p.is_file())
        assert escritos == ['imagens/t1c1.webp', 'imagens/t1c2.webp', 'novela/t1.json',
                            'novela/t1c1.srt', 'novela/temporadas.json'], escritos
        # O resumo diz o que faria e lembra a regra do push.
        assert 'subiria' in saida and 'video/t1/01-catolico.mp4' in saida
        assert 'texto_narrado.dart' in saida and 'gerar_manifesto.dart' in saida
        assert 'lint_conteudo.dart' in saida and BASE in saida
        assert 'push SÓ com OK do Gregory' in saida


def teste_simular_tira_o_bom_da_legenda_copiada():
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_valida(tmp)
        (pasta / '01.srt').write_bytes(b'\xef\xbb\xbf' + SRT_VALIDO.encode('utf-8'))
        midia = Path(tmp) / 'midia'
        assert publicar(pasta, midia)[0] == 0
        assert (midia / 'novela' / 't1c1.srt').read_bytes() == SRT_VALIDO.encode('utf-8')


def teste_indice_mantem_as_outras_temporadas_em_ordem_e_substitui_a_de_mesmo_id():
    with tempfile.TemporaryDirectory() as tmp:
        midia = Path(tmp) / 'midia'
        (midia / 'novela').mkdir(parents=True)
        base_do_indice = 'https://pub-exemplo.r2.dev/'
        (midia / 'novela' / 'temporadas.json').write_text(json.dumps({
            'versao': 1, 'videos': base_do_indice, 'temporadas': [
                {'id': 't2', 'titulo': 'Natal', 'inicio': '2026-12-17', 'fim': '2026-12-23',
                 'capitulos': 7, 'arquivo': 'novela/t2.json'},
                # A versão anterior da t1: outras datas e 3 capítulos.
                {'id': 't1', 'titulo': 'Rascunho', 'inicio': '2026-11-01', 'fim': '2026-11-03',
                 'capitulos': 3, 'arquivo': 'novela/t1.json'}]}), encoding='utf-8')
        # Sobras da versão anterior: o capítulo 3 sumiu e o 2 perdeu a legenda.
        (midia / 'imagens').mkdir()
        for sobra in ('imagens/t1c3.webp', 'novela/t1c2.srt', 'novela/t1c3.srt',
                      'narracao/catolico/t1c3.m4a', 'narracao/evangelico/t1c3.m4a',
                      'narracao/catolico/t1c3.m4a.origem'):
            (midia / sobra).parent.mkdir(parents=True, exist_ok=True)
            (midia / sobra).write_bytes(b'velho')
        # E arquivos de outros que nunca são tocados.
        (midia / 'imagens' / 't2c3.webp').write_bytes(b'outra temporada')
        (midia / 'imagens' / 'comum-001.webp').write_bytes(b'cartao')
        pasta = entrega_valida(tmp)
        codigo, saida = publicar(pasta, midia, videos_base=None)
        assert codigo == 0, saida
        indice = json.loads((midia / 'novela' / 'temporadas.json').read_text(encoding='utf-8'))
        assert indice['videos'] == base_do_indice, 'sem --videos-base, a base do índice existente'
        assert [(t['id'], t['titulo'], t['inicio'], t['fim'], t['capitulos'])
                for t in indice['temporadas']] == [
            ('t1', 'José do Egito', '2026-11-10', '2026-11-11', 2),
            ('t2', 'Natal', '2026-12-17', '2026-12-23', 7)]
        for sobra in ('imagens/t1c3.webp', 'novela/t1c2.srt', 'novela/t1c3.srt',
                      'narracao/catolico/t1c3.m4a', 'narracao/evangelico/t1c3.m4a',
                      'narracao/catolico/t1c3.m4a.origem'):
            assert not (midia / sobra).exists(), sobra
        assert (midia / 'imagens' / 't2c3.webp').read_bytes() == b'outra temporada'
        assert (midia / 'imagens' / 'comum-001.webp').read_bytes() == b'cartao'


R2_FALSO = """Use this token for authenticating against the Cloudflare API:
Token value
tokenfalso1234567890abcdefghijklmnopqrstuvwxyzABCDEFG
Click to copy

Use the following credentials for S3 clients:
Access Key ID
0123456789abcdef0123456789abcdef
Click to copy

Secret Access Key
fedcba9876543210fedcba9876543210fedcba9876543210fedcba9876543210
Click to copy

Use jurisdiction-specific endpoints for S3 clients:
Default
https://00112233445566778899aabbccddeeff.r2.cloudflarestorage.com
Click to copy

Public Development URL (19/10/2026): https://pub-exemplo123.r2.dev
"""


def teste_simular_nunca_le_o_arquivo_de_chaves_e_usa_o_marcador_da_url_publica():
    """R8-F: sem --videos-base e sem índice, a simulação usa o marcador
    "<Public Development URL>/" + prefixo; o arquivo de chaves nunca é lido
    (a URL de desenvolvimento do R2 não vai ao resumo nem aos JSONs)."""
    with tempfile.TemporaryDirectory() as tmp:
        chaves = Path(tmp) / 'R2.txt'
        chaves.write_text(R2_FALSO.replace(chr(10), chr(13) + chr(10)), encoding='utf-8')
        pasta = entrega_valida(tmp)
        midia = Path(tmp) / 'midia'
        lidas = []
        reais = pt.ler_chaves_r2, pt.url_publica_de
        pt.ler_chaves_r2 = lambda *a: lidas.append('ler_chaves_r2') or reais[0](*a)
        pt.url_publica_de = lambda *a: lidas.append('url_publica_de') or reais[1](*a)
        try:
            codigo, saida = publicar(pasta, midia, '--r2', str(chaves), '--r2-prefixo',
                                     'teste/midia', videos_base=None)
            # Nem um --r2 que daria erro ao ler (uma pasta) atrapalha: não é lido.
            codigo2, saida2 = publicar(pasta, Path(tmp) / 'midia2', '--r2', str(tmp),
                                       videos_base=None)
        finally:
            pt.ler_chaves_r2, pt.url_publica_de = reais
        assert codigo == 0, saida
        assert codigo2 == 0, saida2
        assert lidas == [], lidas
        indice = json.loads((midia / 'novela' / 'temporadas.json').read_text(encoding='utf-8'))
        assert indice['videos'] == '<Public Development URL>/teste/midia/'
        indice2 = json.loads((Path(tmp) / 'midia2' / 'novela' / 'temporadas.json')
                             .read_text(encoding='utf-8'))
        assert indice2['videos'] == '<Public Development URL>/'
        assert 'pub-exemplo123' not in saida + saida2
        assert all(b'pub-exemplo123' not in p.read_bytes() for p in midia.rglob('*') if p.is_file())
        # A chave no R2 leva o prefixo; o `arquivo` do JSON, não (o prefixo
        # está na base).
        assert 'teste/midia/video/t1/01-catolico.mp4' in saida
        temporada = json.loads((midia / 'novela' / 't1.json').read_text(encoding='utf-8'))
        assert temporada['capitulos'][0]['video']['catolico']['arquivo'] == 'video/t1/01-catolico.mp4'
        # As chaves secretas nunca aparecem.
        for segredo in ('0123456789abcdef0123456789abcdef', 'fedcba9876543210',
                        'tokenfalso', '00112233445566778899aabbccddeeff'):
            assert segredo not in saida


# Os valores de R2_FALSO, para conferir que nenhum chega à tela.
CONTA = '00112233445566778899aabbccddeeff'
ENDPOINT = f'https://{CONTA}.r2.cloudflarestorage.com'
CHAVE_DE_ACESSO = '0123456789abcdef0123456789abcdef'
SEGREDO = 'fedcba9876543210' * 4
O_QUE_IDENTIFICA_A_CONTA = (ENDPOINT, f'{CONTA}.r2.cloudflarestorage.com', CONTA, CHAVE_DE_ACESSO,
                            SEGREDO, 'r2.cloudflarestorage.com')


def chaves_falsas():
    return pt.ChavesR2(endpoint=ENDPOINT, access_key_id=CHAVE_DE_ACESSO, secret_access_key=SEGREDO,
                       url_publica='https://pub-exemplo123.r2.dev')


def nada_da_conta_em(texto):
    for valor in O_QUE_IDENTIFICA_A_CONTA:
        assert valor.lower() not in texto.lower(), (valor, texto)


def teste_limpar_mensagem_tira_endpoint_host_conta_e_chaves():
    """R8-A: a função única que limpa toda mensagem do R2, do botocore ou da
    rede — o endpoint inteiro, o host dele (em qualquer caixa, com o balde
    na frente), o id da conta e as chaves viram marcadores."""
    texto = (f'Could not connect to the endpoint URL: "{ENDPOINT}/manhadefe-video/x.mp4"; '
             f'host {CONTA.upper()}.R2.CloudflareStorage.com; '
             f'virtual manhadefe-video.{CONTA}.r2.cloudflarestorage.com:443; conta {CONTA}; '
             f'Credential={CHAVE_DE_ACESSO}/20261020/auto/s3/aws4_request; segredo {SEGREDO}; '
             'outra conta https://ffff0000ffff0000ffff0000ffff0000.r2.cloudflarestorage.com/y')
    limpo = pt.limpar_mensagem(texto, chaves_falsas())
    nada_da_conta_em(limpo)
    assert 'ffff0000ffff0000' not in limpo, limpo
    assert '"<endpoint do R2>/manhadefe-video/x.mp4"' in limpo, limpo
    assert 'conta <conta>;' in limpo and 'Credential=<chave>/20261020' in limpo, limpo
    assert 'segredo <chave>' in limpo, limpo
    # Sem as chaves (não lidas), o host genérico sai do mesmo jeito.
    nada_da_conta_em(pt.limpar_mensagem(f'em {ENDPOINT}/x', None))
    # A descrição: o nome do tipo, o Error.Code do ClientError, a mensagem limpa.
    from botocore.exceptions import ClientError
    erro = ClientError({'Error': {'Code': 'AccessDenied', 'Message': f'negado em {ENDPOINT}'}},
                       'PutObject')
    descricao = pt.descrever_erro(erro, chaves_falsas())
    assert descricao.startswith('ClientError (AccessDenied): '), descricao
    nada_da_conta_em(descricao)


def teste_chaves_do_r2_lidas_pelo_rotulo_sem_vazar_valor():
    with tempfile.TemporaryDirectory() as tmp:
        arquivo = Path(tmp) / 'R2.txt'
        arquivo.write_text(R2_FALSO, encoding='utf-8')
        chaves = pt.ler_chaves_r2(arquivo)
        assert chaves.access_key_id == '0123456789abcdef0123456789abcdef'
        assert chaves.secret_access_key == 'fedcba9876543210' * 4
        assert chaves.endpoint == 'https://00112233445566778899aabbccddeeff.r2.cloudflarestorage.com'
        assert chaves.url_publica == 'https://pub-exemplo123.r2.dev'
        for texto in (repr(chaves), str(chaves)):
            assert '0123456789abcdef' not in texto and 'fedcba98' not in texto
        # Sem um rótulo: o erro diz o rótulo, nunca um valor.
        arquivo.write_text(R2_FALSO.replace('Secret Access Key', 'Outra coisa'), encoding='utf-8')
        try:
            pt.ler_chaves_r2(arquivo)
        except ValueError as e:
            assert 'Secret Access Key' in str(e)
            assert 'fedcba98' not in str(e) and '0123456789abcdef' not in str(e)
        else:
            raise AssertionError('deveria ter recusado')


# ---------------------------------------------------------------------------
# O que a conferência recusa (tudo antes de qualquer escrita)
# ---------------------------------------------------------------------------

def teste_recusa_resolucao_errada_e_lista_todos_os_problemas():
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_valida(tmp)
        m = midia_sintetica()
        shutil.copyfile(m['estreito'], pasta / '02-evangelico.mp4')
        shutil.copyfile(m['capa_errada'], pasta / '01.webp')
        saida = deve_recusar(pasta, Path(tmp) / 'midia', '02-evangelico.mp4', '640x1280',
                             '01.webp', '1000x1350')
        assert '2 problema(s)' in saida, saida


def teste_recusa_pix_fmt_diferente_de_yuv420p_e_versoes_identicas():
    """R8-J: h264 que não é yuv420p (High 10, 4:4:4) passa no codec_name e não
    toca em muito Android; e o católico igual ao evangélico (mesmo sha256) é
    entrega trocada — a spec manda o bispo num e o pastor no outro."""
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_valida(tmp)
        shutil.copyfile(midia_sintetica()['yuv444'], pasta / '01-catolico.mp4')
        shutil.copyfile(pasta / '02-catolico.mp4', pasta / '02-evangelico.mp4')
        saida = deve_recusar(pasta, Path(tmp) / 'midia', '01-catolico.mp4', 'yuv444p', 'yuv420p',
                             'cap. 2', '02-catolico.mp4 e 02-evangelico.mp4', 'mesmo sha256')
        assert '2 problema(s)' in saida, saida


def teste_yuvj420p_passa_com_aviso_e_10_bits_4_2_2_e_4_4_4_continuam_recusados():
    """R8-M: yuvj420p é o mesmo h264 de 8 bits 4:2:0, só com a faixa cheia de
    cor (comum em exportação de imagem/IA): passa, com um AVISO — na
    conferência e no resumo — que sugere exportar em yuv420p. Nunca recusa.
    Qualquer outro pix_fmt (10 bits, 4:2:2, 4:4:4) continua erro."""
    sugestao = 'exporte em yuv420p: -vf scale=out_range=tv -pix_fmt yuv420p'
    m = midia_sintetica()
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_valida(tmp)
        shutil.copyfile(m['yuvj420p'], pasta / '01-catolico.mp4')
        avisos = []
        entrega, problemas = pt.conferir_entrega(pasta, avisos=avisos)
        assert entrega is not None and problemas == [], problemas
        assert len(avisos) == 1, avisos
        assert '01-catolico.mp4' in avisos[0] and 'yuvj420p' in avisos[0], avisos
        assert sugestao in avisos[0], avisos
        codigo, saida = publicar(pasta, Path(tmp) / 'midia')
        assert codigo == 0, saida
        assert sugestao in saida.split('== resumo')[1], 'o aviso vai ao resumo'
        # Com outro problema na entrega, o aviso sai junto — e não conta.
        editar_temporada(pasta, lambda t: t['capitulos'][1].update(oracao='Senhor, cuida de nós.'))
        saida = deve_recusar(pasta, Path(tmp) / 'midia-com-problema', 'Amém.', sugestao)
        assert '1 problema(s)' in saida, saida
        editar_temporada(pasta, lambda t: t['capitulos'][1].update(
            oracao='Senhor, cuida da minha família e ensina-nos a amar. Amém.'))
        # 10 bits, 4:2:2 e 4:4:4: erro, como antes.
        for nome, pix_fmt in (('yuv420p10', 'yuv420p10le'), ('yuv422', 'yuv422p'),
                              ('yuv444', 'yuv444p')):
            shutil.copyfile(m[nome], pasta / '01-catolico.mp4')
            saida = deve_recusar(pasta, Path(tmp) / f'midia-{nome}', '01-catolico.mp4',
                                 f'pix_fmt {pix_fmt}', 'tem de ser yuv420p')
            assert '1 problema(s)' in saida, saida


def teste_recusa_duracao_fora_de_2_segundos():
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_valida(tmp)
        m = midia_sintetica()
        shutil.copyfile(m['longo'], pasta / '01-catolico.mp4')
        shutil.copyfile(m['longo'], pasta / '01-evangelico.mp4')
        deve_recusar(pasta, Path(tmp) / 'midia', '01-catolico.mp4', '01-evangelico.mp4',
                     'duracaoS')


def teste_recusa_versoes_com_duracoes_diferentes():
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_valida(tmp)
        # 5 s cabe nos 2 s de folga de duracaoS = 4, mas as duas versões ficam
        # 1 s diferentes.
        shutil.copyfile(midia_sintetica()['cinco'], pasta / '02-evangelico.mp4')
        saida = deve_recusar(pasta, Path(tmp) / 'midia', 'cap. 2', 'versões')
        assert '1 problema(s)' in saida, saida


@contextlib.contextmanager
def duracoes_trocadas(por_arquivo):
    """O ffprobe de verdade, com a duração de alguns arquivos trocada (nome ->
    segundos, como o ffprobe a daria): os limites exatos sem depender da
    precisão do encoder."""
    real = pt.sondar

    def sondar(arquivo):
        medida = real(arquivo)
        if medida is not None and Path(arquivo).name in por_arquivo:
            medida = dict(medida, duracao=por_arquivo[Path(arquivo).name])
        return medida

    pt.sondar = sondar
    try:
        yield
    finally:
        pt.sondar = real


def teste_limites_exatos_da_duracao_2_s_e_entre_versoes_0_5_s():
    """R8-K (c): no limite passa, 1 ms além recusa — nos dois sentidos. As
    durações chegam do ffprobe como decimais (4.400000): 4,4 - 3,9 dá
    0,5000000000000004 em ponto flutuante e não pode recusar."""
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_valida(tmp, capitulos=1)   # duracaoS = 4
        (pasta / '01.srt').unlink()                # a legenda vai até 3,6 s

        def problemas(catolico, evangelico):
            with duracoes_trocadas({'01-catolico.mp4': catolico, '01-evangelico.mp4': evangelico}):
                entrega, lista = pt.conferir_entrega(pasta)
            assert entrega is not None
            return lista

        # duracaoS ± 2 s.
        assert problemas(6.0, 6.0) == []
        assert problemas(2.0, 2.0) == []
        acima = problemas(6.001, 6.001)
        assert len(acima) == 2 and all('6,001 s, mas duracaoS = 4' in p for p in acima), acima
        abaixo = problemas(1.999, 1.999)
        assert len(abaixo) == 2 and all('1,999 s, mas duracaoS = 4' in p for p in abaixo), abaixo
        # Católica x evangélica ± 0,5 s.
        assert 4.4 - 3.9 > 0.5, 'o caso de ponto flutuante que o teste quer cobrir'
        assert problemas(4.4, 3.9) == []
        assert problemas(3.9, 4.4) == []
        for catolico, evangelico in ((4.4, 3.899), (3.899, 4.4)):
            lista = problemas(catolico, evangelico)
            assert len(lista) == 1 and 'diferem 0,501 s' in lista[0], lista


def teste_recusa_video_maior_que_o_limite_que_e_parametro():
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_valida(tmp, capitulos=1)
        entrega, problemas = pt.conferir_entrega(pasta, limite_de_bytes=1000)
        assert entrega is not None
        assert len(problemas) == 2, problemas
        assert all('1.000 bytes' in p for p in problemas), problemas
        # Com o limite padrão (25 MB), a mesma entrega passa.
        assert pt.conferir_entrega(pasta)[1] == []
        assert pt.LIMITE_DE_BYTES == 26_214_400


def _com_legenda(tmp, texto):
    pasta = entrega_valida(tmp)
    (pasta / '01.srt').write_text(texto, encoding='utf-8', newline='')
    return pasta


def teste_recusa_fala_com_duas_linhas():
    with tempfile.TemporaryDirectory() as tmp:
        pasta = _com_legenda(tmp, SRT_VALIDO.replace('E a esperança de José.',
                                                     'E a esperança\nde José.'))
        deve_recusar(pasta, Path(tmp) / 'midia', '01.srt', 'fala 2', '2 linhas')


def teste_recusa_fala_com_mais_de_42_caracteres():
    with tempfile.TemporaryDirectory() as tmp:
        longa = 'O meu feixe se levantou, e os vossos se prostravam.'
        pasta = _com_legenda(tmp, SRT_VALIDO.replace('E a esperança de José.', longa))
        deve_recusar(pasta, Path(tmp) / 'midia', '01.srt', 'fala 2', f'{len(longa)} caracteres')
        # 42 em ponto passa.
        pasta2 = Path(tmp) / 'outra'
        shutil.copytree(pasta, pasta2)
        (pasta2 / '01.srt').write_text(SRT_VALIDO.replace('E a esperança de José.', 'x' * 42),
                                       encoding='utf-8', newline='')
        assert publicar(pasta2, Path(tmp) / 'midia2')[0] == 0


def teste_recusa_fala_com_menos_de_1_5_segundo_sem_espaco_para_estender():
    """FM4: a fala curta só é recusada quando não há como estendê-la até
    1,5 s — aqui a 2 está presa entre a 1 (1,5 s em ponto) e a 3, e a 3
    entre a 2 (curta) e o fim do vídeo."""
    with tempfile.TemporaryDirectory() as tmp:
        pasta = _com_legenda(tmp, '1\n00:00:00,000 --> 00:00:01,500\nUm.\n\n'
                                  '2\n00:00:01,500 --> 00:00:02,900\nDois.\n\n'
                                  '3\n00:00:02,900 --> 00:00:03,900\nTrês.\n')
        saida = deve_recusar(pasta, Path(tmp) / 'midia', '01.srt', 'fala 2 dura 1,4 s',
                             'fala 3 dura 1 s', 'não há espaço')
        assert '2 problema(s)' in saida, saida


def teste_limite_exato_da_fala_1_5_s():
    """R8-K (c): 1,5 s em ponto passa, intacta e sem aviso; 1 ms a menos é
    estendida (FM4) quando há espaço — e recusada quando não há."""
    um_e_meio = '1\n00:00:00,000 --> 00:00:01,500\nUm.\n'
    avisos = []
    assert pt.conferir_legenda(um_e_meio, 4.0, avisos=avisos) == [] and avisos == []
    assert pt.ajustar_legenda(um_e_meio, 4.0) == ([], [], None)
    curta = um_e_meio.replace('01,500', '01,499')
    problemas, avisos, ajustado = pt.ajustar_legenda(curta, 4.0)
    assert problemas == [], problemas
    assert avisos == ['fala 1 durava 1,499 s: estendida para 1,5 s '
                      '(00:00:00,000 --> 00:00:01,500)'], avisos
    assert ajustado == um_e_meio
    # O vídeo acaba em 1,499 s: não há para onde estender.
    assert pt.conferir_legenda(curta, 1.499) == \
        ['fala 1 dura 1,499 s — o mínimo é 1,5 s, e não há espaço para estendê-la']


def teste_fala_que_precisa_de_tempo_e_estendida_para_a_frente_para_tras_ou_sobre_a_anterior():
    """FM4: a fala que dura menos do que precisa (1,5 s; ou k × 1,5 s
    quando vai ser dividida em k pedaços) é estendida até isso — primeiro
    para a frente, até a fala seguinte (ou o fim do vídeo); depois para
    trás, no vazio depois da anterior; por fim encurtando a anterior, desde
    que ela fique com o mínimo dela (o caso real do 05.srt da t1-v2: a fala
    2, de 1,388 s, colada na 1 e na 3). Cada caso sai como AVISO; o SRT
    ajustado tem os tempos novos."""
    # Para a frente, até a fala seguinte: 1,4 s + 0,1 s de vazio.
    srt = ('1\n00:00:00,000 --> 00:00:01,400\nUm.\n\n'
           '2\n00:00:01,500 --> 00:00:03,000\nDois.\n')
    problemas, avisos, ajustado = pt.ajustar_legenda(srt, 4.0)
    assert problemas == [] and len(avisos) == 1, (problemas, avisos)
    assert 'fala 1 durava 1,4 s: estendida para 1,5 s (00:00:00,000 --> 00:00:01,500)' in avisos[0]
    assert ajustado == srt.replace('00:00:01,400', '00:00:01,500')
    # Para a frente só cabe uma parte; o resto vem de trás, no vazio.
    srt = ('1\n00:00:00,000 --> 00:00:01,500\nUm.\n\n'
           '2\n00:00:01,700 --> 00:00:03,000\nDois.\n\n'
           '3\n00:00:03,050 --> 00:00:04,550\nTrês.\n')
    problemas, avisos, ajustado = pt.ajustar_legenda(srt, 5.0)
    assert problemas == [] and len(avisos) == 1, (problemas, avisos)
    assert '(00:00:01,550 --> 00:00:03,050)' in avisos[0], avisos
    assert '00:00:01,550 --> 00:00:03,050' in ajustado and '00:00:03,050 --> 00:00:04,550' in ajustado
    # Colada nas duas vizinhas (o 05.srt real): a anterior, longa, é encurtada.
    srt = ('1\n00:00:00,500 --> 00:00:04,662\nOntem: José interpretou os sonhos.\n\n'
           '2\n00:00:04,662 --> 00:00:06,050\nE foi esquecido.\n\n'
           '3\n00:00:06,050 --> 00:00:07,550\nCapítulo cinco.\n')
    problemas, avisos, ajustado = pt.ajustar_legenda(srt, 90.0)
    assert problemas == [] and len(avisos) == 1, (problemas, avisos)
    assert 'fala 2 durava 1,388 s: estendida para 1,5 s (00:00:04,550 --> 00:00:06,050; ' \
           'a fala 1 passa a terminar em 00:00:04,550)' == avisos[0], avisos
    assert ajustado == ('1\n00:00:00,500 --> 00:00:04,550\nOntem: José interpretou os sonhos.\n\n'
                        '2\n00:00:04,550 --> 00:00:06,050\nE foi esquecido.\n\n'
                        '3\n00:00:06,050 --> 00:00:07,550\nCapítulo cinco.\n')
    # A anterior só cede o que sobra do mínimo DELA — contando a divisão que
    # ela vai sofrer (63 caracteres: 2 pedaços, 3 s): fica em 3 s em ponto.
    longa = 'O meu feixe se levantou, e os vossos se prostravam diante dele.'
    srt = (f'1\n00:00:00,000 --> 00:00:03,200\n{longa}\n\n'
           '2\n00:00:03,200 --> 00:00:04,500\nDois.\n\n'
           '3\n00:00:04,500 --> 00:00:06,000\nTrês.\n')
    problemas, avisos, ajustado = pt.ajustar_legenda(srt, 6.5)
    assert problemas == [], problemas
    assert any('fala 2 durava 1,3 s: estendida para 1,5 s (00:00:03,000 --> 00:00:04,500; '
               'a fala 1 passa a terminar em 00:00:03,000)' == a for a in avisos), avisos
    assert '00:00:00,000 --> 00:00:01,500\nO meu feixe se levantou,' in ajustado, ajustado
    assert '00:00:01,500 --> 00:00:03,000\ne os vossos se prostravam diante dele.' in ajustado
    # E quando nem a anterior tem sobra (os 3 s em ponto da divisão dela), recusa.
    srt = (f'1\n00:00:00,000 --> 00:00:03,000\n{longa}\n\n'
           '2\n00:00:03,000 --> 00:00:04,300\nDois.\n\n'
           '3\n00:00:04,300 --> 00:00:05,800\nTrês.\n')
    problemas, avisos, ajustado = pt.ajustar_legenda(srt, 6.5)
    assert len(problemas) == 1 and 'fala 2 dura 1,3 s' in problemas[0], problemas
    assert 'não há espaço' in problemas[0] and ajustado is None
    # A fala longa que vai ser dividida precisa de k × 1,5 s: é estendida
    # até isso, pela folga da frente (o caso real da fala 5 do 04.srt da
    # t1-v2: 44 caracteres em 2,543 s, com 0,73 s de vazio até a seguinte).
    srt = ('1\n00:00:17,108 --> 00:00:19,651\nDentro de três dias, o faraó te reabilitará.\n\n'
           '2\n00:00:20,381 --> 00:00:24,902\nLembra-te de mim.\n')
    problemas, avisos, ajustado = pt.ajustar_legenda(srt, 30.0)
    assert problemas == [], problemas
    assert avisos == ['fala 1 durava 2,543 s: estendida para 3 s, o que a divisão em 2 pede '
                      '(00:00:17,108 --> 00:00:20,108)',
                      'fala 1 com 44 caracteres dividida em 2: '
                      '00:00:17,108 --> 00:00:18,608 "Dentro de três dias," | '
                      '00:00:18,608 --> 00:00:20,108 "o faraó te reabilitará."'], avisos
    assert ajustado.startswith('1\n00:00:17,108 --> 00:00:18,608\nDentro de três dias,\n\n'
                               '2\n00:00:18,608 --> 00:00:20,108\no faraó te reabilitará.\n\n'
                               '3\n00:00:20,381 --> 00:00:24,902\n')
    # Sem folga nenhuma (colada numa fala de 1,5 s antes e noutra depois), a
    # divisão que não cabe continua erro, dizendo que também não havia para
    # onde estender.
    srt = ('1\n00:00:15,608 --> 00:00:17,108\nAntes.\n\n'
           '2\n00:00:17,108 --> 00:00:19,651\nDentro de três dias, o faraó te reabilitará.\n\n'
           '3\n00:00:19,651 --> 00:00:21,151\nLembra-te de mim.\n')
    problemas, avisos, ajustado = pt.ajustar_legenda(srt, 30.0)
    assert len(problemas) == 1 and ajustado is None, (problemas, avisos)
    assert problemas[0].startswith('fala 2 com 44 caracteres ('), problemas
    assert '2 pedaços' in problemas[0] and 'a fala tem 2,543 s' in problemas[0], problemas
    assert 'não há espaço em volta' in problemas[0], problemas


def teste_dividir_fala_corta_entre_palavras_no_menor_numero_de_pedacos_preferindo_a_pontuacao():
    """FM3, a função pura: o menor número de pedaços de até 42; entre as
    partições com esse número, a mais equilibrada — e um corte depois de
    pontuação vale uns 20 caracteres de desequilíbrio a favor."""
    assert pt.dividir_fala('x' * 42) == ['x' * 42]
    assert pt.dividir_fala('O meu feixe se levantou, e os vossos se prostravam diante dele.') == \
        ['O meu feixe se levantou,', 'e os vossos se prostravam diante dele.']
    cepa = ('Em meu sonho, vi uma cepa diante de mim, e nessa cepa três varas; seus cachos '
            'deram uvas maduras.')
    assert len(cepa) == 97
    assert pt.dividir_fala(cepa) == ['Em meu sonho, vi uma cepa diante de mim,',
                                     'e nessa cepa três varas;', 'seus cachos deram uvas maduras.']
    # Sem pontuação perto: o corte mais equilibrado.
    assert pt.dividir_fala('Como poderia eu cometer um tão grande crime e pecar contra Deus?') == \
        ['Como poderia eu cometer um tão', 'grande crime e pecar contra Deus?']
    # A pontuação longe demais do meio perde para o equilíbrio.
    assert pt.dividir_fala('Ontem: José interpretou os sonhos de dois presos.') == \
        ['Ontem: José interpretou', 'os sonhos de dois presos.']
    # Mas perto o bastante, ganha.
    assert pt.dividir_fala('Manhã de Fé, todo dia de manhã no seu celular.') == \
        ['Manhã de Fé,', 'todo dia de manhã no seu celular.']
    assert pt.dividir_fala('No Egito, Potifar, chefe da guarda do faraó, comprou José.') == \
        ['No Egito, Potifar,', 'chefe da guarda do faraó, comprou José.']
    # Uma palavra maior que o máximo: não dá.
    assert pt.dividir_fala('Supercalifragilisticexpialidocioso' + 'x' * 20 + ' e fim.') is None
    for pedaco in pt.dividir_fala(cepa):
        assert len(pedaco) <= pt.MAXIMO_DE_CARACTERES_DA_FALA


def teste_repartir_duracao_proporcional_aos_caracteres_com_o_piso_de_1_5_s():
    """FM3: a duração dividida na proporção dos caracteres; o pedaço que
    ficaria abaixo de 1,5 s sobe para 1,5 s e o que falta sai dos outros,
    na proporção deles; a soma é exata; se o total não dá para todos, None."""
    assert pt.repartir_duracao(3000, [24, 38]) == [1500, 1500]
    assert pt.repartir_duracao(6000, [40, 24, 31]) == [2526, 1516, 1958]
    assert pt.repartir_duracao(4521, [34, 26, 33]) == [1521, 1500, 1500]
    assert pt.repartir_duracao(4000, [10, 30]) == [1500, 2500]
    assert pt.repartir_duracao(2999, [1, 1]) is None
    assert pt.repartir_duracao(1500, [42]) == [1500]


def teste_fala_longa_e_dividida_com_os_tempos_repartidos_e_sai_como_aviso():
    """FM3: a fala com mais de 42 caracteres é dividida em pedaços de até
    42, a duração repartida na proporção dos caracteres (cada pedaço com
    pelo menos 1,5 s), e a divisão sai como AVISO (fala, pedaços e tempos);
    o SRT ajustado traz os pedaços como falas seguidas, renumeradas. Fala
    curta demais para a divisão continua ERRO; a de 42 fica intacta."""
    longa = 'O meu feixe se levantou, e os vossos se prostravam diante dele.'
    assert len(longa) == 63
    srt = f'1\n00:00:01,000 --> 00:00:04,000\n{longa}\n'
    problemas, avisos, ajustado = pt.ajustar_legenda(srt, 10.0)
    assert problemas == [], problemas
    assert avisos == ['fala 1 com 63 caracteres dividida em 2: '
                      '00:00:01,000 --> 00:00:02,500 "O meu feixe se levantou," | '
                      '00:00:02,500 --> 00:00:04,000 "e os vossos se prostravam diante dele."'], avisos
    assert ajustado == ('1\n00:00:01,000 --> 00:00:02,500\nO meu feixe se levantou,\n\n'
                        '2\n00:00:02,500 --> 00:00:04,000\ne os vossos se prostravam diante dele.\n')
    # 97 caracteres em 6 s: 3 pedaços, os tempos encostados e a soma exata.
    cepa = ('Em meu sonho, vi uma cepa diante de mim, e nessa cepa três varas; seus cachos '
            'deram uvas maduras.')
    srt = f'1\n00:00:08,227 --> 00:00:14,227\n{cepa}\n'
    problemas, avisos, ajustado = pt.ajustar_legenda(srt, 20.0)
    assert problemas == [] and len(avisos) == 1 and 'dividida em 3' in avisos[0], (problemas, avisos)
    assert ajustado == ('1\n00:00:08,227 --> 00:00:10,753\nEm meu sonho, vi uma cepa diante de mim,\n\n'
                        '2\n00:00:10,753 --> 00:00:12,269\ne nessa cepa três varas;\n\n'
                        '3\n00:00:12,269 --> 00:00:14,227\nseus cachos deram uvas maduras.\n')
    # A divisão não cabe: 50 caracteres em 1,6 s (2 pedaços pedem 3 s) e
    # o vídeo acaba ali — sem folga para estender (FM4).
    cinquenta = 'Depois sonhou que o sol e a lua se curvavam a ele.'
    assert len(cinquenta) == 50
    srt = f'1\n00:00:01,000 --> 00:00:02,600\n{cinquenta}\n'
    problemas, avisos, ajustado = pt.ajustar_legenda(srt, 2.6)
    assert len(problemas) == 1 and avisos == [] and ajustado is None, (problemas, avisos)
    assert problemas[0].startswith('fala 1 com 50 caracteres (') and 'o máximo é 42' in problemas[0]
    assert '2 pedaços' in problemas[0] and '1,6 s' in problemas[0], problemas
    # 42 em ponto: intacta, sem aviso, nada a escrever de novo.
    assert pt.ajustar_legenda('1\n00:00:01,000 --> 00:00:02,600\n' + 'x' * 42 + '\n', 10.0) == \
        ([], [], None)
    # Uma palavra maior que 42: erro, dizendo por quê (nem a extensão ajuda).
    srt = '1\n00:00:01,000 --> 00:00:04,600\n' + 'x' * 43 + '\n'
    problemas = pt.ajustar_legenda(srt, 10.0)[0]
    assert len(problemas) == 1 and 'não dá para dividir' in problemas[0], problemas
    # A fala dividida e a intacta convivem: só a dividida muda, a numeração segue.
    srt = (f'1\n00:00:00,000 --> 00:00:01,500\nUm.\n\n'
           f'2\n00:00:01,500 --> 00:00:04,500\n{longa}\n\n'
           f'3\n00:00:04,500 --> 00:00:06,000\nTrês.\n')
    problemas, avisos, ajustado = pt.ajustar_legenda(srt, 10.0)
    assert problemas == [] and len(avisos) == 1
    assert ajustado == ('1\n00:00:00,000 --> 00:00:01,500\nUm.\n\n'
                        '2\n00:00:01,500 --> 00:00:03,000\nO meu feixe se levantou,\n\n'
                        '3\n00:00:03,000 --> 00:00:04,500\ne os vossos se prostravam diante dele.\n\n'
                        '4\n00:00:04,500 --> 00:00:06,000\nTrês.\n')


def teste_simular_escreve_a_legenda_dividida_e_a_da_entrega_nao_muda():
    """FM3/FM4: o SRT escrito em novela/ é o ajustado (dividido e
    estendido), sem BOM e com LF; o da entrega fica como veio; o aviso sai
    na conferência e no resumo. Uma legenda que não precisou de ajuste é
    copiada byte a byte, como antes."""
    longa = 'O meu feixe se levantou, e os vossos se prostravam diante dele.'
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_valida(tmp)
        # O capítulo 1 com 5 s (duracaoS = 4 cabe na folga): a fala 1 curta,
        # colada na 2 (só dá para estender para trás), e a 2 longa com 3,3 s.
        m = midia_sintetica()
        shutil.copyfile(m['cinco_catolico'], pasta / '01-catolico.mp4')
        shutil.copyfile(m['cinco'], pasta / '01-evangelico.mp4')
        original = ('﻿1\r\n00:00:00,200 --> 00:00:01,600\r\nNo princípio.\r\n\r\n'
                    f'2\r\n00:00:01,600 --> 00:00:04,900\r\n{longa}\r\n')
        (pasta / '01.srt').write_bytes(original.encode('utf-8'))
        midia = Path(tmp) / 'midia'
        codigo, saida = publicar(pasta, midia)
        assert codigo == 0, saida
        assert (midia / 'novela' / 't1c1.srt').read_bytes() == (
            '1\n00:00:00,100 --> 00:00:01,600\nNo princípio.\n\n'
            '2\n00:00:01,600 --> 00:00:03,100\nO meu feixe se levantou,\n\n'
            '3\n00:00:03,100 --> 00:00:04,900\ne os vossos se prostravam diante dele.\n').encode('utf-8')
        assert (pasta / '01.srt').read_bytes() == original.encode('utf-8'), 'a entrega não muda'
        resumo = saida.split('== resumo')[1]
        assert 'cap. 1 (01.srt): fala 1 durava 1,4 s: estendida para 1,5 s' in resumo, resumo
        assert 'cap. 1 (01.srt): fala 2 com 63 caracteres dividida em 2' in resumo, resumo
        assert 'legenda: sim' in resumo
        # E a legenda que já estava na régua: cópia exata (sem o BOM).
        (pasta / '01.srt').write_bytes(b'\xef\xbb\xbf' + SRT_VALIDO.encode('utf-8'))
        codigo, saida = publicar(pasta, Path(tmp) / 'midia2')
        assert codigo == 0 and 'aviso' not in saida.split('== resumo')[1], saida
        assert (Path(tmp) / 'midia2' / 'novela' / 't1c1.srt').read_bytes() == SRT_VALIDO.encode('utf-8')


def teste_linha_em_branco_antes_da_primeira_fala():
    """R8-L: a recusa diz onde está a linha (não "depois da fala 0")."""
    problemas = pt.conferir_legenda(chr(10) + SRT_VALIDO, 4.0)
    assert len(problemas) == 1, problemas
    assert problemas[0].startswith('linha em branco antes da primeira fala'), problemas
    assert 'fala 0' not in problemas[0]


def teste_recusa_legenda_que_o_app_nao_le_inteira():
    """O parser do app (video_player) para no primeiro bloco com menos de
    três linhas — uma linha em branco a mais no meio basta —, não abre a
    legenda cujo bloco não começa por número e pula a fala com o tempo fora
    do formato. E a fala não pode passar do fim do vídeo nem sobrepor a
    anterior."""
    with tempfile.TemporaryDirectory() as tmp:
        texto = ('1\n00:00:00,200 --> 00:00:01,800\nUm.\n\n\n'
                 '2\n00:00:01,800 --> 00:00:03,600\nDois.\n\n'
                 'três\n00:00:03,600 --> 00:00:05,600\nTrês.\n\n'
                 '4\n0:00:05,600 --> 00:00:07,600\nQuatro.\n\n'
                 '5\n00:00:01,000 --> 00:00:03,500\nCinco.\n')
        pasta = _com_legenda(tmp, texto)
        deve_recusar(pasta, Path(tmp) / 'midia', 'linha em branco', 'não começa por número',
                     'depois do fim do vídeo', 'formato', 'antes do fim da fala anterior')


def teste_recusa_data_que_pula_um_dia_e_data_que_nao_existe():
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_valida(tmp, capitulos=3, inicio='2026-11-28')
        editar_temporada(pasta, lambda t: t['capitulos'][1].update(data='2026-11-30'))
        deve_recusar(pasta, Path(tmp) / 'midia', 'cap. 2', '2026-11-30', '2026-11-29')
        editar_temporada(pasta, lambda t: t['capitulos'][2].update(data='2026-11-31'))
        deve_recusar(pasta, Path(tmp) / 'midia', '2026-11-31')


def teste_recusa_id_e_numeracao_fora_do_formato():
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_valida(tmp)

        def mudar(t):
            t['id'] = 'jose-do-egito'
            t['capitulos'][1]['n'] = 3
            t['capitulos'][0]['duracaoS'] = 4.0
        editar_temporada(pasta, mudar)
        deve_recusar(pasta, Path(tmp) / 'midia', 'jose-do-egito', 'n=3', 'duracaoS')


def teste_recusa_textos_fora_da_medida():
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_valida(tmp)

        def mudar(t):
            c1, c2 = t['capitulos']
            c1['versiculo'] = 'v' * 181
            c1['reflexao'] = 'Curta demais para a medida.'
            c1['oracao'] = 'Senhor, cuida de nós.'
            c2['referenciaBiblica'] = 'Gênesis 37'
            c2['reflexao'] = REFLEXAO.replace('esperava.', 'esperava — e esperava — e esperava —')
        editar_temporada(pasta, mudar)
        deve_recusar(pasta, Path(tmp) / 'midia', '181 caracteres', '5 palavras', 'Amém.',
                     'Gênesis 37', '3 travessões')


def teste_reflexao_e_versiculo_medidos_no_texto_aparado():
    """R8-C: o app apara o texto (Capitulo.fromJson) e o lint mede o texto
    aparado — espaço nas pontas não é palavra nem caractere."""
    trinta_e_oito = ' '.join(['palavra'] * 38)
    assert pt.contar_palavras(trinta_e_oito) == 38
    assert pt.contar_palavras(' ' + trinta_e_oito + ' ') == 38
    assert pt.contar_palavras(chr(10) + '  ' + trinta_e_oito + chr(9) + ' ') == 38
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_valida(tmp)

        def mudar(t):
            t['capitulos'][0]['reflexao'] = ' ' + trinta_e_oito + ' '
            t['capitulos'][1]['versiculo'] = '  ' + 'v' * 180 + ' '   # 180 aparado: passa
        editar_temporada(pasta, mudar)
        saida = deve_recusar(pasta, Path(tmp) / 'midia', 'cap. 1', '38 palavras')
        assert '1 problema(s)' in saida, saida


def teste_recusa_arquivo_que_falta_e_arquivo_que_sobra():
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_valida(tmp)
        (pasta / '02-evangelico.mp4').unlink()
        (pasta / '02.webp').unlink()
        shutil.copyfile(pasta / '01-catolico.mp4', pasta / '03-catolico.mp4')
        deve_recusar(pasta, Path(tmp) / 'midia', '02-evangelico.mp4', '02.webp',
                     '03-catolico.mp4')


def entrega_de_uma_versao(tmp, versao='catolico', capitulos=2, id_='t2', inicio='2026-12-17',
                          nome='entrega-uma-versao'):
    """Uma entrega com "versoes": [versao] — só NN-<versao>.mp4 (Ruling 23:
    nas novelas, um vídeo serve às duas tradições)."""
    pasta = entrega_valida(tmp, capitulos=capitulos, inicio=inicio, id_=id_, nome=nome)
    editar_temporada(pasta, lambda t: t.update(versoes=[versao]))
    outra = 'evangelico' if versao == 'catolico' else 'catolico'
    for n in range(1, capitulos + 1):
        (pasta / f'{n:02d}-{outra}.mp4').unlink()
    return pasta


def teste_entrega_de_uma_versao_publica_um_video_por_capitulo_que_serve_as_duas_tradicoes():
    """FM5 (Ruling 23): com "versoes": ["catolico"], a entrega traz só
    NN-catolico.mp4; sobe um vídeo por capítulo, conferido como qualquer
    outro; e o novela/<t>.json escreve as DUAS tradições apontando para o
    MESMO arquivo (mesmos bytes e sha256). A voz dos cartões continua nas
    duas tradições. Sem "versoes", tudo como antes."""
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_de_uma_versao(tmp)
        midia = Path(tmp) / 'midia'
        codigo, saida = publicar(pasta, midia)
        assert codigo == 0, saida
        t2 = json.loads((midia / 'novela' / 't2.json').read_text(encoding='utf-8'))
        for c in t2['capitulos']:
            nn = f'{c["n"]:02d}'
            fonte = pasta / f'{nn}-catolico.mp4'
            esperado = {'arquivo': f'video/t2/{nn}-catolico.mp4', 'bytes': fonte.stat().st_size,
                        'sha256': sha256_de(fonte)}
            assert c['video'] == {'catolico': esperado, 'evangelico': esperado}, c['video']
        resumo = saida.split('== resumo')[1]
        assert 'novo: 2, já estava: 0' in resumo and 'video/t2/01-catolico.mp4' in resumo, resumo
        assert 'evangelico.mp4' not in resumo, 'nenhum vídeo evangélico a subir'
        assert 'um vídeo por capítulo serve às duas tradições' in resumo, resumo
        # Republicar: nada sobe; o vídeo trocado é recusado e, com a opção,
        # a chave versionada vale para as duas tradições.
        codigo, saida = publicar(pasta, midia)
        assert codigo == 0 and 'novo: 0, já estava: 2' in saida, saida
        shutil.copyfile(midia_sintetica()['outro'], pasta / '01-catolico.mp4')
        deve_recusar(pasta, midia, 'video/t2/01-catolico.mp4 (cap. 1, t2c1, 2026-12-17)',
                     '--substituir-videos')
        assert publicar(pasta, midia, '--substituir-videos')[0] == 0
        t2 = json.loads((midia / 'novela' / 't2.json').read_text(encoding='utf-8'))
        sha = sha256_de(pasta / '01-catolico.mp4')
        for tradicao in ('catolico', 'evangelico'):
            assert t2['capitulos'][0]['video'][tradicao]['arquivo'] == f'video/t2/01-catolico-{sha[:8]}.mp4'
    # A versão evangélica sozinha também serve.
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_de_uma_versao(tmp, versao='evangelico', capitulos=1)
        codigo, saida = publicar(pasta, Path(tmp) / 'midia')
        assert codigo == 0, saida
        t2 = json.loads((Path(tmp) / 'midia' / 'novela' / 't2.json').read_text(encoding='utf-8'))
        video = t2['capitulos'][0]['video']
        assert video['catolico'] == video['evangelico']
        assert video['catolico']['arquivo'] == 'video/t2/01-evangelico.mp4'
    # O caminho real, com dublês: um envio e um HEAD público por capítulo; a
    # voz dos cartões nas duas tradições.
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        midia = dubles.midia()
        pasta = entrega_de_uma_versao(tmp)
        codigo, saida = dubles.publicar(pasta, midia, '--motor', 'microsoft')
        assert codigo == 0, saida
        assert [k for k, _ in dubles.cliente.envios] == ['video/t2/01-catolico.mp4',
                                                          'video/t2/02-catolico.mp4']
        assert len(dubles.urls) == 2 and all(u.endswith('-catolico.mp4') for u in dubles.urls)
        narrar = next(cmd for cmd, _ in dubles.comandos if cmd[1].endswith('narrar.py'))
        assert '--tradicao' not in narrar and 't2c1,t2c2' in narrar, narrar
        for tradicao in ('catolico', 'evangelico'):
            assert (midia / 'narracao' / tradicao / 't2c1.m4a').exists(), tradicao
    # "versoes" com as duas, explícito: igual a sem "versoes" — e o R8-J vale.
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_valida(tmp)
        editar_temporada(pasta, lambda t: t.update(versoes=['evangelico', 'catolico']))
        assert publicar(pasta, Path(tmp) / 'midia')[0] == 0
        shutil.copyfile(pasta / '02-catolico.mp4', pasta / '02-evangelico.mp4')
        deve_recusar(pasta, Path(tmp) / 'midia2', 'mesmo sha256', 'entrega trocada')


def teste_entrega_de_uma_versao_recusa_o_video_da_outra_sobrando():
    """FM5: com "versoes": ["catolico"], um NN-evangelico.mp4 na pasta é
    recusado — não se publica um vídeo por engano, nem se ignora um que o
    chat mandou: ou entra em "versoes", ou sai da pasta. E, só com uma
    versão, o católico igual ao evangélico (R8-J) não tem como valer."""
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_de_uma_versao(tmp)
        shutil.copyfile(pasta / '02-catolico.mp4', pasta / '02-evangelico.mp4')
        saida = deve_recusar(pasta, Path(tmp) / 'midia', 'cap. 2', '02-evangelico.mp4', 'sobra',
                             'versoes')
        assert '1 problema(s)' in saida and 'mesmo sha256' not in saida, saida


def teste_versoes_invalida_recusa():
    """FM5: "versoes" tem de ser uma lista não vazia de "catolico" e/ou
    "evangelico", sem repetição; ausente = as duas."""
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_valida(tmp)
        for ruim in ([], ['catolico', 'catolico'], ['bispo'], 'catolico', [1], [None]):
            editar_temporada(pasta, lambda t, ruim=ruim: t.update(versoes=ruim))
            saida = deve_recusar(pasta, Path(tmp) / 'midia', 'versoes')
            assert '1 problema(s)' in saida, (ruim, saida)
        editar_temporada(pasta, lambda t: t.pop('versoes'))
        assert publicar(pasta, Path(tmp) / 'midia')[0] == 0


def teste_recusa_sobreposicao_com_temporada_existente():
    with tempfile.TemporaryDirectory() as tmp:
        midia = Path(tmp) / 'midia'
        (midia / 'novela').mkdir(parents=True)
        (midia / 'novela' / 'temporadas.json').write_text(json.dumps({
            'versao': 1, 'videos': BASE, 'temporadas': [
                {'id': 't2', 'titulo': 'Outra', 'inicio': '2026-11-11', 'fim': '2026-11-17',
                 'capitulos': 7, 'arquivo': 'novela/t2.json'}]}), encoding='utf-8')
        pasta = entrega_valida(tmp)  # t1, 10 e 11/11
        deve_recusar(pasta, midia, 'sobrepõem', 't2')
        # Começando no dia seguinte ao fim da t2, passa.
        editar_temporada(pasta, lambda t: (t.update(inicio='2026-11-18'),
                                           t['capitulos'][0].update(data='2026-11-18'),
                                           t['capitulos'][1].update(data='2026-11-19')))
        assert publicar(pasta, midia)[0] == 0


def _resumo(id_, inicio, fim, capitulos):
    return {'id': id_, 'titulo': id_, 'inicio': inicio, 'fim': fim, 'capitulos': capitulos,
            'arquivo': f'novela/{id_}.json'}


def teste_indice_final_inteiro_conferido_antes_de_escrever():
    """R8-E: o app recusa o índice INTEIRO (IndiceDeTemporadas.fromJson) —
    a lista final, com as que já estavam, é conferida antes de qualquer
    escrita, não só a temporada nova contra as outras."""
    with tempfile.TemporaryDirectory() as tmp:
        midia = Path(tmp) / 'midia'
        (midia / 'novela').mkdir(parents=True)

        def indice(*temporadas):
            (midia / 'novela' / 'temporadas.json').write_text(json.dumps({
                'versao': 1, 'videos': BASE, 'temporadas': list(temporadas)}), encoding='utf-8')

        pasta = entrega_valida(tmp)   # t1, 10 e 11/11: não toca nenhuma das outras
        # Duas que já estavam se sobrepõem entre si.
        indice(_resumo('t2', '2026-12-01', '2026-12-07', 7),
               _resumo('t3', '2026-12-07', '2026-12-13', 7))
        deve_recusar(pasta, midia, 'sobrepõem', 't2 (2026-12-01 a 2026-12-07)',
                     't3 (2026-12-07 a 2026-12-13)')
        # O mesmo id duas vezes (em datas que não se tocam).
        indice(_resumo('t2', '2026-12-01', '2026-12-07', 7),
               _resumo('t2', '2026-12-20', '2026-12-26', 7))
        deve_recusar(pasta, midia, 'o id t2 aparece 2 vezes')
        # Arrumado, passa — e a temporada nova fica entre as outras, em ordem.
        indice(_resumo('t2', '2026-12-01', '2026-12-07', 7),
               _resumo('t0', '2026-10-21', '2026-10-22', 2))
        assert publicar(pasta, midia)[0] == 0
        final = json.loads((midia / 'novela' / 'temporadas.json').read_text(encoding='utf-8'))
        assert [t['id'] for t in final['temporadas']] == ['t0', 't1', 't2']


def teste_conferir_indice_tem_as_regras_do_app():
    """A função pura: cada regra do IndiceDeTemporadas.fromJson, listada."""
    ok = {'versao': 1, 'videos': BASE, 'temporadas': [
        _resumo('t1', '2026-11-10', '2026-11-16', 7), _resumo('t2', '2026-11-17', '2026-11-23', 7)]}
    assert pt.conferir_indice(ok) == []
    errado = json.loads(json.dumps(ok))
    errado['videos'] = 'https://videos.exemplo.invalid/novela'
    errado['temporadas'][0]['fim'] = '2026-11-17'          # 7 capítulos: o fim é dia 16
    errado['temporadas'][1]['arquivo'] = 'novela/outra.json'
    problemas = pt.conferir_indice(errado)
    assert len(problemas) == 4, problemas
    for trecho in ('termina em /', 't1 termina em 2026-11-17', '2026-11-16', 'novela/t2.json',
                   'sobrepõem'):
        assert any(trecho in p for p in problemas), (trecho, problemas)


def teste_simular_recusa_o_repositorio_real_e_sem_midia():
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_valida(tmp)
        # Um "repositório real" de mentira: um padrão deste teste nunca é o real.
        real = Path(tmp) / 'midia-real'
        real.mkdir()
        padrao = pt.MIDIA_PADRAO
        pt.MIDIA_PADRAO = real
        try:
            for argv, trecho in (([str(pasta), '--simular'], '--midia'),
                                 ([str(pasta), '--simular', '--midia', str(real)], 'repositório real'),
                                 ([str(pasta), '--simular', '--midia', str(real / 'novela')],
                                  'repositório real')):
                try:
                    pt.main(argv + ['--videos-base', BASE])
                except SystemExit as e:
                    assert e.code != 0 and trecho in str(e.code), str(e.code)
                else:
                    raise AssertionError(f'deveria ter recusado {argv}')
        finally:
            pt.MIDIA_PADRAO = padrao
        assert not any(real.iterdir()), 'nada escrito no "real"'
    # E o padrão de verdade é este repositório.
    assert pt.MIDIA_PADRAO == Path(pt.__file__).resolve().parents[1]
    try:
        pt.conferir_raiz_da_simulacao(str(pt.MIDIA_PADRAO))
    except SystemExit as e:
        assert 'repositório real' in str(e.code)
    else:
        raise AssertionError('deveria ter recusado o repositório real')


def teste_simular_recusa_qualquer_repositorio_git_e_o_repositorio_do_app():
    """R8-G: rodando o script de uma CÓPIA, o "repositório real" dele é a
    cópia — a trava tem de reconhecer qualquer pasta com .git (ela ou uma
    acima dela; num worktree o .git é um arquivo) e o repositório do app,
    antes de qualquer escrita."""
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_valida(tmp)
        repo = Path(tmp) / 'outro-repo'
        (repo / '.git').mkdir(parents=True)
        worktree = Path(tmp) / 'worktree'
        worktree.mkdir()
        (worktree / '.git').write_text('gitdir: ../outro-repo/.git/worktrees/x', encoding='utf-8')
        app = Path(tmp) / 'app-do-gregory'
        app.mkdir()
        recusas = ((repo, '.git'), (repo / 'novela', '.git'), (worktree, '.git'),
                   (app, 'repositório do app'), (app / 'build' / 'midia', 'repositório do app'))
        antes = sorted(p.relative_to(tmp).as_posix() for p in Path(tmp).rglob('*'))
        real = pt.REPOSITORIO_DO_APP
        pt.REPOSITORIO_DO_APP = app
        try:
            for midia, trecho in recusas:
                try:
                    publicar(pasta, midia)
                except SystemExit as e:
                    assert e.code != 0 and trecho in str(e.code), (midia, str(e.code))
                else:
                    raise AssertionError(f'deveria ter recusado {midia}')
            # O --app apontado também é o repositório do app.
            outro_app = Path(tmp) / 'outro-app'
            try:
                publicar(pasta, outro_app, '--app', str(outro_app))
            except SystemExit as e:
                assert 'repositório do app' in str(e.code), str(e.code)
            else:
                raise AssertionError('deveria ter recusado --midia igual a --app')
        finally:
            pt.REPOSITORIO_DO_APP = real
        assert sorted(p.relative_to(tmp).as_posix() for p in Path(tmp).rglob('*')) == antes, \
            'nada escrito'
    # O padrão de verdade é o app do Gregory, onde quer que o script esteja.
    assert pt.REPOSITORIO_DO_APP == Path('C:/Users/robot/dev/manha-de-fe-app')


# ---------------------------------------------------------------------------
# O caminho real, com dublês: R2, voz, manifesto e lint
# ---------------------------------------------------------------------------

class ClienteFalso:
    """O mínimo do cliente S3 que a ferramenta usa: head_object e upload_file."""

    class NaoExiste(Exception):
        response = {'Error': {'Code': '404'}}

    def __init__(self, existentes=None):
        self.objetos = dict(existentes or {})  # chave -> (bytes, sha256)
        self.envios = []
        self.apagados = []
        self.consultas = []                    # as chaves de cada HEAD

    def head_object(self, Bucket, Key):  # noqa: N803 (o nome é o do boto3)
        assert Bucket == 'manhadefe-video', Bucket
        self.consultas.append(Key)
        if Key not in self.objetos:
            raise self.NaoExiste()
        tamanho, sha = self.objetos[Key]
        return {'ContentLength': tamanho, 'Metadata': {} if sha is None else {'sha256': sha}}

    # A ferramenta nunca apaga no R2 (R8-B): se apagasse, o teste veria aqui.
    def delete_object(self, Bucket, Key):  # noqa: N803
        self.apagados.append(Key)
        self.objetos.pop(Key, None)

    def delete_objects(self, Bucket, Delete):  # noqa: N803
        for objeto in Delete.get('Objects', []):
            self.delete_object(Bucket, objeto['Key'])

    def upload_file(self, Filename, Bucket, Key, ExtraArgs=None):  # noqa: N803
        assert Bucket == 'manhadefe-video', Bucket
        self.envios.append((Key, ExtraArgs))
        self.objetos[Key] = (Path(Filename).stat().st_size, ExtraArgs['Metadata']['sha256'])


class ClienteQueFalha(ClienteFalso):
    """Lança `erro` na primeira chamada de `metodo` feita depois de
    `depois_de` envios bem-sucedidos (0: logo a primeira). No envio, como o
    boto3 de verdade (S3Transfer.upload_file): o ClientError sai embrulhado
    num S3UploadFailedError com o caminho local e a chave na mensagem, e o
    ClientError no __context__."""

    def __init__(self, metodo, erro, depois_de=0):
        super().__init__()
        self.metodo, self.erro, self.depois_de = metodo, erro, depois_de

    def _talvez_falhe(self, metodo):
        if metodo == self.metodo and len(self.envios) >= self.depois_de:
            raise self.erro

    def head_object(self, Bucket, Key):  # noqa: N803
        self._talvez_falhe('head_object')
        return super().head_object(Bucket, Key)

    def upload_file(self, Filename, Bucket, Key, ExtraArgs=None):  # noqa: N803
        from boto3.exceptions import S3UploadFailedError
        from botocore.exceptions import ClientError
        try:
            self._talvez_falhe('upload_file')
        except ClientError as e:
            raise S3UploadFailedError(f'Failed to upload {Filename} to {Bucket}/{Key}: {e}')
        return super().upload_file(Filename, Bucket, Key, ExtraArgs)


class ClienteQueAparece(ClienteFalso):
    """A chave `alvo` aparece no balde, com outro conteúdo, entre o plano e o
    envio (outra publicação ao mesmo tempo): o 1º HEAD dela (o do plano) não
    a vê; o 2º (o de logo antes do envio), sim."""

    def __init__(self, alvo):
        super().__init__()
        self.alvo, self.olhadas = alvo, 0

    def head_object(self, Bucket, Key):  # noqa: N803
        if Key == self.alvo:
            self.olhadas += 1
            if self.olhadas == 2:
                self.objetos[Key] = (123, 'c' * 64)
        return super().head_object(Bucket, Key)


class ClienteQueCorrompe(ClienteFalso):
    """Depois do envio, o R2 mostra outro sha256 (o objeto não é o enviado)."""

    def upload_file(self, Filename, Bucket, Key, ExtraArgs=None):  # noqa: N803
        super().upload_file(Filename, Bucket, Key, ExtraArgs)
        self.objetos[Key] = (self.objetos[Key][0], 'd' * 64)


def teste_planejar_videos_escolhe_a_chave_sem_nunca_sobrescrever():
    """R8-B, a função pura: (1) a chave do JSON publicado, se o objeto lá é
    este; (2) a fixa — ausente: novo; igual: já estava; (3) a fixa com outro
    conteúdo: trocado — sem a opção, recusa (chave, capítulo e data); com
    ela, a chave versionada ...-<sha8>.mp4 (lá com este conteúdo: reusa; com
    outro: problema)."""
    with tempfile.TemporaryDirectory() as tmp:
        entrega, problemas = pt.conferir_entrega(entrega_valida(tmp))
        assert problemas == []
        c1, e1, c2, e2 = pt.videos_da_entrega(entrega)
        r2 = {'video/t1/01-catolico.mp4': (c1.bytes, 'a' * 64),        # outro conteúdo
              'video/t1/01-evangelico.mp4': (e1.bytes, e1.sha256),     # este
              # 02-catolico: ausente
              'video/t1/02-evangelico.mp4': (e2.bytes, None)}          # sem o sha256: outro

        def planejar(publicados=None, substituir=False):
            videos = pt.videos_da_entrega(entrega)
            problemas, recusas = pt.planejar_videos(entrega, videos, publicados or {}, r2.get,
                                                    substituir, prefixo='teste/midia/')
            return videos, problemas, recusas

        videos, problemas, recusas = planejar()
        assert problemas == [], problemas
        assert recusas == ['teste/midia/video/t1/01-catolico.mp4 (cap. 1, t1c1, 2026-11-10)',
                           'teste/midia/video/t1/02-evangelico.mp4 (cap. 2, t1c2, 2026-11-11)'], recusas
        videos, problemas, recusas = planejar(substituir=True)
        assert problemas == recusas == []
        assert [(v.chave, v.estado, v.sobe) for v in videos] == [
            (f'video/t1/01-catolico-{c1.sha256[:8]}.mp4', pt.TROCADO, True),
            ('video/t1/01-evangelico.mp4', pt.JA_ESTAVA, False),
            ('video/t1/02-catolico.mp4', pt.NOVO, True),
            (f'video/t1/02-evangelico-{e2.sha256[:8]}.mp4', pt.TROCADO, True)]
        assert videos[0].velha == 'video/t1/01-catolico.mp4'
        assert re.fullmatch(r'video/t1/01-catolico-[0-9a-f]{8}\.mp4', videos[0].chave)
        # A versionada já lá: com este conteúdo, reusa (não sobe); com outro, problema.
        r2[f'video/t1/01-catolico-{c1.sha256[:8]}.mp4'] = (c1.bytes, c1.sha256)
        r2[f'video/t1/02-evangelico-{e2.sha256[:8]}.mp4'] = (e2.bytes, 'b' * 64)
        videos, problemas, recusas = planejar(substituir=True)
        assert (videos[0].estado, videos[0].sobe) == (pt.TROCADO, False)
        assert len(problemas) == 1 and f'02-evangelico-{e2.sha256[:8]}.mp4' in problemas[0], problemas
        # A chave que o JSON publicado dá, com este conteúdo: já estava — sem a opção.
        publicados = {(1, 'catolico'): {'arquivo': f'video/t1/01-catolico-{c1.sha256[:8]}.mp4',
                                        'bytes': c1.bytes, 'sha256': c1.sha256}}
        videos, problemas, recusas = planejar(publicados)
        assert (videos[0].chave, videos[0].estado, videos[0].sobe) == \
            (f'video/t1/01-catolico-{c1.sha256[:8]}.mp4', pt.JA_ESTAVA, False)
        assert recusas == ['teste/midia/video/t1/02-evangelico.mp4 (cap. 2, t1c2, 2026-11-11)']


def teste_republicar_video_trocado_sem_a_opcao_recusa_antes_de_subir_ou_escrever():
    """R8-B: o vídeo no ar com outro sha256 nunca é sobrescrito. Sem
    --substituir-videos, a publicação lista chave, capítulo e data e sai com
    1 — nada sobe, nada é escrito, nada roda."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        midia = dubles.midia()
        pasta = entrega_valida(tmp)
        dubles.cliente.objetos['video/t1/02-catolico.mp4'] = (123, 'a' * 64)
        objetos, antes = dict(dubles.cliente.objetos), _arvore(midia)
        codigo, saida = dubles.publicar(pasta, midia, '--sem-voz')
        assert codigo == 1, saida
        assert 'video/t1/02-catolico.mp4 (cap. 2, t1c2, 2026-11-11)' in saida, saida
        assert '--substituir-videos' in saida
        assert dubles.cliente.envios == [] and dubles.cliente.objetos == objetos
        assert _arvore(midia) == antes and dubles.comandos == []


def teste_com_substituir_videos_sobe_na_chave_versionada_e_o_velho_fica_intocado():
    """R8-B: com a opção, o vídeo trocado sobe em video/<t>/<nn>-<tradicao>-
    <sha8>.mp4 e o JSON aponta para ela; o objeto velho fica intocado (o
    aparelho com o JSON velho baixa o velho; com o novo, o novo). O resumo
    separa novo, já estava e trocado. Publicar de novo, sem a opção, reusa
    a chave que o JSON publicado já dá. Nada é apagado no R2, nunca."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        midia = dubles.midia()
        pasta = entrega_valida(tmp)
        velho = (123, 'a' * 64)
        dubles.cliente.objetos['teste/midia/video/t1/02-catolico.mp4'] = velho
        extra = ('--sem-voz', '--r2-prefixo', 'teste/midia/')
        codigo, saida = dubles.publicar(pasta, midia, *extra, '--substituir-videos')
        assert codigo == 0, saida
        sha = sha256_de(pasta / '02-catolico.mp4')
        nova = f'video/t1/02-catolico-{sha[:8]}.mp4'
        assert [k for k, _ in dubles.cliente.envios] == [
            'teste/midia/video/t1/01-catolico.mp4', 'teste/midia/video/t1/01-evangelico.mp4',
            'teste/midia/' + nova, 'teste/midia/video/t1/02-evangelico.mp4']
        assert dubles.cliente.objetos['teste/midia/video/t1/02-catolico.mp4'] == velho
        assert dubles.cliente.apagados == []
        t1 = json.loads((midia / 'novela' / 't1.json').read_text(encoding='utf-8'))
        assert t1['capitulos'][1]['video']['catolico'] == {
            'arquivo': nova, 'bytes': (pasta / '02-catolico.mp4').stat().st_size, 'sha256': sha}
        assert t1['capitulos'][0]['video']['catolico']['arquivo'] == 'video/t1/01-catolico.mp4'
        assert 'novo: 3, já estava: 0, trocado (chave nova): 1' in saida, saida
        assert f'teste/midia/{nova}' in saida and 'intocado' in saida
        # De novo, sem a opção: o JSON publicado já dá a chave nova, com este
        # conteúdo — já estava; nada sobe.
        enviados = len(dubles.cliente.envios)
        codigo, saida = dubles.publicar(pasta, midia, *extra)
        assert codigo == 0, saida
        assert len(dubles.cliente.envios) == enviados
        assert 'novo: 0, já estava: 4, trocado (chave nova): 0' in saida, saida
        t1 = json.loads((midia / 'novela' / 't1.json').read_text(encoding='utf-8'))
        assert t1['capitulos'][1]['video']['catolico']['arquivo'] == nova
        assert dubles.cliente.apagados == []
    # E o código nem tem como apagar no R2.
    fonte = Path(pt.__file__).read_text(encoding='utf-8')
    assert 'delete_object' not in fonte and 'delete_objects' not in fonte


def teste_url_publica_confere_cada_video_antes_de_escrever():
    """R8-D: depois de subir — e também para o que já estava —, um HEAD na
    URL PÚBLICA <base><chave> (a que o app vai pedir) confere o
    Content-Length = bytes. A base que não serve o objeto para antes de
    escrever os JSONs locais; o erro de rede sai limpo."""
    extra = ('--sem-voz', '--r2-prefixo', 'teste/midia/')
    base = 'https://pub-exemplo123.r2.dev/teste/midia/'
    esperadas = [f'{base}video/t1/{nn}-{t}.mp4' for nn in ('01', '02')
                 for t in ('catolico', 'evangelico')]
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        midia = dubles.midia()
        pasta = entrega_valida(tmp)
        codigo, saida = dubles.publicar(pasta, midia, *extra)
        assert codigo == 0, saida
        assert dubles.urls == esperadas, dubles.urls
        # De novo: tudo já estava, e o HEAD público confere do mesmo jeito.
        dubles.urls.clear()
        codigo, saida = dubles.publicar(pasta, midia, *extra)
        assert codigo == 0 and 'já estava: 4' in saida, saida
        assert dubles.urls == esperadas, dubles.urls
    from urllib.error import URLError
    falhas = (({'teste/midia/video/t1/02-evangelico.mp4': 99}, '02-evangelico.mp4'),
              (URLError(f'sem rota para {ENDPOINT}'), 'URLError'))
    for publico, trecho in falhas:
        with tempfile.TemporaryDirectory() as tmp:
            dubles = Dubles(tmp)
            dubles.publico = publico
            midia = dubles.midia()
            pasta = entrega_valida(tmp)
            antes = _arvore(midia)
            codigo, saida = dubles.publicar(pasta, midia, *extra)
            assert codigo == 1, saida
            assert trecho in saida and 'URL pública' in saida, saida
            nada_da_conta_em(saida)
            assert _arvore(midia) == antes, 'nada escrito'
            assert dubles.comandos == []
    # Uma base que não é a do balde (o objeto não está onde o app vai
    # pedir): 404, nada escrito.
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        midia = dubles.midia()
        codigo, saida = dubles.publicar(entrega_valida(tmp), midia, '--sem-voz',
                                        '--videos-base', 'https://outro.exemplo.invalid/outra-pasta/')
        assert codigo == 1 and 'HTTPError: HTTP Error 404' in saida, saida
        assert 'https://outro.exemplo.invalid/outra-pasta/video/t1/01-catolico.mp4' in saida
        assert not (midia / 'novela').exists()


def teste_consultar_url_publica_faz_head_e_le_o_content_length():
    """O HEAD de verdade, com o urlopen trocado por um dublê (nenhum socket):
    método HEAD na URL pedida, com tempo-limite; o Content-Length vira int;
    sem ele, None."""
    pedidos = []

    class Resposta:
        def __init__(self, headers):
            self.headers = headers

        def __enter__(self):
            return self

        def __exit__(self, *_):
            return False

    def urlopen(pedido, timeout=None):
        pedidos.append((pedido.full_url, pedido.get_method(), timeout))
        return Resposta({'Content-Length': '250865'} if 'com' in pedido.full_url else {})

    real = pt.urllib.request.urlopen
    pt.urllib.request.urlopen = urlopen
    try:
        assert pt.consultar_url_publica('https://x.invalid/com.mp4') == 250865
        assert pt.consultar_url_publica('https://x.invalid/sem.mp4') is None
    finally:
        pt.urllib.request.urlopen = real
    assert pedidos == [('https://x.invalid/com.mp4', 'HEAD', 20),
                       ('https://x.invalid/sem.mp4', 'HEAD', 20)], pedidos


def teste_simular_nao_faz_head_na_url_publica():
    def nunca(url):
        raise AssertionError(f'a simulação fez HEAD em {url}')
    real = pt.consultar_url_publica
    pt.consultar_url_publica = nunca
    try:
        with tempfile.TemporaryDirectory() as tmp:
            codigo, saida = publicar(entrega_valida(tmp), Path(tmp) / 'midia')
            assert codigo == 0, saida
    finally:
        pt.consultar_url_publica = real


def teste_base_de_producao_recusa_teste_e_avisa_r2_dev():
    """R8-D: sem --r2-prefixo (produção), a base com "teste/" é recusada; a
    *.r2.dev só avisa — hoje ela ainda é a base real, até o DNS ir para a
    Cloudflare. Com prefixo (ensaio), nenhuma das duas."""
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_valida(tmp)
        deve_recusar(pasta, Path(tmp) / 'm1', 'teste/', 'produção',
                     extra=('--videos-base', 'https://pub-x.r2.dev/teste/midia/'))
        codigo, saida = publicar(pasta, Path(tmp) / 'm2', videos_base='https://pub-x.r2.dev/')
        assert codigo == 0, saida
        assert 'aviso:' in saida and 'r2.dev' in saida, saida
        codigo, saida = publicar(pasta, Path(tmp) / 'm3', '--r2-prefixo', 'teste/midia/',
                                 videos_base='https://pub-x.r2.dev/teste/midia/')
        assert codigo == 0 and 'aviso:' not in saida, saida
        codigo, saida = publicar(pasta, Path(tmp) / 'm4', videos_base='https://video.manhadefe.com.br/')
        assert codigo == 0 and 'aviso:' not in saida, saida


def teste_recusa_do_trocado_explica_a_sobra_de_rodada_interrompida():
    """R8-O (N2 da re-revisão): a 1ª publicação sobe os vídeos e para antes
    de gravar o JSON (aqui, no HEAD público); o chat reexporta um vídeo. A
    rodada seguinte continua recusando — o R2 nunca é sobrescrito, nem a
    sobra —, mas diz que o objeto é provavelmente sobra de uma rodada
    interrompida, que nenhum aparelho o usa e que --substituir-videos é
    seguro; com a opção, passa: a chave nova no JSON, a fixa como sobra."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        midia = dubles.midia()
        pasta = entrega_valida(tmp)
        extra = ('--sem-voz', '--r2-prefixo', 'teste/midia/')
        dubles.publico = {'teste/midia/video/t1/02-evangelico.mp4': 99}   # o HEAD público falha
        assert dubles.publicar(pasta, midia, *extra)[0] == 1
        assert len(dubles.cliente.envios) == 4 and not (midia / 'novela' / 't1.json').exists()
        sobra = dubles.cliente.objetos['teste/midia/video/t1/01-catolico.mp4']
        dubles.publico = {}
        shutil.copyfile(midia_sintetica()['outro'], pasta / '01-catolico.mp4')   # reexportado
        codigo, saida = dubles.publicar(pasta, midia, *extra)
        assert codigo == 1, saida
        assert 'teste/midia/video/t1/01-catolico.mp4 (cap. 1, t1c1, 2026-11-10)' in saida, saida
        assert 'sobra de uma rodada interrompida' in saida and 'nenhum aparelho o usa' in saida
        assert 'publicar com --substituir-videos é seguro' in saida, saida
        assert 'já publicado' not in saida, saida
        assert len(dubles.cliente.envios) == 4, 'nada subiu'
        codigo, saida = dubles.publicar(pasta, midia, *extra, '--substituir-videos')
        assert codigo == 0, saida
        sha = sha256_de(pasta / '01-catolico.mp4')
        t1 = json.loads((midia / 'novela' / 't1.json').read_text(encoding='utf-8'))
        assert t1['capitulos'][0]['video']['catolico']['arquivo'] == \
            f'video/t1/01-catolico-{sha[:8]}.mp4'
        assert dubles.cliente.objetos['teste/midia/video/t1/01-catolico.mp4'] == sobra, \
            'a fixa fica como sobra'
        # Uma terceira versão: agora o JSON aponta a versionada (uma troca já
        # publicada) — a fixa é a versão de antes da troca, não sobra.
        shutil.copyfile(midia_sintetica()['yuvj420p'], pasta / '01-catolico.mp4')
        codigo, saida = dubles.publicar(pasta, midia, *extra)
        assert codigo == 1, saida
        assert 'já publicado' in saida and 'sobra de uma rodada' not in saida, saida


def teste_recusa_do_trocado_com_o_json_da_pasta_ou_do_ultimo_commit_e_a_de_sempre():
    """R8-O: se o novela/<t>.json da pasta --midia, ou só o do último commit
    dela, aponta a chave fixa, a recusa é a de sempre (já publicado: aparelho
    com o JSON velho). Sem nenhum dos dois, é a da sobra."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        midia = dubles.midia()
        pasta = entrega_valida(tmp)
        assert dubles.publicar(pasta, midia, '--sem-voz')[0] == 0     # o JSON aponta a fixa
        shutil.copyfile(midia_sintetica()['outro'], pasta / '01-catolico.mp4')
        codigo, saida = dubles.publicar(pasta, midia, '--sem-voz')
        assert codigo == 1 and 'já publicado' in saida and 'sobra de uma rodada' not in saida, saida
        # Só o último commit aponta (o JSON da pasta saiu): a de sempre também.
        _git(midia, 'init', '-q')
        _git(midia, 'add', '--', 'novela/t1.json')
        _git(midia, 'commit', '-q', '-m', 'a temporada publicada')
        (midia / 'novela' / 't1.json').unlink()
        codigo, saida = dubles.publicar(pasta, midia, '--sem-voz')
        assert codigo == 1 and 'já publicado' in saida and 'sobra de uma rodada' not in saida, saida
        # Nem a pasta nem o último commit: sobra.
        _git(midia, 'rm', '-q', '--cached', '--', 'novela/t1.json')
        _git(midia, 'commit', '-q', '-m', 'sem a temporada')
        codigo, saida = dubles.publicar(pasta, midia, '--sem-voz')
        assert codigo == 1 and 'sobra de uma rodada interrompida' in saida, saida
        assert 'já publicado' not in saida, saida


def teste_recusa_publicar_quando_o_indice_final_deixa_de_citar_a_temporada_em_curso_no_ultimo_commit():
    """FM2 (N-8): o índice que sai do manifesto apaga a novela de todo
    aparelho — os vídeos, as capas, a voz e o botão NOVELA. Se o
    novela/temporadas.json do último commit tem uma temporada em curso
    HOJE e o índice final não a cita (o local sumiu num checkout ou clean),
    ou o novela/<id>.json dela não está na raiz (o manifesto não a
    listaria), a publicação recusa antes de escrever qualquer coisa. A
    própria temporada republicada cita a si mesma; fora das datas dela,
    nada a proteger."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        midia = dubles.midia()
        (midia / 'novela').mkdir(parents=True)
        indice = {'versao': 1, 'videos': 'https://pub-exemplo123.r2.dev/',
                  'temporadas': [_resumo('t1', '2026-11-10', '2026-11-16', 7)]}

        def gravar_indice():
            (midia / 'novela' / 'temporadas.json').write_text(json.dumps(indice), encoding='utf-8')

        gravar_indice()
        (midia / 'novela' / 't1.json').write_text('{"id": "t1"}', encoding='utf-8')
        _git(midia, 'init', '-q')
        _git(midia, 'add', '--', 'novela/temporadas.json', 'novela/t1.json')
        _git(midia, 'commit', '-q', '-m', 'a t1 no ar')
        pasta = entrega_valida(tmp, id_='t2', inicio='2026-11-20')
        real = pt.hoje
        pt.hoje = lambda: date(2026, 11, 12)      # a t1 está em curso
        try:
            # (1) O índice local sumiu: o final só teria a t2 — recusa, sem tocar em nada.
            (midia / 'novela' / 'temporadas.json').unlink()
            antes = _arvore(midia)
            codigo, saida = dubles.publicar(pasta, midia, '--sem-voz')
            assert codigo == 1, saida
            for trecho in ('t1', 'em curso', 'último commit', '2026-11-10', '2026-11-16',
                           'git checkout -- novela/temporadas.json', 'nada foi enviado nem escrito'):
                assert trecho in saida, (trecho, saida)
            assert _arvore(midia) == antes and dubles.cliente.envios == [] and dubles.comandos == []
            # (2) O índice local está lá: a t1 continua citada — passa.
            gravar_indice()
            assert dubles.publicar(pasta, midia, '--sem-voz')[0] == 0
            # (3) A própria t1 republicada com o índice sumido: cita a si mesma.
            (midia / 'novela' / 'temporadas.json').unlink()
            pasta_t1 = entrega_valida(tmp, inicio='2026-11-10', id_='t1', nome='entrega-t1')
            assert dubles.publicar(pasta_t1, midia, '--sem-voz')[0] == 0
            # (4) O índice cita a t1, mas o novela/t1.json sumiu da raiz: recusa.
            gravar_indice()
            (midia / 'novela' / 't1.json').unlink()
            antes = _arvore(midia)
            dubles.comandos.clear()
            codigo, saida = dubles.publicar(pasta, midia, '--sem-voz')
            assert codigo == 1, saida
            assert 'novela/t1.json' in saida and 'em curso' in saida, saida
            assert _arvore(midia) == antes and dubles.comandos == []
            # (5) Fora das datas da t1: nada a proteger.
            pt.hoje = lambda: date(2026, 11, 17)
            (midia / 'novela' / 'temporadas.json').unlink()
            assert dubles.publicar(pasta, midia, '--sem-voz')[0] == 0
        finally:
            pt.hoje = real
    # Fora de um repositório git (a simulação numa pasta temporária): nada a comparar.
    assert pt.indice_no_ultimo_commit(Path(tempfile.gettempdir())) is None
    assert pt.hoje() == date.today()


def teste_simular_preve_o_trocado_pelo_json_publicado():
    """Na simulação o R2 não é consultado: o estado vem do novela/<t>.json
    publicado na pasta — o vídeo que mudou é trocado e recusa sem a opção,
    como a rodada real recusaria; com ela, a chave versionada."""
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_valida(tmp)
        midia = Path(tmp) / 'midia'
        assert publicar(pasta, midia)[0] == 0          # a versão "publicada"
        shutil.copyfile(midia_sintetica()['outro'], pasta / '01-catolico.mp4')
        deve_recusar(pasta, midia, 'video/t1/01-catolico.mp4 (cap. 1, t1c1, 2026-11-10)',
                     '--substituir-videos')
        codigo, saida = publicar(pasta, midia, '--substituir-videos')
        assert codigo == 0, saida
        sha = sha256_de(pasta / '01-catolico.mp4')
        t1 = json.loads((midia / 'novela' / 't1.json').read_text(encoding='utf-8'))
        assert t1['capitulos'][0]['video']['catolico']['arquivo'] == \
            f'video/t1/01-catolico-{sha[:8]}.mp4'
        assert 'novo: 0, já estava: 3, trocado (chave nova): 1' in saida, saida


def teste_cliente_do_r2_e_o_do_boto3_no_endpoint_da_conta_sem_rede():
    """O único pedaço do envio que roda o boto3 de verdade aqui: montar o
    cliente não toca a rede."""
    chaves = pt.ChavesR2(endpoint='https://00112233445566778899aabbccddeeff.r2.cloudflarestorage.com',
                         access_key_id='a' * 32, secret_access_key='b' * 64, url_publica=None)
    cliente = pt.criar_cliente_r2(chaves)
    assert cliente.meta.endpoint_url == chaves.endpoint
    assert cliente.meta.region_name == 'auto'
    assert cliente.meta.config.request_checksum_calculation == 'when_required'
    assert cliente.meta.config.response_checksum_validation == 'when_required'
    assert callable(cliente.head_object) and callable(cliente.upload_file)


class Dubles:
    """Troca, durante um teste, o cliente do R2, o dart e os comandos por
    dublês que registram o que a ferramenta pediu e fazem o que cada
    comando faria no disco."""

    def __init__(self, tmp, stt=0, lint=0, manifesto_com_novela=True):
        self.tmp = Path(tmp)
        self.cliente = ClienteFalso()
        # Quem monta o cliente (o teste troca para montar um que falha).
        self.criar_cliente = lambda chaves: self.cliente
        # O HEAD na URL pública: responde pelo balde falso (o caminho da URL
        # é a chave no R2); `publico` troca o Content-Length de uma chave ou
        # é um erro que todo HEAD lança.
        self.urls = []
        self.publico = {}
        self.comandos = []
        self.stt, self.lint = stt, lint
        # Com stt != 0: os caminhos que o conferir_stt.py reprova (None:
        # todos os conferidos). O dublê escreve o stt.log.jsonl como o real.
        self.reprovados = None
        # Quantas vezes o narrar.py rodou: cada geração grava bytes
        # diferentes, para um .m4a regenerado não passar por intocado.
        self.narracoes = 0
        # Os caminhos em que o narrar.py falha (como o real: o lote devolve
        # 1, os outros ficam no disco e cada um vai ao narrar.log.jsonl).
        self.narrar_falha = set()
        # (fim do nome de um comando, exceção): esse comando, em vez de
        # rodar, lança a exceção — um Ctrl+C no whisper, um erro imprevisto.
        self.explode = None
        # Tudo o que a última publicação imprimiu, mesmo quando ela morreu
        # por uma exceção (publicar() não chega a devolver).
        self.saida = io.StringIO()
        # False: o gerar_manifesto de um app anterior à Task 7, que não
        # conhece a pasta novela/.
        self.manifesto_com_novela = manifesto_com_novela
        self.app = self.tmp / 'app'
        for arquivo in ('pubspec.yaml', 'tool/midia/texto_narrado.dart',
                        'tool/midia/gerar_manifesto.dart', 'tool/lint_conteudo.dart'):
            (self.app / arquivo).parent.mkdir(parents=True, exist_ok=True)
            (self.app / arquivo).write_text('', encoding='utf-8')
        self.chaves = self.tmp / 'R2.txt'
        self.chaves.write_text(R2_FALSO, encoding='utf-8')

    def midia(self):
        """Uma raiz de mídia como a cópia que o coordenador usa: com as
        ferramentas (a voz roda a cópia dela, que grava nela)."""
        midia = self.tmp / 'midia'
        for script in ('narrar.py', 'conferir_stt.py'):
            (midia / 'ferramentas' / script).parent.mkdir(parents=True, exist_ok=True)
            (midia / 'ferramentas' / script).write_text('', encoding='utf-8')
        return midia

    def rodar(self, cmd, cwd=None):
        cmd = [str(c) for c in cmd]
        self.comandos.append((cmd, cwd))
        if self.explode and any(c.endswith(self.explode[0]) for c in cmd):
            raise self.explode[1]
        if 'tool/midia/texto_narrado.dart' in cmd:
            saida = next(c.split('=', 1)[1] for c in cmd if c.startswith('--saida='))
            novela = Path(next(c.split('=', 1)[1] for c in cmd if c.startswith('--temporadas=')))
            linhas = []
            for t in sorted(novela.glob('t*.json')):
                if t.name == 'temporadas.json':
                    continue
                for c in json.loads(t.read_text(encoding='utf-8'))['capitulos']:
                    for tradicao in ('catolico', 'evangelico'):
                        linhas.append(json.dumps({'id': c['id'], 'tradicao': tradicao,
                                                  'caminho': f'narracao/{tradicao}/{c["id"]}.m4a',
                                                  'texto': c['reflexao']}, ensure_ascii=False))
            Path(saida).parent.mkdir(parents=True, exist_ok=True)
            Path(saida).write_text(chr(10).join(linhas) + chr(10), encoding='utf-8')
            return 0
        if cmd[1].endswith('narrar.py'):
            # Como o real: um .m4a por item e uma linha no narrar.log.jsonl
            # por tentativa (caminho, ok, bytes, quando); o item que falha
            # não é gravado (o velho, se há, fica) e o lote devolve 1.
            midia = Path(cmd[1]).parents[1]
            self.narracoes += 1
            motor = cmd[cmd.index('--motor') + 1]
            tradicoes = ([cmd[cmd.index('--tradicao') + 1]] if '--tradicao' in cmd
                         else ['catolico', 'evangelico'])
            log = midia / 'ferramentas' / 'narracao' / 'narrar.log.jsonl'
            log.parent.mkdir(parents=True, exist_ok=True)
            erros = 0
            with open(log, 'a', encoding='utf-8') as f:
                for id_ in cmd[cmd.index('--ids') + 1].split(','):
                    for tradicao in tradicoes:
                        caminho = f'narracao/{tradicao}/{id_}.m4a'
                        registro = {'caminho': caminho, 'id': id_, 'tradicao': tradicao,
                                    'motor': motor, 'quando': time.strftime('%Y-%m-%dT%H:%M:%S')}
                        if caminho in self.narrar_falha:
                            erros += 1
                            registro.update(ok=False, erro='HTTP 503: de mentira')
                        else:
                            (midia / 'narracao' / tradicao).mkdir(parents=True, exist_ok=True)
                            (midia / caminho).write_bytes(
                                f'voz {self.narracoes} {tradicao} {id_}'.encode('utf-8'))
                            registro.update(ok=True, segundos=4.0,
                                            bytes=(midia / caminho).stat().st_size)
                        f.write(json.dumps(registro) + chr(10))
            return 1 if erros else 0
        if cmd[1].endswith('conferir_stt.py'):
            # Como o real: uma linha no stt.log.jsonl por arquivo conferido;
            # o aceito à mão (stt-aceitos.txt) segue `aprovado: false` no log
            # e só sai do código de saída.
            midia = Path(cmd[1]).parents[1]
            log = midia / 'ferramentas' / 'narracao' / 'stt.log.jsonl'
            log.parent.mkdir(parents=True, exist_ok=True)
            aceitos_txt = midia / 'ferramentas' / 'narracao' / 'stt-aceitos.txt'
            aceitos = ({linha.partition(' | ')[0].strip()
                        for linha in aceitos_txt.read_text(encoding='utf-8').splitlines()
                        if linha.strip() and not linha.startswith('#')}
                       if aceitos_txt.exists() else set())
            reprovou = False
            with open(log, 'a', encoding='utf-8') as f:
                for id_ in cmd[cmd.index('--ids') + 1].split(','):
                    for tradicao in ('catolico', 'evangelico'):
                        caminho = f'narracao/{tradicao}/{id_}.m4a'
                        if not (midia / caminho).exists():
                            continue
                        reprovado = self.stt != 0 and (self.reprovados is None
                                                       or caminho in self.reprovados)
                        reprovou = reprovou or (reprovado and caminho not in aceitos)
                        f.write(json.dumps({'caminho': caminho, 'id': id_, 'ok': True,
                                            'aprovado': not reprovado,
                                            'bytes': (midia / caminho).stat().st_size}) + chr(10))
            return 1 if reprovou else 0
        if 'tool/midia/gerar_manifesto.dart' in cmd:
            # A raiz vem logo depois do script; com --sabor=es (Task 18), o
            # manifesto do espanhol: o que está em es/, no manifesto-es.json.
            raiz = Path(cmd[cmd.index('tool/midia/gerar_manifesto.dart') + 1])
            pasta_do_sabor = 'es/' if '--sabor=es' in cmd else ''
            pastas = {f'{pasta_do_sabor}narracao': '.m4a', f'{pasta_do_sabor}imagens': '.webp',
                      f'{pasta_do_sabor}novela': ('.json', '.srt')}
            if not self.manifesto_com_novela:
                pastas.pop(f'{pasta_do_sabor}novela')
            arquivos = {p.relative_to(raiz).as_posix(): {'bytes': p.stat().st_size,
                                                          'sha256': sha256_de(p)}
                        for pasta, extensao in pastas.items() for p in (raiz / pasta).rglob('*')
                        if p.is_file() and p.name.endswith(extensao)}
            nome = 'manifesto-es.json' if pasta_do_sabor else 'manifesto.json'
            (raiz / nome).write_text(json.dumps({'versao': 1, 'arquivos': arquivos}),
                                     encoding='utf-8')
            return 0
        if 'tool/lint_conteudo.dart' in cmd:
            return self.lint
        raise AssertionError(f'comando inesperado: {cmd}')

    def head_publico(self, url):
        self.urls.append(url)
        if isinstance(self.publico, Exception):
            raise self.publico
        chave = urlparse(url).path.lstrip('/')
        if chave not in self.cliente.objetos:
            raise urllib.error.HTTPError(url, 404, 'Not Found', {}, None)
        return self.publico.get(chave, self.cliente.objetos[chave][0])

    @contextlib.contextmanager
    def instalados(self):
        antes = pt.rodar, pt.criar_cliente_r2, pt.localizar_dart, pt.consultar_url_publica
        pt.rodar = self.rodar
        pt.criar_cliente_r2 = lambda chaves: self.criar_cliente(chaves)
        pt.localizar_dart = lambda: 'dart'
        pt.consultar_url_publica = self.head_publico
        try:
            yield self
        finally:
            pt.rodar, pt.criar_cliente_r2, pt.localizar_dart, pt.consultar_url_publica = antes

    def publicar(self, pasta, midia, *extra):
        """main() no caminho real com os dublês; devolve (código, tudo o que
        foi ao terminal — stdout e stderr)."""
        saida = self.saida = io.StringIO()
        with self.instalados(), contextlib.redirect_stdout(saida), contextlib.redirect_stderr(saida):
            codigo = pt.main([str(pasta), '--midia', str(midia), '--app', str(self.app),
                              '--r2', str(self.chaves), *extra])
        return codigo, saida.getvalue()

    def ferramentas(self):
        """O nome de cada comando rodado, na ordem."""
        nomes = []
        for cmd, _ in self.comandos:
            nome = next((Path(c).name for c in cmd if c.endswith(('.dart', '.py'))), cmd[0])
            nomes.append(nome)
        return nomes


def teste_publicacao_com_dubles_sobe_ao_r2_gera_voz_confere_e_roda_manifesto_e_lint():
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        midia = dubles.midia()
        pasta = entrega_valida(tmp)
        codigo, saida = dubles.publicar(pasta, midia, '--r2-prefixo', 'teste/midia/',
                                        '--motor', 'microsoft')
        assert codigo == 0, saida
        assert [k for k, _ in dubles.cliente.envios] == [
            'teste/midia/video/t1/01-catolico.mp4', 'teste/midia/video/t1/01-evangelico.mp4',
            'teste/midia/video/t1/02-catolico.mp4', 'teste/midia/video/t1/02-evangelico.mp4']
        # M-I2 (a): manifesto e lint ANTES da voz (a narração ausente é só
        # pendência da regra 2) e de novo depois dela.
        assert dubles.ferramentas() == ['gerar_manifesto.dart', 'lint_conteudo.dart',
                                        'texto_narrado.dart', 'narrar.py', 'conferir_stt.py',
                                        'gerar_manifesto.dart', 'lint_conteudo.dart']
        (_, _), (_, _), (texto, cwd_texto), (narrar, _), (stt, _), (manifesto, _), (lint, _) = \
            dubles.comandos
        assert f'--saida={midia / "ferramentas" / "narracao" / "narracoes.jsonl"}' in texto
        assert f'--temporadas={midia / "novela"}' in texto and str(dubles.app) == texto[-1]
        assert Path(cwd_texto) == dubles.app, 'o dart roda na raiz do app'
        # A voz roda a cópia das ferramentas DENTRO da raiz de mídia (é ela
        # que grava em <midia>/narracao/).
        assert Path(narrar[1]) == midia / 'ferramentas' / 'narrar.py'
        assert narrar[2:] == ['--motor', 'microsoft', '--ids', 't1c1,t1c2', '--refazer']
        assert Path(stt[1]) == midia / 'ferramentas' / 'conferir_stt.py'
        assert stt[2:] == ['--stt', 'whisper', '--ids', 't1c1,t1c2']
        assert manifesto[-1] == str(midia)
        assert lint[-1] == f'--manifesto={midia / "manifesto.json"}'
        assert (midia / 'novela' / 't1.json').exists() and (midia / 'manifesto.json').exists()
        # Sem --videos-base e sem índice, a base é a Public Development URL
        # do arquivo de chaves, com o prefixo (só no caminho real: a
        # simulação nunca lê o arquivo).
        indice = json.loads((midia / 'novela' / 'temporadas.json').read_text(encoding='utf-8'))
        assert indice['videos'] == 'https://pub-exemplo123.r2.dev/teste/midia/'
        assert 'https://pub-exemplo123.r2.dev/teste/midia/' in saida
        assert 'push SÓ com OK do Gregory' in saida
        assert '0123456789abcdef' not in saida and 'fedcba98' not in saida
        # Rodar de novo: os vídeos já estão lá com o mesmo sha256 — nada sobe;
        # e a voz já está com este texto, motor e voz — nada é gerado nem
        # conferido de novo (M-I2 b).
        dubles.comandos.clear()
        enviados = len(dubles.cliente.envios)
        codigo, saida = dubles.publicar(pasta, midia, '--r2-prefixo', 'teste/midia/',
                                        '--motor', 'microsoft')
        assert codigo == 0, saida
        assert len(dubles.cliente.envios) == enviados
        assert 'já estava' in saida
        assert dubles.ferramentas() == ['gerar_manifesto.dart', 'lint_conteudo.dart',
                                        'texto_narrado.dart', 'gerar_manifesto.dart',
                                        'lint_conteudo.dart']


def teste_manifesto_e_lint_rodam_antes_da_voz_e_de_novo_depois():
    """M-I2 (a): o lint é a palavra final sobre os textos e roda ANTES da
    voz — um texto que ele recusa não gasta um crédito de voz; a narração
    ausente do manifesto é pendência da regra 2, não erro. Passando, a voz
    roda e o manifesto e o lint rodam de novo, agora com a voz dentro."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp, lint=1)
        midia = dubles.midia()
        codigo, saida = dubles.publicar(entrega_valida(tmp), midia, '--motor', 'microsoft')
        assert codigo == 1, saida
        assert dubles.ferramentas() == ['gerar_manifesto.dart', 'lint_conteudo.dart'], \
            'nenhuma voz gerada'
        assert not (midia / 'narracao').exists()
        assert 'lint' in saida and 'NÃO rode o gerar_manifesto nem faça commit' in saida
        assert 'manifesto.json' in saida
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        midia = dubles.midia()
        codigo, saida = dubles.publicar(entrega_valida(tmp), midia, '--motor', 'microsoft')
        assert codigo == 0, saida
        assert dubles.ferramentas() == ['gerar_manifesto.dart', 'lint_conteudo.dart',
                                        'texto_narrado.dart', 'narrar.py', 'conferir_stt.py',
                                        'gerar_manifesto.dart', 'lint_conteudo.dart']
        arquivos = json.loads((midia / 'manifesto.json').read_text(encoding='utf-8'))['arquivos']
        assert 'narracao/catolico/t1c1.m4a' in arquivos, 'o manifesto final tem a voz'
        assert not any(chave.endswith('.origem') for chave in arquivos), \
            'o registro .origem não é mídia: fica fora do manifesto'


def teste_narra_so_o_que_mudou_pelo_registro_origem_e_duas_rodadas_iguais_nao_mudam_nada():
    """M-I2 (b) e (d): ao lado de cada .m4a gerado fica <arquivo>.origem
    (sha256 do texto narrado, motor e voz); a narração cujo registro bate é
    pulada. Rodar duas vezes a mesma publicação = nenhum .m4a novo, nenhum
    STT e manifesto igual. Muda o texto de UM capítulo: só ele é narrado
    e conferido de novo. --refazer gera tudo; trocar o motor também."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        midia = dubles.midia()
        pasta = entrega_valida(tmp)
        assert dubles.publicar(pasta, midia, '--motor', 'microsoft')[0] == 0
        caminhos = sorted(pt._caminhos_da_voz(['t1c1', 't1c2']))
        voz = {c: (midia / c).read_bytes() for c in caminhos}
        assert len(voz) == 4 and len(set(voz.values())) == 4
        jsonl = midia / 'ferramentas' / 'narracao' / 'narracoes.jsonl'
        textos = {}
        for linha in jsonl.read_text(encoding='utf-8').splitlines():
            if linha.strip():
                item = json.loads(linha)
                textos[item['caminho']] = item['texto']
        for caminho in caminhos:
            tradicao = caminho.split('/')[1]
            origem = json.loads((midia / f'{caminho}.origem').read_text(encoding='utf-8'))
            assert origem == {'texto_sha256': hashlib.sha256(textos[caminho].encode('utf-8')).hexdigest(),
                              'motor': 'microsoft',
                              'voz': pt.identificar_voz('microsoft', tradicao),
                              'ajustes': pt.ajustes_da_voz('microsoft', tradicao)}, origem
        # A voz é a do narrar.py: na ElevenLabs, uma por tradição.
        assert pt.identificar_voz('elevenlabs', 'catolico') != pt.identificar_voz('elevenlabs', 'evangelico')
        assert pt.identificar_voz('elevenlabs', 'catolico') != pt.identificar_voz('microsoft', 'catolico')
        manifesto = (midia / 'manifesto.json').read_bytes()
        # (d) A mesma publicação de novo: nada gerado, nada conferido, tudo igual.
        dubles.comandos.clear()
        codigo, saida = dubles.publicar(pasta, midia, '--motor', 'microsoft')
        assert codigo == 0, saida
        assert dubles.ferramentas() == ['gerar_manifesto.dart', 'lint_conteudo.dart',
                                        'texto_narrado.dart', 'gerar_manifesto.dart',
                                        'lint_conteudo.dart']
        assert {c: (midia / c).read_bytes() for c in caminhos} == voz, 'nenhum .m4a novo'
        assert (midia / 'manifesto.json').read_bytes() == manifesto, 'manifesto igual'
        assert 'nada a gerar' in saida and 'nada a conferir' in saida, saida
        # O texto do capítulo 2 muda: só ele é narrado (as duas tradições) e conferido.
        editar_temporada(pasta, lambda t: t['capitulos'][1].update(
            reflexao=REFLEXAO.replace('esperava.', 'esperava em silêncio.')))
        dubles.comandos.clear()
        codigo, saida = dubles.publicar(pasta, midia, '--motor', 'microsoft')
        assert codigo == 0, saida
        narrar = [cmd for cmd, _ in dubles.comandos if cmd[1].endswith('narrar.py')]
        assert len(narrar) == 1 and narrar[0][2:] == ['--motor', 'microsoft', '--ids', 't1c2',
                                                        '--refazer'], narrar
        stt = next(cmd for cmd, _ in dubles.comandos if cmd[1].endswith('conferir_stt.py'))
        assert stt[2:] == ['--stt', 'whisper', '--ids', 't1c2'], stt
        for caminho in caminhos:
            assert ((midia / caminho).read_bytes() == voz[caminho]) == ('t1c1' in caminho), caminho
        assert '1 capítulo' in saida or 't1c2' in saida
        # --refazer: tudo de novo, mesmo com o registro batendo.
        dubles.comandos.clear()
        assert dubles.publicar(pasta, midia, '--motor', 'microsoft', '--refazer')[0] == 0
        narrar = [cmd for cmd, _ in dubles.comandos if cmd[1].endswith('narrar.py')]
        assert len(narrar) == 1 and narrar[0][2:] == ['--motor', 'microsoft', '--ids', 't1c1,t1c2',
                                                        '--refazer'], narrar
        # Outro motor: o registro não bate, tudo de novo, e o registro muda.
        dubles.comandos.clear()
        assert dubles.publicar(pasta, midia, '--motor', 'elevenlabs')[0] == 0
        narrar = [cmd for cmd, _ in dubles.comandos if cmd[1].endswith('narrar.py')]
        assert len(narrar) == 1 and '--ids' in narrar[0] and 't1c1,t1c2' in narrar[0], narrar
        origem = json.loads((midia / 'narracao/catolico/t1c1.m4a.origem').read_text(encoding='utf-8'))
        assert (origem['motor'], origem['voz']) == ('elevenlabs', pt.identificar_voz('elevenlabs', 'catolico'))


def teste_mudanca_de_ajuste_de_voz_regenera_a_narracao():
    """A-m4 (M-I2 b): o registro .origem leva também os ajustes da voz do
    narrar.py — na ElevenLabs o model_id e os voice_settings (estabilidade,
    velocidade...), na Microsoft a velocidade. Baixar a velocidade do
    "Padre Católico" e republicar regenera, em vez de "nada a gerar"; um
    registro do formato antigo (sem ajustes) também regenera."""
    import narrar  # noqa: PLC0415 — o de ferramentas/ (sys.path acima); nada de rede
    import voz_microsoft  # noqa: PLC0415
    assert pt.ajustes_da_voz('microsoft', 'catolico') == {'velocidade': voz_microsoft.VELOCIDADE}
    for tradicao in ('catolico', 'evangelico'):
        assert pt.ajustes_da_voz('elevenlabs', tradicao) == {
            'modelo': narrar.MODELO, 'voice_settings': narrar.VOZES[tradicao]['voice_settings']}
    assert pt.ajustes_da_voz('elevenlabs', 'catolico') != pt.ajustes_da_voz('elevenlabs', 'evangelico')
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        midia = dubles.midia()
        pasta = entrega_valida(tmp)
        assert dubles.publicar(pasta, midia, '--motor', 'microsoft')[0] == 0
        caminhos = sorted(pt._caminhos_da_voz(['t1c1', 't1c2']))
        origem = json.loads((midia / 'narracao/catolico/t1c1.m4a.origem').read_text(encoding='utf-8'))
        assert origem['ajustes'] == {'velocidade': voz_microsoft.VELOCIDADE}, origem
        # Outra velocidade no narrar.py: as quatro são geradas de novo e o
        # registro passa a dizer a nova.
        ajustes = pt.ajustes_da_voz
        pt.ajustes_da_voz = lambda motor, tradicao: {'velocidade': '-20%'}
        try:
            dubles.comandos.clear()
            codigo, saida = dubles.publicar(pasta, midia, '--motor', 'microsoft')
            assert codigo == 0, saida
            narrar_ = [cmd for cmd, _ in dubles.comandos if cmd[1].endswith('narrar.py')]
            assert len(narrar_) == 1 and narrar_[0][2:] == ['--motor', 'microsoft', '--ids',
                                                             't1c1,t1c2', '--refazer'], narrar_
            for caminho in caminhos:
                registro = json.loads((midia / f'{caminho}.origem').read_text(encoding='utf-8'))
                assert registro['ajustes'] == {'velocidade': '-20%'}, registro
            # A mesma velocidade de novo: nada a gerar.
            dubles.comandos.clear()
            codigo, saida = dubles.publicar(pasta, midia, '--motor', 'microsoft')
            assert codigo == 0 and 'nada a gerar' in saida, saida
        finally:
            pt.ajustes_da_voz = ajustes
        # Um registro do formato antigo (sem "ajustes") numa narração: só ela
        # é gerada de novo.
        assert dubles.publicar(pasta, midia, '--motor', 'microsoft')[0] == 0
        antigo = json.loads((midia / 'narracao/evangelico/t1c2.m4a.origem').read_text(encoding='utf-8'))
        del antigo['ajustes']
        (midia / 'narracao/evangelico/t1c2.m4a.origem').write_text(json.dumps(antigo), encoding='utf-8')
        dubles.comandos.clear()
        codigo, saida = dubles.publicar(pasta, midia, '--motor', 'microsoft')
        assert codigo == 0, saida
        narrar_ = [cmd for cmd, _ in dubles.comandos if cmd[1].endswith('narrar.py')]
        assert len(narrar_) == 1 and narrar_[0][2:] == ['--motor', 'microsoft', '--ids', 't1c2',
                                                         '--tradicao', 'evangelico', '--refazer'], narrar_


def teste_stt_reprovado_lista_so_os_reprovados_e_a_rodada_seguinte_gera_so_esses():
    """M-I2 (c): a mensagem do STT reprovado lista SÓ os ids reprovados (e
    os arquivos) e manda rodar a publicação de novo — nunca "regenerar
    todos". O registro .origem fica (ele diz de que texto, motor e voz o
    áudio veio — a reprova é do stt.log.jsonl, A-m1): a rodada seguinte
    gera só o reprovado (narrar.py --ids <id> --tradicao <t> --refazer) e
    confere só ele; o resto fica como está."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp, stt=1)
        dubles.reprovados = {'narracao/catolico/t1c2.m4a'}
        midia = dubles.midia()
        pasta = entrega_valida(tmp)
        codigo, saida = dubles.publicar(pasta, midia, '--motor', 'microsoft')
        assert codigo == 1, saida
        linha = next(l for l in saida.splitlines() if l.startswith('voz: ') and 'reprovou' in l)
        assert 't1c2' in linha and 'narracao/catolico/t1c2.m4a' in linha, linha
        assert 't1c1' not in linha and '--refazer' not in linha and 'regenerar todos' not in linha
        assert 'rode a publicação de novo' in linha and 'pula' in linha, linha
        for fica in ('narracao/catolico/t1c2.m4a.origem', 'narracao/evangelico/t1c2.m4a.origem',
                     'narracao/catolico/t1c1.m4a.origem', 'narracao/evangelico/t1c1.m4a.origem'):
            assert (midia / fica).exists(), fica
            assert f'escrito:  {fica}' in saida, fica
        assert 'NÃO rode o gerar_manifesto nem faça commit' in saida
        # A rodada seguinte (o STT passa): só o reprovado é gerado e conferido.
        dubles.stt = 0
        dubles.comandos.clear()
        intocados = {c: (midia / c).read_bytes() for c in ('narracao/catolico/t1c1.m4a',
                                                            'narracao/evangelico/t1c1.m4a',
                                                            'narracao/evangelico/t1c2.m4a')}
        codigo, saida = dubles.publicar(pasta, midia, '--motor', 'microsoft')
        assert codigo == 0, saida
        narrar = [cmd for cmd, _ in dubles.comandos if cmd[1].endswith('narrar.py')]
        assert len(narrar) == 1 and narrar[0][2:] == ['--motor', 'microsoft', '--ids', 't1c2',
                                                        '--tradicao', 'catolico', '--refazer'], narrar
        stt = [cmd for cmd, _ in dubles.comandos if cmd[1].endswith('conferir_stt.py')]
        assert len(stt) == 1 and stt[0][2:] == ['--stt', 'whisper', '--ids', 't1c2'], stt
        assert {c: (midia / c).read_bytes() for c in intocados} == intocados
        assert (midia / 'narracao/catolico/t1c2.m4a.origem').exists()


def teste_narrar_que_falha_numa_narracao_registra_as_prontas_e_a_rodada_seguinte_gera_so_o_que_faltou():
    """A-I1 (M-I2 b): o narrar.py devolve 1 quando QUALQUER item do lote
    falha (HTTP 5xx depois das tentativas, rede), mas os outros ficam no
    disco e no narrar.log.jsonl (ok, bytes, quando). O publicador grava o
    .origem de cada um que o log diz que ficou pronto NESTA rodada antes de
    devolver a falha: a rodada seguinte gera só o que faltou — nunca as
    outras 13 de novo. "Existe e não está vazio" não serve: com --refazer, o
    arquivo VELHO da narração que falhou continua no lugar; o registro velho
    dela sai, e a rodada seguinte (sem --refazer) gera só ela."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        dubles.narrar_falha = {'narracao/catolico/t1c1.m4a'}
        midia = dubles.midia()
        pasta = entrega_valida(tmp)
        codigo, saida = dubles.publicar(pasta, midia, '--motor', 'microsoft')
        assert codigo == 1, saida
        linha = next(l for l in saida.splitlines() if l.startswith('voz: ') and 'falhou' in l)
        assert 'narracao/catolico/t1c1.m4a' in linha and 'só o que faltou' in linha, linha
        assert dubles.ferramentas() == ['gerar_manifesto.dart', 'lint_conteudo.dart',
                                        'texto_narrado.dart', 'narrar.py'], 'parou no narrar: sem STT'
        assert not (midia / 'narracao/catolico/t1c1.m4a').exists()
        assert not (midia / 'narracao/catolico/t1c1.m4a.origem').exists()
        prontas = ['narracao/evangelico/t1c1.m4a', 'narracao/catolico/t1c2.m4a',
                   'narracao/evangelico/t1c2.m4a']
        for c in prontas:
            assert (midia / c).exists() and (midia / f'{c}.origem').exists(), c
            assert f'escrito:  {c}' in saida and f'escrito:  {c}.origem' in saida, (c, saida)
        assert 'escrito:  narracao/catolico/t1c1.m4a' not in saida, 'não foi gravada: não consta'
        bytes_prontas = {c: (midia / c).read_bytes() for c in prontas}
        # A rodada seguinte: só a que faltou é gerada; o STT ouve a nova e
        # as três prontas, que a rodada anterior não chegou a conferir.
        dubles.narrar_falha = set()
        dubles.comandos.clear()
        codigo, saida = dubles.publicar(pasta, midia, '--motor', 'microsoft')
        assert codigo == 0, saida
        narrar = [cmd for cmd, _ in dubles.comandos if cmd[1].endswith('narrar.py')]
        assert len(narrar) == 1 and narrar[0][2:] == ['--motor', 'microsoft', '--ids', 't1c1',
                                                        '--tradicao', 'catolico', '--refazer'], narrar
        stt = [cmd for cmd, _ in dubles.comandos if cmd[1].endswith('conferir_stt.py')]
        assert len(stt) == 1 and stt[0][2:] == ['--stt', 'whisper', '--ids', 't1c1,t1c2'], stt
        assert {c: (midia / c).read_bytes() for c in prontas} == bytes_prontas, 'as prontas ficam'
        assert (midia / 'narracao/catolico/t1c1.m4a.origem').exists()
        # --refazer com uma falha: o arquivo velho fica no lugar (não é "gravado
        # nesta rodada"), o registro velho dele sai, e a rodada seguinte, sem
        # --refazer, gera só ele.
        dubles.narrar_falha = {'narracao/evangelico/t1c2.m4a'}
        dubles.comandos.clear()
        velho = (midia / 'narracao/evangelico/t1c2.m4a').read_bytes()
        codigo, saida = dubles.publicar(pasta, midia, '--motor', 'microsoft', '--refazer')
        assert codigo == 1, saida
        assert (midia / 'narracao/evangelico/t1c2.m4a').read_bytes() == velho, 'o velho fica'
        assert not (midia / 'narracao/evangelico/t1c2.m4a.origem').exists(), \
            'o registro velho não vale mais'
        assert 'escrito:  narracao/evangelico/t1c2.m4a' not in saida, saida
        for c in ('narracao/catolico/t1c1.m4a', 'narracao/evangelico/t1c1.m4a',
                  'narracao/catolico/t1c2.m4a'):
            assert (midia / c).read_bytes() != bytes_prontas.get(c, b''), f'{c} regenerada'
            assert (midia / f'{c}.origem').exists(), c
        dubles.narrar_falha = set()
        dubles.comandos.clear()
        codigo, saida = dubles.publicar(pasta, midia, '--motor', 'microsoft')
        assert codigo == 0, saida
        narrar = [cmd for cmd, _ in dubles.comandos if cmd[1].endswith('narrar.py')]
        assert len(narrar) == 1 and narrar[0][2:] == ['--motor', 'microsoft', '--ids', 't1c2',
                                                        '--tradicao', 'evangelico', '--refazer'], narrar


def teste_prontas_no_log_do_narrar_exige_ok_desta_rodada_e_os_bytes_do_disco():
    """A-I1: o que conta como pronto é o ÚLTIMO registro do caminho no
    narrar.log.jsonl — ok, de `desde` em diante, com `bytes` igual ao
    tamanho no disco. Registro velho (de outra rodada), reprovado por último,
    bytes diferentes ou arquivo ausente não contam; linha truncada é pulada."""
    with tempfile.TemporaryDirectory() as tmp:
        midia = Path(tmp)
        for c, conteudo in (('narracao/catolico/t1c1.m4a', b'novo'),
                            ('narracao/evangelico/t1c1.m4a', b'velho'),
                            ('narracao/catolico/t1c2.m4a', b'ok mas mudou'),
                            ('narracao/evangelico/t1c2.m4a', b'ok de antes')):
            (midia / c).parent.mkdir(parents=True, exist_ok=True)
            (midia / c).write_bytes(conteudo)
        log = midia / 'ferramentas' / 'narracao' / 'narrar.log.jsonl'
        log.parent.mkdir(parents=True)
        linhas = [
            # Esta rodada, ok, bytes certos: pronta.
            json.dumps({'caminho': 'narracao/catolico/t1c1.m4a', 'ok': True, 'bytes': 4,
                        'quando': '2026-11-08T10:00:05'}),
            # Ok numa rodada anterior e, por último, falhou nesta (--refazer: o velho fica).
            json.dumps({'caminho': 'narracao/evangelico/t1c1.m4a', 'ok': True, 'bytes': 5,
                        'quando': '2026-11-01T09:00:00'}),
            json.dumps({'caminho': 'narracao/evangelico/t1c1.m4a', 'ok': False,
                        'erro': 'HTTP 503', 'quando': '2026-11-08T10:00:06'}),
            # Ok nesta rodada, mas os bytes do disco não são os do registro.
            json.dumps({'caminho': 'narracao/catolico/t1c2.m4a', 'ok': True, 'bytes': 3,
                        'quando': '2026-11-08T10:00:07'}),
            # Ok só numa rodada anterior.
            json.dumps({'caminho': 'narracao/evangelico/t1c2.m4a', 'ok': True, 'bytes': 11,
                        'quando': '2026-11-08T09:59:59'}),
            # Ok nesta rodada, mas o arquivo não está no disco.
            json.dumps({'caminho': 'narracao/catolico/t1c3.m4a', 'ok': True, 'bytes': 2,
                        'quando': '2026-11-08T10:00:08'}),
            '{"caminho": "narracao/evangelico/t1c3.m4a", "ok": tr']
        log.write_text(chr(10).join(linhas) + chr(10), encoding='utf-8')
        caminhos = sorted(pt._caminhos_da_voz(['t1c1', 't1c2', 't1c3']))
        assert pt._prontas_no_log_do_narrar(midia, caminhos, '2026-11-08T10:00:05') == \
            {'narracao/catolico/t1c1.m4a'}
        # Sem log, nada está pronto.
        log.unlink()
        assert pt._prontas_no_log_do_narrar(midia, caminhos, '2026-11-08T10:00:05') == set()


def teste_narracao_aceita_a_mao_conta_como_conferida_e_mantem_o_origem():
    """A-m1 (M-I2 c): a narração que o whisper reprova duas vezes, Gregory
    ouve e aceita à mão em ferramentas/narracao/stt-aceitos.txt (como o
    conferir_stt.py: segue `aprovado: false` no log, só sai do código de
    saída) conta como conferida: não é regenerada (o áudio publicado é o
    que ele ouviu), não fica pendente no STT para sempre e mantém o .origem
    — também na rodada em que OUTRA narração reprova. A reprova em si não
    apaga registro nenhum: a rodada seguinte regenera o reprovado pelo
    stt.log.jsonl (último registro reprovado, com os bytes do disco, e não
    aceito à mão)."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp, stt=1)
        dubles.reprovados = {'narracao/catolico/t1c1.m4a'}
        midia = dubles.midia()
        pasta = entrega_valida(tmp)
        # 1ª e 2ª rodadas: o whisper reprova t1c1 católico; a 2ª regenera só ele.
        codigo, saida = dubles.publicar(pasta, midia, '--motor', 'microsoft')
        assert codigo == 1, saida
        primeira = (midia / 'narracao/catolico/t1c1.m4a').read_bytes()
        assert (midia / 'narracao/catolico/t1c1.m4a.origem').exists(), 'a reprova não apaga o registro'
        dubles.comandos.clear()
        codigo, saida = dubles.publicar(pasta, midia, '--motor', 'microsoft')
        assert codigo == 1, saida
        narrar = [cmd for cmd, _ in dubles.comandos if cmd[1].endswith('narrar.py')]
        assert len(narrar) == 1 and narrar[0][2:] == ['--motor', 'microsoft', '--ids', 't1c1',
                                                        '--tradicao', 'catolico', '--refazer'], narrar
        ouvida = (midia / 'narracao/catolico/t1c1.m4a').read_bytes()
        assert ouvida != primeira and 'stt-aceitos.txt' in saida, saida
        # Gregory ouve e aceita à mão.
        aceitos = midia / 'ferramentas' / 'narracao' / 'stt-aceitos.txt'
        aceitos.write_text('# reprovações aceitas à mão' + chr(10)
                           + 'narracao/catolico/t1c1.m4a | ouvido em 08/11: "Potifar" está certo'
                           + chr(10), encoding='utf-8')
        # 3ª rodada: nada a gerar, nada a conferir; a voz é a que ele ouviu.
        dubles.comandos.clear()
        codigo, saida = dubles.publicar(pasta, midia, '--motor', 'microsoft')
        assert codigo == 0, saida
        assert dubles.ferramentas() == ['gerar_manifesto.dart', 'lint_conteudo.dart',
                                        'texto_narrado.dart', 'gerar_manifesto.dart',
                                        'lint_conteudo.dart'], dubles.ferramentas()
        assert (midia / 'narracao/catolico/t1c1.m4a').read_bytes() == ouvida
        assert (midia / 'narracao/catolico/t1c1.m4a.origem').exists()
        assert 'nada a gerar' in saida and 'nada a conferir' in saida, saida
        # 4ª rodada: o texto do capítulo 2 muda, e o whisper reprova o t1c2
        # católico regenerado — a mensagem lista só t1c2; a aceita à mão não
        # é conferida de novo nem perde o registro.
        dubles.reprovados = {'narracao/catolico/t1c1.m4a', 'narracao/catolico/t1c2.m4a'}
        editar_temporada(pasta, lambda t: t['capitulos'][1].update(
            reflexao=REFLEXAO.replace('esperava.', 'esperava em silêncio.')))
        dubles.comandos.clear()
        codigo, saida = dubles.publicar(pasta, midia, '--motor', 'microsoft')
        assert codigo == 1, saida
        linha = next(l for l in saida.splitlines() if l.startswith('voz: ') and 'reprovou' in l)
        assert 't1c2' in linha and 't1c1' not in linha, linha
        stt = [cmd for cmd, _ in dubles.comandos if cmd[1].endswith('conferir_stt.py')]
        assert len(stt) == 1 and stt[0][2:] == ['--stt', 'whisper', '--ids', 't1c2'], stt
        assert (midia / 'narracao/catolico/t1c1.m4a.origem').exists(), 'a aceita à mão mantém o .origem'
        assert (midia / 'narracao/catolico/t1c1.m4a').read_bytes() == ouvida
        # 5ª rodada (o t1c2 agora passa): só o t1c2 católico é regenerado.
        dubles.reprovados = {'narracao/catolico/t1c1.m4a'}
        dubles.comandos.clear()
        codigo, saida = dubles.publicar(pasta, midia, '--motor', 'microsoft')
        assert codigo == 0, saida
        narrar = [cmd for cmd, _ in dubles.comandos if cmd[1].endswith('narrar.py')]
        assert len(narrar) == 1 and narrar[0][2:] == ['--motor', 'microsoft', '--ids', 't1c2',
                                                        '--tradicao', 'catolico', '--refazer'], narrar
        assert (midia / 'narracao/catolico/t1c1.m4a').read_bytes() == ouvida
    # Uma linha fora do formato no stt-aceitos.txt (um aceite sem motivo não
    # é um aceite) para antes de gastar voz, dizendo o arquivo e a linha.
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        midia = dubles.midia()
        aceitos = midia / 'ferramentas' / 'narracao' / 'stt-aceitos.txt'
        aceitos.parent.mkdir(parents=True, exist_ok=True)
        aceitos.write_text('narracao/catolico/t1c1.m4a' + chr(10), encoding='utf-8')
        codigo, saida = dubles.publicar(entrega_valida(tmp), midia, '--motor', 'microsoft')
        assert codigo == 1, saida
        assert 'stt-aceitos.txt:1' in saida and 'caminho | motivo' in saida, saida
        assert 'narrar.py' not in dubles.ferramentas(), 'nenhuma voz gasta'


def teste_voz_reprovada_para_antes_do_manifesto_final():
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp, stt=1)
        midia = dubles.midia()
        codigo, saida = dubles.publicar(entrega_valida(tmp), midia, '--motor', 'microsoft')
        assert codigo == 1, saida
        # O manifesto do disco é o da primeira passada (sem a voz nova): o
        # bloco manda desfazê-lo.
        assert dubles.ferramentas() == ['gerar_manifesto.dart', 'lint_conteudo.dart',
                                        'texto_narrado.dart', 'narrar.py', 'conferir_stt.py']
        arquivos = json.loads((midia / 'manifesto.json').read_text(encoding='utf-8'))['arquivos']
        assert not any(chave.startswith('narracao/') for chave in arquivos)
        assert 'reprov' in saida and 'manifesto.json' in saida
        # Fora de um repositório git, não há comando a dar: a lista, e à mão.
        assert 'NÃO rode o gerar_manifesto nem faça commit' in saida
        assert 'não é um repositório git' in saida and 'novela/t1.json' in saida


def _git(pasta, *args):
    r = subprocess.run(['git', '-c', 'user.name=teste', '-c', 'user.email=teste@exemplo.invalid',
                        '-c', 'core.autocrlf=false', *args],
                       cwd=str(pasta), capture_output=True, text=True, encoding='utf-8')
    assert r.returncode == 0, (args, r.stderr)
    return r.stdout


def teste_stt_reprovado_lista_o_que_foi_escrito_e_os_comandos_exatos_para_desfazer():
    """R8-H: a voz reprovada para antes do manifesto, mas os JSONs, as capas,
    as legendas e a voz já estão no disco. A mensagem lista cada caminho,
    diz em destaque "NÃO rode o gerar_manifesto nem faça commit" e dá os
    comandos exatos — git checkout -- <versionados> e git clean -f --
    <novos> —, que, rodados como impressos, devolvem a raiz de mídia ao
    commit. Sem quarentena: nada é movido."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp, stt=1)
        midia = dubles.midia()
        # A raiz de mídia é um repositório com uma versão anterior publicada:
        # o índice (com outra temporada) e a capa do capítulo 1.
        (midia / 'novela').mkdir()
        (midia / 'novela' / 'temporadas.json').write_text(json.dumps({
            'versao': 1, 'videos': 'https://pub-exemplo123.r2.dev/',
            'temporadas': [_resumo('t2', '2026-12-01', '2026-12-07', 7)]}), encoding='utf-8')
        (midia / 'imagens').mkdir()
        (midia / 'imagens' / 't1c1.webp').write_bytes(b'capa velha')
        # Como o .gitignore do repositório de mídia: o jsonl e os logs da voz.
        (midia / '.gitignore').write_text('ferramentas/narracao/narracoes.jsonl' + chr(10)
                                          + 'ferramentas/narracao/*.log.jsonl' + chr(10),
                                          encoding='utf-8')
        _git(midia, 'init', '-q')
        _git(midia, 'add', '--', '.gitignore', 'ferramentas/narrar.py', 'ferramentas/conferir_stt.py',
             'novela/temporadas.json', 'imagens/t1c1.webp')
        _git(midia, 'commit', '-q', '-m', 'a versão anterior')
        # Hoje fora das datas da t2 do último commit (01 a 07/12): de 01 a
        # 07/12/2026 a guarda da temporada em curso (FM2) recusava antes da
        # voz, e o teste dependia do dia em que rodava.
        real = pt.hoje
        pt.hoje = lambda: date(2026, 11, 20)
        try:
            codigo, saida = dubles.publicar(entrega_valida(tmp), midia)
        finally:
            pt.hoje = real
        assert codigo == 1, saida
        assert 'reprov' in saida and 'NÃO rode o gerar_manifesto nem faça commit' in saida, saida
        versionados = {'imagens/t1c1.webp', 'novela/temporadas.json'}
        # O manifesto da primeira passada (M-I2 a), a voz e o registro
        # .origem de cada narração (fica mesmo reprovada, A-m1).
        novos = {'novela/t1.json', 'novela/t1c1.srt', 'imagens/t1c2.webp', 'manifesto.json',
                 'narracao/catolico/t1c1.m4a', 'narracao/evangelico/t1c1.m4a',
                 'narracao/catolico/t1c2.m4a', 'narracao/evangelico/t1c2.m4a',
                 'narracao/catolico/t1c1.m4a.origem', 'narracao/evangelico/t1c1.m4a.origem',
                 'narracao/catolico/t1c2.m4a.origem', 'narracao/evangelico/t1c2.m4a.origem'}
        for caminho in versionados | novos:
            assert caminho in saida, caminho
        linhas = [linha.strip() for linha in saida.splitlines()]
        checkout = next(linha for linha in linhas if linha.startswith('git checkout -- '))
        clean = next(linha for linha in linhas if linha.startswith('git clean -f -- '))
        assert set(checkout.split()[3:]) == versionados, checkout
        assert set(clean.split()[4:]) == novos, clean
        # O manifesto do disco é o da primeira passada (antes da voz, M-I2 a).
        assert (midia / 'manifesto.json').exists()
        assert _git(midia, 'status', '--porcelain') != ''
        # Os comandos, rodados como impressos, devolvem a raiz de mídia ao commit.
        for comando in (checkout, clean):
            r = subprocess.run(comando.split(), cwd=str(midia), capture_output=True, text=True)
            assert r.returncode == 0, (comando, r.stderr)
        assert _git(midia, 'status', '--porcelain') == ''
        assert (midia / 'imagens' / 't1c1.webp').read_bytes() == b'capa velha'


def teste_ctrl_c_ou_erro_imprevisto_depois_da_escrita_imprime_o_bloco_de_como_desfazer():
    """M-m2: o bloco do R8-H (o que foi escrito e como desfazer) sai também
    quando a rodada morre DEPOIS da escrita por um Ctrl+C (KeyboardInterrupt
    não é Exception) ou por uma exceção imprevista — e a exceção segue
    subindo, com a trava solta. Antes da escrita, nada a desfazer: só a
    exceção."""
    casos = (('conferir_stt.py', KeyboardInterrupt(), 'KeyboardInterrupt'),
             ('gerar_manifesto.dart', RuntimeError('disco cheio ao gravar o manifesto'),
              'RuntimeError: disco cheio ao gravar o manifesto'))
    for comando, excecao, nome in casos:
        with tempfile.TemporaryDirectory() as tmp:
            dubles = Dubles(tmp)
            dubles.explode = (comando, excecao)
            midia = dubles.midia()
            try:
                dubles.publicar(entrega_valida(tmp), midia, '--motor', 'microsoft')
            except type(excecao):
                pass
            else:
                raise AssertionError(f'{nome} deveria ter subido')
            saida = dubles.saida.getvalue()
            assert 'interrompida depois da escrita' in saida and nome in saida, saida
            assert 'NÃO rode o gerar_manifesto nem faça commit' in saida, saida
            for caminho in ('novela/t1.json', 'novela/temporadas.json', 'imagens/t1c2.webp',
                            'manifesto.json'):
                assert f'escrito:  {caminho}' in saida, (caminho, saida)
            # A voz só existe quando a rodada chegou a ela (o Ctrl+C no
            # whisper); o gerar_manifesto que explode é o da primeira
            # passada, antes da voz (M-I2 a).
            chegou_a_voz = comando == 'conferir_stt.py'
            for caminho in ('narracao/catolico/t1c1.m4a', 'narracao/evangelico/t1c2.m4a',
                            'narracao/catolico/t1c1.m4a.origem'):
                assert (f'escrito:  {caminho}' in saida) == chegou_a_voz, (caminho, saida)
            assert not (midia / '.publicando.trava').exists(), 'a trava solta'
    # Antes de qualquer escrita (um Ctrl+C no texto_narrado nem existe: ele
    # vem depois dela; aqui, no HEAD do R2), não há bloco: nada a desfazer.
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        dubles.cliente = ClienteQueFalha('head_object', KeyboardInterrupt())
        midia = dubles.midia()
        try:
            dubles.publicar(entrega_valida(tmp), midia, '--sem-voz')
        except KeyboardInterrupt:
            pass
        assert 'NÃO rode' not in dubles.saida.getvalue()


def teste_reprovados_no_log_tolera_linha_truncada():
    """M-m2: um conferir_stt.py morto no meio da escrita deixa uma linha
    truncada no stt.log.jsonl; a leitura dos reprovados a pula em vez de
    derrubar a publicação com um ValueError."""
    with tempfile.TemporaryDirectory() as tmp:
        midia = Path(tmp)
        log = midia / 'ferramentas' / 'narracao' / 'stt.log.jsonl'
        log.parent.mkdir(parents=True)
        linhas = [json.dumps({'caminho': 'narracao/catolico/t1c1.m4a', 'aprovado': True}),
                  json.dumps({'caminho': 'narracao/evangelico/t1c1.m4a', 'aprovado': False}),
                  json.dumps({'caminho': 'narracao/catolico/t1c2.m4a', 'aprovado': True}),
                  '{"caminho": "narracao/evangelico/t1c2.m4a", "apro']
        log.write_text(chr(10).join(linhas) + chr(10), encoding='utf-8')
        assert pt._reprovados_no_log(midia, ['t1c1', 't1c2']) == ['narracao/evangelico/t1c1.m4a']


def teste_sem_voz_pula_a_voz_e_lint_com_erro_sai_com_1():
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp, lint=1)
        midia = dubles.midia()
        codigo, saida = dubles.publicar(entrega_valida(tmp), midia, '--sem-voz')
        assert codigo == 1, saida
        assert dubles.ferramentas() == ['gerar_manifesto.dart', 'lint_conteudo.dart']
        assert 'lint' in saida
        # Parou depois de escrever: o mesmo aviso, com o manifesto refeito na lista.
        assert 'NÃO rode o gerar_manifesto nem faça commit' in saida
        assert 'manifesto.json' in saida and 'novela/t1.json' in saida


def teste_manifesto_que_nao_lista_a_temporada_para_antes_do_lint():
    """O gerar_manifesto de um app anterior à Task 7 não conhece novela/: o
    app não baixaria a temporada, e o lint antigo nem olharia. Para antes do
    lint e diz por quê."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp, manifesto_com_novela=False)
        midia = dubles.midia()
        codigo, saida = dubles.publicar(entrega_valida(tmp), midia, '--sem-voz')
        assert codigo == 1, saida
        assert dubles.ferramentas() == ['gerar_manifesto.dart']
        assert 'novela/temporadas.json' in saida and 'novela/t1c1.srt' in saida
        assert 'Task 7' in saida


def teste_publicacao_real_confere_as_ferramentas_antes_de_escrever():
    """Sem as ferramentas da voz na raiz de mídia, sem o arquivo de chaves e
    com um app sem o lint: tudo listado, nada enviado nem escrito."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        (dubles.app / 'tool' / 'lint_conteudo.dart').unlink()
        dubles.chaves.unlink()
        midia = Path(tmp) / 'midia-sem-ferramentas'
        midia.mkdir()
        codigo, saida = dubles.publicar(entrega_valida(tmp), midia)
        assert codigo == 1, saida
        assert 'narrar.py' in saida and 'R2.txt' in saida and 'lint_conteudo.dart' in saida
        assert dubles.cliente.envios == [] and dubles.comandos == []
        assert not any(midia.iterdir())


def _arvore(pasta):
    return sorted(p.relative_to(pasta).as_posix() for p in Path(pasta).rglob('*'))


def teste_erro_do_r2_nunca_vai_cru_a_tela_e_nada_e_escrito():
    """R8-A: a falha de rede ou do R2 traz o endpoint da conta na mensagem
    (EndpointConnectionError, ClientError, o ValueError do endpoint
    inválido). Em todo caminho — montar o cliente, consultar (HEAD), enviar,
    conferir depois do envio — a saída mostra o tipo e a mensagem limpa,
    nada da conta, e nada é escrito na raiz de mídia."""
    from botocore.exceptions import ClientError, EndpointConnectionError
    conexao = EndpointConnectionError(
        endpoint_url=f'{ENDPOINT}/manhadefe-video/teste/midia/video/t1/01-catolico.mp4')
    negado = ClientError({'Error': {'Code': 'AccessDenied',
                                    'Message': f'a conta {CONTA} em {CONTA}.r2.cloudflarestorage.com '
                                               f'recusou a chave {CHAVE_DE_ACESSO}'}}, 'PutObject')
    casos = (('cliente', 0, ValueError(f'Invalid endpoint: {ENDPOINT}'), 'ValueError'),
             ('head_object', 0, conexao, 'EndpointConnectionError'),
             ('upload_file', 0, negado, 'S3UploadFailedError (AccessDenied)'),
             ('head_object', 1, conexao, 'EndpointConnectionError'))   # depois de um envio
    for metodo, depois_de, erro, nome in casos:
        assert CONTA in str(erro), 'o dublê traz a conta na mensagem'
        with tempfile.TemporaryDirectory() as tmp:
            dubles = Dubles(tmp)
            midia = dubles.midia()
            if metodo == 'cliente':
                def falha(chaves, erro=erro):
                    raise erro
                dubles.criar_cliente = falha
            else:
                dubles.cliente = ClienteQueFalha(metodo, erro, depois_de)
            pasta = entrega_valida(tmp)
            antes = _arvore(midia)
            codigo, saida = dubles.publicar(pasta, midia, '--r2-prefixo', 'teste/midia/')
            assert codigo == 1, (metodo, saida)
            assert nome in saida, (nome, saida)
            nada_da_conta_em(saida)
            assert _arvore(midia) == antes, (metodo, 'escreveu na raiz de mídia')
            assert dubles.comandos == [], 'nem voz nem manifesto'


TRAVA_DE_OUTRA = '2026-10-20 03:50:12 PID 4242' + chr(10)


def teste_trava_exclusiva_uma_publicacao_real_por_vez():
    """R8-N: a publicação real cria <midia>/.publicando.trava (O_EXCL, com
    data/hora e PID) antes de qualquer HEAD ou envio, e a apaga no fim —
    também na falha e numa interrupção. Com a trava presente, recusa na
    hora, sem tocar em nada, dizendo de quando ela é e que, se nenhuma
    publicação estiver rodando, basta apagar o arquivo."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        midia = dubles.midia()
        pasta = entrega_valida(tmp)
        trava = midia / '.publicando.trava'
        # (1) A trava de outra publicação: recusa na hora, nem confere a entrega.
        trava.write_text(TRAVA_DE_OUTRA, encoding='utf-8')
        antes = _arvore(midia)
        codigo, saida = dubles.publicar(pasta, midia, '--sem-voz')
        assert codigo == 1, saida
        assert '2026-10-20 03:50:12 PID 4242' in saida and str(trava) in saida, saida
        assert 'basta apagar' in saida and 'conferência' not in saida, saida
        assert dubles.cliente.consultas == [] and dubles.cliente.envios == []
        assert dubles.comandos == [] and _arvore(midia) == antes
        assert trava.read_text(encoding='utf-8') == TRAVA_DE_OUTRA, 'a trava da outra fica'
        # (2) Sem trava: ela existe durante a rodada (data/hora e PID desta) e some no fim.
        trava.unlink()
        vistas = []
        consultar = dubles.cliente.head_object

        def head_object(Bucket, Key):  # noqa: N803
            vistas.append(trava.read_text(encoding='utf-8') if trava.exists() else None)
            return consultar(Bucket, Key)

        dubles.cliente.head_object = head_object
        codigo, saida = dubles.publicar(pasta, midia, '--sem-voz')
        assert codigo == 0, saida
        assert vistas and all(v is not None for v in vistas), vistas
        assert re.fullmatch(rf'\d{{4}}-\d\d-\d\d \d\d:\d\d:\d\d PID {os.getpid()}' + chr(10),
                            vistas[0]), vistas[0]
        assert not trava.exists(), 'apagada no fim'
        # (3) Na falha (o lint), também some.
        dubles.lint = 1
        assert dubles.publicar(pasta, midia, '--sem-voz')[0] == 1
        assert not trava.exists()
        # (4) Numa interrupção no meio (Ctrl+C no HEAD), também.
        dubles.lint = 0
        dubles.cliente = ClienteQueFalha('head_object', KeyboardInterrupt())
        try:
            dubles.publicar(pasta, midia, '--sem-voz')
        except KeyboardInterrupt:
            pass
        else:
            raise AssertionError('a interrupção deveria ter subido')
        assert not trava.exists()
        # (5) --midia que não existe: recusa, sem criar nada.
        codigo, saida = dubles.publicar(pasta, Path(tmp) / 'nao-existe', '--sem-voz')
        assert codigo == 1 and 'não existe' in saida, saida
        assert not (Path(tmp) / 'nao-existe').exists()


def teste_trava_nao_fica_se_a_escrita_dela_falha_nem_num_ctrl_c_logo_depois_de_criada():
    """F15: a trava nasce com O_EXCL e só então recebe a data/hora e o PID.
    Se essa escrita falha (disco cheio), ela é apagada antes da recusa —
    senão a rodada seguinte acharia uma trava vazia de ninguém; e um Ctrl+C
    entre a criação e o try do main (aqui, dentro da escrita) também não a
    deixa. A trava de OUTRA publicação nunca é tocada por essas saídas."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        midia = dubles.midia()
        pasta = entrega_valida(tmp)
        trava = midia / '.publicando.trava'
        real = pt.escrever_trava

        def falha(descritor, texto):
            os.close(descritor)
            raise OSError(28, 'No space left on device')

        def interrompe(descritor, texto):
            os.close(descritor)
            raise KeyboardInterrupt()

        # (1) A escrita falha: recusa, a trava apagada, nada tocado.
        pt.escrever_trava = falha
        try:
            codigo, saida = dubles.publicar(pasta, midia, '--sem-voz')
        finally:
            pt.escrever_trava = real
        assert codigo == 1, saida
        assert 'trava' in saida and 'No space left' in saida and 'nada foi tocado' in saida, saida
        assert not trava.exists(), 'a trava que não pôde ser escrita foi apagada'
        assert dubles.cliente.consultas == [] and dubles.comandos == []
        # (2) Ctrl+C logo depois da criação: a interrupção sobe, a trava não fica.
        pt.escrever_trava = interrompe
        try:
            try:
                dubles.publicar(pasta, midia, '--sem-voz')
            except KeyboardInterrupt:
                pass
            else:
                raise AssertionError('a interrupção deveria ter subido')
        finally:
            pt.escrever_trava = real
        assert not trava.exists()
        assert dubles.cliente.consultas == [] and dubles.comandos == []
        # (3) A trava de outra publicação fica como está (a escrita nem roda).
        trava.write_text(TRAVA_DE_OUTRA, encoding='utf-8')
        chamadas = []
        pt.escrever_trava = lambda *a: chamadas.append(a) or falha(*a)
        try:
            codigo, saida = dubles.publicar(pasta, midia, '--sem-voz')
        finally:
            pt.escrever_trava = real
        assert codigo == 1 and 'outra publicação' in saida, saida
        assert chamadas == [] and trava.read_text(encoding='utf-8') == TRAVA_DE_OUTRA
        # (4) Nada ficou preso: a publicação seguinte passa e solta a trava.
        trava.unlink()
        assert dubles.publicar(pasta, midia, '--sem-voz')[0] == 0
        assert not trava.exists()


def teste_duas_publicacoes_ao_mesmo_tempo_a_segunda_recusa():
    """R8-N (N1 da re-revisão): a segunda publicação, lançada enquanto a
    primeira está no meio (aqui, de dentro do primeiro HEAD dela) e com um
    vídeo DIFERENTE para a mesma chave, acha a trava e recusa sem tocar em
    nada; a primeira termina, e o R2 tem só o conteúdo dela."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        midia = dubles.midia()
        pasta = entrega_valida(tmp)
        outra = Path(tmp) / 'outra-entrega'
        shutil.copytree(pasta, outra)
        shutil.copyfile(midia_sintetica()['outro'], outra / '01-catolico.mp4')
        segunda = []
        consultar = dubles.cliente.head_object

        def head_object(Bucket, Key):  # noqa: N803
            if not segunda:
                segunda.append(dubles.publicar(outra, midia, '--sem-voz'))
            return consultar(Bucket, Key)

        dubles.cliente.head_object = head_object
        codigo, saida = dubles.publicar(pasta, midia, '--sem-voz')
        assert codigo == 0, saida
        codigo2, saida2 = segunda[0]
        assert codigo2 == 1 and '.publicando.trava' in saida2, saida2
        assert len(dubles.cliente.envios) == 4
        assert dubles.cliente.objetos['video/t1/01-catolico.mp4'] == \
            ((pasta / '01-catolico.mp4').stat().st_size, sha256_de(pasta / '01-catolico.mp4'))
        assert not (midia / '.publicando.trava').exists()


def teste_simular_nao_cria_nem_olha_a_trava():
    """A trava é da rodada REAL: a simulação (numa pasta temporária) nem a
    cria nem a olha."""
    with tempfile.TemporaryDirectory() as tmp:
        midia = Path(tmp) / 'midia'
        midia.mkdir()
        (midia / '.publicando.trava').write_text(TRAVA_DE_OUTRA, encoding='utf-8')
        codigo, saida = publicar(entrega_valida(tmp), midia)
        assert codigo == 0, saida
        assert (midia / '.publicando.trava').read_text(encoding='utf-8') == TRAVA_DE_OUTRA


def teste_envio_negado_com_caminho_longo_mantem_o_codigo_do_erro():
    """R8-P: o boto3 de verdade embrulha o ClientError do envio num
    S3UploadFailedError ("Failed to upload <caminho local> to <balde>/<chave>:
    An error occurred (AccessDenied)..."); com o caminho da entrega longo, o
    código ficava depois do corte de 300. O diagnóstico o traz na frente,
    tirado do ClientError de dentro — e continua sem nada da conta."""
    from botocore.exceptions import ClientError
    negado = ClientError({'Error': {'Code': 'AccessDenied',
                                    'Message': f'negado para {CONTA}.r2.cloudflarestorage.com'}},
                         'PutObject')
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        dubles.cliente = ClienteQueFalha('upload_file', negado)
        midia = dubles.midia()
        pasta = entrega_valida(tmp, nome='entrega-' + 'a' * 140)
        antes = _arvore(midia)
        codigo, saida = dubles.publicar(pasta, midia, '--sem-voz', '--r2-prefixo', 'teste/midia/')
        assert codigo == 1, saida
        linha = next(linha for linha in saida.splitlines() if 'o envio falhou' in linha)
        assert 'S3UploadFailedError (AccessDenied): Failed to upload' in linha, linha
        assert len(f'Failed to upload {pasta / "01-catolico.mp4"} to manhadefe-video/teste/midia/'
                   'video/t1/01-catolico.mp4: An error occurred (') > pt.LIMITE_DA_MENSAGEM - 30, \
            'o caminho é longo o bastante para o código cair depois do corte'
        nada_da_conta_em(saida)
        assert _arvore(midia) == antes


def teste_re_head_que_ja_mostra_a_chave_para_antes_de_subir():
    """R8-P: entre o plano e o envio, a chave aparece no R2 (outra
    publicação): o HEAD logo antes do envio a vê — RuntimeError, nada sobe,
    o objeto que apareceu fica como está, nada é escrito."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        dubles.cliente = ClienteQueAparece('teste/midia/video/t1/01-catolico.mp4')
        midia = dubles.midia()
        antes = _arvore(midia)
        codigo, saida = dubles.publicar(entrega_valida(tmp), midia, '--sem-voz',
                                        '--r2-prefixo', 'teste/midia/')
        assert codigo == 1, saida
        assert 'RuntimeError' in saida and 'apareceu no R2 durante a publicação' in saida, saida
        assert dubles.cliente.envios == []
        assert dubles.cliente.objetos == {'teste/midia/video/t1/01-catolico.mp4': (123, 'c' * 64)}
        assert _arvore(midia) == antes and dubles.comandos == []


def teste_head_depois_do_envio_com_outro_sha256_para_antes_de_escrever():
    """R8-P: depois do envio, o R2 mostra outro sha256 — exit 1, nada
    escrito na raiz de mídia."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        dubles.cliente = ClienteQueCorrompe()
        midia = dubles.midia()
        antes = _arvore(midia)
        codigo, saida = dubles.publicar(entrega_valida(tmp), midia, '--sem-voz')
        assert codigo == 1, saida
        assert 'depois do envio, o R2 não mostra o mesmo tamanho e sha256' in saida, saida
        assert len(dubles.cliente.envios) == 1, 'parou no primeiro'
        assert _arvore(midia) == antes and dubles.comandos == []


def teste_envio_leva_content_type_video_mp4_e_o_sha256_nos_metadados():
    """R8-P: cada envio leva ContentType video/mp4 e o sha256 do arquivo nos
    metadados (é por ele que a chave é reconhecida depois)."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        midia = dubles.midia()
        pasta = entrega_valida(tmp)
        codigo, saida = dubles.publicar(pasta, midia, '--sem-voz')
        assert codigo == 0, saida
        esperados = {f'video/t1/{nn}-{t}.mp4': sha256_de(pasta / f'{nn}-{t}.mp4')
                     for nn in ('01', '02') for t in ('catolico', 'evangelico')}
        assert [chave for chave, _ in dubles.cliente.envios] == list(esperados)
        for chave, extra in dubles.cliente.envios:
            assert extra == {'ContentType': 'video/mp4', 'Metadata': {'sha256': esperados[chave]}}, \
                (chave, extra)


def teste_descrever_erro_limpa_antes_de_cortar():
    """R8-P: o corte em 300 vem DEPOIS da limpeza — o endpoint que atravessa
    a posição 300 não deixa pedaço do id da conta."""
    cabeca = 'RuntimeError: '
    texto = 'x' * (280 - len(cabeca)) + ENDPOINT + '/manhadefe-video/video/t1/01-catolico.mp4 '
    texto += 'y' * (400 - len(cabeca) - len(texto))
    completo = f'{cabeca}{texto}'
    assert len(completo) == 400 and completo.index(ENDPOINT) == 280
    assert completo.index(ENDPOINT) < pt.LIMITE_DA_MENSAGEM < completo.index(ENDPOINT) + len(ENDPOINT)
    descricao = pt.descrever_erro(RuntimeError(texto), chaves_falsas())
    assert len(descricao) <= pt.LIMITE_DA_MENSAGEM
    assert CONTA[:8] not in descricao and 'https://' not in descricao, descricao
    # O marcador (16 caracteres, de 280 a 295) cabe inteiro antes do corte.
    assert descricao.endswith('<endpoint do R2>/man'), descricao


# ---------------------------------------------------------------------------
# A temporada de teste t0 (o passeio no emulador da Task 9)
# ---------------------------------------------------------------------------

def teste_temporada_de_teste_t0_passa_na_conferencia_do_publicar():
    import temporada_de_teste as tt
    with tempfile.TemporaryDirectory() as tmp:
        saida = Path(tmp) / 't0'
        assert tt.main([str(saida), '--inicio', '2026-10-21']) == 0
        assert sorted(p.name for p in saida.iterdir()) == [
            '01-catolico.mp4', '01-evangelico.mp4', '01.srt', '01.webp',
            '02-catolico.mp4', '02-evangelico.mp4', '02.srt', '02.webp', 'temporada.json']
        temporada = json.loads((saida / 'temporada.json').read_text(encoding='utf-8'))
        assert temporada['id'] == 't0'
        assert [c['data'] for c in temporada['capitulos']] == ['2026-10-21', '2026-10-22']
        # Os textos são os de dois cartões reais do app.
        for c, cartao in zip(temporada['capitulos'], ('comum-001', 'comum-002')):
            real = json.loads((pt.APP_PADRAO / 'assets' / 'content' / 'cartoes' / f'{cartao}.json')
                              .read_text(encoding='utf-8'))
            for campo in ('referenciaBiblica', 'versiculo', 'reflexao', 'oracao'):
                assert c[campo] == real[campo], (cartao, campo)
            assert c['duracaoS'] == 10
        # As duas versões de cada capítulo são vídeos diferentes (o passeio
        # vê qual tocou).
        assert sha256_de(saida / '01-catolico.mp4') != sha256_de(saida / '01-evangelico.mp4')
        # Passa na conferência e na publicação simulada.
        entrega, problemas = pt.conferir_entrega(saida)
        assert entrega is not None and problemas == [], problemas
        codigo, texto = publicar(saida, Path(tmp) / 'midia')
        assert codigo == 0, texto
        indice = json.loads((Path(tmp) / 'midia' / 'novela' / 'temporadas.json')
                            .read_text(encoding='utf-8'))
        assert [(t['id'], t['inicio'], t['fim']) for t in indice['temporadas']] == \
               [('t0', '2026-10-21', '2026-10-22')]
        # Pasta de saída com arquivos: recusa, sem misturar entregas.
        try:
            tt.main([str(saida), '--inicio', '2026-10-21'])
        except SystemExit as e:
            assert e.code != 0 and 'vazia' in str(e.code), e.code
        else:
            raise AssertionError('deveria ter recusado a pasta com arquivos')
        # FM5: --versoes catolico monta a entrega de uma versão só (o
        # temporada.json com "versoes"), que publica do mesmo jeito.
        uma = Path(tmp) / 't0-uma-versao'
        assert tt.main([str(uma), '--inicio', '2026-10-21', '--versoes', 'catolico']) == 0
        assert sorted(p.name for p in uma.iterdir()) == [
            '01-catolico.mp4', '01.srt', '01.webp', '02-catolico.mp4', '02.srt', '02.webp',
            'temporada.json']
        temporada = json.loads((uma / 'temporada.json').read_text(encoding='utf-8'))
        assert temporada['versoes'] == ['catolico']
        entrega, problemas = pt.conferir_entrega(uma)
        assert entrega is not None and problemas == [], problemas
        assert entrega.versoes == ('catolico',)
        codigo, texto = publicar(uma, Path(tmp) / 'midia-uma-versao')
        assert codigo == 0, texto
        t0 = json.loads((Path(tmp) / 'midia-uma-versao' / 'novela' / 't0.json')
                        .read_text(encoding='utf-8'))
        video = t0['capitulos'][0]['video']
        assert video['catolico'] == video['evangelico']
        assert video['catolico']['arquivo'] == 'video/t0/01-catolico.mp4'
        # --versoes fora do formato: recusa antes de montar.
        try:
            tt.main([str(Path(tmp) / 't0-ruim'), '--inicio', '2026-10-21', '--versoes', 'bispo'])
        except SystemExit as e:
            assert e.code != 0 and 'versoes' in str(e.code), e.code
        else:
            raise AssertionError('deveria ter recusado --versoes bispo')
        assert not (Path(tmp) / 't0-ruim').exists()


# ---------------------------------------------------------------------------
# O modo espanhol: --sabor es (Task 18 do plano de 30/11)
# ---------------------------------------------------------------------------

BASE_ES = 'https://videos.exemplo.invalid/es/'
# O que todo teste do espanhol passa à publicação simulada (o --videos-base
# depois do BASE do publicar(): o último vale).
COM_SABOR_ES = ('--sabor', 'es', '--videos-base', BASE_ES)

REFLEXAO_ES = ('José guardaba los sueños en el pecho y esperaba. Sus hermanos no entendían la '
               'túnica ni su paciencia. Hoy, mira tu casa con calma. ¿Hay alguien esperando una '
               'palabra buena? Dila antes de que termine el día, sin prisa y sin miedo.')  # 42 palavras

SRT_ES = ('1\n00:00:00,200 --> 00:00:01,800\nEn el principio, la promesa.\n\n'
          '2\n00:00:01,800 --> 00:00:03,600\nY la esperanza de José.\n')


def capitulo_es(n, data, duracao=4):
    return {'n': n, 'data': data, 'titulo': f'El soñador, parte {n}',
            'gancho': '¿Un padre, doce hijos y una túnica?',
            'referenciaBiblica': 'Génesis 37,3',
            'versiculo': 'Israel amaba a José más que a todos sus otros hijos.',
            'reflexao': REFLEXAO_ES,
            'oracao': 'Señor, cuida de mi familia y enséñanos a amar. Amén.',
            'duracaoS': duracao}


def entrega_es(tmp, capitulos=2, inicio='2026-12-20', id_='t1', titulo='José de Egipto',
               nome='entrega-es'):
    """Uma entrega espanhola que passa: "versoes": ["catolico"], só os
    NN-catolico.mp4, os textos em espanhol; só o capítulo 1 tem legenda."""
    m = midia_sintetica()
    pasta = Path(tmp) / nome
    pasta.mkdir(parents=True)
    escrever_temporada(pasta, {'id': id_, 'titulo': titulo, 'inicio': inicio,
                               'versoes': ['catolico'],
                               'capitulos': [capitulo_es(n, d)
                                             for n, d in enumerate(datas(inicio, capitulos), 1)]})
    for n in range(1, capitulos + 1):
        shutil.copyfile(m['catolico'], pasta / f'{n:02d}-catolico.mp4')
        shutil.copyfile(m['capa'], pasta / f'{n:02d}.webp')
    (pasta / '01.srt').write_text(SRT_ES, encoding='utf-8', newline='')
    return pasta


def publicar_es(pasta, midia, *extra, videos_base=BASE_ES):
    """publicar() com --sabor es."""
    return publicar(pasta, midia, '--sabor', 'es', *extra, videos_base=videos_base)


def _resumo_es(id_, inicio, fim, capitulos):
    return {**_resumo(id_, inicio, fim, capitulos), 'arquivo': f'es/novela/{id_}.json'}


def _ler_json(caminho):
    return json.loads(Path(caminho).read_text(encoding='utf-8'))


def _gravar(midia, relativo, texto):
    caminho = Path(midia) / relativo
    caminho.parent.mkdir(parents=True, exist_ok=True)
    caminho.write_text(texto, encoding='utf-8')


def _portugues_na_raiz(midia):
    """Uma raiz de mídia com a novela do português publicada — a t1, NAS
    MESMAS DATAS e com o MESMO id da t1 espanhola de entrega_es — e com o
    es/santos/ de outra Task: o que o modo espanhol nunca toca."""
    _gravar(midia, 'novela/temporadas.json', json.dumps(
        {'versao': 1, 'videos': BASE,
         'temporadas': [_resumo('t1', '2026-12-20', '2026-12-26', 7)]}))
    _gravar(midia, 'novela/t1.json', '{"id": "t1"}')
    _gravar(midia, 'novela/t1c1.srt', SRT_VALIDO)
    _gravar(midia, 'narracao/catolico/t1c1.m4a', 'voz do português')
    _gravar(midia, 'narracao/evangelico/t1c1.m4a', 'voz do português, evangélica')
    _gravar(midia, 'manifesto.json', '{"versao": 1, "arquivos": {}}')
    _gravar(midia, 'es/santos/12-12.m4a', 'o santo do dia, em espanhol')
    (Path(midia) / 'imagens').mkdir(parents=True, exist_ok=True)
    shutil.copyfile(midia_sintetica()['capa'], Path(midia) / 'imagens' / 't1c1.webp')


def _fora_do_espanhol(midia):
    """{caminho: sha256} de todo arquivo da raiz fora de es/ e do
    manifesto-es.json — o que o modo espanhol não pode mudar nem criar."""
    return {p.relative_to(midia).as_posix(): sha256_de(p) for p in Path(midia).rglob('*')
            if p.is_file() and not p.relative_to(midia).as_posix().startswith('es/')
            and p.relative_to(midia).as_posix() != 'manifesto-es.json'}


def teste_espanhol_simular_escreve_es_novela_e_es_imagens_nos_caminhos_do_contrato():
    """Task 18: com --sabor es, a temporada vai para es/novela/<t>.json, a
    capa para es/imagens/<t>c<n>.webp e a legenda para
    es/novela/<t>c<n>.srt, com os caminhos que o app em espanhol cita
    (Temporada.parse com a pasta 'es/'): o índice, es/novela/<t>.json; o
    capítulo, assets/images/es/cartoes/<t>c<n>.webp e es/novela/<t>c<n>.srt;
    o vídeo, o MESMO video/<t>/<NN>-catolico.mp4 nas duas tradições (sem
    es/: o es/ está na base). No R2, a chave leva o es/ na frente. Nem
    manifesto.json, nem voz do português, nem nada fora de es/."""
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_es(tmp)
        midia = Path(tmp) / 'midia'
        codigo, saida = publicar_es(pasta, midia)
        assert codigo == 0, saida
        escritos = sorted(p.relative_to(midia).as_posix() for p in midia.rglob('*') if p.is_file())
        assert escritos == ['es/imagens/t1c1.webp', 'es/imagens/t1c2.webp', 'es/novela/t1.json',
                            'es/novela/t1c1.srt', 'es/novela/temporadas.json'], escritos
        bruto = (midia / 'es' / 'novela' / 't1.json').read_bytes()
        assert not bruto.startswith(b'\xef\xbb\xbf') and b'\r' not in bruto
        assert bruto.decode('utf-8').startswith('{\n  "id": "t1",\n'), 'indentação de 2 espaços'
        temporada = json.loads(bruto.decode('utf-8'))
        assert sorted(temporada) == ['capitulos', 'id', 'inicio', 'titulo'], sorted(temporada)
        assert (temporada['id'], temporada['titulo'], temporada['inicio']) == \
               ('t1', 'José de Egipto', '2026-12-20')
        c1, c2 = temporada['capitulos']
        assert (c1['id'], c1['n'], c1['data']) == ('t1c1', 1, '2026-12-20')
        assert (c2['id'], c2['n'], c2['data']) == ('t1c2', 2, '2026-12-21')
        assert c1['capa'] == 'assets/images/es/cartoes/t1c1.webp'
        assert c2['capa'] == 'assets/images/es/cartoes/t1c2.webp'
        assert c1['legenda'] == 'es/novela/t1c1.srt'
        assert 'legenda' not in c2, 'sem SRT, sem legenda'
        for c in (c1, c2):
            for campo in ('titulo', 'gancho', 'referenciaBiblica', 'versiculo', 'reflexao',
                          'oracao', 'duracaoS'):
                assert c[campo] == capitulo_es(c['n'], c['data'])[campo], campo
            fonte = pasta / f'{c["n"]:02d}-catolico.mp4'
            esperado = {'arquivo': f'video/t1/{c["n"]:02d}-catolico.mp4',
                        'bytes': fonte.stat().st_size, 'sha256': sha256_de(fonte)}
            assert c['video'] == {'catolico': esperado, 'evangelico': esperado}, c['video']
        assert _ler_json(midia / 'es' / 'novela' / 'temporadas.json') == {
            'versao': 1, 'videos': BASE_ES, 'temporadas': [
                {'id': 't1', 'titulo': 'José de Egipto', 'inicio': '2026-12-20',
                 'fim': '2026-12-21', 'capitulos': 2, 'arquivo': 'es/novela/t1.json'}]}
        assert (midia / 'es' / 'imagens' / 't1c1.webp').read_bytes() == (pasta / '01.webp').read_bytes()
        assert (midia / 'es' / 'imagens' / 't1c2.webp').read_bytes() == (pasta / '02.webp').read_bytes()
        assert (midia / 'es' / 'novela' / 't1c1.srt').read_bytes() == (pasta / '01.srt').read_bytes()
        resumo = saida.split('== resumo')[1]
        # O R2: a chave leva o es/ (o mesmo lugar do código que dá a pasta).
        for nn in ('01', '02'):
            assert f'\n  es/video/t1/{nn}-catolico.mp4  ' in resumo, resumo
        assert 'evangelico.mp4' not in resumo, 'nenhum vídeo evangélico'
        assert 'só católico' in resumo, resumo
        # O manifesto e o lint do espanhol; nada da voz do português.
        assert 'gerar_manifesto.dart' in saida and '--sabor=es' in saida, saida
        assert f'--manifesto={midia / "manifesto-es.json"}' in saida, saida
        for ferramenta in ('texto_narrado.dart', 'narrar.py', 'conferir_stt.py'):
            assert ferramenta not in saida, ferramenta
        # A voz dos capítulos: a que falta e o comando do passo 8.
        assert 'es/narracao/catolico/t1c1.m4a' in resumo and 'es/narracao/catolico/t1c2.m4a' in resumo
        assert 'narracao_es.py --temporadas' in resumo and str(midia / 'es' / 'novela') in resumo
        assert 'conferir_servidor.py' in resumo and '--manifesto manifesto-es.json' in resumo
        assert 'push SÓ com OK do Gregory' in saida
        # Republicar: nada sobe (o es/novela/t1.json publicado já os tem).
        codigo, saida = publicar_es(pasta, midia)
        assert codigo == 0 and 'novo: 0, já estava: 2' in saida, saida


def teste_espanhol_nao_mexe_no_portugues_e_no_r2_so_toca_es_video():
    """Review Focus 6 da Task 18: numa raiz com a novela do português (a t1
    nas mesmas datas e com o mesmo id), a publicação espanhola de verdade
    (dublês) não muda nem cria NENHUM arquivo fora de es/ e do
    manifesto-es.json; no R2, toda chave consultada ou enviada começa com
    es/video/ — o objeto do português video/t1/01-catolico.mp4, com outro
    conteúdo, não é consultado, não é "trocado" nem tocado. Roda só o
    manifesto e o lint do espanhol; nenhuma ferramenta da voz é exigida
    nem roda. A base sai da do português + es/."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        midia = dubles.midia()
        _portugues_na_raiz(midia)
        # Sem as ferramentas da voz: o espanhol não as usa.
        for script in ('narrar.py', 'conferir_stt.py'):
            (midia / 'ferramentas' / script).unlink()
        (dubles.app / 'tool' / 'midia' / 'texto_narrado.dart').unlink()
        dubles.cliente.objetos['video/t1/01-catolico.mp4'] = (123, 'c' * 64)
        antes = _fora_do_espanhol(midia)
        santo = sha256_de(midia / 'es' / 'santos' / '12-12.m4a')
        pasta = entrega_es(tmp)
        codigo, saida = dubles.publicar(pasta, midia, '--sabor', 'es')
        assert codigo == 0, saida
        assert _fora_do_espanhol(midia) == antes, 'o português mudou'
        assert sha256_de(midia / 'es' / 'santos' / '12-12.m4a') == santo
        assert not (midia / pt.TRAVA).exists()
        # O R2: só es/video/.
        assert [k for k, _ in dubles.cliente.envios] == ['es/video/t1/01-catolico.mp4',
                                                          'es/video/t1/02-catolico.mp4']
        assert dubles.cliente.consultas, 'consultou o R2'
        assert all(k.startswith('es/video/') for k in dubles.cliente.consultas), \
            dubles.cliente.consultas
        assert dubles.cliente.objetos['video/t1/01-catolico.mp4'] == (123, 'c' * 64)
        assert dubles.cliente.apagados == []
        assert 'novo: 2, já estava: 0, trocado (chave nova): 0' in saida, saida
        # A URL pública: a base do português + es/ (a do app em espanhol).
        assert dubles.urls == [BASE_ES + 'video/t1/01-catolico.mp4',
                               BASE_ES + 'video/t1/02-catolico.mp4'], dubles.urls
        assert _ler_json(midia / 'es' / 'novela' / 'temporadas.json')['videos'] == BASE_ES
        # Só o manifesto e o lint do espanhol, na raiz do app.
        assert dubles.ferramentas() == ['gerar_manifesto.dart', 'lint_conteudo.dart']
        (manifesto, cwd_manifesto), (lint, cwd_lint) = dubles.comandos
        assert manifesto[1:] == ['run', 'tool/midia/gerar_manifesto.dart', str(midia), '--sabor=es']
        assert lint[1:] == ['run', 'tool/lint_conteudo.dart', '--sabor=es',
                            f'--manifesto={midia / "manifesto-es.json"}']
        assert Path(cwd_manifesto) == dubles.app == Path(cwd_lint)
        assert 'es/novela/t1.json' in _ler_json(midia / 'manifesto-es.json')['arquivos']
        # O resumo: a voz que falta, o comando do passo 8, a conferência do servidor.
        resumo = saida.split('== resumo')[1]
        assert 'es/narracao/catolico/t1c1.m4a' in resumo and 'narracao_es.py --temporadas' in resumo
        assert '--manifesto manifesto-es.json' in resumo
        assert 'manifesto-es.json refeito' in resumo, resumo
        # De novo: nada sobe, nada do português muda.
        dubles.comandos.clear()
        codigo, saida = dubles.publicar(pasta, midia, '--sabor', 'es')
        assert codigo == 0 and 'novo: 0, já estava: 2' in saida, saida
        assert len(dubles.cliente.envios) == 2
        assert _fora_do_espanhol(midia) == antes
        assert all(k.startswith('es/video/') for k in dubles.cliente.consultas)


def teste_espanhol_a_voz_do_portugues_nunca_roda_nem_grava_mesmo_sem_o_sem_voz_ligado():
    """Ruling 49 (M4), defesa em profundidade: que a voz do português nunca
    rode no espanhol não pode depender só do `args.sem_voz = True` do
    _argumentos. Aqui um caminho que pula essa guarda (sem_voz falso, motor
    dado) publica a t1 espanhola — com os MESMOS ids da t1 do português —
    numa raiz que tem a voz do português e as ferramentas da voz: nada de
    texto_narrado.dart, narrar.py nem conferir_stt.py roda, e nada muda nem
    aparece fora de es/ (em narracao/, os dois .m4a do português, intactos)."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        midia = dubles.midia()  # com narrar.py e conferir_stt.py: a voz PODERIA rodar
        _portugues_na_raiz(midia)
        antes = _fora_do_espanhol(midia)
        original = pt._argumentos

        def sem_a_guarda_do_argumentos(argv):
            args = original(argv)
            args.sem_voz = False
            args.motor = 'microsoft'
            return args

        pt._argumentos = sem_a_guarda_do_argumentos
        try:
            codigo, saida = dubles.publicar(entrega_es(tmp), midia, '--sabor', 'es')
        finally:
            pt._argumentos = original
        assert codigo == 0, saida
        assert dubles.ferramentas() == ['gerar_manifesto.dart', 'lint_conteudo.dart'], \
            dubles.ferramentas()
        for ferramenta in ('texto_narrado.dart', 'narrar.py', 'conferir_stt.py'):
            assert ferramenta not in saida, ferramenta
        assert _fora_do_espanhol(midia) == antes, 'o português mudou'
        assert sorted(p.relative_to(midia).as_posix() for p in (midia / 'narracao').rglob('*')
                      if p.is_file()) == ['narracao/catolico/t1c1.m4a',
                                          'narracao/evangelico/t1c1.m4a']
        assert not list((midia / 'es').rglob('*.m4a')) or \
            all('santos' in p.as_posix() for p in (midia / 'es').rglob('*.m4a')), \
            'nenhuma voz gravada em es/ também'
        resumo = saida.split('== resumo')[1]
        assert 'es/narracao/catolico/t1c1.m4a' in resumo, 'a voz que falta, como sempre'


def teste_espanhol_r2_prefixo_substituir_videos_e_trava():
    """As regras de sempre, com o es/ no meio: o --r2-prefixo vem antes
    (teste/midia/es/video/...); o vídeo trocado nunca é sobrescrito — sem
    --substituir-videos, recusa; com ela, a chave versionada, com o velho
    intocado; a trava de outra publicação recusa; a URL pública confere."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        midia = dubles.midia()
        pasta = entrega_es(tmp)
        argumentos = ('--sabor', 'es', '--r2-prefixo', 'teste/midia/')
        codigo, saida = dubles.publicar(pasta, midia, *argumentos)
        assert codigo == 0, saida
        assert [k for k, _ in dubles.cliente.envios] == [
            'teste/midia/es/video/t1/01-catolico.mp4', 'teste/midia/es/video/t1/02-catolico.mp4']
        assert all(k.startswith('teste/midia/es/video/') for k in dubles.cliente.consultas)
        # Sem índice nenhum: a Public Development URL + o prefixo + es/.
        base = 'https://pub-exemplo123.r2.dev/teste/midia/es/'
        assert _ler_json(midia / 'es' / 'novela' / 'temporadas.json')['videos'] == base
        assert dubles.urls == [base + 'video/t1/01-catolico.mp4', base + 'video/t1/02-catolico.mp4']
        velho = dubles.cliente.objetos['teste/midia/es/video/t1/01-catolico.mp4']
        # O vídeo trocado: recusa, nada sobe nem é escrito.
        shutil.copyfile(midia_sintetica()['outro'], pasta / '01-catolico.mp4')
        enviados, arvore = len(dubles.cliente.envios), _arvore(midia)
        codigo, saida = dubles.publicar(pasta, midia, *argumentos)
        assert codigo == 1, saida
        assert 'teste/midia/es/video/t1/01-catolico.mp4 (cap. 1, t1c1, 2026-12-20)' in saida, saida
        assert '--substituir-videos' in saida
        assert len(dubles.cliente.envios) == enviados and _arvore(midia) == arvore
        # Com a opção: a chave versionada; o velho fica.
        codigo, saida = dubles.publicar(pasta, midia, *argumentos, '--substituir-videos')
        assert codigo == 0, saida
        sha = sha256_de(pasta / '01-catolico.mp4')
        assert dubles.cliente.envios[-1][0] == f'teste/midia/es/video/t1/01-catolico-{sha[:8]}.mp4'
        assert dubles.cliente.objetos['teste/midia/es/video/t1/01-catolico.mp4'] == velho
        assert dubles.cliente.apagados == []
        t1 = _ler_json(midia / 'es' / 'novela' / 't1.json')
        for tradicao in ('catolico', 'evangelico'):
            assert t1['capitulos'][0]['video'][tradicao]['arquivo'] == \
                f'video/t1/01-catolico-{sha[:8]}.mp4'
        # A URL pública que não confere: para antes de escrever.
        dubles.publico = {f'teste/midia/es/video/t1/01-catolico-{sha[:8]}.mp4': 1}
        arvore = _arvore(midia)
        codigo, saida = dubles.publicar(pasta, midia, *argumentos)
        assert codigo == 1 and 'URL pública' in saida, saida
        assert _arvore(midia) == arvore
        dubles.publico = {}
        # A trava de outra publicação: recusa na hora.
        (midia / pt.TRAVA).write_text(TRAVA_DE_OUTRA, encoding='utf-8')
        dubles.cliente.consultas.clear()
        codigo, saida = dubles.publicar(pasta, midia, *argumentos)
        assert codigo == 1 and 'trava' in saida, saida
        assert dubles.cliente.consultas == []


def teste_espanhol_base_dos_videos_termina_em_es():
    """A base "videos" do espanhol: --videos-base; senão a do índice
    espanhol; senão a do índice do português + es/; senão a Public
    Development URL + prefixo + es/. Sempre terminando em es/ (onde os
    vídeos do espanhol sobem); igual à do português, recusa."""
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_es(tmp)

        def base_publicada(midia, *extra, videos_base=None):
            codigo, saida = publicar_es(pasta, midia, *extra, videos_base=videos_base)
            assert codigo == 0, saida
            return _ler_json(Path(midia) / 'es' / 'novela' / 'temporadas.json')['videos']

        # Sem índice nenhum (simulação, que nunca lê o arquivo de chaves): o marcador.
        assert base_publicada(Path(tmp) / 'm1') == '<Public Development URL>/es/'
        assert base_publicada(Path(tmp) / 'm2', '--r2-prefixo', 'teste/midia/') == \
            '<Public Development URL>/teste/midia/es/'
        # Com o índice do português: a base dele + es/.
        _gravar(Path(tmp) / 'm3', 'novela/temporadas.json', json.dumps(
            {'versao': 1, 'videos': 'https://video.manhadefe.com.br/', 'temporadas': []}))
        assert base_publicada(Path(tmp) / 'm3') == 'https://video.manhadefe.com.br/es/'
        # O índice espanhol manda sobre o do português; --videos-base, sobre os dois.
        _gravar(Path(tmp) / 'm3', 'es/novela/temporadas.json', json.dumps(
            {'versao': 1, 'videos': 'https://outro.exemplo.invalid/es/', 'temporadas': []}))
        assert base_publicada(Path(tmp) / 'm3') == 'https://outro.exemplo.invalid/es/'
        assert base_publicada(Path(tmp) / 'm3', videos_base='https://mais.exemplo.invalid/es') == \
            'https://mais.exemplo.invalid/es/'
        # Sem es/ no fim: recusa (de qualquer origem).
        deve_recusar(pasta, Path(tmp) / 'm4', 'não termina no prefixo do R2 (es/)',
                     extra=('--sabor', 'es', '--videos-base', 'https://video.manhadefe.com.br/'))
        _gravar(Path(tmp) / 'm5', 'es/novela/temporadas.json', json.dumps(
            {'versao': 1, 'videos': 'https://video.manhadefe.com.br/', 'temporadas': []}))
        deve_recusar(pasta, Path(tmp) / 'm5', 'não termina no prefixo do R2 (es/)',
                     extra=('--sabor', 'es'))
        deve_recusar(pasta, Path(tmp) / 'm6', 'não termina no prefixo do R2 (teste/midia/es/)',
                     extra=(*COM_SABOR_ES, '--r2-prefixo', 'teste/midia/'))
        # Igual à do português: recusa (o app em espanhol tocaria os vídeos do português).
        _gravar(Path(tmp) / 'm7', 'novela/temporadas.json', json.dumps(
            {'versao': 1, 'videos': 'https://estranho.exemplo.invalid/es/', 'temporadas': []}))
        saida = deve_recusar(pasta, Path(tmp) / 'm7', 'mesma do português',
                             extra=('--sabor', 'es', '--videos-base',
                                    'https://estranho.exemplo.invalid/es/'))
        assert '1 problema(s)' in saida, saida
        # Em produção (sem --r2-prefixo), a base com teste/ recusa, como no português.
        deve_recusar(pasta, Path(tmp) / 'm8', 'é de teste',
                     extra=('--sabor', 'es', '--videos-base', 'https://x.exemplo.invalid/teste/es/'))


def teste_espanhol_so_catolico_e_os_textos_do_espanhol():
    """A entrega espanhola: "versoes" exatamente ["catolico"] — ausente, com
    a evangélica ou só ela, recusa ("o app em espanhol é só católico: um
    vídeo por capítulo"); o NN-evangelico.mp4 sobrando, recusa. Os textos:
    a oração termina em «Amén.» («Amém.» é do português); o versículo até
    173 caracteres; a reflexão de 40 a 110 palavras (Ruling 45, o lint do
    espanhol); o «?» e o «!» com o «¿» e o «¡» que os abrem; as outras
    réguas, as de sempre."""
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_es(tmp)
        midia = Path(tmp) / 'midia'
        for ruim in (None, ['catolico', 'evangelico'], ['evangelico']):
            editar_temporada(pasta, lambda t, ruim=ruim: t.pop('versoes') if ruim is None
                             else t.update(versoes=ruim))
            saida = deve_recusar(pasta, midia, 'o app em espanhol é só católico: um vídeo por '
                                               'capítulo', extra=COM_SABOR_ES)
            assert '1 problema(s)' in saida, (ruim, saida)
        editar_temporada(pasta, lambda t: t.update(versoes=['catolico']))
        shutil.copyfile(pasta / '01-catolico.mp4', pasta / '01-evangelico.mp4')
        saida = deve_recusar(pasta, midia, 'cap. 1', '01-evangelico.mp4', 'só católico',
                             extra=COM_SABOR_ES)
        assert '1 problema(s)' in saida, saida
        (pasta / '01-evangelico.mp4').unlink()

        def com(**campos):
            editar_temporada(pasta, lambda t: t['capitulos'][0].update(campos))

        com(oracao='Señor, cuida de mi familia. Amém.')
        deve_recusar(pasta, midia, 'cap. 1: a oração tem de terminar em "Amén."',
                     extra=COM_SABOR_ES)
        com(oracao=capitulo_es(1, '')['oracao'])
        com(versiculo='a' * 173 + '  ')                    # medido aparado
        assert publicar_es(pasta, midia)[0] == 0, 'o versículo de 173 caracteres passa'
        com(versiculo='a' * 174)
        deve_recusar(pasta, midia, 'versículo com 174 caracteres', 'é 173', extra=COM_SABOR_ES)
        com(versiculo=capitulo_es(1, '')['versiculo'], reflexao=' '.join(['amor'] * 110))
        assert publicar_es(pasta, midia)[0] == 0, 'a reflexão de 110 palavras passa'
        com(reflexao=' '.join(['amor'] * 111))
        deve_recusar(pasta, midia, 'reflexão com 111 palavras', '40 a 110', extra=COM_SABOR_ES)
        com(reflexao=' '.join(['amor'] * 39))
        deve_recusar(pasta, midia, 'reflexão com 39 palavras', extra=COM_SABOR_ES)
        com(reflexao='amor — paz — fe — ' + ' '.join(['amor'] * 40))
        deve_recusar(pasta, midia, 'travessões', extra=COM_SABOR_ES)
        com(reflexao=REFLEXAO_ES, gancho='Un padre, doce hijos y una túnica?')
        deve_recusar(pasta, midia, 'cap. 1', 'gancho', '«?» sem o «¿»', extra=COM_SABOR_ES)
        com(gancho=capitulo_es(1, '')['gancho'], titulo='El sueño!')
        deve_recusar(pasta, midia, 'cap. 1', 'titulo', '«!» sem o «¡»', extra=COM_SABOR_ES)
        com(titulo='¡El sueño! ¿Quién es? ¿De dónde viene?')
        assert publicar_es(pasta, midia)[0] == 0
    # A mesma régua no português não muda: 174 caracteres passam lá (180).
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_valida(tmp)
        editar_temporada(pasta, lambda t: t['capitulos'][0].update(versiculo='a' * 180))
        assert publicar(pasta, Path(tmp) / 'midia')[0] == 0


def teste_espanhol_erros_de_uso():
    """--motor e --refazer são da voz do português, que o espanhol não
    gera: com --sabor es, erro de uso (código 2), antes de tudo. --inicio
    só com --sabor es, e com uma data que exista."""
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_es(tmp)
        midia = Path(tmp) / 'midia'
        for extra, trechos in ((['--sabor', 'es', '--motor', 'microsoft'], ('--motor', 'espanhol')),
                               (['--sabor', 'es', '--refazer'], ('--refazer', 'espanhol')),
                               (['--inicio', '2027-01-05'], ('--inicio', '--sabor es')),
                               (['--sabor', 'pt', '--inicio', '2027-01-05'], ('--inicio', '--sabor es')),
                               (['--sabor', 'es', '--inicio', '2027-02-30'], ('--inicio', '2027-02-30')),
                               (['--sabor', 'pt-br'], ('--sabor', 'pt-br'))):
            erro = io.StringIO()
            with contextlib.redirect_stderr(erro):
                try:
                    publicar(pasta, midia, *extra, videos_base=BASE_ES)
                except SystemExit as e:
                    assert e.code == 2, (extra, e.code)
                else:
                    raise AssertionError(f'deveria ter recusado {extra}')
            for trecho in trechos:
                assert trecho in erro.getvalue(), (extra, trecho, erro.getvalue())
            assert not midia.exists(), extra
        # O --motor e o --refazer continuam valendo no português.
        assert publicar(entrega_valida(tmp), midia, '--motor', 'elevenlabs', '--refazer')[0] == 0


def teste_espanhol_inicio_refaz_as_datas_sem_mexer_na_entrega():
    """--inicio AAAA-MM-DD (só com --sabor es): o inicio e a data de cada
    capítulo, consecutivas a partir dele — na temporada e no índice
    publicados; a pasta da entrega não muda. Sem a opção, as datas da
    entrega são conferidas como sempre."""
    with tempfile.TemporaryDirectory() as tmp:
        pasta = entrega_es(tmp)
        # Uma data fora da sequência na entrega: o --inicio refaz todas.
        editar_temporada(pasta, lambda t: t['capitulos'][1].update(data='2026-12-25'))
        antes = {p.name: sha256_de(p) for p in pasta.iterdir()}
        deve_recusar(pasta, Path(tmp) / 'sem', 'cap. 2: data 2026-12-25', extra=COM_SABOR_ES)
        midia = Path(tmp) / 'midia'
        codigo, saida = publicar_es(pasta, midia, '--inicio', '2027-01-05')
        assert codigo == 0, saida
        assert {p.name: sha256_de(p) for p in pasta.iterdir()} == antes, 'a entrega mudou'
        t1 = _ler_json(midia / 'es' / 'novela' / 't1.json')
        assert t1['inicio'] == '2027-01-05'
        assert [c['data'] for c in t1['capitulos']] == ['2027-01-05', '2027-01-06']
        resumo = _ler_json(midia / 'es' / 'novela' / 'temporadas.json')['temporadas'][0]
        assert (resumo['inicio'], resumo['fim']) == ('2027-01-05', '2027-01-06')
        assert 'de 2027-01-05 a 2027-01-06' in saida, saida


def teste_espanhol_guardas_do_indice_leem_es_novela():
    """As guardas do índice (ids únicos, nenhuma sobreposição, a temporada
    em curso no último commit ainda citada) leem o es/novela/temporadas.json:
    a temporada do português em curso hoje não conta, e a sobreposição
    com o português também não (são apps diferentes)."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp)
        midia = dubles.midia()
        # O português: a t5, em curso hoje e sobre as datas da t2 espanhola.
        _gravar(midia, 'novela/temporadas.json', json.dumps(
            {'versao': 1, 'videos': BASE,
             'temporadas': [_resumo('t5', '2026-12-01', '2026-12-31', 31)]}))
        _gravar(midia, 'novela/t5.json', '{"id": "t5"}')
        # O espanhol: a t1, em curso hoje.
        indice_es = {'versao': 1, 'videos': BASE_ES,
                     'temporadas': [_resumo_es('t1', '2026-12-05', '2026-12-11', 7)]}

        def gravar_indice_es():
            _gravar(midia, 'es/novela/temporadas.json', json.dumps(indice_es))

        gravar_indice_es()
        _gravar(midia, 'es/novela/t1.json', '{"id": "t1"}')
        _git(midia, 'init', '-q')
        _git(midia, 'add', '--', 'novela/temporadas.json', 'novela/t5.json',
             'es/novela/temporadas.json', 'es/novela/t1.json')
        _git(midia, 'commit', '-q', '-m', 'as duas novelas no ar')
        pasta = entrega_es(tmp, id_='t2', inicio='2026-12-20')
        real = pt.hoje
        pt.hoje = lambda: date(2026, 12, 7)
        try:
            # (1) O índice espanhol sumiu: recusa, sem tocar em nada.
            (midia / 'es' / 'novela' / 'temporadas.json').unlink()
            antes = _arvore(midia)
            codigo, saida = dubles.publicar(pasta, midia, '--sabor', 'es')
            assert codigo == 1, saida
            for trecho in ('t1', 'em curso', 'último commit', '2026-12-05', '2026-12-11',
                           'git checkout -- es/novela/temporadas.json',
                           'nada foi enviado nem escrito'):
                assert trecho in saida, (trecho, saida)
            assert 'temporada t5' not in saida, 'a temporada do português não conta'
            assert _arvore(midia) == antes and dubles.cliente.envios == [] and dubles.comandos == []
            # (2) De volta: passa — a t5 do português em curso e sobre as
            #     mesmas datas não conta.
            gravar_indice_es()
            codigo, saida = dubles.publicar(pasta, midia, '--sabor', 'es')
            assert codigo == 0, saida
            assert [t['id'] for t in _ler_json(midia / 'es' / 'novela' / 'temporadas.json')
                    ['temporadas']] == ['t1', 't2']
            # (3) O es/novela/t1.json sumiu da raiz: recusa.
            (midia / 'es' / 'novela' / 't1.json').unlink()
            dubles.comandos.clear()
            codigo, saida = dubles.publicar(pasta, midia, '--sabor', 'es')
            assert codigo == 1 and 'es/novela/t1.json' in saida and 'em curso' in saida, saida
            assert dubles.comandos == []
            _git(midia, 'checkout', '--', 'es/novela/t1.json')
            # (4) Sobrepor uma temporada do espanhol: recusa.
            sobreposta = entrega_es(tmp, id_='t3', inicio='2026-12-10', nome='entrega-t3')
            codigo, saida = dubles.publicar(sobreposta, midia, '--sabor', 'es')
            assert codigo == 1 and 'sobrepõem' in saida and 't1 (2026-12-05 a 2026-12-11)' in saida, \
                saida
            # (5) O índice espanhol no formato do português (arquivo novela/<t>.json): recusa.
            indice_es['temporadas'][0]['arquivo'] = 'novela/t1.json'
            gravar_indice_es()
            codigo, saida = dubles.publicar(pasta, midia, '--sabor', 'es')
            assert codigo == 1 and 'fora do formato do app' in saida, saida
        finally:
            pt.hoje = real
    # As funções puras, com o sabor.
    ok = {'versao': 1, 'videos': BASE_ES, 'temporadas': [
        _resumo_es('t1', '2026-11-10', '2026-11-16', 7), _resumo_es('t2', '2026-11-17', '2026-11-23', 7)]}
    assert pt.conferir_indice(ok, sabor=pt.ESPANHOL) == []
    problemas = pt.conferir_indice(ok)
    assert len(problemas) == 2 and all('tem de ser novela/' in p for p in problemas), problemas
    errado = json.loads(json.dumps(ok))
    errado['temporadas'][1]['arquivo'] = 'novela/t2.json'
    problemas = pt.conferir_indice(errado, sabor=pt.ESPANHOL)
    assert len(problemas) == 1 and 'es/novela/t2.json' in problemas[0], problemas
    assert pt.indice_no_ultimo_commit(Path(tempfile.gettempdir()), sabor=pt.ESPANHOL) is None


def teste_espanhol_manifesto_sem_es_novela_e_lint_com_erro_param_com_o_bloco():
    """O manifesto-es.json que não lista es/novela/ (um app sem a Task 18)
    para antes do lint; o lint com erro para — os dois com o bloco de como
    desfazer, que cita o manifesto-es.json (nunca o manifesto.json)."""
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp, manifesto_com_novela=False)
        midia = dubles.midia()
        codigo, saida = dubles.publicar(entrega_es(tmp), midia, '--sabor', 'es')
        assert codigo == 1, saida
        assert dubles.ferramentas() == ['gerar_manifesto.dart']
        assert 'es/novela/temporadas.json' in saida and 'es/novela/t1c1.srt' in saida, saida
        assert '--sabor=es' in saida and 'Task 18' in saida, saida
        assert 'NÃO rode o gerar_manifesto' in saida
        assert 'escrito:  manifesto-es.json' in saida and 'escrito:  manifesto.json' not in saida
        assert not (midia / 'manifesto.json').exists()
    with tempfile.TemporaryDirectory() as tmp:
        dubles = Dubles(tmp, lint=1)
        midia = dubles.midia()
        codigo, saida = dubles.publicar(entrega_es(tmp), midia, '--sabor', 'es')
        assert codigo == 1, saida
        assert dubles.ferramentas() == ['gerar_manifesto.dart', 'lint_conteudo.dart']
        assert 'lint' in saida and 'NÃO rode o gerar_manifesto' in saida
        assert 'escrito:  es/novela/t1.json' in saida and 'escrito:  manifesto-es.json' in saida
        assert 'nenhuma voz foi gerada' not in saida, 'o espanhol não gera voz aqui'


def teste_temporada_de_teste_t0_em_espanhol_passa_no_publicar_com_sabor_es():
    """Task 18: temporada_de_teste.py --sabor es monta a mesma t0 de 2
    capítulos de 10 s, só com a versão católica ("versoes": ["catolico"]),
    os títulos em espanhol e os textos de dois cartões do app em espanhol
    (espanhol/conteudo/cartoes/comum-001 e comum-002) — e passa no
    publicar com --sabor es."""
    import temporada_de_teste as tt
    with tempfile.TemporaryDirectory() as tmp:
        saida = Path(tmp) / 't0-es'
        assert tt.main([str(saida), '--inicio', '2026-12-20', '--sabor', 'es']) == 0
        assert sorted(p.name for p in saida.iterdir()) == [
            '01-catolico.mp4', '01.srt', '01.webp', '02-catolico.mp4', '02.srt', '02.webp',
            'temporada.json']
        temporada = _ler_json(saida / 'temporada.json')
        assert (temporada['id'], temporada['titulo'], temporada['versoes']) == \
            ('t0', 'Temporada de prueba', ['catolico'])
        capitulos = temporada['capitulos']
        assert [c['data'] for c in capitulos] == ['2026-12-20', '2026-12-21']
        assert [c['titulo'] for c in capitulos] == ['Capítulo de prueba 1', 'Capítulo de prueba 2']
        for c, cartao in zip(capitulos, ('comum-001', 'comum-002')):
            real = _ler_json(pt.APP_PADRAO / 'espanhol' / 'conteudo' / 'cartoes' / f'{cartao}.json')
            for campo in ('referenciaBiblica', 'versiculo', 'reflexao', 'oracao'):
                assert c[campo] == real[campo], (cartao, campo)
            assert c['oracao'].endswith('Amén.') and c['duracaoS'] == 10
            assert c['gancho'].startswith('Prueba de la novela'), c['gancho']
        assert 'prueba' in (saida / '01.srt').read_text(encoding='utf-8')
        entrega, problemas = pt.conferir_entrega(saida, sabor=pt.ESPANHOL)
        assert entrega is not None and problemas == [], problemas
        assert entrega.versoes == ('catolico',)
        codigo, texto = publicar_es(saida, Path(tmp) / 'midia')
        assert codigo == 0, texto
        t0 = _ler_json(Path(tmp) / 'midia' / 'es' / 'novela' / 't0.json')
        assert t0['capitulos'][0]['video']['catolico']['arquivo'] == 'video/t0/01-catolico.mp4'
        assert t0['capitulos'][0]['legenda'] == 'es/novela/t0c1.srt'
        # --sabor es com --versoes: recusa antes de montar (o espanhol é só católico).
        try:
            tt.main([str(Path(tmp) / 't0-ruim'), '--inicio', '2026-12-20', '--sabor', 'es',
                     '--versoes', 'evangelico'])
        except SystemExit as e:
            assert e.code != 0 and 'só católico' in str(e.code), e.code
        else:
            raise AssertionError('deveria ter recusado --sabor es com --versoes')
        assert not (Path(tmp) / 't0-ruim').exists()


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
