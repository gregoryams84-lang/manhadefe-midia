#!/usr/bin/env python3
"""Testes de preparar_historia.py. Nenhum Whisper roda, nada sobe ao R2 e a
pasta da série nunca é tocada: o episódio é sintético (o áudio final é um
tom do ffmpeg, estéreo AAC como o `_audio_eleven_pt.m4a`, medido pelo
ffprobe de verdade; o cenas.py é escrito aqui), o ouvido é um dublê que
devolve as palavras e o texto que o teste manda, e o R2 e a URL pública
são dublês.

  python ferramentas/teste_preparar_historia.py          # sem pytest
  python -m pytest ferramentas/teste_preparar_historia.py

Cada teste tem a sua pasta temporária.
"""
import array
import contextlib
import hashlib
import io
import json
import math
import re
import subprocess
import sys
import tempfile
import traceback
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import preparar_historia as ph  # noqa: E402
import publicar_temporada as pt  # noqa: E402

BASE = 'https://video.manhadefe.com.br/'
DURACAO = 20.0          # o áudio sintético
JANELA = 12.0           # nos testes, a janela ouvida começa em 8 s
# Na janela (relativo a 8 s): o Amém termina em 2,0 (10,0 absoluto) e o
# «Fecha os olhos» começa em 5,0 (13,0 absoluto): o corte é 11,5.
CORTE = 11.5

CENAS_BOAS = [
    {'imagem': 'a.jpg', 'texto': 'Ajeita o travesseiro. [pausa 1s] Era uma vez um menino que dormia '
                                 'perto de uma lâmpada acesa. [pausa 2s]'},
    {'imagem': 'b.jpg', 'texto': 'E o menino respondeu: fala, que o teu servo escuta. [pausa 2s]'},
    {'imagem': 'c.jpg', 'texto': 'Vamos rezar, bem baixinho. [pausa 1s] Guarda o meu sono nesta noite. '
                                 '[pausa 1s] Em nome do Pai, e do Filho, e do Espírito Santo. Amém. '
                                 '[pausa 2s]'},
    {'imagem': 'd.jpg', 'texto': 'Fecha os olhos. [pausa 1s] Você está no Manhã de Fé. [pausa 1s] No '
                                 'sábado que vem, dia cinco de dezembro, tem outra história: as '
                                 'sementes. [pausa 1s] Boa noite. [pausa 1s] Durma em paz. [pausa 2s]',
     'segurar': 5.0, 'final': ['Manhã de Fé TV', 'Bíblia para dormir', 'próximo sábado']},
]

TEXTO_DO_FIM_BOM = ('Vamos rezar, bem baixinho. Guarda o meu sono nesta noite. Em nome do Pai, e do '
                    'Filho, e do Espírito Santo. Amém.')


def palavras_na_janela(fim_do_amem=2.0, inicio_do_fecha=5.0):
    """As palavras que o ouvido devolve da janela, relativas ao começo dela."""
    p = ph.Palavra
    return [p(0.2, 0.6, 'Em'), p(0.6, 0.8, 'nome'), p(0.8, 0.9, 'do'), p(0.9, 1.1, 'Pai,'),
            p(1.1, 1.3, 'Espírito'), p(1.3, 1.5, 'Santo.'),
            p(fim_do_amem - 0.4, fim_do_amem, 'Amém.'),
            p(inicio_do_fecha, inicio_do_fecha + 0.3, 'Fecha'),
            p(inicio_do_fecha + 0.3, inicio_do_fecha + 0.4, 'os'),
            p(inicio_do_fecha + 0.4, inicio_do_fecha + 0.8, 'olhos.'),
            p(inicio_do_fecha + 1.6, inicio_do_fecha + 2.0, 'Você'),
            p(inicio_do_fecha + 2.0, inicio_do_fecha + 2.2, 'está'),
            p(inicio_do_fecha + 2.2, inicio_do_fecha + 2.4, 'no'),
            p(inicio_do_fecha + 2.4, inicio_do_fecha + 2.8, 'Manhã'),
            p(inicio_do_fecha + 2.8, inicio_do_fecha + 3.0, 'de'),
            p(inicio_do_fecha + 3.0, inicio_do_fecha + 3.3, 'Fé.')]


class OuvidoFalso:
    """O ouvido: `palavras` (o corte) e `texto` (a prova do fim). Guarda a
    duração de cada WAV que recebe (medida pelo ffprobe)."""

    def __init__(self, palavras=None, texto=TEXTO_DO_FIM_BOM):
        self._palavras = palavras_na_janela() if palavras is None else palavras
        self._texto = texto
        self.chamadas = []

    def palavras(self, wav):
        self.chamadas.append(('palavras', duracao_de(wav)))
        return list(self._palavras)

    def texto(self, wav):
        self.chamadas.append(('texto', duracao_de(wav)))
        return self._texto


# ---------------------------------------------------------------------------
# Mídia sintética e o episódio
# ---------------------------------------------------------------------------

def _ffmpeg(*args):
    r = subprocess.run(['ffmpeg', '-y', '-loglevel', 'error', *args], capture_output=True, text=True)
    if r.returncode != 0:
        raise RuntimeError(f'ffmpeg falhou: {r.stderr.strip()[:400]}')


def audio_final(destino, segundos=DURACAO, silencio=(10.0, 13.0)):
    """O `_audio_eleven_pt.m4a` sintético, AAC 192 kbps estéreo 48 kHz como
    o de verdade: um tom com pico de 0,1 (-23 dB RMS, a "voz"; o `sine` do
    ffmpeg sai com 1/8) e, no `silencio`, o mesmo tom 20 dB abaixo (só a
    trilha, baixinha, entre o Amém e o «Fecha os olhos»)."""
    de, ate = silencio
    _ffmpeg('-f', 'lavfi', '-i', f'sine=frequency=440:sample_rate=48000:duration={segundos}',
            '-af', f"volume='if(between(t,{de},{ate}),0.08,0.8)':eval=frame",
            '-ac', '2', '-c:a', 'aac', '-b:a', '192k', str(destino))
    return destino


def video_final(destino, segundos=DURACAO):
    _ffmpeg('-f', 'lavfi', '-i', f'color=c=black:s=64x64:r=5:d={segundos}',
            '-f', 'lavfi', '-i', f'sine=frequency=440:sample_rate=48000:duration={segundos}',
            '-c:v', 'libx264', '-preset', 'ultrafast', '-pix_fmt', 'yuv420p', '-c:a', 'aac',
            '-shortest', str(destino))
    return destino


def duracao_de(arquivo):
    r = subprocess.run(['ffprobe', '-v', 'error', '-show_entries', 'format=duration', '-of',
                        'default=nw=1:nk=1', str(arquivo)], capture_output=True, text=True, check=True)
    return float(r.stdout.strip())


def fluxo_de_audio(arquivo):
    r = subprocess.run(['ffprobe', '-v', 'error', '-select_streams', 'a:0', '-show_entries',
                        'stream=codec_name,profile,channels,sample_rate,bit_rate', '-of', 'json',
                        str(arquivo)], capture_output=True, text=True, check=True)
    return json.loads(r.stdout)['streams'][0]


