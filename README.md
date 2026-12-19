# gtreemap

Descubra o que ocupa espaço no seu **Google Drive**, num treemap no estilo do WinDirStat, e libere espaço limpando o que é grande e desnecessário: arquivos pesados esquecidos, diretórios de cache e bibliotecas de projetos, como `node_modules` do npm e pacotes Python (`venv`, `site-packages`, `.python_packages`, `__pycache__`). Tudo vai para a lixeira do Drive, de onde dá para restaurar.

Você conecta a conta pelo navegador e clica em escanear. O gtreemap lê **apenas os metadados** (nome, pasta, tamanho e data); nenhum arquivo é baixado. No fim, ele gera um **relatório HTML autocontido**, que abre em qualquer navegador, inclusive sem internet.

- O acesso pedido ao Google é **somente leitura** (`drive.readonly`). A permissão de escrita só é pedida se você ativar a [limpeza](#limpeza).
- O login fica salvo só no seu computador, em `config/rclone.conf`.
- A listagem usa o [rclone](https://rclone.org), que cuida da paginação, dos limites de requisição, das novas tentativas e da renovação do token.

![Exemplo de relatório do gtreemap com um Drive fictício](docs/treemap-exemplo.png)

*Exemplo com dados fictícios. Passe o mouse para ver o arquivo; dois cliques entram na pasta.*

## Início rápido (Docker)

Pré-requisito: [Docker](https://docs.docker.com/get-docker/) (no Windows e no Mac, o Docker Desktop).

```bash
git clone https://github.com/ugleiton/gtreemap.git
cd gtreemap
docker compose up -d --build
```

Abra **http://localhost:8080** e siga os passos da página:

1. **Conectar conta Google:** cole o seu Client ID e o client secret (veja abaixo como criar) e clique em conectar. Uma aba do Google abre. Escolha a conta e autorize o acesso. A página do gtreemap atualiza sozinha.
2. **Escanear:** acompanhe o progresso na página. O escaneamento roda no contêiner, então você pode fechar o navegador.
3. **Abrir o relatório:** o treemap também fica salvo em `saida/treemap-gdrive.html`.

| Conta conectada | Escaneando |
|---|---|
| ![Interface com a conta conectada](docs/interface.png) | ![Interface durante o escaneamento](docs/escaneamento.png) |

Para parar: `docker compose down`. O login e os relatórios continuam nas pastas `config/` e `saida/`.

> O Docker publica as portas só em `127.0.0.1`, ou seja, só o seu computador acessa a interface.

## Client ID do Google (obrigatório)

Para conectar, o gtreemap precisa de um client OAuth seu (o client compartilhado do rclone é limitado pelo Google e não funciona). É grátis e leva uns 5 minutos:

1. No [Google Cloud Console](https://console.cloud.google.com/projectcreate), crie um projeto.
2. Ative a [Google Drive API](https://console.cloud.google.com/apis/library/drive.googleapis.com).
3. Em [Google Auth Platform](https://console.cloud.google.com/auth/branding), configure a tela de consentimento com o tipo **Externo**. Em **Público-alvo**, adicione o seu e-mail como usuário de teste.
4. Em [Clientes](https://console.cloud.google.com/auth/clients), crie um cliente do tipo **App para computador** (Desktop app) e copie o ID e a chave secreta.
5. Cole os dois na interface, na tela de conexão, ou coloque-os no arquivo `.env` (copie de `.env.example`) e reinicie com `docker compose up -d`.

Observações:

- No modo **Teste**, o Google faz o login expirar em 7 dias. Para não precisar reconectar toda semana, em **Público-alvo** clique em **Publicar app**. Como o app é só seu, não é preciso enviar para verificação. O Google vai mostrar o aviso "app não verificado": clique em **Avançado** e continue.
- O client e o token ficam no `config/rclone.conf`. Guarde esse arquivo como uma senha.

## Sem Docker

Pré-requisitos: Python 3.9+ e o [rclone](https://rclone.org/install/) no `PATH`.

```bash
python3 -m gtreemap            # abre a interface em http://localhost:8080
python3 -m gtreemap scan       # escaneia sem interface, usando o login já salvo
```

As pastas `config/` e `saida/` são as mesmas do Docker.

## Rodar num servidor

O Google devolve o login para `http://127.0.0.1:53682`, ou seja, para o computador onde está o navegador. Para usar um servidor remoto, abra um túnel SSH com as duas portas e use o navegador da sua máquina normalmente:

```bash
ssh -L 8080:127.0.0.1:8080 -L 53682:127.0.0.1:53682 usuario@servidor
# no servidor: cd gtreemap && docker compose up -d --build
```

Depois de conectar a conta, o escaneamento continua no servidor mesmo que você feche o túnel.

## Rodar sem interface (agendado ou na nuvem)

Com o login já feito, o modo `scan` lista os remotos e grava os relatórios, sem servidor web:

```bash
docker compose run --rm gtreemap scan            # escaneia gdrive:
docker compose run --rm gtreemap scan gdrive: outro:
```

### Google Cloud Run Jobs

Faça o login localmente antes, para gerar o `config/rclone.conf`.

```bash
PROJETO=meu-projeto
REGIAO=southamerica-east1
BUCKET=$PROJETO-gtreemap

gcloud config set project $PROJETO
gcloud services enable run.googleapis.com cloudbuild.googleapis.com secretmanager.googleapis.com artifactregistry.googleapis.com

gcloud secrets create rclone-conf --data-file=config/rclone.conf
gcloud storage buckets create gs://$BUCKET --location=$REGIAO

NUM=$(gcloud projects describe $PROJETO --format='value(projectNumber)')
SA=$NUM-compute@developer.gserviceaccount.com
gcloud secrets add-iam-policy-binding rclone-conf --member=serviceAccount:$SA --role=roles/secretmanager.secretAccessor
gcloud storage buckets add-iam-policy-binding gs://$BUCKET --member=serviceAccount:$SA --role=roles/storage.objectAdmin

gcloud run jobs deploy gtreemap \
  --source . --region $REGIAO --args scan \
  --task-timeout 6h --max-retries 1 --memory 2Gi --cpu 1 \
  --set-env-vars RCLONE_CONFIG_SRC=/secrets/rclone.conf,OUT_DIR=/data \
  --set-secrets /secrets/rclone.conf=rclone-conf:latest \
  --add-volume name=saida,type=cloud-storage,bucket=$BUCKET \
  --add-volume-mount volume=saida,mount-path=/data

gcloud run jobs execute gtreemap --region $REGIAO --wait
gcloud storage cp gs://$BUCKET/treemap-gdrive.html .
```

O `--memory 2Gi` dá folga para drives com centenas de milhares de arquivos, porque a listagem rápida (`--fast-list`) fica inteira na memória.

## Limpeza

O gtreemap também ajuda a liberar espaço. Tudo vai para a **lixeira do Google Drive**, de onde dá para restaurar por 30 dias; nada é apagado de vez.

- **Pastas de desenvolvimento:** na seção *4. Limpeza* da interface aparecem as pastas que podem ser recriadas, achadas no último escaneamento: `node_modules` (npm, yarn, pnpm), ambientes Python (`venv`, `.venv`, qualquer pasta com `pyvenv.cfg`, `site-packages`, `.python_packages`), caches Python (`__pycache__`, `.pytest_cache`, `.mypy_cache`, `.ruff_cache`, `.tox`) e repositórios `.git`. Marque tudo, um tipo inteiro ou só algumas pastas e clique em **Mover para a lixeira**.
- **Pelo mapa:** abra o relatório pela interface (em *3. Relatórios*), clique num arquivo ou pasta e use **Mover para a lixeira**. O botão só aparece com o relatório aberto pelo gtreemap, não no arquivo HTML solto.

Para isso, o gtreemap precisa de permissão de escrita no Drive. Clique em **Permitir limpeza**: o login é refeito com o mesmo Client ID, agora pedindo escrita. Antes de mover cada item, o gtreemap confere no Drive se ele ainda é o mesmo do escaneamento (pelo ID); se algo mudou de lugar, ele não mexe e pede um novo escaneamento.

> O espaço só volta para a sua cota quando a lixeira do Drive é esvaziada (ou depois de 30 dias).

## Dicas

- **Rate limit:** ajuste `TPS` no `.env` (padrão 8). Se aparecerem muitos erros 403 nos logs, diminua.
- **O que entra no relatório:** os arquivos do "Meu Drive", sem a lixeira. Documentos, Planilhas e Apresentações do Google aparecem com tamanho 0, porque a API não informa o tamanho deles.
- **Outros serviços (OneDrive, Dropbox…):** qualquer remoto que você criar no `config/rclone.conf` com `rclone config` aparece na interface com um botão de escanear.
- **Gerar o HTML de novo** a partir de uma listagem já feita:
  `python3 -m gtreemap report saida/lista-gdrive.json saida/treemap-gdrive.html --title gdrive: --kind drive`

## Estrutura

O código segue a clean architecture: as regras não dependem do rclone, de arquivos nem do HTTP, e as dependências apontam sempre para dentro (`interfaces` → `application` → `domain`).

```
.
├── gtreemap/
│   ├── domain/            # regras puras: árvore do treemap, pastas de desenvolvimento, nomes, modelos
│   ├── application/       # casos de uso (conectar, escanear, gerar relatório, limpeza, lixeira, status)
│   │   └── ports.py       # interfaces que a infraestrutura implementa
│   ├── infrastructure/    # rclone, pasta de saída, HTML do relatório, proxy do login
│   ├── interfaces/        # entradas: servidor web (http.py) e linha de comando (cli.py)
│   ├── web/               # páginas: interface, retorno do login e visualizador do treemap
│   ├── config.py          # configurações lidas das variáveis de ambiente
│   ├── container.py       # monta as dependências
│   └── __main__.py        # python3 -m gtreemap
├── tests/                 # testes unitários
├── docs/                  # imagens do README
├── Dockerfile
├── docker-compose.yml
├── .env.example           # configurações
├── config/                # rclone.conf com o login (fora do Git)
└── saida/                 # relatórios treemap-*.html e listagens lista-*.json (fora do Git)
```

Testes: `python3 -m unittest discover -s tests -t .`

## Privacidade

O gtreemap não envia nada para terceiros. Ele conversa só com a API do Google Drive, a partir do seu computador ou servidor. O relatório contém os nomes e o tamanho dos seus arquivos: compartilhe-o com cuidado.

## Licença

[MIT](LICENSE).
