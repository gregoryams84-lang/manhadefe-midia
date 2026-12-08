# Manhã de Fé — mídia

Arquivos públicos que o aplicativo **Manhã de Fé** baixa em segundo plano
(narrações, imagens, o áudio do Terço e o das orações guiadas), servidos em `https://midia.manhadefe.com.br/` pelo
GitHub Pages. Nenhum dado pessoal passa por aqui: são arquivos iguais para
todo mundo.

## Estrutura

| Pasta | Conteúdo | Nome do arquivo |
|---|---|---|
| `narracao/catolico/` | narração dos cartões e festas, voz do Padre | `<id>.m4a` (ex.: `comum-001.m4a`, `movel-pascoa.m4a`) |
| `narracao/evangelico/` | narração dos cartões e festas, voz do Pastor | `<id>.m4a` |
| `imagens/` | imagem neutra (aquarela) e arte sacra do cartão | `<id>.webp` e `<id>-catolico.webp` |
| `santos/` | narração e retrato do santo do dia | `<MM-DD>.m4a` e `<slug>.webp` |
| `hinos/` | gravação do hino do dia | `<slug>.m4a` |
| `terco/` | áudio do Terço, camada católica (os 4 conjuntos de mistérios × 7 trechos; baixável desde 25/09/2026) | `<misterio>-<trecho>.m4a` (ex.: `gozosos-abertura.m4a`, `dolorosos-dezena-3.m4a`, `luminosos-fecho.m4a`) |
| `oracoes/` | áudio das orações guiadas, camada da tradição (as 4 comuns e as de cada tradição; baixável desde 09/10/2026, decisão D3) | `<id>.m4a` (ex.: `salmo-23.m4a`, `ave-maria.m4a`, `pai-nosso-evangelico.m4a`) |
| `es/` | a mídia do app em espanhol (**Mañana de Fe**, só católico): `es/narracao/catolico/`, `es/santos/` (a voz de cada dia e as artes novas), `es/terco/`, `es/oracoes/` (com `marcas.json` em cada uma) e, da Task 18, `es/novela/` e `es/imagens/`. As imagens dos cartões e os retratos dos santos que o espanhol cita sem `es/` são os do português, divididos | os mesmos nomes do português (`es/narracao/catolico/comum-001.m4a`, `es/santos/12-12.m4a`, `es/santos/<slug>.webp`) |
| `ferramentas/` | scripts de produção (não são publicados pelo app) | |

Formatos: áudio AAC mono ~32 kbps (`.m4a`); imagens WebP 1080 × 1350.

## `manifesto.json`

Lista cada arquivo com `bytes` e `sha256`. O aplicativo só usa arquivo
íntegro e substitui automaticamente quando o hash muda.

**Não editar à mão.** Gerar sempre a partir do repositório do app:

```
dart run tool/midia/gerar_manifesto.dart ../manhadefe-midia
dart run tool/lint_conteudo.dart --manifesto=../manhadefe-midia/manifesto.json
```

Mudou alguma imagem de `imagens/` ou algum `.webp` de `santos/`? Regere
também o `manifesto-es.json` (`... --sabor=es`), no mesmo commit: o app em
espanhol divide essas imagens e, sem isso, as recusa sem aviso (ver «O app
em espanhol», abaixo).

Depois: commit (mídia e manifesto no mesmo push), push, e aguardar ~10 min
de propagação do CDN. Então conferir que o servidor serve o que o manifesto
promete — um HEAD em cada entrada do manifesto publicado (200 e
Content-Length = bytes) e em cada vídeo da novela pela base `videos` do
índice; o manifesto publicado tem de ser o deste repositório (senão o push
não chegou):

```
python ferramentas/conferir_servidor.py --midia .
```

Lista o que falhou e sai com 1; nada falhou, 0. Nunca escreve nada.

## O app em espanhol: `es/` e `manifesto-es.json`

O app em espanhol tem o manifesto dele, `manifesto-es.json`: lista a mídia
de `es/` e as imagens do português que ele divide (`imagens/`, os retratos
de `santos/`). O `manifesto.json` do português não muda por causa do
espanhol. **Não editar à mão.** Tudo a partir do repositório do app:

> **Atenção — imagem dividida mudou? Regere o `manifesto-es.json`.** Ele
> guarda o sha256 de cada imagem que o espanhol divide com o português
> (`imagens/` e os `.webp` de `santos/`). Sempre que uma delas mudar — uma
> arte refeita, um retrato trocado —, rode de novo, no mesmo commit:
>
> ```
> dart run tool/midia/gerar_manifesto.dart ../manhadefe-midia --sabor=es
> ```
>
> Senão o app em espanhol baixa a imagem nova, vê que o sha256 não bate com
> o do `manifesto-es.json` e a recusa **sem aviso nenhum**. Regerar só o
> `manifesto.json` do português não basta, e o `conferir_servidor.py` não
> pega (o HEAD só vê o tamanho).

1. Montar `es/` com as gravações (`../gravacoes-es`: `narracao/`,
   `santos/`, `terco/`, `oracoes/`; `primeira_abertura/` vai dentro do app e
   fica de fora). Primeiro só olhando (`--simular` não escreve nada: lista
   o que copiaria, o que falta e o tamanho do site publicado, que tem de
   ficar abaixo de 900 MB — acima disso, recusa), depois de verdade:

   ```
   dart run tool/midia/preparar_midia_es.dart ../gravacoes-es ../manhadefe-midia --simular
   dart run tool/midia/preparar_midia_es.dart ../gravacoes-es ../manhadefe-midia
   ```

   Recusa (sai com 1 e não copia nada) arquivo vazio, áudio que falta,
   arte nova que falta, arquivo que sobra, voz fora de `assets/audio/es/`,
   marca que não bate, a voz que ficou velha
   (`espanhol/audios_a_regravar.json` no app) e o site publicado previsto
   acima de 900 MB. Cada cópia vai primeiro para `<destino>.parte` e só
   então é renomeada: se falhar no meio, o `.parte` é apagado e nada fica
   pela metade em `es/` (rode de novo). Copia só o que mudou, escreve
   `es/terco/marcas.json` e `es/oracoes/marcas.json` (chaves com `es/`), e
   no fim gera o `manifesto-es.json` e roda o lint espanhol `--estrito`.
   Da Task 18, leva também a voz dos capítulos da novela espanhola (os
   citados em `es/novela/temporadas.json`) para `es/narracao/catolico/`.
   Nunca apaga nada, nunca toca em `es/novela/` nem em `es/imagens/` (são
   do `publicar_temporada.py --sabor es`, abaixo), nunca faz commit nem
   push.

2. Os dois passos do fim, à mão, quando for preciso refazer:

   ```
   dart run tool/midia/gerar_manifesto.dart ../manhadefe-midia --sabor=es
   dart run tool/lint_conteudo.dart --sabor=es --manifesto=../manhadefe-midia/manifesto-es.json
   ```

3. Commit por caminho, push só com o OK do Gregory e, ~10 min depois:

   ```
   python ferramentas/conferir_servidor.py --midia . --manifesto manifesto-es.json
   ```

   (o `manifesto-es.json` publicado é o deste repositório? cada entrada dele
   responde 200 com o tamanho certo? cada vídeo da novela espanhola, pela
   base `videos` do `es/novela/temporadas.json`?). Com `--so-novela`, só a
   novela espanhola (`es/novela/`, as capas de `es/imagens/`, a voz dos
   capítulos e os vídeos) — e, sem ela no ar (o índice fora do
   `manifesto-es.json` ou sem nenhuma temporada), sai com 1 dizendo isso.

## Publicar uma temporada da novela (o dia da publicação)

1. `python ferramentas/publicar_temporada.py "<pasta da entrega>" --motor elevenlabs`
   (confere a entrega, sobe os vídeos ao R2 sem sobrescrever, escreve os
   JSONs, as capas e as legendas, gera só a voz que mudou, confere por STT,
   refaz o manifesto e roda o lint — `--simular` antes, numa pasta
   temporária, para ver o que faria; `--help` para o resto).
   Com o domínio dos vídeos no ar (o DNS do `manhadefe.com.br` na
   Cloudflare), acrescente `--videos-base https://video.manhadefe.com.br/`:
   sem a opção e sem índice anterior, a base `videos` do índice sai da
   Public Development URL do R2 (`*.r2.dev`, que a Cloudflare limita), com
   aviso — e corrigir depois é republicar só o índice e o manifesto.