def rms(arquivo, inicio, duracao):
    """O RMS (0 a 1) de um trecho, decodificado pelo ffmpeg."""
    r = subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(inicio), '-t', str(duracao), '-i',
                        str(arquivo), '-f', 's16le', '-ac', '1', '-ar', '8000', '-'],
                       capture_output=True, check=True)
    amostras = array.array('h', r.stdout)
    return math.sqrt(sum(a * a for a in amostras) / len(amostras)) / 32768


def caixas_do_mp4(arquivo):
    """Os tipos das caixas de primeiro nível, em ordem (moov antes de mdat
    é o +faststart)."""
    dados = Path(arquivo).read_bytes()
    tipos, i = [], 0
    while i + 8 <= len(dados):
        tamanho = int.from_bytes(dados[i:i + 4], 'big')
        tipo = dados[i + 4:i + 8].decode('latin-1')
        if tamanho == 1:
            tamanho = int.from_bytes(dados[i + 8:i + 16], 'big')
        tipos.append(tipo)
        if tamanho <= 0:
            break
        i += tamanho
    return tipos


def escrever_cenas(pasta, cenas):
    """Um cenas.py como os da série: código que monta a lista CENAS."""
    linhas = ['"""Bíblia para dormir · episódio de teste."""', 'import re', '',
              'LINGUA = "pt"', '', 'def C(imagem, texto, **kw):',
              '    c = dict(imagem=imagem, texto=re.sub(r"\\s+", " ", texto).strip())',
              '    c.update(kw)', '    return c', '', 'CENAS = [']
    for cena in cenas:
        extra = ''.join(f', {k}={v!r}' for k, v in cena.items() if k not in ('imagem', 'texto'))
        linhas.append(f'    C({cena["imagem"]!r}, {cena["texto"]!r}{extra}),')
    linhas += [']', 'CENAS = [c for c in CENAS if LINGUA not in c.pop("fora", ())]', '']
    (Path(pasta) / 'cenas.py').write_text('\n'.join(linhas), encoding='utf-8')


def episodio(tmp, nome='02 - Samuel de teste', cenas=CENAS_BOAS, bispo=True, feito=True,
             video=None, silencio=(10.0, 13.0)):
    """A pasta de um episódio. `video`: a duração do vídeo "(FINAL voz do
    Bispo)" que fica na pasta (None: sem vídeo)."""
    pasta = Path(tmp) / 'serie' / nome
    pasta.mkdir(parents=True)
    if bispo:
        audio_final(pasta / '_audio_eleven_pt.m4a', silencio=silencio)
    else:
        audio_final(pasta / '_audio_gratis_pt.m4a', silencio=silencio)
    if feito:
        (pasta / '_feito_pt_eleven.txt').write_text('23/11 11:35\n', encoding='utf-8')
    if video is not None:
        video_final(pasta / f'28-11 sábado 20h - Bíblia para dormir {nome} (FINAL voz do Bispo) - '
                            'para ver no celular.mp4', video)
    escrever_cenas(pasta, cenas)
    return pasta


def retrato(pasta):
    """Nome, tamanho e data de cada arquivo (para provar que nada mudou)."""
    return sorted((p.relative_to(pasta).as_posix(), p.stat().st_size, p.stat().st_mtime_ns)
                  for p in Path(pasta).rglob('*'))


def preparar(pasta, saida, ouvido, *extra, **dubles):
    """main() sem --publicar; devolve (código, o que imprimiu)."""
    argv = [str(pasta), '--saida', str(saida), '--janela', str(JANELA), *map(str, extra)]
    texto = io.StringIO()
    with contextlib.redirect_stdout(texto):
        codigo = ph.main(argv, ouvido=ouvido, **dubles)
    return codigo, texto.getvalue()


def m4a_em(saida):
    return sorted(p.name for p in Path(saida).glob('*.m4a')) if Path(saida).exists() else []


def linha_impressa(texto):
    """A linha do índice que a ferramenta imprime (a que começa por {)."""
    linhas = [linha for linha in texto.splitlines() if linha.startswith('{')]
    assert len(linhas) == 1, texto
    return json.loads(linhas[0])


def sha256_de(caminho):
    return hashlib.sha256(Path(caminho).read_bytes()).hexdigest()


# ---------------------------------------------------------------------------
# O corte (a função pura)
# ---------------------------------------------------------------------------

def niveis_com(quietos, ate=20.0, passo=0.05, alto=-12.0, baixo=-40.0):
    """Os níveis (início do quadro, dB) de um áudio de `ate` segundos: a voz
    a -12 dB e, nos trechos `quietos` [(de, até)], só a trilha a -40 dB."""
    niveis = []
    for k in range(round(ate / passo)):
        t = round(k * passo, 3)
        niveis.append((t, baixo if any(de <= t < a for de, a in quietos) else alto))
    return niveis


def perto(a, b, folga=1e-6):
    return abs(a - b) <= folga


def teste_achar_corte_no_meio_do_silencio_medido_entre_o_ultimo_amem_e_o_fecha_os_olhos():
    p = ph.Palavra
    palavras = [p(0.0, 0.4, 'Amém.'), p(1.0, 1.3, 'Fecha'), p(1.3, 1.4, 'os'), p(1.4, 1.7, 'olhos'),
                p(3.0, 3.3, 'E'), p(10.0, 10.5, 'Amém!'), p(14.0, 14.3, 'Feche'), p(14.3, 14.4, 'os'),
                p(14.4, 14.8, 'olhos.'), p(16.0, 16.4, 'Você')]
    # Um silêncio curto antes (a pausa de uma frase) e o de verdade entre o
    # último Amém e o último «Fecha os olhos».
    corte, problema = ph.achar_corte(palavras, niveis_com([(2.0, 2.6), (10.8, 13.6)]), desde=100.0)
    assert problema is None, problema
    # O último «Fecha os olhos» (o "Feche" do ouvido vale) e o último Amém antes dele.
    assert (corte.fim_do_amem, corte.inicio_do_fecha) == (110.5, 114.0), corte
    assert perto(corte.inicio_do_silencio, 110.8) and perto(corte.fim_do_silencio, 113.6), corte
    assert perto(corte.segundos, 112.2) and perto(corte.silencio, 2.8), corte
    # Variações do ouvido: "amem" sem acento, minúsculas, pontuação junto.
    corte, problema = ph.achar_corte([p(5.0, 5.2, 'amem,'), p(7.0, 7.1, 'fecha'), p(7.1, 7.2, 'os'),
                                      p(7.2, 7.4, 'olhos,')], niveis_com([(5.3, 6.9)]), desde=0.0)
    assert problema is None and perto(corte.segundos, 6.1), (corte, problema)


def teste_achar_corte_pelo_nivel_quando_o_ouvido_adianta_os_tempos():
    """O caso real do ep 02 (30/11): o Whisper pôs o fim do «Amém» em 205,6 s
    e o começo de «Fecha os olhos» em 208,1 s, mas a voz vai até 206,9 s e o
    «Fecha» começa em 209,8 s. O meio dos tempos do ouvido (206,85) cortaria
    o próprio Amém; o do silêncio medido no nível cai em 208,35."""
    p = ph.Palavra
    palavras = [p(204.02, 205.10, 'Santo,'), p(205.10, 205.60, 'amém.'), p(208.10, 208.10, 'Fecha'),
                p(208.10, 208.10, 'os'), p(208.10, 210.10, 'olhos.'), p(211.10, 211.10, 'Você')]
    corte, problema = ph.achar_corte(palavras, niveis_com([(206.9, 209.8)], ate=240.0), desde=1674.0)
    assert problema is None, problema
    assert perto(corte.fim_do_amem, 1879.6) and perto(corte.inicio_do_fecha, 1882.1), corte
    assert perto(corte.inicio_do_silencio, 1880.9) and perto(corte.fim_do_silencio, 1883.8), corte
    assert perto(corte.segundos, 1882.35) and perto(corte.silencio, 2.9), corte
    # A descida (1,5 s) começa depois que a voz acabou.
    assert corte.segundos - corte.descida >= corte.inicio_do_silencio - 1e-6, corte


