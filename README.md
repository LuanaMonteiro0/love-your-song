# Love Your Song

Player de música **local e offline** para ouvir suas próprias músicas com carinho — com biblioteca, visualização de álbuns por pasta e da biblioteca inteira, favoritas, playlists, fila, capas e letras `.lrc` sincronizadas em destaque. Interface em português do Brasil, na mesma família visual do LRC Studio.

![Tela "Tocando agora" com letra sincronizada](docs/screenshots/now_playing.png)

## Destaques

- **Toca a sua música:** play/pausa, anterior/próxima, barra de progresso, volume com mudo, modo aleatório e repetição (desligada, fila inteira ou uma música).
- **Biblioteca organizada:** adicione suas pastas de músicas (ou arraste-as para a janela), pesquise por título, artista ou álbum (ignorando acentos e maiúsculas), filtre por **Com letra / Sem letra / Favoritas** e por pasta.
- **Álbuns dentro de uma pasta:** ao abrir uma pasta na barra lateral, alterne entre **Faixas** e **Álbuns**. A visão de álbuns agrupa as músicas pelas etiquetas de álbum (ou pela subpasta, quando não há etiqueta), mostra capa, artista, quantidade de faixas e duração; clique em um álbum para ver e tocar só as faixas dele.
- **Álbuns da biblioteca:** a seção **Álbuns** na barra de navegação, ao lado de **Biblioteca**, reúne todos os álbuns de todas as pastas numa grade só. Busca, filtros, detalhe e reprodução por álbum funcionam do mesmo jeito, sem precisar escolher uma pasta antes.
- **Abrir com:** abra uma música direto do Explorer (ou por linha de comando), toque na hora e navegue com anterior/próxima entre todas as músicas da mesma pasta; abra uma pasta e ela entra como atalho na barra lateral.
- **Favoritas:** marque suas músicas preferidas pela lista, pela barra do player, pela tela "Tocando agora" ou pelo teclado.
- **Playlists:** crie listas com nome próprio na barra lateral, adicione músicas da biblioteca ou abertas com "Abrir com", pesquise, reordene, remova e toque tudo na ordem escolhida — sem nunca apagar seus arquivos.
- **Letras `.lrc` sincronizadas:** encontra automaticamente o `.lrc` que está ao lado do áudio, permite associar manualmente qualquer outro arquivo e destaca o verso atual com rolagem suave.
- **Karaokê:** em arquivos com marcação de palavra (LRC aprimorado), a linha atual é preenchida progressivamente conforme a música.
- **Ajuste fino do tempo:** adiante ou atrase a letra em passos de 0,1 s, com até ±30 s, e o ajuste fica salvo por música.
- **Clique para pular:** clique em qualquer verso da letra para ir direto ao instante em que ele aparece.
- **Capas e clima:** capa embutida no áudio, `cover.jpg` da pasta ou uma arte gerada em degradê; a tela "Tocando agora" usa a capa como fundo ambiente desfocado.
- **Visual autoral:** janela em azul-noite, texto creme, acento dourado e detalhes menta; botões, sliders, lista e letras desenhados com `QPainter`.
- **Aparência e acessibilidade:** ajuste a escala geral da interface (com sugestão automática para monitores 4K), a fonte, o tamanho, o espaçamento e as cores do leitor de letras, o tamanho e as cores dos menus e a cor de destaque — com pré-visualização ao vivo em **Configurações** (`Ctrl+,`).
- **ALAC sem perdas:** além de MP3, FLAC, WAV, OGG, OPUS, M4A, MP4, AAC e WMA, o app lê e toca arquivos ALAC em `.m4a`, `.mp4` e `.alac`.

| Biblioteca | Favoritas |
| --- | --- |
| ![Biblioteca](docs/screenshots/library.png) | ![Favoritas](docs/screenshots/favorites.png) |

| Primeiro uso | Tocando agora sem letra |
| --- | --- |
| ![Biblioteca vazia](docs/screenshots/library_empty.png) | ![Tocando agora sem letra](docs/screenshots/now_playing_no_lyrics.png) |

![Playlist aberta com músicas, capa e reprodução em andamento](docs/screenshots/playlists.png)

![Álbuns de uma pasta em grade, com capas e contagem de faixas](docs/screenshots/albums.png)

![Seção Álbuns com todos os álbuns da biblioteca agrupados](docs/screenshots/library_albums.png)

