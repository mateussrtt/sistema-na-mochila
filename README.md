# Na Mochila — Sistema de Gestão

Aplicação web para a gestão administrativa do **Na Mochila**, associação de robótica educacional do Médio Piracicaba (MG).

O primeiro módulo é o **controle financeiro**: cadastro de alunos, responsáveis e matrículas, controle de mensalidades e pendências, apadrinhamento de alunos por empresas, despesas, receitas, saldo, fluxo de caixa e previsão de receita.

Projeto acadêmico da UFOP em parceria com a própria associação.

## Endereços

| O quê | Endereço |
|---|---|
| Sistema (frontend) | https://na-mochila.vercel.app |
| API (backend) | https://na-mochila-api.onrender.com |
| Documentação da API (Swagger) | https://na-mochila-api.onrender.com/docs |

O backend roda no plano gratuito do Render, que "dorme" quando fica parado: o primeiro acesso depois de um tempo pode demorar até um minuto.

## O que o sistema faz

| Área | Funcionalidades |
|---|---|
| **Acesso** | Login com e-mail e senha, quatro perfis de usuário, cadastro e desativação de usuários, troca de senha |
| **Alunos** | Cadastro, edição, busca e inativação (nenhum aluno é apagado); responsáveis com telefone ou e-mail; matrículas com valor da mensalidade e bolsa (parcial, integral ou apadrinhada) |
| **Mensalidades** | Geração mensal sem duplicar, registro de pagamento, situação (a vencer, atrasada, paga, isenta, cancelada), isenção e cancelamento com motivo |
| **Pendências** | Painel de mensalidades em atraso, agrupado por responsável, com os contatos para a cobrança |
| **Padrinhos** | Cadastro de empresas que pagam a mensalidade de alunos, cobrança mensal por empresa com nota fiscal e pagamento, e relatório por empresa |
| **Despesas e receitas** | Lançamentos por categoria (cadastráveis), cancelamento e correção com motivo |
| **Caixa** | Saldo do mês, fluxo de caixa por categoria e filtro por período |
| **Previsão** | Receita prevista do mês atual e dos 11 seguintes, com o que já entrou e o que falta |
| **Início** | Resumo do mês: recebido, em atraso, despesas, saldo e a situação das empresas padrinhas |
| **Fechamento de contas** | Saldo de cada conta do banco informado por quem a acompanha; o sistema soma as contas e compara com as entradas e saídas do caixa, mostrando se confere ou qual é a diferença |

### Perfis de usuário

| Perfil | Pode |
|---|---|
| **Administrador** | Tudo, incluindo gerenciar usuários, isentar mensalidades e cancelar lançamentos |
| **Operador** | Cadastrar alunos, responsáveis e matrículas; registrar pagamentos, despesas e receitas; consultar os painéis |
| **Consulta** | Somente ver os painéis e relatórios |
| **Secretaria** | Cadastrar e editar alunos, responsáveis e matrículas; não vê nada da parte financeira |

### Regras principais

- A mensalidade vence no **dia 15** de cada mês. Até o dia 15 está "a vencer"; a partir do dia 16, se não foi paga, está "atrasada". Não há multa nem juros.
- Cada matrícula ativa gera uma mensalidade por mês, nunca repetida.
- O saldo do mês é o que entrou menos o que saiu, pela **data em que o dinheiro realmente entrou ou saiu** (regime de caixa).
- Nenhum lançamento é apagado: um erro vira cancelamento com motivo, deixa de contar no saldo e continua no histórico.
- Todo lançamento guarda quem o registrou e quando.
- Só são pedidos os dados pessoais necessários, e tudo exige login, porque a maioria dos alunos é menor de idade (LGPD).

### Ainda não implementado