def teste_a_descida_nunca_comeca_antes_do_silencio():
    p = ph.Palavra
    palavras = [p(1.0, 2.0, 'Amém.'), p(4.0, 4.2, 'Fecha'), p(4.2, 4.3, 'os'), p(4.3, 4.6, 'olhos')]
    corte, problema = ph.achar_corte(palavras, niveis_com([(2.0, 4.2)]), desde=0.0)
    assert problema is None and perto(corte.segundos, 3.1), (corte, problema)
    assert perto(corte.descida, 1.1), corte                     # e não 1,5: entraria na voz
    corte, _ = ph.achar_corte(palavras, niveis_com([(2.0, 6.0)]), desde=0.0)
    assert perto(corte.descida, ph.DESCIDA), corte


def teste_achar_corte_recusa_sem_fecha_os_olhos_sem_amem_sem_silencio_e_com_silencio_curto():
    p = ph.Palavra
    niveis = niveis_com([(1.0, 3.0)])
    _, problema = ph.achar_corte([p(0, 1, 'Amém.'), p(3, 4, 'Boa'), p(4, 5, 'noite.')], niveis)
    assert problema and 'Fecha os olhos' in problema, problema
    _, problema = ph.achar_corte([p(0, 1, 'Santo.'), p(3, 3.2, 'Fecha'), p(3.2, 3.3, 'os'),
                                  p(3.3, 3.6, 'olhos')], niveis)
    assert problema and 'Amém' in problema, problema
    # 0,8 s de silêncio: recusa e mostra os tempos (absolutos, com o começo da janela).
    corte, problema = ph.achar_corte([p(9.0, 10.0, 'Amém.'), p(10.8, 11.0, 'Fecha'),
                                      p(11.0, 11.1, 'os'), p(11.1, 11.4, 'olhos')],
                                     niveis_com([(10.0, 10.8)]), desde=1000.0)
    assert corte is None and problema, problema
    assert '0,80 s' in problema and '1010,00' in problema and '1010,80' in problema, problema
    assert 'menos de 1,0 s' in problema, problema
    # Nível sem silêncio nenhum (tudo igual): recusa.
    _, problema = ph.achar_corte([p(1, 2, 'Amém.'), p(5, 5.2, 'Fecha'), p(5.2, 5.3, 'os'),
                                  p(5.3, 5.6, 'olhos')], niveis_com([]))
    assert problema and 'silêncio' in problema, problema
    # Uma palavra ouvida no meio do silêncio: os tempos não são de confiar.
    _, problema = ph.achar_corte([p(1, 2, 'Amém.'), p(3, 3.5, 'Obrigado.'), p(5, 5.2, 'Fecha'),
                                  p(5.2, 5.3, 'os'), p(5.3, 5.6, 'olhos')], niveis_com([(2, 5)]))
    assert problema and 'Obrigado' in problema, problema


def teste_niveis_do_wav_em_quadros_de_50_ms():
    with tempfile.TemporaryDirectory() as tmp:
        wav = Path(tmp) / 'janela.wav'
        _ffmpeg('-f', 'lavfi', '-i', 'sine=frequency=440:sample_rate=16000:duration=2',
                '-af', "volume='if(between(t,1,2),0.08,0.8)':eval=frame", '-ac', '1',
                '-c:a', 'pcm_s16le', str(wav))
        niveis = ph.niveis_do_wav(wav)
        assert len(niveis) == 40 and niveis[0][0] == 0.0 and perto(niveis[1][0], 0.05), niveis[:3]
        assert all(-24 < db < -20 for t, db in niveis if 0.1 <= t < 0.9), niveis
        assert all(-44 < db < -40 for t, db in niveis if 1.1 <= t < 1.9), niveis


# ---------------------------------------------------------------------------
# A preparação que passa
# ---------------------------------------------------------------------------

def teste_prepara_o_audio_cortado_no_meio_do_silencio_com_descida_no_fim():
    with tempfile.TemporaryDirectory() as tmp:
        pasta = episodio(tmp, video=DURACAO)
        antes = retrato(pasta.parent)
        saida = Path(tmp) / 'preparadas'
        ouvido = OuvidoFalso()
        codigo, texto = preparar(pasta, saida, ouvido)
        assert codigo == 0, texto
        [nome] = m4a_em(saida)
        arquivo = saida / nome
        # A janela ouvida são os últimos JANELA segundos; a prova, o fim do pronto.
        assert ouvido.chamadas[0][0] == 'palavras' and abs(ouvido.chamadas[0][1] - JANELA) < 0.05, \
            ouvido.chamadas
        assert ouvido.chamadas[1][0] == 'texto' and abs(ouvido.chamadas[1][1] - CORTE) < 0.1, \
            ouvido.chamadas
        # Cortado no meio do silêncio (medido no nível: a folga é a de um
        # quadro de 50 ms e a do AAC).
        assert abs(duracao_de(arquivo) - CORTE) < 0.08, duracao_de(arquivo)
        corte = float(re.search(r'corte em (\d+,\d\d) s', texto).group(1).replace(',', '.'))
        assert abs(corte - CORTE) <= 0.06, texto
        assert 'silêncio de 10,0' in texto or 'silêncio de 9,9' in texto, texto
        # AAC-LC mono 48 kbps 44,1 kHz com +faststart.
        fluxo = fluxo_de_audio(arquivo)
        assert fluxo['codec_name'] == 'aac' and fluxo['profile'] == 'LC', fluxo
        assert fluxo['channels'] == 1 and fluxo['sample_rate'] == '44100', fluxo
        assert 30_000 <= int(fluxo['bit_rate']) <= 56_000, fluxo
        caixas = caixas_do_mp4(arquivo)
        assert caixas.index('moov') < caixas.index('mdat'), caixas
        # A saída desce nos últimos 1,5 s: antes, o tom inteiro; no fim, quase nada.
        cheio = rms(arquivo, 8.0, 1.5)
        assert cheio > 0.03, cheio
        assert rms(arquivo, CORTE - 0.2, 0.2) < 0.25 * cheio, (cheio, rms(arquivo, CORTE - 0.2, 0.2))
        # A pasta da série não mudou (nem um __pycache__ do cenas.py).
        assert retrato(pasta.parent) == antes
        # Os .m4a preparados nunca vão ao git.
        assert (saida / '.gitignore').read_text(encoding='utf-8').strip() == '*'