## Como executar

### Instalação em um clique (Windows 10/11, 64 bits)

Dê dois cliques em **`instalar.bat`** na pasta `love-your-song/`.

- Se o Python 3.10+ não estiver instalado, o instalador tenta instalá-lo pelo `winget` ou pelo instalador oficial do Python 3.12 (sem exigir administrador).
- Cria/reaproveita o `.venv`, instala PySide6, mutagen e PyInstaller, e gera `dist\Love Your Song.exe`.
- Copia o executável para `%LOCALAPPDATA%\Programs\Love Your Song\Love Your Song.exe` e cria os atalhos **Love Your Song** na Área de Trabalho e no Menu Iniciar.
- Registra o app no menu **Abrir com** do Windows e no menu de contexto de músicas e pastas (só para o seu usuário, sem pedir administrador).
- Se o Love Your Song estiver aberto durante uma atualização, o instalador fecha o app para substituir o executável.

É preciso ter internet apenas na primeira vez (para baixar dependências). O app em si funciona sem conexão.

> **Windows 7/8:** não é compatível com a tecnologia atual (Python 3.10+ e Qt 6/PySide6 exigem Windows 10 ou 11 de 64 bits). O `instalar.bat` detecta isso e mostra um aviso claro.

### Executável pronto (Windows)

Se a pasta `dist/` já tiver sido gerada ou depois de rodar o instalador, abra o atalho **Love Your Song** na Área de Trabalho ou execute:

```
dist\Love Your Song.exe
```

Também é possível usar `iniciar.bat` ou `run.ps1`, que preferem o `.venv` do projeto e, na falta dele, abrem o executável.

### A partir do código-fonte

Requisitos: **Python 3.10 ou superior** (testado com Python 3.12 no Windows).

```powershell
cd love-your-song
py -3 -m venv .venv
.\.venv\Scripts\python.exe -m pip install -r requirements.txt
.\.venv\Scripts\python.exe -m loveyoursong
```

Também funciona com `python love_your_song.py` ou dando dois cliques em `iniciar.bat`.

## Como usar

### Biblioteca

1. Na primeira vez, clique em **Adicionar pasta de músicas** (ou arraste uma pasta para a janela) e escolha onde estão seus arquivos de áudio. Você pode adicionar quantas pastas quiser; tudo que estiver dentro delas entra na biblioteca.
2. As músicas aparecem com capa, título, artista, álbum, duração e o estado da letra (um selo **LRC** em verde-menta para letras sincronizadas ou um selo discreto para letras sem sincronia).
3. Use a **busca** no canto superior direito (por título, artista, álbum ou nome do arquivo) e os botões de filtro **Tudo / Favoritas / Com letra / Sem letra**. A barra lateral também navega entre **Tocando agora**, **Biblioteca**, **Álbuns**, **Favoritas**, cada pasta adicionada e suas **playlists**; no rodapé ficam **Configurações** e a dica de uso.
4. Clique em uma música para tocar. A faixa em reprodução ganha destaque dourado com um pequeno equalizador animado.
5. Clique com o **botão direito** em qualquer música para: **Tocar agora**, **Favoritar / Remover das favoritas**, **Adicionar à playlist**, **Associar letra .lrc…**, **Desvincular letra** (quando há vínculo manual), **Abrir local do arquivo** (abre o Explorador com o arquivo selecionado) e **Copiar local do arquivo** (copia o caminho completo).
6. Para remover uma pasta da biblioteca, clique com o botão direito nela na barra lateral e escolha **Remover pasta da biblioteca**. **Nenhum arquivo do seu computador é apagado** — a pasta só deixa de ser exibida.
7. A **última música ouvida** é lembrada: ao abrir o app, ela já fica preparada no player (sem começar a tocar) com a letra carregada.

### Álbuns dentro de uma pasta

