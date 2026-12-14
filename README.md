# Painel dos açudes com alocação de água e marco regulatório

Situação atual dos açudes do SAR (Sistema de Acompanhamento de Reservatórios, ANA) que têm boletim de acompanhamento
da alocação de água publicado pela COMAR/ANA: a última medição de cada açude e o link para o boletim e para a página da
alocação da UF (termos, apresentações e boletins anteriores). Identidade visual do protótipo do novo SAR
([dlpena/prototipo-sar-design](https://github.com/dlpena/prototipo-sar-design), tema B2).

Painel publicado em <https://anagovbr.github.io/painel-marcos-regulatorios/>. Versão enxuta, para quase não precisar
de manutenção; o modelo com estado hidrológico, termo de alocação e
resolução do marco está no branch `modelo-completo`, para quando a COMAR pedir.

## Como funciona

```
cadastro/*.csv ─────────────┐
dados/boletins.json ────────┼─> coletor/atualiza.py ─> docs/dados/painel.json ─> docs/index.html (GitHub Pages)
coletor/fontes/sar_portal.py┘
coletor/vigia_boletins.py ─> dados/boletins.json + issue com os avisos
coletor/termos.py ──────────┘ (termos da campanha atual na página da COMAR)
```

- **Página** (`docs/`): HTML, CSS e JavaScript estáticos que leem só `docs/dados/painel.json`.
- **Contrato** (`docs/dados/painel.json`): sistemas no painel, açudes com a última medição, alertas e fontes com a hora
  da leitura. O histórico do Git guarda cada versão publicada.
- **Coletor** (`coletor/`): o único lugar que conhece as fontes.
  - `fontes/sar_portal.py`: API do portal do SAR. Quando sair a API do novo SAR (ou a leitura pelo Databricks),
    escreve-se outro módulo com a mesma função `ultimas_medicoes`, confere-se com
    `py -m coletor.atualiza --comparar sar_portal <novo>` e troca-se `FONTE` em `coletor/config.py`.
  - `vigia_boletins.py` e `boletins.py`: leem todo PDF novo da pasta da COMAR e reconhecem o boletim pelo conteúdo
    (açudes com página no boletim, nome do sistema e UF do cabeçalho), qualquer que seja o nome do arquivo. Na dúvida
    não ligam: o sistema fica com o boletim anterior e sai um aviso. Testes com 242 boletins reais de 10/2025 a 08/2026
    (`coletor/testes/test_boletins.py` cobre os casos sintéticos, inclusive os falsos positivos a evitar).
  - `termos.py`: quais sistemas têm o termo de alocação da campanha atual publicado (PDF linkado na aba da campanha da
    página de cada UF; o item sem link é só o modelo da página e não conta). O nome do sistema na página liga-se ao
    cadastro só por igualdade, depois de normalizado; o que não bate vira aviso.
- **Quem aparece no painel:** o sistema do cadastro com boletim recente (até `JANELA_BOLETIM_MESES` atrás do mais
  recente da pasta) **ou** com termo da campanha atual publicado, sempre com o último boletim que houver (COMAR,
  08/10/2026: todos os termos atuais, mesmo com o boletim atrasado). A campanha atual é a que começa no ano corrente ou,
  antes de julho (`VIRADA_CAMPANHA_MES`), também a do ano anterior. Sistema sem açude no SAR fica fora
  (`cadastro/sistemas_ignorados.csv`).
- **Robôs** (`.github/workflows/`): `atualiza.yml` (medições) e `vigia.yml` (boletins), de hora em hora, disparados
  pelo cron-job.org (o `schedule` do Actions fica de reserva). Falha ou aviso vira issue.
  Cada rodada publica a página; commit só quando o dado muda.

## Disparo

O disparo principal é o **cron-job.org** (desde 09/10/2026), com um job por workflow:

| Job | Arquivo | Quando (America/Sao_Paulo) |
|---|---|---|
| Medições | `atualiza.yml` | de hora em hora, no minuto 20 |
| Boletins | `vigia.yml` | de hora em hora, no minuto 40 (também roda as medições; os links do cadastro são conferidos uma vez por dia) |

Cada job faz POST em
`https://api.github.com/repos/anagovbr/painel-marcos-regulatorios/actions/workflows/<arquivo>/dispatches`, com o corpo
`{"ref":"main"}` e os cabeçalhos `Accept: application/vnd.github+json`, `X-GitHub-Api-Version: 2022-11-28`,
`Content-Type: application/json` e `Authorization: Bearer <token>`. Resposta esperada: 204 (401: token errado; 403:
sem permissão ou token não aprovado; 404: sem acesso ao repositório; 422: corpo errado). O cron-job.org avisa por
e-mail quando um job falha.

**Token:** fine-grained, criado por um administrador da organização (as rodadas aparecem em nome dele na aba Actions),
com a organização como dona, acesso só a este repositório e só "Actions: Read and write". Ele só dispara os workflows:
não lê nem altera código. Tem validade: antes de vencer, cria-se outro com as mesmas características e troca-se no
cabeçalho dos dois jobs. Se o token vencer ou o dono perder o acesso, o disparo para e os robôs ficam só com a reserva
abaixo; nada quebra, o painel só atualiza mais devagar.

**Reserva:** o `schedule` do próprio Actions (`atualiza.yml` no minuto 50, `vigia.yml` no minuto 10, em UTC), em
minutos diferentes dos do cron-job.org. Sozinho ele não serve: o GitHub atrasa e descarta rodadas agendadas, e no
repositório da ANA rodou 3 de 94 horários em 08-09/10/2026, a cada 4 a 7 horas, mesmo com quatro horários por hora.

As rodadas usam a mesma fila (`concurrency: dados`): disparo que chega com outro rodando espera a vez. Só fazem commit
quando o dado muda; cada valor aparece com a data da medição.

## Última medição disponível

No SAR, o açude sem medição nos últimos 30 dias aparece como "sem informação". A API atual aplica essa regra: pedindo
uma data, devolve a medição mais próxima dentro de 30 dias. O painel mostra a última medição disponível (Diego,
07/10/2026): para o açude sem medição na janela, o coletor pergunta de novo recuando 30 dias por vez, até 2 anos
(`BUSCA_MEDICAO_ANTERIOR_DIAS = 730` em `coletor/config.py`), e a página mostra o valor com o aviso "Sem medição nos
últimos 30 dias". Sem nada em 2 anos, o açude fica "sem informação". Para voltar à regra do SAR, `0`.

## Avisos

Quando algo pede atenção (boletim que não bate com o cadastro, sistema que entra ou sai, link fora do ar) ou um robô
falha, abre-se uma issue neste repositório. Em falha que se repete, só a primeira gera issue. A rodada que volta a
funcionar fecha a issue de falha. Quedas passageiras não viram falha: as consultas ao gov.br e à API do SAR tentam de
novo, a UF que a API não responde fica com a medição anterior e a publicação do Pages tenta duas vezes e, se falhar,
fica para a rodada seguinte. Em compensação, toda rodada do vigia confere a página no ar e falha se a última leitura
publicada tiver mais de 3 horas (`coletor/confere_pagina.py`): isso pega Pages fora do ar, cron-job.org parado, token
vencido e SAR fora do ar. Se a API do SAR não responder para nenhuma UF (13 e 14/12/2026: 3 rodadas), a rodada não falha
nem publica: a página fica com a última leitura e a hora dela, e o log traz o resultado da conexão por IPv4 e por IPv6. A página da COMAR no gov.br recusa os robôs com frequência (20 a 27/11/2026: 24 issues seguidas, todas na
leitura da pasta da COMAR): sem resposta, o vigia pula a COMAR, fica com os boletins que já tem e segue com as medições.
A hora da última leitura boa vai em `docs/dados/estado.json`, que só existe na página publicada (fora do Git), e o
aviso sai se ela passar de 48 horas.

**Para receber por e-mail, sem permissão nenhuma no repositório:** como ele é público, qualquer conta do GitHub pode
acompanhá-lo. Na página do repositório, **Watch > Custom > Issues** (ou **All Activity**): cada issue nova chega no
e-mail da conta. As issues também citam os usuários de `AVISAR` em `coletor/config.py`, o que notifica essas contas.

**Opcional, e-mail direto do robô** (`coletor/email_aviso.py`), para mandar os avisos de uma caixa institucional sem
depender do GitHub: quem tem acesso Admin ao repositório cadastra estes secrets em Settings > Secrets and variables >
Actions > New repository secret:

| Secret | Valor |
|---|---|
| `AVISO_SMTP_HOST` | servidor SMTP da conta remetente (Gmail: `smtp.gmail.com`) |
| `AVISO_SMTP_PORTA` | `465` (SSL) ou `587` (STARTTLS); se não cadastrar, usa 465 |
| `AVISO_SMTP_USUARIO` | endereço da conta remetente |
| `AVISO_SMTP_SENHA` | senha da conta; no Gmail, uma "senha de app" (exige verificação em duas etapas) |
| `AVISO_PARA` | quem recebe, separado por vírgula |

Depois, rode à mão **Actions > Teste do aviso por e-mail > Run workflow**: o e-mail de teste tem de chegar. Sem os
secrets, os robôs funcionam normalmente e o log diz que o e-mail não foi enviado.

## Repositório na organização da ANA

O painel começou em `dlpena/painel-marcos-regulatorios` e passou para `anagovbr/painel-marcos-regulatorios` em
08/10/2026; o endereço antigo do GitHub Pages ficou só com um aviso apontando para o novo. O que este repositório
precisa para funcionar:

- **Público.** No plano da organização, o GitHub Pages só publica a partir de repositório público, e em repositório
  público os minutos do Actions não contam na cota da organização.
- **GitHub Pages:** origem "GitHub Actions" (Settings > Pages > Source). Cada rodada dos dois robôs publica a pasta
  `docs/` com o `painel.json` da hora (o "Atualizado em" da página é a hora da última conferência), e o commit no `main`,
  que guarda o histórico, só acontece quando o conteúdo muda (cada versão fica no Git; desde 10/10/2026). Push de
  código em `docs/`, `coletor/` ou `cadastro/` roda o `atualiza.yml` e publica na hora. O ambiente `github-pages` tem de
  aceitar o branch `main`.
- **Permissão dos workflows:** Settings > Actions > General > Workflow permissions = "Read and write permissions" (os
  workflows também declaram `contents: write` e `issues: write`); os robôs gravam `dados/` e `docs/dados/` com o
  token do próprio Actions.
- **Branch `main`:** sem regra que exija pull request para o robô (ou com o `github-actions` como exceção); senão os
  commits automáticos de dados param.
- **Ações usadas:** só as do GitHub (`actions/checkout`, `actions/setup-python`).
- **Acesso de quem mantém:** Write para o dia a dia (cadastro, código, rodar os robôs à mão, responder às issues);
  Admin para configurações (Pages, secrets, permissões).
- **Token do cron-job.org:** fine-grained, com a organização como dona, acesso só a este repositório e "Actions: Read
  and write". O GitHub só deixa criar token fine-grained da organização para quem é **membro** dela (colaborador
  externo não consegue); se a organização exigir aprovação, um administrador aprova o pedido.

## Rodar localmente

```
py -m venv .venv
.venv\Scripts\pip install -r requirements.txt -r requirements-dev.txt
.venv\Scripts\python -m pytest coletor/testes
.venv\Scripts\python -m coletor.vigia_boletins          # boletins da COMAR
.venv\Scripts\python -m coletor.atualiza --seco         # medições, sem gravar
.venv\Scripts\python -m coletor.atualiza                # grava docs/dados/painel.json
py -m http.server 8766 --directory docs                 # e abrir http://localhost:8766
```

O cadastro está descrito em [cadastro/LEIA-ME.md](cadastro/LEIA-ME.md).