def teste_linha_do_indice_tem_os_campos_com_a_duracao_real_bytes_e_sha256():
    with tempfile.TemporaryDirectory() as tmp:
        pasta = episodio(tmp)
        saida = Path(tmp) / 'preparadas'
        codigo, texto = preparar(pasta, saida, OuvidoFalso())
        assert codigo == 0, texto
        linha = linha_impressa(texto)
        assert list(linha) == ['id', 'n', 'titulo', 'duracaoS', 'tradicoes', 'arquivo', 'bytes',
                               'sha256'], linha
        [nome] = m4a_em(saida)
        arquivo = saida / nome
        sha = sha256_de(arquivo)
        assert nome == f'h02-{sha[:8]}.m4a', nome
        assert linha == {'id': 'h02', 'n': 2, 'titulo': 'Samuel de teste',
                         'duracaoS': round(duracao_de(arquivo)), 'tradicoes': ['catolico'],
                         'arquivo': f'historias/{nome}', 'bytes': arquivo.stat().st_size,
                         'sha256': sha}, linha
        assert ph.conferir_indice({'versao': 1, 'audios': BASE, 'historias': [linha]}) == []
        assert 'nada foi enviado' in texto, texto
        # --n, --titulo e --tradicoes mandam.
        saida2 = Path(tmp) / 'preparadas2'
        codigo, texto = preparar(pasta, saida2, OuvidoFalso(), '--n', '7', '--titulo',
                                 'Outro título', '--tradicoes', 'catolico,evangelico')
        assert codigo == 0, texto
        linha = linha_impressa(texto)
        assert (linha['id'], linha['n'], linha['titulo'], linha['tradicoes']) == \
               ('h07', 7, 'Outro título', ['catolico', 'evangelico']), linha
        assert m4a_em(saida2)[0].startswith('h07-'), m4a_em(saida2)


# ---------------------------------------------------------------------------
# O que a ferramenta recusa
# ---------------------------------------------------------------------------

def teste_silencio_de_menos_de_1_s_recusa_mostra_os_tempos_e_nao_escreve():
    with tempfile.TemporaryDirectory() as tmp:
        pasta = episodio(tmp, silencio=(10.0, 10.9))
        saida = Path(tmp) / 'preparadas'
        ouvido = OuvidoFalso(palavras=palavras_na_janela(fim_do_amem=2.0, inicio_do_fecha=2.9))
        codigo, texto = preparar(pasta, saida, ouvido)
        assert codigo == 1, texto
        assert 'menos de 1,0 s' in texto, texto
        # Os tempos medidos (a folga é a de um quadro de 50 ms e a do AAC).
        tempos = [float(t.replace(',', '.')) for t in re.findall(r'(\d+,\d\d) s a (\d+,\d\d) s',
                                                                  texto)[0]]
        assert abs(tempos[0] - 10.0) <= 0.06 and abs(tempos[1] - 10.9) <= 0.06, (tempos, texto)
        assert m4a_em(saida) == [], m4a_em(saida)
        assert [c[0] for c in ouvido.chamadas] == ['palavras'], ouvido.chamadas


def teste_prova_ignora_as_marcas_de_som_que_o_ouvido_escreve():
    """O caso real do ep 03 (04/12): o whisper.cpp escreveu «[Música]» depois
    do Amém, na música que desce. Marca de som entre colchetes ou parênteses,
    e ♪, não é fala: o fim continua sendo o Amém. Uma palavra proibida
    continua reprovando, com ou sem marca."""
    for bom in ('Espírito Santo. Amém. [Música]', 'Espírito Santo. Amém. (música)',
                'Espírito Santo. Amém. ♪', 'Amém. [MÚSICA] [Música]'):
        assert ph.conferir_prova(bom) == [], (bom, ph.conferir_prova(bom))
    for ruim in ('Amém. [Música] No sábado que vem', 'Amém. [Música] Fecha os olhos.',
                 '[Música] Boa noite.'):
        assert ph.conferir_prova(ruim), ruim
    with tempfile.TemporaryDirectory() as tmp:
        pasta = episodio(tmp)
        saida = Path(tmp) / 'preparadas'
        codigo, texto = preparar(pasta, saida, OuvidoFalso(texto=TEXTO_DO_FIM_BOM + ' [Música]'))
        assert codigo == 0, texto
        assert len(m4a_em(saida)) == 1, m4a_em(saida)


def teste_palavra_proibida_no_fim_do_pronto_recusa_e_apaga_a_saida():
    for fim in ('Em nome do Pai. Amém. Fecha os olhos. No sábado que vem, tem outra história.',
                'Amém. Se inscreva no canal.', 'Amém. Manhã de Fé TV.', 'Amém. YouTube.',
                'Em nome do Pai. Amém. Fecha os olhos.',             # não termina no Amém
                'Guarda o meu sono nesta noite. Boa noite.'):   # o último: sem Amém
        with tempfile.TemporaryDirectory() as tmp:
            pasta = episodio(tmp)
            saida = Path(tmp) / 'preparadas'
            codigo, texto = preparar(pasta, saida, OuvidoFalso(texto=fim))
            assert codigo == 1, (fim, texto)
            assert 'prova' in texto.lower() and fim in texto, texto
            assert m4a_em(saida) == [], (fim, m4a_em(saida))
            assert not any(l.startswith('{') for l in texto.splitlines()), texto


def teste_episodio_sem_a_voz_do_bispo_recusa_antes_de_ouvir():
    for bispo, feito, falta in ((False, False, '_audio_eleven_pt.m4a'),
                                (True, False, '_feito_pt_eleven.txt')):
        with tempfile.TemporaryDirectory() as tmp:
            pasta = episodio(tmp, nome='01 - José de teste', bispo=bispo, feito=feito)
            saida = Path(tmp) / 'preparadas'
            ouvido = OuvidoFalso()
            codigo, texto = preparar(pasta, saida, ouvido)
            assert codigo == 1, texto
            assert falta in texto and 'voz do Bispo' in texto, texto
            assert ouvido.chamadas == [] and m4a_em(saida) == []


def teste_inscreva_se_no_meio_para_com_a_lista_das_cenas():
    cenas = [dict(c) for c in CENAS_BOAS]
    cenas[0]['texto'] = 'Antes de começar, se inscreva no canal e ative o sininho. [pausa 1s] Era uma vez.'
    cenas[1]['texto'] = 'Deixa o seu like. E o menino respondeu. [pausa 2s]'
    with tempfile.TemporaryDirectory() as tmp:
        pasta = episodio(tmp, cenas=cenas)
        saida = Path(tmp) / 'preparadas'
        ouvido = OuvidoFalso()
        codigo, texto = preparar(pasta, saida, ouvido)
        assert codigo == 1, texto
        assert 'cena 1' in texto and 'cena 2' in texto and 'cena 3' not in texto, texto
        assert 'inscreva no canal' in texto and 'like' in texto, texto
        assert 'decisão de gente' in texto, texto
        assert ouvido.chamadas == [] and m4a_em(saida) == []


def teste_ultima_cena_sem_a_chamada_recusa():
    cenas = [dict(c) for c in CENAS_BOAS]
    cenas[-1]['texto'] = 'Fecha os olhos. Boa noite. Durma em paz.'
    with tempfile.TemporaryDirectory() as tmp:
        pasta = episodio(tmp, cenas=cenas)
        codigo, texto = preparar(pasta, Path(tmp) / 'preparadas', OuvidoFalso())
        assert codigo == 1 and 'última cena' in texto, texto