1. Clique em uma **pasta** na barra lateral. Acima da lista aparece a barra da pasta, com o chip do nome e a alternância **Faixas / Álbuns** (por padrão, a pasta continua abrindo em **Faixas**).
2. Escolha **Álbuns** para ver uma grade com todos os álbuns daquela pasta. As faixas são agrupadas pela etiqueta **álbum**; quando o arquivo não tem essa etiqueta, vale o nome da subpasta onde ele está. Álbuns com artistas diferentes aparecem como **Vários artistas**.
3. Cada cartão mostra a capa, o nome do álbum, o artista, a quantidade de faixas e a duração total. A busca e os chips **Tudo / Favoritas / Com letra / Sem letra** continuam valendo e filtram os álbuns e as faixas exibidas.
4. Clique em um álbum para abrir o detalhe: capa maior, artista, quantidade de faixas, duração e a lista ordenada por número de faixa. Use **Tocar álbum** ou clique em uma faixa para montar a fila só com as músicas daquele álbum, respeitando **Aleatório** e **Repetição**.
5. No detalhe, o coração e o menu de contexto funcionam como na biblioteca (**Tocar agora**, **Favoritar**, **Adicionar à playlist**, letras `.lrc`, **Abrir local do arquivo** e **Copiar local do arquivo**). **Voltar aos álbuns** retorna à grade; trocar para **Faixas**, limpar a pasta ou clicar em **Biblioteca / Álbuns / Favoritas** volta à lista normal (ou à visão global de álbuns, no caso de **Álbuns**).
6. A visão de álbuns é só uma forma de organizar e tocar: nenhum arquivo, etiqueta ou `.lrc` é alterado, e o caminho de uma pasta ou álbum não fica salvo como preferência — ao abrir o app, as pastas continuam em **Faixas**.

### Álbuns da biblioteca

1. Clique em **Álbuns** na barra de navegação, ao lado de **Biblioteca**. A página mostra uma grade com os álbuns de **todas as pastas** adicionadas, com a contagem total de álbuns na barra lateral.
2. O agrupamento é o mesmo da pasta: etiqueta **álbum** quando existe e nome da subpasta quando os arquivos não têm essa etiqueta. Cada cartão exibe capa, título, artista, quantidade de faixas e duração; álbuns com artistas diferentes aparecem como **Vários artistas**.
3. A **busca** e os chips **Tudo / Favoritas / Com letra / Sem letra** continuam filtrando os álbuns e as faixas da grade. A seção **Álbuns** permanece selecionada mesmo ao trocar um filtro.
4. Clique em um álbum para abrir o detalhe, com as faixas ordenadas por número, e use **Tocar álbum** ou clique numa faixa para tocar só aquele álbum, respeitando **Aleatório** e **Repetição**. **Voltar aos álbuns** retorna à grade global.
5. A visão global não é uma preferência salva: clicar em **Biblioteca**, **Favoritas** ou em uma **pasta** da barra lateral volta para a lista de faixas normal. Nenhum arquivo, etiqueta ou `.lrc` é alterado.

### Abrir com (Explorer e linha de comando)

Depois de rodar o instalador (`instalar.bat`), o Love Your Song fica registrado para o seu usuário do Windows:

- **Arquivo de música:** clique com o botão direito em um `.mp3`, `.flac`, `.wav`, `.ogg`, `.opus`, `.m4a`, `.mp4`, `.alac`, `.aac` ou `.wma` e escolha **Abrir com → Love Your Song** (ou **Abrir com Love Your Song** no menu de contexto). O app abre já tocando a música na tela "Tocando agora". Se o arquivo aberto for uma cópia de uma música que já está na biblioteca (mesmo título, artista e duração, mesmo em outra pasta), o app reconhece como a mesma música: mantém favorita, letra e destaque, e não duplica a entrada na biblioteca.
- **Músicas da mesma pasta:** o app reconhece automaticamente todos os arquivos de áudio que estão **na mesma pasta** do arquivo aberto e monta a fila com eles, em ordem natural pelos nomes dos arquivos (ex.: `01`, `02`, ..., `10`). Use **anterior/próxima** (ou `Ctrl+←` / `Ctrl+→`) para passear pelas outras músicas da pasta. Letras `.lrc` ao lado de cada áudio e capas da pasta continuam funcionando, mesmo que a pasta não esteja na biblioteca. Subpastas não entram nessa fila, e músicas abertas de fora não são despejadas na lista da biblioteca — mas podem ser adicionadas a playlists pelo botão **Adicionar à playlist** na tela "Tocando agora".
- **Pasta:** clique com o botão direito em uma pasta e escolha **Abrir com Love Your Song**. Se ela ainda não estiver na biblioteca, é adicionada e passa a aparecer como entrada na barra lateral (**Pastas**), já selecionada; se já estiver, o app só seleciona o atalho existente, sem duplicar.
- **Aplicativo padrão (opcional):** o app também aparece em **Configurações → Aplicativos → Aplicativos padrão** do Windows e no **Abrir com → Escolher outro aplicativo**, onde é possível marcar **Sempre usar este aplicativo**. Se você registrou o app em uma versão anterior, rode `powershell -ExecutionPolicy Bypass -File scripts\register_associations.ps1` de novo para atualizar o registro (incluindo `.mp4`, `.alac` e o vínculo correto de "Sempre usar"). O instalador não força a troca das associações que você já usa.
- **Linha de comando:** funciona com o executável ou com o código-fonte, aceitando arquivos e pastas (inclusive vários caminhos):

  ```powershell
  & ".\dist\Love Your Song.exe" "C:\Musicas\Album\01 - Faixa.mp3"
  & ".\dist\Love Your Song.exe" "C:\Musicas\Album"
  .\.venv\Scripts\python.exe -m loveyoursong "C:\Musicas\Album\01 - Faixa.mp3"
  ```