- Mudar o dia de vencimento das mensalidades (#43)
- Exportar relatórios em CSV ou PDF (#41)
- Lembrete pelo WhatsApp no dia do vencimento (#42)
- Importar alunos e responsáveis de planilha (#44)

Ficam fora do protótipo: pagamento online, integração bancária, emissão de nota fiscal e envio automático de mensagens.

## Tecnologias

| Parte | Tecnologia | Hospedagem |
|---|---|---|
| Frontend | React 19 + TypeScript + Vite | Vercel |
| Backend | Python 3.12 + FastAPI (API REST) | Render |
| Banco de dados | PostgreSQL 16 (SQLAlchemy e Alembic) | Neon |
| Integração contínua | GitHub Actions | — |

Só ferramentas gratuitas ou de código aberto. Senhas são guardadas com Argon2 e o login usa token JWT.

## Estrutura do repositório

```
backend/     API em FastAPI
  app/         código (models, schemas, routers, core)
  alembic/     migrações do banco
  tests/       testes automatizados
frontend/    interface em React
.github/     CI e modelos de issue e de pull request
render.yaml  configuração do backend no Render
```

## Como rodar no seu computador

Precisa de **Python 3.12**, **Node 24** e um **PostgreSQL 16** em execução.

### Banco de dados

Crie um banco vazio para o sistema (e outro, só para os testes):

```bash
psql -U postgres -c "CREATE DATABASE na_mochila"
psql -U postgres -c "CREATE DATABASE na_mochila_teste"
```

### Backend

```bash
cd backend
python -m venv .venv
source .venv/bin/activate          # no Windows: .venv\Scripts\activate
pip install -r requirements-dev.txt
```

Crie o arquivo `backend/.env` com as variáveis (ele não vai para o Git):

```
DATABASE_URL=postgresql://usuario:senha@localhost:5432/na_mochila
SECRET_KEY=uma-chave-longa-e-aleatoria-com-pelo-menos-32-caracteres
ADMIN_EMAIL=seu-email@exemplo.com
ADMIN_SENHA=uma-senha-com-pelo-menos-8-caracteres
```

Depois:

```bash
alembic upgrade head               # cria as tabelas
python -m app.criar_admin          # cria o primeiro administrador
uvicorn app.main:app --reload      # API em http://127.0.0.1:8000
```

A documentação interativa da API fica em http://127.0.0.1:8000/docs. Para entrar no sistema, use o `ADMIN_EMAIL` e a `ADMIN_SENHA` definidos no `.env`.

| Variável | Para que serve |
|---|---|
| `DATABASE_URL` | Conexão com o PostgreSQL (obrigatória) |
| `SECRET_KEY` | Chave que assina os logins, com no mínimo 32 caracteres (obrigatória) |
| `ADMIN_EMAIL`, `ADMIN_SENHA`, `ADMIN_NOME` | Primeiro administrador, criado por `python -m app.criar_admin` |
| `CORS_ORIGINS` | Endereços do frontend autorizados, separados por vírgula (padrão: `http://localhost:5173`) |
| `HORAS_DE_SESSAO` | Duração do login em horas (padrão: 8) |

### Frontend

```bash
cd frontend
npm ci
npm run dev                        # http://localhost:5173
```

Por padrão o frontend usa a API em `http://localhost:8000`. Para usar outra, defina `VITE_API_URL`.

## Testes e qualidade

Os testes precisam de um PostgreSQL real. Use um banco separado do de desenvolvimento, porque vários testes esperam o banco vazio:

```bash
cd backend
DATABASE_URL=postgresql://usuario:senha@localhost:5432/na_mochila_teste alembic upgrade head
DATABASE_URL=postgresql://usuario:senha@localhost:5432/na_mochila_teste pytest
ruff check . && ruff format --check .
```

No frontend:

```bash
cd frontend
npm run lint
npm run build
```

O GitHub Actions roda tudo isso (lint, migrações, testes e build) em cada pull request, e o backend só é publicado depois que o CI passa.

## Como contribuir

1. Cada tarefa tem uma issue no GitHub, organizada por ciclo (milestone).
2. Crie uma branch por issue (por exemplo `feat/matriculas`).
3. Abra o pull request seguindo o modelo em `.github/pull_request_template.md`, com `Closes #N` para fechar a issue sozinha.
4. As mensagens de commit seguem o padrão Conventional Commits, em português (`feat(backend): ...`, `fix: ...`).

## Autores

- Mateus Serretti Mendes Peixoto
- Talles Henrique Furtunato Lima