def teste_video_final_com_outra_duracao_recusa_e_a_mesma_passa():
    with tempfile.TemporaryDirectory() as tmp:
        pasta = episodio(tmp, video=DURACAO + 2)
        ouvido = OuvidoFalso()
        codigo, texto = preparar(pasta, Path(tmp) / 'preparadas', ouvido)
        assert codigo == 1 and '(FINAL voz do Bispo)' in texto and '0,5 s' in texto, texto
        assert ouvido.chamadas == []


def teste_cenas_que_nao_carrega_recusa():
    with tempfile.TemporaryDirectory() as tmp:
        pasta = episodio(tmp)
        (pasta / 'cenas.py').write_text('CENAS = [\n', encoding='utf-8')
        codigo, texto = preparar(pasta, Path(tmp) / 'preparadas', OuvidoFalso())
        assert codigo == 1 and 'cenas.py' in texto, texto
        (pasta / 'cenas.py').unlink()
        codigo, texto = preparar(pasta, Path(tmp) / 'preparadas', OuvidoFalso())
        assert codigo == 1 and 'cenas.py' in texto, texto


# ---------------------------------------------------------------------------
# O índice
# ---------------------------------------------------------------------------

def historia(n, sha='a' * 64, titulo=None):
    return {'id': f'h{n:02d}', 'n': n, 'titulo': titulo or f'História {n}', 'duracaoS': 1900,
            'tradicoes': ['catolico'], 'arquivo': f'historias/h{n:02d}-{sha[:8]}.m4a',
            'bytes': 11_000_000, 'sha256': sha}


def teste_conferir_indice_tem_as_regras_do_app():
    bom = {'versao': 1, 'audios': BASE, 'historias': [historia(3), historia(2)]}
    assert ph.conferir_indice(bom) == []
    casos = [
        ({'versao': 1, 'audios': 'http://x/', 'historias': []}, 'audios'),
        ({'versao': 1, 'audios': 'https://x', 'historias': []}, 'audios'),
        # O host do áudio é UM só (o app recusa outro): nem o r2.dev do mesmo
        # balde, nem um nome que só começa igual.
        ({'versao': 1, 'audios': 'https://pub-1234.r2.dev/', 'historias': []}, 'audios'),
        ({'versao': 1, 'audios': 'https://video.manhadefe.com.br.exemplo.com/', 'historias': []},
         'audios'),
        ({'versao': 1, 'historias': []}, 'audios'),
        ({'versao': 1, 'audios': BASE}, 'historias'),
        ([], 'objeto'),
        ({'versao': 1, 'audios': BASE, 'historias': [historia(2), historia(2)]}, 'repetido'),
        ({'versao': 1, 'audios': BASE, 'historias': [dict(historia(2), id='x2')]}, 'id'),
        ({'versao': 1, 'audios': BASE, 'historias': [dict(historia(2), n=0)]}, 'n'),
        ({'versao': 1, 'audios': BASE, 'historias': [dict(historia(2), titulo=' ')]}, 'titulo'),
        ({'versao': 1, 'audios': BASE, 'historias': [dict(historia(2), duracaoS=0)]}, 'duracaoS'),
        ({'versao': 1, 'audios': BASE, 'historias': [dict(historia(2), tradicoes=[])]}, 'tradicoes'),
        ({'versao': 1, 'audios': BASE, 'historias': [dict(historia(2), tradicoes=['x'])]},
         'tradicoes'),
        ({'versao': 1, 'audios': BASE, 'historias': [dict(historia(2), arquivo='video/h02.m4a')]},
         'arquivo'),
        ({'versao': 1, 'audios': BASE, 'historias': [dict(historia(2), arquivo='historias/h02.mp3')]},
         'arquivo'),
        ({'versao': 1, 'audios': BASE, 'historias': [dict(historia(2),
                                                          arquivo='historias/../h02.m4a')]},
         'arquivo'),
        ({'versao': 1, 'audios': BASE, 'historias': [dict(historia(2), bytes=0)]}, 'bytes'),
        ({'versao': 1, 'audios': BASE, 'historias': [dict(historia(2), sha256='a' * 63)]}, 'sha256'),
        ({'versao': 1, 'audios': BASE, 'historias': [dict(historia(2), id='h03')]}, 'id'),
    ]
    for indice, trecho in casos:
        problemas = ph.conferir_indice(indice)
        assert problemas and any(trecho in p for p in problemas), (indice, problemas)


def teste_indice_com_a_historia_no_lugar_da_de_mesmo_id_em_ordem_de_n_decrescente():
    antes = {'versao': 1, 'audios': BASE,
             'historias': [historia(1), historia(3, 'c' * 64), historia(2, 'b' * 64, 'Velha')]}
    nova = historia(2, 'd' * 64, 'Nova')
    final = ph.indice_com(antes, nova, None)
    assert [h['id'] for h in final['historias']] == ['h03', 'h02', 'h01'], final
    assert final['historias'][1] == nova and final['historias'][0] == historia(3, 'c' * 64)
    assert final['historias'][2] == historia(1) and final['audios'] == BASE
    # Sem índice: o novo, com a base padrão; --audios-base manda.
    assert ph.indice_com(None, nova, None) == {'versao': 1, 'audios': BASE, 'historias': [nova]}
    assert ph.indice_com(antes, nova, 'https://outro.exemplo/')['audios'] == 'https://outro.exemplo/'


# ---------------------------------------------------------------------------
# A publicação (R2 e URL pública com dublês)
# ---------------------------------------------------------------------------

class ClienteFalso:
    """O mínimo do cliente S3: head_object e upload_file (e o apagar, que a
    ferramenta nunca pode chamar)."""

    class NaoExiste(Exception):
        response = {'Error': {'Code': '404'}}

    def __init__(self, existentes=None, outro_conteudo_em_h02=False):
        self.objetos = dict(existentes or {})   # chave -> (bytes, sha256)
        self.outro_conteudo_em_h02 = outro_conteudo_em_h02
        self.envios, self.apagados, self.consultas = [], [], []

    def head_object(self, Bucket, Key):  # noqa: N803 (o nome é o do boto3)
        assert Bucket == 'manhadefe-video', Bucket
        self.consultas.append(Key)
        if self.outro_conteudo_em_h02 and Key.startswith('historias/h02-') and Key not in self.objetos:
            self.objetos[Key] = (123, 'f' * 64)
        if Key not in self.objetos:
            raise self.NaoExiste()
        tamanho, sha = self.objetos[Key]
        return {'ContentLength': tamanho, 'Metadata': {} if sha is None else {'sha256': sha}}

    def delete_object(self, Bucket, Key):  # noqa: N803
        self.apagados.append(Key)

    def upload_file(self, Filename, Bucket, Key, ExtraArgs=None):  # noqa: N803
        assert Bucket == 'manhadefe-video', Bucket
        self.envios.append((Key, ExtraArgs))
        self.objetos[Key] = (Path(Filename).stat().st_size, ExtraArgs['Metadata']['sha256'])


def chaves_falsas():
    return pt.ChavesR2(endpoint='https://00112233445566778899aabbccddeeff.r2.cloudflarestorage.com',
                       access_key_id='0123456789abcdef0123456789abcdef',
                       secret_access_key='fedcba9876543210' * 4, url_publica=None)