- **Uma janela só:** se o Love Your Song já estiver aberto, abrir outra música ou pasta pelo Explorer/linha de comando reaproveita a janela existente (trazendo-a para a frente) em vez de abrir uma segunda instância.
- **Desfazer o registro** (sem apagar nada): `powershell -ExecutionPolicy Bypass -File scripts\register_associations.ps1 -Remove`. Para registrar de novo sem reinstalar: `powershell -ExecutionPolicy Bypass -File scripts\register_associations.ps1`.

### Tocando música

- A barra inferior concentra capa, título/artista, **play/pausa**, **anterior/próxima**, **aleatório**, **repetição**, barra de progresso (arraste para buscar qualquer instante), **favorito**, atalho **Letra LRC** e **volume/mudo**. Clique na **capa** ou no **título** da música para abrir a tela **Tocando agora**.
- **Onde está a música:** na tela **Tocando agora**, os botões **Abrir local do arquivo** e **Copiar local do arquivo** ficam logo abaixo de **Favoritar / Adicionar à playlist**. O primeiro abre o Explorador com o arquivo selecionado; o segundo copia o caminho completo para a área de transferência. As mesmas ações aparecem no botão direito sobre a capa/dados da música e nos menus de contexto da biblioteca, dos álbuns e das playlists. Passe o mouse sobre os botões para ver o caminho completo.
- A fila é montada com as músicas visíveis no momento em que você inicia a reprodução (por exemplo, só as favoritas ou só uma pasta). Se a música tocada não estiver entre as visíveis, a fila usa a biblioteca inteira.
- **Aleatório** mantém a música atual tocando e embaralha as demais; **Repetição** alterna entre *desligada*, *toda a fila* e *esta música*.
- **Anterior**: se a música já passou de 3 segundos, volta ao início da mesma faixa; caso contrário, vai para a faixa anterior.
- Ao tocar a última música da fila com a repetição desligada, o player para nela, no final.
- **Volume** e **mudo** funcionam também durante a pausa e ficam lembrados entre execuções; mexer no volume enquanto está mudo reativa o som.
- **Arrastar e soltar:** solte pastas (adicione à biblioteca), arquivos de áudio (tocam na hora, mesmo fora da biblioteca) ou um `.lrc` (associa à música atual).

### Aparência e acessibilidade

Clique em **Configurações** na parte de baixo da barra lateral (ou pressione `Ctrl+,`) para abrir a janela **Aparência e acessibilidade**, com três seções e pré-visualização ao vivo:

- **Interface:** escala geral da interface (Automático, 90%, 100%, 110%, 125%, 150%, 175% ou 200%) e cor de destaque (com atalhos em dourado, menta, azul, rosa, lilás, coral ou cor personalizada). No modo **Automático**, o app calcula na inicialização uma escala confortável pela largura útil da tela — por exemplo, 125% para 2560 px lógicos e 200% para 3840 px lógicos (um monitor 4K a 100% do Windows). A escala geral é aplicada ao reiniciar o app; ao aplicar uma escala diferente, o app oferece reiniciar na hora.
- **Leitor de letras:** fonte (padrão do app ou qualquer fonte instalada), tamanho da letra (70% a 180%), espaçamento entre linhas (70% a 170%), opacidade do fundo do painel e cores para o verso ativo, o destaque de karaokê, o próximo verso, os versos anteriores, os demais versos, a letra sem sincronia e o fundo do painel.
- **Menus:** tamanho da fonte dos menus (9 px a 22 px) e cores de fundo, texto, fundo em destaque, texto em destaque, borda e separador. O espaçamento dos itens acompanha o tamanho escolhido.
- **Ao vivo e reversível:** letras, menus e cor de destaque mudam assim que você clica em **Aplicar**, sem reiniciar. **Restaurar padrão** devolve todos os ajustes originais, **Cancelar** descarta as alterações e as cores hexadecimais são validadas no formato `#RRGGBB`.