2. Commit por caminho (`git add -- <novos>`; `git commit -- <caminhos>`), com
   cada `.origem` junto do `.m4a` dele. Push só com o OK do Gregory.
3. ~10 min depois: `python ferramentas/conferir_servidor.py --midia .` (ou
   `--so-novela`; `--paralelo 4` se o Pages limitar os HEADs — o padrão é
   8). Só com "tudo no ar" a temporada está publicada.

## Publicar uma temporada da novela em espanhol (Task 18)

A novela do app em espanhol (**Mañana de Fe**, só católico) mora em
`es/`: a temporada e o índice em `es/novela/` (`es/novela/<t>.json`,
`es/novela/temporadas.json`, a legenda `es/novela/<t>c<n>.srt`), a capa em
`es/imagens/<t>c<n>.webp`, a voz do cartão do dia em
`es/narracao/catolico/<t>c<n>.m4a` e os vídeos no R2 em
`es/video/<t>/<NN>-catolico.mp4`, servidos pela base `videos` do índice
espanhol (`https://video.manhadefe.com.br/es/`). Tudo listado no
`manifesto-es.json`; o português (`novela/`, `imagens/`, `manifesto.json`)
não muda.

A entrega é a do português com `"versoes": ["catolico"]` (um vídeo por
capítulo, só os `NN-catolico.mp4`), os textos em espanhol (a oração termina
em «Amén.»; versículo até 173 caracteres; reflexão de 40 a 110 palavras; a
pergunta e a exclamação abertas com «¿» e «¡»).

1. Primeiro só olhando, numa pasta temporária:

   ```
   python ferramentas/publicar_temporada.py "<pasta da entrega>" --sabor es --simular --midia <pasta temporária>
   ```

   e depois de verdade (`--inicio AAAA-MM-DD` refaz as datas dos capítulos
   a partir dessa, sem mexer na pasta da entrega):

   ```
   python ferramentas/publicar_temporada.py "<pasta da entrega>" --sabor es [--inicio AAAA-MM-DD]
   ```

   Confere a entrega, sobe os vídeos para `es/video/` no R2 sem
   sobrescrever (as regras de sempre: `--substituir-videos`, a trava, o
   HEAD pela URL pública), escreve `es/novela/` e `es/imagens/`, refaz o
   `manifesto-es.json` (`gerar_manifesto.dart --sabor=es`) e roda o lint
   espanhol. A base `videos` sai de `--videos-base`, senão do índice
   espanhol, senão da do português + `es/`; termina em `es/`. NÃO gera voz
   (`--motor` e `--refazer` são erro): o resumo lista a
   `es/narracao/catolico/<t>c<n>.m4a` que falta e dá o comando do texto
   dela, no app:

   ```
   python -I espanhol/ferramentas/narracao_es.py --temporadas <este repositório>/es/novela <saida.json>
   ```

   Gravada a voz, o `preparar_midia_es.dart` a traz para
   `es/narracao/catolico/` (ver «O app em espanhol», acima).
2. Commit por caminho (`git add -- <novos>`; `git commit -- <caminhos>`).
   Push só com o OK do Gregory.
3. ~10 min depois:
   `python ferramentas/conferir_servidor.py --midia . --manifesto manifesto-es.json`
   (ou com `--so-novela`). Só com "tudo no ar" a temporada está publicada.

A temporada de teste em espanhol (a `t0` de 2 capítulos de 10 s, com os
textos de dois cartões do app em espanhol), para um ensaio:
`python ferramentas/temporada_de_teste.py <pasta> --inicio AAAA-MM-DD --sabor es`.

## Higiene

- Sem Git LFS (o Pages serviria o ponteiro, não o arquivo).
- Quando `.git` passar de ~700 MB (regravações acumulam blobs), recomeçar o
  histórico com `git checkout --orphan` e force push; o site não usa o
  histórico.