def publicar(tmp, cliente, indice_antes=None, consultar=None, extra=()):
    """--publicar com dublês; devolve (código, texto, midia, a URL pública
    consultada)."""
    pasta = episodio(tmp)
    midia = Path(tmp) / 'midia'
    midia.mkdir(exist_ok=True)
    if indice_antes is not None:
        pt.escrever_json(midia / 'historias' / 'indice.json', indice_antes)
    urls = []

    def consultar_falso(url):
        urls.append(url)
        if consultar is not None:
            return consultar(url)
        return cliente.objetos.get(url.removeprefix(BASE), (None, None))[0]

    codigo, texto = preparar(pasta, Path(tmp) / 'preparadas', OuvidoFalso(), '--publicar',
                             '--midia', midia, *extra, ler_chaves=lambda caminho: chaves_falsas(),
                             criar_cliente=lambda chaves: cliente, consultar=consultar_falso)
    return codigo, texto, midia, urls


def ler_indice(midia):
    caminho = Path(midia) / 'historias' / 'indice.json'
    return json.loads(caminho.read_text(encoding='utf-8')) if caminho.exists() else None


def teste_publicar_sobe_a_chave_nova_confere_a_url_publica_e_escreve_o_indice():
    with tempfile.TemporaryDirectory() as tmp:
        cliente = ClienteFalso()
        codigo, texto, midia, urls = publicar(tmp, cliente)
        assert codigo == 0, texto
        [nome] = m4a_em(Path(tmp) / 'preparadas')
        sha = sha256_de(Path(tmp) / 'preparadas' / nome)
        chave = f'historias/{nome}'
        assert cliente.envios == [(chave, {'ContentType': 'audio/mp4', 'Metadata': {'sha256': sha}})], \
            cliente.envios
        assert cliente.apagados == []
        assert urls == [BASE + chave], urls
        indice = ler_indice(midia)
        assert indice['versao'] == 1 and indice['audios'] == BASE, indice
        assert indice['historias'] == [linha_impressa(texto)], indice
        assert ph.conferir_indice(indice) == []
        assert not (midia / pt.TRAVA).exists()     # a trava saiu
        # De novo, com o objeto lá: já estava, nada sobe.
        cliente.envios.clear()
        codigo, texto2 = preparar(Path(tmp) / 'serie' / '02 - Samuel de teste', Path(tmp) / 'prep2',
                                  OuvidoFalso(), '--publicar', '--midia', midia,
                                  ler_chaves=lambda c: chaves_falsas(),
                                  criar_cliente=lambda c: cliente,
                                  consultar=lambda url: cliente.objetos[url.removeprefix(BASE)][0])
        assert codigo == 0 and cliente.envios == [] and 'já estava' in texto2, texto2
        assert ler_indice(midia) == indice


def teste_publicar_nunca_sobrescreve_objeto_com_outro_conteudo():
    with tempfile.TemporaryDirectory() as tmp:
        cliente = ClienteFalso(outro_conteudo_em_h02=True)
        codigo, texto, midia, urls = publicar(tmp, cliente, indice_antes={
            'versao': 1, 'audios': BASE, 'historias': [historia(3)]})
        assert codigo == 1, texto
        assert 'nada foi sobrescrito' in texto, texto
        assert cliente.envios == [] and cliente.apagados == [] and urls == []
        assert ler_indice(midia) == {'versao': 1, 'audios': BASE, 'historias': [historia(3)]}
        assert not (midia / pt.TRAVA).exists()
        # Nenhum segredo na tela.
        for segredo in ('0123456789abcdef', 'fedcba98', '00112233445566778899'):
            assert segredo not in texto


def teste_publicar_mantem_as_outras_historias_e_troca_a_de_mesmo_id():
    with tempfile.TemporaryDirectory() as tmp:
        antes = {'versao': 1, 'audios': BASE,
                 'historias': [historia(3, 'c' * 64), historia(2, 'b' * 64, 'Velha'), historia(1)]}
        cliente = ClienteFalso()
        codigo, texto, midia, _ = publicar(tmp, cliente, indice_antes=antes)
        assert codigo == 0, texto
        indice = ler_indice(midia)
        assert [h['id'] for h in indice['historias']] == ['h03', 'h02', 'h01'], indice
        assert indice['historias'][0] == historia(3, 'c' * 64)
        assert indice['historias'][2] == historia(1)
        assert indice['historias'][1] == linha_impressa(texto) != historia(2, 'b' * 64, 'Velha')


def teste_publicar_recusa_antes_de_subir_indice_existente_invalido_e_url_publica_errada():
    with tempfile.TemporaryDirectory() as tmp:
        cliente = ClienteFalso()
        ruim = {'versao': 1, 'audios': BASE, 'historias': [dict(historia(3), sha256='xyz')]}
        codigo, texto, midia, urls = publicar(tmp, cliente, indice_antes=ruim)
        assert codigo == 1 and 'sha256' in texto, texto
        assert cliente.envios == [] and urls == [] and ler_indice(midia) == ruim
    with tempfile.TemporaryDirectory() as tmp:
        cliente = ClienteFalso()
        codigo, texto, midia, urls = publicar(tmp, cliente, consultar=lambda url: 999)
        assert codigo == 1 and 'Content-Length' in texto, texto
        assert len(urls) == 1 and ler_indice(midia) is None, (urls, ler_indice(midia))


def teste_publicar_recusa_com_a_trava_de_outra_publicacao():
    with tempfile.TemporaryDirectory() as tmp:
        midia = Path(tmp) / 'midia'
        midia.mkdir()
        (midia / pt.TRAVA).write_text('2026-11-30 10:00:00 PID 1\n', encoding='utf-8')
        cliente = ClienteFalso()
        codigo, texto, _, urls = publicar(tmp, cliente)
        assert codigo == 1 and 'trava' in texto, texto
        assert cliente.envios == [] and cliente.consultas == [] and ler_indice(midia) is None
        assert (midia / pt.TRAVA).exists()        # a de outra publicação fica


def teste_simular_escreve_o_indice_na_pasta_temporaria_sem_chaves_nem_r2():
    with tempfile.TemporaryDirectory() as tmp:
        pasta = episodio(tmp)
        midia = Path(tmp) / 'midia-simulada'

        def nunca(*_):
            raise AssertionError('a simulação não lê chaves nem fala com o R2')

        codigo, texto = preparar(pasta, Path(tmp) / 'preparadas', OuvidoFalso(), '--simular',
                                 '--midia', midia, ler_chaves=nunca, criar_cliente=nunca,
                                 consultar=nunca)
        assert codigo == 0, texto
        assert ler_indice(midia)['historias'] == [linha_impressa(texto)]
        # Sem --midia, ou com --midia no repositório real: recusa.
        for argv in ((), ('--midia', str(ph.RAIZ / 'historias'))):
            try:
                preparar(pasta, Path(tmp) / 'p3', OuvidoFalso(), '--simular', *argv)
            except SystemExit as e:
                assert e.code not in (0, None), e.code
            else:
                raise AssertionError(f'deveria ter recusado {argv}')


# ---------------------------------------------------------------------------
# O modo ES (versão 10 do app, Task 5): a voz do senhor A + a trilha própria
# ---------------------------------------------------------------------------