### Letras `.lrc`

O Love Your Song aceita letras **sincronizadas** (`[mm:ss.xx]`), **aprimoradas** com tempos por palavra (`<mm:ss.xx>`, para o efeito karaokê) e **sem sincronia** (texto puro, exibido de forma estática e elegante).

- **Automático:** se existir um arquivo com o mesmo nome do áudio ao lado dele (ex.: `Minha Música.flac` + `Minha Música.lrc`), a letra é carregada sozinha. A correspondência ignora maiúsculas/minúsculas.
- **Manual:** na tela "Tocando agora", clique em **Associar arquivo .lrc** (ou **Associar .lrc** no topo, no botão **Letra LRC** da barra, na lista com o botão direito ou em `Ctrl+L`). O vínculo fica salvo e tem prioridade sobre o arquivo automático.
- **Desvincular:** no topo do painel de letras, o botão **×** remove o vínculo manual. Se houver um `.lrc` automático ao lado do áudio, ele volta a valer; o arquivo `.lrc` **nunca é apagado**.
- **Destaque e rolagem:** o verso atual fica em destaque com um foco de luz quente e um traço dourado de progresso; a letra rola suavemente e o próximo verso aparece em destaque parcial. Antes do primeiro verso, um pequeno pulso indica que a música está tocando. Fonte, tamanho, entrelinhas e cores podem ser personalizados em **Configurações → Leitor de letras**.
- **Clique para pular:** clique em qualquer verso para buscar o instante em que ele aparece (considerando o ajuste de tempo).
- **Ajuste de tempo:** use **−** e **+** no topo do painel de letras para adiantar ou atrasar a letra em passos de 100 ms (até 30 s para cada lado). O valor aparece em segundos (ex.: `+0,1 s`) e é salvo por música. O `[offset:N]` do próprio arquivo `.lrc` também é respeitado.
- **Sem letra:** quando não há `.lrc`, o painel mostra um estado vazio ilustrado com atalhos para associar um arquivo.

### Favoritas

Toque no coração na lista, na barra do player ou na tela "Tocando agora" (ou pressione `F`). O contador aparece na barra lateral, e o chip **Favoritas** na biblioteca mostra só as músicas marcadas. Se não houver nenhuma ainda, a lista explica como favoritar.

### Playlists

- **Criar:** clique no **+** ao lado de **PLAYLISTS** na barra lateral, ou use **Adicionar à playlist → Nova playlist…** no menu de contexto de uma música. O nome é validado (não pode ficar vazio nem repetir outro nome, ignorando maiúsculas e acentos).
- **Abrir e organizar:** as playlists ficam na barra lateral com a contagem de músicas. Na página da playlist, use **Adicionar músicas** para escolher faixas da biblioteca numa lista pesquisável, a busca para filtrar e **Tocar tudo** para começar do início.
- **Adicionar rápido:** no menu de contexto da biblioteca ou da playlist, escolha **Adicionar à playlist** e selecione a playlist (ou crie uma nova). Na tela **Tocando agora**, o botão **Adicionar à playlist** faz o mesmo com a música atual — inclusive uma faixa aberta com "Abrir com" que não está na biblioteca.
- **Reordenar e remover:** clique com o botão direito em uma música da playlist para **Tocar agora**, **Favoritar**, **Mover para cima / Mover para baixo**, **Remover da playlist**, **Associar letra .lrc…**, **Desvincular letra**, **Abrir local do arquivo** e **Copiar local do arquivo**. A ordem é salva automaticamente.
- **Reprodução:** tocar uma faixa ou **Tocar tudo** monta a fila na ordem da playlist, respeitando **Aleatório** e **Repetição**. Músicas adicionadas da biblioteca ou abertas de fora continuam sem entrar na biblioteca; se um arquivo sumir ou for movido, o caminho fica guardado e a faixa é ignorada até o arquivo voltar.
- **Renomear e excluir:** use os ícones de lápis/lixeira no topo da playlist ou clique com o botão direito no nome na barra lateral. **Excluir uma playlist nunca apaga músicas nem arquivos do computador**; a lista apenas deixa de existir.