TITULO_ES = 'Samuel, la voz que llamaba de noche'
TEXTO_DO_FIM_ES = ('Habla, Señor, que tu servidor escucha. En el nombre del Padre, y del Hijo, y '
                   'del Espíritu Santo. Amén.')
VOZ_S = 6.0             # a narração sintética


class OuvidoEs:
    """O ouvido em espanhol: só a prova do fim é pedida (não há corte a achar)."""

    def __init__(self, texto=TEXTO_DO_FIM_ES):
        self._texto, self.chamadas = texto, []

    def palavras(self, wav):
        raise AssertionError('o modo ES não procura corte: a narração já termina no Amén')

    def texto(self, wav):
        self.chamadas.append(('texto', duracao_de(wav)))
        return self._texto


def episodio_es(tmp, nome='02 - Samuel de teste', trilha=('propria-a.mp3', 'propria-b.mp3'),
                titulos=True, faixas=('propria-a.mp3', 'propria-b.mp3')):
    """(pasta do episódio, a narração, a pasta das músicas). A narração é um
    tom de 440 Hz a 24 kHz mono em FLAC (como a do Kaggle); as faixas, tons
    de 220 Hz de 4 s cada: juntas não cobrem a história, e a trilha tem de
    dar a volta."""
    raiz = Path(tmp)
    pasta = raiz / 'serie' / nome
    pasta.mkdir(parents=True)
    escrever_cenas(pasta, CENAS_BOAS)
    with open(pasta / 'cenas.py', 'a', encoding='utf-8') as f:
        f.write(f'META = {{"arquivo": "x", "trilha_propria": {list(trilha)!r}, "volume_trilha": 0.12}}\n')
    if titulos:
        (pasta / '_titulos_es.json').write_text(json.dumps(
            {'serie': 'Biblia para dormir', 'episodio': TITULO_ES}, ensure_ascii=False), encoding='utf-8')
    # a voz gratuita da Microsoft mora na pasta do episódio e nunca entra
    audio_final(pasta / '_audio_gratis_es.m4a', segundos=5.0, silencio=(1.0, 2.0))
    musicas = raiz / 'musicas'
    musicas.mkdir()
    for faixa in faixas:
        _ffmpeg('-f', 'lavfi', '-i', 'sine=frequency=220:sample_rate=44100:duration=4', '-af', 'volume=4',
                '-ac', '2', '-c:a', 'libmp3lame', '-q:a', '5', str(musicas / faixa))
    narracao = raiz / 'kaggle' / 'historias' / 'h02.flac'
    narracao.parent.mkdir(parents=True)
    _ffmpeg('-f', 'lavfi', '-i', f'sine=frequency=440:sample_rate=24000:duration={VOZ_S}', '-af', 'volume=2',
            '-ac', '1', '-c:a', 'flac', str(narracao))
    return pasta, narracao, musicas


def preparar_es(pasta, narracao, musicas, saida, ouvido, *extra, **dubles):
    argv = [str(pasta), '--es', str(narracao), '--musicas', str(musicas), '--saida', str(saida),
            *map(str, extra)]
    texto = io.StringIO()
    with contextlib.redirect_stdout(texto):
        codigo = ph.main(argv, ouvido=ouvido, **dubles)
    return codigo, texto.getvalue()


def potencia_em(arquivo, hz, inicio, duracao):
    """A amplitude (0 a 1) de uma frequência num trecho (Goertzel simples)."""
    r = subprocess.run(['ffmpeg', '-v', 'error', '-ss', str(inicio), '-t', str(duracao), '-i',
                        str(arquivo), '-f', 's16le', '-ac', '1', '-ar', '8000', '-'],
                       capture_output=True, check=True)
    amostras = array.array('h', r.stdout)
    s = sum(a * math.sin(2 * math.pi * hz * k / 8000) for k, a in enumerate(amostras))
    c = sum(a * math.cos(2 * math.pi * hz * k / 8000) for k, a in enumerate(amostras))
    return 2 * math.hypot(s, c) / len(amostras) / 32768


def teste_es_mixa_a_voz_do_senhor_a_com_a_trilha_propria_e_desce_no_fim():
    with tempfile.TemporaryDirectory() as tmp:
        pasta, narracao, musicas = episodio_es(tmp)
        antes = retrato(pasta)
        ouvido = OuvidoEs()
        saida = Path(tmp) / 'preparadas'
        codigo, texto = preparar_es(pasta, narracao, musicas, saida, ouvido)
        assert codigo == 0, texto
        assert retrato(pasta) == antes                      # a pasta do episódio é só lida
        [nome] = m4a_em(saida)
        pronto = saida / nome
        assert re.fullmatch(r'h02-[0-9a-f]{8}\.m4a', nome), nome
        fluxo = fluxo_de_audio(pronto)
        assert (fluxo['codec_name'], fluxo['profile'], fluxo['channels'], fluxo['sample_rate']) == \
            ('aac', 'LC', 1, '44100'), fluxo
        assert 40000 <= int(fluxo['bit_rate']) <= 56000, fluxo
        assert caixas_do_mp4(pronto).index('moov') < caixas_do_mp4(pronto).index('mdat')
        total = VOZ_S + ph.CAUDA_ES
        assert abs(duracao_de(pronto) - total) <= 0.1, duracao_de(pronto)
        # a voz (440 Hz) manda enquanto fala e some depois; a trilha (220 Hz) está por baixo o tempo
        # todo — também depois dos 8 s das duas faixas (deu a volta) — e desce no fim
        voz, trilha = potencia_em(pronto, 440, 3.5, 1.0), potencia_em(pronto, 220, 3.5, 1.0)
        assert voz > 0.05 and 0.001 < trilha < voz / 3, (voz, trilha)
        assert potencia_em(pronto, 440, VOZ_S + 0.3, 0.8) < voz / 20
        depois = potencia_em(pronto, 220, VOZ_S + 0.3, 0.8)
        assert depois > 0.001, depois
        assert potencia_em(pronto, 220, total - 0.25, 0.2) < depois / 2
        # a prova ouviu o fim do arquivo pronto, em espanhol
        assert [c[0] for c in ouvido.chamadas] == ['texto'] and ouvido.chamadas[0][1] <= ph.PROVA + 0.1
        linha = linha_impressa(texto)
        assert linha == {'id': 'h02', 'n': 2, 'titulo': TITULO_ES, 'duracaoS': int(round(duracao_de(pronto))),
                         'tradicoes': ['catolico'], 'arquivo': f'es/historias/{nome}',
                         'bytes': pronto.stat().st_size, 'sha256': sha256_de(pronto)}, linha
        assert nome == f'h02-{linha["sha256"][:8]}.m4a'
        assert 'nada foi enviado' in texto


def teste_es_o_nivel_da_voz_nao_depende_do_volume_que_veio_do_kaggle():
    with tempfile.TemporaryDirectory() as tmp:
        pasta, narracao, musicas = episodio_es(tmp)
        baixa = narracao.with_name('baixa.flac')
        _ffmpeg('-i', str(narracao), '-af', 'volume=0.1', '-c:a', 'flac', str(baixa))
        medidas = []
        for k, voz in enumerate((narracao, baixa)):
            saida = Path(tmp) / f'p{k}'
            codigo, texto = preparar_es(pasta, voz, musicas, saida, OuvidoEs())
            assert codigo == 0, texto
            [nome] = m4a_em(saida)
            medidas.append(potencia_em(saida / nome, 440, 3.5, 1.0) / potencia_em(saida / nome, 220, 3.5, 1.0))
        assert abs(medidas[0] / medidas[1] - 1) < 0.25, medidas     # a mesma distância entre a voz e a trilha


def teste_es_a_voz_gratuita_da_microsoft_nunca_entra():
    with tempfile.TemporaryDirectory() as tmp:
        pasta, narracao, musicas = episodio_es(tmp)
        copia = Path(tmp) / 'kaggle' / '_audio_gratis_es.m4a'
        copia.write_bytes((pasta / '_audio_gratis_es.m4a').read_bytes())
        dentro = pasta / 'h02.flac'
        for voz, trecho in ((pasta / '_audio_gratis_es.m4a', 'pasta do episódio'), (copia, 'gratuita')):
            ouvido = OuvidoEs()
            codigo, texto = preparar_es(pasta, voz, musicas, Path(tmp) / 'preparadas', ouvido)
            assert codigo == 1 and trecho in texto and 'nada foi ouvido nem escrito' in texto, texto
            assert ouvido.chamadas == [] and m4a_em(Path(tmp) / 'preparadas') == []
        assert not dentro.exists()


def teste_es_trilha_que_nao_e_propria_ou_que_falta_recusa():
    for trilha, faixas, trecho in ((('lovely.mp3',), ('lovely.mp3',), 'propria-'),
                                   (('propria-a.mp3', 'propria-c.mp3'), ('propria-a.mp3',), 'propria-c.mp3'),
                                   ((), ('propria-a.mp3',), 'trilha_propria')):
        with tempfile.TemporaryDirectory() as tmp:
            pasta, narracao, musicas = episodio_es(tmp, trilha=trilha, faixas=faixas)
            codigo, texto = preparar_es(pasta, narracao, musicas, Path(tmp) / 'preparadas', OuvidoEs())
            assert codigo == 1 and trecho in texto, texto
            assert m4a_em(Path(tmp) / 'preparadas') == []


def teste_es_sem_o_titulo_em_espanhol_pede_o_titulo():
    with tempfile.TemporaryDirectory() as tmp:
        pasta, narracao, musicas = episodio_es(tmp, titulos=False)
        codigo, texto = preparar_es(pasta, narracao, musicas, Path(tmp) / 'preparadas', OuvidoEs())
        assert codigo == 1 and '--titulo' in texto, texto
        codigo, texto = preparar_es(pasta, narracao, musicas, Path(tmp) / 'preparadas', OuvidoEs(),
                                    '--titulo', 'Samuel de prueba')
        assert codigo == 0 and linha_impressa(texto)['titulo'] == 'Samuel de prueba', texto


def teste_es_prova_do_fim_recusa_a_chamada_do_sabado_e_o_fim_sem_amen():
    for ouvido_diz, trecho in ((TEXTO_DO_FIM_ES + ' El sábado que viene hay otra historia.', 'otra historia'),
                               ('Habla, Señor, que tu servidor escucha.', 'Amén'),
                               (TEXTO_DO_FIM_ES + ' Buenas noches.', 'noches')):
        with tempfile.TemporaryDirectory() as tmp:
            pasta, narracao, musicas = episodio_es(tmp)
            codigo, texto = preparar_es(pasta, narracao, musicas, Path(tmp) / 'preparadas',
                                        OuvidoEs(ouvido_diz))
            assert codigo == 1 and 'REPROVADA' in texto and trecho in texto, texto
            assert m4a_em(Path(tmp) / 'preparadas') == []
    assert ph.conferir_prova(TEXTO_DO_FIM_ES + ' [Música]', 'es') == []


def teste_es_o_indice_tem_a_pasta_das_historias_em_espanhol():
    boa = dict(historia(2), arquivo='es/historias/h02-aaaaaaaa.m4a', titulo=TITULO_ES)
    indice = {'versao': 1, 'audios': BASE, 'historias': [boa]}
    assert ph.conferir_indice(indice, 'es') == []
    # o índice de uma língua não aceita o áudio da outra
    assert any('es/historias/' in p for p in ph.conferir_indice(
        {'versao': 1, 'audios': BASE, 'historias': [historia(2)]}, 'es'))
    assert any('historias/' in p for p in ph.conferir_indice(indice))


def teste_es_simular_escreve_es_historias_indice_json_e_nao_toca_no_do_portugues():
    with tempfile.TemporaryDirectory() as tmp:
        pasta, narracao, musicas = episodio_es(tmp)
        midia = Path(tmp) / 'midia-simulada'
        pt.escrever_json(midia / 'historias' / 'indice.json',
                         {'versao': 1, 'audios': BASE, 'historias': [historia(5)]})
        antes = (midia / 'historias' / 'indice.json').read_bytes()

        def nunca(*_):
            raise AssertionError('a simulação não lê chaves nem fala com o R2')

        codigo, texto = preparar_es(pasta, narracao, musicas, Path(tmp) / 'preparadas', OuvidoEs(),
                                    '--simular', '--midia', midia, ler_chaves=nunca, criar_cliente=nunca,
                                    consultar=nunca)
        assert codigo == 0, texto
        indice = json.loads((midia / 'es' / 'historias' / 'indice.json').read_text(encoding='utf-8'))
        assert indice == {'versao': 1, 'audios': BASE, 'historias': [linha_impressa(texto)]}, indice
        assert (midia / 'historias' / 'indice.json').read_bytes() == antes


def teste_es_publicar_sobe_em_es_historias_e_junta_as_historias_em_ordem():
    with tempfile.TemporaryDirectory() as tmp:
        pasta, narracao, musicas = episodio_es(tmp)
        midia = Path(tmp) / 'midia'
        outra = dict(historia(5), arquivo='es/historias/h05-bbbbbbbb.m4a')
        pt.escrever_json(midia / 'es' / 'historias' / 'indice.json',
                         {'versao': 1, 'audios': BASE, 'historias': [outra]})
        cliente, urls = ClienteFalso(), []

        def consultar(url):
            urls.append(url)
            return cliente.objetos.get(url.removeprefix(BASE), (None, None))[0]

        codigo, texto = preparar_es(pasta, narracao, musicas, Path(tmp) / 'preparadas', OuvidoEs(),
                                    '--publicar', '--midia', midia, ler_chaves=lambda c: chaves_falsas(),
                                    criar_cliente=lambda c: cliente, consultar=consultar)
        assert codigo == 0, texto
        [nome] = m4a_em(Path(tmp) / 'preparadas')
        chave = f'es/historias/{nome}'
        sha = sha256_de(Path(tmp) / 'preparadas' / nome)
        assert cliente.envios == [(chave, {'ContentType': 'audio/mp4', 'Metadata': {'sha256': sha}})]
        assert cliente.apagados == [] and urls == [BASE + chave], urls
        indice = json.loads((midia / 'es' / 'historias' / 'indice.json').read_text(encoding='utf-8'))
        assert [h['id'] for h in indice['historias']] == ['h05', 'h02'], indice
        assert indice['historias'][1] == linha_impressa(texto)
        assert not (midia / 'historias' / 'indice.json').exists()
        assert 'es/historias/indice.json' in texto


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