## Atalhos de teclado

Os atalhos valem quando o foco não está no campo de busca:

| Tecla | Ação |
| --- | --- |
| `Espaço` | Tocar / pausar |
| `←` / `→` | Voltar / avançar 5 segundos |
| `Ctrl+←` / `Ctrl+→` | Faixa anterior / próxima |
| `↑` / `↓` | Aumentar / diminuir o volume em 5 |
| `M` | Silenciar / reativar |
| `F` | Favoritar / desfavoritar a música atual |
| `R` | Alternar a repetição (desligada → fila → uma) |
| `S` | Ligar / desligar o modo aleatório |
| `Ctrl+O` | Adicionar pasta de músicas |
| `Ctrl+L` | Associar um arquivo `.lrc` à música atual |
| `Ctrl+F` | Abrir a biblioteca e focar a busca |
| `Ctrl+,` | Abrir Aparência e acessibilidade |
| `Esc` | Sair da busca |

## Formatos, capas e etiquetas

- **Áudio:** `MP3`, `FLAC`, `WAV`, `ALAC`, `OGG`, `OPUS`, `M4A`, `MP4`, `AAC` e `WMA` (incluindo músicas em `.mp4` com áudio AAC, como vídeos musicais baixados, e ALAC em contêiner MP4/M4A com extensão `.alac`). O ALAC é reconhecido pelo códec do contêiner (e não só pela extensão), com etiquetas, capa, taxa de amostragem e bits lidos como nos demais formatos. A reprodução usa o QtMultimedia (backend FFmpeg incluído no PySide6); a reprodução real foi verificada com arquivos MP3, FLAC, M4A e ALAC (o tempo avança e a duração é lida corretamente). Arquivos corrompidos ou incompletos não derrubam o app: um aviso amigável aparece e a biblioteca segue funcionando.
- **Etiquetas:** título, artista, álbum, número da faixa, duração, taxa de amostragem, bits e taxa de bits são lidos com `mutagen`. Sem etiquetas, o nome do arquivo é aproveitado (`Artista - Título.mp3`).
- **Capas:** nesta ordem — arte embutida no arquivo, arquivos `cover`, `folder`, `front`, `album` ou `capa` (`.jpg`, `.jpeg`, `.png` ou `.webp`) na pasta do álbum, ou uma arte gerada em degradê com as iniciais da música. As capas ficam em cache durante a sessão.
- **Desempenho:** a varredura roda em segundo plano com progresso visível e guarda em cache os dados de cada arquivo (caminho, tamanho e data de modificação); arquivos inalterados não são relidos nas próximas aberturas. O que já está no cache aparece na biblioteca assim que o app abre, enquanto a conferência termina em seguida. A leitura de MP3 ignora quadros ID3 gigantes que não são necessários (como capas em base64), a busca de `.lrc` lista cada pasta uma única vez e arquivos novos têm as etiquetas lidas em paralelo.

## Onde ficam os seus dados

- Tudo fica num único JSON local: `%APPDATA%\LoveYourSong\store.json` no Windows (`~/.config/love-your-song/store.json` no Linux).
- Ele guarda: pastas da biblioteca, playlists e sua ordem de músicas, favoritas, vínculos manuais de letras `.lrc`, ajustes de tempo, volume, repetição/aleatório, última música ouvida, preferências de aparência (escala, acento, letras e menus) e o cache da varredura.
- A gravação é atômica (arquivo temporário + substituição), evitando um `store.json` pela metade em caso de erro.
- Para testes ou para levar seus dados em outra pasta, defina a variável de ambiente `LOVE_YOUR_SONG_DATA` apontando para uma pasta; o arquivo será gravado lá dentro.
- **Privacidade:** o app não acessa a rede, não envia telemetria e não modifica nem move seus arquivos de música ou letras.

## Testes

O projeto tem **96 testes automatizados** (núcleo, biblioteca incluindo ALAC, agrupamento por álbum, armazenamento, aparência, fila, letras `.lrc`, playlists e interface com player simulado):

```powershell
cd love-your-song
.\.venv\Scripts\python.exe -m pip install -r requirements-dev.txt
.\.venv\Scripts\python.exe -m pytest
```

Os testes de interface usam a plataforma `offscreen` do Qt (configurada em `tests/conftest.py`), então não abrem janelas.

## Como gerar o executável

O instalador (`instalar.bat`) já faz tudo automaticamente. Para gerar o executável manualmente depois de preparar o ambiente de desenvolvimento (`requirements-dev.txt` ou `requirements-build.txt`):

```powershell
cd love-your-song
powershell -ExecutionPolicy Bypass -File scripts\build.ps1
```

O script gera `assets/icon.png` e `assets/icon.ico` a partir do logotipo desenhado no app (via `scripts/make_icon.py`) e empacota tudo com PyInstaller num único arquivo `dist\Love Your Song.exe` (aproximadamente 57 MB), já com Python, PySide6, plugins multimídia/FFmpeg e mutagen. No Windows ele é `--windowed` (sem janela de console).

## Estrutura do projeto

```
love-your-song/
├─ love_your_song.py        # atalho na raiz: python love_your_song.py
├─ loveyoursong/
│  ├─ app.py                # criação do QApplication e entrada principal
│  ├─ __main__.py           # permite "python -m loveyoursong"
│  ├─ core/                 # lógica pura, sem Qt (fácil de testar)
│  │  ├─ util.py            # texto, tempos, normalização de caminhos
│  │  ├─ lrc.py             # leitura de .lrc (simples, sincronizado e aprimorado)
│  │  ├─ library.py         # etiquetas, capas embutidas/da pasta e varredura
│  │  ├─ albums.py          # agrupamento das faixas por álbum (pasta ou biblioteca)
│  │  ├─ appearance.py      # validação da escala, cores e fontes configuráveis
│  │  ├─ store.py           # preferências, playlists e dados em JSON com gravação atômica
│  │  └─ queue.py           # fila de reprodução (aleatório e repetição)
│  └─ ui/                   # interface PySide6
│     ├─ main_window.py     # orquestração, atalhos, arrastar/soltar, persistência
│     ├─ appearance_dialog.py # Configurações de aparência com prévia ao vivo
│     ├─ now_playing.py     # tela "Tocando agora" com capa e letras
│     ├─ lyrics_view.py     # painel de letras pintado (destaque, rolagem, karaokê)
│     ├─ library_page.py    # biblioteca (busca, filtros, lista, álbuns da pasta/globais e estados vazios)
│     ├─ albums_view.py     # grade de capas dos álbuns e página de detalhe do álbum
│     ├─ playlist_page.py   # página da playlist, diálogo de nome e seletor de músicas
│     ├─ sidebar.py         # navegação lateral (com Álbuns), pastas e playlists
│     ├─ player_bar.py      # barra inferior do player
│     ├─ audio.py           # AudioPlayer sobre QMediaPlayer
│     ├─ scanner.py         # varredura da biblioteca em segundo plano
│     ├─ cover.py           # provedor de capas, arte gerada e fundo desfocado
│     ├─ widgets.py         # botões, sliders e avisos flutuantes próprios
│     ├─ icons.py           # ícones SVG desenhados em tempo de execução
│     ├─ logo.py            # logotipo pintado com QPainter
│     └─ theme.py           # paleta, escala e folha de estilo configuráveis
├─ tests/                   # testes com pytest (núcleo + interface)
├─ scripts/
│  ├─ make_icon.py          # gera assets/icon.ico e assets/icon.png
│  ├─ build.ps1             # empacota com PyInstaller no Windows
│  ├─ install_windows.ps1   # instalador do Windows (usado por instalar.bat)
│  └─ register_associations.ps1  # registra "Abrir com" / atalhos de pasta no Windows
├─ docs/screenshots/        # capturas de tela usadas neste README
├─ assets/                  # ícones do app
├─ instalar.bat             # instalador de um clique (Windows 10/11)
├─ iniciar.bat / run.ps1    # atalhos para abrir o app
├─ pyproject.toml
├─ requirements.txt         # PySide6 + mutagen
├─ requirements-build.txt   # + PyInstaller (usado pelo instalador)
└─ requirements-dev.txt     # + pytest
```

## Observações

- Interface e mensagens em português do Brasil.
- Projeto independente, criado ao lado do LRC Studio; não altera nem interfere no LRC Studio, no ImageBox ou em outros projetos do computador.
- Seus arquivos de música e letras nunca são modificados pelo Love Your Song.
